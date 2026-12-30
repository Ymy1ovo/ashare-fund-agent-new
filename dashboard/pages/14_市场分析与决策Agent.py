"""W25 市场分析与决策 Agent（Streamlit 研究沙盒页面）。

- 全市场快照覆盖、市场宽度/风格/申赎状态；
- 8% 目标全球多资产趋势策略回测与当前研究目标配置；
- Agent 问答与持仓偏离诊断；
- 除“刷新”按钮写入独立 data/market_agent.db 外，全程只读；不写正式库、不接交易接口。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.market_agent.agent import (  # noqa: E402
    answer_question,
    diagnose_holdings,
    render_holdings_markdown,
)
from app.market_agent.analytics import (  # noqa: E402
    compute_all_market_metrics,
    get_metrics_status,
)
from app.market_agent.decision import build_decision, render_decision_markdown  # noqa: E402
from app.market_agent.history_ingest import update_history_from_snapshot  # noqa: E402
from app.market_agent.market_analysis import (  # noqa: E402
    analyze_market,
    build_daily_brief,
)
from app.market_agent.store import (  # noqa: E402
    default_formal_db_path,
    default_market_db_path,
    get_latest_snapshot,
    get_market_db_status,
    load_strategy_history,
    refresh_market_universe,
    seed_strategy_history,
)
from app.market_agent.strategy import (  # noqa: E402
    STRATEGY_NAME,
    TARGET_ANNUAL_RETURN,
    build_target_portfolio,
    cost_sensitivity_text,
    run_backtest_8pct,
)
from app.market_agent.utils import format_pct  # noqa: E402

SANDBOX_NOTICE = (
    "研究沙盒：仅用于公开基金数据研究、历史回测与学习，不构成任何正式投资建议或收益承诺；"
    "不提供交易或申赎指令。research_only=True，is_formal_advice=False。"
)


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"

    return (
        f"业务门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}（默认保持关闭）"
    )


def build_page_context(
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """页面数据组装 helper（不写库、不联网，便于测试）。"""
    market_db = str(market_db_path or default_market_db_path())
    formal_db = str(formal_db_path or default_formal_db_path())
    status = get_market_db_status(market_db)
    snapshot = get_latest_snapshot(market_db)
    analysis = analyze_market(market_db, formal_db_path=formal_db)
    meta, histories = load_strategy_history(market_db)
    strategy_result: dict[str, Any] | None = None
    strategy_error: str | None = None
    if histories:
        try:
            strategy_result = run_backtest_8pct(
                histories=histories, market_db_path=market_db,
                formal_db_path=formal_db, include_curve=True,
                with_cost_sensitivity=True, with_benchmarks=True,
            )
        except Exception as exc:  # pragma: no cover - 页面容错
            strategy_error = f"{type(exc).__name__}: {exc}"
    target_portfolio = (
        strategy_result.get("target_portfolio") if strategy_result else
        build_target_portfolio(market_db, histories=histories or None, formal_db_path=formal_db)
    )
    metrics_status = get_metrics_status(market_db)
    decision: dict[str, Any] | None = None
    decision_error: str | None = None
    if metrics_status.get("metrics_rows"):
        try:
            decision = build_decision(market_db, reference_strategy_result=strategy_result)
        except Exception as exc:  # pragma: no cover - 页面容错
            decision_error = f"{type(exc).__name__}: {exc}"
    brief = None
    brief_error = None
    try:
        brief = build_daily_brief(
            market_db, formal_db_path=formal_db,
            strategy_result=strategy_result, target_portfolio=target_portfolio,
            save_to_db=False,
        )
    except Exception as exc:  # pragma: no cover - 页面容错
        brief_error = f"{type(exc).__name__}: {exc}"
    return {
        "market_db_path": market_db,
        "formal_db_path": formal_db,
        "status": status,
        "snapshot": snapshot,
        "analysis": analysis,
        "meta": meta,
        "histories": histories,
        "strategy_result": strategy_result,
        "strategy_error": strategy_error,
        "target_portfolio": target_portfolio,
        "metrics_status": metrics_status,
        "decision": decision,
        "decision_error": decision_error,
        "brief": brief,
        "brief_error": brief_error,
    }


def _type_table(snapshot: dict[str, Any] | None) -> pd.DataFrame:
    if not snapshot:
        return pd.DataFrame()
    rows = []
    for t in (snapshot.get("stats") or {}).get("type_summary") or []:
        rows.append({
            "类型": t.get("fund_type"),
            "基金数": int(t.get("fund_count") or 0),
            "有涨跌数据": int(t.get("return_count") or 0),
            "有效净值": int(t.get("valid_nav_count") or 0),
            "上涨": int(t.get("up_count") or 0),
            "下跌": int(t.get("down_count") or 0),
            "中位涨跌幅(%)": round((t.get("median_return") or 0.0) * 100, 3)
            if t.get("median_return") is not None else None,
            "均值涨跌幅(%)": round((t.get("avg_return") or 0.0) * 100, 3)
            if t.get("avg_return") is not None else None,
            "申购可办理": int(t.get("purchase_allowed_count") or 0),
            "赎回可办理": int(t.get("redeem_allowed_count") or 0),
        })
    return pd.DataFrame(rows[:20])


def _target_table(target: dict[str, Any] | None) -> pd.DataFrame:
    if not target or not target.get("available"):
        return pd.DataFrame()
    rows = []
    for c in target.get("constituents") or []:
        rows.append({
            "代码": c.get("fund_code"),
            "名称": c.get("fund_name"),
            "资产类别": c.get("asset_class"),
            "基准权重(%)": round(float(c.get("base_weight") or 0.0) * 100, 2),
            "最新净值": c.get("latest_unit_nav"),
            "200日均线": round(c["ma200"], 4) if c.get("ma200") is not None else None,
            "趋势信号": c.get("signal_text"),
            "目标权重(%)": round(float(c.get("target_weight") or 0.0) * 100, 2),
            "信号日期": c.get("signal_date"),
            "申购状态": c.get("purchase_status") or "unknown",
            "赎回状态": c.get("redeem_status") or "unknown",
            "手续费": c.get("fee") or "unknown",
        })
    return pd.DataFrame(rows)


def _decision_target_table(decision: dict[str, Any] | None) -> pd.DataFrame:
    if not decision:
        return pd.DataFrame()
    target = decision.get("target_portfolio") or {}
    rows = []
    for c in target.get("constituents") or []:
        m = c.get("metrics") or {}
        rows.append({
            "代码": c.get("fund_code"),
            "名称": c.get("fund_name"),
            "资产桶": c.get("sleeve_name"),
            "趋势信号": c.get("signal_text"),
            "目标权重(%)": round(float(c.get("target_weight") or 0.0) * 100, 2),
            "近1个月(%)": round(float(m["return_1m"]) * 100, 2) if m.get("return_1m") is not None else None,
            "近1年(%)": round(float(m["return_1y"]) * 100, 2) if m.get("return_1y") is not None else None,
            "近3年(%)": round(float(m["return_3y"]) * 100, 2) if m.get("return_3y") is not None else None,
            "最大回撤3年(%)": round(float(m["max_drawdown_3y"]) * 100, 2) if m.get("max_drawdown_3y") is not None else None,
            "夏普3年": m.get("sharpe_3y"),
            "综合评分": m.get("score_composite"),
            "申购状态": c.get("purchase_status") or "unknown",
        })
    return pd.DataFrame(rows)


def _type_rotation_table(decision: dict[str, Any] | None) -> pd.DataFrame:
    if not decision:
        return pd.DataFrame()
    mv = decision.get("market_view") or {}
    rotation = mv.get("type_rotation") or {}
    rows = []
    for item in rotation.get("rows") or []:
        rows.append({
            "类型": item.get("fund_type"),
            "基金数": item.get("fund_count"),
            "有1年数据": item.get("with_1y_count"),
            "近1月中位(%)": round(float(item.get("median_return_1m") or 0) * 100, 2) if item.get("median_return_1m") is not None else None,
            "近3月中位(%)": round(float(item.get("median_return_3m") or 0) * 100, 2) if item.get("median_return_3m") is not None else None,
            "近6月中位(%)": round(float(item.get("median_return_6m") or 0) * 100, 2) if item.get("median_return_6m") is not None else None,
            "近1年中位(%)": round(float(item.get("median_return_1y") or 0) * 100, 2) if item.get("median_return_1y") is not None else None,
            "近3年中位(%)": round(float(item.get("median_return_3y") or 0) * 100, 2) if item.get("median_return_3y") is not None else None,
            "近3年最大回撤中位(%)": round(float(item.get("median_max_drawdown_3y") or 0) * 100, 2) if item.get("median_max_drawdown_3y") is not None else None,
        })
    return pd.DataFrame(rows[:25])


def _curve_df(strategy_result: dict[str, Any] | None) -> pd.DataFrame:
    if not strategy_result:
        return pd.DataFrame()
    curve = strategy_result.get("equity_curve") or []
    if not curve:
        return pd.DataFrame()
    df = pd.DataFrame(curve)
    df["日期"] = pd.to_datetime(df["trade_date"])
    df = df.rename(columns={"equity": "策略净值(起点=1.0)"})
    return df[["日期", "策略净值(起点=1.0)"]]


def main() -> None:
    st.set_page_config(page_title="市场分析与决策 Agent（研究沙盒）", page_icon="🧭", layout="wide")
    gates = report_gate_dict()
    market_db_path = default_market_db_path()
    formal_db_path = default_formal_db_path()
    st.title("市场分析与决策 Agent（研究沙盒）")
    st.caption(SANDBOX_NOTICE)
    st.warning(gate_banner_text(gates))
    st.caption(
        "数据来源：全市场基金清单与最新净值/申赎快照来自公开数据接口 AKShare（写入独立 "
        "`data/market_agent.db`，不修改正式库 `data/fund_agent.db`）；全市场历史净值/指标、"
        "策略候选历史与正式深度库（只读）分层存储。"
    )

    col_btn1, col_btn2, col_btn3, _sp = st.columns([1.2, 1.2, 1.4, 4.0])
    with col_btn1:
        if st.button("刷新全市场快照", key="ma_refresh_universe", type="primary"):
            with st.spinner("正在抓取全市场基金清单与最新净值快照（约 3-5 秒）..."):
                try:
                    res = refresh_market_universe(market_db_path, formal_db_path=formal_db_path)
                    appended = None
                    try:
                        appended = update_history_from_snapshot(
                            market_db_path, snapshot_date=res["snapshot_date"],
                            formal_db_path=formal_db_path,
                        )
                    except Exception:
                        appended = None
                    st.success(
                        f"已刷新：快照日期 {res['snapshot_date']}，基金清单 {res['universe_total']:,} 只，"
                        f"净值快照 {res['snapshot_total']:,} 只。"
                        + (f" 已追加历史 {appended.get('new_rows', 0):,} 行。"
                           if isinstance(appended, dict) else "")
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"全市场快照刷新失败：{type(exc).__name__}: {exc}")
    with col_btn2:
        if st.button("刷新策略候选历史", key="ma_refresh_strategy"):
            with st.spinner("正在准备 6 只策略候选基金总收益历史..."):
                try:
                    res = seed_strategy_history(market_db_path, formal_db_path, fetch_missing=True)
                    st.success(
                        f"已准备 {res['fund_codes']} 只候选基金、{res['total_rows']:,} 条历史记录。"
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"策略候选历史刷新失败：{type(exc).__name__}: {exc}")
    with col_btn3:
        if st.button("重算全市场历史指标", key="ma_compute_metrics"):
            with st.spinner("正在计算全市场历史指标、市场宽度与类型轮动（数万只基金，可能需要数分钟）..."):
                try:
                    res = compute_all_market_metrics(market_db_path, print_progress=False)
                    st.success(
                        f"已完成：{res['funds_processed']:,} 只基金，历史宽度 {res['breadth_days']:,} 个交易日，"
                        f"类型指标 {res['type_count']:,} 类。"
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(f"全市场指标计算失败：{type(exc).__name__}: {exc}")

    context = build_page_context(market_db_path, formal_db_path)
    snapshot = context["snapshot"]
    analysis = context["analysis"]
    strategy_result = context["strategy_result"]
    target = context["target_portfolio"]
    brief = context["brief"]
    metrics_status = context["metrics_status"]
    decision = context["decision"]

    st.header("一、全市场基金快照")
    if not snapshot:
        st.info(
            "尚未生成全市场快照。请点击上方“刷新全市场快照”按钮（需要联网）后查看；"
            "当前页面其余部分仍可展示已缓存的策略与问答数据。"
        )
    else:
        stats = analysis.get("stats") or snapshot.get("stats") or {}
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("快照日期", str(snapshot.get("snapshot_date")))
        c2.metric("全市场基金清单", f"{int(snapshot.get('universe_total') or 0):,} 只")
        c3.metric("净值快照覆盖", f"{int(snapshot.get('snapshot_total') or 0):,} 只")
        c4.metric("有效单位净值", f"{int(snapshot.get('valid_nav_total') or 0):,} 只")
        c5, c6, c7, c8 = st.columns(4)
        c5.metric("上涨 / 下跌 / 平盘",
                  f"{int(stats.get('up_count') or 0):,} / {int(stats.get('down_count') or 0):,} / "
                  f"{int(stats.get('flat_count') or 0):,}")
        c6.metric("上涨占比", format_pct(stats.get("up_ratio"), 1))
        c7.metric("中位日涨跌", format_pct(stats.get("median_return")))
        c8.metric("申购可办理占比",
                  format_pct((analysis.get("trade_status") or {}).get("purchase_allowed_ratio"), 1))
        st.caption(f"抓取时间：{snapshot.get('fetched_at')}；数据来源：{snapshot.get('source')}")
        if metrics_status.get("metrics_rows") or metrics_status.get("history_rows"):
            h1, h2, h3, h4 = st.columns(4)
            h1.metric("全市场历史基金", f"{int(metrics_status.get('history_funds') or 0):,} 只")
            h2.metric("历史净值记录", f"{int(metrics_status.get('history_rows') or 0):,} 条")
            h3.metric("历史区间",
                      f"{metrics_status.get('history_min_date') or 'unknown'} ~ "
                      f"{metrics_status.get('history_max_date') or 'unknown'}")
            h4.metric("已计算指标基金", f"{int(metrics_status.get('metrics_rows') or 0):,} 只")
        st.subheader("各类型基金表现（按数量前 20）")
        type_df = _type_table(snapshot)
        if not type_df.empty:
            st.dataframe(type_df, width="stretch", hide_index=True)
        with st.expander("涨幅 / 跌幅前 10 基金（单日截面）"):
            gcol, lcol = st.columns(2)
            gainers = pd.DataFrame(stats.get("top_gainers") or [])
            losers = pd.DataFrame(stats.get("top_losers") or [])
            for frame in (gainers, losers):
                if not frame.empty and "daily_return" in frame.columns:
                    frame["日涨跌幅(%)"] = (frame["daily_return"] * 100).round(3)
            with gcol:
                st.write("涨幅前 10")
                st.dataframe(gainers, width="stretch", hide_index=True)
            with lcol:
                st.write("跌幅前 10")
                st.dataframe(losers, width="stretch", hide_index=True)

    st.header("二、市场状态分析（单日截面）")
    if analysis.get("available"):
        st.success(f"状态判断：{analysis.get('regime_label')}")
        st.write(analysis.get("summary_text"))
        if analysis.get("leaders"):
            st.write("类型中位涨幅领先：" + "；".join(
                f"{t['fund_type']} {format_pct(t.get('median_return'))}" for t in analysis["leaders"]))
        if analysis.get("laggards"):
            st.write("类型中位涨幅落后：" + "；".join(
                f"{t['fund_type']} {format_pct(t.get('median_return'))}" for t in analysis["laggards"]))
        for w in analysis.get("warnings") or []:
            st.caption(f"注意：{w}")
    else:
        st.info(analysis.get("message") or "暂无市场分析数据。")

    if decision:
        reg = (decision.get("market_view") or {}).get("regime") or {}
        st.subheader("全市场中长期状态与类型轮动（全市场历史指标）")
        if reg.get("available"):
            st.info(f"{reg.get('regime_label')}（评分 {reg.get('regime_score')}）：{reg.get('explanation')}")
        rot_df = _type_rotation_table(decision)
        if not rot_df.empty:
            st.dataframe(rot_df, width="stretch", hide_index=True)
        else:
            st.caption("类型轮动表为空（等待全市场历史指标计算完成）。")
    elif metrics_status.get("history_rows") and not metrics_status.get("metrics_rows"):
        st.info("已抓取全市场历史净值，但尚未计算指标；可点击上方“重算全市场历史指标”或运行 "
                "`python scripts/run_market_agent.py compute-metrics`。")

    st.header(f"三、{STRATEGY_NAME}")
    if strategy_result:
        m = strategy_result["metrics"]
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("历史年化收益 CAGR", format_pct(m.get("cagr")),
                  delta=None, help=f"目标 {format_pct(TARGET_ANNUAL_RETURN)}；历史回测不代表未来")
        s2.metric("最大回撤", format_pct(m.get("max_drawdown")))
        s3.metric("年化波动率", format_pct(m.get("annualized_volatility")))
        s4.metric("夏普比率", "N/A" if m.get("sharpe_ratio") is None else f"{m['sharpe_ratio']:.3f}")
        s5, s6, s7, s8 = st.columns(4)
        s5.metric("累计收益", format_pct(m.get("total_return")))
        s6.metric("Calmar", "N/A" if m.get("calmar_ratio") is None else f"{m['calmar_ratio']:.2f}")
        s7.metric("年均单边换手", f"{m.get('turnover_per_year')} 倍")
        s8.metric("单边成本假设", format_pct(m.get("cost_assumption_one_way")))
        st.caption(
            f"回测区间：{strategy_result['start_date']} ~ {strategy_result['end_date']}"
            f"（{m.get('years')} 年）；{cost_sensitivity_text(strategy_result)}。"
            "8% 是研究目标而非收益保证；历史回测不预示未来表现。"
        )
        curve = _curve_df(strategy_result)
        if not curve.empty:
            st.subheader("策略历史净值曲线（起点=1.0）")
            st.line_chart(curve.set_index("日期"))
        tab1, tab2, tab3, tab4 = st.tabs(["当前目标配置", "年度收益", "基准与成本敏感性", "策略规则"])
        with tab1:
            tdf = _target_table(target)
            if not tdf.empty:
                st.dataframe(tdf, width="stretch", hide_index=True)
            else:
                st.info("暂无目标配置。")
            if target and target.get("warnings"):
                for w in target["warnings"]:
                    st.warning(w)
            if target and target.get("available"):
                st.caption(
                    f"当前研究目标配置截至 {target.get('as_of')}：风险资产目标仓位 "
                    f"{format_pct(target.get('risk_asset_weight'), 1)}，"
                    f"债券防御仓位 {format_pct(target.get('defensive_weight'), 1)}。"
                )
        with tab2:
            yr = m.get("yearly_returns") or {}
            if yr:
                yr_df = pd.DataFrame([
                    {"年度": y, "策略收益(%)": round(float(yr[y]) * 100, 2)} for y in sorted(yr)
                ])
                st.dataframe(yr_df, width="stretch", hide_index=True)
                st.caption("首年 2016 为自 2016-01-04 起的部分年度。")
        with tab3:
            bm = strategy_result.get("benchmarks") or {}
            if bm:
                bm_rows = [
                    {"基准": v.get("label"), "年化收益(%)": round(float(v.get("cagr") or 0) * 100, 2),
                     "最大回撤(%)": round(float(v.get("max_drawdown") or 0) * 100, 2),
                     "年化波动(%)": round(float(v.get("annualized_volatility") or 0) * 100, 2),
                     "夏普": v.get("sharpe_ratio")}
                    for v in bm.values()
                ]
                st.write("基准对比")
                st.dataframe(pd.DataFrame(bm_rows), width="stretch", hide_index=True)
            sens = strategy_result.get("cost_sensitivity") or {}
            if sens:
                sens_rows = [
                    {"单边成本假设(%)": round(float(k) * 100, 2),
                     "年化收益(%)": round(float(v.get("cagr") or 0) * 100, 2),
                     "最大回撤(%)": round(float(v.get("max_drawdown") or 0) * 100, 2),
                     "夏普": v.get("sharpe_ratio")}
                    for k, v in sorted(sens.items())
                ]
                st.write("成本敏感性")
                st.dataframe(pd.DataFrame(sens_rows), width="stretch", hide_index=True)
        with tab4:
            rules = strategy_result.get("rules") or {}
            st.write(f"- 信号规则：{rules.get('signal_rule')}")
            st.write(f"- 调仓规则：{rules.get('rebalance_rule')}")
            st.write(f"- 收益口径：{rules.get('return_basis')}")
            st.write(f"- 目标说明：{rules.get('target_note')}")
            cand_df = pd.DataFrame([
                {"代码": c["fund_code"], "名称": c["fund_name"], "资产类别": c["asset_class"],
                 "角色": c["role"], "基准权重(%)": round(float(c["base_weight"]) * 100, 1),
                 "防御资产": c["defensive"]}
                for c in rules.get("candidates") or []
            ])
            if not cand_df.empty:
                st.dataframe(cand_df, width="stretch", hide_index=True)
    elif context.get("strategy_error"):
        st.error(f"策略回测失败：{context['strategy_error']}")
    else:
        st.info(
            "尚无策略候选历史。请点击上方“刷新策略候选历史”按钮，或运行 "
            "`python scripts/run_market_agent.py refresh-strategy`。"
        )

    st.subheader("全市场决策选基（研究沙盒）")
    if decision:
        dec_target = decision.get("target_portfolio") or {}
        if dec_target.get("available"):
            dec_df = _decision_target_table(decision)
            if not dec_df.empty:
                st.dataframe(dec_df, width="stretch", hide_index=True)
            risk = decision.get("portfolio_risk") or {}
            if risk.get("available"):
                st.caption(
                    f"目标组合历史风险（{risk.get('start_date')} ~ {risk.get('end_date')}）：年化 "
                    f"{format_pct(risk.get('cagr'))}；最大回撤 {format_pct(risk.get('max_drawdown'))}；"
                    f"年化波动 {format_pct(risk.get('annualized_volatility'))}；夏普 {risk.get('sharpe_ratio')}；"
                    f"情景压力估算 {format_pct((risk.get('stress_test') or {}).get('portfolio_impact'))}")
            goal = decision.get("goal_assessment") or {}
            if goal:
                st.caption(
                    f"目标评估：目标 {format_pct(goal.get('target_annual_return'))}，历史参考回测 "
                    f"{format_pct(goal.get('reference_backtest_cagr'))}（{goal.get('status')}）。")
            for w in decision.get("warnings") or []:
                st.caption(f"提示：{w}")
            with st.expander("查看全市场决策研究报告 Markdown"):
                st.markdown(render_decision_markdown(decision))
        else:
            st.info(dec_target.get("message") or "全市场决策目标组合不可用。")
    else:
        st.info(
            "尚无全市场历史指标，无法生成全市场选基决策。请先运行全量历史抓取（"
            "`python scripts/run_market_agent.py ingest-history`）并计算指标（compute-metrics），"
            "或等待页面顶部“重算全市场历史指标”。"
        )

    st.header("四、Agent 问答与持仓诊断")
    st.caption(
        "示例问题：“今天市场什么状态？哪些类型涨得好？”、“8% 策略怎么配置？回测和回撤如何？”、"
        "“现在全市场决策方案是什么？”、“近3年收益最高的股票基金前10”、"
        "“对比 110020 和 000051”、“查一下 000216”；或在下方粘贴持仓 JSON 做偏离诊断。"
    )
    question = st.text_input(
        "向 Agent 提问",
        value="",
        placeholder="例如：今天市场什么状态？ / 8% 策略怎么配置？ / 查一下 000216",
        key="ma_question",
    )
    holdings_text = st.text_area(
        "持仓 JSON（可选；代码→权重或金额，自动归一化）",
        value="",
        height=100,
        placeholder='{"110020": 0.5, "000015": 0.5}',
        key="ma_holdings",
    )
    ask_col, diag_col, _sp2 = st.columns([1.2, 1.2, 4.6])
    with ask_col:
        run_ask = st.button("运行 Agent 问答", key="ma_ask")
    with diag_col:
        run_diag = st.button("仅做持仓诊断", key="ma_diag")
    if run_ask:
        try:
            result = answer_question(
                question or "今天市场什么状态？",
                market_db_path=market_db_path,
                formal_db_path=formal_db_path,
                holdings=holdings_text.strip() or None,
                strategy_result=strategy_result,
            )
            st.markdown(result.get("answer") or "")
            with st.expander("Agent 结构化结果 JSON"):
                st.code(json.dumps(result.get("data") or {}, ensure_ascii=False, indent=2, default=str))
        except Exception as exc:
            st.error(f"Agent 问答失败：{type(exc).__name__}: {exc}")
    if run_diag:
        if not holdings_text.strip():
            st.warning("请在持仓 JSON 输入框中填写持仓，例如 {\"110020\": 0.5, \"000015\": 0.5}。")
        else:
            try:
                diag = diagnose_holdings(
                    holdings_text.strip(),
                    market_db_path=market_db_path,
                    formal_db_path=formal_db_path,
                    target_portfolio=target,
                )
                st.markdown(render_holdings_markdown(diag))
                st.dataframe(pd.DataFrame(diag.get("deviation_rows") or []),
                             width="stretch", hide_index=True)
            except Exception as exc:
                st.error(f"持仓诊断失败：{type(exc).__name__}: {exc}")

    st.header("五、每日研究简报与下载")
    if brief:
        md_text = brief.get("markdown") or ""
        json_text = json.dumps(brief.get("payload") or {}, ensure_ascii=False, indent=2, default=str)
        d1, d2 = st.columns(2)
        d1.download_button(
            "下载每日简报 Markdown", data=md_text,
            file_name=f"daily_brief_{brief.get('brief_date')}.md",
            mime="text/markdown", key="ma_dl_md",
        )
        d2.download_button(
            "下载每日简报 JSON", data=json_text,
            file_name=f"daily_brief_{brief.get('brief_date')}.json",
            mime="application/json", key="ma_dl_json",
        )
        with st.expander("查看每日简报正文"):
            st.markdown(md_text)
    elif context.get("brief_error"):
        st.warning(f"每日简报生成失败：{context['brief_error']}")
    else:
        st.info("暂无每日简报数据。")

    st.caption(SANDBOX_NOTICE)


if __name__ == "__main__":
    main()

