"""阶段 3B-11：场外基金回测研究沙盒工作台（Streamlit）。

全程严格只读访问 data/fund_agent.db（mode=ro）；仅用于历史数据回测研究，
不输出任何正式操作指引。纯计算/参数组装 helper 无 Streamlit 依赖，可单元测试。
"""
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

from app.fund_backtest.adapter import (  # noqa: E402
    list_funds_for_backtest, load_fund_fee_tiers, run_fund_backtest_from_db,
)
from app.fund_backtest.engine import (  # noqa: E402
    FundBacktestConfig, build_dca_orders, build_lump_sum_order,
)
from app.fund_backtest.holding import normalize_holding_period  # noqa: E402
from app.fund_backtest.annual_fees import reconcile_annual_fees  # noqa: E402
from app.fund_backtest.metrics import format_summary_dict  # noqa: E402
from app.fund_backtest.report_export import (  # noqa: E402
    build_confirmations_csv, build_dividends_csv, build_equity_curve_csv,
    build_rejected_orders_csv, build_summary_csv, render_backtest_report_html,
    render_backtest_report_markdown,
)
from app.fund_backtest.models import (  # noqa: E402
    FeeTier, FundBacktestError, FundRuleError, FundRuleSpec,
)

SANDBOX_NOTICE = "研究沙盒：仅用于历史数据回测研究，不构成正式投资建议；三项业务门禁当前关闭"
MANUAL_RULE_SOURCE = "用户假设费率，未验证"
HOLDING_MODE_LABELS = {
    "无持有期限制": "none",
    "最短持有期锁定": "lock",
    "滚动持有期": "rolling",
}


def default_db_path() -> Path:
    return PROJECT_ROOT / "data" / "fund_agent.db"


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def fund_label(fund: dict[str, Any]) -> str:
    tag = "[有费率]" if fund.get("has_complete_fees") else "[需手动假设费率]"
    if fund.get("holding_period_hint"):
        tag += "[持有期提示]"
    return (
        f"{fund.get('share_class_code', '')} {fund.get('fund_name', '')}｜"
        f"净值 {fund.get('nav_count', 0)} 条"
        f"（{fund.get('min_nav_date')} ~ {fund.get('max_nav_date')}）{tag}"
    )


def build_manual_rule(fund_code: str, *, purchase_rate: float,
                      redeem_rates: tuple[float, float, float],
                      confirmed: bool = False,
                      purchase_confirm_days: int = 1,
                      redeem_confirm_days: int = 1,
                      redeem_settle_days: int = 3,
                      purchase_discount: float = 1.0,
                      purchase_fee_mode: str = "outer",
                      min_purchase_amount: float = 10.0,
                      holding_period_mode: str = "none",
                      holding_period_days: int = 0) -> FundRuleSpec:
    """手动假设费率规则；未显式确认时 fail-closed，禁止静默套用。"""
    if not confirmed:
        raise FundRuleError(
            "未显式确认手动假设费率，拒绝运行（禁止静默填默认费率）")
    if len(redeem_rates) != 3:
        raise FundRuleError("手动赎回费率必须提供三档: <7天 / 7~29天 / >=30天")
    try:
        return FundRuleSpec(
            fund_code=fund_code,
            purchase_confirm_days=purchase_confirm_days,
            redeem_confirm_days=redeem_confirm_days,
            redeem_settle_days=redeem_settle_days,
            purchase_fee_tiers=(FeeTier(
                tier_order=0, rate=float(purchase_rate),
                source=MANUAL_RULE_SOURCE, verified=False),),
            redeem_fee_tiers=(
                FeeTier(tier_order=0, rate=float(redeem_rates[0]),
                        holding_days_min=0, holding_days_max=7,
                        source=MANUAL_RULE_SOURCE, verified=False),
                FeeTier(tier_order=1, rate=float(redeem_rates[1]),
                        holding_days_min=7, holding_days_max=30,
                        source=MANUAL_RULE_SOURCE, verified=False),
                FeeTier(tier_order=2, rate=float(redeem_rates[2]),
                        holding_days_min=30,
                        source=MANUAL_RULE_SOURCE, verified=False),
            ),
            purchase_fee_mode=purchase_fee_mode,
            purchase_discount=purchase_discount,
            min_purchase_amount=min_purchase_amount,
            rule_source=MANUAL_RULE_SOURCE,
            rule_verified=False,
            holding_period_mode=holding_period_mode,
            holding_period_days=holding_period_days,
        )
    except (TypeError, ValueError) as exc:
        raise FundRuleError(f"手动假设费率非法: {exc}") from exc


