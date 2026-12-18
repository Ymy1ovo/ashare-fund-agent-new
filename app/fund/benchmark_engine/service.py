"""对外服务接口：给定基金代码，评估其复合基准可计算性。

本阶段供研究报告 / API 接入的入口。返回结构固定。

两条关键纪律：
1. **目标计算日期 ≠ 数据截止日期**。默认目标日期取
   「实际可用行情数据的最新日期」，不是交易日历的末日；
2. 若显式指定的目标日期晚于 ``as_of``，直接阻断。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.fund.benchmark_engine.basis import BASIS_LABELS
from app.fund.benchmark_engine.engine import (
    STATUS_BLOCKED, STATUS_PARTIAL, compute_daily_benchmark,
)
from app.fund.benchmark_engine.loader import (
    build_component_series, build_versions, latest_available_data_date,
    load_composite, load_trade_days, open_readonly,
)
from app.fund.benchmark_engine.timeline import (
    assess_timeline, select_version_for_date,
)
from app import gates as gate_module


def _series_latest_dates(components) -> dict:
    """每个成分实际最新行情日期。"""
    out = {}
    for cs in components:
        if cs.points:
            out[cs.component_id] = max(cs.points.keys())
    return out


def assess_fund_benchmark(fund_code: str, *,
                          db_path: Path | None = None,
                          trade_date: str | None = None,
                          as_of: str | None = None,
                          contract_bases: dict | None = None,
                          cash_rules: dict | None = None,
                          weight_levels: dict | None = None) -> dict:
    """评估某基金的复合基准。

    ``trade_date``：目标计算日期，默认 = ``as_of`` = 实际可用数据最新日。
    ``as_of``：数据可用截止日；显式给出时不得早于 ``trade_date``，
    否则阻断。

    证据类参数（``contract_bases`` / ``cash_rules`` / ``weight_levels``）
    必须来自合同证据；不提供时相应成分会被判证据不足并阻断。
    """
    conn = open_readonly(db_path)
    try:
        comp = load_composite(conn, fund_code)
        if not comp:
            return {
                "fund_code": fund_code, "status": STATUS_BLOCKED,
                "blocked_reasons": ["库内没有该基金的复合基准登记记录"],
                "composite": None, "versions": [], "timeline": {},
                "components": [], "sample_result": None,
                "trade_date": trade_date, "as_of": as_of,
                "data_latest_date": None,
            }

        versions = build_versions(conn, fund_code)
        tl = assess_timeline(versions)

        # ---- 数据截止日：默认取实际可用行情的最近日 ----
        data_latest = latest_available_data_date(conn, fund_code)
        eff_as_of = as_of or data_latest

        early_block = []
        target = trade_date
        if target is None:
            # 默认目标日 = 数据截止日；没有数据则无法选目标日
            target = eff_as_of
            if target is None:
                early_block.append("没有可用行情数据，无法确定目标计算日期")

        # 选出目标日对应版本，再**只取该版本成分**
        ver = None
        if target:
            sel = select_version_for_date(versions, target)
            if sel["status"] == "selected":
                ver = sel["version"]

        series = build_component_series(
            conn, fund_code, version=ver,
            contract_bases=contract_bases, cash_rules=cash_rules,
            weight_levels=weight_levels)

        if target is None:
            return {
                "fund_code": fund_code, "status": STATUS_BLOCKED,
                "blocked_reasons": early_block or ["无法确定计算日期"],
                "composite": comp,
                "versions": [_v_as_dict(v) for v in versions],
                "timeline": tl.as_dict(),
                "components": [], "sample_result": None,
                "trade_date": None, "as_of": eff_as_of,
                "data_latest_date": data_latest,
                "series_latest_dates": {},
            }

        result = compute_daily_benchmark(
            trade_date=target, versions=versions, components=series,
            as_of=eff_as_of)

        return {
            "fund_code": fund_code,
            "status": result.status,
            "composite": comp,
            "versions": [_v_as_dict(v) for v in versions],
            "timeline": tl.as_dict(),
            "version_selected": (
                {"version_id": ver.version_id,
                 "effective_from": ver.effective_from,
                 "effective_to": ver.effective_to} if ver else None),
            "components": [
                {"component_id": cs.component_id,
                 "component_kind": cs.component_kind,
                 "index_code": cs.index_code,
                 "weight": cs.weight,
                 "contract_basis": cs.contract_basis,
                 "contract_basis_label":
                     BASIS_LABELS.get(cs.contract_basis or "", None),
                 "series_basis": cs.series_basis,
                 "index_native_basis": cs.index_native_basis,
                 "index_code_specified_by_contract":
                     cs.index_code_specified_by_contract,
                 "weight_evidence": cs.weight_evidence,
                 "weight_evidence_level": cs.weight_evidence_level,
                 "weight_effective_from": cs.weight_effective_from,
                 "point_count": len(cs.points)}
                for cs in series],
            "sample_result": result.as_dict(),
            "trade_date": target,
            "as_of": eff_as_of,
            "data_latest_date": data_latest,
            "series_latest_dates": _series_latest_dates(series),
            "data_date_note": (
                "trade_date 为本次目标计算日；as_of 为数据可用截止日；"
                "默认目标日取自实际已入库行情的最新日期，"
                "而非交易日历末日"),
        }
    finally:
        conn.close()


def _v_as_dict(v) -> dict:
    return {"version_id": v.version_id, "formula": v.formula,
            "effective_from": v.effective_from,
            "effective_to": v.effective_to, "status": v.status}


def overall_gate() -> dict:
    """业务门禁唯一事实来源的对外引用（3B-9.23 起统一委托 app.gates）。"""
    state = gate_module.get_gate_state()
    return {
        **{key: state[key] for key in gate_module.GATE_KEYS},
        "status": state["status"],
        "source": state["source"],
        "gate_version": state["gate_version"],
        "note": "门禁状态以 app.gates 为唯一事实来源；正式执行必须运行时读取并 fail closed",
    }
