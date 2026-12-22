"""阶段 3B-20：持仓偏离与风险预警引擎（只读研究沙盒，非正式投资建议）。

- 纯内存评估持仓权重偏离、集中度、现金比例、回撤/波动/净值滞后阈值；
- 可选只读加载组合表（SQLite URI ?mode=ro + query_only=ON），不写数据库；
- 缺失指标显式记录 missing，不填 0；非法输入 fail-closed；
- 所有输出带 research_only=True / is_formal_advice=False，不输出交易指令。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session, table_exists, valid_iso_date,
)

PHASE = "3B-20"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
RISK_ALERT_NOTE = (
    "研究沙盒风险观察：仅用于离线研究与模拟，不构成任何正式投资建议或交易指令；"
    "三项业务门禁当前关闭。"
)
SEVERITIES = ("high", "warning", "info")
_METRIC_KEYS = {"max_drawdown", "annualized_volatility", "latest_nav_date"}
_LIMITATIONS = (
    "本预警为研究沙盒离线观察，不构成任何正式投资建议或交易指令。",
    "指标缺失时显式标记 missing，不填 0；阈值仅为研究假设，可由调用方显式配置。",
    "三项业务门禁保持关闭；预警事件不代表可实盘执行。",
)


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        raise WorkbenchDataError(f"{label} 必须为有限数值: {value!r}")
    return float(value)


def _date(value: Any, label: str) -> str:
    if not valid_iso_date(value):
        raise WorkbenchDataError(f"{label} 不是合法日期 YYYY-MM-DD: {value!r}")
    return str(value).strip()[:10]


@dataclass(frozen=True)
class RiskAlertConfig:
    """风险预警阈值配置（研究假设；全部显式校验）。"""

    max_single_fund_weight: float = 0.40
    max_top3_weight: float = 0.70
    max_cash_weight: float = 1.0
    max_drawdown_warn: float = 0.20
    max_volatility_warn: float = 0.30
    max_stale_days: int = 7
    deviation_tolerance: float = 0.05

    def __post_init__(self) -> None:
        for name, value, lo, hi in (
                ("max_single_fund_weight", self.max_single_fund_weight, 0.0, 1.0),
                ("max_top3_weight", self.max_top3_weight, 0.0, 1.0),
                ("max_cash_weight", self.max_cash_weight, 0.0, 1.0),
                ("max_drawdown_warn", self.max_drawdown_warn, 0.0, 1.0),
                ("max_volatility_warn", self.max_volatility_warn, 0.0, 2.0),
                ("deviation_tolerance", self.deviation_tolerance, 0.0, 1.0)):
            v = _finite(value, name)
            if v <= lo or v > hi:
                raise WorkbenchDataError(f"{name} 必须在 ({lo}, {hi}] 内: {value!r}")
        if isinstance(self.max_stale_days, bool) or not isinstance(self.max_stale_days, int) \
                or self.max_stale_days < 0:
            raise WorkbenchDataError(
                f"max_stale_days 必须是非负整数: {self.max_stale_days!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_single_fund_weight": self.max_single_fund_weight,
            "max_top3_weight": self.max_top3_weight,
            "max_cash_weight": self.max_cash_weight,
            "max_drawdown_warn": self.max_drawdown_warn,
            "max_volatility_warn": self.max_volatility_warn,
            "max_stale_days": self.max_stale_days,
            "deviation_tolerance": self.deviation_tolerance,
        }


def validate_holdings(holdings: Sequence[Mapping[str, Any]],
                      ) -> tuple[list[dict[str, Any]], float]:
    """校验持仓列表；支持 weight 或 market_value（二选一全量提供）。"""
    if isinstance(holdings, (str, bytes)) or not isinstance(holdings, Sequence) \
            or not holdings:
        raise WorkbenchDataError("holdings 必须是非空持仓列表")
    items = list(holdings)
    for h in items:
        if not isinstance(h, Mapping):
            raise WorkbenchDataError(f"持仓项必须是 Mapping: {h!r}")
    has_weight = [h.get("weight") is not None for h in items]
    has_mv = [h.get("market_value") is not None for h in items]
    if all(has_weight):
        use_weight = True
    elif all(has_mv):
        use_weight = False
    else:
        raise WorkbenchDataError(
            "持仓项必须全部提供 weight 或全部提供 market_value（fail-closed）")
    seen: set[str] = set()
    raw: list[dict[str, Any]] = []
    if use_weight:
        total_weight = 0.0
        for h in items:
            code = h.get("fund_code")
            if not isinstance(code, str) or not code.strip():
                raise WorkbenchDataError(f"持仓 fund_code 非法: {code!r}")
            code = code.strip()
            if code in seen:
                raise WorkbenchDataError(f"持仓存在重复基金代码: {code}")
            seen.add(code)
            w = _finite(h.get("weight"), f"{code} weight")
            if w < 0 or w > 1:
                raise WorkbenchDataError(f"{code} weight 必须在 [0,1] 内: {w!r}")
            total_weight += w
            mv = h.get("market_value")
            if mv is not None:
                mv = _finite(mv, f"{code} market_value")
                if mv < 0:
                    raise WorkbenchDataError(f"{code} market_value 为负: {mv!r}")
            name = h.get("fund_name")
            raw.append({"fund_code": code,
                        "fund_name": str(name) if name else code,
                        "weight": w, "market_value": mv})
        if total_weight <= 0 or total_weight > 1.0 + 1e-9:
            raise WorkbenchDataError(
                f"持仓权重合计必须在 (0,1] 内: {total_weight!r}")
        cash = max(0.0, 1.0 - total_weight)
    else:
        total_mv = 0.0
        for h in items:
            code = h.get("fund_code")
            if not isinstance(code, str) or not code.strip():
                raise WorkbenchDataError(f"持仓 fund_code 非法: {code!r}")
            code = code.strip()
            if code in seen:
                raise WorkbenchDataError(f"持仓存在重复基金代码: {code}")
            seen.add(code)
            mv = _finite(h.get("market_value"), f"{code} market_value")
            if mv <= 0:
                raise WorkbenchDataError(f"{code} market_value 必须为正: {mv!r}")
            total_mv += mv
            name = h.get("fund_name")
            raw.append({"fund_code": code,
                        "fund_name": str(name) if name else code,
                        "weight": 0.0, "market_value": mv})
        if total_mv <= 0:
            raise WorkbenchDataError("持仓 market_value 合计必须为正")
        for rec in raw:
            rec["weight"] = rec["market_value"] / total_mv
        cash = 0.0
    return raw, cash


def _alert(rule_id: str, severity: str, fund_code: str | None,
           message: str, details: Mapping[str, Any], day: str) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "fund_code": fund_code,
        "message": message,
        "details": dict(details),
        "data_as_of": day,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def _validate_metrics(metrics_by_fund: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(metrics_by_fund, Mapping):
        raise WorkbenchDataError("metrics_by_fund 必须是 Mapping")
    out: dict[str, dict[str, Any]] = {}
    for code, raw in metrics_by_fund.items():
        if not isinstance(code, str) or not code.strip():
            raise WorkbenchDataError(f"metrics_by_fund 基金代码非法: {code!r}")
        norm_code = code.strip()
        if norm_code in out:
            raise WorkbenchDataError(f"metrics_by_fund 存在重复基金代码: {norm_code}")
        if not isinstance(raw, Mapping):
            raise WorkbenchDataError(f"{code} 指标必须是 Mapping: {raw!r}")
        unknown = set(raw) - _METRIC_KEYS
        if unknown:
            raise WorkbenchDataError(f"{code} 指标含未知键: {sorted(unknown)}")
        item: dict[str, Any] = {}
        if raw.get("max_drawdown") is not None:
            item["max_drawdown"] = _finite(raw["max_drawdown"], f"{code} max_drawdown")
        if raw.get("annualized_volatility") is not None:
            vol = _finite(raw["annualized_volatility"], f"{code} annualized_volatility")
            if vol < 0:
                raise WorkbenchDataError(f"{code} annualized_volatility 为负: {vol!r}")
            item["annualized_volatility"] = vol
        if raw.get("latest_nav_date") is not None:
            item["latest_nav_date"] = _date(raw["latest_nav_date"],
                                            f"{code} latest_nav_date")
        out[norm_code] = item
    return out


def _validate_targets(target_weights: Mapping[str, Any] | None) -> dict[str, float] | None:
    if target_weights is None:
        return None
    if not isinstance(target_weights, Mapping):
        raise WorkbenchDataError("target_weights 必须是 Mapping 或 None")
    out: dict[str, float] = {}
    total = 0.0
    for code, raw in target_weights.items():
        if not isinstance(code, str) or not code.strip():
            raise WorkbenchDataError(f"target_weights 基金代码非法: {code!r}")
        norm_code = code.strip()
        if norm_code in out:
            raise WorkbenchDataError(f"target_weights 存在重复基金代码: {norm_code}")
        w = _finite(raw, f"target_weights[{code}]")
        if w < 0 or w > 1:
            raise WorkbenchDataError(f"target_weights[{code}] 必须在 [0,1] 内: {w!r}")
        out[norm_code] = w
        total += w
    if total > 1.0 + 1e-9:
        raise WorkbenchDataError(f"target_weights 合计超过 1: {total!r}")
    return out


def evaluate_portfolio_risk_alerts(
    holdings: Sequence[Mapping[str, Any]],
    *,
    metrics_by_fund: Mapping[str, Any] | None = None,
    config: RiskAlertConfig | None = None,
    target_weights: Mapping[str, Any] | None = None,
    as_of_date: Any = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """评估持仓集中度/偏离/指标阈值并输出可解释预警事件（纯内存）。"""
    if config is None:
        config = RiskAlertConfig()
    if not isinstance(config, RiskAlertConfig):
        raise WorkbenchDataError(f"config 必须是 RiskAlertConfig: {config!r}")
    day = _date(as_of_date if as_of_date is not None else date.today().isoformat(),
                "as_of_date")
    as_of = date.fromisoformat(day)
    normalized, cash = validate_holdings(holdings)
    targets = _validate_targets(target_weights)
    metrics = _validate_metrics(metrics_by_fund) if metrics_by_fund is not None else None
    alerts: list[dict[str, Any]] = []

    # 1) 单基金集中度
    for h in normalized:
        if h["weight"] > config.max_single_fund_weight + 1e-12:
            alerts.append(_alert(
                "single_fund_concentration", "warning", h["fund_code"],
                f"{h['fund_code']} 权重 {h['weight']:.2%} 超过单基金上限 "
                f"{config.max_single_fund_weight:.2%}",
                {"weight": h["weight"],
                 "threshold": config.max_single_fund_weight}, day))
    # 2) 前三大集中度
    top3 = sorted(normalized, key=lambda x: x["weight"], reverse=True)[:3]
    top3_weight = sum(x["weight"] for x in top3)
    if top3_weight > config.max_top3_weight + 1e-12:
        alerts.append(_alert(
            "top3_concentration", "warning", None,
            f"前三大持仓合计 {top3_weight:.2%} 超过上限 "
            f"{config.max_top3_weight:.2%}",
            {"top3_weight": top3_weight,
             "threshold": config.max_top3_weight,
             "top_codes": [x["fund_code"] for x in top3]}, day))
    # 3) 现金比例
    if cash > config.max_cash_weight + 1e-12:
        alerts.append(_alert(
            "high_cash_weight", "info", None,
            f"现金比例 {cash:.2%} 超过上限 {config.max_cash_weight:.2%}",
            {"cash_weight": cash, "threshold": config.max_cash_weight}, day))
    # 4) 目标权重偏离
    deviations: list[dict[str, Any]] = []
    if targets is not None:
        codes = sorted({h["fund_code"] for h in normalized} | set(targets))
        actual_map = {h["fund_code"]: h["weight"] for h in normalized}
        for code in codes:
            actual = actual_map.get(code, 0.0)
            target = targets.get(code, 0.0)
            dev = actual - target
            within = abs(dev) <= config.deviation_tolerance + 1e-12
            deviations.append({
                "fund_code": code, "actual_weight": actual,
                "target_weight": target, "deviation": dev,
                "within_tolerance": within,
            })
            if not within:
                alerts.append(_alert(
                    "weight_deviation", "warning", code,
                    f"{code} 权重 {actual:.2%} 偏离目标 {target:.2%} "
                    f"（偏离 {dev:+.2%}，容差 {config.deviation_tolerance:.2%}）",
                    {"actual_weight": actual, "target_weight": target,
                     "deviation": dev, "tolerance": config.deviation_tolerance},
                    day))
    # 5) 风险指标与数据时效
    covered: list[str] = []
    missing: list[str] = []
    if metrics is None:
        missing = [h["fund_code"] for h in normalized]
        for code in missing:
            alerts.append(_alert(
                "missing_risk_metrics", "warning", code,
                f"{code} 缺少风险指标（不填 0，标记 missing）",
                {"missing_keys": ["max_drawdown", "annualized_volatility",
                                  "latest_nav_date"]}, day))
    else:
        for h in normalized:
            code = h["fund_code"]
            if code not in metrics:
                missing.append(code)
                alerts.append(_alert(
                    "missing_risk_metrics", "warning", code,
                    f"{code} 缺少风险指标（不填 0，标记 missing）",
                    {"missing_keys": sorted(_METRIC_KEYS)}, day))
                continue
            m = metrics[code]
            missing_keys = sorted(_METRIC_KEYS - set(m))
            if missing_keys:
                missing.append(code)
                alerts.append(_alert(
                    "missing_risk_metrics", "warning", code,
                    f"{code} 缺少风险指标（不填 0，标记 missing）",
                    {"missing_keys": missing_keys}, day))
            else:
                covered.append(code)
            if "max_drawdown" in m:
                dd = abs(m["max_drawdown"])
                if dd > config.max_drawdown_warn + 1e-12:
                    alerts.append(_alert(
                        "drawdown_threshold", "warning", code,
                        f"{code} 最大回撤 {dd:.2%} 超过阈值 "
                        f"{config.max_drawdown_warn:.2%}",
                        {"max_drawdown": m["max_drawdown"],
                         "abs_drawdown": dd,
                         "threshold": config.max_drawdown_warn}, day))
            if "annualized_volatility" in m:
                vol = m["annualized_volatility"]
                if vol > config.max_volatility_warn + 1e-12:
                    alerts.append(_alert(
                        "volatility_threshold", "warning", code,
                        f"{code} 年化波动率 {vol:.2%} 超过阈值 "
                        f"{config.max_volatility_warn:.2%}",
                        {"annualized_volatility": vol,
                         "threshold": config.max_volatility_warn}, day))
            if "latest_nav_date" in m:
                latest = date.fromisoformat(m["latest_nav_date"])
                stale_days = (as_of - latest).days
                if stale_days < 0:
                    raise WorkbenchDataError(
                        f"{code} latest_nav_date {m['latest_nav_date']} 晚于 as_of_date {day}")
                if stale_days > config.max_stale_days:
                    alerts.append(_alert(
                        "stale_nav_data", "warning", code,
                        f"{code} 最新净值日期 {m['latest_nav_date']} 距报告日 "
                        f"{stale_days} 天，超过阈值 {config.max_stale_days} 天",
                        {"latest_nav_date": m["latest_nav_date"],
                         "stale_days": stale_days,
                         "threshold": config.max_stale_days}, day))
    sev_order = {s: i for i, s in enumerate(SEVERITIES)}
    alerts.sort(key=lambda a: (sev_order.get(a["severity"], 99),
                               a["rule_id"], a["fund_code"] or ""))
    counts = {s: sum(1 for a in alerts if a["severity"] == s) for s in SEVERITIES}
    counts["total"] = len(alerts)
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "phase": PHASE,
        "as_of_date": day,
        "generated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": RISK_ALERT_NOTE,
        "config": config.to_dict(),
        "holdings": normalized,
        "cash_weight": cash,
        "metrics_available": metrics is not None,
        "metrics_coverage": {"covered": sorted(covered), "missing": sorted(missing)},
        "deviations": deviations,
        "alerts": alerts,
        "alert_counts": counts,
        "limitations": list(_LIMITATIONS),
    }


def list_portfolios_ro(db_path: Path | str) -> list[dict[str, Any]]:
    """只读列出组合（不写数据库；表缺失 fail-closed）。"""
    with ro_session(db_path) as conn:
        if not table_exists(conn, "portfolio"):
            raise WorkbenchDataError("组合表缺失: portfolio（fail-closed）")
        rows = query(conn, "SELECT portfolio_id, portfolio_name FROM portfolio "
                     "ORDER BY portfolio_id", what="组合列表查询")
    return [{"portfolio_id": int(r["portfolio_id"]),
             "portfolio_name": str(r["portfolio_name"] or "")} for r in rows]


def load_portfolio_holdings_ro(db_path: Path | str,
                               portfolio_id: int) -> list[dict[str, Any]]:
    """只读加载组合持仓并计算权重（不写数据库；缺失/空组合 fail-closed）。"""
    if isinstance(portfolio_id, bool) or not isinstance(portfolio_id, int):
        raise WorkbenchDataError(f"portfolio_id 必须是整数: {portfolio_id!r}")
    with ro_session(db_path) as conn:
        missing = [t for t in ("portfolio", "portfolio_holding")
                   if not table_exists(conn, t)]
        if missing:
            raise WorkbenchDataError(f"组合表缺失: {missing}（fail-closed）")
        p = query(conn, "SELECT portfolio_id FROM portfolio WHERE portfolio_id=?",
                  (portfolio_id,), what="组合查询")
        if not p:
            raise WorkbenchDataError(f"组合不存在: {portfolio_id}")
        rows = query(
            conn,
            "SELECT fund_code, fund_name, market_value FROM portfolio_holding "
            "WHERE portfolio_id=? ORDER BY holding_id",
            (portfolio_id,), what="组合持仓查询")
    if not rows:
        raise WorkbenchDataError(f"组合 {portfolio_id} 无持仓记录（fail-closed）")
    holdings = [{"fund_code": r["fund_code"], "fund_name": r["fund_name"],
                 "market_value": r["market_value"]} for r in rows]
    normalized, _cash = validate_holdings(holdings)
    return normalized


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "N/A"
        return f"{value:.2%}" if abs(value) <= 2 else f"{value:.6f}"
    return str(value)


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = [
        "| " + " | ".join(_md_cell(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
    return "\n".join(lines)


def render_risk_alert_markdown(payload: Mapping[str, Any]) -> str:
    """渲染风险预警 Markdown；研究标识/字段非法 fail-closed。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    if payload.get("research_only") is not True \
            or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("预警研究沙盒标识非法（research_only/is_formal_advice）")
    day = _date(payload.get("as_of_date"), "as_of_date")
    holdings = payload.get("holdings")
    alerts = payload.get("alerts")
    if not isinstance(holdings, list) or not isinstance(alerts, list):
        raise WorkbenchDataError("预警缺少 holdings/alerts 列表")
    deviations = {d.get("fund_code"): d for d in payload.get("deviations") or []
                  if isinstance(d, Mapping)}
    lines: list[str] = [
        "# 持仓偏离与风险预警（研究沙盒）",
        "",
        f"> {payload.get('notice') or RISK_ALERT_NOTE}",
        "",
        f"- research_only: {_fmt(payload.get('research_only'))}",
        f"- is_formal_advice: {_fmt(payload.get('is_formal_advice'))}",
        f"- as_of_date: {day}",
        f"- generated_at: {_fmt(payload.get('generated_at'))}",
        f"- 预警计数: high={payload.get('alert_counts', {}).get('high', 0)}, "
        f"warning={payload.get('alert_counts', {}).get('warning', 0)}, "
        f"info={payload.get('alert_counts', {}).get('info', 0)}, "
        f"total={payload.get('alert_counts', {}).get('total', 0)}",
        "",
        "## 持仓权重",
        "",
    ]
    hrows = []
    for h in holdings:
        if not isinstance(h, Mapping):
            raise WorkbenchDataError("holdings 项非 Mapping")
        code = h.get("fund_code")
        dev = deviations.get(code) or {}
        hrows.append([
            code, h.get("fund_name"), _fmt(h.get("weight")),
            _fmt(dev.get("target_weight")) if dev else "N/A",
            _fmt(dev.get("deviation")) if dev else "N/A",
        ])
    lines.extend([_md_table(["基金代码", "名称", "权重", "目标权重", "偏离"], hrows),
                  "", f"- 现金比例: {_fmt(payload.get('cash_weight'))}",
                  "", "## 预警事件", ""])
    if alerts:
        arows = []
        for a in alerts:
            if not isinstance(a, Mapping):
                raise WorkbenchDataError("alerts 项非 Mapping")
            arows.append([a.get("severity"), a.get("rule_id"),
                          a.get("fund_code") or "-", a.get("message")])
        lines.append(_md_table(["级别", "规则", "基金", "说明"], arows))
    else:
        lines.append("无预警事件。")
    lines.extend(["", "## 限制", ""])
    for item in payload.get("limitations") or _LIMITATIONS:
        lines.append(f"- {_fmt(item)}")
    lines.append("")
    return "\n".join(lines)