def pct_text(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.2f}%"


def validate_holding_period_choice(fund: dict[str, Any], mode: str,
                                   days: int) -> tuple[str, int]:
    """校验页面持有期选择；名称含持有期特征但选择 none 时 fail-closed。"""
    hp_mode, hp_days = normalize_holding_period(mode, days)
    if fund.get("holding_period_hint") and hp_mode == "none":
        raise FundRuleError(
            "该基金名称含持有期/滚动持有特征，禁止按无持有期规则运行（fail-closed）")
    return hp_mode, hp_days


def build_annual_fee_audit_row(db_path, fund_code: str, result) -> dict[str, Any]:
    """构造管理费/托管费显式核对展示行（缺失显示 None，不填 0）。"""
    audit = reconcile_annual_fees(db_path, fund_code, result=result,
                                  require_complete=False)
    return {
        "基金代码": fund_code,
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
    }


def main() -> None:
    st.set_page_config(page_title="场外基金回测研究沙盒", page_icon="🧪", layout="wide")
    from app.gates import report_gate_dict

    gates = report_gate_dict()
    st.title("场外基金回测研究沙盒")
    st.warning(gate_banner_text(gates))
    db_path = default_db_path()
    try:
        funds = list_funds_for_backtest(db_path)
    except (FundRuleError, FundBacktestError) as exc:
        st.error(f"基金列表加载失败：{exc}")
        return
    if not funds:
        st.error("库内没有可回测的基金净值记录。")
        return
    labels = {fund_label(f): f for f in funds}
    chosen_label = st.selectbox("选择基金", list(labels), key="fb_fund")
    fund = labels[chosen_label]
    code = fund["share_class_code"]
    min_day = date.fromisoformat(fund["min_nav_date"])
    max_day = date.fromisoformat(fund["max_nav_date"])
    col_a, col_b = st.columns(2)
    with col_a:
        start_day = st.date_input("开始日期", value=min_day, min_value=min_day,
                                  max_value=max_day, key="fb_start")
        initial_cash = st.number_input("初始资金（元）", min_value=0.0, value=10000.0,
                                       step=1000.0, key="fb_initial")
        mode_label = st.radio("投资模式", ["单笔申购", "定投"], key="fb_mode")
        div_label = st.radio("分红方式", ["现金分红", "红利再投"], key="fb_div_mode")
        lump_amount = st.number_input("单笔申购金额（元）", min_value=0.0, value=10000.0,
                                      step=1000.0, key="fb_lump")
        dca_amount = st.number_input("每期定投金额（元）", min_value=0.0, value=2000.0,
                                     step=100.0, key="fb_dca_amount")
        dca_freq_label = st.selectbox(
            "定投频率", ["每隔 N 个交易日", "每月首个交易日", "每周首个交易日"],
            key="fb_dca_freq")
        dca_step = st.number_input("定投步长（交易日）", min_value=1, value=5, step=1,
                                   key="fb_dca_step")
    with col_b:
        end_day = st.date_input("结束日期", value=max_day, min_value=min_day,
                                max_value=max_day, key="fb_end")
        discount = st.number_input("申购费折扣（0.1=1折，1.0=原价）", min_value=0.0,
                                   max_value=1.0, value=1.0, step=0.05, key="fb_discount")
        fee_mode_label = st.selectbox("申购费模式", ["外扣法", "内扣法"], key="fb_fee_mode")
        buy_confirm = st.number_input("申购确认天数（T+）", min_value=0, value=1, step=1,
                                      key="fb_buy_confirm")
        redeem_confirm = st.number_input("赎回确认天数（T+）", min_value=0, value=1, step=1,
                                         key="fb_redeem_confirm")
        redeem_settle = st.number_input("赎回到账天数（T+）", min_value=0, value=3, step=1,
                                        key="fb_redeem_settle")
        holding_label = st.selectbox(
            "持有期规则", list(HOLDING_MODE_LABELS),
            index=1 if fund.get("holding_period_hint") else 0,
            key="fb_holding_mode")
        holding_days = st.number_input(
            "持有期天数（自然日）", min_value=0, value=0, step=1,
            key="fb_holding_days")
    holding_mode_code = HOLDING_MODE_LABELS[holding_label]
    if fund.get("holding_period_hint"):
        st.warning(
            "该基金名称含持有期/滚动持有特征，但数据库无结构化持有期天数；"
            "请显式选择持有期规则并填写天数（fail-closed，不自动推断）。")
    manual_rule = None
    overrides: Any = None
    if fund["has_complete_fees"]:
        st.success("该基金库内已有完整费率规则，默认使用数据库费率档位。")
        try:
            purchase_tiers, redeem_tiers = load_fund_fee_tiers(db_path, code)
            tier_rows = [
                {"方向": "申购", "档位": t.tier_order, "费率": t.rate,
                 "金额下限": t.lower_bound, "金额上限": t.upper_bound,
                 "来源": t.source, "已验证": t.verified}
                for t in purchase_tiers
            ] + [
                {"方向": "赎回", "档位": t.tier_order, "费率": t.rate,
                 "持有天数下限": t.holding_days_min, "持有天数上限": t.holding_days_max,
                 "来源": t.source, "已验证": t.verified}
                for t in redeem_tiers
            ]
            st.dataframe(pd.DataFrame(tier_rows), use_container_width=True)
        except (FundRuleError, FundBacktestError) as exc:
            st.error(f"费率档位加载失败：{exc}")
            return
        overrides = {
            "purchase_confirm_days": int(buy_confirm),
            "redeem_confirm_days": int(redeem_confirm),
            "redeem_settle_days": int(redeem_settle),
            "purchase_discount": float(discount),
            "purchase_fee_mode": "outer" if fee_mode_label == "外扣法" else "inner",
            "holding_period_mode": holding_mode_code,
            "holding_period_days": int(holding_days),
        }
    else:
        st.warning("该基金库内缺少完整费率规则：必须显式确认手动假设费率后才能运行。")
        manual_ok = st.checkbox("我确认使用手动假设费率（用户假设费率，未验证）",
                                key="fb_manual_ok")
        m_purchase = st.number_input("假设申购费率", min_value=0.0, max_value=0.10,
                                     value=0.015, step=0.0005, key="fb_m_purchase")
        m_r_short = st.number_input("假设赎回费率（持有<7天）", min_value=0.0,
                                    max_value=0.10, value=0.015, step=0.0005,
                                    key="fb_m_r_short")
        m_r_mid = st.number_input("假设赎回费率（持有7~29天）", min_value=0.0,
                                  max_value=0.10, value=0.005, step=0.0005,
                                  key="fb_m_r_mid")
        m_r_long = st.number_input("假设赎回费率（持有>=30天）", min_value=0.0,
                                   max_value=0.10, value=0.0, step=0.0005,
                                   key="fb_m_r_long")
        manual_rule = (m_purchase, (m_r_short, m_r_mid, m_r_long), bool(manual_ok))
        overrides = manual_rule  # 占位，运行时组装为 FundRuleSpec
    if st.button("运行回测", key="fb_run"):
        freq_map = {"每隔 N 个交易日": "every_n_days",
                    "每月首个交易日": "monthly_first",
                    "每周首个交易日": "weekly_first"}

        def build_orders(days, nav_map):
            if mode_label == "定投":
                return build_dca_orders(code, days, float(dca_amount),
                                        frequency=freq_map[dca_freq_label],
                                        step=int(dca_step))
            first_day = days[0] if days else start_day.isoformat()
            return [build_lump_sum_order(code, first_day, float(lump_amount))]

        try:
            holding_mode_code, holding_days_int = validate_holding_period_choice(
                fund, holding_mode_code, int(holding_days))
            cfg = FundBacktestConfig(
                start_date=start_day.isoformat(), end_date=end_day.isoformat(),
                initial_cash=float(initial_cash), allow_end_pending=True,
                dividend_mode="reinvest" if div_label == "红利再投" else "cash")
            if isinstance(overrides, tuple):
                rule_overrides: Any = build_manual_rule(
                    code, purchase_rate=float(overrides[0]),
                    redeem_rates=tuple(float(x) for x in overrides[1]),
                    confirmed=bool(overrides[2]),
                    purchase_confirm_days=int(buy_confirm),
                    redeem_confirm_days=int(redeem_confirm),
                    redeem_settle_days=int(redeem_settle),
                    purchase_discount=float(discount),
                    purchase_fee_mode="outer" if fee_mode_label == "外扣法" else "inner",
                    holding_period_mode=holding_mode_code,
                    holding_period_days=int(holding_days))
            else:
                rule_overrides = overrides
            result, summary = run_fund_backtest_from_db(
                db_path, cfg, code, build_orders, rule_overrides=rule_overrides)
        except (FundRuleError, FundBacktestError) as exc:
            st.error(f"回测未运行：{type(exc).__name__}: {exc}")
            return
        try:
            fee_row = build_annual_fee_audit_row(db_path, code, result)
        except (FundRuleError, FundBacktestError) as exc:
            st.warning(f"管理费/托管费显式核对失败：{type(exc).__name__}: {exc}")
        else:
            st.subheader("管理费/托管费显式核对")
            st.dataframe(pd.DataFrame([fee_row]), use_container_width=True)
            if fee_row["状态"] != "ok":
                st.warning(
                    "库内缺年度管理费/托管费规则；缺失项显示 N/A，不填 0（fail-closed）。")
            st.caption(
                "管理费/托管费通常已嵌入净值，本核对仅作显式披露，不重复扣减回测权益；"
                "估算金额基于回测期间平均持仓市值。")
        st.subheader("核心指标")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("总收益率", pct_text(summary.total_return))
        m2.metric("年化收益率", pct_text(summary.annualized_return))
        m3.metric("最大回撤", pct_text(summary.max_drawdown))
        m4.metric("年化波动率", pct_text(summary.annualized_volatility))
        m5, m6, m7, m8 = st.columns(4)
        m5.metric("夏普比率", "N/A" if summary.sharpe_ratio is None
                  else f"{summary.sharpe_ratio:.3f}")
        m6.metric("总费用（申购/赎回）",
                  f"{summary.total_fees_paid:.2f}（{summary.purchase_fees_paid:.2f}/{summary.redeem_fees_paid:.2f}）")
        m7.metric("费用拖累率", pct_text(summary.fee_drag_ratio))
        m8.metric("对账状态", "通过" if summary.all_reconcile_ok else "未通过")
        st.metric("累计分红收入（现金/再投）",
                  f"{summary.total_dividend_income:.2f}"
                  f"（{summary.dividend_cash_income:.2f}/"
                  f"{summary.dividend_reinvest_income:.2f}）")
        curve_df = pd.DataFrame([{
            "日期": p.trade_date,
            "总权益": p.total_equity,
            "可用现金": p.available_cash,
            "持仓市值": p.holdings_market_value,
            "在途资金": p.pending_purchase_cash + p.pending_redeem_cash,
        } for p in result.equity_curve])
        st.subheader("权益曲线")
        st.line_chart(curve_df.set_index("日期"))
        tab_conf, tab_rej, tab_pen, tab_curve, tab_json, tab_export = st.tabs(
            ["确认流水", "被拒订单", "期末在途", "每日权益", "汇总JSON", "报告导出"])
        with tab_conf:
            conf_rows = [{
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
                    "事件": r.event_id, "除息日": r.ex_date, "派息日": r.pay_date,
                    "方式": r.mode, "资格份额": r.eligible_shares,
                    "每份分红": r.cash_per_share, "分红金额": r.gross_cash,
                    "再投净值": r.reinvest_nav, "新增份额": r.new_shares,
                } for r in result.dividend_receipts]
                st.dataframe(pd.DataFrame(div_rows), use_container_width=True)
        with tab_rej:
            st.dataframe(pd.DataFrame(list(result.rejected_orders)),
                         use_container_width=True)
        with tab_pen:
            pen_rows = [{
                "订单": p.order_id, "方向": p.side, "申请日": p.trade_date,
                "确认日": p.confirm_date, "到账日": p.settle_date,
                "申请金额": p.requested_amount, "申请份额": p.requested_shares,
                "状态": p.status,
            } for p in result.pending_orders_at_end]
            st.dataframe(pd.DataFrame(pen_rows), use_container_width=True)
        with tab_curve:
            st.dataframe(curve_df, use_container_width=True)
        with tab_json:
            payload = format_summary_dict(summary)
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            st.code(text)
            st.download_button("下载汇总JSON", data=text,
                               file_name="fund_backtest_summary.json",
                               mime="application/json", key="fb_download")
        with tab_export:
            try:
                md_text = render_backtest_report_markdown(
                    result, summary, title=f"场外基金回测报告 {code}")
                html_text = render_backtest_report_html(
                    result, summary, title=f"场外基金回测报告 {code}")
                summary_csv = build_summary_csv(result, summary)
                equity_csv = build_equity_curve_csv(result)
                conf_csv = build_confirmations_csv(result)
                div_csv = build_dividends_csv(result)
                rej_csv = build_rejected_orders_csv(result)
            except (FundRuleError, FundBacktestError) as exc:
                st.error(f"报告导出生成失败：{type(exc).__name__}: {exc}")
            else:
                st.download_button(
                    "下载 Markdown 报告", data=md_text,
                    file_name=f"fund_backtest_report_{code}.md",
                    mime="text/markdown", key="fb_dl_md")
                st.download_button(
                    "下载 HTML 报告", data=html_text,
                    file_name=f"fund_backtest_report_{code}.html",
                    mime="text/html", key="fb_dl_html")
                st.download_button(
                    "下载汇总CSV", data=summary_csv,
                    file_name=f"fund_backtest_summary_{code}.csv",
                    mime="text/csv", key="fb_dl_summary_csv")
                st.download_button(
                    "下载权益曲线CSV", data=equity_csv,
                    file_name=f"fund_backtest_equity_{code}.csv",
                    mime="text/csv", key="fb_dl_equity_csv")
                st.download_button(
                    "下载确认流水CSV", data=conf_csv,
                    file_name=f"fund_backtest_confirmations_{code}.csv",
                    mime="text/csv", key="fb_dl_conf_csv")
                st.download_button(
                    "下载分红流水CSV", data=div_csv,
                    file_name=f"fund_backtest_dividends_{code}.csv",
                    mime="text/csv", key="fb_dl_div_csv")
                st.download_button(
                    "下载被拒订单CSV", data=rej_csv,
                    file_name=f"fund_backtest_rejected_{code}.csv",
                    mime="text/csv", key="fb_dl_rej_csv")
                st.caption(
                    "报告均带 research_only=True / is_formal_advice=False "
                    "研究沙盒标识，不构成投资建议。")


if __name__ == "__main__":
    main()
