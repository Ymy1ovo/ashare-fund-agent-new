"""阶段 3B-23：数据覆盖只读审计与结构化持有期支持专项测试（临时 SQLite）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import py_compile
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest.adapter import build_rule_from_db  # noqa: E402
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.data_gap_audit import (  # noqa: E402
    DATA_GAP_NOTE, audit_data_coverage, export_data_gap_audit,
    render_data_gap_audit_markdown,
)

SCRIPT = ROOT / "scripts" / "audit_fund_data_coverage.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _create_db(path: Path, *, with_portfolio: bool = True,
               with_structured_hp: bool = False) -> Path:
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
    """)
    if with_portfolio:
        conn.executescript("""
            CREATE TABLE portfolio (portfolio_id INTEGER PRIMARY KEY, portfolio_name TEXT);
            CREATE TABLE portfolio_holding (
                holding_id INTEGER PRIMARY KEY, portfolio_id INTEGER,
                fund_code TEXT, fund_name TEXT, market_value REAL);
        """)
    if with_structured_hp:
        conn.executescript("""
            CREATE TABLE fund_holding_period_rules (
                rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
                holding_period_mode TEXT, holding_period_days INTEGER,
                source TEXT);
        """)
    conn.executemany(
        "INSERT INTO fund_master VALUES (?,?,?)",
        [(1, "000001", "测试基金A"), (2, "000002", "测试一年持有期基金"),
         (3, "000003", "测试基金C")])
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, 10.0, None, None, None, None),
         (502, 2, "000002", "测试一年持有期基金", 1, 10.0, None, None, None, None),
         (503, 3, "000003", "测试基金C", 1, 10.0, None, None, None, None)])
    conn.executemany(
        "INSERT INTO fund_nav_daily VALUES (?,?,?,?,?,?)",
        [(501, "2026-12-22", "net_value", 2.0, 2.0, "normal")])
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, "
        "tier_order, rate, source, evidence_level, ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(1, 501, "purchase", 0, 0.015, "test", "C", ""),
         (2, 501, "redemption", 0, 0.005, "test", "C", ""),
         (3, 501, "management", 0, 0.015, "test", "C", ""),
         (4, 501, "custody", 0, 0.0025, "test", "C", ""),
         (5, 502, "purchase", 0, 0.015, "test", "C", ""),
         (6, 502, "redemption", 0, 0.005, "test", "C", "")])
    conn.execute("INSERT INTO fund_dividends VALUES (1, 501, '2026-12-10', 0.05)")
    conn.execute("INSERT INTO fund_data_quality VALUES (1, 'ok')")
    if with_structured_hp:
        conn.execute(
            "INSERT INTO fund_holding_period_rules VALUES (1, 502, 'lock', 365, 'test')")
    conn.commit()
    conn.close()
    return path


