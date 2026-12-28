"""W11 终止份额申购/赎回费 CSRC EID 官方证据补录与审计覆盖专项测试（临时 SQLite）。"""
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
from app.fund.terminated_purchase_redeem_backfill import (  # noqa: E402
    apply_terminated_purchase_redeem_backfill,
    plan_terminated_purchase_redeem_backfill,
    validate_terminated_purchase_redeem_manifest,
)
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
)
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

MANIFEST_PATH = (
    ROOT / "reports" / "evidence" / "w11_terminated_purchase_redeem_2026-12-28"
    / "terminated_purchase_redeem_evidence_2026-12-28.json"
)
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")
EXPECTED_CODES = {"000022", "000023", "000092", "000093", "501033"}
EXPECTED_ROW_COUNTS = {"000022": 5, "000023": 3, "000092": 2, "000093": 4, "501033": 8}

# (fund_id, fund_code, fund_name, share_class_id, share_code)
FUNDS = [
    (501, "000022", "南方中债中期票据指数债券型发起式证券投资基金", 601, "000022"),
    (501, "000022", "南方中债中期票据指数债券型发起式证券投资基金", 602, "000023"),
    (502, "000091", "信诚新双盈分级债券型证券投资基金", 603, "000092"),
    (502, "000091", "信诚新双盈分级债券型证券投资基金", 604, "000093"),
    (503, "501033", "银华惠安定期开放混合型证券投资基金", 605, "501033"),
]


def _real_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _make_db(tmp_path: Path, name: str = "w11.db",
             lifecycle: str = "terminated") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        seen_funds = set()
        for fund_id, fcode, fname, sid, scode in FUNDS:
            if fund_id not in seen_funds:
                conn.execute(
                    "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                    "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                    (fund_id, fcode, fname, lifecycle, "test", "2026-12-28T00:00:00"))
                seen_funds.add(fund_id)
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
    v = validate_terminated_purchase_redeem_manifest(
        manifest, base_dir=MANIFEST_PATH.parent)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 5
    by_code = {it["share_class_code"]: it for it in v["items"]}
    assert set(by_code) == EXPECTED_CODES
    for code, it in by_code.items():
        assert it["evidence_level"] == "A"
        assert it["source"] == "csrc.eid.official_pdf"
        assert it["announcement_id"].startswith("CSRC-EID-")
        assert len(it["rows"]) == EXPECTED_ROW_COUNTS[code]
        types = [r["fee_type"] for r in it["rows"]]
        assert types.count("purchase") >= 1 and types.count("redemption") >= 1
        base_detail = json.loads(it["detail"])
        assert base_detail["documents"] and base_detail["clause_quote"]
        assert base_detail["effective_from"] is None and base_detail["effective_to"] is None
        assert "不构成正式投资建议" in base_detail["disclaimer"]
        assert "固定金额档位" in base_detail["tier_semantics_note"]
        for doc in base_detail["documents"]:
            assert len(doc["pdf_sha256"]) == 64 and len(doc["text_sha256"]) == 64
            p = MANIFEST_PATH.parent / doc["text_file"]
            assert p.is_file()
            assert hashlib.sha256(p.read_bytes()).hexdigest() == doc["text_sha256"]
    # specific anchors
    assert by_code["000022"]["has_class_mapping"] is True
    assert by_code["000023"]["has_class_mapping"] is True
    assert by_code["000092"]["has_class_mapping"] is True
    assert by_code["000093"]["has_class_mapping"] is True
    d022 = json.loads(by_code["000022"]["detail"])
    assert d022["class_mapping"]["method"] == "eid_detail_daily_nav_label"
    assert len(d022["fixed_fee_tiers"]) == 1
    assert d022["fixed_fee_tiers"][0]["amount_yuan"] == 1000.0
    rows022 = by_code["000022"]["rows"]
    p022 = [r for r in rows022 if r["fee_type"] == "purchase"]
    r022 = [r for r in rows022 if r["fee_type"] == "redemption"]
    assert [(t["lower_bound"], t["upper_bound"], t["rate"]) for t in p022] == [
        (0.0, 1000000.0, 0.005), (1000000.0, 5000000.0, 0.003)]
    assert [(t["holding_days_min"], t["holding_days_max"], t["rate"]) for t in r022] == [
        (0, 365, 0.001), (365, 730, 0.0005), (730, None, 0.0)]
    rows023 = by_code["000023"]["rows"]
    assert len(rows023) == 3
    assert [r for r in rows023 if r["fee_type"] == "purchase"][0]["rate"] == 0.0
    rows092 = by_code["000092"]["rows"]
    assert len(rows092) == 2 and all(r["rate"] == 0.0 for r in rows092)
    d092 = json.loads(by_code["000092"]["detail"])
    assert d092["class_mapping"]["method"] == "prospectus_share_code_mapping"
    assert d092["fixed_fee_tiers"] == []
    rows093 = by_code["000093"]["rows"]
    p093 = [r for r in rows093 if r["fee_type"] == "purchase"]
    assert [(t["lower_bound"], t["upper_bound"], t["rate"]) for t in p093] == [
        (0.0, 1000000.0, 0.006), (1000000.0, 2000000.0, 0.004),
        (2000000.0, 5000000.0, 0.002)]
    d501033 = json.loads(by_code["501033"]["detail"])
    assert "pension_rates" in d501033
    assert len(d501033["fixed_fee_tiers"]) == 1
    assert len([r for r in by_code["501033"]["rows"] if r["fee_type"] == "purchase"]) == 4
    assert len([r for r in by_code["501033"]["rows"] if r["fee_type"] == "redemption"]) == 4
    # residual gaps = 19 shares
    gaps = manifest["residual_gaps"]["items"]
    assert len(gaps) == 19
    gap_codes = {g["share_class_code"] for g in gaps}
    assert {"000007", "000091", "501055", "000060", "501003"} <= gap_codes
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w


