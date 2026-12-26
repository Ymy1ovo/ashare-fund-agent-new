"""W8 销售服务费官方证据补录与审计覆盖专项测试（临时 SQLite）。"""
from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.sales_service_backfill import (  # noqa: E402
    apply_sales_service_backfill, plan_sales_service_backfill,
    validate_sales_service_manifest,
)
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
)
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

MANIFEST_PATH = (ROOT / "reports" / "evidence" / "w8_sales_service_2026-12-26"
                 / "sales_service_evidence_2026-12-26.json")
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")

FUNDS = [
    (76, "000001", "华夏成长混合", 105, "000001", "华夏成长混合"),
    (90, "000005", "嘉实增强信用债券", 119, "000005", "嘉实增强信用债券"),
    (81, "000021", "华夏优势增长混合", 110, "000021", "华夏优势增长混合"),
    (113, "001883", "中欧新动力混合", 142, "001883", "中欧新动力混合"),
]


def _real_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _make_db(tmp_path: Path, name: str = "w8.db") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        for fund_id, fcode, fname, sid, scode, sname in FUNDS:
            conn.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                (fund_id, fcode, fname, "unknown", "test", "2026-12-26T00:00:00"))
            conn.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, share_class_type, is_primary, "
                "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
                (sid, fund_id, scode, sname, "plain", 1, "test", "2026-12-26T00:00:00"))
    return db


# ================================================================ 证据清单校验
def test_real_manifest_valid_and_official_docs_verify():
    manifest = _real_manifest()
    v = validate_sales_service_manifest(manifest, base_dir=MANIFEST_PATH.parent)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 4
    by_code = {it["share_class_code"]: it for it in v["items"]}
    assert set(by_code) == {"000001", "000005", "000021", "001883"}
    for code, it in by_code.items():
        assert it["fee_type"] == "sales_service"
        assert it["is_annual"] == 1 and it["rate"] == 0.0
        assert it["evidence_level"] == "A"
        assert it["source"].endswith(".official_pdf")
        detail = json.loads(it["detail"])
        assert detail["documents"] and detail["clause_quote"]
        for doc in detail["documents"]:
            assert len(doc["pdf_sha256"]) == 64
            assert len(doc["text_sha256"]) == 64
            p = MANIFEST_PATH.parent / doc["text_file"]
            assert p.is_file()
            assert hashlib.sha256(p.read_bytes()).hexdigest() == doc["text_sha256"]
    d883 = json.loads(by_code["001883"]["detail"])
    assert "A类、E类基金份额不收取销售服务费" in d883["clause_quote"]
    assert "C类基金份额的销售服务费" in d883["clause_quote"]
    d001 = json.loads(by_code["000001"]["detail"])
    assert any("7.4.10.2.3销售服务费无" in q["quote_flat"]
               for doc in d001["documents"] for q in doc["quotes"])
    d005 = json.loads(by_code["000005"]["detail"])
    assert "基金费用的种类" in d005["clause_quote"]
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w


