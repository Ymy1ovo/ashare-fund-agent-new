"""W9 持有期结构化规则官方证据升级专项测试（临时 SQLite）。"""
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

from app.fund.holding_period_backfill import apply_holding_period_backfill  # noqa: E402
from app.fund.holding_period_upgrade import (  # noqa: E402
    TARGET_SOURCE, apply_holding_upgrade, plan_holding_upgrade,
    validate_holding_upgrade_manifest,
)
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_backtest.adapter import build_rule_from_db  # noqa: E402
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402

W9_MANIFEST = (ROOT / "reports" / "evidence" / "w9_holding_period_eid_2026-12-26"
               / "holding_period_eid_evidence_2026-12-26.json")
W7_MANIFEST = (ROOT / "reports" / "evidence" / "w7_holding_period_2026-12-26"
               / "holding_period_evidence_2026-12-26.json")
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")

SHARES = [
    (95, "000053", "鹏华永诚一年定开债券", 124, "000053", "鹏华永诚一年定开债券A"),
    (33, "010006", "南方誉鼎一年持有期混合型证券投资基金", 43, "010006",
     "南方誉鼎一年持有期混合型证券投资基金"),
    (33, "010006", "南方誉鼎一年持有期混合型证券投资基金", 44, "010007",
     "南方誉鼎一年持有期混合型证券投资基金"),
    (34, "010046", "博时金福安一年持有期混合型发起式基金", 45, "010046",
     "博时金福安一年持有期混合型发起式基金"),
    (34, "010046", "博时金福安一年持有期混合型发起式基金", 46, "010047",
     "博时金福安一年持有期混合型发起式基金"),
    (39, "010074", "南方誉隆一年持有期混合型证券投资基金", 54, "010074",
     "南方誉隆一年持有期混合型证券投资基金"),
    (39, "010074", "南方誉隆一年持有期混合型证券投资基金", 55, "010075",
     "南方誉隆一年持有期混合型证券投资基金"),
    (40, "010078", "博时恒荣一年持有期混合型证券投资基金", 56, "010078",
     "博时恒荣一年持有期混合型证券投资基金"),
    (40, "010078", "博时恒荣一年持有期混合型证券投资基金", 57, "010079",
     "博时恒荣一年持有期混合型证券投资基金"),
    (42, "010096", "博远鑫享三个月持有期债券型证券投资基金", 59, "010096",
     "博远鑫享三个月持有期债券型证券投资基金"),
    (42, "010096", "博远鑫享三个月持有期债券型证券投资基金", 60, "010097",
     "博远鑫享三个月持有期债券型证券投资基金"),
    (42, "010096", "博远鑫享三个月持有期债券型证券投资基金", 61, "010098",
     "博远鑫享三个月持有期债券型证券投资基金"),
]


def _manifest() -> dict:
    return json.loads(W9_MANIFEST.read_text(encoding="utf-8"))


def _seed_w7_db(tmp_path: Path, name: str = "w9.db") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        masters = {}
        for fid, fcode, fname, _sid, _scode, _sname in SHARES:
            masters.setdefault(fid, (fcode, fname))
        for fid, (fcode, fname) in sorted(masters.items()):
            conn.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                (fid, fcode, fname, "unknown", "test", "2026-12-26T00:00:00"))
        for fid, _fc, _fn, sid, scode, sname in SHARES:
            conn.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, is_primary, source, ingested_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (sid, fid, scode, sname, 1, "test", "2026-12-26T00:00:00"))
    w7 = json.loads(W7_MANIFEST.read_text(encoding="utf-8"))
    res = apply_holding_period_backfill(
        db, w7, evidence_base_dir=W7_MANIFEST.parent,
        backup_dir=tmp_path / "backups_w7", apply=True)
    assert res["status"] == "ok" and res["inserted_count"] == 12
    return db


def _rows_by_code(db: Path) -> dict[str, dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT sc.share_class_code, r.* FROM fund_holding_period_rules r "
            "JOIN fund_share_classes sc ON sc.share_class_id=r.share_class_id"
        ).fetchall()
        return {str(r["share_class_code"]): dict(r) for r in rows}
    finally:
        con.close()


STRUCT_KEYS = (
    "holding_period_mode", "holding_period_days", "rule_kind",
    "holding_period_basis", "closed_period_months",
    "open_window_min_business_days", "open_window_max_business_days",
    "effective_from", "effective_to",
)


