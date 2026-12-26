"""W7 持有期/定期开放结构化规则补录与审计覆盖专项测试（临时 SQLite）。"""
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

from app.fund.holding_period_backfill import (  # noqa: E402
    DISCLAIMER, apply_holding_period_backfill, plan_holding_period_backfill,
    validate_holding_manifest,
)
from app.fund.ingest_user_funds import db_fingerprint  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.migration_w7 import ensure_w7_schema  # noqa: E402
from app.fund_backtest.adapter import build_rule_from_db  # noqa: E402
from app.fund_backtest.models import FundRuleError  # noqa: E402
from app.fund_research_workbench.data_gap_audit import (  # noqa: E402
    audit_data_coverage, render_data_gap_audit_markdown,
)

MANIFEST_PATH = (ROOT / "reports" / "evidence" / "w7_holding_period_2026-12-26"
                 / "holding_period_evidence_2026-12-26.json")
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")

SHARES = [
    # fund_id, fund_code_primary, fund_name, share_class_id, share_code
    (95, "000053", "鹏华永诚一年定开债券", 124, "000053",
     "鹏华永诚一年定开债券A"),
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


def _make_db(tmp_path: Path, name: str = "w7.db") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    masters = {}
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        for fund_id, fcode, fname, _sid, _scode, _sname in SHARES:
            masters.setdefault(fund_id, (fcode, fname))
        for fund_id, (fcode, fname) in sorted(masters.items()):
            conn.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
                (fund_id, fcode, fname, "unknown", "test", "2026-12-26T00:00:00"))
        for fund_id, _fcode, _fname, sid, scode, sname in SHARES:
            conn.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, is_primary, source, ingested_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (sid, fund_id, scode, sname, 1, "test", "2026-12-26T00:00:00"))
        for sid in (43, 44, 45, 46, 54, 55, 56, 57, 59, 60, 61, 124):
            conn.execute(
                "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, source, evidence_level, ingested_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (sid, "purchase", 0, 0.0, None, 0.015, "test", "C", "2026-12-26T00:00:00"))
            conn.execute(
                "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, source, evidence_level, ingested_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (sid, "redemption", 0, 0.0, None, 0.0, "test", "C", "2026-12-26T00:00:00"))
    return db


def _real_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _rules_by_code(db: Path) -> dict[str, dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT sc.share_class_code, r.* FROM fund_holding_period_rules r "
            "JOIN fund_share_classes sc ON sc.share_class_id = r.share_class_id"
        ).fetchall()
        return {str(r["share_class_code"]): dict(r) for r in rows}
    finally:
        con.close()


# ================================================================ 迁移与约束
def test_w7_migration_creates_table_idempotent(tmp_path):
    db = _make_db(tmp_path)
    first = ensure_w7_schema(db)
    assert first["exists"] is True and first["created"] is False and first["rows"] == 0
    second = ensure_w7_schema(db)
    assert second["created"] is False and second["exists"] is True
    con = sqlite3.connect(db)
    try:
        names = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "fund_holding_period_rules" in names
        idx = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        assert "idx_fund_hp_rules_mode" in idx
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()


def test_w7_table_constraints_reject_invalid_rows(tmp_path):
    db = _make_db(tmp_path)
    con = sqlite3.connect(db)
    con.execute("PRAGMA foreign_keys = ON")
    try:
        base = dict(share_class_id=43, holding_period_mode="lock",
                    holding_period_days=365, rule_kind="holding_period",
                    holding_period_basis="annual_corresponding_date_lock",
                    source="test", evidence_level="A-",
                    clause_quote="q", ingested_at="2026-12-26T00:00:00")
        bad_cases = [
            {**base, "holding_period_mode": "bad"},
            {**base, "holding_period_mode": "none", "holding_period_days": 365},
            {**base, "holding_period_mode": "lock", "holding_period_days": 0},
            {**base, "holding_period_days": -1},
            {**base, "evidence_level": "Z"},
            {**base, "rule_kind": "regular_open"},
            {**base, "share_class_id": 99999},
        ]
        for case in bad_cases:
            with pytest.raises(sqlite3.IntegrityError):
                con.execute(
                    "INSERT INTO fund_holding_period_rules "
                    "(share_class_id, holding_period_mode, holding_period_days, "
                    "rule_kind, holding_period_basis, source, evidence_level, "
                    "clause_quote, ingested_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (case["share_class_id"], case["holding_period_mode"],
                     case["holding_period_days"], case["rule_kind"],
                     case["holding_period_basis"], case["source"],
                     case["evidence_level"], case["clause_quote"],
                     case["ingested_at"]))
        con.execute(
            "INSERT INTO fund_holding_period_rules "
            "(share_class_id, holding_period_mode, holding_period_days, "
            "rule_kind, holding_period_basis, source, evidence_level, "
            "clause_quote, ingested_at) VALUES (43,'lock',365,'holding_period',"
            "'b','test','A-','q','2026-12-26T00:00:00')")
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO fund_holding_period_rules "
                "(share_class_id, holding_period_mode, holding_period_days, "
                "rule_kind, holding_period_basis, source, evidence_level, "
                "clause_quote, ingested_at) VALUES (43,'lock',30,'holding_period',"
                "'b','test','A-','q','2026-12-26T00:00:00')")
        con.rollback()
    finally:
        con.close()


