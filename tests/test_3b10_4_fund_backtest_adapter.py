"""阶段 3B-10.4：场外基金回测只读数据适配器测试（全部临时 SQLite）。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import FundRuleError, build_dca_orders  # noqa: E402
from app.fund_backtest.adapter import (  # noqa: E402
    _ro_connect, build_rule_from_db, load_fund_fee_tiers, load_fund_nav_map,
    run_fund_backtest_from_db,
)
from app.fund_backtest.engine import FundBacktestConfig  # noqa: E402

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]


@pytest.fixture()
def fund_db(tmp_path):
    db = tmp_path / "funds.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT NOT NULL);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER NOT NULL,
            share_class_code TEXT NOT NULL, share_class_name TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 1, min_purchase REAL);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER NOT NULL, nav_date TEXT NOT NULL,
            nav_kind TEXT NOT NULL DEFAULT 'net_value', unit_nav REAL,
            acc_nav REAL, per_10k_yield REAL, seven_day_annual REAL,
            daily_return REAL, nav_status TEXT NOT NULL DEFAULT 'normal',
            source TEXT NOT NULL DEFAULT 'test', ingested_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY AUTOINCREMENT, share_class_id INTEGER NOT NULL,
            fee_type TEXT NOT NULL, tier_order INTEGER NOT NULL,
            lower_bound REAL, upper_bound REAL, rate REAL,
            holding_days_min INTEGER, holding_days_max INTEGER,
            holding_days_max_inclusive INTEGER,
            effective_from TEXT, effective_to TEXT,
            source TEXT NOT NULL DEFAULT 'test', evidence_level TEXT NOT NULL DEFAULT 'C',
            ingested_at TEXT NOT NULL DEFAULT '');
    """)
    conn.execute("INSERT INTO fund_master VALUES (1, '000001')")
    conn.execute("INSERT INTO fund_share_classes VALUES (501, 1, '000001', '测试基金', 1, 10.0)")
    conn.execute("INSERT INTO fund_master VALUES (2, '000002')")
    conn.execute("INSERT INTO fund_share_classes VALUES (502, 2, '000002', '无费率基金', 1, 10.0)")
    for i, d in enumerate(DAYS):
        conn.execute(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, unit_nav, nav_status) "
            "VALUES (501, ?, 'net_value', ?, 'normal')", (d, 2.0 + 0.05 * i))
    # 区间外一行（应被日期过滤排除）
    conn.execute(
        "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, unit_nav, nav_status) "
        "VALUES (501, '2023-12-29', 'net_value', 1.9, 'normal')")
    fee_rows = [
        (501, 'purchase', 0, 0.0, 1000000.0, 0.015, None, None, None),
        (501, 'purchase', 1, 1000000.0, None, 0.012, None, None, None),
        (501, 'redemption', 0, None, None, 0.015, 0, 7, 0),
        (501, 'redemption', 1, None, None, 0.005, 7, 30, 0),
        (501, 'redemption', 2, None, None, 0.0, 30, None, 0),
        (501, 'management', 0, None, None, 0.0015, None, None, None),
    ]
    for r in fee_rows:
        conn.execute(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, lower_bound, "
            "upper_bound, rate, holding_days_min, holding_days_max, holding_days_max_inclusive) "
            "VALUES (?,?,?,?,?,?,?,?,?)", r)
    conn.commit()
    conn.close()
    return db


