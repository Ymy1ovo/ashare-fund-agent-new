"""阶段 3B-12：场外基金回测分红处理专项测试（内存/tmp 库）。"""
from __future__ import annotations

import ast
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    FeeTier, FundBacktestError, FundLedger, FundRuleError, FundRuleSpec,
    OrderRequest,
)
from app.fund_backtest.adapter import _ro_connect, load_fund_dividends  # noqa: E402
from app.fund_backtest.engine import (  # noqa: E402
    FundBacktestConfig, FundBacktestEngine,
)
from app.fund_backtest.metrics import summarize_fund_backtest  # noqa: E402
from app.fund_backtest.models import DividendEvent  # noqa: E402

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]


def _rule():
    return FundRuleSpec(
        fund_code="000001", purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, upper_bound=1_000_000.0, source="test"),),
        redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, holding_days_max=7, source="test"),
            FeeTier(tier_order=1, rate=0.005, holding_days_min=7,
                    holding_days_max=30, source="test"),
            FeeTier(tier_order=2, rate=0.0, holding_days_min=30, source="test"),
        ),
        purchase_discount=0.1)


def _buy(ledger, rule, oid, amount, trade, confirm, nav):
    ledger.submit_purchase(OrderRequest(order_id=oid, fund_code="000001",
                                        side="purchase", trade_date=trade,
                                        amount=amount), rule, confirm)
    return ledger.confirm_purchase(oid, nav, rule)


# ================================================================ 1. 现金分红
def test_cash_dividend_eligible_shares_and_conservation():
    rule = _rule()
    ledger = FundLedger(initial_cash=100000.0)
    c1 = _buy(ledger, rule, "b1", 10000.0, "2024-01-01", "2024-01-02", 2.0)
    # 在途申购: 01-08 提交, 01-09 确认 (除息日 01-08 时尚未确认 -> 不享分红)
    ledger.submit_purchase(OrderRequest(order_id="b2", fund_code="000001",
                                        side="purchase", trade_date="2024-01-08",
                                        amount=5000.0), rule, "2024-01-09")
    avail_before = ledger.available_cash
    event = DividendEvent(fund_code="000001", ex_date="2024-01-08",
                          cash_per_share=0.1)
    receipt = ledger.apply_dividend(event, mode="cash")
    assert receipt.eligible_shares == pytest.approx(c1.shares, abs=1e-9)
    assert receipt.gross_cash == pytest.approx(c1.shares * 0.1, abs=1e-9)
    assert ledger.available_cash == pytest.approx(
        avail_before + c1.shares * 0.1, abs=1e-9)
    assert ledger.dividend_cash_total == pytest.approx(c1.shares * 0.1, abs=1e-9)
    rec = ledger.reconcile({"000001": 2.0})
    assert rec["ok"], rec["errors"]
    # b2 确认后再次遇到同事件不得重复派息
    ledger.confirm_purchase("b2", 2.0, rule)
    with pytest.raises(FundBacktestError):
        ledger.apply_dividend(event, mode="cash")


# ================================================================ 2. 红利再投
def test_reinvest_uses_reinvest_nav_first_and_forms_lot():
    rule = _rule()
    ledger = FundLedger(initial_cash=100000.0)
    c1 = _buy(ledger, rule, "b1", 10000.0, "2024-01-01", "2024-01-02", 2.0)
    event = DividendEvent(fund_code="000001", ex_date="2024-01-08",
                          cash_per_share=0.1, reinvest_nav=2.5)
    receipt = ledger.apply_dividend(event, mode="reinvest", nav_on_ex_date=9.9)
    gross = c1.shares * 0.1
    assert receipt.reinvest_nav == pytest.approx(2.5)  # 优先 reinvest_nav
    assert receipt.new_shares == pytest.approx(gross / 2.5, abs=1e-9)
    assert ledger.dividend_reinvest_total == pytest.approx(gross, abs=1e-9)
    div_lot = [lot for lot in ledger.lots if lot.lot_id == receipt.lot_id][0]
    assert div_lot.confirm_date == "2024-01-08"
    assert div_lot.confirm_nav == pytest.approx(2.5)
    assert div_lot.cost_cash == pytest.approx(gross, abs=1e-9)
    rec = ledger.reconcile({"000001": 2.5})
    assert rec["ok"], rec["errors"]
    # 再投批次后续 FIFO 赎回: 01-08 确认 -> 赎回确认 01-17 = 9 天 -> 0.5% 档
    ledger.submit_redeem(
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date="2024-01-16", shares=c1.shares + receipt.new_shares),
        rule, "2024-01-17", "2024-01-18")
    rconf = ledger.confirm_redeem("r1", 3.0, rule)
    assert [c["holding_days"] for c in rconf.lot_consumptions] == [15, 9]
    assert rconf.lot_consumptions[1]["fee_rate"] == pytest.approx(0.005)


