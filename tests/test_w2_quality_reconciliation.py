"""W2 质量记录复核脚本测试（临时库，不触正式库）。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.reconcile_quality_records import (  # noqa: E402
    apply_reconciliation, plan_reconciliation,
)


def _db(tmp_path: Path) -> Path:
    db = tmp_path / "q.db"
    c = sqlite3.connect(db)
    c.executescript("""
    CREATE TABLE fund_share_classes (share_class_id INTEGER PRIMARY KEY,
      fund_id INTEGER, share_class_code TEXT);
    CREATE TABLE fund_fee_rules (fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
      fee_type TEXT, evidence_level TEXT, source TEXT);
    CREATE TABLE fund_manager_history (manager_id INTEGER PRIMARY KEY, fund_id INTEGER,
      manager_name TEXT, start_date TEXT, end_date TEXT, source TEXT, evidence_level TEXT);
    CREATE TABLE fund_data_quality (quality_id INTEGER PRIMARY KEY, table_name TEXT,
      record_key TEXT, check_name TEXT, status TEXT, detail TEXT, severity TEXT, checked_at TEXT);
    """)
    c.execute("INSERT INTO fund_share_classes VALUES (1,10,'000001'),(2,20,'000002')")
    c.execute("INSERT INTO fund_fee_rules (share_class_id,fee_type,evidence_level,source) "
              "VALUES (1,'redemption','C','fundf10.eastmoney.com')")
    c.execute("INSERT INTO fund_manager_history VALUES "
              "(1,10,'张三','2017-01-01',NULL,'fundf10.eastmoney.com/jjjl','C')")
    c.executemany(
        "INSERT INTO fund_data_quality (table_name,record_key,check_name,status,detail,severity,checked_at) "
        "VALUES (?,?,?,?,?,?,?)", [
            ("fund_fee_rules", "000001:redemption_fee", "redemption_fee_missing",
             "missing", "原缺口", "warning", "2026-11-19T00:00:00"),
            ("fund_fee_rules", "000002:redemption_fee", "redemption_fee_missing",
             "missing", "仍缺", "warning", "2026-11-19T00:00:00"),
            ("fund_fee_rules", "global:redemption_fee", "redemption_fee_tier_missing",
             "missing", "全局缺口", "warning", "2026-11-19T00:00:00"),
            ("fund_manager_history", "000001:tenure", "manager_tenure_unknown",
             "missing", "经理任职", "info", "2026-11-19T00:00:00"),
        ])
    c.commit()
    c.close()
    return db


def test_plan_and_apply_quality_reconciliation(tmp_path):
    db = _db(tmp_path)
    plan = plan_reconciliation(db)
    assert plan["non_ok_before"] == 4
    assert plan["planned_resolve"] == 3
    assert plan["remaining_non_ok"] == 1
    keys = {i["record_key"] for i in plan["items"]}
    assert keys == {"000001:redemption_fee", "global:redemption_fee", "000001:tenure"}
    assert not any(i["record_key"] == "000002:redemption_fee" for i in plan["items"])

    dry = apply_reconciliation(db, backup_dir=tmp_path / "bk", apply=False)
    assert dry["applied"] is False and dry["updated_count"] == 0
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM fund_data_quality WHERE status!='ok'").fetchone()[0] == 4
    c.close()

    res = apply_reconciliation(db, backup_dir=tmp_path / "bk", apply=True,
                               backup_prefix="qtest")
    assert res["applied"] is True and res["updated_count"] == 3
    assert Path(res["backup_path"]).is_file()
    assert res["backup_integrity_check"] == "ok"
    assert res["non_ok_after"] == 1
    c = sqlite3.connect(db)
    rows = dict(c.execute(
        "SELECT record_key, status FROM fund_data_quality").fetchall())
    details = dict(c.execute(
        "SELECT record_key, detail FROM fund_data_quality").fetchall())
    c.close()
    assert rows["000001:redemption_fee"] == "ok"
    assert rows["global:redemption_fee"] == "ok"
    assert rows["000001:tenure"] == "ok"
    assert rows["000002:redemption_fee"] == "missing"
    assert "复核(" in details["000001:redemption_fee"]
    assert "经理任职" in details["000001:tenure"]

    again = apply_reconciliation(db, backup_dir=tmp_path / "bk", apply=True)
    assert again["updated_count"] == 0 and again["backup_path"] is None
