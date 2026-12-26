"""W10 终止份额销售服务费 CSRC EID 官方证据补录与审计覆盖专项测试（临时 SQLite）。"""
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
from app.fund.terminated_sales_service_backfill import (  # noqa: E402
    apply_terminated_sales_service_backfill,
    plan_terminated_sales_service_backfill,
    validate_terminated_sales_service_manifest,
)
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
)
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

MANIFEST_PATH = (
    ROOT / "reports" / "evidence" / "w10_terminated_sales_service_2026-12-26"
    / "terminated_sales_service_evidence_2026-12-26.json"
)
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")
EXPECTED_CODES = {
    "000007", "010059", "010080", "501000", "501002", "501023",
    "501027", "501033", "501055", "501069", "501072",
}


def _real_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _make_db(tmp_path: Path, name: str = "w10.db",
             lifecycle: str = "terminated") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    manifest = _real_manifest()
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        for idx, rule in enumerate(manifest["rules"], start=1):
            fund_id = 500 + idx
            sid = 600 + idx
            conn.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                (fund_id, rule["fund_code"], rule["fund_name"], lifecycle,
                 "test", "2026-12-26T00:00:00"))
            conn.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, share_class_type, is_primary, "
                "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
                (sid, fund_id, rule["share_class_code"], rule["fund_name"],
                 "plain", 1, "test", "2026-12-26T00:00:00"))
    return db


# ================================================================ 证据清单校验
def test_real_manifest_valid_and_official_docs_verify():
    manifest = _real_manifest()
    v = validate_terminated_sales_service_manifest(
        manifest, base_dir=MANIFEST_PATH.parent)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 11
    by_code = {it["share_class_code"]: it for it in v["items"]}
    assert set(by_code) == EXPECTED_CODES
    for code, it in by_code.items():
        assert it["fee_type"] == "sales_service"
        assert it["is_annual"] == 1 and it["rate"] == 0.0
        assert it["rate_original"] == 0.0 and it["tier_order"] == 0
        assert it["lower_bound"] is None and it["upper_bound"] is None
        assert it["holding_days_min"] is None and it["holding_days_max"] is None
        assert it["evidence_level"] == "A"
        assert it["source"] == "csrc.eid.official_pdf"
        assert it["announcement_id"].startswith("CSRC-EID-")
        assert it["source_url"].startswith(
            "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid=")
        assert it["source_url"].endswith(it["announcement_id"].split("-")[-1])
        detail = json.loads(it["detail"])
        assert detail["documents"] and detail["clause_quote"]
        assert detail["effective_from"] is None and detail["effective_to"] is None
        assert "不构成正式投资建议" in detail["disclaimer"]
        assert "单一份额" in detail["class_scope_note"]
        for doc in detail["documents"]:
            assert len(doc["pdf_sha256"]) == 64
            assert len(doc["text_sha256"]) == 64
            assert doc["kind"] in (
                "csrc_eid_prospectus_update",
                "csrc_eid_fund_contract",
                "csrc_eid_product_brief",
            )
            p = MANIFEST_PATH.parent / doc["text_file"]
            assert p.is_file()
            assert hashlib.sha256(p.read_bytes()).hexdigest() == doc["text_sha256"]
    # specific evidence anchors
    m = {r["share_class_code"]: r for r in manifest["rules"]}
    d007 = json.loads(by_code["000007"]["detail"])
    assert d007["documents"][0]["kind"] == "csrc_eid_fund_contract"
    assert "基金费用的种类" in d007["clause_quote"]
    assert "销售服务费" not in d007["clause_quote"]
    d501000 = json.loads(by_code["501000"]["detail"])
    assert any("销售服务费无0.00%" in q["quote_flat"]
               for doc in d501000["documents"] for q in doc["quotes"])
    assert d501000.get("boilerplate_mentions")
    d501023 = json.loads(by_code["501023"]["detail"])
    assert any("销售服务费0" in q["quote_flat"]
               for doc in d501023["documents"] for q in doc["quotes"])
    d501055 = json.loads(by_code["501055"]["detail"])
    assert {doc["doc_date"] for doc in d501055["documents"]} == {"2020-12-17"}
    assert any("销售服务费0.00%" in q["quote_flat"]
               for doc in d501055["documents"] for q in doc["quotes"])
    d501072 = json.loads(by_code["501072"]["detail"])
    assert any("销售服务费无" in q["quote_flat"]
               for doc in d501072["documents"] for q in doc["quotes"])
    d501033 = json.loads(by_code["501033"]["detail"])
    assert len(d501033["documents"]) == 1
    assert d501033["documents"][0]["doc_date"] == "2019-04-26"
    d010080 = json.loads(by_code["010080"]["detail"])
    assert d010080.get("boilerplate_mentions")
    gap_codes = {x["share_class_code"] for x in manifest["residual_gaps"]["items"]}
    assert gap_codes == {"000091", "000060", "000062", "020025",
                         "020029", "501003", "501020", "501035"}
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w