def test_reinvest_fallback_to_ex_date_nav():
    rule = _rule()
    ledger = FundLedger(initial_cash=100000.0)
    c1 = _buy(ledger, rule, "b1", 10000.0, "2024-01-01", "2024-01-02", 2.0)
    event = DividendEvent(fund_code="000001", ex_date="2024-01-08",
                          cash_per_share=0.1)
    receipt = ledger.apply_dividend(event, mode="reinvest", nav_on_ex_date=2.0)
    assert receipt.new_shares == pytest.approx(c1.shares * 0.1 / 2.0, abs=1e-9)


# ================================================================ 3. fail-closed
def test_dividend_fail_closed_cases():
    rule = _rule()
    ledger = FundLedger(initial_cash=100000.0)
    _buy(ledger, rule, "b1", 10000.0, "2024-01-01", "2024-01-02", 2.0)
    event = DividendEvent(fund_code="000001", ex_date="2024-01-08",
                          cash_per_share=0.1)
    with pytest.raises(FundRuleError):
        ledger.apply_dividend(event, mode="reinvest")  # 无 reinvest_nav 无 ex 日净值
    with pytest.raises(FundRuleError):
        ledger.apply_dividend(event, mode="reinvest", nav_on_ex_date=0)
    with pytest.raises(FundRuleError):
        ledger.apply_dividend(event, mode="stock")
    for bad in (0.0, -0.1, float("nan"), float("inf")):
        with pytest.raises(FundRuleError):
            DividendEvent(fund_code="000001", ex_date="2024-01-08",
                          cash_per_share=bad)
    with pytest.raises(FundRuleError):
        DividendEvent(fund_code="000001", ex_date="2024-01-08",
                      cash_per_share=0.1, reinvest_nav=-2.0)
    with pytest.raises(FundRuleError):
        DividendEvent(fund_code="000001", ex_date="2024-13-08",
                      cash_per_share=0.1)


# ================================================================ 4. 引擎端到端现金 vs 再投手算
def _engine_result(mode, dividends):
    navs = {"000001": {d: 2.0 for d in DAYS}}
    navs["000001"][DAYS[3]] = 2.5   # 除息日 DAYS[3]=01-04
    navs["000001"][DAYS[-1]] = 3.0  # 终值日
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100000.0, dividend_mode=mode)
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), navs,
                                dividends=dividends)
    return engine.run([OrderRequest(order_id="b1", fund_code="000001",
                                    side="purchase", trade_date=DAYS[0],
                                    amount=10000.0)])


def test_engine_cash_vs_reinvest_hand_calc():
    shares = (10000.0 / 1.0015) / 2.0
    gross = shares * 0.2
    event = DividendEvent(fund_code="000001", ex_date=DAYS[3],
                          cash_per_share=0.2)
    cash_res = _engine_result("cash", [event])
    reinvest_res = _engine_result("reinvest", [event])
    expected_cash = 90000.0 + gross + shares * 3.0
    expected_reinvest = 90000.0 + (shares + gross / 2.5) * 3.0
    assert cash_res.final_equity == pytest.approx(expected_cash, abs=1e-6)
    assert reinvest_res.final_equity == pytest.approx(expected_reinvest, abs=1e-6)
    # 再投在后续上涨中多赚再投份额涨幅 (3.0-2.5)
    assert reinvest_res.final_equity - cash_res.final_equity == pytest.approx(
        gross / 2.5 * 0.5, abs=1e-6)
    assert cash_res.total_dividend_income == pytest.approx(gross, abs=1e-9)
    assert reinvest_res.total_dividend_income == pytest.approx(gross, abs=1e-9)
    assert cash_res.final_reconcile["ok"] and reinvest_res.final_reconcile["ok"]
    summary = summarize_fund_backtest(reinvest_res)
    assert summary.dividend_reinvest_income == pytest.approx(gross, abs=1e-9)
    assert summary.dividend_cash_income == pytest.approx(0.0, abs=1e-9)
    assert summary.total_dividend_income == pytest.approx(gross, abs=1e-9)
    assert summary.dividend_count == 1


