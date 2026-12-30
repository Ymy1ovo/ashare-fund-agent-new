"""W25 投资研究决策 Agent：问答路由、单基金查询与持仓偏离诊断。

所有输出都是研究沙盒结论（research_only=True / is_formal_advice=False），
不输出正式交易指令，不承诺收益。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import quote

from app.market_agent.analytics import (
    compare_funds,
    get_fund_full_profile,
    get_market_regime,
    get_metrics_status,
    get_type_rotation,
    screen_funds,
)
from app.market_agent.decision import (
    build_decision,
    build_full_universe_target,
    render_decision_markdown,
)
from app.market_agent.market_analysis import (
    analyze_market,
    build_daily_brief,
    render_brief_markdown,
)
from app.market_agent.store import (
    _table_exists,
    default_formal_db_path,
    get_fund_by_code,
    get_latest_snapshot,
    load_strategy_history,
)
from app.market_agent.strategy import (
    CANDIDATE_BY_CODE,
    CANDIDATES,
    DEFENSIVE_CODE,
    STRATEGY_ID,
    STRATEGY_NAME,
    TARGET_ANNUAL_RETURN,
    build_target_portfolio,
    compute_signals,
    cost_sensitivity_text,
    run_backtest_8pct,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    MarketAgentError,
    clean_text,
    format_pct,
    normalize_code,
    parse_number,
)

CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(str(h) for h in headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(lines)


def _parse_holdings(holdings: Any) -> dict[str, float] | None:
    if holdings is None:
        return None
    if isinstance(holdings, str):
        text = holdings.strip()
        if not text:
            return None
        try:
            holdings = json.loads(text)
        except Exception as exc:
            pairs = re.findall(r"(?<!\d)(\d{6})\s*[:=：]\s*([0-9]+(?:\.[0-9]+)?)", text)
            if pairs:
                holdings = {code: float(weight) for code, weight in pairs}
            else:
                raise MarketAgentError(f"持仓 JSON 解析失败: {exc}") from exc
    raw: dict[str, float] = {}
    if isinstance(holdings, Mapping):
        items = list(holdings.items())
        for raw_code, raw_weight in items:
            code = normalize_code(raw_code)
            if code is None:
                raise MarketAgentError(f"持仓代码非法: {raw_code!r}")
            weight = parse_number(raw_weight)
            if weight is None or weight < 0:
                raise MarketAgentError(f"持仓权重非法: {raw_code}={raw_weight!r}")
            raw[code] = raw.get(code, 0.0) + weight
    elif isinstance(holdings, Sequence) and not isinstance(holdings, (str, bytes)):
        for idx, item in enumerate(holdings):
            if not isinstance(item, Mapping):
                raise MarketAgentError(f"持仓列表第 {idx + 1} 项必须是对象")
            raw_code = item.get("fund_code") or item.get("code") or item.get("基金代码")
            code = normalize_code(raw_code)
            if code is None:
                raise MarketAgentError(f"持仓第 {idx + 1} 项代码非法: {raw_code!r}")
            raw_weight = item.get("weight", item.get("weight_pct", item.get("amount")))
            weight = parse_number(raw_weight)
            if weight is None or weight < 0:
                raise MarketAgentError(f"持仓第 {idx + 1} 项权重非法: {raw_weight!r}")
            raw[code] = raw.get(code, 0.0) + weight
    else:
        raise MarketAgentError("holdings 必须是 code->weight 映射、对象列表或 JSON 字符串")
    total = sum(raw.values())
    if total <= 0:
        raise MarketAgentError("持仓权重合计必须大于0")
    return {code: w / total for code, w in raw.items() if w > 0}


def _query_formal_fund_detail(code: str, formal_db_path: Path | str | None) -> dict[str, Any] | None:
    path = Path(formal_db_path).expanduser().resolve() if formal_db_path else default_formal_db_path()
    if not path.exists():
        return None
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA query_only = ON")
    except sqlite3.Error:
        return None
    try:
        if not (_table_exists(conn, "fund_share_classes") and _table_exists(conn, "fund_nav_daily")):
            return None
        sc = conn.execute(
            "SELECT share_class_id, fund_id, share_class_name FROM fund_share_classes "
            "WHERE share_class_code = ? ORDER BY is_primary DESC, share_class_id LIMIT 1",
            (code,),
        ).fetchone()
        if sc is None:
            return None
        share_id = int(sc["share_class_id"])
        name = clean_text(sc["share_class_name"])
        fund_type = None
        if _table_exists(conn, "fund_master"):
            try:
                m = conn.execute(
                    "SELECT fund_name, fund_type_l1, fund_type_l2, lifecycle_status "
                    "FROM fund_master WHERE fund_id = ?", (int(sc["fund_id"]),),
                ).fetchone()
                if m:
                    if clean_text(m["fund_name"]):
                        name = clean_text(m["fund_name"])
                    fund_type = clean_text(m["fund_type_l1"]) or clean_text(m["fund_type_l2"])
            except sqlite3.Error:
                pass
        nav = conn.execute(
            "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily "
            "WHERE share_class_id = ? AND nav_kind='net_value' AND unit_nav IS NOT NULL "
            "ORDER BY nav_date DESC LIMIT 1", (share_id,),
        ).fetchone()
        agg = conn.execute(
            "SELECT COUNT(*), MIN(nav_date), MAX(nav_date) FROM fund_nav_daily "
            "WHERE share_class_id = ? AND nav_kind='net_value' AND unit_nav IS NOT NULL",
            (share_id,),
        ).fetchone()
        fee_rows = 0
        if _table_exists(conn, "fund_fee_rules"):
            try:
                fee_rows = int(conn.execute(
                    "SELECT COUNT(*) FROM fund_fee_rules WHERE share_class_id = ? "
                    "AND fee_type IN ('purchase','redemption')", (share_id,),
                ).fetchone()[0])
            except sqlite3.Error:
                fee_rows = 0
        return {
            "available": True,
            "fund_code": code,
            "fund_name": name,
            "fund_type": fund_type,
            "latest_nav_date": nav["nav_date"] if nav else None,
            "latest_unit_nav": nav["unit_nav"] if nav else None,
            "latest_acc_nav": nav["acc_nav"] if nav else None,
            "nav_count": int(agg[0]) if agg else 0,
            "min_nav_date": agg[1] if agg else None,
            "max_nav_date": agg[2] if agg else None,
            "fee_rule_rows": fee_rows,
        }
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _candidate_signal_inline(code: str, histories: Mapping[str, Sequence[Mapping[str, Any]]] | None) -> dict[str, Any] | None:
    if not histories or code not in CANDIDATE_BY_CODE:
        return None
    signals = compute_signals(histories)
    for sig in signals:
        if sig["fund_code"] == code:
            return sig
    return None


def lookup_fund(
    code_or_name: str,
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    histories: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    target_portfolio: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """查询单只基金：全市场最新快照 + 正式深度研究库 + 策略候选状态。"""
    raw = clean_text(code_or_name)
    code = normalize_code(raw)
    snap = get_fund_by_code(market_db_path, code) if code else None
    formal = _query_formal_fund_detail(code, formal_db_path) if code else None
    profile = get_fund_full_profile(market_db_path, code) if code else None
    if code is None:
        # 支持按名称模糊查询
        from app.market_agent.store import search_funds
        matches = search_funds(market_db_path, query=raw, limit=10)
        return {
            "found": bool(matches),
            "mode": "name_search",
            "query": raw,
            "matches": matches,
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
            "disclaimer": RESEARCH_DISCLAIMER,
            "message": f"匹配到 {len(matches)} 只基金" if matches else "未找到匹配基金",
        }
    name = (snap or {}).get("fund_name") or (profile or {}).get("fund_name") or (formal or {}).get("fund_name") or CANDIDATE_BY_CODE.get(code, {}).get("fund_name")
    fund_type = (snap or {}).get("fund_type") or (profile or {}).get("fund_type") or (formal or {}).get("fund_type")
    candidate = CANDIDATE_BY_CODE.get(code)
    signal = _candidate_signal_inline(code, histories) if candidate else None
    target_weight = None
    if target_portfolio and target_portfolio.get("available"):
        target_weight = (target_portfolio.get("target_weights") or {}).get(code)
    found = bool(snap or formal or candidate or profile)
    data = {
        "found": found,
        "fund_code": code,
        "fund_name": name,
        "fund_type": fund_type,
        "market_snapshot": snap,
        "full_profile": profile,
        "formal_research": formal,
        "strategy_candidate": (
            {
                "asset_class": candidate.get("asset_class"),
                "role": candidate.get("role"),
                "base_weight": candidate.get("base_weight"),
                "signal": signal,
                "target_weight": target_weight,
            } if candidate else None
        ),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }
    if not found:
        data["answer"] = (
            f"未在最新全市场快照（{snap is not None}）或正式研究库中找到 6 位基金代码 `{code}`。"
            "请确认代码是否准确，或先刷新全市场快照。")
        return data
    lines = [f"### 基金查询：{code} {name or ''}".rstrip()]
    if snap:
        unit = snap.get("unit_nav")
        ret = snap.get("daily_return")
        lines.extend([
            f"- 全市场最新快照（{snap.get('snapshot_date')}）：类型 {snap.get('fund_type') or 'unknown'}；"
            f"单位净值 {unit if unit is not None else 'unknown'}；"
            f"累计净值 {snap.get('acc_nav') if snap.get('acc_nav') is not None else 'unknown'}；"
            f"日涨跌 {format_pct(ret)}",
            f"- 申赎状态：申购「{snap.get('purchase_status') or 'unknown'}」"
            f"（{snap.get('purchase_state')}），赎回「{snap.get('redeem_status') or 'unknown'}」"
            f"（{snap.get('redeem_state')}）；手续费 {snap.get('fee') or 'unknown'}",
        ])
    else:
        lines.append("- 全市场最新快照：未匹配到（可能为场内 ETF/非快照基金/新成立基金，或快照尚未刷新）")
    if formal and formal.get("available"):
        lines.append(
            f"- 正式深度研究库（只读）：最新净值日期 {formal.get('latest_nav_date') or 'unknown'}，"
            f"单位净值 {formal.get('latest_unit_nav') if formal.get('latest_unit_nav') is not None else 'unknown'}，"
            f"历史净值 {formal.get('nav_count')} 条（{formal.get('min_nav_date')} ~ {formal.get('max_nav_date')}），"
            f"已入库费用规则 {formal.get('fee_rule_rows')} 行")
    else:
        lines.append("- 正式深度研究库（只读）：不在 120 只深度样本内（未入库长期历史/费率规则）")
    if profile:
        lines.append(
            f"- 全市场历史分析（{profile.get('history_start')} ~ {profile.get('history_end')}，"
            f"{profile.get('history_rows')} 条）：近1月 {format_pct(profile.get('return_1m'))}，"
            f"近3月 {format_pct(profile.get('return_3m'))}，近6月 {format_pct(profile.get('return_6m'))}，"
            f"近1年 {format_pct(profile.get('return_1y'))}，近3年 {format_pct(profile.get('return_3y'))}，"
            f"近5年 {format_pct(profile.get('return_5y'))}")
        lines.append(
            f"- 风险指标：最大回撤1年/3年 {format_pct(profile.get('max_drawdown_1y'))}/"
            f"{format_pct(profile.get('max_drawdown_3y'))}；年化波动1年/3年 "
            f"{format_pct(profile.get('vol_1y'))}/{format_pct(profile.get('vol_3y'))}；"
            f"夏普1年/3年 {profile.get('sharpe_1y')}/{profile.get('sharpe_3y')}；"
            f"趋势状态 {profile.get('trend_state')}；综合评分 {profile.get('score_composite')}")
        if profile.get("type_return_3y_rank"):
            lines.append(
                f"- 同类型近3年收益排名：{profile['type_return_3y_rank']}/{profile['type_return_3y_total']}"
                f"（分位 {format_pct(profile.get('type_return_3y_percentile'), 1)}；仅历史统计，不代表未来）")
        if profile.get("quality_flag") and profile.get("quality_flag") != "ok":
            lines.append(
                f"- 数据质量提示：检测到 {profile.get('outlier_days', 0)} 个异常单日收益（|日涨跌|>25%），"
                "历史收益/回撤/评分可能失真，已默认从全市场筛选与决策选基中排除；请核查原始净值。")
    if candidate and histories and histories.get(code):
        hist_rows = histories[code]
        lines.append(
            f"- 策略历史（独立市场库）：{len(hist_rows)} 条总收益记录，"
            f"{hist_rows[0].get('trade_date')} ~ {hist_rows[-1].get('trade_date')}")
    if candidate and signal:
        lines.append(
            f"- 8%策略候选：{candidate.get('asset_class')}（{candidate.get('role')}），基准权重 "
            f"{format_pct(candidate.get('base_weight'), 1)}；当前信号：{signal.get('signal_text')}"
            f"（信号日 {signal.get('signal_date')}）；当前研究目标权重 "
            f"{format_pct(target_weight, 1) if target_weight is not None else '未计算'}")
    elif candidate:
        lines.append(
            f"- 8%策略候选：{candidate.get('asset_class')}（{candidate.get('role')}），基准权重 "
            f"{format_pct(candidate.get('base_weight'), 1)}")
    else:
        lines.append("- 8%策略候选：否（不在当前 6 只策略候选池内）")
    lines.extend([
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ])
    data["answer"] = "\n".join(lines)
    return data


def diagnose_holdings(
    holdings: Any,
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    target_portfolio: Mapping[str, Any] | None = None,
    deviation_tolerance: float = 0.05,
) -> dict[str, Any]:
    """对比用户持仓与 8% 策略当前研究目标权重，输出偏离与风险观察。"""
    weights = _parse_holdings(holdings)
    if not weights:
        raise MarketAgentError("未提供有效持仓（需包含至少 1 只基金及正权重）")
    if target_portfolio is None:
        target_portfolio = build_target_portfolio(market_db_path, formal_db_path=formal_db_path)
    target_weights = dict(target_portfolio.get("target_weights") or {}) if target_portfolio else {}
    target_constituents = {
        c["fund_code"]: c for c in (target_portfolio or {}).get("constituents", [])
    }
    all_codes = sorted(set(weights) | {c for c, w in target_weights.items() if w > 0})
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    asset_actual: dict[str, float] = {}
    asset_target: dict[str, float] = {}
    unknown_codes: list[str] = []
    for code in all_codes:
        actual = float(weights.get(code, 0.0))
        target = float(target_weights.get(code, 0.0))
        deviation = actual - target
        snap = get_fund_by_code(market_db_path, code)
        formal = _query_formal_fund_detail(code, formal_db_path)
        cand = CANDIDATE_BY_CODE.get(code)
        name = (snap or {}).get("fund_name") or (formal or {}).get("fund_name") or (cand or {}).get("fund_name") or code
        asset_class = (cand or {}).get("asset_class") or "其他/非策略候选"
        if snap is None and formal is None and cand is None:
            unknown_codes.append(code)
            name = f"{code}（未在快照/研究库匹配）"
            warnings.append(f"持仓代码 {code} 未在全市场快照与正式研究库中匹配，名称与状态标记 unknown。")
        purchase_state = (snap or {}).get("purchase_state") or "unknown"
        purchase_status = (snap or {}).get("purchase_status")
        redeem_status = (snap or {}).get("redeem_status")
        flags: list[str] = []
        if target <= 0 and actual > 0:
            flags.append("目标外持仓")
        elif actual <= 0 and target > 0:
            flags.append("当前未持有（目标内）")
        elif deviation > deviation_tolerance:
            flags.append("高于目标")
        elif deviation < -deviation_tolerance:
            flags.append("低于目标")
        else:
            flags.append("接近目标")
        if purchase_state == "suspended" and (actual > 0 or target > 0):
            warnings.append(
                f"{code} {name} 最新快照申购状态为「{purchase_status or '暂停'}」，实际/目标持仓可能影响可执行性。")
        elif purchase_state == "limited" and (actual > 0 or target > 0):
            warnings.append(
                f"{code} {name} 最新快照申购状态为「{purchase_status or '限大额'}」，可能受单日申购额度限制。")
        rows.append({
            "fund_code": code,
            "fund_name": name,
            "asset_class": asset_class,
            "actual_weight": round(actual, 6),
            "target_weight": round(target, 6),
            "deviation": round(deviation, 6),
            "abs_deviation": round(abs(deviation), 6),
            "flag": "；".join(flags),
            "latest_unit_nav": (snap or {}).get("unit_nav") or (formal or {}).get("latest_unit_nav"),
            "snapshot_date": (snap or {}).get("snapshot_date"),
            "purchase_status": purchase_status,
            "purchase_state": purchase_state,
            "redeem_status": redeem_status,
            "in_strategy_candidate": bool(cand),
        })
        asset_actual[asset_class] = asset_actual.get(asset_class, 0.0) + actual
        asset_target[asset_class] = asset_target.get(asset_class, 0.0) + target
    asset_mix = []
    for cls in sorted(set(asset_actual) | set(asset_target)):
        a = asset_actual.get(cls, 0.0)
        t = asset_target.get(cls, 0.0)
        asset_mix.append({
            "asset_class": cls,
            "actual_weight": round(a, 6),
            "target_weight": round(t, 6),
            "deviation": round(a - t, 6),
        })
    sorted_actual = sorted(weights.values(), reverse=True)
    top1 = sorted_actual[0] if sorted_actual else 0.0
    top3 = sum(sorted_actual[:3])
    hhi = sum(w * w for w in weights.values())
    concentration = {
        "fund_count": len(weights),
        "top1_weight": round(top1, 6),
        "top3_weight": round(top3, 6),
        "hhi": round(hhi, 6),
        "effective_n": round(1.0 / hhi, 2) if hhi > 0 else None,
    }
    if top1 > 0.5:
        warnings.append(f"单一基金实际权重 {top1 * 100:.1f}%，集中度较高。")
    if top3 > 0.8:
        warnings.append(f"前三大持仓合计 {top3 * 100:.1f}%，集中度较高。")
    max_dev = max((r["abs_deviation"] for r in rows), default=0.0)
    tolerance_pct = deviation_tolerance * 100
    target_strategy_name = (target_portfolio or {}).get("strategy_name") or "研究目标配置"
    target_strategy_id = (target_portfolio or {}).get("strategy_id")
    summary = (
        f"已分析 {len(weights)} 只持仓（归一化权重合计 100%），对比目标策略「{target_strategy_name}」当前目标配置 "
        f"{(target_portfolio or {}).get('as_of') or 'unknown'}：最大单项偏离 {max_dev * 100:.2f} 个百分点"
        f"（容差 {tolerance_pct:.1f} 个百分点）；单一基金最高权重 {top1 * 100:.1f}%，"
        f"前三大合计 {top3 * 100:.1f}%，有效持仓数 {concentration['effective_n']}。"
    )
    return {
        "available": True,
        "holdings": {k: round(v, 6) for k, v in weights.items()},
        "target_as_of": (target_portfolio or {}).get("as_of"),
        "target_strategy_id": target_strategy_id,
        "target_strategy_name": target_strategy_name,
        "target_weights": {k: round(float(v), 6) for k, v in target_weights.items()},
        "deviation_rows": rows,
        "asset_mix": asset_mix,
        "concentration": concentration,
        "unknown_codes": unknown_codes,
        "warnings": warnings,
        "summary_text": summary,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


def render_holdings_markdown(diag: Mapping[str, Any]) -> str:
    rows = diag.get("deviation_rows") or []
    lines = ["### 持仓偏离与风险观察", "", str(diag.get("summary_text") or ""), ""]
    table_rows = [
        [
            r["fund_code"], r["fund_name"], r["asset_class"],
            format_pct(r["actual_weight"], 1), format_pct(r["target_weight"], 1),
            f"{r['deviation'] * 100:+.2f} pp", r["flag"],
            r.get("purchase_status") or "unknown",
        ]
        for r in rows
    ]
    lines.append(_md_table(
        ["代码", "名称", "资产类别", "当前权重", "目标权重", "偏离", "观察标记", "申购状态"],
        table_rows,
    ))
    if diag.get("warnings"):
        lines.append("")
        lines.append("风险与可执行性提示：")
        for w in diag["warnings"]:
            lines.append(f"- {w}")
    lines.extend([
        "",
        f"说明：目标权重来自「{diag.get('target_strategy_name') or '研究目标配置'}」的当前信号（研究沙盒）；"
        "偏离阈值默认 5 个百分点，仅作研究观察，不构成交易指令。",
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ])
    return "\n".join(lines)


def _strip_curve(result: Mapping[str, Any]) -> dict[str, Any]:
    cleaned = dict(result)
    cleaned.pop("equity_curve", None)
    return cleaned


def compare_funds_answer(
    codes: Sequence[str],
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
) -> dict[str, Any]:
    unique: list[str] = []
    for raw in codes:
        c = normalize_code(raw)
        if c and c not in unique:
            unique.append(c)
    unique = unique[:5]
    profiles = compare_funds(market_db_path, unique)
    if not profiles:
        msg = "未找到可对比的基金历史指标；请确认代码或先完成全市场历史抓取与指标计算。"
        return {"answer": msg + f"\n\n> {RESEARCH_DISCLAIMER}",
                "data": {"codes": unique, "funds": []}}
    labels = [f"{p['fund_code']} {p.get('fund_name') or ''}".strip() for p in profiles]
    headers = ["指标"] + labels
    metrics_spec = [
        ("类型", lambda p: p.get("fund_type") or "unknown"),
        ("历史区间", lambda p: f"{p.get('history_start')} ~ {p.get('history_end')}（{p.get('history_rows')}条）"),
        ("最新净值", lambda p: p.get("latest_unit_nav") if p.get("latest_unit_nav") is not None else "unknown"),
        ("近1月", lambda p: format_pct(p.get("return_1m"))),
        ("近3月", lambda p: format_pct(p.get("return_3m"))),
        ("近6月", lambda p: format_pct(p.get("return_6m"))),
        ("近1年", lambda p: format_pct(p.get("return_1y"))),
        ("近3年", lambda p: format_pct(p.get("return_3y"))),
        ("近5年", lambda p: format_pct(p.get("return_5y"))),
        ("最大回撤1年", lambda p: format_pct(p.get("max_drawdown_1y"))),
        ("最大回撤3年", lambda p: format_pct(p.get("max_drawdown_3y"))),
        ("年化波动1年", lambda p: format_pct(p.get("vol_1y"))),
        ("夏普1年", lambda p: p.get("sharpe_1y")),
        ("夏普3年", lambda p: p.get("sharpe_3y")),
        ("趋势状态", lambda p: p.get("trend_state") or "unknown"),
        ("综合评分", lambda p: p.get("score_composite")),
        ("申购状态", lambda p: p.get("snapshot_purchase_status") or "unknown"),
        ("手续费", lambda p: p.get("snapshot_fee") or "unknown"),
    ]
    rows = [[name] + [fn(p) for p in profiles] for name, fn in metrics_spec]
    lines = [
        "### 基金对比（研究沙盒·全市场历史指标）",
        "",
        _md_table(headers, rows),
        "",
        "说明：指标基于历史净值总收益（含分红再投）计算；不同基金成立时间与风险水平不同，历史指标不代表未来。",
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ]
    return {"answer": "\n".join(lines), "data": {"codes": unique, "funds": profiles}}


def _parse_period_from_question(q: str) -> str:
    pairs = (
        ("5年", "return_5y"), ("五年", "return_5y"),
        ("3年", "return_3y"), ("三年", "return_3y"),
        ("半年", "return_6m"), ("6个月", "return_6m"), ("六个月", "return_6m"),
        ("3个月", "return_3m"), ("三个月", "return_3m"),
        ("1个月", "return_1m"), ("一个月", "return_1m"), ("近1月", "return_1m"),
        ("1年", "return_1y"), ("一年", "return_1y"),
    )
    for key, col in pairs:
        if key in q:
            return col
    return "return_1y"


def screen_funds_answer(
    question: str,
    *,
    market_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    status = get_metrics_status(market_db_path)
    if not status.get("metrics_rows"):
        return None
    q = question or ""
    period = _parse_period_from_question(q)
    fund_type_keyword = None
    name_keyword = None
    exclude_money = True
    upper = q.upper()
    if "黄金" in q or "金ETF" in q:
        name_keyword = "黄金"
    elif "红利" in q or "股息" in q:
        name_keyword = "红利"
    elif "QDII" in upper:
        fund_type_keyword = "QDII"
    elif "海外" in q:
        fund_type_keyword = "海外"
    elif "股票" in q:
        fund_type_keyword = "股票"
    elif "指数" in q:
        fund_type_keyword = "指数型"
    elif "混合" in q:
        fund_type_keyword = "混合型"
    elif "债券" in q or "纯债" in q:
        fund_type_keyword = "债券型"
    elif "FOF" in upper:
        fund_type_keyword = "FOF"
    elif "货币" in q:
        fund_type_keyword = "货币型"
        exclude_money = False
    order_by = period
    descending = True
    md_period = "max_drawdown_3y"
    if "回撤" in q and any(k in q for k in ("最小", "最低", "最小回撤", "回撤最小")):
        order_by = "max_drawdown_1y" if ("1年" in q or "一年" in q) else "max_drawdown_3y"
    elif "夏普" in q:
        order_by = "sharpe_3y" if ("3年" in q or "三年" in q) else "sharpe_1y"
    elif "波动" in q and any(k in q for k in ("最小", "最低")):
        order_by = "vol_1y"
        descending = False
    elif any(k in q for k in ("跌得最多", "表现最差", "最差", "垫底", "亏最多", "跌幅最大")):
        descending = False
    max_drawdown_limit = None
    m_dd = re.search(r"回撤[^0-9%]{0,10}(?:不超过|小于等于|小于|低于|<=|<|≤)?\s*(\d+(?:\.\d+)?)\s*%", q)
    if m_dd:
        max_drawdown_limit = -abs(float(m_dd.group(1)) / 100.0)
        if "1年" in q or "一年" in q:
            md_period = "max_drawdown_1y"
        elif "3年" in q or "三年" in q:
            md_period = "max_drawdown_3y"
        else:
            md_period = "max_drawdown_3y"
    min_sharpe = None
    m_sh = re.search(r"夏普[^0-9\-]{0,8}(?:大于等于|大于|超过|高于|>=|>|≥)?\s*(-?\d+(?:\.\d+)?)", q)
    if m_sh:
        try:
            min_sharpe = float(m_sh.group(1))
        except ValueError:
            min_sharpe = None
    m_limit = re.search(r"前\s*(\d+)", q)
    limit = int(m_limit.group(1)) if m_limit else 10
    limit = max(1, min(limit, 30))
    rows = screen_funds(
        market_db_path,
        fund_type_keyword=fund_type_keyword,
        name_keyword=name_keyword,
        period=period,
        order_by=order_by,
        descending=descending,
        limit=limit,
        min_history_rows=250,
        max_drawdown_limit=max_drawdown_limit,
        max_drawdown_period=md_period,
        min_sharpe=min_sharpe,
        sharpe_period="sharpe_3y" if ("3年" in q or "三年" in q) else "sharpe_1y",
        exclude_money=exclude_money,
        dedupe=True,
    )
    cond_parts = [f"排序字段 {order_by} {'降序' if descending else '升序'}"]
    if fund_type_keyword:
        cond_parts.append(f"类型含「{fund_type_keyword}」")
    if name_keyword:
        cond_parts.append(f"名称含「{name_keyword}」")
    if max_drawdown_limit is not None:
        cond_parts.append(f"{md_period} ≥ {format_pct(max_drawdown_limit)}")
    if min_sharpe is not None:
        cond_parts.append(f"夏普 ≥ {min_sharpe}")
    if not rows:
        msg = ("### 全市场基金筛选（研究沙盒）\n\n"
               f"条件：{'；'.join(cond_parts)}。\n\n没有符合条件的基金；可放宽回撤、夏普或历史长度条件。\n\n"
               f"> {RESEARCH_DISCLAIMER}")
        return {"answer": msg, "data": {"conditions": cond_parts, "rows": []}}
    table_rows = []
    for i, r in enumerate(rows, 1):
        table_rows.append([
            i, r["fund_code"], r.get("fund_name"), r.get("fund_type"),
            format_pct(r.get(f"return_1y")), format_pct(r.get("return_3y")),
            format_pct(r.get("max_drawdown_3y")), r.get("sharpe_3y"),
            format_pct(r.get("score_composite")), r.get("purchase_status") or "unknown",
        ])
    lines = [
        "### 全市场基金筛选（研究沙盒）",
        "",
        f"条件：{'；'.join(cond_parts)}；覆盖 {status.get('metrics_rows', 0):,} 只已计算历史指标的基金。",
        "",
        _md_table(
            ["#", "代码", "名称", "类型", "近1年", "近3年", "最大回撤3年", "夏普3年", "综合评分", "申购状态"],
            table_rows,
        ),
        "",
        "说明：筛选按当前存续基金历史指标排序，存在幸存者偏差；排序分数只是历史统计，不代表未来表现。",
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ]
    return {"answer": "\n".join(lines),
            "data": {"conditions": cond_parts, "order_by": order_by, "rows": rows}}


def type_rotation_answer(
    question: str,
    *,
    market_db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    rotation = get_type_rotation(market_db_path)
    if not rotation.get("available"):
        return None
    q = question or ""
    horizon = "1y"
    if "1个月" in q or "近1月" in q:
        horizon = "1m"
    elif "3个月" in q or "近3月" in q:
        horizon = "3m"
    elif "半年" in q or "6个月" in q:
        horizon = "6m"
    elif "3年" in q or "三年" in q:
        horizon = "3y"
    field = f"median_return_{horizon}"
    rows = [r for r in rotation.get("rows") or [] if r.get(field) is not None]
    rows.sort(key=lambda r: float(r[field]), reverse=True)
    if not rows:
        return None
    table_rows = [
        [
            i + 1, r.get("fund_type"), r.get("fund_count"),
            format_pct(r.get("median_return_1m")), format_pct(r.get("median_return_3m")),
            format_pct(r.get("median_return_6m")), format_pct(r.get("median_return_1y")),
            format_pct(r.get("median_return_3y")),
            format_pct(r.get("up_ratio_1m"), 1),
        ]
        for i, r in enumerate(rows[:15])
    ]
    lines = [
        "### 全市场类型轮动（研究沙盒）",
        "",
        f"数据截至 {rotation.get('as_of_date')}；按近{horizon}中位收益排序（前 15 类）：",
        "",
        _md_table(
            ["#", "类型", "基金数", "近1月", "近3月", "近6月", "近1年", "近3年", "近1月上涨占比"],
            table_rows,
        ),
        "",
        "说明：类型收益为组内基金中位数；组内基金规模、风格与回报差异较大，不代表未来表现。",
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ]
    return {
        "answer": "\n".join(lines),
        "data": {"horizon": horizon, "as_of_date": rotation.get("as_of_date"),
                 "rows": rows[:30], "rotation": rotation},
    }


def decision_answer(
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    reference_strategy_result: Mapping[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    decision = build_decision(
        market_db_path, reference_strategy_result=reference_strategy_result,
    )
    return render_decision_markdown(decision), decision


def _strategy_answer(
    *,
    strategy_result: Mapping[str, Any] | None,
    market_db_path: Path | str | None,
    formal_db_path: Path | str | None,
) -> tuple[str, dict[str, Any]] | None:
    result = strategy_result
    if result is None:
        try:
            _meta, histories = load_strategy_history(market_db_path)
            if histories:
                result = run_backtest_8pct(
                    histories=histories, market_db_path=market_db_path,
                    formal_db_path=formal_db_path, include_curve=False,
                )
        except (MarketAgentError, OSError, ValueError, sqlite3.Error):
            result = None
    if result is None:
        return None
    result = _strip_curve(result)
    m = result.get("metrics") or {}
    target = result.get("target_portfolio") or {}
    excess = m.get("excess_vs_target")
    excess_text = "0.00%" if excess is not None and abs(float(excess)) < 0.00005 else format_pct(excess, 3)
    lines = [
        "### 8% 目标·全球多资产趋势策略（研究沙盒）",
        f"- 策略标识：{result.get('strategy_id')}",
        f"- 回测区间：{result.get('start_date')} ~ {result.get('end_date')}（{m.get('years')} 年）",
        f"- 年化收益 CAGR：**{format_pct(m.get('cagr'))}**（目标 {format_pct(TARGET_ANNUAL_RETURN)}，"
        f"目标差 {excess_text}）",
        f"- 最大回撤：{format_pct(m.get('max_drawdown'))}；年化波动：{format_pct(m.get('annualized_volatility'))}；"
        f"夏普：{m.get('sharpe_ratio')}；Calmar：{m.get('calmar_ratio')}",
        f"- 年均单边换手：{m.get('turnover_per_year')} 倍；单边成本假设 {format_pct(m.get('cost_assumption_one_way'))}；"
        f"成本敏感性：{cost_sensitivity_text(result)}",
    ]
    bm = result.get("benchmarks") or {}
    if bm:
        lines.append(
            f"- 基准：60/40 股债 {format_pct((bm.get('static_60_40') or {}).get('cagr'))}；"
            f"100% 沪深300 {format_pct((bm.get('csi300_100') or {}).get('cagr'))}")
    rules = result.get("rules") or {}
    lines.extend([
        f"- 规则：{rules.get('signal_rule')}；{rules.get('rebalance_rule')}",
        "",
    ])
    if target.get("available"):
        lines.append(f"当前研究目标配置（截至 {target.get('as_of')}）：")
        rows = [
            [c["fund_code"], c["fund_name"], c["asset_class"],
             format_pct(c["base_weight"], 1), c["signal_text"],
             format_pct(c["target_weight"], 1), c.get("purchase_status") or "unknown"]
            for c in target.get("constituents", [])
        ]
        lines.append(_md_table(
            ["代码", "名称", "资产类别", "基准权重", "趋势信号", "目标权重", "申购状态"], rows,
        ))
        if target.get("warnings"):
            lines.append("")
            for w in target["warnings"]:
                lines.append(f"- 可执行性提示：{w}")
    lines.extend([
        "",
        "注意：历史回测不代表未来收益，8% 是研究目标而非保证；策略含海外权益与黄金，过去十年表现较强，"
        "未来可能显著低于历史结果。",
        "",
        f"> {RESEARCH_DISCLAIMER}",
    ])
    data = {
        "strategy_id": result.get("strategy_id"),
        "strategy_name": result.get("strategy_name"),
        "start_date": result.get("start_date"),
        "end_date": result.get("end_date"),
        "metrics": m,
        "benchmarks": bm,
        "cost_sensitivity": result.get("cost_sensitivity"),
        "rules": rules,
        "target_portfolio": target,
    }
    return "\n".join(lines), data


def answer_question(
    question: str,
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    holdings: Any = None,
    strategy_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Agent 问答入口：按基金代码/持仓/策略/市场/覆盖路由回答。"""
    q_raw = "" if question is None else str(question)
    q = q_raw.strip()
    q_lower = q.lower()
    base = {
        "question": q,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }
    if not q:
        msg = (
            "### 研究问答助手\n\n请输入问题，例如：\n"
            "- 查一下 000216 的最新净值和申赎状态\n"
            "- 今天市场什么状态？哪些基金类型涨得好？\n"
            "- 8% 策略的目标配置和历史回测如何？\n"
            "- 粘贴持仓 JSON（如 {\"110020\": 0.5, \"000015\": 0.5}）做持仓偏离诊断\n\n"
            "说明：以下内容仅用于历史数据研究，不构成任何正式投资建议或收益承诺。\n\n"
            f"> {RESEARCH_DISCLAIMER}"
        )
        return {**base, "intent": "help", "answer": msg, "data": {}}

    # 1) 6 位基金代码：多代码对比 / 单代码查询
    codes = CODE_RE.findall(q)
    if codes:
        unique_codes: list[str] = []
        for raw_code in codes:
            nc = normalize_code(raw_code) or raw_code
            if nc not in unique_codes:
                unique_codes.append(nc)
        if len(unique_codes) >= 2:
            cmp_res = compare_funds_answer(
                unique_codes, market_db_path=market_db_path, formal_db_path=formal_db_path,
            )
            return {**base, "intent": "compare", **cmp_res}
        code = unique_codes[0]
        _meta, histories = load_strategy_history(market_db_path)
        target = None
        try:
            target = build_target_portfolio(
                market_db_path, histories=histories or None, formal_db_path=formal_db_path,
            )
        except (MarketAgentError, OSError, ValueError, sqlite3.Error):
            target = None
        lookup = lookup_fund(
            code, market_db_path=market_db_path, formal_db_path=formal_db_path,
            histories=histories or None, target_portfolio=target,
        )
        if not lookup.get("found"):
            return {**base, "intent": "fund_lookup", "answer": lookup.get("answer"), "data": lookup}
        return {**base, "intent": "fund_lookup", "answer": lookup.get("answer"), "data": lookup}

    # 2) 持仓/偏离诊断
    holdings_words = ("持仓", "仓位", "我的组合", "诊断", "偏离", "调仓", "再平衡")
    if holdings is not None or any(w in q for w in holdings_words):
        try:
            if get_metrics_status(market_db_path).get("metrics_rows"):
                target = build_full_universe_target(market_db_path)
            else:
                target = build_target_portfolio(market_db_path, formal_db_path=formal_db_path)
        except (MarketAgentError, OSError, ValueError, sqlite3.Error):
            target = None
        if holdings is None:
            lines = ["### 持仓偏离诊断", "",
                     "未提供持仓数据；请在请求中附带 holdings（JSON 或 code→weight 映射），例如 "
                     "`{\"110020\": 0.5, \"000015\": 0.5}`。"]
            if target and target.get("available"):
                rows = [
                    [c["fund_code"], c["fund_name"], c["asset_class"],
                     format_pct(c["target_weight"], 1), c["signal_text"],
                     c.get("purchase_status") or "unknown"]
                    for c in target.get("constituents", [])
                ]
                lines.append("")
                lines.append(f"当前研究目标配置（截至 {target.get('as_of')}）：")
                lines.append(_md_table(["代码", "名称", "资产类别", "目标权重", "趋势信号", "申购状态"], rows))
            lines.extend(["", f"> {RESEARCH_DISCLAIMER}"])
            return {
                **base, "intent": "holdings_help", "answer": "\n".join(lines),
                "data": {"target_portfolio": target},
            }
        try:
            diag = diagnose_holdings(
                holdings, market_db_path=market_db_path, formal_db_path=formal_db_path,
                target_portfolio=target,
            )
        except MarketAgentError as exc:
            msg = f"持仓解析失败：{exc}。请提供形如 {{\"110020\": 0.5, \"000015\": 0.5}} 的持仓权重/金额。"
            return {**base, "intent": "holdings_diagnosis", "answer": msg, "data": {}}
        return {
            **base, "intent": "holdings_diagnosis",
            "answer": render_holdings_markdown(diag), "data": diag,
        }

    # 2.5) 全市场筛选 / 排行
    screening_words = (
        "排名", "排行", "筛选", "前10", "前5", "前20", "前十", "前五", "前二十",
        "收益最高", "涨幅最高", "回撤最小", "回撤最低", "夏普最高", "最好", "最强", "最差",
        "哪些基金", "哪只基金", "挑基金", "选基金", "收益最差", "跌得最多",
    )
    if any(w in q for w in screening_words):
        sres = screen_funds_answer(q, market_db_path=market_db_path)
        if sres is not None:
            return {**base, "intent": "screening", **sres}

    # 2.6) 全市场决策方案
    decision_words = (
        "决策", "全市场决策", "选基", "现在怎么配", "现在该配", "该配什么",
        "目标组合", "配置方案", "调仓方案", "机会在哪", "风险评估", "投资方案", "买什么",
    )
    if any(w in q for w in decision_words):
        text, dec = decision_answer(
            market_db_path=market_db_path, formal_db_path=formal_db_path,
            reference_strategy_result=strategy_result,
        )
        return {**base, "intent": "decision", "answer": text, "data": dec}

    # 2.7) 全市场类型轮动
    type_words = ("类型轮动", "板块轮动", "类型表现", "各类型", "风格轮动", "类型排名")
    if any(w in q for w in type_words):
        tres = type_rotation_answer(q, market_db_path=market_db_path)
        if tres is not None:
            return {**base, "intent": "type_rotation", **tres}

    # 3) 8% 策略 / 回测 / 配置
    strategy_words = ("8%", "8％", "年化", "目标收益", "回测", "策略", "夏普", "回撤",
                      "换手", "成本", "目标配置", "怎么配置", "调仓规则", "组合配置", "收益")
    if any(w in q_lower or w in q for w in strategy_words):
        ans = _strategy_answer(
            strategy_result=strategy_result, market_db_path=market_db_path,
            formal_db_path=formal_db_path,
        )
        if ans is None:
            msg = (
                "尚无 8% 策略历史数据。请先运行 `scripts/run_market_agent.py refresh-strategy` "
                "准备候选基金总收益历史，再运行 `backtest-8pct`。\n\n"
                f"> {RESEARCH_DISCLAIMER}")
            return {**base, "intent": "strategy", "answer": msg, "data": {}}
        text, data = ans
        return {**base, "intent": "strategy", "answer": text, "data": data}

    # 4) 市场分析 / 全市场覆盖
    market_words = ("市场", "行情", "大盘", "涨跌", "宽度", "情绪", "风险偏好", "风格",
                    "今天", "申赎", "申购", "赎回", "全市场", "覆盖", "多少只", "基金数量", "类型")
    if any(w in q for w in market_words):
        target = None
        try:
            target = build_target_portfolio(market_db_path, formal_db_path=formal_db_path)
        except (MarketAgentError, OSError, ValueError, sqlite3.Error):
            target = None
        analysis = analyze_market(
            market_db_path, formal_db_path=formal_db_path, target_portfolio=target,
        )
        if not analysis.get("available"):
            msg = analysis.get("message") or "尚无全市场快照数据。"
            return {
                **base, "intent": "market", "data": analysis,
                "answer": msg + f"\n\n> {RESEARCH_DISCLAIMER}",
            }
        lines = [
            "### 市场分析（研究沙盒）",
            analysis["summary_text"],
            "",
            f"- 单日截面状态：{analysis['regime_label']}",
        ]
        if analysis.get("leaders"):
            lines.append("- 类型中位涨幅领先：" + "；".join(
                f"{t['fund_type']} {format_pct(t['median_return'])}" for t in analysis["leaders"][:3]))
        if analysis.get("laggards"):
            lines.append("- 类型中位涨幅落后：" + "；".join(
                f"{t['fund_type']} {format_pct(t['median_return'])}" for t in analysis["laggards"][:3]))
        link = analysis.get("strategy_link")
        if link:
            lines.append(
                f"- 8% 策略当前风险资产目标仓位 {format_pct(link.get('risk_asset_weight'), 1)}，"
                f"债券防御仓位 {format_pct(link.get('defensive_weight'), 1)}")
        full_regime = get_market_regime(market_db_path)
        if full_regime.get("available"):
            lines.append(
                f"- 中期市场状态（全市场历史宽度）：{full_regime.get('regime_label')}；"
                f"{full_regime.get('explanation')}")
        third = get_type_rotation(market_db_path)
        if third.get("available") and third.get("leaders_1y"):
            lines.append("- 近1年类型中位收益领先：" + "；".join(
                f"{x['fund_type']} {format_pct(x.get('median_return_1y'))}"
                for x in third["leaders_1y"][:5]))
        analysis = dict(analysis)
        analysis["full_regime"] = full_regime
        analysis["type_rotation"] = third
        for w in analysis.get("warnings") or []:
            lines.append(f"- 注意：{w}")
        lines.extend(["", f"> {RESEARCH_DISCLAIMER}"])
        intent = "market_coverage" if any(
            w in q for w in ("全市场", "覆盖", "多少只", "基金数量", "总数", "清单")) else "market"
        return {**base, "intent": intent, "answer": "\n".join(lines), "data": analysis}

    # 5) 默认：返回每日简报摘要与示例问题
    try:
        brief = build_daily_brief(
            market_db_path, formal_db_path=formal_db_path, save_to_db=False,
        )
        analysis = brief["payload"].get("market_analysis") or {}
        lines = [
            "### 研究问答助手 · 每日简报摘要",
            analysis.get("summary_text") or analysis.get("message") or "暂无市场快照数据。",
            "",
            "可继续询问：",
            "- “今天市场什么状态？哪些类型涨得好？”",
            "- “8% 策略怎么配置？历史回测和回撤如何？”",
            "- “查一下 000216”",
            "- 粘贴持仓 JSON 询问“我的持仓偏离目标多少？”",
            "",
            f"> {RESEARCH_DISCLAIMER}",
        ]
        return {
            **base, "intent": "brief_summary", "answer": "\n".join(lines),
            "data": {"market_analysis": analysis},
        }
    except (MarketAgentError, OSError, ValueError, sqlite3.Error) as exc:
        lines = [
            "### 研究问答助手",
            f"暂无足够数据生成简报摘要（{type(exc).__name__}: {exc}）。",
            "请先刷新全市场快照与策略历史。",
            "",
            f"> {RESEARCH_DISCLAIMER}",
        ]
        return {**base, "intent": "help", "answer": "\n".join(lines), "data": {}}
