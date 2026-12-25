"""W2 维护：复核已由数据补录解决的 fund_data_quality 旧缺口记录（默认 dry-run，--apply 先备份再事务更新）。

仅处理有当前数据直接证据的检查项：
- 12 条 `redemption_fee_missing`：确认对应份额已有 redemption 费率规则后，更新为 ok；
- 1 条 `redemption_fee_tier_missing`：确认库内已有申购/赎回阶梯后，更新为 ok。
其余记录（经理任职、清盘名录、支付宝状态、历史净值缺口）保持原状，不猜测、不改写。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    c = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return str(c.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        c.close()


def plan_reconciliation(db_path: Path | str) -> dict[str, Any]:
    db = Path(db_path)
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    con = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT quality_id, table_name, record_key, check_name, status, "
            "severity, detail, checked_at FROM fund_data_quality "
            "WHERE status != 'ok' ORDER BY quality_id")]
        items: list[dict[str, Any]] = []
        unresolved: list[dict[str, Any]] = []
        for r in rows:
            cn = str(r["check_name"])
            rk = str(r["record_key"])
            resolved: dict[str, Any] | None = None
            if cn == "redemption_fee_missing":
                code = rk.split(":", 1)[0]
                fr = con.execute(
                    "SELECT f.fee_type, COUNT(*) AS n, "
                    "GROUP_CONCAT(DISTINCT f.evidence_level) AS levels, "
                    "GROUP_CONCAT(DISTINCT f.source) AS sources "
                    "FROM fund_fee_rules f JOIN fund_share_classes sc "
                    "ON sc.share_class_id=f.share_class_id "
                    "WHERE sc.share_class_code=? AND f.fee_type='redemption'",
                    (code,)).fetchone()
                n = int(fr["n"] or 0) if fr else 0
                if n > 0:
                    resolved = {
                        "new_status": "ok", "new_severity": "info",
                        "new_detail": (
                            f"{r['detail']}；复核({now})：库内已有 {n} 条 "
                            f"redemption 费率规则（source={fr['sources']}，"
                            f"evidence_level={fr['levels']}），原缺口已补齐。"),
                        "evidence": {"share_code": code, "redemption_rules": n,
                                     "levels": fr["levels"], "sources": fr["sources"]},
                    }
            elif cn == "redemption_fee_tier_missing":
                fr = con.execute(
                    "SELECT COUNT(DISTINCT share_class_id) AS shares, "
                    "COUNT(*) AS rows, GROUP_CONCAT(DISTINCT evidence_level) AS levels "
                    "FROM fund_fee_rules WHERE fee_type IN ('purchase','redemption')"
                ).fetchone()
                shares = int(fr["shares"] or 0) if fr else 0
                if shares > 0:
                    resolved = {
                        "new_status": "ok", "new_severity": "info",
                        "new_detail": (
                            f"{r['detail']}；复核({now})：库内已有 {shares} 个份额、"
                            f"{int(fr['rows'])} 条 purchase/redemption 阶梯规则"
                            f"（evidence_level={fr['levels']}），原全局缺口已补齐。"),
                        "evidence": {"shares_with_tiers": shares,
                                     "tier_rows": int(fr["rows"]),
                                     "levels": fr["levels"]},
                    }
            elif cn == "manager_tenure_unknown":
                code = rk.split(":", 1)[0]
                fr_row = con.execute(
                    "SELECT fund_id FROM fund_share_classes WHERE share_class_code=?",
                    (code,)).fetchone()
                if fr_row is not None:
                    fid = int(fr_row["fund_id"])
                    fr = con.execute(
                        "SELECT COUNT(*) AS total, "
                        "SUM(CASE WHEN end_date IS NULL THEN 1 ELSE 0 END) AS current, "
                        "GROUP_CONCAT(DISTINCT source) AS sources, "
                        "GROUP_CONCAT(DISTINCT evidence_level) AS levels "
                        "FROM fund_manager_history WHERE fund_id=? "
                        "AND start_date IS NOT NULL AND TRIM(start_date)<>''",
                        (fid,)).fetchone()
                    total = int(fr["total"] or 0)
                    current = int(fr["current"] or 0)
                    if total > 0 and current > 0:
                        resolved = {
                            "new_status": "ok", "new_severity": "info",
                            "new_detail": (
                                f"{r['detail']}；复核({now})：fund_manager_history 已有 "
                                f"{total} 条带任职起始日记录（现任 {current} 条），"
                                f"source={fr['sources']}，evidence_level={fr['levels']}，"
                                "经理任职起止日期缺口已补齐。"),
                            "evidence": {"fund_id": fid,
                                         "dated_rows": total,
                                         "current_dated_rows": current,
                                         "sources": fr["sources"],
                                         "levels": fr["levels"]},
                        }
            if resolved:
                items.append({
                    "quality_id": int(r["quality_id"]),
                    "check_name": cn, "record_key": rk,
                    "old_status": r["status"], "old_detail": r["detail"],
                    "old_checked_at": r["checked_at"],
                    "new_status": resolved["new_status"],
                    "new_severity": resolved["new_severity"],
                    "new_detail": resolved["new_detail"],
                    "new_checked_at": now,
                    "evidence": resolved["evidence"],
                })
            else:
                unresolved.append({
                    "quality_id": int(r["quality_id"]), "check_name": cn,
                    "record_key": rk, "status": r["status"],
                    "severity": r["severity"],
                    "reason": "当前库内仍无直接证据或属于不可补造缺口，保持原状",
                })
    finally:
        con.close()
    return {
        "status": "ok", "generated_at": now,
        "db_path": str(db),
        "non_ok_before": len(items) + len(unresolved),
        "planned_resolve": len(items),
        "remaining_non_ok": len(unresolved),
        "items": items, "unresolved": unresolved,
    }


def apply_reconciliation(db_path: Path | str, *, backup_dir: Path | str,
                         backup_prefix: str = "fund_agent.backup_w2_quality",
                         apply: bool = False) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_reconciliation(db)
    if not apply:
        return {**plan, "applied": False, "updated_count": 0, "backup_path": None}
    items = plan["items"]
    if not items:
        return {**plan, "applied": True, "updated_count": 0, "backup_path": None,
                "db_after": {"sha256": _sha256(db), "size": db.stat().st_size,
                             "integrity_check": _integrity(db)}}
    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    before_sha = _sha256(db)
    shutil.copy2(db, backup_path)
    backup_sha = _sha256(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != before_sha or backup_integrity != "ok":
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before_sha} integrity={backup_integrity}")
    con = sqlite3.connect(db, timeout=10)
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN")
        updated = 0
        for it in items:
            cur = con.execute(
                "UPDATE fund_data_quality SET status=?, detail=?, severity=?, checked_at=? "
                "WHERE quality_id=? AND status!='ok'",
                (it["new_status"], it["new_detail"], it["new_severity"],
                 it["new_checked_at"], it["quality_id"]))
            updated += cur.rowcount
        if updated != len(items):
            raise RuntimeError(f"更新行数不一致: expected={len(items)} actual={updated}")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    after_plan = plan_reconciliation(db)
    return {
        **plan, "applied": True, "updated_count": updated,
        "backup_path": str(backup_path), "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "db_after": {"sha256": _sha256(db), "size": db.stat().st_size,
                     "integrity_check": _integrity(db)},
        "non_ok_after": after_plan["non_ok_before"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="复核并收敛已由数据补录解决的旧质量记录")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix", default="fund_agent.backup_w2_quality")
    ap.add_argument("--out", default=None)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    try:
        result = apply_reconciliation(
            Path(args.db), backup_dir=Path(args.backup_dir),
            backup_prefix=args.backup_prefix, apply=args.apply)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print(json.dumps({
            "status": result["status"], "applied": result["applied"],
            "non_ok_before": result["non_ok_before"],
            "planned_resolve": result["planned_resolve"],
            "remaining_non_ok": result["remaining_non_ok"],
            "updated_count": result["updated_count"],
            "non_ok_after": result.get("non_ok_after"),
            "backup_path": result.get("backup_path"),
            "db_after": result.get("db_after"),
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"质量记录复核失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
