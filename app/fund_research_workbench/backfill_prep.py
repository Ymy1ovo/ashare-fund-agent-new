"""阶段 3B-30：场外基金数据补录准备（只读清单、证据校验与回填演练）。

只读生成缺口清单与证据模板；严格校验补录清单；在只读连接上预演回填计划。
本模块不写正式数据库、不自动补录、不填 0；实际写入需官方来源证据、独立备份
与明确迁移授权。
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session, table_exists, valid_iso_date,
)

PHASE = "3B-30"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
BACKFILL_NOTE = (
    "数据补录准备仅用于研究沙盒：只读生成缺口清单与校验计划，不写正式库；"
    "实际补录需官方来源证据、独立备份与明确迁移授权；缺失项不填 0、不伪造。"
)

ALLOWED_FEE_TYPES = ("purchase", "redemption", "management", "custody", "sales_service")
ALLOWED_EVIDENCE_LEVELS = ("A", "A-", "B", "C")
_HINT_KEYWORDS = ("持有期", "滚动持有", "最短持有", "定开")
_CODE_RE = re.compile(r"^[0-9]{6}$")
_REQUIRED_TABLES = ("fund_master", "fund_share_classes", "fund_fee_rules")

_LIMITATIONS = (
    "本模块只读生成清单、校验证据与演练计划，不写入正式数据库。",
    "实际补录需官方来源证据、独立备份与明确迁移授权；缺失费率不填 0。",
    "rate=0 必须提供显式零费率证据（zero_fee_evidence），不得把缺失当 0。",
    "禁止从基金名称推断持有期天数；结构化持有期规则需合同/招募书等来源证据。",
)


def build_backfill_gap_manifest(db_path: Path | str, *,
                                generated_at: str | None = None) -> dict[str, Any]:
    """只读生成管理费/托管费/销售服务费等缺失清单与持有期名称提示清单。"""
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    with ro_session(db_path) as conn:
        missing = [t for t in _REQUIRED_TABLES if not table_exists(conn, t)]
        if missing:
            raise WorkbenchDataError(f"数据库缺少必需表: {missing}（fail-closed）")
        share_rows = [dict(r) for r in query(
            conn,
            "SELECT sc.share_class_id, sc.share_class_code, sc.share_class_name, "
            "sc.fund_id, m.fund_code_primary, m.fund_name "
            "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id=sc.fund_id "
            "ORDER BY sc.share_class_code",
            what="补录份额清单查询")]
        fee_rows = [dict(r) for r in query(
            conn,
            "SELECT share_class_id, fee_type FROM fund_fee_rules",
            what="现有费率查询")]
        existing: dict[int, set[str]] = {}
        for r in fee_rows:
            existing.setdefault(int(r["share_class_id"]), set()).add(str(r["fee_type"]))
        structured_table = table_exists(conn, "fund_holding_period_rules")
        structured_ids: set[int] = set()
        if structured_table:
            for r in query(conn, "SELECT share_class_id FROM fund_holding_period_rules",
                           what="结构化持有期查询"):
                structured_ids.add(int(r["share_class_id"]))

    missing_items: list[dict[str, Any]] = []
    missing_by_type = {ft: 0 for ft in ALLOWED_FEE_TYPES}
    hint_items: list[dict[str, Any]] = []
    for row in share_rows:
        sid = int(row["share_class_id"])
        have = existing.get(sid, set())
        missing_types = [ft for ft in ALLOWED_FEE_TYPES if ft not in have]
        if missing_types:
            for ft in missing_types:
                missing_by_type[ft] += 1
            missing_items.append({
                "share_class_id": sid,
                "share_code": str(row["share_class_code"]),
                "share_name": row["share_class_name"],
                "fund_id": int(row["fund_id"]),
                "fund_code": str(row["fund_code_primary"]),
                "fund_name": row["fund_name"],
                "missing_fee_types": missing_types,
            })
        names = f"{row['share_class_name'] or ''} {row['fund_name'] or ''}"
        hit = next((k for k in _HINT_KEYWORDS if k in names), None)
        if hit and (not structured_table or sid not in structured_ids):
            hint_items.append({
                "share_class_id": sid,
                "share_code": str(row["share_class_code"]),
                "share_name": row["share_class_name"],
                "fund_name": row["fund_name"],
                "hint_keyword": hit,
            })

    return {
        "phase": PHASE,
        "generated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": BACKFILL_NOTE,
        "summary": {
            "fund_count": len({int(r["fund_id"]) for r in share_rows}),
            "share_class_count": len(share_rows),
            "missing_fee_share_count": len(missing_items),
            "missing_fee_row_count": sum(len(i["missing_fee_types"]) for i in missing_items),
            "missing_by_fee_type": missing_by_type,
            "holding_period_hint_count": len(hint_items),
            "structured_holding_period_table_available": structured_table,
        },
        "missing_fee_items": missing_items,
        "holding_period_hint_items": hint_items,
        "limitations": list(_LIMITATIONS),
    }


def render_backfill_template_csv(manifest: Mapping[str, Any]) -> str:
    """把缺口清单渲染为待填证据 CSV（每个缺失费率一行，证据字段留空）。"""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "share_code", "share_name", "fund_name", "fee_type", "rate",
        "source_name", "source_url", "evidence_level", "effective_from",
        "zero_fee_evidence", "note",
    ])
    for item in manifest.get("missing_fee_items") or []:
        for fee_type in item.get("missing_fee_types") or []:
            writer.writerow([
                item.get("share_code", ""), item.get("share_name", ""),
                item.get("fund_name", ""), fee_type,
                "", "", "", "", "", "", "",
            ])
    return buf.getvalue()


def render_backfill_manifest_markdown(manifest: Mapping[str, Any]) -> str:
    """渲染数据补录准备清单 Markdown（仅展示缺口与限制，不写库）。"""
    s = manifest.get("summary") or {}
    lines = [
        "# 场外基金数据补录准备清单（研究沙盒）",
        "",
        f"> {manifest.get('notice') or BACKFILL_NOTE}",
        "",
        f"- research_only: {manifest.get('research_only')}",
        f"- is_formal_advice: {manifest.get('is_formal_advice')}",
        f"- generated_at: {manifest.get('generated_at')}",
        "",
        "## 缺口概览",
        "",
        "| 项目 | 值 |",
        "| --- | --- |",
        f"| 基金本体数 | {s.get('fund_count')} |",
        f"| 份额数 | {s.get('share_class_count')} |",
        f"| 缺失费率的份额数 | {s.get('missing_fee_share_count')} |",
        f"| 缺失费率条目数 | {s.get('missing_fee_row_count')} |",
        f"| 持有期名称提示份额数 | {s.get('holding_period_hint_count')} |",
        f"| 结构化持有期表可用 | {s.get('structured_holding_period_table_available')} |",
        "",
        "## 各费率缺失份额数",
        "",
        "| 费率类型 | 缺失份额数 |",
        "| --- | --- |",
    ]
    for ft in ALLOWED_FEE_TYPES:
        lines.append(f"| {ft} | {(s.get('missing_by_fee_type') or {}).get(ft)} |")
    lines += ["", "## 持有期名称提示（禁止从名称推断天数）", ""]
    hints = manifest.get("holding_period_hint_items") or []
    if not hints:
        lines.append("- 无")
    else:
        for item in hints:
            lines.append(
                f"- {item.get('share_code')} {item.get('share_name')} "
                f"（{item.get('fund_name')}）：提示关键词 `{item.get('hint_keyword')}`")
    lines += ["", "## 限制", ""]
    for x in manifest.get("limitations") or []:
        lines.append(f"- {x}")
    lines.append("")
    return "\n".join(lines)


def export_backfill_manifest(manifest: Mapping[str, Any], out_dir: Path | str,
                             *, prefix: str = "fund_data_backfill") -> dict[str, Path]:
    """写出 JSON/CSV/Markdown 补录准备文件；拒绝覆盖与非法前缀/空目录。"""
    if not isinstance(prefix, str) or not prefix.strip() or any(
            ch in prefix for ch in ("/", "\\", "..")):
        raise ValueError("prefix 非法：必须为非空文件名前缀且不含路径分隔符")
    out = Path(out_dir)
    if not out.is_dir():
        raise ValueError(f"输出目录不存在或不是目录: {out}")
    stamp = str(manifest.get("generated_at") or "")[:10] or "unknown"
    base = f"{prefix}_{stamp}"
    paths = {
        "json": out / f"{base}.json",
        "template_csv": out / f"{base}_template.csv",
        "report_md": out / f"{base}.md",
    }
    for p in paths.values():
        if p.exists():
            raise FileExistsError(f"拒绝覆盖已有文件: {p}")
    paths["json"].write_text(
        json.dumps(dict(manifest), ensure_ascii=False, indent=2), encoding="utf-8")
    paths["template_csv"].write_text(
        render_backfill_template_csv(manifest), encoding="utf-8", newline="\n")
    paths["report_md"].write_text(
        render_backfill_manifest_markdown(manifest), encoding="utf-8", newline="\n")
    return paths


def validate_backfill_manifest(manifest: Any) -> dict[str, Any]:
    """严格校验补录证据清单；拒绝缺来源、非法费率、重复键与无证据的 0 费率。"""
    raw = manifest.get("items") if isinstance(manifest, Mapping) else manifest
    errors: list[str] = []
    normalized: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须为 items 列表或包含 items 列表的对象"],
                "items": []}
    seen: set[tuple[str, str]] = set()
    for idx, item in enumerate(raw):
        prefix = f"items[{idx}]"
        if not isinstance(item, Mapping):
            errors.append(f"{prefix}: 必须是对象")
            continue
        code = str(item.get("share_code") or "").strip()
        if not _CODE_RE.match(code):
            errors.append(f"{prefix}: share_code 必须为 6 位 ASCII 数字")
        fee_type = str(item.get("fee_type") or "").strip()
        if fee_type not in ALLOWED_FEE_TYPES:
            errors.append(f"{prefix}: fee_type 非法（允许 {ALLOWED_FEE_TYPES}）")
        rate_raw = item.get("rate")
        rate: float | None = None
        if isinstance(rate_raw, bool) or rate_raw is None or str(rate_raw).strip() == "":
            errors.append(f"{prefix}: rate 缺失或非法")
        else:
            try:
                rate = float(rate_raw)
            except (TypeError, ValueError):
                errors.append(f"{prefix}: rate 必须为数值")
            else:
                if not math.isfinite(rate) or rate < 0 or rate > 1:
                    errors.append(f"{prefix}: rate 必须为 [0,1] 内有限数值")
        source_name = str(item.get("source_name") or "").strip()
        if not source_name:
            errors.append(f"{prefix}: source_name 不能为空")
        source_url = str(item.get("source_url") or "").strip()
        if not (source_url.startswith("http://") or source_url.startswith("https://")):
            errors.append(f"{prefix}: source_url 必须为 http(s) 链接")
        evidence_level = str(item.get("evidence_level") or "").strip()
        if evidence_level not in ALLOWED_EVIDENCE_LEVELS:
            errors.append(
                f"{prefix}: evidence_level 非法（允许 {ALLOWED_EVIDENCE_LEVELS}）")
        eff = item.get("effective_from")
        eff_norm: str | None = None
        if eff is not None and str(eff).strip():
            eff_norm = str(eff).strip()
            if not valid_iso_date(eff_norm):
                errors.append(f"{prefix}: effective_from 必须为 YYYY-MM-DD")
        zero_ev = str(item.get("zero_fee_evidence") or "").strip()
        if rate is not None and rate == 0 and not zero_ev:
            errors.append(f"{prefix}: rate=0 必须提供显式零费率证据 zero_fee_evidence")
        key = (code, fee_type)
        if key in seen:
            errors.append(f"{prefix}: 重复键 share_code+fee_type={key}")
        seen.add(key)
        normalized.append({
            "share_code": code,
            "fee_type": fee_type,
            "rate": rate,
            "source_name": source_name,
            "source_url": source_url,
            "evidence_level": evidence_level,
            "effective_from": eff_norm,
            "zero_fee_evidence": zero_ev or None,
            "note": str(item.get("note") or "").strip() or None,
        })
    return {
        "valid": not errors,
        "error_count": len(errors),
        "errors": errors,
        "items": normalized,
    }


def plan_backfill(db_path: Path | str, manifest: Any) -> dict[str, Any]:
    """只读预演回填计划：校验清单、检查份额存在性与已有费率冲突，不写库。"""
    validated = validate_backfill_manifest(manifest)
    base = {
        "phase": PHASE,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": BACKFILL_NOTE,
        "valid": validated["valid"],
        "errors": validated["errors"],
    }
    if not validated["valid"]:
        return {
            **base, "status": "invalid",
            "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
            "actions": [],
        }
    items = validated["items"]
    if not items:
        return {
            **base,
            "status": "ok",
            "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
            "actions": [],
        }
    codes = sorted({i["share_code"] for i in items})
    with ro_session(db_path) as conn:
        if not table_exists(conn, "fund_share_classes") or not table_exists(conn, "fund_fee_rules"):
            raise WorkbenchDataError("数据库缺少 fund_share_classes/fund_fee_rules（fail-closed）")
        rows = [dict(r) for r in query(
            conn,
            "SELECT share_class_id, share_class_code FROM fund_share_classes "
            "WHERE share_class_code IN (" + ",".join("?" for _ in codes) + ")",
            tuple(codes), what="补录份额核对")]
        code_to_sid = {str(r["share_class_code"]): int(r["share_class_id"]) for r in rows}
        sids = sorted(set(code_to_sid.values()))
        existing: dict[tuple[int, str], list[float]] = {}
        if sids:
            fee_rows = [dict(r) for r in query(
                conn,
                "SELECT share_class_id, fee_type, rate FROM fund_fee_rules "
                "WHERE share_class_id IN (" + ",".join("?" for _ in sids) + ")",
                tuple(sids), what="已有费率核对")]
            for r in fee_rows:
                existing.setdefault(
                    (int(r["share_class_id"]), str(r["fee_type"])), []).append(
                    float(r["rate"]) if r["rate"] is not None else float("nan"))
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
    for item in items:
        sid = code_to_sid.get(item["share_code"])
        if sid is None:
            counts["conflict"] += 1
            actions.append({**item, "action": "conflict",
                            "reason": "share_not_found"})
            continue
        old_rates = existing.get((sid, item["fee_type"]), [])
        if old_rates:
            same = any(math.isfinite(v) and math.isclose(
                v, item["rate"], rel_tol=0.0, abs_tol=1e-12) for v in old_rates)
            if same:
                counts["skip_existing"] += 1
                actions.append({**item, "action": "skip_existing",
                                "reason": "same_rate_exists"})
            else:
                counts["conflict"] += 1
                actions.append({**item, "action": "conflict",
                                "reason": "existing_different_rate",
                                "existing_rates": old_rates})
        else:
            counts["planned_insert"] += 1
            actions.append({**item, "action": "insert",
                            "share_class_id": sid})
    return {
        **base,
        "status": "ok" if counts["conflict"] == 0 else "conflict",
        "summary": counts,
        "actions": actions,
    }
