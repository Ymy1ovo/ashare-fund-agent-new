"""阶段 3B-23：场外基金数据覆盖只读审计与补强准备（研究沙盒）。

只读检查正式库数据覆盖缺口（年度管理费/托管费、持有期结构化数据、组合持仓、
数据质量），输出可重复审计报告；不修改正式数据库、不填充缺失数据。
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session, table_exists, valid_iso_date,
)

PHASE = "3B-23"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
DATA_GAP_NOTE = (
    "数据覆盖审计仅用于研究沙盒：缺失项显式列出、不填 0、不伪造数据；"
    "补录正式库需独立备份、来源证据与明确迁移授权。"
)
_REQUIRED_TABLES = (
    "fund_master", "fund_share_classes", "fund_nav_daily",
    "fund_fee_rules", "fund_dividends",
)
_HINT_KEYWORDS = ("持有期", "滚动持有", "最短持有", "定开")
_LIMITATIONS = (
    "本审计只读检查，不写入正式库、不自动补录数据。",
    "年度费率覆盖缺口需从官方公告/费率页补录并保留来源证据；持有期天数需结构化数据源。",
    "组合持仓表为 0 行时属于用户数据缺口，不伪造示例持仓。",
    "min_holding 字段是「最低持有份额」而非持有期天数；持有期覆盖以 "
    "fund_holding_period_rules 按 share_class_id 登记的结构化规则为准。",
)


def _count(conn, sql: str, params: tuple = (), what: str = "计数") -> int:
    rows = query(conn, sql, params, what=what)
    return int(rows[0][0]) if rows else 0


def audit_data_coverage(db_path: Path | str, *,
                        generated_at: str | None = None) -> dict[str, Any]:
    """只读审计数据覆盖缺口（缺失项显式 None/列表，不伪造）。"""
    with ro_session(db_path) as conn:
        missing = [t for t in _REQUIRED_TABLES if not table_exists(conn, t)]
        if missing:
            raise WorkbenchDataError(f"数据库缺少必需表: {missing}（fail-closed）")
        total_classes = _count(conn, "SELECT COUNT(*) FROM fund_share_classes",
                               what="份额计数")
        master_count = _count(conn, "SELECT COUNT(*) FROM fund_master",
                              what="基金主数据计数")
        nav_rows = _count(conn, "SELECT COUNT(*) FROM fund_nav_daily",
                          what="净值计数")
        latest_nav = query(conn, "SELECT MAX(nav_date) FROM fund_nav_daily",
                           what="最新净值日期")[0][0]
        latest_nav = str(latest_nav) if latest_nav is not None else None
        if latest_nav is not None and not valid_iso_date(latest_nav):
            raise WorkbenchDataError(f"最新净值日期非法: {latest_nav!r}")
        div_count = _count(conn, "SELECT COUNT(*) FROM fund_dividends",
                           what="分红计数")
        fee_coverage: dict[str, Any] = {}
        for ftype in ("purchase", "redemption", "management", "custody",
                      "sales_service"):
            fee_coverage[f"{ftype}_classes"] = _count(
                conn,
                "SELECT COUNT(DISTINCT share_class_id) FROM fund_fee_rules "
                "WHERE fee_type=?", (ftype,), what=f"{ftype} 覆盖率")
        fee_coverage["purchase_redeem_both_classes"] = _count(
            conn,
            "SELECT COUNT(*) FROM (SELECT share_class_id FROM fund_fee_rules "
            "WHERE fee_type IN ('purchase','redemption') GROUP BY share_class_id "
            "HAVING COUNT(DISTINCT fee_type)=2)", what="申赎费率双覆盖")
        fee_coverage["management_custody_both_classes"] = _count(
            conn,
            "SELECT COUNT(*) FROM (SELECT share_class_id FROM fund_fee_rules "
            "WHERE fee_type IN ('management','custody') GROUP BY share_class_id "
            "HAVING COUNT(DISTINCT fee_type)=2)", what="年度费率双覆盖")
        mgmt_codes = [str(r[0]) for r in query(
            conn,
            "SELECT DISTINCT sc.share_class_code FROM fund_fee_rules f "
            "JOIN fund_share_classes sc ON sc.share_class_id=f.share_class_id "
            "WHERE f.fee_type IN ('management','custody') ORDER BY sc.share_class_code",
            what="年度费率份额列表")]
        fee_coverage["management_custody_codes"] = mgmt_codes
        fm_cols = {r[1] for r in query(
            conn, "PRAGMA table_info(fund_master)", what="基金主表列检查")}
        lifecycle_coverage: dict[str, Any] = {
            "available": False, "by_status": {}, "non_terminated": None}
        if "lifecycle_status" in fm_cols:
            status_totals = {str(r["status"]): int(r["n"]) for r in query(
                conn,
                "SELECT COALESCE(m.lifecycle_status,'unknown') AS status, COUNT(*) AS n "
                "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id=sc.fund_id "
                "GROUP BY COALESCE(m.lifecycle_status,'unknown') ORDER BY status",
                what="生命周期份额统计")}

            def _covered_by_status(ftypes: tuple[str, ...]) -> dict[str, int]:
                placeholders = ",".join("?" for _ in ftypes)
                rows = query(
                    conn,
                    "SELECT COALESCE(m.lifecycle_status,'unknown') AS status, COUNT(*) AS n "
                    "FROM (SELECT sc.share_class_id FROM fund_share_classes sc "
                    "JOIN fund_fee_rules f ON f.share_class_id=sc.share_class_id "
                    "WHERE f.fee_type IN (" + placeholders + ") "
                    "GROUP BY sc.share_class_id HAVING COUNT(DISTINCT f.fee_type)=?) x "
                    "JOIN fund_share_classes sc ON sc.share_class_id=x.share_class_id "
                    "JOIN fund_master m ON m.fund_id=sc.fund_id "
                    "GROUP BY COALESCE(m.lifecycle_status,'unknown')",
                    (*ftypes, len(ftypes)), what="生命周期覆盖率统计")
                return {str(r["status"]): int(r["n"]) for r in rows}

            mc_cov = _covered_by_status(("management", "custody"))
            ss_cov = _covered_by_status(("sales_service",))
            by_status: dict[str, Any] = {}
            for st, total in sorted(status_totals.items()):
                mc = mc_cov.get(st, 0)
                ss = ss_cov.get(st, 0)
                by_status[st] = {
                    "share_class_count": total,
                    "management_custody_both_classes": mc,
                    "management_custody_missing_classes": total - mc,
                    "sales_service_classes": ss,
                    "sales_service_missing_classes": total - ss,
                }
            nonterm = [st for st in by_status if st != "terminated"]
            nt_total = sum(by_status[st]["share_class_count"] for st in nonterm)
            nt_mc = sum(by_status[st]["management_custody_both_classes"] for st in nonterm)
            nt_ss = sum(by_status[st]["sales_service_classes"] for st in nonterm)
            lifecycle_coverage = {
                "available": True,
                "by_status": by_status,
                "non_terminated": {
                    "share_class_count": nt_total,
                    "management_custody_both_classes": nt_mc,
                    "management_custody_missing_classes": nt_total - nt_mc,
                    "sales_service_classes": nt_ss,
                    "sales_service_missing_classes": nt_total - nt_ss,
                },
            }
        # 持有期结构化数据
        hint_rows = query(
            conn,
            "SELECT sc.share_class_id, sc.share_class_code, sc.share_class_name, "
            "m.fund_name "
            "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id=sc.fund_id "
            "ORDER BY sc.share_class_code", what="持有期名称提示扫描")
        hint_codes: list[str] = []
        hint_id_by_code: dict[str, int] = {}
        for r in hint_rows:
            names = f"{r['share_class_name'] or ''} {r['fund_name'] or ''}"
            if any(k in names for k in _HINT_KEYWORDS):
                code = str(r["share_class_code"])
                hint_codes.append(code)
                hint_id_by_code[code] = int(r["share_class_id"])
        structured_table = table_exists(conn, "fund_holding_period_rules")
        structured_count: int | None = None
        structured_valid_count: int | None = None
        covered_hint_codes: list[str] = []
        if structured_table:
            structured_count = _count(
                conn, "SELECT COUNT(*) FROM fund_holding_period_rules",
                what="结构化持有期计数")
            valid_rule_share_ids: set[int] = set()
            rule_rows = query(
                conn,
                "SELECT share_class_id, holding_period_mode, holding_period_days "
                "FROM fund_holding_period_rules", what="结构化持有期规则扫描")
            for r in rule_rows:
                mode = r["holding_period_mode"]
                days = r["holding_period_days"]
                if mode in ("none", "lock", "rolling") \
                        and isinstance(days, int) and not isinstance(days, bool) \
                        and days >= 0 \
                        and ((mode == "none" and days == 0)
                             or (mode in ("lock", "rolling") and days > 0)):
                    valid_rule_share_ids.add(int(r["share_class_id"]))
            structured_valid_count = len(valid_rule_share_ids)
            covered_hint_codes = sorted(
                code for code, sid in hint_id_by_code.items()
                if sid in valid_rule_share_ids)
        sc_cols = {r[1] for r in query(conn, "PRAGMA table_info(fund_share_classes)",
                                       what="份额表列检查")}
        min_holding_nonnull = None
        if "min_holding" in sc_cols:
            min_holding_nonnull = _count(
                conn,
                "SELECT COUNT(*) FROM fund_share_classes WHERE min_holding IS NOT NULL",
                what="min_holding 非空计数")
        annual_cols = [c for c in ("management_fee", "custody_fee",
                                   "sales_service_fee") if c in sc_cols]
        annual_cols_nonnull = None
        if annual_cols:
            annual_cols_nonnull = _count(
                conn,
                "SELECT COUNT(*) FROM fund_share_classes WHERE " + " OR ".join(
                    f"{c} IS NOT NULL" for c in annual_cols),
                what="份额年度费率列非空计数")
        # 组合表
        portfolio: dict[str, Any] = {"available": False, "portfolio_count": None,
                                     "holding_count": None}
        if table_exists(conn, "portfolio") and table_exists(conn, "portfolio_holding"):
            portfolio = {
                "available": True,
                "portfolio_count": _count(conn, "SELECT COUNT(*) FROM portfolio",
                                          what="组合计数"),
                "holding_count": _count(conn, "SELECT COUNT(*) FROM portfolio_holding",
                                        what="组合持仓计数"),
            }
        # 数据质量
        quality: dict[str, Any] = {"available": False, "status_counts": None,
                                   "non_ok_count": None}
        if table_exists(conn, "fund_data_quality"):
            qrows = query(conn, "SELECT status, COUNT(*) AS n FROM fund_data_quality "
                                "GROUP BY status ORDER BY status", what="质量计数")
            counts = {str(r["status"] or "unknown"): int(r["n"]) for r in qrows}
            non_ok = sum(n for s, n in counts.items()
                         if s.lower() not in ("ok", "pass", "passed"))
            quality = {"available": True, "status_counts": counts,
                       "non_ok_count": non_ok}
    uncovered_hint_codes = sorted(
        code for code in hint_codes if code not in set(covered_hint_codes))
    holding_period = {
        "structured_table_available": structured_table,
        "structured_rule_count": structured_count,
        "structured_valid_rule_count": structured_valid_count,
        "name_hint_classes": len(hint_codes),
        "name_hint_codes": hint_codes,
        "structured_covered_hint_classes": len(covered_hint_codes),
        "structured_covered_hint_codes": covered_hint_codes,
        "uncovered_hint_classes": len(uncovered_hint_codes),
        "uncovered_hint_codes": uncovered_hint_codes,
        "min_holding_nonnull_count": min_holding_nonnull,
    }
    gaps: list[dict[str, Any]] = []
    if fee_coverage["management_custody_both_classes"] < total_classes:
        if lifecycle_coverage.get("available") and lifecycle_coverage.get("non_terminated"):
            nt = lifecycle_coverage["non_terminated"]
            nt_missing = nt["management_custody_missing_classes"]
            if nt_missing == 0:
                term = (lifecycle_coverage.get("by_status") or {}).get("terminated") or {}
                gaps.append({
                    "gap_id": "management_custody_fee_coverage",
                    "severity": "info",
                    "title": "年度管理费/托管费仅终止份额缺失",
                    "detail": (
                        f"总覆盖 {fee_coverage['management_custody_both_classes']}/{total_classes}；"
                        f"非终止份额 {nt['management_custody_both_classes']}/{nt['share_class_count']} 已覆盖；"
                        f"终止份额 {term.get('management_custody_both_classes', 0)}/"
                        f"{term.get('share_class_count', 0)}（"
                        f"{term.get('management_custody_missing_classes', 0)} 个终止份额无费率页/未补录，不填 0）"),
                    "recommendation": (
                        "非终止份额年度费率已覆盖；终止份额历史费率需官方历史公告/合同归档补证，"
                        "缺失项保持 N/A"),
                })
            else:
                gaps.append({
                    "gap_id": "management_custody_fee_coverage",
                    "severity": "warning",
                    "title": "年度管理费/托管费覆盖不足",
                    "detail": (
                        f"总覆盖 {fee_coverage['management_custody_both_classes']}/{total_classes}；"
                        f"非终止份额 {nt['management_custody_both_classes']}/{nt['share_class_count']}，"
                        f"缺 {nt_missing} 个"),
                    "recommendation": (
                        "从官方公告/费率页补录 fund_fee_rules 并保留来源证据；"
                        "补录正式库前需备份与明确迁移授权；缺失项页面 fail-closed 显示 N/A"),
                })
        else:
            gaps.append({
                "gap_id": "management_custody_fee_coverage",
                "severity": "warning",
                "title": "年度管理费/托管费覆盖不足",
                "detail": (
                    f"仅 {fee_coverage['management_custody_both_classes']}/{total_classes} "
                    "个份额同时具备 management+custody 规则"),
                "recommendation": (
                    "从官方公告/费率页补录 fund_fee_rules 并保留来源证据；"
                    "补录正式库前需备份与明确迁移授权；缺失项页面 fail-closed 显示 N/A"),
            })
    if (not structured_table) or (structured_count == 0) \
            or (structured_valid_count == 0) or uncovered_hint_codes:
        gaps.append({
            "gap_id": "holding_period_structured_data",
            "severity": "warning",
            "title": "持有期结构化规则未覆盖名称提示份额",
            "detail": (
                f"名称含持有期/定开特征份额 {len(hint_codes)} 个；"
                f"结构化表 available={structured_table}，规则数={structured_count}，"
                f"有效规则数={structured_valid_count}；"
                f"已覆盖提示份额 {len(covered_hint_codes)} 个，"
                f"未覆盖 {len(uncovered_hint_codes)} 个"
                + (f"（{'、'.join(uncovered_hint_codes)}）"
                   if uncovered_hint_codes else "")
                + f"；min_holding 非空={min_holding_nonnull}"
                "（该列为最低持有份额，不是持有期天数）"),
            "recommendation": (
                "按份额补录 fund_holding_period_rules 并附官方证据；"
                "禁止从名称推断天数"),
        })
    if portfolio["available"] and (portfolio["holding_count"] == 0):
        gaps.append({
            "gap_id": "portfolio_holdings_empty",
            "severity": "info",
            "title": "组合持仓表为空",
            "detail": (
                f"portfolio={portfolio['portfolio_count']} 行，"
                f"portfolio_holding={portfolio['holding_count']} 行"),
            "recommendation": (
                "组合持仓为用户数据，不伪造；由用户维护组合表或在页面 11 手工输入持仓 JSON"),
        })
    if annual_cols_nonnull == 0:
        gaps.append({
            "gap_id": "annual_fee_share_class_columns",
            "severity": "info",
            "title": "份额表年度费率列全为空",
            "detail": "fund_share_classes.management_fee/custody_fee/sales_service_fee 均 NULL",
            "recommendation": (
                "年度费率以 fund_fee_rules 为准；如需冗余列可由后续数据治理补录并交叉核对"),
        })
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "phase": PHASE,
        "generated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": DATA_GAP_NOTE,
        "summary": {
            "fund_master_count": master_count,
            "share_class_count": total_classes,
            "nav_rows_count": nav_rows,
            "latest_nav_date": latest_nav,
            "dividend_count": div_count,
        },
        "fee_coverage": fee_coverage,
        "lifecycle_coverage": lifecycle_coverage,
        "holding_period": holding_period,
        "portfolio": portfolio,
        "data_quality": quality,
        "gaps": gaps,
        "gap_count": len(gaps),
        "limitations": list(_LIMITATIONS),
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return f"{value:.6f}" if math.isfinite(value) else "N/A"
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


def render_data_gap_audit_markdown(payload: Mapping[str, Any]) -> str:
    """渲染数据覆盖审计 Markdown；研究标识/字段非法 fail-closed。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    if payload.get("research_only") is not True \
            or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("审计研究沙盒标识非法（research_only/is_formal_advice）")
    summary = payload.get("summary")
    fee = payload.get("fee_coverage")
    hp = payload.get("holding_period")
    gaps = payload.get("gaps")
    if not all(isinstance(x, Mapping) for x in (summary, fee, hp)) \
            or not isinstance(gaps, list):
        raise WorkbenchDataError("审计 payload 缺少 summary/fee_coverage/holding_period/gaps")
    lines: list[str] = [
        "# 场外基金数据覆盖审计（研究沙盒）",
        "",
        f"> {payload.get('notice') or DATA_GAP_NOTE}",
        "",
        f"- research_only: {_fmt(payload.get('research_only'))}",
        f"- is_formal_advice: {_fmt(payload.get('is_formal_advice'))}",
        f"- generated_at: {_fmt(payload.get('generated_at'))}",
        "",
        "## 数据规模",
        "",
        _md_table(["指标", "值"], [
            ("基金主数据（只）", _fmt(summary.get("fund_master_count"))),
            ("份额类别（个）", _fmt(summary.get("share_class_count"))),
            ("净值条数", _fmt(summary.get("nav_rows_count"))),
            ("最新净值日期", _fmt(summary.get("latest_nav_date"))),
            ("分红条数", _fmt(summary.get("dividend_count"))),
        ]),
        "",
        "## 费率覆盖",
        "",
        _md_table(["费率类型", "覆盖份额数"], [
            ("purchase", _fmt(fee.get("purchase_classes"))),
            ("redemption", _fmt(fee.get("redemption_classes"))),
            ("management", _fmt(fee.get("management_classes"))),
            ("custody", _fmt(fee.get("custody_classes"))),
            ("sales_service", _fmt(fee.get("sales_service_classes"))),
            ("purchase+redemption 双覆盖", _fmt(fee.get("purchase_redeem_both_classes"))),
            ("management+custody 双覆盖", _fmt(fee.get("management_custody_both_classes"))),
        ]),
        "",
        f"- 年度费率覆盖份额：{'、'.join(fee.get('management_custody_codes') or []) or 'N/A'}",
        "",
    ]
    lc = payload.get("lifecycle_coverage")
    if isinstance(lc, Mapping) and lc.get("available"):
        lines.extend(["## 生命周期分层费率覆盖", ""])
        rows = []
        for st, d in (lc.get("by_status") or {}).items():
            if not isinstance(d, Mapping):
                continue
            rows.append((
                st, _fmt(d.get("share_class_count")),
                _fmt(d.get("management_custody_both_classes")),
                _fmt(d.get("management_custody_missing_classes")),
                _fmt(d.get("sales_service_classes")),
                _fmt(d.get("sales_service_missing_classes")),
            ))
        lines.append(_md_table(
            ["生命周期", "份额数", "管理+托管覆盖", "管理+托管缺失",
             "销售服务覆盖", "销售服务缺失"], rows))
        nt = lc.get("non_terminated") or {}
        lines.append("")
        lines.append(
            f"- 非终止份额管理+托管覆盖：{_fmt(nt.get('management_custody_both_classes'))}"
            f"/{_fmt(nt.get('share_class_count'))}；"
            f"销售服务覆盖：{_fmt(nt.get('sales_service_classes'))}"
            f"/{_fmt(nt.get('share_class_count'))}")
        lines.append("")
    lines.extend([
        "## 持有期与组合",
        "",
        _md_table(["项目", "值"], [
            ("结构化持有期表可用", _fmt(hp.get("structured_table_available"))),
            ("结构化持有期规则数", _fmt(hp.get("structured_rule_count"))),
            ("结构化有效规则数", _fmt(hp.get("structured_valid_rule_count"))),
            ("名称提示份额数", _fmt(hp.get("name_hint_classes"))),
            ("结构化规则已覆盖名称提示份额数",
             _fmt(hp.get("structured_covered_hint_classes"))),
            ("未覆盖名称提示份额数", _fmt(hp.get("uncovered_hint_classes"))),
            ("未覆盖名称提示份额代码",
             "、".join(hp.get("uncovered_hint_codes") or []) or "无"),
            ("min_holding 非空份额数", _fmt(hp.get("min_holding_nonnull_count"))),
            ("组合表可用", _fmt((payload.get("portfolio") or {}).get("available"))),
            ("组合数", _fmt((payload.get("portfolio") or {}).get("portfolio_count"))),
            ("持仓记录数", _fmt((payload.get("portfolio") or {}).get("holding_count"))),
        ]),
        "",
        "## 数据缺口",
        "",
    ])
    if gaps:
        lines.append(_md_table(
            ["缺口", "级别", "标题", "详情", "建议"],
            [(g.get("gap_id"), g.get("severity"), g.get("title"),
              g.get("detail"), g.get("recommendation")) for g in gaps]))
    else:
        lines.append("未发现数据覆盖缺口。")
    lines.extend(["", "## 限制", ""])
    for item in payload.get("limitations") or _LIMITATIONS:
        lines.append(f"- {_fmt(item)}")
    lines.append("")
    return "\n".join(lines)


