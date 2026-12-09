"""对外服务接口：给定基金代码，评估其复合基准可计算性。

这是本阶段供研究报告 / API 接入的入口。返回结构固定，
包含 ``status``（computable / partial / blocked）、阻断原因、
口径状态、时间线状态与可追溯信息。

**不修改数据库、不打开任何门禁。**
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.fund.benchmark_engine.basis import BASIS_LABELS
from app.fund.benchmark_engine.engine import (
    STATUS_BLOCKED, compute_daily_benchmark,
)
from app.fund.benchmark_engine.loader import (
    build_component_series, build_versions, load_composite,
    load_trade_days, open_readonly,
)
from app.fund.benchmark_engine.timeline import assess_timeline


def assess_fund_benchmark(fund_code: str, *,
                          db_path: Path | None = None,
                          trade_date: str | None = None,
                          start: str | None = None,
                          end: str | None = None,
                          contract_bases: dict | None = None,
                          cash_rules: dict | None = None) -> dict:
    """评估某基金的复合基准。

    ``contract_bases`` / ``cash_rules`` 必须来自**合同证据**；
    调用方不提供时，相关成分会被判为口径未知并阻断——
    这是诚实阻断，不是缺陷。
    """
    conn = open_readonly(db_path)
    try:
        comp = load_composite(conn, fund_code)
        if not comp:
            return {
                "fund_code": fund_code,
                "status": STATUS_BLOCKED,
                "blocked_reasons": ["库内没有该基金的复合基准登记记录"],
                "composite": None,
                "versions": [],
                "timeline": {"timeline_complete": False,
                             "reason": "无版本记录"},
                "components": [],
                "sample_result": None,
            }

        start = start or "2026-01-01"
        end = end or "2026-12-31"
        versions = build_versions(conn, fund_code)
        series = build_component_series(
            conn, fund_code, start=start, end=end,
            contract_bases=contract_bases, cash_rules=cash_rules)
        days = load_trade_days(conn, start, end)
        target = trade_date or (days[-1] if days else end)

        tl = assess_timeline(versions)
        result = compute_daily_benchmark(
            trade_date=target, versions=versions, components=series)

        return {
            "fund_code": fund_code,
            "status": result.status,
            "composite": comp,
            "versions": [
                {"version_id": v.version_id, "formula": v.formula,
                 "effective_from": v.effective_from,
                 "effective_to": v.effective_to, "status": v.status}
                for v in versions],
            "timeline": tl.as_dict(),
            "components": [
                {"component_id": cs.component_id,
                 "component_kind": cs.component_kind,
                 "index_code": cs.index_code,
                 "weight": cs.weight,
                 "contract_basis": cs.contract_basis,
                 "contract_basis_label":
                     BASIS_LABELS.get(cs.contract_basis or "", None),
                 "index_native_basis": cs.index_native_basis,
                 "index_code_specified_by_contract":
                     cs.index_code_specified_by_contract,
                 "point_count": len(cs.points)}
                for cs in series],
            "sample_result": result.as_dict(),
        }
    finally:
        conn.close()


def overall_gate() -> dict:
    """本阶段所有门禁保持关闭（供报告引用）。"""
    return {
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False,
        "note": "3B-7.0 只建成计算能力，未开放任何门禁",
    }