def test_manifest_validation_rejects_tampered_or_invalid():
    manifest = _real_manifest()
    base = MANIFEST_PATH.parent
    cases = []
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["rate"] = 0.02
    assert validate_terminated_purchase_redeem_manifest(bad, base_dir=base)["valid"] is True
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["rate"] = -0.1; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["rate"] = 0.2; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["rate"] = None; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["research_only"] = False; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["source"] = "manager.official_pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["source_url"] = "https://example.com/a.pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["announcement_id"] = "CSRC-EID-999"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["evidence_level"] = "C"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["share_class_code"] = "000023"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["page"] = 999; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["effective_from"] = "2018-01-01"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["disclaimer"] = "仅研究用途"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["lower_bound"] = 10.0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][1]["lower_bound"] = 900000.0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["upper_bound"] = None; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"] = []; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["purchase_tiers"][0]["tier_order"] = 1; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["redemption_tiers"][0]["holding_days_min"] = 1; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["redemption_tiers"][1]["holding_days_min"] = 400; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["redemption_tiers"][0]["holding_days_max"] = None; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["redemption_tiers"] = []; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["fixed_fee_tiers"] = []; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["fixed_fee_tiers"][0]["amount_yuan"] = 0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["fixed_fee_tiers"][0]["unit"] = "元"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["class_mapping"]["quote"] = "不存在的标签"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][2]["detail"]["class_mapping"]["quote"] = "不存在的代码"; cases.append(bad)
    for i, b in enumerate(cases):
        res = validate_terminated_purchase_redeem_manifest(b, base_dir=base)
        assert res["valid"] is False, f"case {i} unexpectedly valid"


