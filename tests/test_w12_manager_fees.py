"""W12 管理人官网历史法律文件费用补录专项测试（临时 SQLite）。"""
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
    apply_sales_service_backfill, validate_sales_service_manifest,
)
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
)
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

BASE = ROOT / "reports" / "evidence" / "w12_manager_official_2026-12-28"
MANIFEST_PATH = BASE / "manager_fee_evidence_2026-12-28.json"
SS_MANIFEST_PATH = BASE / "w12_sales_service_evidence_2026-12-28.json"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")
EXPECTED_CODES = {"000050", "000052", "000007", "000060", "020027",
                  "020028", "020029", "020035", "020036", "501020"}
EXPECTED_ROW_COUNTS = {
    "000050": 6, "000052": 3, "000007": 8, "000060": 5,
    "020027": 6, "020028": 3, "020029": 6, "020035": 8,
    "020036": 4, "501020": 6,
}
FUNDS = [
    (501, "000050", "长盛纯债债券型证券投资基金", 601, "000050"),
    (501, "000050", "长盛纯债债券型证券投资基金", 602, "000052"),
    (502, "000007", "鹏华国有企业债债券型证券投资基金", 603, "000007"),
    (503, "000060", "国联安中证股债动态策略指数证券投资基金", 604, "000060"),
    (504, "020027", "国泰信用债券型证券投资基金", 605, "020027"),
    (504, "020027", "国泰信用债券型证券投资基金", 606, "020028"),
    (505, "020029", "国泰创利债券型证券投资基金", 607, "020029"),
    (506, "020035", "国泰上证5年期国债交易型开放式指数证券投资基金联接基金", 608, "020035"),
    (506, "020035", "国泰上证5年期国债交易型开放式指数证券投资基金联接基金", 609, "020036"),
    (507, "501020", "国泰中证国有企业改革指数证券投资基金", 610, "501020"),
]


def _real_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _real_ss_manifest() -> dict:
    return json.loads(SS_MANIFEST_PATH.read_text(encoding="utf-8"))


def _make_db(tmp_path: Path, name: str = "w12.db",
             lifecycle: str = "terminated") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        seen = set()
        for fund_id, fcode, fname, sid, scode in FUNDS:
            if fund_id not in seen:
                conn.execute(
                    "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                    "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                    (fund_id, fcode, fname, lifecycle, "test", "2026-12-28T00:00:00"))
                seen.add(fund_id)
            conn.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, share_class_type, is_primary, "
                "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
                (sid, fund_id, scode, fname, "plain", 1 if scode == fcode else 0,
                 "test", "2026-12-28T00:00:00"))
    return db


