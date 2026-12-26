"""W7 持有期/定期开放结构化规则补录（研究沙盒，不构成正式投资建议）。

- 从证据 manifest 校验规则与招募说明书全文 SHA256；
- 按 share_class_code 映射 share_class_id（要求主基金代码一致，防错配）；
- 幂等：已有相同规则跳过，已有冲突规则/缺失份额 fail-closed，不覆盖历史值；
- --apply 时先备份并校验 SHA256 + PRAGMA integrity_check，再事务写入；
- 禁止从基金名称推断天数，所有规则必须带来源、公告 ID、摘录与证据等级。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

PHASE = "W7"
VALID_MODES = ("none", "lock", "rolling")
VALID_KINDS = ("holding_period", "regular_open")
VALID_LEVELS = ("A", "A-", "B", "C")
DISCLAIMER = (
    "持有期/定期开放规则来自基金管理人公告与招募说明书（部分为联网检索摘要），"
    "仅用于研究沙盒数据覆盖与回测口径披露；一年=365天、三个月=90天为引擎近似，"
    "不替代基金合同正式文本，不构成正式投资建议。"
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return str(con.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        con.close()


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _check_rule(entry: Any, idx: int, base_dir: Path | None) -> tuple[list[str], dict[str, Any] | None]:
    prefix = f"rules[{idx}]"
    errors: list[str] = []
    if not isinstance(entry, Mapping):
        return [f"{prefix}: 必须是对象"], None
    fund_code = str(entry.get("fund_code") or "").strip()
    if not (len(fund_code) == 6 and fund_code.isdigit()):
        errors.append(f"{prefix}: fund_code 非法")
    raw_codes = entry.get("share_class_codes")
    share_codes: list[str] = []
    if not isinstance(raw_codes, list) or not raw_codes:
        errors.append(f"{prefix}: share_class_codes 必须是非空列表")
    else:
        for c in raw_codes:
            s = str(c or "").strip()
            if not (len(s) == 6 and s.isdigit()):
                errors.append(f"{prefix}: share_class_code 非法: {c!r}")
            elif s in share_codes:
                errors.append(f"{prefix}: 重复 share_class_code {s}")
            else:
                share_codes.append(s)
    kind = str(entry.get("rule_kind") or "").strip()
    if kind not in VALID_KINDS:
        errors.append(f"{prefix}: rule_kind 非法: {kind!r}")
    mode = str(entry.get("holding_period_mode") or "").strip()
    days = entry.get("holding_period_days")
    if mode not in VALID_MODES:
        errors.append(f"{prefix}: holding_period_mode 非法: {mode!r}")
    if isinstance(days, bool) or not isinstance(days, int) or days < 0:
        errors.append(f"{prefix}: holding_period_days 必须是非负整数")
    elif mode == "none" and days != 0:
        errors.append(f"{prefix}: mode=none 时 days 必须为 0")
    elif mode in ("lock", "rolling") and days <= 0:
        errors.append(f"{prefix}: mode={mode} 时 days 必须为正整数")
    if kind == "regular_open" and not (mode == "none" and days == 0):
        errors.append(f"{prefix}: regular_open 必须使用 none/0（不伪造 lock/rolling）")
    basis = str(entry.get("holding_period_basis") or "").strip()
    if not basis:
        errors.append(f"{prefix}: holding_period_basis 为空")
    closed = entry.get("closed_period_months")
    if closed is not None and (isinstance(closed, bool) or not isinstance(closed, int) or closed <= 0):
        errors.append(f"{prefix}: closed_period_months 非法")
    wmin = entry.get("open_window_min_business_days")
    wmax = entry.get("open_window_max_business_days")
    for name, val in (("open_window_min_business_days", wmin),
                      ("open_window_max_business_days", wmax)):
        if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val <= 0):
            errors.append(f"{prefix}: {name} 非法")
    if isinstance(wmin, int) and isinstance(wmax, int) and not isinstance(wmin, bool) \
            and not isinstance(wmax, bool) and wmin > wmax:
        errors.append(f"{prefix}: open_window_min 大于 max")
    eff_from = entry.get("effective_from")
    eff_to = entry.get("effective_to")
    if eff_from is not None and not _valid_date(eff_from):
        errors.append(f"{prefix}: effective_from 非法")
    if eff_to is not None and not _valid_date(eff_to):
        errors.append(f"{prefix}: effective_to 非法")
    if _valid_date(eff_from) and _valid_date(eff_to) and eff_to < eff_from:
        errors.append(f"{prefix}: effective_to 早于 effective_from")
    for field in ("source", "source_name", "source_url", "announcement_id",
                  "clause_quote", "evidence_level"):
        if not str(entry.get(field) or "").strip():
            errors.append(f"{prefix}: {field} 为空")
    source_url = str(entry.get("source_url") or "").strip()
    if source_url and not source_url.startswith(("http://", "https://")):
        errors.append(f"{prefix}: source_url 非法")
    level = str(entry.get("evidence_level") or "").strip()
    if level and level not in VALID_LEVELS:
        errors.append(f"{prefix}: evidence_level 非法: {level!r}")
    full_text_file = entry.get("full_text_file")
    text_sha = entry.get("text_sha256")
    verified = bool(entry.get("full_text_verified"))
    if full_text_file:
        if base_dir is None:
            errors.append(f"{prefix}: full_text_file 存在但缺少证据基准目录")
        else:
            ft_path = (Path(base_dir) / str(full_text_file)).resolve()
            try:
                ft_path.relative_to(Path(base_dir).resolve())
            except ValueError:
                errors.append(f"{prefix}: full_text_file 越界")
            else:
                if not ft_path.is_file():
                    errors.append(f"{prefix}: full_text_file 不存在: {full_text_file}")
                else:
                    text = ft_path.read_text(encoding="utf-8")
                    got_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    if not text_sha or got_sha != str(text_sha).strip().lower():
                        errors.append(f"{prefix}: text_sha256 与全文不一致")
                    elif not verified:
                        errors.append(f"{prefix}: 有全文但 full_text_verified 不为 true")
    else:
        if verified:
            errors.append(f"{prefix}: 无全文却标记 full_text_verified=true")
        if text_sha:
            errors.append(f"{prefix}: 无全文却提供 text_sha256")
    if errors:
        return errors, None
    detail = dict(entry.get("detail") or {}) if isinstance(entry.get("detail"), Mapping) else {}
    detail.update({
        "disclaimer": DISCLAIMER,
        "announcement_title": str(entry.get("announcement_title") or ""),
        "announcement_date": str(entry.get("announcement_date") or ""),
        "full_text_file": str(full_text_file) if full_text_file else None,
        "text_sha256": str(text_sha) if text_sha else None,
        "full_text_verified": verified,
        "evidence_level": level,
    })
    if entry.get("search_query") is not None:
        detail["search_query"] = str(entry.get("search_query"))
    base = {
        "fund_code": fund_code,
        "rule_kind": kind,
        "holding_period_mode": mode,
        "holding_period_days": days,
        "holding_period_basis": basis,
        "closed_period_months": closed,
        "open_window_min_business_days": wmin,
        "open_window_max_business_days": wmax,
        "effective_from": eff_from,
        "effective_to": eff_to,
        "source": str(entry.get("source") or "").strip(),
        "source_name": str(entry.get("source_name") or "").strip(),
        "source_url": source_url,
        "announcement_id": str(entry.get("announcement_id") or "").strip(),
        "evidence_level": level,
        "clause_quote": str(entry.get("clause_quote") or "").strip(),
        "evidence_sha256": str(text_sha).strip().lower() if text_sha else None,
        "detail": json.dumps(detail, ensure_ascii=False, sort_keys=True),
    }
    return [], {"share_class_codes": share_codes, **base}


def validate_holding_manifest(manifest: Any, *, base_dir: Path | str | None = None
                              ) -> dict[str, Any]:
    errors: list[str] = []
    rows: list[dict[str, Any]] = []
    if not isinstance(manifest, Mapping):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须是 JSON 对象"], "items": []}
    if manifest.get("research_only") is not True or manifest.get("is_formal_advice") is not False:
        errors.append("manifest 研究沙盒标识非法（research_only/is_formal_advice）")
    raw_rules = manifest.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        return {"valid": False, "error_count": 1,
                "errors": errors + ["rules 必须是非空列表"], "items": []}
    bdir = Path(base_dir) if base_dir is not None else None
    seen: set[str] = set()
    for idx, entry in enumerate(raw_rules):
        errs, parsed = _check_rule(entry, idx, bdir)
        errors.extend(errs)
        if parsed is None:
            continue
        for code in parsed["share_class_codes"]:
            if code in seen:
                errors.append(f"rules[{idx}]: 重复份额规则 {code}")
            seen.add(code)
            rows.append({"share_class_code": code, **{k: v for k, v in parsed.items()
                                                       if k != "share_class_codes"}})
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": rows}


def _rule_row_matches(existing: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    keys = ("holding_period_mode", "holding_period_days", "rule_kind",
            "holding_period_basis", "closed_period_months",
            "open_window_min_business_days", "open_window_max_business_days",
            "effective_from", "effective_to", "source", "source_name",
            "source_url", "announcement_id", "evidence_level",
            "clause_quote", "evidence_sha256", "detail")
    return all(existing.get(k) == expected.get(k) for k in keys)


def plan_holding_period_backfill(db_path: Path | str, manifest: Any, *,
                                 evidence_base_dir: Path | str | None = None
                                 ) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_holding_manifest(manifest, base_dir=evidence_base_dir)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    if not db.is_file():
        return {**base, "status": "invalid", "valid": False,
                "errors": [f"数据库文件不存在: {db}"], "summary": {"planned_insert": 0,
                                                                 "skip_existing": 0,
                                                                 "conflict": 0},
                "actions": []}
    items = validated["items"]
    codes = sorted({it["share_class_code"] for it in items})
    con = sqlite3.connect("file:" + db.resolve().as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        share_map: dict[str, dict[str, Any]] = {}
        for r in con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, sc.fund_id, "
                "m.fund_code_primary FROM fund_share_classes sc "
                "JOIN fund_master m ON m.fund_id = sc.fund_id"):
            share_map[str(r["share_class_code"])] = dict(r)
        existing: dict[int, dict[str, Any]] = {}
        has_table = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fund_holding_period_rules'"
        ).fetchone() is not None
        if has_table:
            for r in con.execute(
                    "SELECT rule_id, share_class_id, holding_period_mode, holding_period_days, "
                    "rule_kind, holding_period_basis, closed_period_months, "
                    "open_window_min_business_days, open_window_max_business_days, "
                    "effective_from, effective_to, source, source_name, source_url, "
                    "announcement_id, evidence_level, clause_quote, evidence_sha256, detail "
                    "FROM fund_holding_period_rules"):
                existing[int(r["share_class_id"])] = dict(r)
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
    for it in items:
        code = it["share_class_code"]
        row = share_map.get(code)
        if row is None:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "share_class_not_found", "expected_fund_code": it["fund_code"]})
            continue
        if str(row.get("fund_code_primary") or "") != it["fund_code"]:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "fund_code_mismatch",
                            "expected_fund_code": it["fund_code"],
                            "actual_fund_code": row.get("fund_code_primary"),
                            "share_class_id": int(row["share_class_id"])})
            continue
        sid = int(row["share_class_id"])
        cur = existing.get(sid)
        if cur is not None:
            if _rule_row_matches(cur, it):
                counts["skip_existing"] += 1
                actions.append({"share_class_code": code, "action": "skip_existing",
                                "share_class_id": sid, "reason": "identical_rule_exists"})
            else:
                counts["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "share_class_id": sid, "reason": "conflicting_rule_exists",
                                "existing_rule_id": int(cur["rule_id"])})
            continue
        counts["planned_insert"] += 1
        actions.append({"share_class_code": code, "action": "insert",
                        "share_class_id": sid, "rule": it})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_holding_period_backfill(db_path: Path | str, manifest: Any, *,
                                  evidence_base_dir: Path | str | None = None,
                                  backup_dir: Path | str | None = None,
                                  apply: bool = False,
                                  backup_prefix: str = "fund_agent.backup_w7_holding_period"
                                  ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_holding_period_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    if not apply:
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    inserts = [a for a in plan["actions"] if a["action"] == "insert"]
    before = {"sha256": _sha256_file(db), "size": db.stat().st_size,
              "integrity_check": _integrity(db)}
    if before["integrity_check"] != "ok":
        raise RuntimeError(f"写入前正式库 integrity_check 非 ok: {before['integrity_check']}")
    if not inserts:
        after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
                 "integrity_check": _integrity(db)}
        return {**plan, "applied": True, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None, "db_before": before,
                "db_after": after, "applied_at": _now_iso()}
    bdir = Path(backup_dir) if backup_dir is not None else (db.parent / "backups")
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    shutil.copy2(db, backup_path)
    backup_sha = _sha256_file(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != before["sha256"] or backup_integrity != "ok":
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before['sha256']} "
            f"integrity={backup_integrity}")
    from app.fund.migration_w7 import ensure_w7_schema
    ensure_w7_schema(db)
    now = _now_iso()
    con = sqlite3.connect(db, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN IMMEDIATE")
        for a in inserts:
            sid = int(a["share_class_id"])
            r = a["rule"]
            cur = con.execute(
                "SELECT rule_id, holding_period_mode, holding_period_days, rule_kind, "
                "holding_period_basis, closed_period_months, "
                "open_window_min_business_days, open_window_max_business_days, "
                "effective_from, effective_to, source, source_name, source_url, "
                "announcement_id, evidence_level, clause_quote, evidence_sha256, detail "
                "FROM fund_holding_period_rules WHERE share_class_id=?", (sid,)).fetchone()
            if cur is not None:
                if not _rule_row_matches(dict(cur), r):
                    raise RuntimeError(
                        f"份额 {a['share_class_code']} 已存在冲突规则，拒绝覆盖")
                continue
            con.execute(
                "INSERT INTO fund_holding_period_rules "
                "(share_class_id, holding_period_mode, holding_period_days, rule_kind, "
                "holding_period_basis, closed_period_months, "
                "open_window_min_business_days, open_window_max_business_days, "
                "effective_from, effective_to, source, source_name, source_url, "
                "announcement_id, evidence_level, clause_quote, evidence_sha256, "
                "detail, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, r["holding_period_mode"], int(r["holding_period_days"]),
                 r["rule_kind"], r["holding_period_basis"], r["closed_period_months"],
                 r["open_window_min_business_days"], r["open_window_max_business_days"],
                 r["effective_from"], r["effective_to"], r["source"], r["source_name"],
                 r["source_url"], r["announcement_id"], r["evidence_level"],
                 r["clause_quote"], r["evidence_sha256"], r["detail"], now))
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"持有期规则写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_holding_period_backfill(db, manifest,
                                              evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db)}
    return {**plan, "applied": True, "inserted_count": len(inserts),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}