# ================================================================ 证据清单
def test_real_manifest_valid_and_hashes_match():
    manifest = _real_manifest()
    v = validate_holding_manifest(manifest, base_dir=MANIFEST_PATH.parent)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 12
    assert manifest["research_only"] is True
    assert manifest["is_formal_advice"] is False
    rows = {it["share_class_code"]: it for it in v["items"]}
    assert set(rows) == {s[4] for s in SHARES}
    assert rows["000053"]["rule_kind"] == "regular_open"
    assert rows["000053"]["holding_period_mode"] == "none"
    assert rows["000053"]["holding_period_days"] == 0
    assert rows["000053"]["closed_period_months"] == 12
    assert rows["000053"]["open_window_min_business_days"] == 5
    assert rows["000053"]["open_window_max_business_days"] == 20
    for code in ("010006", "010007", "010046", "010047", "010074",
                 "010075", "010078", "010079"):
        assert (rows[code]["holding_period_mode"], rows[code]["holding_period_days"]) == ("lock", 365)
    for code in ("010096", "010097", "010098"):
        assert (rows[code]["holding_period_mode"], rows[code]["holding_period_days"]) == ("lock", 90)
    for code in ("000053", "010006", "010007", "010046", "010047"):
        assert rows[code]["evidence_level"] == "A-"
        assert rows[code]["evidence_sha256"]
    for code in ("010074", "010075", "010078", "010079",
                 "010096", "010097", "010098"):
        assert rows[code]["evidence_level"] == "C"
        assert rows[code]["evidence_sha256"] is None
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    for w in FORBIDDEN:
        assert w not in text, w


def test_manifest_validation_rejects_bad_entries():
    manifest = _real_manifest()
    base_dir = MANIFEST_PATH.parent
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["holding_period_days"] = 0
    assert validate_holding_manifest(bad, base_dir=base_dir)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["holding_period_mode"] = "lock"
    assert validate_holding_manifest(bad, base_dir=base_dir)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["clause_quote"] = ""
    assert validate_holding_manifest(bad, base_dir=base_dir)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["share_class_codes"] = ["010006", "010006"]
    assert validate_holding_manifest(bad, base_dir=base_dir)["valid"] is False
    bad = copy.deepcopy(manifest)
    bad["rules"][1]["text_sha256"] = "0" * 64
    errs = validate_holding_manifest(bad, base_dir=base_dir)["errors"]
    assert any("text_sha256" in e for e in errs)
    bad = copy.deepcopy(manifest)
    bad["research_only"] = False
    assert validate_holding_manifest(bad, base_dir=base_dir)["valid"] is False


# ================================================================ 干跑/应用/幂等/冲突
def test_dry_run_does_not_modify_db(tmp_path):
    db = _make_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_holding_period_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=False)
    assert res["status"] == "ok" and res["applied"] is False
    assert res["summary"] == {"planned_insert": 12, "skip_existing": 0, "conflict": 0}
    assert res["inserted_count"] == 0
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT COUNT(*) FROM fund_holding_period_rules").fetchone()[0] == 0
    finally:
        con.close()