def test_manifest_validation_rejects_tampered_or_invalid():
    manifest = _real_manifest()
    base = MANIFEST_PATH.parent

    bad = copy.deepcopy(manifest)
    bad["rules"][0]["rate"] = 0.005
    assert validate_terminated_sales_service_manifest(bad, base_dir=base)["valid"] is True

    cases = []
    bad = copy.deepcopy(manifest); bad["rules"][0]["rate"] = -0.1; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["rate"] = None; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["research_only"] = False; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["fee_type"] = "purchase"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][1]["share_class_code"] = "000007"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["source"] = "manager.official_pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["source_url"] = "https://example.com/a.pdf"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["announcement_id"] = "CSRC-EID-999"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["evidence_level"] = "A-"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["kind"] = "other"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["eid_instance_id"] = 1; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["source_url"] = "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid=1"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款文本"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"][0]["page"] = 999; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["quotes"] = []; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["effective_from"] = "2018-01-01"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["detail"]["disclaimer"] = "仅研究用途"; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["pdf_bytes"] = 0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["page_count"] = 0; cases.append(bad)
    bad = copy.deepcopy(manifest); bad["rules"][0]["documents"][0]["text_file"] = "../outside.txt"; cases.append(bad)
    for i, b in enumerate(cases):
        res = validate_terminated_sales_service_manifest(b, base_dir=base)
        assert res["valid"] is False, f"case {i} unexpectedly valid"


# ================================================================ 干跑 / 应用 / 幂等 / 冲突
def test_dry_run_no_write_and_apply_backup_insert_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {"planned_insert": 11, "skip_existing": 0, "conflict": 0}
    assert res["inserted_count"] == 0
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    con = sqlite3.connect(db)
    try:
        assert con.execute(
            "SELECT COUNT(*) FROM fund_fee_rules WHERE fee_type='sales_service'"
        ).fetchone()[0] == 0
    finally:
        con.close()

    res = apply_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 11
    assert res["after_summary"] == {"planned_insert": 0, "skip_existing": 11, "conflict": 0}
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
        rows = {str(r["share_class_code"]): dict(r) for r in con.execute(
            "SELECT sc.share_class_code, f.* FROM fund_fee_rules f "
            "JOIN fund_share_classes sc ON sc.share_class_id=f.share_class_id "
            "WHERE f.fee_type='sales_service'")}
    finally:
        con.close()
    assert set(rows) == EXPECTED_CODES
    for code, r in rows.items():
        assert r["rate"] == 0.0 and r["rate_original"] == 0.0
        assert r["tier_order"] == 0 and r["is_annual"] == 1
        assert r["evidence_level"] == "A"
        assert r["source"] == "csrc.eid.official_pdf"
        assert r["source_name"]
        assert r["announcement_id"].startswith("CSRC-EID-")
        assert r["source_url"].endswith(r["announcement_id"].split("-")[-1])
        assert r["lower_bound"] is None and r["upper_bound"] is None
        assert r["holding_days_min"] is None and r["holding_days_max"] is None
        assert r["effective_from"] is None and r["effective_to"] is None
        assert r["fetched_at"] == manifest["generated_at"]
        d = json.loads(r["detail"])
        assert d["documents"] and d["clause_quote"]
        assert d["effective_from"] is None and d["effective_to"] is None
        assert "不构成正式投资建议" in d["disclaimer"]

    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["inserted_count"] == 0 and res2["summary"]["skip_existing"] == 11
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_existing_conflict_fails_closed_without_overwrite(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    apply_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_fee_rules SET rate=0.005 "
            "WHERE share_class_id=601 AND fee_type='sales_service'")
    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict" and plan["summary"]["conflict"] == 1
    res = apply_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid
    con = sqlite3.connect(db)
    try:
        rate = con.execute(
            "SELECT rate FROM fund_fee_rules WHERE share_class_id=601 "
            "AND fee_type='sales_service'").fetchone()[0]
    finally:
        con.close()
    assert rate == 0.005


