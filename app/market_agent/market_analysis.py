"""W25 全市场快照分析、市场状态判断与每日研究简报。"""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote

from app.market_agent.store import (
    _table_exists,
    default_formal_db_path,
    default_market_db_path,
    get_latest_snapshot,
    load_strategy_history,
    save_agent_brief,
)
from app.market_agent.strategy import (
    CANDIDATES,
    DEFENSIVE_CODE,
    STRATEGY_ID,
    STRATEGY_NAME,
    TARGET_ANNUAL_RETURN,
    build_target_portfolio,
    cost_sensitivity_text,
    run_backtest_8pct,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    MarketAgentError,
    format_pct,
    now_iso,
)

REGIME_LABELS = {
    "risk_on": "偏强 / 风险偏好较高（单日截面）",
    "neutral": "中性 / 分化（单日截面）",
    "risk_off": "偏弱 / 风险偏好较低（单日截面）",
    "unknown": "unknown（有效涨跌数据不足）",
}


def _load_formal_context(formal_db_path: Path | str | None = None) -> dict[str, Any]:
    path = Path(formal_db_path).expanduser().resolve() if formal_db_path else default_formal_db_path()
    if not path.exists():
        return {"available": False, "database_path": str(path), "note": "正式研究库不存在"}
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA query_only = ON")
    except sqlite3.Error as exc:
        return {"available": False, "database_path": str(path), "note": f"正式库只读打开失败: {exc}"}
    try:
        out: dict[str, Any] = {"available": True, "database_path": str(path)}

        def one(sql: str) -> tuple[Any, ...] | None:
            try:
                row = conn.execute(sql).fetchone()
                return tuple(row) if row is not None else None
            except sqlite3.Error:
                return None

        nav = one("SELECT MAX(nav_date), COUNT(*) FROM fund_nav_daily WHERE nav_kind='net_value'")
        out["latest_nav_date"] = nav[0] if nav else None
        out["nav_rows"] = int(nav[1]) if nav and nav[1] is not None else 0
        count_master = one("SELECT COUNT(*) FROM fund_master")
        count_sc = one("SELECT COUNT(*) FROM fund_share_classes")
        count_etf = one("SELECT COUNT(*), MAX(trade_date) FROM etf_daily_prices")
        count_index = one("SELECT COUNT(*), MAX(trade_date) FROM index_daily")
        count_rules = one("SELECT COUNT(*) FROM fund_fee_rules WHERE fee_type IN ('purchase','redemption')")
        out["fund_master_count"] = int(count_master[0]) if count_master else 0
        out["share_class_count"] = int(count_sc[0]) if count_sc else 0
        out["fee_rule_rows"] = int(count_rules[0]) if count_rules else 0
        out["etf_daily_rows"] = int(count_etf[0]) if count_etf else 0
        out["etf_latest_trade_date"] = count_etf[1] if count_etf else None
        out["index_daily_rows"] = int(count_index[0]) if count_index else 0
        out["index_latest_trade_date"] = count_index[1] if count_index else None
        return out
    finally:
        conn.close()


def _breadth_regime(stats: Mapping[str, Any]) -> tuple[str, str]:
    return_count = int(stats.get("return_count") or 0)
    if return_count <= 0:
        return "unknown", REGIME_LABELS["unknown"]
    up_ratio = stats.get("up_ratio")
    median_ret = stats.get("median_return")
    if up_ratio is None or median_ret is None:
        return "unknown", REGIME_LABELS["unknown"]
    up_ratio = float(up_ratio)
    median_ret = float(median_ret)
    if up_ratio >= 0.60 and median_ret >= 0.001:
        return "risk_on", REGIME_LABELS["risk_on"]
    if up_ratio <= 0.40 or median_ret <= -0.002:
        return "risk_off", REGIME_LABELS["risk_off"]
    return "neutral", REGIME_LABELS["neutral"]


