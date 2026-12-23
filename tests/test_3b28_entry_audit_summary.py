"""阶段 3B-28：入口页按需只读数据覆盖摘要专项测试（临时 SQLite）。"""
from __future__ import annotations

import hashlib
import py_compile
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402

PAGE13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _create_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_master (
            fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT, fund_name TEXT);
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
            fee_type TEXT, tier_order INTEGER, lower_bound REAL, upper_bound REAL,
            rate REAL, holding_days_min INTEGER, holding_days_max INTEGER,
            holding_days_max_inclusive INTEGER, effective_from TEXT, effective_to TEXT,
            source TEXT, evidence_level TEXT, ingested_at TEXT);
        CREATE TABLE fund_dividends (
            dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            ex_date TEXT, cash_per_share REAL);
        CREATE TABLE fund_data_quality (
            quality_id INTEGER PRIMARY KEY, status TEXT);
        CREATE TABLE portfolio (portfolio_id INTEGER PRIMARY KEY, portfolio_name TEXT);
        CREATE TABLE portfolio_holding (
            holding_id INTEGER PRIMARY KEY, portfolio_id INTEGER,
            fund_code TEXT, fund_name TEXT, market_value REAL);
    """)
    conn.executemany(
        "INSERT INTO fund_master VALUES (?,?,?)",
        [(1, "000001", "测试基金A"), (2, "000002", "测试一年持有期基金")])
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, 10.0, None, None, None, None),
         (502, 2, "000002", "测试一年持有期基金", 1, 10.0, None, None, None, None)])
    conn.execute(
        "INSERT INTO fund_nav_daily VALUES (501, '2026-12-22', 'net_value', 2.0, 2.0, 'normal')")
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, "
        "tier_order, rate, source, evidence_level, ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(1, 501, "purchase", 0, 0.015, "test", "C", ""),
         (2, 501, "redemption", 0, 0.005, "test", "C", ""),
         (3, 501, "management", 0, 0.015, "test", "C", ""),
         (4, 501, "custody", 0, 0.0025, "test", "C", "")])
    conn.execute("INSERT INTO fund_dividends VALUES (1, 501, '2026-12-10', 0.05)")
    conn.execute("INSERT INTO fund_data_quality VALUES (1, 'ok')")
    conn.commit()
    conn.close()
    return path


def test_page13_audit_summary_static_and_apptest(tmp_path, monkeypatch):
    assert PAGE13.is_file()
    py_compile.compile(str(PAGE13), doraise=True)
    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "只读数据覆盖摘要", "读取只读数据覆盖摘要", "audit_data_coverage",
        "WorkbenchDataError", "不伪造、不填 0", "缺口数", "基金本体数",
        "份额数", "最新净值日",
    ):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word

    db = _create_db(tmp_path / "audit.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE13), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]
    assert len(at.button) >= 1
    at.button[0].click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "subheader", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    labels = [str(m.label) for m in at.metric]
    values = [str(m.value) for m in at.metric]
    assert "只读数据覆盖摘要" in texts
    for label in ("基金本体数", "份额数", "净值记录", "最新净值日", "缺口数"):
        assert label in labels, label
    assert "2026-12-22" in values
    assert "2" in values  # 基金本体数 / 份额数
    assert any("management_custody_fee_coverage" in t for t in texts.splitlines())
    assert any("holding_period_structured_data" in t for t in texts.splitlines())
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_page13_audit_summary_missing_db_fails_closed(tmp_path, monkeypatch):
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=missing))
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE13), default_timeout=60)
    at.run()
    at.button[0].click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.error, "expected error message"
    assert "只读数据覆盖摘要读取失败" in str(at.error[0].value)