# ================================================================ 证据清单校验
def test_real_manifest_valid_and_official_docs_verify():
    manifest = _real_manifest()
    v = validate_manager_fee_manifest(manifest, base_dir=BASE)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 10
    by_code = {it["share_class_code"]: it for it in v["items"]}
    assert set(by_code) == EXPECTED_CODES
    expected_sources = {
        "000050": "csfunds.com.cn.official_pdf", "000052": "csfunds.com.cn.official_pdf",
        "000007": "phfund.com.cn.official_pdf", "000060": "cpicfunds.com.official_pdf",
        "020027": "gtfund.com.official_pdf", "020028": "gtfund.com.official_pdf",
        "020029": "gtfund.com.official_pdf", "020035": "gtfund.com.official_pdf",
        "020036": "gtfund.com.official_pdf", "501020": "gtfund.com.official_pdf",
    }
    for code, it in by_code.items():
        assert it["evidence_level"] == "A"
        assert it["source"] == expected_sources[code]
        assert it["announcement_id"]
        assert len(it["rows"]) == EXPECTED_ROW_COUNTS[code]
        detail = json.loads(it["detail"])
        assert detail["documents"] and detail["clause_quote"]
        assert detail["effective_from"] is None and detail["effective_to"] is None
        assert "不构成正式投资建议" in detail["disclaimer"]
        assert detail["tier_semantics_note"]
        doc = detail["documents"][0]
        assert doc["kind"] == "manager_prospectus_update"
        assert doc["source_url"].startswith(("http://", "https://"))
        p = BASE / doc["text_file"]
        assert p.is_file()
        assert hashlib.sha256(p.read_bytes()).hexdigest() == doc["text_sha256"]
        if code in ("000050", "000052", "020027", "020028", "020035", "020036"):
            assert it["has_class_mapping"] is True
            assert detail["class_mapping"]["method"] == "eid_detail_daily_nav_label"
        else:
            assert it["has_class_mapping"] is False
    rows = {c: by_code[c]["rows"] for c in by_code}
    # 000007
    r007 = [r for r in rows["000007"] if r["fee_type"] == "redemption"]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r007] == [
        (0, 7, 0.015), (7, 30, 0.0075), (30, 90, 0.005),
        (90, 180, 0.003), (180, 730, 0.001), (730, None, 0.0)]
    d007 = json.loads(by_code["000007"]["detail"])
    assert d007["fixed_fee_tiers"][0]["amount_yuan"] == 1000.0
    assert "pension_rates" in d007
    # 000060
    p060 = [r for r in rows["000060"] if r["fee_type"] == "purchase"]
    assert [(t["lower_bound"], t["upper_bound"], t["rate"]) for t in p060] == [
        (0.0, 1000000.0, 0.015), (1000000.0, 5000000.0, 0.007)]
    # 020027 A / 020028 C
    p027 = [r for r in rows["020027"] if r["fee_type"] == "purchase"]
    r027 = [r for r in rows["020027"] if r["fee_type"] == "redemption"]
    assert [(t["lower_bound"], t["upper_bound"], t["rate"]) for t in p027] == [
        (0.0, 500000.0, 0.008), (500000.0, 2000000.0, 0.005),
        (2000000.0, 5000000.0, 0.003)]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r027] == [
        (0, 365, 0.001), (365, 730, 0.0005), (730, None, 0.0)]
    assert json.loads(by_code["020028"]["detail"])["class_mapping"]["quote"] == \
        "净值日报国泰信用债券C类(020028)"
    # 020029
    r029 = [r for r in rows["020029"] if r["fee_type"] == "redemption"]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r029] == [
        (0, 30, 0.001), (30, 180, 0.0005), (180, None, 0.0)]
    # 020035 A / 020036 C
    p035 = [r for r in rows["020035"] if r["fee_type"] == "purchase"]
    r035 = [r for r in rows["020035"] if r["fee_type"] == "redemption"]
    assert [(t["lower_bound"], t["upper_bound"], t["rate"]) for t in p035] == [
        (0.0, 500000.0, 0.005), (500000.0, 1000000.0, 0.004),
        (1000000.0, 2000000.0, 0.003), (2000000.0, 5000000.0, 0.0015)]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r035] == [
        (0, 7, 0.015), (7, 365, 0.001), (365, 730, 0.0005), (730, None, 0.0)]
    r036 = [r for r in rows["020036"] if r["fee_type"] == "redemption"]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r036] == [
        (0, 7, 0.015), (7, 30, 0.001), (30, None, 0.0)]
    # 501020 venue note
    d020 = json.loads(by_code["501020"]["detail"])
    assert "场内申购无申购费用" in d020["venue_note"]
    assert "固定 0.50%" in d020["venue_note"] or "固定0.50%" in d020["venue_note"]
    assert len(manifest["residual_gaps"]["items"]) == 9
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w

    ss = _real_ss_manifest()
    vs = validate_sales_service_manifest(ss, base_dir=BASE)
    assert vs["valid"] is True, vs["errors"]
    assert {it["share_class_code"] for it in vs["items"]} == {"000060", "020029", "501020"}
    for it in vs["items"]:
        assert it["rate"] == 0.0 and it["evidence_level"] == "A"
        assert it["fee_type"] == "sales_service" and it["is_annual"] == 1
    ss_text = SS_MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in ss_text, w


def test_manifest_validation_rejects_tampered_or_invalid():
    manifest = _real_manifest()
    cases = []
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["rate"] = 0.009
    assert validate_manager_fee_manifest(bad, base_dir=BASE)["valid"] is True
    bad = copy.deepcopy(manifest); bad["research_only"] = False; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["phase"] = "W11"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["allowed_sources"]["unknown.official_pdf"] = {"domains": ["x.com"], "source_name": "x"}; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["allowed_sources"]["csfunds.com.cn.official_pdf"]["domains"] = ["evil.com"]; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["source"] = "eastmoney.com"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["source_name"] = "第三方"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["source_url"] = "https://evil.com/a.pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["documents"][0]["source_url"] = "https://evil.com/a.pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["article_url"] = "https://evil.com/a.shtml"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["kind"] = "other"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["page"] = 999; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["announcement_id"] = ""; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["evidence_level"] = "C"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["detail"]["effective_from"] = "2017-01-01"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["detail"]["disclaimer"] = "仅研究用途"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["purchase_tiers"][0]["rate"] = 0.2; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["purchase_tiers"][1]["lower_bound"] = 1.0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["redemption_tiers"][1]["holding_days_min"] = 300; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["detail"]["fixed_fee_tiers"] = []; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["class_mapping"]["quote"] = "不存在标签"; cases.append(bad)
    for i, b in enumerate(cases):
        assert validate_manager_fee_manifest(b, base_dir=BASE)["valid"] is False, f"case {i} valid"