def analyze_market(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
    snapshot_date: str | None = None,
    target_portfolio: Mapping[str, Any] | None = None,
    min_type_return_count: int = 10,
) -> dict[str, Any]:
    """基于最新全市场快照做市场宽度、风格与申赎分析。"""
    latest = get_latest_snapshot(market_db_path, snapshot_date=snapshot_date)
    formal = _load_formal_context(formal_db_path)
    if latest is None:
        return {
            "available": False,
            "message": "尚无全市场快照数据；请运行 scripts/run_market_agent.py refresh-universe 刷新全市场快照。",
            "formal_context": formal,
            "regime": "unknown",
            "regime_label": REGIME_LABELS["unknown"],
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
            "disclaimer": RESEARCH_DISCLAIMER,
        }
    stats = latest["stats"]
    regime, regime_label = _breadth_regime(stats)
    up_ratio = stats.get("up_ratio")
    type_summary = list(stats.get("type_summary") or [])
    top_types = type_summary[:10]
    valid_type_rows = [
        t for t in type_summary
        if (t.get("return_count") or 0) >= int(min_type_return_count)
        and t.get("median_return") is not None
    ]
    leaders = sorted(valid_type_rows, key=lambda t: float(t["median_return"]), reverse=True)[:5]
    laggards = sorted(valid_type_rows, key=lambda t: float(t["median_return"]))[:5]

    total = int(stats.get("total") or latest.get("snapshot_total") or 0)
    purchase = stats.get("purchase_state_counts") or {}
    redeem = stats.get("redeem_state_counts") or {}
    purchase_allowed = int(stats.get("purchase_allowed_count") or 0)
    redeem_allowed = int(stats.get("redeem_allowed_count") or 0)
    summary_parts = [
        f"截至 {latest['snapshot_date']}，全市场基金清单 {latest['universe_total']:,} 只，"
        f"获取到净值快照 {latest['snapshot_total']:,} 只（有效净值 {latest['valid_nav_total']:,} 只）。",
        f"当日有涨跌数据的 {int(stats.get('return_count') or 0):,} 只基金中，"
        f"上涨 {int(stats.get('up_count') or 0):,} 只、下跌 {int(stats.get('down_count') or 0):,} 只、"
        f"平盘 {int(stats.get('flat_count') or 0):,} 只；上涨占比 {format_pct(up_ratio, 1)}，"
        f"中位日涨跌 {format_pct(stats.get('median_return'))}，"
        f"均值 {format_pct(stats.get('avg_return'))}。",
        f"申购状态：开放 {purchase.get('open', 0):,} 只、限大额 {purchase.get('limited', 0):,} 只、"
        f"暂停 {purchase.get('suspended', 0):,} 只、unknown {purchase.get('unknown', 0):,} 只；"
        f"申购可办理（开放+限大额）{purchase_allowed:,} 只（占快照 {format_pct(purchase_allowed / total if total else None, 1)}）。",
        f"赎回状态：开放 {redeem.get('open', 0):,} 只、限大额 {redeem.get('limited', 0):,} 只、"
        f"暂停 {redeem.get('suspended', 0):,} 只；赎回可办理 {redeem_allowed:,} 只。",
        f"单日截面市场状态：{regime_label}。注意：单日涨跌宽度波动较大，不能单独作为中期趋势依据。",
    ]
    if formal.get("available"):
        summary_parts.append(
            f"深度研究库（正式库只读）覆盖 {formal.get('fund_master_count', 0)} 只基金 / "
            f"{formal.get('share_class_count', 0)} 个份额，最新净值日期 {formal.get('latest_nav_date') or 'unknown'}；"
            f"ETF 行情最新日期 {formal.get('etf_latest_trade_date') or 'unknown'}，"
            f"与全市场快照日期可能不同，未用于当日市场判断。"
        )
    strategy_link = None
    if target_portfolio:
        strategy_link = {
            "as_of": target_portfolio.get("as_of"),
            "strategy_id": target_portfolio.get("strategy_id"),
            "risk_asset_weight": target_portfolio.get("risk_asset_weight"),
            "defensive_weight": target_portfolio.get("defensive_weight"),
            "active_assets": [
                c["fund_code"] for c in target_portfolio.get("constituents", []) if c.get("active")
            ],
        }
    return {
        "available": True,
        "snapshot_date": latest["snapshot_date"],
        "fetched_at": latest["fetched_at"],
        "source": latest["source"],
        "universe_total": latest["universe_total"],
        "snapshot_total": latest["snapshot_total"],
        "valid_nav_total": latest["valid_nav_total"],
        "stats": stats,
        "regime": regime,
        "regime_label": regime_label,
        "breadth": {
            "return_count": stats.get("return_count"),
            "up_count": stats.get("up_count"),
            "down_count": stats.get("down_count"),
            "flat_count": stats.get("flat_count"),
            "up_ratio": up_ratio,
            "median_return": stats.get("median_return"),
            "avg_return": stats.get("avg_return"),
        },
        "trade_status": {
            "purchase_state_counts": purchase,
            "redeem_state_counts": redeem,
            "purchase_allowed_count": purchase_allowed,
            "redeem_allowed_count": redeem_allowed,
            "purchase_allowed_ratio": round(purchase_allowed / total, 6) if total else None,
            "redeem_allowed_ratio": round(redeem_allowed / total, 6) if total else None,
        },
        "top_types": top_types,
        "leaders": leaders,
        "laggards": laggards,
        "top_gainers": stats.get("top_gainers") or [],
        "top_losers": stats.get("top_losers") or [],
        "formal_context": formal,
        "strategy_link": strategy_link,
        "summary_text": "".join(summary_parts),
        "warnings": [
            "全市场快照为单日截面数据，不能代表基金长期业绩或未来收益。",
            "不同基金净值披露存在 T+0/T+1 差异，QDII/部分新基金可能缺少最新净值。",
        ],
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


def build_daily_brief(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
    strategy_result: Mapping[str, Any] | None = None,
    target_portfolio: Mapping[str, Any] | None = None,
    brief_date: str | None = None,
    generated_at: str | None = None,
    save_to_db: bool = True,
) -> dict[str, Any]:
    """生成每日市场研究简报（Markdown + JSON）。"""
    if strategy_result is None:
        try:
            _meta, histories = load_strategy_history(market_db_path)
            if histories:
                strategy_result = run_backtest_8pct(
                    histories=histories, market_db_path=market_db_path,
                    formal_db_path=formal_db_path, include_curve=False,
                )
        except (MarketAgentError, OSError, ValueError):
            strategy_result = None
    if target_portfolio is None and strategy_result is not None:
        target_portfolio = strategy_result.get("target_portfolio")
    if target_portfolio is None:
        try:
            target_portfolio = build_target_portfolio(
                market_db_path, formal_db_path=formal_db_path,
            )
        except (MarketAgentError, OSError, ValueError):
            target_portfolio = None
    analysis = analyze_market(
        market_db_path, formal_db_path=formal_db_path, target_portfolio=target_portfolio,
    )
    day = brief_date or analysis.get("snapshot_date") or date.today().isoformat()
    ts = generated_at or now_iso()
    strategy_summary: dict[str, Any] | None = None
    if strategy_result is not None:
        strategy_summary = {
            "strategy_id": strategy_result.get("strategy_id"),
            "strategy_name": strategy_result.get("strategy_name"),
            "start_date": strategy_result.get("start_date"),
            "end_date": strategy_result.get("end_date"),
            "metrics": strategy_result.get("metrics"),
            "benchmarks": strategy_result.get("benchmarks"),
            "cost_sensitivity": strategy_result.get("cost_sensitivity"),
            "rules": strategy_result.get("rules"),
            "target_weights": strategy_result.get("target_weights"),
        }
    payload: dict[str, Any] = {
        "brief_date": day,
        "generated_at": ts,
        "market_analysis": analysis,
        "strategy_summary": strategy_summary,
        "target_portfolio": target_portfolio if isinstance(target_portfolio, Mapping) else None,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }
    decision_payload = None
    try:
        from app.market_agent.analytics import get_metrics_status
        if get_metrics_status(market_db_path).get("metrics_rows"):
            from app.market_agent.decision import build_decision
            decision_payload = build_decision(
                market_db_path, reference_strategy_result=strategy_result,
            )
    except (MarketAgentError, OSError, ValueError, sqlite3.Error):
        decision_payload = None
    payload["decision"] = decision_payload
    markdown = render_brief_markdown(payload)
    payload["markdown_length"] = len(markdown)
    saved = False
    if save_to_db:
        try:
            save_agent_brief(
                market_db_path, day, payload, markdown,
                generated_at=ts, formal_db_path=formal_db_path,
            )
            saved = True
        except (MarketAgentError, sqlite3.Error):
            saved = False
    return {"brief_date": day, "payload": payload, "markdown": markdown, "saved": saved}


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(str(h) for h in headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def render_brief_markdown(payload: Mapping[str, Any]) -> str:
    analysis = payload.get("market_analysis") or {}
    strat = payload.get("strategy_summary") or {}
    target = payload.get("target_portfolio") or {}
    day = payload.get("brief_date") or ""
    lines: list[str] = [
        f"# 市场分析与决策研究简报（{day}）",
        "",
        "> 研究沙盒输出（research_only=True，is_formal_advice=False）：仅用于历史数据研究与学习，"
        "不构成任何正式投资建议或收益承诺，不提供交易指令。",
        "",
    ]
    lines.append("## 一、全市场覆盖与当日快照")
    if not analysis.get("available"):
        lines.append(f"- {analysis.get('message') or '暂无全市场快照数据。'}")
    else:
        lines.extend([
            f"- 数据日期：{analysis.get('snapshot_date')}（抓取时间 {analysis.get('fetched_at')}）",
            f"- 全市场基金清单：{int(analysis.get('universe_total') or 0):,} 只",
            f"- 净值快照覆盖：{int(analysis.get('snapshot_total') or 0):,} 只"
            f"（有效单位净值 {int(analysis.get('valid_nav_total') or 0):,} 只）",
            "",
            "## 二、市场宽度与状态",
            f"- 状态判断（单日截面）：{analysis.get('regime_label')}",
            f"- 上涨 / 下跌 / 平盘：{int(analysis['breadth'].get('up_count') or 0):,} / "
            f"{int(analysis['breadth'].get('down_count') or 0):,} / "
            f"{int(analysis['breadth'].get('flat_count') or 0):,}"
            f"（上涨占比 {format_pct(analysis['breadth'].get('up_ratio'), 1)}）",
            f"- 全市场中位日涨跌：{format_pct(analysis['breadth'].get('median_return'))}；"
            f"均值：{format_pct(analysis['breadth'].get('avg_return'))}",
            "",
            "### 各类型基金（按数量前 10）",
        ])
        type_rows = []
        for t in analysis.get("top_types") or []:
            pc = t.get("purchase_state_counts") or {}
            allowed = int(t.get("purchase_allowed_count") or 0)
            type_rows.append([
                t.get("fund_type"), f"{int(t.get('fund_count') or 0):,}",
                f"{int(t.get('return_count') or 0):,}",
                f"{int(t.get('up_count') or 0):,}", f"{int(t.get('down_count') or 0):,}",
                format_pct(t.get("median_return")), f"{allowed:,}",
            ])
        lines.append(_md_table(
            ["类型", "基金数", "有涨跌数据", "上涨", "下跌", "中位涨跌幅", "申购可办理"],
            type_rows,
        ))
        lines.append("")
        lines.append("### 类型涨跌领先 / 落后（仅统计有涨跌数据≥10只的类型）")
        lead_rows = [[t.get("fund_type"), f"{int(t.get('fund_count') or 0):,}",
                      format_pct(t.get("median_return"))] for t in analysis.get("leaders") or []]
        lag_rows = [[t.get("fund_type"), f"{int(t.get('fund_count') or 0):,}",
                     format_pct(t.get("median_return"))] for t in analysis.get("laggards") or []]
        lines.append("领先：")
        lines.append(_md_table(["类型", "基金数", "中位涨跌幅"], lead_rows) if lead_rows else "无足够数据")
        lines.append("")
        lines.append("落后：")
        lines.append(_md_table(["类型", "基金数", "中位涨跌幅"], lag_rows) if lag_rows else "无足够数据")
        lines.append("")
        trade = analysis.get("trade_status") or {}
        pcounts = trade.get("purchase_state_counts") or {}
        rcounts = trade.get("redeem_state_counts") or {}
        lines.extend([
            "## 三、申赎状态概览",
            f"- 申购：开放 {int(pcounts.get('open') or 0):,} 只，限大额 {int(pcounts.get('limited') or 0):,} 只，"
            f"暂停 {int(pcounts.get('suspended') or 0):,} 只，unknown {int(pcounts.get('unknown') or 0):,} 只；"
            f"申购可办理占比 {format_pct(trade.get('purchase_allowed_ratio'), 1)}",
            f"- 赎回：开放 {int(rcounts.get('open') or 0):,} 只，限大额 {int(rcounts.get('limited') or 0):,} 只，"
            f"暂停 {int(rcounts.get('suspended') or 0):,} 只，unknown {int(rcounts.get('unknown') or 0):,} 只；"
            f"赎回可办理占比 {format_pct(trade.get('redeem_allowed_ratio'), 1)}",
            "",
        ])
        formal = analysis.get("formal_context") or {}
        if formal.get("available"):
            lines.extend([
                "## 四、深度研究库覆盖（只读）",
                f"- 正式库：{formal.get('fund_master_count')} 只基金 / {formal.get('share_class_count')} 个份额，"
                f"净值记录 {formal.get('nav_rows'):,} 条，最新净值日期 {formal.get('latest_nav_date')}",
                f"- 申购/赎回费用规则 {formal.get('fee_rule_rows'):,} 条；"
                f"ETF 行情最新日期 {formal.get('etf_latest_trade_date')}（{formal.get('etf_daily_rows'):,} 条，可能滞后于全市场快照）；"
                f"指数行情最新日期 {formal.get('index_latest_trade_date')}",
                "",
            ])
    lines.append("## 五、8%目标·全球多资产趋势策略")
    if strat and strat.get("metrics"):
        m = strat["metrics"]
        excess = m.get("excess_vs_target")
        excess_text = "0.00%" if excess is not None and abs(float(excess)) < 0.00005 else format_pct(excess, 3)
        lines.extend([
            f"- 策略标识：{strat.get('strategy_id')}（{strat.get('strategy_name')}）",
            f"- 回测区间：{strat.get('start_date')} 至 {strat.get('end_date')}（{m.get('years')} 年）",
            f"- 历史年化收益（CAGR）：**{format_pct(m.get('cagr'))}**；目标 {format_pct(TARGET_ANNUAL_RETURN)}；"
            f"目标差 {excess_text}",
            f"- 累计收益：{format_pct(m.get('total_return'))}；最大回撤：{format_pct(m.get('max_drawdown'))}；"
            f"年化波动：{format_pct(m.get('annualized_volatility'))}",
            f"- 夏普比率（无风险利率 {format_pct(m.get('risk_free_rate'))}）：{m.get('sharpe_ratio')}；"
            f"Calmar：{m.get('calmar_ratio')}",
            f"- 年均单边换手：{m.get('turnover_per_year')} 倍；成本假设单边 {format_pct(m.get('cost_assumption_one_way'))}；"
            f"成本敏感性：{cost_sensitivity_text(strat)}",
            f"- 基准对比：60/40 股债年化 {format_pct((strat.get('benchmarks') or {}).get('static_60_40', {}).get('cagr'))}；"
            f"100% 沪深300 年化 {format_pct((strat.get('benchmarks') or {}).get('csi300_100', {}).get('cagr'))}",
            "",
            "### 年度收益（首年 2016 为自 2016-01-04 起的部分年度）",
        ])
        yr = m.get("yearly_returns") or {}
        lines.append(_md_table(
            ["年度", "策略收益"],
            [[str(y), format_pct(yr[y])] for y in sorted(yr)],
        ))
        rules = strat.get("rules") or {}
        lines.extend([
            "",
            "### 策略规则",
            f"- {rules.get('signal_rule')}",
            f"- {rules.get('rebalance_rule')}；成本按成交额单边 {format_pct(rules.get('cost_assumption_one_way'))}。",
            f"- 收益口径：{rules.get('return_basis')}。",
            f"- {rules.get('target_note')}",
            "",
        ])
    else:
        lines.extend([
            "- 尚无策略回测结果；请先运行 refresh-strategy 与 backtest-8pct。",
            "",
        ])
    if target and target.get("available"):
        lines.append(f"### 当前研究目标配置（截至 {target.get('as_of')}）")
        rows = []
        for c in target.get("constituents") or []:
            rows.append([
                c.get("fund_code"), c.get("fund_name"), c.get("asset_class"),
                format_pct(c.get("base_weight"), 1), c.get("signal_text"),
                format_pct(c.get("target_weight"), 1),
                f"{c.get('latest_unit_nav')}" if c.get("latest_unit_nav") is not None else "unknown",
                c.get("purchase_status") or "unknown",
            ])
        lines.append(_md_table(
            ["代码", "名称", "资产类别", "基准权重", "趋势信号", "目标权重", "最新净值", "申购状态"],
            rows,
        ))
        if target.get("warnings"):
            lines.append("")
            lines.append("可执行性提示：")
            for w in target["warnings"]:
                lines.append(f"- {w}")
        lines.append("")
    dec = payload.get("decision") or {}
    if dec:
        mv = dec.get("market_view") or {}
        reg = mv.get("regime") or {}
        target_dec = dec.get("target_portfolio") or {}
        risk = dec.get("portfolio_risk") or {}
        goal = dec.get("goal_assessment") or {}
        lines.extend([
            "## 六、全市场历史状态与决策选基（全市场历史指标）",
            f"- 中期状态：{reg.get('regime_label', 'unknown')}（评分 {reg.get('regime_score')}）；"
            f"{reg.get('explanation', '')}",
        ])
        if mv.get("type_rotation_leaders_1y"):
            lines.append("- 近1年类型中位收益领先：" + "；".join(
                f"{x['fund_type']} {format_pct(x.get('median_return_1y'))}"
                for x in mv["type_rotation_leaders_1y"][:5]))
        if mv.get("type_rotation_laggards_1y"):
            lines.append("- 近1年类型中位收益落后：" + "；".join(
                f"{x['fund_type']} {format_pct(x.get('median_return_1y'))}"
                for x in mv["type_rotation_laggards_1y"][:5]))
        dec_const = target_dec.get("constituents") or []
        if dec_const:
            lines.append("")
            lines.append(f"全市场决策目标组合（截至 {target_dec.get('as_of')}）：")
            dec_rows = []
            for c in dec_const:
                m = c.get("metrics") or {}
                dec_rows.append([
                    c.get("fund_code"), c.get("fund_name"), c.get("sleeve_name"),
                    c.get("signal_text"), format_pct(c.get("target_weight"), 1),
                    format_pct(m.get("return_1y")), format_pct(m.get("return_3y")),
                    format_pct(m.get("max_drawdown_3y")),
                    c.get("purchase_status") or "unknown",
                ])
            lines.append(_md_table(
                ["代码", "名称", "资产桶", "趋势信号", "目标权重", "近1年", "近3年", "最大回撤3年", "申购状态"],
                dec_rows,
            ))
        if risk.get("available"):
            lines.append(
                f"- 目标组合历史风险：年化 {format_pct(risk.get('cagr'))}，最大回撤 "
                f"{format_pct(risk.get('max_drawdown'))}，年化波动 "
                f"{format_pct(risk.get('annualized_volatility'))}，夏普 {risk.get('sharpe_ratio')}；"
                f"压力情景估算 {format_pct((risk.get('stress_test') or {}).get('portfolio_impact'))}")
        if goal:
            lines.append(
                f"- 目标评估：目标 {format_pct(goal.get('target_annual_return'))}，历史参考回测 "
                f"{format_pct(goal.get('reference_backtest_cagr'))}（{goal.get('status')}）。"
                f"{goal.get('note')}")
        lines.append("")
    lines.extend([
        "## 七、局限与声明",
        "- 全市场快照为单日截面；全市场历史净值与指标覆盖以历史抓取状态表为准，费率/持仓穿透仍仅覆盖正式研究库样本。",
        "- 全市场筛选基于当前存续基金历史（存在幸存者偏差）；策略历史参考回测仅基于 6 只代表基金固定样本，当前选基与回测样本不完全相同。",
        "- 策略历史回测受数据起点、费用假设、T+1 执行简化与历史风格影响；8% 是目标值而非收益保证，未来可能显著低于历史结果。",
        "- QDII 等基金存在额度限制与净值披露延迟；目标配置表会标注最新申赎状态，仅供研究参考。",
        "",
        "## 八、可以继续向 Agent 提问",
        "- “今天市场什么状态？哪些类型涨得好？”",
        "- “8% 策略怎么配置？历史回撤多大？成本敏感吗？”",
        "- “现在全市场决策 / 全市场选基方案是什么？”",
        "- “近3年收益最高的股票基金前10 / 最大回撤小于20%的指数基金”",
        "- “对比 110020 和 000051” / “查一下 000216”",
        "- 粘贴持仓 JSON（代码→权重）询问“我的持仓偏离目标多少？”",
        "",
        "---",
        RESEARCH_DISCLAIMER,
        "",
    ])
    return "\n".join(lines)


def save_brief_files(brief: Mapping[str, Any], output_dir: Path | str) -> dict[str, str]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    day = str(brief.get("brief_date") or date.today().isoformat())
    md_path = out_dir / f"daily_brief_{day}.md"
    json_path = out_dir / f"daily_brief_{day}.json"
    md_path.write_text(str(brief.get("markdown") or ""), encoding="utf-8")
    payload = brief.get("payload") or {}
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return {"markdown": str(md_path), "json": str(json_path)}