def export_risk_alerts(payload: Mapping[str, Any], out_dir: Path | str, *,
                       prefix: str | None = None) -> dict[str, Path]:
    """写出预警 Markdown/JSON（仅写指定目录，拒绝覆盖，不触碰数据库）。"""
    md_text = render_risk_alert_markdown(payload)
    day = _date(payload.get("as_of_date"), "as_of_date")
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise WorkbenchDataError(f"out_dir 非法: {out_dir!r}")
    if prefix is None:
        prefix = f"portfolio_risk_alerts_{day}"
    if not isinstance(prefix, str) or not prefix.strip() \
            or "/" in prefix or "\\" in prefix or ".." in prefix:
        raise WorkbenchDataError(f"prefix 非法: {prefix!r}")
    try:
        json_text = json.dumps(dict(payload), ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise WorkbenchDataError(f"预警 JSON 序列化失败: {exc}") from exc
    out = Path(out_dir)
    if out.exists() and not out.is_dir():
        raise WorkbenchDataError(f"out_dir 不是目录: {out}")
    targets = {"markdown": out / f"{prefix}.md", "json": out / f"{prefix}.json"}
    existing = [str(p) for p in targets.values() if p.exists()]
    if existing:
        raise FileExistsError(f"拒绝覆盖既有预警文件: {existing}")
    out.mkdir(parents=True, exist_ok=True)
    targets["markdown"].write_text(md_text, encoding="utf-8")
    targets["json"].write_text(json_text, encoding="utf-8")
    return targets