# ================================================================ 1. 只读连接
def test_adapter_connection_is_read_only(fund_db, tmp_path):
    conn = _ro_connect(fund_db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO fund_master VALUES (99, '999999')")
            conn.commit()
    finally:
        conn.close()
    # 加载过程不改文件字节
    before = hashlib.sha256(Path(fund_db).read_bytes()).hexdigest()
    load_fund_nav_map(fund_db, ["000001"], DAYS[0], DAYS[-1])
    load_fund_fee_tiers(fund_db, "000001")
    after = hashlib.sha256(Path(fund_db).read_bytes()).hexdigest()
    assert after == before


# ================================================================ 2. 净值加载
def test_load_nav_map_filters_range_and_sorts(fund_db):
    nav_map, days = load_fund_nav_map(fund_db, ["000001"], DAYS[2], DAYS[5])
    assert days == DAYS[2:6]
    assert list(nav_map["000001"].keys()) == DAYS[2:6]
    assert nav_map["000001"][DAYS[2]] == pytest.approx(2.10)
    nav_all, days_all = load_fund_nav_map(fund_db, ["000001"], "2024-01-01", "2024-01-19")
    assert days_all == DAYS
    assert "2023-12-29" not in nav_all["000001"]


@pytest.mark.parametrize("status,unit_nav", [
    ("suspended", 2.0), ("normal", None), ("normal", 0.0), ("normal", -1.0),
    ("normal", float("inf")),
])
def test_load_nav_map_bad_rows_fail_closed(fund_db, status, unit_nav):
    conn = sqlite3.connect(fund_db)
    conn.execute(
        "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, unit_nav, nav_status) "
        "VALUES (501, '2024-01-22', 'net_value', ?, ?)", (unit_nav, status))
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_fund_nav_map(fund_db, ["000001"], "2024-01-01", "2024-01-31")


def test_load_nav_map_unknown_fund_raises(fund_db):
    with pytest.raises(FundRuleError):
        load_fund_nav_map(fund_db, ["999999"], DAYS[0], DAYS[-1])


def test_load_nav_map_empty_range_returns_no_days(fund_db):
    nav_map, days = load_fund_nav_map(fund_db, ["000001"], "2025-01-01", "2025-01-02")
    assert days == []
    assert nav_map["000001"] == {}


# ================================================================ 3. 费率与规则构建
def test_load_fee_tiers_parses_purchase_and_redemption(fund_db):
    purchase, redeem = load_fund_fee_tiers(fund_db, "000001")
    assert [t.rate for t in purchase] == pytest.approx([0.015, 0.012])
    assert [t.rate for t in redeem] == pytest.approx([0.015, 0.005, 0.0])
    assert redeem[0].holding_days_min == 0 and redeem[0].holding_days_max == 7
    assert redeem[0].holding_days_max_inclusive is False


def test_build_rule_from_db_and_missing_fees_fail_closed(fund_db):
    rule = build_rule_from_db(fund_db, "000001", purchase_discount=0.1)
    assert rule.fund_code == "000001"
    assert rule.purchase_discount == pytest.approx(0.1)
    assert len(rule.purchase_fee_tiers) == 2 and len(rule.redeem_fee_tiers) == 3
    # 无任何费率记录的基金: require=True 抛错, require=False 返回空档位规则
    with pytest.raises(FundRuleError):
        build_rule_from_db(fund_db, "000002")
    relaxed = build_rule_from_db(fund_db, "000002", require_fee_tiers=False)
    assert relaxed.purchase_fee_tiers == () and relaxed.redeem_fee_tiers == ()
    with pytest.raises(FundRuleError):
        build_rule_from_db(fund_db, "999999")


def test_build_rule_missing_table_raises(tmp_path):
    db = tmp_path / "empty.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT)")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        build_rule_from_db(db, "000001")


# ================================================================ 4. 端到端
def test_run_fund_backtest_from_db_end_to_end(fund_db):
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=25000.0)
    result, summary = run_fund_backtest_from_db(
        fund_db, cfg, "000001",
        lambda days: build_dca_orders("000001", days, 10000.0,
                                      frequency="every_n_days", step=5),
        rule_overrides={"purchase_discount": 0.1})
    assert result.final_reconcile["ok"] is True
    assert summary.all_reconcile_ok is True
    assert summary.research_only is True and summary.is_formal_advice is False
    assert summary.purchase_fees_paid + summary.redeem_fees_paid == pytest.approx(
        summary.total_fees_paid, abs=1e-6)
    assert summary.purchase_count == 2  # 第三期余额不足显式拒绝，不计入确认
    assert summary.rejected_count == 1
    assert result.final_equity == pytest.approx(summary.final_equity, abs=1e-6)
