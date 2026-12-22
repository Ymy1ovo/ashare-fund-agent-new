"""阶段 3B-14：多基金组合级定投回测研究沙盒工作台（Streamlit）。

全程严格只读访问 data/fund_agent.db（SQLite URI mode=ro）；不写入数据库，
不输出正式操作指引；所有结果显式携带 research_only=True / is_formal_advice=False。
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.fund_backtest.adapter import list_funds_for_backtest  # noqa: E402
from app.fund_backtest.annual_fees import reconcile_annual_fees  # noqa: E402
from app.fund_backtest.engine import FundBacktestConfig  # noqa: E402
from app.fund_backtest.holding import normalize_holding_period  # noqa: E402
from app.fund_backtest.models import FundBacktestError, FundRuleError  # noqa: E402
from app.fund_backtest.portfolio import (  # noqa: E402
    PortfolioFundPlan, format_portfolio_summary_dict, portfolio_breakdown,
    run_portfolio_backtest_from_db,
)
from app.fund_backtest.report_export import (  # noqa: E402
    build_breakdown_csv, build_confirmations_csv, build_dividends_csv,
    build_equity_curve_csv, build_rejected_orders_csv, build_summary_csv,
    render_backtest_report_html, render_backtest_report_markdown,
)
from app.gates import report_gate_dict  # noqa: E402

SANDBOX_NOTICE = "研究沙盒：仅用于历史数据回测研究，不构成正式投资建议；三项业务门禁当前关闭"
HOLDING_MODE_LABELS = {
    "无持有期限制": "none",
    "最短持有期锁定": "lock",
    "滚动持有期": "rolling",
}


def database_path() -> Path:
    from app.database.db import settings as db_settings
    return Path(db_settings.database_path)


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def fund_label(fund: dict[str, Any]) -> str:
    return (
        f"{fund.get('share_class_code', '')} {fund.get('fund_name', '')}｜"
        f"净值 {fund.get('nav_count', 0)} 条"
        f"（{fund.get('min_nav_date')} ~ {fund.get('max_nav_date')}）")


def pct_text(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f * 100:.2f}%"


def build_plans(selected_codes: list[str],
                amounts_by_code: dict[str, float], *,
                mode: str, frequency: str, step: int,
                start_day: date, end_day: date) -> list[PortfolioFundPlan]:
    if not selected_codes:
        raise FundRuleError("至少选择 1 只基金")
    if len(set(selected_codes)) != len(selected_codes):
        raise FundRuleError("基金选择存在重复代码")
    plans: list[PortfolioFundPlan] = []
    for code in selected_codes:
        amount = amounts_by_code.get(code)
        if amount is None:
            raise FundRuleError(f"缺少 {code} 的金额")
        plans.append(PortfolioFundPlan(
            fund_code=code, amount=float(amount), mode=mode,
            frequency=frequency, step=int(step),
            start_date=start_day.isoformat(), end_date=end_day.isoformat()))
    return plans


def build_rule_overrides(selected_codes: list[str], *,
                         purchase_confirm_days: int,
                         redeem_confirm_days: int,
                         redeem_settle_days: int,
                         purchase_discount: float,
                         purchase_fee_mode: str,
                         holding_period_mode: str = "none",
                         holding_period_days: int = 0) -> dict[str, dict[str, Any]]:
    if not selected_codes:
        raise FundRuleError("至少选择 1 只基金")
    if purchase_fee_mode not in ("outer", "inner"):
        raise FundRuleError(f"purchase_fee_mode 仅支持 outer/inner: {purchase_fee_mode!r}")
    if isinstance(purchase_discount, bool) \
            or not isinstance(purchase_discount, (int, float)) \
            or not math.isfinite(float(purchase_discount)) \
            or not (0 < float(purchase_discount) <= 1):
        raise FundRuleError(f"purchase_discount 必须在 (0,1] 内: {purchase_discount!r}")
    for name, value in (("purchase_confirm_days", purchase_confirm_days),
                        ("redeem_confirm_days", redeem_confirm_days),
                        ("redeem_settle_days", redeem_settle_days)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise FundRuleError(f"{name} 必须是非负整数: {value!r}")
    if redeem_settle_days < redeem_confirm_days:
        raise FundRuleError("redeem_settle_days 必须 >= redeem_confirm_days")
    hp_mode, hp_days = normalize_holding_period(holding_period_mode,
                                                holding_period_days)
    common = {
        "purchase_confirm_days": int(purchase_confirm_days),
        "redeem_confirm_days": int(redeem_confirm_days),
        "redeem_settle_days": int(redeem_settle_days),
        "purchase_discount": float(purchase_discount),
        "purchase_fee_mode": purchase_fee_mode,
        "holding_period_mode": hp_mode,
        "holding_period_days": hp_days,
    }
    return {code: dict(common) for code in selected_codes}


def breakdown_dataframe(breakdown: dict[str, Any]) -> pd.DataFrame:
    rows = []
    for code in breakdown.get("fund_codes", []):
        r = (breakdown.get("by_fund") or {}).get(code) or {}
        rows.append({
            "基金代码": code,
            "申购笔数": r.get("purchase_count", 0),
            "申购金额": round(float(r.get("purchase_gross", 0.0)), 2),
            "申购费用": round(float(r.get("purchase_fees", 0.0)), 2),
            "申购净额": round(float(r.get("purchase_net", 0.0)), 2),
            "赎回笔数": r.get("redeem_count", 0),
            "赎回金额": round(float(r.get("redeem_gross", 0.0)), 2),
            "赎回费用": round(float(r.get("redeem_fees", 0.0)), 2),
            "赎回净额": round(float(r.get("redeem_net", 0.0)), 2),
            "分红笔数": r.get("dividend_count", 0),
            "现金分红": round(float(r.get("dividend_cash_income", 0.0)), 2),
            "红利再投": round(float(r.get("dividend_reinvest_income", 0.0)), 2),
            "被拒订单": r.get("rejected_count", 0),
        })
    return pd.DataFrame(rows)


def build_annual_fee_audit_rows(db_path, fund_codes: list[str],
                               result) -> list[dict[str, Any]]:
    """构造多基金年度费率显式核对展示行（缺失显示 None，不填 0）。"""
    rows: list[dict[str, Any]] = []
    for code in fund_codes:
        audit = reconcile_annual_fees(db_path, code, result=result,
                                      require_complete=False)
        rows.append({
            "基金代码": code,
            "管理费率(年)": audit["management_fee"],
            "托管费率(年)": audit["custody_fee"],
            "销售服务费率(年)": audit["sales_service_fee"],
            "管理+托管合计": audit["combined_management_custody_rate"],
            "平均持仓市值": audit["average_holdings_market_value"],
            "估算年管理费": audit["estimated_annual_management_fee"],
            "估算年托管费": audit["estimated_annual_custody_fee"],
            "估算管理+托管": audit["estimated_annual_management_custody_fee"],
            "状态": audit["status"],
            "缺失项": ",".join(audit["missing"]) if audit["missing"] else "",
        })
    return rows


def render_results(result, summary, breakdown: dict[str, Any],
                   selected_codes: list[str],
                   annual_fee_rows: list[dict[str, Any]] | None = None) -> None:
    st.subheader("组合核心指标")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("总收益率", pct_text(summary.total_return))
    m2.metric("年化收益率", pct_text(summary.annualized_return))
    m3.metric("最大回撤", pct_text(summary.max_drawdown))
    m4.metric("年化波动率", pct_text(summary.annualized_volatility))
    m5, m6, m7, m8 = st.columns(4)
    m5.metric("夏普比率", "N/A" if summary.sharpe_ratio is None
              else f"{summary.sharpe_ratio:.3f}")
    m6.metric("总费用（申购/赎回）",
              f"{summary.total_fees_paid:.2f}"
              f"（{summary.purchase_fees_paid:.2f}/{summary.redeem_fees_paid:.2f}）")
    m7.metric("费用拖累率", pct_text(summary.fee_drag_ratio))
    m8.metric("对账状态", "通过" if summary.all_reconcile_ok else "未通过")
    st.metric("累计分红收入（现金/再投）",
              f"{summary.total_dividend_income:.2f}"
              f"（{summary.dividend_cash_income:.2f}/"
              f"{summary.dividend_reinvest_income:.2f}）")
    if annual_fee_rows:
        st.subheader("管理费/托管费显式核对")
        st.dataframe(pd.DataFrame(annual_fee_rows), use_container_width=True)
        if any(r.get("状态") != "ok" for r in annual_fee_rows):
            st.warning(
                "部分基金库内缺年度管理费/托管费规则；缺失项显示 N/A，不填 0（fail-closed）。")
        st.caption(
            "管理费/托管费通常已嵌入净值，本核对仅作显式披露，不重复扣减回测权益；"
            "估算金额基于回测期间平均持仓市值。")
    curve_df = pd.DataFrame([{
        "日期": p.trade_date,
        "总权益": p.total_equity,
        "可用现金": p.available_cash,
        "持仓市值": p.holdings_market_value,
        "在途资金": p.pending_purchase_cash + p.pending_redeem_cash,
    } for p in result.equity_curve])
    st.subheader("组合权益曲线")
    st.line_chart(curve_df.set_index("日期"))
    payload = format_portfolio_summary_dict(summary, breakdown)
    tab_bd, tab_conf, tab_rej, tab_curve, tab_json, tab_export = st.tabs(
        ["分基金拆解", "确认流水", "被拒订单", "每日权益", "汇总JSON", "报告导出"])
    with tab_bd:
        st.dataframe(breakdown_dataframe(breakdown), use_container_width=True,
                     hide_index=True)
    with tab_conf:
        conf_rows = [{
            "基金代码": c.fund_code,
            "订单": c.order_id, "方向": c.side, "申请日": c.trade_date,
            "确认日": c.confirm_date, "净值": c.nav_used, "份额": c.shares,
            "费用": c.fee.fee_amount, "现金变动": c.cash_delta,
            "批次持有天数": "；".join(
                str(item.get("holding_days")) for item in c.lot_consumptions),
        } for c in result.confirmations]
        st.dataframe(pd.DataFrame(conf_rows), use_container_width=True)
        if result.dividend_receipts:
            st.write("分红流水")
            div_rows = [{
                "基金代码": r.fund_code, "事件": r.event_id, "除息日": r.ex_date,
                "派息日": r.pay_date, "方式": r.mode,
                "资格份额": r.eligible_shares, "每份分红": r.cash_per_share,
                "分红金额": r.gross_cash, "再投净值": r.reinvest_nav,
                "新增份额": r.new_shares,
            } for r in result.dividend_receipts]
            st.dataframe(pd.DataFrame(div_rows), use_container_width=True)
    with tab_rej:
        if result.rejected_orders:
            st.dataframe(pd.DataFrame(list(result.rejected_orders)),
                         use_container_width=True)
        else:
            st.info("无被拒订单。")
    with tab_curve:
        st.dataframe(curve_df, use_container_width=True)
    with tab_json:
        text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
        st.code(text)
        st.download_button("下载组合汇总JSON", data=text,
                           file_name="fund_portfolio_backtest_summary.json",
                           mime="application/json", key="pfb_download")
    with tab_export:
        try:
            report_title = "多基金组合回测报告（研究沙盒）"
            md_text = render_backtest_report_markdown(
                result, summary, title=report_title, breakdown=breakdown)
            html_text = render_backtest_report_html(
                result, summary, title=report_title, breakdown=breakdown)
            summary_csv = build_summary_csv(result, summary)
            equity_csv = build_equity_curve_csv(result)
            conf_csv = build_confirmations_csv(result)
            div_csv = build_dividends_csv(result)
            rej_csv = build_rejected_orders_csv(result)
            bd_csv = build_breakdown_csv(breakdown)
        except (FundRuleError, FundBacktestError) as exc:
            st.error(f"报告导出生成失败：{type(exc).__name__}: {exc}")
        else:
            st.download_button(
                "下载 Markdown 报告", data=md_text,
                file_name="fund_portfolio_backtest_report.md",
                mime="text/markdown", key="pfb_dl_md")
            st.download_button(
                "下载 HTML 报告", data=html_text,
                file_name="fund_portfolio_backtest_report.html",
                mime="text/html", key="pfb_dl_html")
            st.download_button(
                "下载汇总CSV", data=summary_csv,
                file_name="fund_portfolio_backtest_summary.csv",
                mime="text/csv", key="pfb_dl_summary_csv")
            st.download_button(
                "下载权益曲线CSV", data=equity_csv,
                file_name="fund_portfolio_backtest_equity.csv",
                mime="text/csv", key="pfb_dl_equity_csv")
            st.download_button(
                "下载确认流水CSV", data=conf_csv,
                file_name="fund_portfolio_backtest_confirmations.csv",
                mime="text/csv", key="pfb_dl_conf_csv")
            st.download_button(
                "下载分红流水CSV", data=div_csv,
                file_name="fund_portfolio_backtest_dividends.csv",
                mime="text/csv", key="pfb_dl_div_csv")
            st.download_button(
                "下载被拒订单CSV", data=rej_csv,
                file_name="fund_portfolio_backtest_rejected.csv",
                mime="text/csv", key="pfb_dl_rej_csv")
            st.download_button(
                "下载分基金拆解CSV", data=bd_csv,
                file_name="fund_portfolio_backtest_breakdown.csv",
                mime="text/csv", key="pfb_dl_bd_csv")
            st.caption(
                "报告均带 research_only=True / is_formal_advice=False "
                "研究沙盒标识，不构成投资建议。")
    st.caption(
        f"已选基金：{'、'.join(selected_codes)}；研究沙盒标识："
        f"research_only={payload.get('research_only')}，"
        f"is_formal_advice={payload.get('is_formal_advice')}；"
        "账本对账通过只代表账目自洽，不代表可实盘交易或正式回测结论。")

def main() -> None:
    st.set_page_config(page_title="多基金组合定投回测研究沙盒", page_icon="🧪",
                       layout="wide")
    gates = report_gate_dict()
    st.title("多基金组合级定投回测研究沙盒")
    st.caption("研究沙盒：仅用于历史数据回测研究，不构成任何正式投资建议；不生成申赎指令。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "数据库以 SQLite URI ?mode=ro 只读打开，不写入正式库。")
    db_path = database_path()
    try:
        funds = list_funds_for_backtest(db_path)
    except (FundRuleError, FundBacktestError) as exc:
        st.error(f"基金列表加载失败：{type(exc).__name__}: {exc}")
        return
    complete = [f for f in funds if f.get("has_complete_fees")]
    if len(complete) < 2:
        st.warning(
            "库内具备完整申购/赎回费率档位的基金不足 2 只；本页面禁止静默默认费率，"
            "无法运行多基金组合回测。")
        return
    st.caption(
        "仅显示库内已有完整申购/赎回费率档位的基金；缺失费率不会静默假设或填 0%。")
    labels = {f["share_class_code"]: fund_label(f) for f in complete}
    options = [f["share_class_code"] for f in complete]
    default_codes = options[:2]
    selected_codes = st.multiselect(
        "选择基金（至少 2 只，同池共享初始现金）", options,
        default=default_codes, format_func=lambda c: labels.get(c, c),
        key="pfb_funds")
    selected_funds = [f for f in complete if f["share_class_code"] in selected_codes]
    all_min = min(date.fromisoformat(f["min_nav_date"]) for f in complete)
    all_max = max(date.fromisoformat(f["max_nav_date"]) for f in complete)
    if selected_funds:
        common_start = max(date.fromisoformat(f["min_nav_date"]) for f in selected_funds)
        common_end = min(date.fromisoformat(f["max_nav_date"]) for f in selected_funds)
        if common_start > common_end:
            common_start, common_end = all_min, all_max
    else:
        common_start, common_end = all_min, all_max
    col_a, col_b = st.columns(2)
    with col_a:
        start_day = st.date_input(
            "开始日期", value=common_start, min_value=all_min,
            max_value=all_max, key="pfb_start")
        initial_cash = st.number_input(
            "初始资金（元，多基金共享）", min_value=0.0, value=100000.0,
            step=1000.0, key="pfb_initial")
        mode_label = st.radio("投资模式", ["定投", "单笔申购"], key="pfb_mode")
        div_label = st.radio("分红方式", ["现金分红", "红利再投"], key="pfb_div")
        freq_label = st.selectbox(
            "定投频率", ["每月首个交易日", "每周首个交易日", "每隔 N 个交易日"],
            key="pfb_freq")
        dca_step = st.number_input(
            "定投步长（交易日，仅“每隔 N 个交易日”使用）", min_value=1,
            value=5, step=1, key="pfb_step")
    with col_b:
        end_day = st.date_input(
            "结束日期", value=common_end, min_value=all_min,
            max_value=all_max, key="pfb_end")
        discount = st.number_input(
            "申购费折扣（0.1=1折，1.0=原价）", min_value=0.0, max_value=1.0,
            value=1.0, step=0.05, key="pfb_discount")
        fee_mode_label = st.selectbox("申购费模式", ["外扣法", "内扣法"],
                                      key="pfb_fee_mode")
        buy_confirm = st.number_input("申购确认天数（T+）", min_value=0, value=1,
                                      step=1, key="pfb_buy_confirm")
        redeem_confirm = st.number_input("赎回确认天数（T+）", min_value=0,
                                         value=1, step=1, key="pfb_redeem_confirm")
        redeem_settle = st.number_input("赎回到账天数（T+）", min_value=0, value=3,
                                        step=1, key="pfb_redeem_settle")
        holding_label = st.selectbox(
            "持有期规则（统一应用到所选基金）", list(HOLDING_MODE_LABELS),
            key="pfb_holding_mode")
        holding_days = st.number_input(
            "持有期天数（自然日，统一应用）", min_value=0, value=0, step=1,
            key="pfb_holding_days")
    holding_mode_code = HOLDING_MODE_LABELS[holding_label]
    if any(f.get("holding_period_hint") for f in selected_funds):
        st.warning(
            "所选基金名称含持有期/滚动持有特征，但数据库无结构化持有期天数；"
            "必须显式选择持有期规则并填写天数（fail-closed，不自动推断）。")
    amounts_by_code: dict[str, float] = {}
    if selected_codes:
        st.subheader("各基金金额设置")
        amt_cols = st.columns(min(3, len(selected_codes)))
        for idx, code in enumerate(selected_codes):
            with amt_cols[idx % len(amt_cols)]:
                amounts_by_code[code] = st.number_input(
                    f"{labels.get(code, code)} 每期/单笔金额（元）",
                    min_value=0.0, value=1000.0, step=100.0,
                    key=f"pfb_amt_{code}")
    if st.button("运行组合回测", key="pfb_run"):
        if len(selected_codes) < 2:
            st.warning("请至少选择 2 只基金后再运行组合回测。")
            return
        freq_map = {"每隔 N 个交易日": "every_n_days",
                    "每月首个交易日": "monthly_first",
                    "每周首个交易日": "weekly_first"}
        mode_code = "dca" if mode_label == "定投" else "lump_sum"
        try:
            plans = build_plans(
                selected_codes, amounts_by_code, mode=mode_code,
                frequency=freq_map[freq_label], step=int(dca_step),
                start_day=start_day, end_day=end_day)
            overrides = build_rule_overrides(
                selected_codes,
                purchase_confirm_days=int(buy_confirm),
                redeem_confirm_days=int(redeem_confirm),
                redeem_settle_days=int(redeem_settle),
                purchase_discount=float(discount),
                purchase_fee_mode="outer" if fee_mode_label == "外扣法" else "inner",
                holding_period_mode=holding_mode_code,
                holding_period_days=int(holding_days))
            cfg = FundBacktestConfig(
                start_date=start_day.isoformat(), end_date=end_day.isoformat(),
                initial_cash=float(initial_cash), allow_end_pending=True,
                dividend_mode="reinvest" if div_label == "红利再投" else "cash")
            result, summary = run_portfolio_backtest_from_db(
                db_path, cfg, plans, rule_overrides_by_code=overrides)
            breakdown = portfolio_breakdown(result, selected_codes)
        except (FundRuleError, FundBacktestError, ValueError) as exc:
            st.error(f"组合回测未运行：{type(exc).__name__}: {exc}")
            return
        try:
            fee_rows = build_annual_fee_audit_rows(
                db_path, selected_codes, result)
        except (FundRuleError, FundBacktestError) as exc:
            st.warning(f"管理费/托管费显式核对失败：{type(exc).__name__}: {exc}")
            fee_rows = []
        render_results(result, summary, breakdown, selected_codes,
                       annual_fee_rows=fee_rows)


if __name__ == "__main__":
    main()