def test_audit_data_coverage_counts_gaps_and_readonly(tmp_path):
    db = _create_db(tmp_path / "audit.db")
    before = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    payload = audit_data_coverage(db, generated_at="2026-12-22T16:00:00+08:00")
    assert payload["phase"] == "3B-23"
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    assert payload["notice"] == DATA_GAP_NOTE
    assert payload["summary"]["share_class_count"] == 3
    assert payload["summary"]["latest_nav_date"] == "2026-12-22"
    fee = payload["fee_coverage"]
    assert fee["purchase_classes"] == 2
    assert fee["redemption_classes"] == 2
    assert fee["management_classes"] == 1
    assert fee["custody_classes"] == 1
    assert fee["purchase_redeem_both_classes"] == 2
    assert fee["management_custody_both_classes"] == 1
    assert fee["management_custody_codes"] == ["000001"]
    hp = payload["holding_period"]
    assert hp["structured_table_available"] is False
    assert hp["structured_rule_count"] is None
    assert hp["name_hint_classes"] == 1
    assert hp["name_hint_codes"] == ["000002"]
    assert hp["min_holding_nonnull_count"] == 0
    assert payload["portfolio"] == {"available": True, "portfolio_count": 0,
                                   "holding_count": 0}
    assert payload["data_quality"]["non_ok_count"] == 0
    gap_ids = {g["gap_id"] for g in payload["gaps"]}
    assert "management_custody_fee_coverage" in gap_ids
    assert "holding_period_structured_data" in gap_ids
    assert "portfolio_holdings_empty" in gap_ids
    assert "annual_fee_share_class_columns" in gap_ids
    assert payload["gap_count"] == len(payload["gaps"])
    after = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    assert after == before
    md = render_data_gap_audit_markdown(payload)
    assert "# 场外基金数据覆盖审计（研究沙盒）" in md
    assert "management_custody_fee_coverage" in md
    assert "000001" in md
    for word in FORBIDDEN:
        assert word not in md, word
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def test_audit_fail_closed_and_structured_table_detection(tmp_path):
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    with pytest.raises(WorkbenchDataError):
        audit_data_coverage(empty)
    with pytest.raises(WorkbenchDataError):
        audit_data_coverage(tmp_path / "missing.db")
    db = _create_db(tmp_path / "hp.db", with_structured_hp=True)
    payload = audit_data_coverage(db)
    assert payload["holding_period"]["structured_table_available"] is True
    assert payload["holding_period"]["structured_rule_count"] == 1
    with pytest.raises(WorkbenchDataError):
        render_data_gap_audit_markdown(dict(payload, research_only=False))
    with pytest.raises(WorkbenchDataError):
        render_data_gap_audit_markdown("bad")


def test_adapter_uses_structured_holding_period_table(tmp_path):
    db = _create_db(tmp_path / "hp2.db", with_structured_hp=True)
    rule = build_rule_from_db(db, "000002")
    assert (rule.holding_period_mode, rule.holding_period_days) == ("lock", 365)
    # 显式覆盖仍优先
    rule2 = build_rule_from_db(db, "000002", holding_period_mode="rolling",
                               holding_period_days=30)
    assert (rule2.holding_period_mode, rule2.holding_period_days) == ("rolling", 30)
    # 非法结构化规则 fail-closed
    conn = sqlite3.connect(db)
    conn.execute("UPDATE fund_holding_period_rules SET holding_period_mode='bad'")
    conn.commit()
    conn.close()
    with pytest.raises(Exception):
        build_rule_from_db(db, "000002")
    # 重复结构化规则 fail-closed
    db2 = _create_db(tmp_path / "hp3.db", with_structured_hp=True)
    conn = sqlite3.connect(db2)
    conn.execute(
        "INSERT INTO fund_holding_period_rules (share_class_id, holding_period_mode, "
        "holding_period_days, source) VALUES (502, 'lock', 30, 'dup')")
    conn.commit()
    conn.close()
    with pytest.raises(Exception):
        build_rule_from_db(db2, "000002")
    # 无结构化表时名称提示仍 fail-closed（既有 3B-16 行为）
    db3 = _create_db(tmp_path / "hp4.db", with_structured_hp=False)
    with pytest.raises(Exception):
        build_rule_from_db(db3, "000002")


def test_export_and_cli_script(tmp_path):
    py_compile.compile(str(SCRIPT), doraise=True)
    spec = importlib.util.spec_from_file_location("audit_gap_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    db = _create_db(tmp_path / "cli.db")
    out = tmp_path / "out"
    code = module.main(["--db", str(db), "--out-dir", str(out),
                        "--prefix", "gap_audit"])
    assert code == 0
    assert (out / "gap_audit.md").is_file() and (out / "gap_audit.json").is_file()
    assert module.main(["--db", str(db), "--out-dir", str(out),
                        "--prefix", "gap_audit"]) == 1
    payload = audit_data_coverage(db)
    with pytest.raises(FileExistsError):
        export_data_gap_audit(payload, out, prefix="gap_audit")
    with pytest.raises(WorkbenchDataError):
        export_data_gap_audit(payload, out, prefix="../evil")
    with pytest.raises(WorkbenchDataError):
        export_data_gap_audit(payload, "   ")
    bad = module.main(["--db", str(tmp_path / "missing.db"),
                       "--out-dir", str(tmp_path / "bad")])
    assert bad == 1