# ================================================================ 证据清单
def test_real_manifest_valid_and_eid_docs_verify():
    manifest = _manifest()
    v = validate_holding_upgrade_manifest(manifest, base_dir=W9_MANIFEST.parent)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 12
    by_code = {x["share_class_code"]: x for x in v["items"]}
    assert set(by_code) == {s[4] for s in SHARES}
    for code, it in by_code.items():
        assert it["evidence_level"] == "A"
        assert it["source"] == TARGET_SOURCE
        assert "eid.csrc.gov.cn" in it["source_url"]
        detail = json.loads(it["detail"])
        assert detail["documents"] and detail["clause_quote"]
        for doc in detail["documents"]:
            assert len(doc["pdf_sha256"]) == 64
            assert len(doc["text_sha256"]) == 64
            p = W9_MANIFEST.parent / doc["text_file"]
            assert p.is_file()
            assert hashlib.sha256(p.read_bytes()).hexdigest() == doc["text_sha256"]
    assert by_code["000053"]["rule_kind"] == "regular_open"
    assert (by_code["000053"]["holding_period_mode"], by_code["000053"]["holding_period_days"]) == ("none", 0)
    assert "封闭期" in by_code["000053"]["clause_quote"] and "开放期" in by_code["000053"]["clause_quote"]
    for code in ("010006", "010007", "010046", "010047", "010074",
                 "010075", "010078", "010079"):
        assert (by_code[code]["holding_period_mode"], by_code[code]["holding_period_days"]) == ("lock", 365)
    for code in ("010096", "010097", "010098"):
        assert (by_code[code]["holding_period_mode"], by_code[code]["holding_period_days"]) == ("lock", 90)
    assert "三个月" in by_code["010096"]["clause_quote"]
    text = W9_MANIFEST.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w