def export_data_gap_audit(payload: Mapping[str, Any], out_dir: Path | str, *,
                          prefix: str = "fund_data_gap_audit") -> dict[str, Path]:
    """写出审计 Markdown/JSON（仅写指定目录，拒绝覆盖）。"""
    md_text = render_data_gap_audit_markdown(payload)
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise WorkbenchDataError(f"out_dir 非法: {out_dir!r}")
    if not isinstance(prefix, str) or not prefix.strip() \
            or "/" in prefix or "\\" in prefix or ".." in prefix:
        raise WorkbenchDataError(f"prefix 非法: {prefix!r}")
    try:
        json_text = json.dumps(dict(payload), ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise WorkbenchDataError(f"审计 JSON 序列化失败: {exc}") from exc
    out = Path(out_dir)
    if out.exists() and not out.is_dir():
        raise WorkbenchDataError(f"out_dir 不是目录: {out}")
    targets = {"markdown": out / f"{prefix}.md", "json": out / f"{prefix}.json"}
    existing = [str(p) for p in targets.values() if p.exists()]
    if existing:
        raise FileExistsError(f"拒绝覆盖既有审计文件: {existing}")
    out.mkdir(parents=True, exist_ok=True)
    targets["markdown"].write_text(md_text, encoding="utf-8")
    targets["json"].write_text(json_text, encoding="utf-8")
    return targets