def test_apply_backup_verify_insert_and_idempotent(tmp_path):
    db = _make_db(tmp_path)
    before_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = _real_manifest()
    res = apply_holding_period_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 12
    assert res["after_summary"] == {"planned_insert": 0, "skip_existing": 12, "conflict": 0}
    bp = Path(res["backup_path"])
    assert bp.is_file()
    assert res["backup_sha256"] == before_sha
    assert hashlib.sha256(bp.read_bytes()).hexdigest() == before_sha
    assert res["backup_integrity_check"] == "ok"
    assert res["db_before"]["sha256"] == before_sha
    assert res["db_after"]["sha256"] == hashlib.sha256(db.read_bytes()).hexdigest()
    assert res["db_after"]["sha256"] != before_sha
    assert res["db_after"]["integrity_check"] == "ok"
    rules = _rules_by_code(db)
    assert len(rules) == 12
    assert rules["000053"]["rule_kind"] == "regular_open"
    assert rules["000053"]["holding_period_mode"] == "none"
    assert rules["000053"]["holding_period_days"] == 0
    assert rules["010006"]["holding_period_days"] == 365
    assert rules["010006"]["announcement_id"] == "AN202510101759324313"
    assert rules["010006"]["evidence_level"] == "A-"
    assert rules["010096"]["holding_period_days"] == 90
    assert rules["010096"]["evidence_level"] == "C"
    d = json.loads(rules["010006"]["detail"])
    assert d["full_text_verified"] is True and d["disclaimer"] == DISCLAIMER
    d_c = json.loads(rules["010096"]["detail"])
    assert d_c["full_text_verified"] is False
    fp = db_fingerprint(db)
    assert "fund_holding_period_rules" in fp["row_counts"]
    assert fp["row_counts"]["fund_holding_period_rules"] == 12

    mid_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    res2 = apply_holding_period_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res2["status"] == "ok" and res2["applied"] is True
    assert res2["inserted_count"] == 0
    assert res2["summary"]["skip_existing"] == 12
    assert res2["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid_sha


def test_existing_conflict_fails_closed_without_overwrite(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    apply_holding_period_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE fund_holding_period_rules SET clause_quote='tampered' "
            "WHERE share_class_id=43")
    mid_sha = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_holding_period_backfill(db, manifest, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict"
    assert plan["summary"]["conflict"] == 1
    res = apply_holding_period_backfill(
        db, manifest, evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    assert res["status"] == "conflict" and res["applied"] is False
    assert hashlib.sha256(db.read_bytes()).hexdigest() == mid_sha
    con = sqlite3.connect(db)
    try:
        q = con.execute(
            "SELECT clause_quote FROM fund_holding_period_rules WHERE share_class_id=43"
        ).fetchone()[0]
    finally:
        con.close()
    assert q == "tampered"


def test_missing_share_or_fund_mismatch_conflict(tmp_path):
    db = _make_db(tmp_path)
    manifest = _real_manifest()
    bad = copy.deepcopy(manifest)
    bad["rules"] = copy.deepcopy(manifest["rules"][1:])
    bad["rules"][0]["share_class_codes"] = ["999999"]
    plan = plan_holding_period_backfill(db, bad, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "share_class_not_found" for a in plan["actions"])
    bad2 = copy.deepcopy(manifest)
    bad2["rules"][1]["fund_code"] = "010007"
    bad2["rules"][1]["share_class_codes"] = ["010007"]
    plan2 = plan_holding_period_backfill(db, bad2, evidence_base_dir=MANIFEST_PATH.parent)
    assert plan2["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan2["actions"])


# ================================================================ 审计与适配
def test_audit_gap_disappears_only_when_all_hint_shares_covered(tmp_path):
    db = _make_db(tmp_path)
    payload = audit_data_coverage(db, generated_at="2026-12-26T14:30:00+08:00")
    hp = payload["holding_period"]
    assert hp["structured_table_available"] is True
    assert hp["structured_rule_count"] == 0
    assert hp["name_hint_classes"] == 12
    assert hp["uncovered_hint_classes"] == 12
    assert hp["min_holding_nonnull_count"] == 0
    assert any(g["gap_id"] == "holding_period_structured_data" for g in payload["gaps"])
    md = render_data_gap_audit_markdown(payload)
    assert "holding_period_structured_data" in md
    for w in FORBIDDEN:
        assert w not in md

    # 只补一部分仍应保持 gap
    apply_holding_period_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM fund_holding_period_rules WHERE share_class_id=124")
    partial = audit_data_coverage(db)
    assert partial["holding_period"]["structured_covered_hint_classes"] == 11
    assert partial["holding_period"]["uncovered_hint_codes"] == ["000053"]
    assert any(g["gap_id"] == "holding_period_structured_data"
               for g in partial["gaps"])
    # 恢复后覆盖全部提示份额（min_holding 仍全 NULL）→ gap 消失
    with sqlite3.connect(db) as con:
        con.execute("DELETE FROM fund_holding_period_rules")
    apply_holding_period_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    covered = audit_data_coverage(db)
    hp2 = covered["holding_period"]
    assert hp2["structured_rule_count"] == 12
    assert hp2["structured_valid_rule_count"] == 12
    assert hp2["structured_covered_hint_classes"] == 12
    assert hp2["uncovered_hint_codes"] == []
    assert hp2["min_holding_nonnull_count"] == 0
    assert all(g["gap_id"] != "holding_period_structured_data" for g in covered["gaps"])
    assert any("min_holding" in x for x in covered["limitations"])


def test_adapter_reads_structured_rules_and_regular_open(tmp_path):
    db = _make_db(tmp_path)
    apply_holding_period_backfill(
        db, _real_manifest(), evidence_base_dir=MANIFEST_PATH.parent,
        backup_dir=tmp_path / "backups", apply=True)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    r = build_rule_from_db(db, "010006", require_fee_tiers=False)
    assert (r.holding_period_mode, r.holding_period_days) == ("lock", 365)
    r2 = build_rule_from_db(db, "010096", require_fee_tiers=False)
    assert (r2.holding_period_mode, r2.holding_period_days) == ("lock", 90)
    r3 = build_rule_from_db(db, "000053", require_fee_tiers=False)
    assert (r3.holding_period_mode, r3.holding_period_days) == ("none", 0)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_adapter_hint_none_rule_fails_closed(tmp_path):
    db = _make_db(tmp_path)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO fund_holding_period_rules "
            "(share_class_id, holding_period_mode, holding_period_days, rule_kind, "
            "holding_period_basis, source, evidence_level, clause_quote, ingested_at) "
            "VALUES (43,'none',0,'holding_period','bad','test','C','q','x')")
    with pytest.raises(FundRuleError):
        build_rule_from_db(db, "010006", require_fee_tiers=False)