def test_manifest_validation_rejects_tampered_or_invalid():
    manifest = _real_manifest()
    base = MANIFEST_PATH.parent
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["rate"] = 0.005
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is True
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["rate"] = -0.1
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["rate"] = None
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["research_only"] = False
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["fee_type"] = "purchase"
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["share_class_code"] = "000001"
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64
    errs = validate_sales_service_manifest(bad, base_dir=base)["errors"]
    assert any("text_sha256" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款文本"
    errs = validate_sales_service_manifest(bad, base_dir=base)["errors"]
    assert any("未出现在第" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["quotes"][0]["page"] = 999
    assert validate_sales_service_manifest(bad, base_dir=base)["valid"] is False


# ================================================================ 干跑 / 应用 / 幂等 / 冲突
def test_dry_run_no_write_and_apply_backup_insert_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {"planned_insert": 4, "skip_existing": 0, "conflict": 0}
    assert res["inserted_count"] == 0
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    con = sqlite3.connect(db)
    try:
        assert con.execute(
            "SELECT COUNT(*) FROM fund_fee_rules WHERE fee_type='sales_service'"
        ).fetchone()[0] == 0
    finally:
        con.close()

    res = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 4
    assert res["after_summary"] == {"planned_insert": 0, "skip_existing": 4, "conflict": 0}
    bp = Path(res["backup_path"])
    assert bp.is_file() and res["backup_sha256"] == before
    assert hashlib.sha256(bp.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    assert res["db_before"]["sha256"] == before
    assert res["db_after"]["sha256"] != before
    assert res["db_after"]["sha256"] == hashlib.sha256(db.read_bytes()).hexdigest()
    assert res["db_after"]["integrity_check"] == "ok"
    assert res["db_after"]["foreign_key_violations"] == 0

    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = {str(r["share_class_code"]): dict(r) for r in con.execute(
            "SELECT sc.share_class_code, f.* FROM fund_fee_rules f "
            "JOIN fund_share_classes sc ON sc.share_class_id=f.share_class_id "
            "WHERE f.fee_type='sales_service'")}
    finally:
        con.close()
    assert len(rows) == 4
    for code, r in rows.items():
        assert r["rate"] == 0.0 and r["rate_original"] == 0.0
        assert r["tier_order"] == 0 and r["is_annual"] == 1
        assert r["evidence_level"] == "A"
        assert r["lower_bound"] is None and r["upper_bound"] is None
        assert r["holding_days_min"] is None and r["holding_days_max"] is None
        assert r["fetched_at"] == manifest["generated_at"]
        d = json.loads(r["detail"])
        assert d["documents"] and d["clause_quote"]
        assert "不构成正式投资建议" in d["disclaimer"]

    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["inserted_count"] == 0 and res2["summary"]["skip_existing"] == 4
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_existing_conflict_fails_closed_without_overwrite(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    apply_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_fee_rules SET rate=0.005 "
            "WHERE share_class_id=105 AND fee_type='sales_service'")
    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict" and plan["summary"]["conflict"] == 1
    res = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid
    con = sqlite3.connect(db)
    try:
        rate = con.execute(
            "SELECT rate FROM fund_fee_rules WHERE share_class_id=105 "
            "AND fee_type='sales_service'").fetchone()[0]
    finally:
        con.close()
    assert rate == 0.005


def test_missing_share_and_fund_mismatch_conflict(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    bad = copy.deepcopy(manifest)
    bad["rules"] = [bad["rules"][0]]
    bad["rules"][0]["share_class_code"] = "999999"
    plan = plan_sales_service_backfill(db, bad, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "share_class_not_found" for a in plan["actions"])

    bad2 = copy.deepcopy(manifest)
    bad2["rules"] = [bad2["rules"][1]]
    bad2["rules"][0]["fund_code"] = "000021"
    plan2 = plan_sales_service_backfill(db, bad2, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan2["actions"])


# ================================================================ 审计覆盖与优先级
def test_audit_sales_service_coverage_and_priority_item(tmp_path):
    db = _make_db(tmp_path)
    before = audit_data_coverage(db, generated_at="2026-12-26T15:00:00+08:00")
    assert before["fee_coverage"]["sales_service_classes"] == 0
    unc = before["lifecycle_coverage"]["by_status"]["unknown"]
    assert unc["sales_service_classes"] == 0
    assert unc["sales_service_missing_classes"] == 4

    prio_before = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-26")
    by_before = {x["item_id"]: x for x in prio_before["items"]}
    assert by_before["fee:sales_service_coverage"]["priority"] == "P2"
    assert by_before["fee:sales_service_coverage"]["count"] == 4

    apply_sales_service_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    after = audit_data_coverage(db)
    assert after["fee_coverage"]["sales_service_classes"] == 4
    unc2 = after["lifecycle_coverage"]["by_status"]["unknown"]
    assert unc2["sales_service_classes"] == 4
    assert unc2["sales_service_missing_classes"] == 0
    prio_after = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-26")
    ids_after = {x["item_id"] for x in prio_after["items"]}
    assert "fee:sales_service_coverage" not in ids_after
    assert [x for x in prio_after["items"]
            if x["item_id"] == "fee:sales_service_coverage"] == []