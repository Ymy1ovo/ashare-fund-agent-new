"""与现有研究报告架构的接入层。

**原则：只做新增，不改动既有返回结构。**
现有 ``app.fund.research.engine.analyze_by_code`` 的返回值保持原样；
本模块提供独立的附加字段，由调用方按需合并。
"""
from __future__ import annotations

from pathlib import Path

from app.fund.benchmark_engine.service import assess_fund_benchmark

# 接入状态说明（供报告引用）
INTEGRATION_STATUS = {
    "existing_entry": "app.fund.research.engine.analyze_by_code",
    "attached_as": "独立内部服务，不修改既有返回结构",
    "how_to_use": (
        "在研究报告生成流程中额外调用 "
        "benchmark_compute.attach_to_report(report)，"
        "结果放在 report['benchmark_compute'] 键下；"
        "未启用时该键不存在，既有行为完全不变"),
    "why_not_modify_existing": (
        "既有 analyze_by_code 的返回结构被 500+ 项历史测试锁定，"
        "直接插入新字段会改变那些测试的预期；"
        "改为可选附加字段可以零风险接入"),
}


def attach_to_report(report: dict, *, db_path: Path | None = None,
                     fund_code: str | None = None) -> dict:
    """在已生成的研究报告上附加基准计算状态。

    **原地不修改原 report 的既有键**，只新增 ``benchmark_compute``。
    """
    code = fund_code or (report.get("fund_code") or report.get("code"))
    if not code:
        return report
    try:
        info = assess_fund_benchmark(str(code), db_path=db_path)
    except Exception as exc:  # 计算失败不得影响主报告
        report["benchmark_compute"] = {
            "status": "blocked",
            "blocked_reasons": ["基准计算异常: %s" % exc],
        }
        return report
    report["benchmark_compute"] = {
        "status": info["status"],
        "blocked_reasons": (info.get("sample_result") or {}).get(
            "blocked_reasons", info.get("blocked_reasons", [])),
        "timeline_complete": (info.get("timeline") or {}).get(
            "timeline_complete"),
        "trade_date": info.get("trade_date"),
        "as_of": info.get("as_of"),
        "data_latest_date": info.get("data_latest_date"),
        "benchmark_daily_return": (info.get("sample_result") or {}).get(
            "benchmark_daily_return"),
    }
    return report


def gate_state() -> dict:
    return {
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False,
    }
