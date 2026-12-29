"""W16 创金合信官网 501035 历史 OOXML(.doc/.docx) 费用证据补录专项测试（临时 SQLite + 只读正式库）。"""
from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.manager_fee_backfill import (  # noqa: E402
    apply_manager_fee_backfill, plan_manager_fee_backfill,
    validate_manager_fee_manifest,
)
from app.fund.sales_service_backfill import (  # noqa: E402
    apply_sales_service_backfill, plan_sales_service_backfill,
    validate_sales_service_manifest,
)
from app.fund_research_workbench.data_access_ro import database_path  # noqa: E402
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

BASE = ROOT / "reports" / "evidence" / "w16_cjhx_501035_2026-12-29"
PR_MANIFEST = BASE / "manager_docx_fee_evidence_2026-12-29.json"
SS_MANIFEST = BASE / "w16_sales_service_evidence_2026-12-29.json"
LIVE_DB = Path(database_path())


def _pr() -> dict:
    return json.loads(PR_MANIFEST.read_text(encoding="utf-8"))


def _ss() -> dict:
    return json.loads(SS_MANIFEST.read_text(encoding="utf-8"))


def _make_db(tmp_path: Path, name: str = "w16.db", lifecycle: str = "terminated") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
            (501, "501035", "创金合信鼎鑫睿选定期开放混合型证券投资基金（LOF）",
             lifecycle, "test", "2026-12-29T00:00:00"))
        conn.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, share_class_type, is_primary, "
            "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
            (78, 501, "501035", "创金合信鼎鑫睿选定期开放混合型证券投资基金（LOF）",
             "plain", 1, "test", "2026-12-29T00:00:00"))
    return db


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ================================================================ 1. 真实清单校验
def test_real_w16_manifests_valid_and_501035_rows():
    pr = _pr()
    vp = validate_manager_fee_manifest(pr, base_dir=BASE)
    assert vp["valid"] is True, vp["errors"]
    assert len(vp["items"]) == 1
    it = vp["items"][0]
    assert it["share_class_code"] == "501035" and it["fund_code"] == "501035"
    assert it["source"] == "cjhxfund.com.official_docx"
    assert it["evidence_level"] == "A"
    assert it["announcement_id"] == "CJHXFUND-20190219110238968"
    rows = it["rows"]
    assert len(rows) == 8
    assert [(r["fee_type"], r["tier_order"], r["lower_bound"], r["upper_bound"], r["rate"])
            for r in rows if r["fee_type"] == "purchase"] == [
        ("purchase", 0, 0.0, 1000000.0, 0.015),
        ("purchase", 1, 1000000.0, 2000000.0, 0.010),
        ("purchase", 2, 2000000.0, 5000000.0, 0.006),
    ]
    assert [(r["tier_order"], r["holding_days_min"], r["holding_days_max"], r["rate"])
            for r in rows if r["fee_type"] == "redemption"] == [
        (0, 0, 7, 0.015), (1, 7, 30, 0.0075), (2, 30, 180, 0.005),
        (3, 180, 365, 0.0025), (4, 365, None, 0.0),
    ]
    for r in rows:
        assert r["effective_from"] is None and r["effective_to"] is None
    detail = json.loads(it["detail"])
    assert detail["phase"] == "W16"
    assert detail["source_type"] == "official_manager_docx_ooxml"
    assert detail["file_format"] == "docx_ooxml" and detail["file_extension"] == "doc"
    assert detail["file_bytes"] == 140312
    assert detail["file_sha256"] == (
        "c466bcbbdf2695c31020e64406f37d97329f201a0f9aae574f867913983ba9c7")
    assert detail["text_sha256"] == _sha(BASE / detail["documents"][0]["text_file"])
    assert detail["fixed_fee_tiers"][0]["lower_bound"] == 5000000.0
    assert detail["fixed_fee_tiers"][0]["amount_yuan"] == 1000.0
    assert detail["special_investor_rates"]["purchase_tiers"][0]["rate"] == 0.0015
    assert detail["cross_check_evidence"]["2018_prospectus"]["text_file"]
    assert "不构成正式投资建议" in detail["disclaimer"]
    doc = detail["documents"][0]
    assert doc["file_format"] == "docx_ooxml" and doc["file_extension"] == "doc"
    assert [(q["block_start"], q["block_end"]) for q in doc["quotes"]] == [
        (666, 674), (675, 685), (660, 665)]

    ss = _ss()
    vs = validate_sales_service_manifest(ss, base_dir=BASE)
    assert vs["valid"] is True, vs["errors"]
    assert len(vs["items"]) == 1
    si = vs["items"][0]
    assert si["share_class_code"] == "501035" and si["rate"] == 0.0
    assert si["source"] == "cjhxfund.com.official_docx"
    assert si["evidence_level"] == "A"
    sd = json.loads(si["detail"])
    assert sd["phase"] == "W16"
    assert sd["evidence_basis"] == "prospectus_fee_types_exclusion"
    assert sd["source_type"] == "official_manager_docx_ooxml"
    assert sd["documents"][0]["quotes"][0]["block_start"] == 1100
    assert sd["documents"][0]["quotes"][0]["block_end"] == 1126


