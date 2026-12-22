"""阶段 3B-21：持仓偏离与风险预警页面（Streamlit 只读研究沙盒）。"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.fund_research_workbench.data_access_ro import (  # noqa: E402
    WorkbenchDataError, database_path,
)
from app.fund_research_workbench.risk_alerts import (  # noqa: E402
    RiskAlertConfig, evaluate_portfolio_risk_alerts, list_portfolios_ro,
    load_portfolio_holdings_ro, render_risk_alert_markdown,
)

SANDBOX_NOTICE = "研究沙盒：仅用于离线持仓偏离与风险观察，不构成任何正式投资建议或交易指令；三项业务门禁当前关闭"


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def parse_json_input(text: str | None, label: str,
                     *, expect_type: type | None = None) -> Any:
    if text is None or not str(text).strip():
        return None
    try:
        data = json.loads(text)
    except Exception as exc:
        raise WorkbenchDataError(f"{label} JSON 解析失败: {exc}") from exc
    if expect_type is not None and not isinstance(data, expect_type):
        raise WorkbenchDataError(
            f"{label} JSON 类型必须是 {expect_type.__name__}: {type(data).__name__}")
    return data


def evaluate_from_inputs(
    db_path: Path | str,
    *,
    portfolio_id: int | None = None,
    holdings_text: str = "",
    metrics_text: str = "",
    targets_text: str = "",
    config_kwargs: dict[str, Any] | None = None,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """页面 helper：优先使用手工持仓 JSON，否则只读加载所选组合；返回预警 payload。"""
    holdings = parse_json_input(holdings_text, "持仓", expect_type=list)
    if holdings is None:
        if portfolio_id is None:
            raise WorkbenchDataError("请选择组合或输入持仓 JSON")
        holdings = load_portfolio_holdings_ro(db_path, int(portfolio_id))
    metrics = parse_json_input(metrics_text, "指标", expect_type=dict)
    targets = parse_json_input(targets_text, "目标权重", expect_type=dict)
    kwargs = dict(config_kwargs or {})
    try:
        cfg = RiskAlertConfig(**kwargs)
    except TypeError as exc:
        raise WorkbenchDataError(f"阈值配置含未知键: {exc}") from exc
    return evaluate_portfolio_risk_alerts(
        holdings, metrics_by_fund=metrics, config=cfg,
        target_weights=targets, as_of_date=as_of_date)


def main() -> None:
    st.set_page_config(page_title="持仓偏离与风险预警（研究沙盒）", page_icon="⚠️",
                       layout="wide")
    gates = report_gate_dict()
    st.title("持仓偏离与风险预警（研究沙盒）")
    st.caption("研究沙盒：仅用于离线持仓偏离与风险观察，不构成任何正式投资建议或交易指令；不生成申赎操作指引。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "数据库以 SQLite URI ?mode=ro 只读打开，不写入正式库。")
    db_path = database_path()
    portfolios: list[dict[str, Any]] = []
    try:
        portfolios = list_portfolios_ro(db_path)
    except WorkbenchDataError as exc:
        st.info(f"组合列表不可用：{exc}")
    portfolio_id: int | None = None
    if portfolios:
        labels = {int(p["portfolio_id"]): f"#{p['portfolio_id']} · {p['portfolio_name']}"
                  for p in portfolios}
        portfolio_id = st.selectbox(
            "选择组合（只读）", list(labels), format_func=lambda x: labels.get(x, str(x)),
            key="ra_portfolio")
    else:
        st.info("组合表暂无组合；可在下方直接输入持仓 JSON。")
    holdings_text = st.text_area(
        "手工持仓 JSON（可选；非空时优先于所选组合）",
        value="", height=100, key="ra_holdings",
        placeholder='[{"fund_code":"000001","weight":0.5}]')
    metrics_text = st.text_area(
        "风险指标 JSON（可选，缺失标记 missing 不填 0）",
        value="", height=80, key="ra_metrics",
        placeholder='{"000001":{"max_drawdown":-0.2,"annualized_volatility":0.25,"latest_nav_date":"2026-12-22"}}')
    targets_text = st.text_area(
        "目标权重 JSON（可选）", value="", height=60, key="ra_targets",
        placeholder='{"000001":0.4,"000051":0.4}')
    col_a, col_b = st.columns(2)
    with col_a:
        max_single = st.number_input("单基金权重上限", min_value=0.01, max_value=1.0,
                                     value=0.40, step=0.05, key="ra_max_single")
        max_top3 = st.number_input("前三大权重上限", min_value=0.01, max_value=1.0,
                                   value=0.70, step=0.05, key="ra_max_top3")
        max_cash = st.number_input("现金比例上限", min_value=0.0, max_value=1.0,
                                   value=1.0, step=0.05, key="ra_max_cash")
        max_dd = st.number_input("最大回撤阈值", min_value=0.01, max_value=1.0,
                                 value=0.20, step=0.05, key="ra_max_dd")
    with col_b:
        max_vol = st.number_input("年化波动率阈值", min_value=0.01, max_value=2.0,
                                  value=0.30, step=0.05, key="ra_max_vol")
        max_stale = st.number_input("净值滞后天数阈值", min_value=0, value=7, step=1,
                                    key="ra_max_stale")
        tolerance = st.number_input("目标偏离容差", min_value=0.001, max_value=1.0,
                                    value=0.05, step=0.01, key="ra_tol")
        as_of = st.date_input("报告日期", value=date.today(), key="ra_as_of")
    if st.button("评估风险预警", key="ra_run"):
        try:
            payload = evaluate_from_inputs(
                db_path, portfolio_id=portfolio_id, holdings_text=holdings_text,
                metrics_text=metrics_text, targets_text=targets_text,
                config_kwargs={
                    "max_single_fund_weight": float(max_single),
                    "max_top3_weight": float(max_top3),
                    "max_cash_weight": float(max_cash),
                    "max_drawdown_warn": float(max_dd),
                    "max_volatility_warn": float(max_vol),
                    "max_stale_days": int(max_stale),
                    "deviation_tolerance": float(tolerance),
                },
                as_of_date=as_of.isoformat())
            md_text = render_risk_alert_markdown(payload)
            json_text = json.dumps(payload, ensure_ascii=False, indent=2,
                                   allow_nan=False)
        except (WorkbenchDataError, ValueError, OSError) as exc:
            st.error(f"风险预警评估失败：{type(exc).__name__}: {exc}")
            return
        st.markdown(md_text)
        alerts = payload.get("alerts") or []
        if alerts:
            st.dataframe(pd.DataFrame(alerts), use_container_width=True)
        st.download_button(
            "下载预警 Markdown", data=md_text,
            file_name=f"portfolio_risk_alerts_{as_of.isoformat()}.md",
            mime="text/markdown", key="ra_dl_md")
        st.download_button(
            "下载预警 JSON", data=json_text,
            file_name=f"portfolio_risk_alerts_{as_of.isoformat()}.json",
            mime="application/json", key="ra_dl_json")


if __name__ == "__main__":
    main()