def test_missing_share_fund_mismatch_nonterminated_multishare_conflict(tmp_path):
    manifest = _real_manifest()
    # missing share
    db = _make_db(tmp_path, "missing.db")
    bad = copy.deepcopy(manifest)
    bad["rules"] = [bad["rules"][0]]
    bad["rules"][0]["share_class_code"] = "999999"
    plan = plan_terminated_sales_service_backfill(
        db, bad, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "share_class_not_found" for a in plan["actions"])

    # fund code mismatch in DB
    db2 = _make_db(tmp_path, "mismatch.db")
    with sqlite3.connect(db2) as con:
        con.execute("UPDATE fund_master SET fund_code_primary='000021' WHERE fund_id=501")
    plan2 = plan_terminated_sales_service_backfill(
        db2, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan2["actions"])

    # non-terminated fund
    db3 = _make_db(tmp_path, "active.db", lifecycle="active")
    plan3 = plan_terminated_sales_service_backfill(
        db3, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan3["status"] == "conflict"
    assert any(a.get("reason") == "fund_not_terminated" for a in plan3["actions"])

    # multi-share fund not supported (fail-closed)
    db4 = _make_db(tmp_path, "multi.db")
    with sqlite3.connect(db4) as con:
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, share_class_type, is_primary, "
            "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
            (9999, 501, "999998", "extra class", "plain", 0, "test",
             "2026-12-26T00:00:00"))
    plan4 = plan_terminated_sales_service_backfill(
        db4, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan4["status"] == "conflict"
    assert any(a.get("reason") == "multi_share_fund_requires_class_mapping"
               for a in plan4["actions"])


# ================================================================ 审计覆盖与优先级
def test_audit_sales_service_coverage_and_priority_item(tmp_path):
    db = _make_db(tmp_path)
    before = audit_data_coverage(db, generated_at="2026-12-26T17:00:00+08:00")
    assert before["fee_coverage"]["sales_service_classes"] == 0
    term = before["lifecycle_coverage"]["by_status"]["terminated"]
    assert term["sales_service_classes"] == 0
    assert term["sales_service_missing_classes"] == 11

    prio_before = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-26")
    by_before = {x["item_id"]: x for x in prio_before["items"]}
    assert by_before["fee:sales_service_coverage"]["priority"] == "P2"
    assert by_before["fee:sales_service_coverage"]["count"] == 11

    apply_terminated_sales_service_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    after = audit_data_coverage(db)
    assert after["fee_coverage"]["sales_service_classes"] == 11
    term2 = after["lifecycle_coverage"]["by_status"]["terminated"]
    assert term2["sales_service_classes"] == 11
    assert term2["sales_service_missing_classes"] == 0
    prio_after = build_data_completeness_priorities(
        db, history_dir=None, as_of_date="2026-12-26")
    ids_after = {x["item_id"] for x in prio_after["items"]}
    assert "fee:sales_service_coverage" not in ids_after
    assert [x for x in prio_after["items"]
            if x["item_id"] == "fee:sales_service_coverage"] == []