# ================================================================ 干跑 / 应用 / 幂等 / 冲突
def test_dry_run_no_write_and_apply_backup_insert_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {
        "planned_insert_shares": 5, "planned_insert_rows": 22,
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

    res = apply_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_shares"] == 5 and res["inserted_rows"] == 22
    assert res["after_summary"] == {
        "planned_insert_shares": 0, "planned_insert_rows": 0,
        "skip_existing_shares": 5, "skip_existing_rows": 22, "conflict": 0}
    bp = Path(res["backup_path"])
    assert bp.is_file() and res["backup_sha256"] == before
    assert hashlib.sha256(bp.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    assert res["db_before"]["sha256"] == before
    assert res["db_before"]["integrity_check"] == "ok"
    assert res["db_before"]["foreign_key_violations"] == 0
    assert res["db_after"]["sha256"] != before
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
    assert len(rows) == 22
    by_code: dict[str, list[dict]] = {}
    for r in rows:
        by_code.setdefault(r["share_class_code"], []).append(r)
    assert {c: len(v) for c, v in by_code.items()} == EXPECTED_ROW_COUNTS
    for r in rows:
        assert r["evidence_level"] == "A"
        assert r["source"] == "csrc.eid.official_pdf"
        assert r["source_name"]
        assert r["announcement_id"].startswith("CSRC-EID-")
        assert r["source_url"].endswith(r["announcement_id"].split("-")[-1])
        assert r["is_annual"] == 0
        assert r["rate_platform"] is None and r["platform_name"] is None
        assert r["holding_days_basis"] is None
        assert r["effective_from"] is None and r["effective_to"] is None
        assert r["fetched_at"] == manifest["generated_at"]
        assert r["lower_inferred"] in (0, 1)
        assert r["holding_days_min_inferred"] in (0, 1)
        assert 0.0 <= r["rate"] <= 0.10
        d = json.loads(r["detail"])
        assert d["documents"] and d["clause_quote"]
        assert d["effective_from"] is None and d["effective_to"] is None
        assert "不构成正式投资建议" in d["disclaimer"]
        assert d["fee_type"] == r["fee_type"] and d["tier_order"] == r["tier_order"]
        if r["fee_type"] == "purchase":
            assert r["lower_inclusive"] == 1 and r["upper_inclusive"] == 0
            assert r["lower_inferred"] == (1 if r["tier_order"] == 0 else 0)
            assert r["holding_days_min"] is None and r["holding_days_max"] is None
            assert r["holding_days_min_inclusive"] is None
        else:
            assert r["lower_bound"] is None and r["upper_bound"] is None
            assert r["holding_days_min_inclusive"] == 1
            assert r["holding_days_max_inclusive"] == 0
            assert r["holding_days_min_inferred"] == (1 if r["tier_order"] == 0 else 0)
    p022 = [r for r in by_code["000022"] if r["fee_type"] == "purchase"]
    assert [(r["lower_bound"], r["upper_bound"], r["rate"]) for r in p022] == [
        (0.0, 1000000.0, 0.005), (1000000.0, 5000000.0, 0.003)]
    r022 = [r for r in by_code["000022"] if r["fee_type"] == "redemption"]
    assert [(r["holding_days_min"], r["holding_days_max"], r["rate"]) for r in r022] == [
        (0, 365, 0.001), (365, 730, 0.0005), (730, None, 0.0)]
    p023 = [r for r in by_code["000023"] if r["fee_type"] == "purchase"]
    assert len(p023) == 1 and p023[0]["rate"] == 0.0 and p023[0]["upper_bound"] is None
    d022 = json.loads(p022[1]["detail"])
    assert d022["fixed_fee_tiers"][0]["amount_yuan"] == 1000.0
    assert d022["fixed_fee_tiers"][0]["lower_bound"] == 5000000.0
    assert d022["class_mapping"]["method"] == "eid_detail_daily_nav_label"

    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["inserted_shares"] == 0 and res2["inserted_rows"] == 0
    assert res2["summary"]["skip_existing_shares"] == 5
    assert res2["summary"]["skip_existing_rows"] == 22
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_existing_conflict_fails_closed_without_overwrite(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    apply_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_fee_rules SET rate=0.006 "
            "WHERE share_class_id=601 AND fee_type='purchase' AND tier_order=1")
    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict" and plan["summary"]["conflict"] == 1
    res = apply_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid
    con = sqlite3.connect(db)
    try:
        rate = con.execute(
            "SELECT rate FROM fund_fee_rules WHERE share_class_id=601 "
            "AND fee_type='purchase' AND tier_order=1").fetchone()[0]
    finally:
        con.close()
    assert rate == 0.006


def test_missing_share_fund_mismatch_nonterminated_partial_multishare_conflict(tmp_path):
    manifest = _real_manifest()
    # missing share
    db = _make_db(tmp_path, "missing.db")
    bad = copy.deepcopy(manifest)
    bad["rules"] = [bad["rules"][0]]
    bad["rules"][0]["share_class_code"] = "999999"
    plan = plan_terminated_purchase_redeem_backfill(
        db, bad, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "share_class_not_found" for a in plan["actions"])

    # fund code mismatch
    db2 = _make_db(tmp_path, "mismatch.db")
    with sqlite3.connect(db2) as con:
        con.execute("UPDATE fund_master SET fund_code_primary='000021' WHERE fund_id=501")
    plan2 = plan_terminated_purchase_redeem_backfill(
        db2, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan2["actions"])

    # non-terminated
    db3 = _make_db(tmp_path, "active.db", lifecycle="active")
    plan3 = plan_terminated_purchase_redeem_backfill(
        db3, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan3["status"] == "conflict"
    assert any(a.get("reason") == "fund_not_terminated" for a in plan3["actions"])

    # partial existing (only purchase row exists)
    db4 = _make_db(tmp_path, "partial.db")
    with sqlite3.connect(db4) as con:
        con.execute(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, rate, "
            "source, evidence_level, ingested_at, is_annual) VALUES (?,?,?,?,?,?,?,?)",
            (601, "purchase", 0, 0.005, "x", "C", "2026-12-28T00:00:00", 0))
    plan4 = plan_terminated_purchase_redeem_backfill(
        db4, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan4["status"] == "conflict"
    assert any(a.get("reason") == "partial_existing_rules" for a in plan4["actions"])

    # multi-share fund without class mapping (make 501033 fund have 2 shares)
    db5 = _make_db(tmp_path, "multi.db")
    with sqlite3.connect(db5) as con:
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, share_class_type, is_primary, "
            "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
            (9999, 503, "999998", "extra class", "plain", 0, "test",
             "2026-12-28T00:00:00"))
    plan5 = plan_terminated_purchase_redeem_backfill(
        db5, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan5["status"] == "conflict"
    assert any(a.get("reason") == "multi_share_fund_missing_class_mapping"
               for a in plan5["actions"])


# ================================================================ 审计覆盖与优先级
def test_audit_purchase_redeem_coverage_and_priority_item(tmp_path):
    db = _make_db(tmp_path)
    before = audit_data_coverage(db, generated_at="2026-12-28T09:30:00+08:00")
    fee_before = before["fee_coverage"]
    assert fee_before["purchase_classes"] == 0
    assert fee_before["redemption_classes"] == 0
    assert fee_before["purchase_redeem_both_classes"] == 0
    prio_before = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-28")
    by_before = {x["item_id"]: x for x in prio_before["items"]}
    assert by_before["fee:purchase_redeem_coverage"]["priority"] == "P1"
    assert by_before["fee:purchase_redeem_coverage"]["count"] == 5

    apply_terminated_purchase_redeem_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    after = audit_data_coverage(db)
    fee_after = after["fee_coverage"]
    assert fee_after["purchase_classes"] == 5
    assert fee_after["redemption_classes"] == 5
    assert fee_after["purchase_redeem_both_classes"] == 5
    prio_after = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-28")
    ids_after = {x["item_id"] for x in prio_after["items"]}
    assert "fee:purchase_redeem_coverage" not in ids_after
    assert [x for x in prio_after["items"]
            if x["item_id"] == "fee:purchase_redeem_coverage"] == []