def test_engine_dividend_missing_ex_nav_fails_closed():
    navs = {"000001": {d: 2.0 for d in DAYS}}
    del navs["000001"][DAYS[3]]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100000.0, dividend_mode="reinvest")
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), navs,
                                dividends=[DividendEvent(
                                    fund_code="000001", ex_date=DAYS[3],
                                    cash_per_share=0.2)])
    with pytest.raises(FundRuleError):
        engine.run([OrderRequest(order_id="b1", fund_code="000001",
                                 side="purchase", trade_date=DAYS[0],
                                 amount=10000.0)])


def test_no_dividends_result_unchanged_compat():
    res = _engine_result("cash", [])
    assert res.dividend_receipts == ()
    assert res.total_dividend_income == 0.0
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=1000.0)
    assert cfg.dividend_mode == "cash"


# ================================================================ 5. load_fund_dividends 只读
@pytest.fixture()
def div_db(tmp_path):
    db = tmp_path / "div.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT NOT NULL);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER NOT NULL,
            share_class_code TEXT NOT NULL, share_class_name TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 1, min_purchase REAL);
        CREATE TABLE fund_dividends (
            dividend_id INTEGER PRIMARY KEY AUTOINCREMENT, share_class_id INTEGER NOT NULL,
            record_date TEXT, ex_date TEXT, pay_date TEXT, cash_per_share REAL,
            per_10_raw REAL, dividend_type TEXT, reinvest_nav REAL,
            source TEXT NOT NULL DEFAULT 'test', source_updated_at TEXT,
            ingested_at TEXT NOT NULL DEFAULT '');
    """)
    conn.execute("INSERT INTO fund_master VALUES (1, '000001')")
    conn.execute("INSERT INTO fund_share_classes VALUES (501, 1, '000001', '测试', 1, 10.0)")
    conn.execute(
        "INSERT INTO fund_dividends (share_class_id, record_date, ex_date, pay_date, "
        "cash_per_share, reinvest_nav) VALUES "
        "(501, '2024-01-03', '2024-01-04', '2024-01-08', 0.2, 2.5)")
    conn.commit()
    conn.close()
    return db


def test_load_fund_dividends_readonly_and_parse(div_db):
    events = load_fund_dividends(div_db, "000001", "2024-01-01", "2024-01-31")
    assert len(events) == 1
    assert events[0].ex_date == "2024-01-04"
    assert events[0].cash_per_share == pytest.approx(0.2)
    assert events[0].reinvest_nav == pytest.approx(2.5)
    assert load_fund_dividends(div_db, "000001", "2025-01-01", "2025-01-31") == []
    conn = _ro_connect(div_db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO fund_dividends (share_class_id, ex_date) "
                         "VALUES (501, '2024-02-01')")
            conn.commit()
    finally:
        conn.close()


def test_load_fund_dividends_bad_cash_fails_closed(div_db):
    conn = sqlite3.connect(div_db)
    conn.execute("UPDATE fund_dividends SET cash_per_share = NULL")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_fund_dividends(div_db, "000001", "2024-01-01", "2024-01-31")


# ================================================================ 7. 页面构造入 try 检查
def test_page_config_construction_inside_try():
    page_path = ROOT / "dashboard" / "pages" / "6_场外基金回测.py"
    tree = ast.parse(page_path.read_text(encoding="utf-8"))
    in_try = False
    seen = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) \
                        and sub.func.id == "FundBacktestConfig":
                    in_try = True
                    seen.append(sub.lineno)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "FundBacktestConfig":
            seen.append(("call", node.lineno))
    assert seen, "页面应构造 FundBacktestConfig"
    assert in_try, "FundBacktestConfig 构造必须位于 try 块内"
    text = page_path.read_text(encoding="utf-8")
    assert "红利再投" in text and "现金分红" in text