# ================================================================ 干跑 / 应用 / 幂等 / 冲突
def test_dry_run_no_write_and_apply_backup_insert_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_manager_fee_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {
        "planned_insert_shares": 10, "planned_insert_rows": 55,
        "skip_existing_shares": 0, "skip_existing_rows": 0, "conflict": 0}
    assert res["inserted_rows"] == 0 and res["inserted_shares"] == 0
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    con = sqlite3.connect(db)
    try:
        assert con.execute(
            "SELECT COUNT(*) FROM fund_fee_rules WHERE fee_type IN ('purchase','redemption')"
        ).fetchone()[0] == 0
    finally:
        con.close()

    res = apply_manager_fee_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_shares"] == 10 and res["inserted_rows"] == 55
    assert res["after_summary"] == {
        "planned_insert_shares": 0, "planned_insert_rows": 0,
        "skip_existing_shares": 10, "skip_existing_rows": 55, "conflict": 0}
    bp = Path(res["backup_path"])
    assert bp.is_file() and res["backup_sha256"] == before
    assert hashlib.sha256(bp.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    assert res["db_before"]["integrity_check"] == "ok"
    assert res["db_before"]["foreign_key_violations"] == 0
    assert res["db_after"]["sha256"] == hashlib.sha256(db.read_bytes()).hexdigest()
    assert res["db_after"]["integrity_check"] == "ok"
    assert res["db_after"]["foreign_key_violations"] == 0

    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT sc.share_class_code, f.* FROM fund_fee_rules f "
            "JOIN fund_share_classes sc ON sc.share_class_id=f.share_class_id "
            "WHERE f.fee_type IN ('purchase','redemption') "
            "ORDER BY sc.share_class_code, f.fee_type, f.tier_order")]
    finally:
        con.close()
    assert len(rows) == 55
    by_code: dict[str, list[dict]] = {}
    for r in rows:
        by_code.setdefault(r["share_class_code"], []).append(r)
    assert {c: len(v) for c, v in by_code.items()} == EXPECTED_ROW_COUNTS
    for r in rows:
        assert r["evidence_level"] == "A"
        assert r["announcement_id"]
        assert r["is_annual"] == 0
        assert r["effective_from"] is None and r["effective_to"] is None
        assert r["fetched_at"] == manifest["generated_at"]
        d = json.loads(r["detail"])
        assert d["documents"] and d["clause_quote"]
        assert "不构成正式投资建议" in d["disclaimer"]
        if r["fee_type"] == "purchase":
            assert r["lower_inclusive"] == 1 and r["upper_inclusive"] == 0
            assert r["holding_days_min"] is None and r["holding_days_max"] is None
        else:
            assert r["lower_bound"] is None and r["upper_bound"] is None
            assert r["holding_days_min_inclusive"] == 1
            assert r["holding_days_max_inclusive"] == 0
    assert json.loads(by_code["000007"][0]["detail"])["fixed_fee_tiers"]
    assert "pension_rates" in json.loads(by_code["000007"][0]["detail"])
    assert "venue_note" in json.loads(by_code["501020"][0]["detail"])
    assert "legacy_note" in json.loads(by_code["020029"][0]["detail"])

    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_manager_fee_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["inserted_shares"] == 0 and res2["inserted_rows"] == 0
    assert res2["summary"]["skip_existing_shares"] == 10
    assert res2["summary"]["skip_existing_rows"] == 55
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_sales_service_w12_manifest_apply_backup_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_ss_manifest()
    res = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        backup_prefix="fund_agent.backup_w12_manager_sales_service", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 3
    assert res["backup_sha256"] == before
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            "SELECT sc.share_class_code, f.* FROM fund_fee_rules f "
            "JOIN fund_share_classes sc ON sc.share_class_id=f.share_class_id "
            "WHERE f.fee_type='sales_service' ORDER BY sc.share_class_code")]
    finally:
        con.close()
    assert {r["share_class_code"] for r in rows} == {"000060", "020029", "501020"}
    for r in rows:
        assert r["rate"] == 0.0 and r["rate_original"] == 0.0
        assert r["is_annual"] == 1 and r["evidence_level"] == "A"
        assert r["source"].endswith(".official_pdf")
        d = json.loads(r["detail"])
        assert d["documents"] and d["clause_quote"]
        assert "不构成正式投资建议" in d["disclaimer"]
    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_sales_service_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups",
        backup_prefix="fund_agent.backup_w12_manager_sales_service", apply=True)
    assert res2["inserted_count"] == 0 and res2["summary"]["skip_existing"] == 3
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_existing_conflict_fails_closed_without_overwrite(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    apply_manager_fee_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_fee_rules SET rate=0.009 "
            "WHERE share_class_id=601 AND fee_type='purchase' AND tier_order=1")
    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_manager_fee_backfill(db, manifest, evidence_base_dir=BASE)
    assert plan["status"] == "conflict" and plan["summary"]["conflict"] == 1
    res = apply_manager_fee_backfill(
        db, manifest, evidence_base_dir=BASE, backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid
    con = sqlite3.connect(db)
    try:
        rate = con.execute(
            "SELECT rate FROM fund_fee_rules WHERE share_class_id=601 "
            "AND fee_type='purchase' AND tier_order=1").fetchone()[0]
    finally:
        con.close()
    assert rate == 0.009


def test_missing_share_fund_mismatch_nonterminated_partial_multishare_conflict(tmp_path):
    manifest = _real_manifest()
    db = _make_db(tmp_path, "missing.db")
    bad = copy.deepcopy(manifest)
    bad["rules"] = [bad["rules"][0]]
    bad["rules"][0]["share_class_code"] = "999999"
    plan = plan_manager_fee_backfill(db, bad, evidence_base_dir=BASE)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "share_class_not_found" for a in plan["actions"])

    db2 = _make_db(tmp_path, "mismatch.db")
    with sqlite3.connect(db2) as con:
        con.execute("UPDATE fund_master SET fund_code_primary='000051' WHERE fund_id=501")
    plan2 = plan_manager_fee_backfill(db2, manifest, evidence_base_dir=BASE)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan2["actions"])

    db3 = _make_db(tmp_path, "active.db", lifecycle="active")
    plan3 = plan_manager_fee_backfill(db3, manifest, evidence_base_dir=BASE)
    assert plan3["status"] == "conflict"
    assert any(a.get("reason") == "fund_not_terminated" for a in plan3["actions"])

    db4 = _make_db(tmp_path, "partial.db")
    with sqlite3.connect(db4) as con:
        con.execute(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, rate, "
            "source, evidence_level, ingested_at, is_annual) VALUES (?,?,?,?,?,?,?,?)",
            (601, "purchase", 0, 0.008, "x", "C", "2026-12-28T00:00:00", 0))
    plan4 = plan_manager_fee_backfill(db4, manifest, evidence_base_dir=BASE)
    assert plan4["status"] == "conflict"
    assert any(a.get("reason") == "partial_existing_rules" for a in plan4["actions"])

    db5 = _make_db(tmp_path, "nomap.db")
    bad5 = copy.deepcopy(manifest)
    bad5["rules"][0]["detail"].pop("class_mapping", None)
    plan5 = plan_manager_fee_backfill(db5, bad5, evidence_base_dir=BASE)
    assert plan5["status"] == "conflict"
    assert any(a.get("reason") == "multi_share_fund_missing_class_mapping"
               for a in plan5["actions"])