# ================================================================ 2. 篡改拒绝
def test_tamper_rejects_bad_docx_evidence():
    pr = _pr()
    cases = []
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["source_url"] = "https://evil.com/x.doc"
    cases.append(("source_url", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["source_name"] = "非官方来源"
    cases.append(("source_name", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["file_sha256"] = "not-a-sha"
    cases.append(("file_sha256_format", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["file_bytes"] = 0
    cases.append(("file_bytes", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["file_extension"] = "pdf"
    cases.append(("file_extension", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["quotes"][0]["block_end"] = 99999
    cases.append(("block_end", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款文本"
    cases.append(("quote_flat", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64
    cases.append(("text_sha256", bad))
    bad = copy.deepcopy(pr)
    bad["rules"][0]["detail"]["fixed_fee_tiers"] = []
    cases.append(("fixed_fee_missing", bad))
    bad = copy.deepcopy(pr)
    bad["phase"] = "W11"
    cases.append(("phase", bad))
    for tag, bad in cases:
        v = validate_manager_fee_manifest(bad, base_dir=BASE)
        assert v["valid"] is False, tag

    ss = _ss()
    bad = copy.deepcopy(ss)
    bad["rules"][0]["documents"][0]["quotes"][0]["block_end"] = 99999
    assert validate_sales_service_manifest(bad, base_dir=BASE)["valid"] is False
    bad = copy.deepcopy(ss)
    bad["rules"][0]["documents"][0]["file_sha256"] = "not-a-sha"
    assert validate_sales_service_manifest(bad, base_dir=BASE)["valid"] is False


# ================================================================ 3. 临时库写入/幂等/冲突
def test_pr_ss_apply_backup_idempotent_and_conflict(tmp_path):
    db = _make_db(tmp_path)
    before = _sha(db)
    res = apply_manager_fee_backfill(
        db, _pr(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_test_pr")
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_shares"] == 1 and res["inserted_rows"] == 8
    assert res["backup_sha256"] == before
    assert Path(res["backup_path"]).is_file()
    mid = _sha(db)
    res2 = apply_manager_fee_backfill(
        db, _pr(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_test_pr")
    assert res2["applied"] is True and res2["inserted_rows"] == 0
    assert res2["summary"]["skip_existing_shares"] == 1
    assert res2["summary"]["skip_existing_rows"] == 8
    assert _sha(db) == mid

    # sales_service apply/idempotent
    res_s = apply_sales_service_backfill(
        db, _ss(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_test_ss")
    assert res_s["status"] == "ok" and res_s["applied"] is True
    assert res_s["inserted_count"] == 1
    assert res_s["backup_sha256"] == mid
    res_s2 = apply_sales_service_backfill(
        db, _ss(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_test_ss")
    assert res_s2["inserted_count"] == 0 and res_s2["summary"]["skip_existing"] == 1

    # conflict fails closed without overwrite
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_fee_rules SET rate=0.009 WHERE share_class_id=78 "
            "AND fee_type='purchase' AND tier_order=1")
    conflict_sha = _sha(db)
    plan = plan_manager_fee_backfill(db, _pr(), evidence_base_dir=BASE)
    assert plan["status"] == "conflict" and plan["summary"]["conflict"] == 1
    res_c = apply_manager_fee_backfill(
        db, _pr(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_test_pr")
    assert res_c["applied"] is False and _sha(db) == conflict_sha
    with sqlite3.connect(db) as con:
        rate = con.execute(
            "SELECT rate FROM fund_fee_rules WHERE share_class_id=78 "
            "AND fee_type='purchase' AND tier_order=1").fetchone()[0]
    assert rate == 0.009

    # audit coverage on temp DB after applying both (use fresh db)
    db2 = _make_db(tmp_path, "w16_audit.db")
    apply_manager_fee_backfill(
        db2, _pr(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_audit_pr")
    apply_sales_service_backfill(
        db2, _ss(), evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w16_audit_ss")
    audit = audit_data_coverage(db2)
    fc = audit["fee_coverage"]
    assert fc["purchase_classes"] == 1
    assert fc["redemption_classes"] == 1
    assert fc["purchase_redeem_both_classes"] == 1
    assert fc["sales_service_classes"] == 1


# ================================================================ 4. 正式库只读确认
def test_w16_live_db_501035_rules_and_db_guard():
    before = _sha(LIVE_DB)
    with sqlite3.connect("file:" + LIVE_DB.as_posix() + "?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(
            "SELECT r.fee_type, r.tier_order, r.lower_bound, r.upper_bound, "
            "r.holding_days_min, r.holding_days_max, r.rate, r.source, r.evidence_level "
            "FROM fund_fee_rules r JOIN fund_share_classes sc ON sc.share_class_id=r.share_class_id "
            "JOIN fund_master m ON m.fund_id=sc.fund_id "
            "WHERE m.fund_code_primary='501035' AND r.source='cjhxfund.com.official_docx' "
            "ORDER BY r.fee_type, r.tier_order").fetchall()]
    pr_rows = [r for r in rows if r["fee_type"] in ("purchase", "redemption")]
    assert len(pr_rows) == 8
    assert all(r["evidence_level"] == "A" for r in pr_rows)
    ss_rows = [r for r in rows if r["fee_type"] == "sales_service"]
    assert len(ss_rows) == 1 and ss_rows[0]["rate"] == 0.0
    assert ss_rows[0]["evidence_level"] == "A"
    plan = plan_manager_fee_backfill(LIVE_DB, _pr(), evidence_base_dir=BASE)
    assert plan["status"] == "ok" and plan["summary"]["planned_insert_rows"] == 0
    assert plan["summary"]["skip_existing_shares"] == 1
    assert plan["summary"]["skip_existing_rows"] == 8
    plan_s = plan_sales_service_backfill(LIVE_DB, _ss(), evidence_base_dir=BASE)
    assert plan_s["status"] == "ok" and plan_s["summary"]["skip_existing"] == 1
    assert plan_s["summary"]["planned_insert"] == 0
    assert _sha(LIVE_DB) == before