def test_manifest_validation_rejects_tampered_or_invalid():
    manifest = _manifest()
    base = W9_MANIFEST.parent
    bad = copy.deepcopy(manifest)
    bad["research_only"] = False
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["holding_period_days"] = 0
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["holding_period_mode"] = "lock"
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["share_class_codes"] = ["010006", "010006"]
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["evidence_level"] = "A-"
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["source"] = "eastmoney.announcement.official_text"
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["source_url"] = "https://www.chinaamc.com/x.pdf"
    errs = validate_holding_upgrade_manifest(bad, base_dir=base)["errors"]
    assert any("CSRC EID" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["text_sha256"] = "0" * 64
    errs = validate_holding_upgrade_manifest(bad, base_dir=base)["errors"]
    assert any("text_sha256" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["quotes"][0]["quote_flat"] = "不存在的条款"
    errs = validate_holding_upgrade_manifest(bad, base_dir=base)["errors"]
    assert any("未出现在第" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["documents"][0]["quotes"][0]["page"] = 999
    assert validate_holding_upgrade_manifest(bad, base_dir=base)["valid"] is False


# ================================================================ 干跑 / 升级 / 幂等 / 保留历史
def test_dry_run_apply_idempotent_and_history_preserved(tmp_path):
    db = _seed_w7_db(tmp_path)
    before_rows = _rows_by_code(db)
    assert sum(1 for r in before_rows.values() if r["evidence_level"] == "C") == 7
    assert sum(1 for r in before_rows.values() if r["evidence_level"] == "A-") == 5
    before_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _manifest()
    res = apply_holding_upgrade(
        db, manifest, evidence_base_dir=W9_MANIFEST.parent,
        backup_dir=tmp_path / "backups_w9", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {"planned_upgrade": 12, "skip_existing": 0, "conflict": 0}
    assert res["upgraded_count"] == 0
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before_sha

    res = apply_holding_upgrade(
        db, manifest, evidence_base_dir=W9_MANIFEST.parent,
        backup_dir=tmp_path / "backups_w9", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["upgraded_count"] == 12
    assert res["after_summary"] == {"planned_upgrade": 0, "skip_existing": 12, "conflict": 0}
    bp = Path(res["backup_path"])
    assert bp.is_file() and res["backup_sha256"] == before_sha
    assert hashlib.sha256(bp.read_bytes()).hexdigest() == before_sha
    assert res["backup_integrity_check"] == "ok"
    assert res["db_before"]["sha256"] == before_sha
    assert res["db_after"]["sha256"] != before_sha
    assert res["db_after"]["sha256"] == hashlib.sha256(db.read_bytes()).hexdigest()
    assert res["db_after"]["integrity_check"] == "ok"
    assert res["db_after"]["foreign_key_violations"] == 0

    after_rows = _rows_by_code(db)
    assert len(after_rows) == 12
    manifest_items = {x["share_class_code"]: x
                      for x in validate_holding_upgrade_manifest(
                          manifest, base_dir=W9_MANIFEST.parent)["items"]}
    for code, r in after_rows.items():
        old = before_rows[code]
        for key in STRUCT_KEYS:
            assert r[key] == old[key], (code, key)
        assert r["evidence_level"] == "A"
        assert r["source"] == TARGET_SOURCE
        assert "eid.csrc.gov.cn" in r["source_url"]
        assert r["announcement_id"].startswith("CSRC-EID-")
        assert len(r["evidence_sha256"]) == 64
        d = json.loads(r["detail"])
        item_d = json.loads(manifest_items[code]["detail"])
        assert d["documents"] == item_d["documents"]
        assert d["clause_quote"] == item_d["clause_quote"]
        prev = d["previous_evidence"]
        assert prev["evidence_level"] == old["evidence_level"]
        assert prev["source"] == old["source"]
        assert prev["clause_quote"] == old["clause_quote"]
        assert prev["evidence_sha256"] == old["evidence_sha256"]
        assert prev["detail"] == json.loads(old["detail"])

    mid = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_holding_upgrade(
        db, manifest, evidence_base_dir=W9_MANIFEST.parent,
        backup_dir=tmp_path / "backups_w9", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["upgraded_count"] == 0 and res2["summary"]["skip_existing"] == 12
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid


def test_conflicts_fail_closed_without_overwrite(tmp_path):
    manifest = _manifest()
    # structural mismatch
    db1 = _seed_w7_db(tmp_path, "c1.db")
    with sqlite3.connect(db1) as con:
        con.execute(
            "UPDATE fund_holding_period_rules SET holding_period_days=366 "
            "WHERE share_class_id=43")
    sha1 = hashlib.sha256(db1.read_bytes()).hexdigest()
    plan = plan_holding_upgrade(db1, manifest, evidence_base_dir=W9_MANIFEST.parent)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "structural_rule_mismatch" for a in plan["actions"])
    res = apply_holding_upgrade(db1, manifest, evidence_base_dir=W9_MANIFEST.parent,
                                backup_dir=tmp_path / "b1", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db1.read_bytes()).hexdigest() == sha1

    # existing rule missing
    db2 = _seed_w7_db(tmp_path, "c2.db")
    with sqlite3.connect(db2) as con:
        con.execute("DELETE FROM fund_holding_period_rules WHERE share_class_id=124")
    plan2 = plan_holding_upgrade(db2, manifest, evidence_base_dir=W9_MANIFEST.parent)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "existing_rule_missing" for a in plan2["actions"])

    # unexpected existing source
    db3 = _seed_w7_db(tmp_path, "c3.db")
    with sqlite3.connect(db3) as con:
        con.execute(
            "UPDATE fund_holding_period_rules SET source='manual.unknown' "
            "WHERE share_class_id=43")
    plan3 = plan_holding_upgrade(db3, manifest, evidence_base_dir=W9_MANIFEST.parent)
    assert plan3["status"] == "conflict"
    assert any(a.get("reason") == "unexpected_existing_source" for a in plan3["actions"])


def test_audit_and_adapter_after_upgrade(tmp_path):
    db = _seed_w7_db(tmp_path, "audit.db")
    apply_holding_upgrade(
        db, _manifest(), evidence_base_dir=W9_MANIFEST.parent,
        backup_dir=tmp_path / "backups_w9", apply=True)
    aud = audit_data_coverage(db)
    hp = aud["holding_period"]
    assert hp["structured_rule_count"] == 12
    assert hp["structured_valid_rule_count"] == 12
    assert hp["structured_covered_hint_classes"] == 12
    assert hp["uncovered_hint_codes"] == []
    assert all(g["gap_id"] != "holding_period_structured_data" for g in aud["gaps"])
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    r = build_rule_from_db(db, "010006", require_fee_tiers=False)
    assert (r.holding_period_mode, r.holding_period_days) == ("lock", 365)
    r2 = build_rule_from_db(db, "010096", require_fee_tiers=False)
    assert (r2.holding_period_mode, r2.holding_period_days) == ("lock", 90)
    r3 = build_rule_from_db(db, "000053", require_fee_tiers=False)
    assert (r3.holding_period_mode, r3.holding_period_days) == ("none", 0)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before