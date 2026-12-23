"""阶段 3B-34：年度费率冗余列回填专项测试（临时 SQLite）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.f10_fee_backfill import (  # noqa: E402
    apply_annual_fee_columns, plan_annual_fee_columns,
)

SCRIPT = ROOT / "scripts" / "backfill_annual_fee_columns.py"


def _create_db(path: Path, *, conflict: bool = False) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY,
            management_fee REAL, custody_fee REAL, sales_service_fee REAL);
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            fee_type TEXT, rate REAL);
    """)
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?)",
        [(501, None, None, None), (502, None, None, None), (503, None, None, None)])
    rows = [
        (1, 501, "management", 0.012),
        (2, 501, "custody", 0.002),
        (3, 501, "sales_service", 0.0),
        (4, 502, "management", 0.010),
        (5, 502, "custody", 0.0015),
    ]
    if conflict:
        rows.append((6, 501, "management", 0.015))
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, rate) "
        "VALUES (?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def test_plan_and_dry_run_readonly(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_annual_fee_columns(db)
    assert plan["summary"] == {
        "share_class_total": 3,
        "share_classes_with_any_update": 2,
        "update_field_count": 5,
    }
    by_id = {u["share_class_id"]: u for u in plan["updates"]}
    assert by_id[501]["management_fee"] == 0.012
    assert by_id[501]["sales_service_fee"] == 0.0
    assert by_id[502]["sales_service_fee"] is None
    assert 503 not in by_id
    dry = apply_annual_fee_columns(db, backup_dir=tmp_path / "backups", apply=False)
    assert dry["status"] == "ok" and dry["applied"] is False
    assert dry["updated_rows"] == 0 and dry["backup_path"] is None
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    assert not (tmp_path / "backups").exists()


def test_apply_backup_and_idempotent(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    backup_dir = tmp_path / "backups"
    res = apply_annual_fee_columns(
        db, backup_dir=backup_dir, apply=True, backup_prefix="test_3b34")
    assert res["status"] == "ok" and res["applied"] is True
    assert res["updated_rows"] == 2
    backup = Path(res["backup_path"])
    assert backup.exists()
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    assert res["db_after"]["integrity_check"] == "ok"
    assert res["db_after"]["sha256"] != before
    conn = sqlite3.connect(db)
    rows = {r[0]: r[1:] for r in conn.execute(
        "SELECT share_class_id, management_fee, custody_fee, sales_service_fee "
        "FROM fund_share_classes ORDER BY share_class_id")}
    conn.close()
    assert rows[501] == (0.012, 0.002, 0.0)
    assert rows[502] == (0.010, 0.0015, None)
    assert rows[503] == (None, None, None)
    again = apply_annual_fee_columns(db, backup_dir=backup_dir, apply=True)
    assert again["applied"] is True and again["updated_rows"] == 0
    assert again["backup_path"] is None


def test_conflicting_rates_fail_closed(tmp_path):
    db = _create_db(tmp_path / "fund.db", conflict=True)
    with pytest.raises(WorkbenchDataError, match="多个不同费率"):
        plan_annual_fee_columns(db)


def test_null_rate_is_skipped_not_zero(tmp_path):
    db = tmp_path / "fund.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY,
            management_fee REAL, custody_fee REAL, sales_service_fee REAL);
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            fee_type TEXT, rate REAL);
    """)
    conn.execute("INSERT INTO fund_share_classes VALUES (1, NULL, NULL, NULL)")
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, rate) "
        "VALUES (?,?,?,?)",
        [(1, 1, "management", 0.012), (2, 1, "sales_service", None)])
    conn.commit()
    conn.close()
    plan = plan_annual_fee_columns(db)
    assert len(plan["updates"]) == 1
    u = plan["updates"][0]
    assert u["management_fee"] == 0.012
    assert u["sales_service_fee"] is None
    assert "sales_service_fee" not in u["changed_fields"]


def test_cli_annual_fee_columns(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    spec = importlib.util.spec_from_file_location("backfill_columns_cli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    backup_dir = tmp_path / "backups"
    assert mod.main(["--db", str(db), "--backup-dir", str(backup_dir)]) == 0
    assert not backup_dir.exists()
    out = tmp_path / "result.json"
    assert mod.main(["--db", str(db), "--backup-dir", str(backup_dir),
                     "--apply", "--out", str(out)]) == 0
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["applied"] is True and data["updated_rows"] == 2
    assert mod.main(["--db", str(db), "--backup-dir", str(backup_dir),
                     "--apply", "--out", str(out)]) == 1
