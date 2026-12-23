"""阶段 3B-32：数据覆盖审计生命周期分层口径专项测试（临时 SQLite）。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_gap_audit import (  # noqa: E402
    audit_data_coverage, render_data_gap_audit_markdown,
)


def _create_db(path: Path, *, lifecycle: bool = True,
               nonterm_missing: bool = False) -> Path:
    conn = sqlite3.connect(path)
    if lifecycle:
        conn.execute(
            "CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, "
            "fund_code_primary TEXT, fund_name TEXT, lifecycle_status TEXT)")
        conn.executemany(
            "INSERT INTO fund_master VALUES (?,?,?,?)",
            [(1, "000001", "测试基金A", "unknown"),
             (2, "000002", "测试基金B", "unknown"),
             (3, "000003", "测试终止基金", "terminated")])
    else:
        conn.execute(
            "CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, "
            "fund_code_primary TEXT, fund_name TEXT)")
        conn.executemany(
            "INSERT INTO fund_master VALUES (?,?,?)",
            [(1, "000001", "测试基金A"), (2, "000002", "测试基金B")])
    conn.executescript("""
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER,
            share_class_code TEXT, share_class_name TEXT,
            is_primary INTEGER NOT NULL DEFAULT 1, min_purchase REAL,
            management_fee REAL, custody_fee REAL, sales_service_fee REAL,
            min_holding REAL);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER, nav_date TEXT, nav_kind TEXT,
            unit_nav REAL, acc_nav REAL, nav_status TEXT);
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            fee_type TEXT, tier_order INTEGER, rate REAL, source TEXT,
            evidence_level TEXT, ingested_at TEXT);
        CREATE TABLE fund_dividends (
            dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            ex_date TEXT, cash_per_share REAL);
        CREATE TABLE fund_data_quality (quality_id INTEGER PRIMARY KEY, status TEXT);
        CREATE TABLE portfolio (portfolio_id INTEGER PRIMARY KEY, portfolio_name TEXT);
        CREATE TABLE portfolio_holding (
            holding_id INTEGER PRIMARY KEY, portfolio_id INTEGER,
            fund_code TEXT, fund_name TEXT, market_value REAL);
    """)
    shares = [
        (501, 1, "000001", "测试基金A", 1, 10.0, None, None, None, None),
        (502, 2, "000002", "测试基金B", 1, 10.0, None, None, None, None),
    ]
    if lifecycle:
        shares.append((503, 3, "000003", "测试终止基金", 1, 10.0, None, None, None, None))
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?,?,?,?,?,?,?)", shares)
    conn.execute(
        "INSERT INTO fund_nav_daily VALUES (501, '2026-12-22', 'net_value', 2.0, 2.0, 'normal')")
    fees = [
        (1, 501, "management", 0, 0.015, "test", "C", ""),
        (2, 501, "custody", 0, 0.0025, "test", "C", ""),
        (3, 501, "sales_service", 0, 0.0, "test", "C", ""),
    ]
    if not nonterm_missing:
        fees += [
            (4, 502, "management", 0, 0.012, "test", "C", ""),
            (5, 502, "custody", 0, 0.002, "test", "C", ""),
        ]
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, "
        "tier_order, rate, source, evidence_level, ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?)", fees)
    conn.execute("INSERT INTO fund_data_quality VALUES (1, 'ok')")
    conn.commit()
    conn.close()
    return path


def test_lifecycle_breakdown_all_nonterm_covered(tmp_path):
    db = _create_db(tmp_path / "audit.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    payload = audit_data_coverage(db, generated_at="2026-12-23T13:10:00+08:00")
    lc = payload["lifecycle_coverage"]
    assert lc["available"] is True
    assert lc["by_status"]["unknown"] == {
        "share_class_count": 2,
        "management_custody_both_classes": 2,
        "management_custody_missing_classes": 0,
        "sales_service_classes": 1,
        "sales_service_missing_classes": 1,
    }
    assert lc["by_status"]["terminated"] == {
        "share_class_count": 1,
        "management_custody_both_classes": 0,
        "management_custody_missing_classes": 1,
        "sales_service_classes": 0,
        "sales_service_missing_classes": 1,
    }
    assert lc["non_terminated"] == {
        "share_class_count": 2,
        "management_custody_both_classes": 2,
        "management_custody_missing_classes": 0,
        "sales_service_classes": 1,
        "sales_service_missing_classes": 1,
    }
    gap = next(g for g in payload["gaps"] if g["gap_id"] == "management_custody_fee_coverage")
    assert gap["severity"] == "info"
    assert "非终止份额 2/2 已覆盖" in gap["detail"]
    assert "终止份额 0/1" in gap["detail"]
    md = render_data_gap_audit_markdown(payload)
    assert "生命周期分层费率覆盖" in md
    assert "非终止份额管理+托管覆盖：2/2" in md
    assert "terminated" in md
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_lifecycle_breakdown_nonterm_missing_is_warning(tmp_path):
    db = _create_db(tmp_path / "audit.db", nonterm_missing=True)
    payload = audit_data_coverage(db)
    lc = payload["lifecycle_coverage"]
    assert lc["non_terminated"]["management_custody_both_classes"] == 1
    assert lc["non_terminated"]["management_custody_missing_classes"] == 1
    gap = next(g for g in payload["gaps"] if g["gap_id"] == "management_custody_fee_coverage")
    assert gap["severity"] == "warning"
    assert "非终止份额 1/2，缺 1 个" in gap["detail"]


def test_lifecycle_column_absent_falls_back_to_legacy(tmp_path):
    db = _create_db(tmp_path / "audit.db", lifecycle=False, nonterm_missing=True)
    payload = audit_data_coverage(db)
    assert payload["lifecycle_coverage"] == {
        "available": False, "by_status": {}, "non_terminated": None}
    gap = next(g for g in payload["gaps"] if g["gap_id"] == "management_custody_fee_coverage")
    assert gap["severity"] == "warning"
    assert "仅 1/2 个份额" in gap["detail"]
    md = render_data_gap_audit_markdown(payload)
    assert "生命周期分层费率覆盖" not in md