# ================================================================ 审计覆盖与优先级
def test_audit_purchase_redeem_coverage_and_priority_item(tmp_path):
    db = _make_db(tmp_path)
    before = audit_data_coverage(db, generated_at="2026-12-28T10:45:00+08:00")
    fee_before = before["fee_coverage"]
    assert fee_before["purchase_classes"] == 0
    assert fee_before["redemption_classes"] == 0
    assert fee_before["purchase_redeem_both_classes"] == 0
    prio_before = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-28")
    by_before = {x["item_id"]: x for x in prio_before["items"]}
    assert by_before["fee:purchase_redeem_coverage"]["priority"] == "P1"
    assert by_before["fee:purchase_redeem_coverage"]["count"] == 10

    apply_manager_fee_backfill(
        db, _real_manifest(), evidence_base_dir=BASE,
        backup_dir=tmp_path / "backups", apply=True)
    after = audit_data_coverage(db)
    fee_after = after["fee_coverage"]
    assert fee_after["purchase_classes"] == 10
    assert fee_after["redemption_classes"] == 10
    assert fee_after["purchase_redeem_both_classes"] == 10
    prio_after = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-28")
    ids_after = {x["item_id"] for x in prio_after["items"]}
    assert "fee:purchase_redeem_coverage" not in ids_after
