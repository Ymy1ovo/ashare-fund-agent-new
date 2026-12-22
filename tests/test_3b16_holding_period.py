"""阶段 3B-16：持有期锁定 / 滚动持有基金规则专项测试（纯内存 + 临时 SQLite）。"""
from __future__ import annotations

import hashlib
import importlib.util
import py_compile
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    DividendEvent, FeeTier, FundBacktestConfig, FundBacktestEngine,
    FundBacktestError, FundRuleError, FundRuleSpec, OrderRequest, ShareLot,
    InsufficientSharesError,
)
from app.fund_backtest.adapter import (  # noqa: E402
    build_rule_from_db, list_funds_for_backtest, run_fund_backtest_from_db,
)
from app.fund_backtest.holding import (  # noqa: E402
    VALID_HOLDING_PERIOD_MODES, detect_holding_period_hint, holding_period_state,
    normalize_holding_period, summarize_redeemable,
)
from app.fund_backtest.ledger import FundLedger  # noqa: E402
from app.fund_backtest.portfolio import (  # noqa: E402
    PortfolioFundPlan, run_portfolio_backtest, run_portfolio_backtest_from_db,
)

DAYS = [f"2024-01-{d:02d}" for d in range(1, 31)]
PAGE6 = ROOT / "dashboard" / "pages" / "6_场外基金回测.py"
PAGE8 = ROOT / "dashboard" / "pages" / "8_多基金组合定投回测.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _rule(code: str = "000001", *, mode: str = "none", days: int = 0,
          purchase_rate: float = 0.0, redeem_rate: float = 0.0,
          **kwargs) -> FundRuleSpec:
    base = dict(
        fund_code=code, purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=purchase_rate,
                                    source="test"),),
        redeem_fee_tiers=(FeeTier(tier_order=0, rate=redeem_rate,
                                  source="test"),),
        purchase_discount=1.0,
        holding_period_mode=mode, holding_period_days=days,
    )
    base.update(kwargs)
    return FundRuleSpec(**base)


def _navs(code: str = "000001", start: float = 2.0, step: float = 0.01):
    return {code: {d: round(start + step * i, 6) for i, d in enumerate(DAYS)}}


def _lot(confirm: str = "2024-01-02", shares: float = 500.0,
         lot_id: str = "lot-1", code: str = "000001") -> ShareLot:
    return ShareLot(lot_id=lot_id, fund_code=code, trade_date="2024-01-01",
                    confirm_date=confirm, initial_shares=shares,
                    remaining_shares=shares, confirm_nav=2.0, cost_cash=1000.0)


# ================================================================ 1. 规则与纯函数
def test_rule_spec_holding_period_validation():
    r = _rule()
    assert r.holding_period_mode == "none"
    assert r.holding_period_days == 0
    assert _rule(mode="lock", days=30).holding_period_days == 30
    assert _rule(mode="rolling", days=7).holding_period_mode == "rolling"
    assert VALID_HOLDING_PERIOD_MODES == ("none", "lock", "rolling")
    for kwargs in (
        {"mode": "bad", "days": 0},
        {"mode": "lock", "days": 0},
        {"mode": "rolling", "days": 0},
        {"mode": "lock", "days": -1},
        {"mode": "none", "days": 5},
        {"mode": "lock", "days": True},
        {"mode": "lock", "days": 1.5},
        {"mode": "rolling", "days": "7"},
    ):
        with pytest.raises(FundRuleError):
            _rule(**kwargs)


def test_normalize_holding_period_helper():
    assert normalize_holding_period("none", 0) == ("none", 0)
    assert normalize_holding_period("lock", 30) == ("lock", 30)
    assert normalize_holding_period("rolling", 7) == ("rolling", 7)
    for mode, days in (("bad", 0), ("lock", 0), ("rolling", -1),
                       ("none", 1), ("lock", True), ("lock", 1.0)):
        with pytest.raises(FundRuleError):
            normalize_holding_period(mode, days)


def test_detect_holding_period_hint():
    assert detect_holding_period_hint("南方誉鼎一年持有期混合", "") is True
    assert detect_holding_period_hint("", "某某30天滚动持有债券") is True
    assert detect_holding_period_hint("某某最短持有期基金", "") is True
    assert detect_holding_period_hint("测试基金A", "普通混合基金") is False
    assert detect_holding_period_hint("基金持有人结构", "") is False


def test_holding_period_state_lock_and_rolling():
    lock_rule = _rule(mode="lock", days=5)
    lot = _lot(confirm="2024-01-02")
    s = holding_period_state(lot, "2024-01-06", lock_rule)
    assert s["locked"] is True and s["holding_days"] == 4
    assert s["unlock_date"] == "2024-01-07"
    assert s["next_open_date"] == "2024-01-07"
    s = holding_period_state(lot, "2024-01-07", lock_rule)
    assert s["locked"] is False and s["holding_days"] == 5
    assert s["next_open_date"] is None

    roll_rule = _rule(mode="rolling", days=10)
    s = holding_period_state(lot, "2024-01-11", roll_rule)
    assert s["locked"] is True and s["next_open_date"] == "2024-01-12"
    s = holding_period_state(lot, "2024-01-12", roll_rule)
    assert s["locked"] is False and s["next_open_date"] == "2024-01-12"
    s = holding_period_state(lot, "2024-01-13", roll_rule)
    assert s["locked"] is True and s["next_open_date"] == "2024-01-22"
    s = holding_period_state(lot, "2024-01-22", roll_rule)
    assert s["locked"] is False and s["next_open_date"] == "2024-01-22"
    s = holding_period_state(lot, "2024-01-23", roll_rule)
    assert s["locked"] is True and s["next_open_date"] == "2024-02-01"

    none_rule = _rule(mode="none", days=0)
    s = holding_period_state(lot, "2024-01-02", none_rule)
    assert s["locked"] is False and s["next_open_date"] is None
    with pytest.raises(FundRuleError):
        holding_period_state(lot, "2024-01-01", lock_rule)
    with pytest.raises(FundRuleError):
        holding_period_state("bad-lot", "2024-01-02", lock_rule)
    with pytest.raises(FundRuleError):
        holding_period_state(lot, "bad-date", lock_rule)
    with pytest.raises(FundRuleError):
        holding_period_state(lot, "2024-01-02", "bad-rule")


def test_summarize_redeemable_respects_reserved_and_lock():
    rule = _rule(mode="lock", days=5)
    lots = [_lot("2024-01-02", 500.0, "lot-1"),
            _lot("2024-01-04", 300.0, "lot-2")]
    s = summarize_redeemable(lots, {}, "000001", "2024-01-06", rule)
    assert s["total_free"] == pytest.approx(800.0)
    assert s["redeemable"] == pytest.approx(0.0)
    assert s["locked"] == pytest.approx(800.0)
    assert s["next_open_date"] == "2024-01-07"
    s = summarize_redeemable(lots, {}, "000001", "2024-01-08", rule)
    assert s["redeemable"] == pytest.approx(500.0)
    assert s["locked"] == pytest.approx(300.0)
    assert s["next_open_date"] == "2024-01-09"
    s = summarize_redeemable(lots, {"lot-1": 200.0}, "000001", "2024-01-08", rule)
    assert s["total_free"] == pytest.approx(600.0)
    assert s["redeemable"] == pytest.approx(300.0)
    assert s["locked"] == pytest.approx(300.0)


# ================================================================ 2. 账本与引擎
def test_ledger_redeemable_and_locked_shares_api():
    rule = _rule(mode="lock", days=5)
    ledger = FundLedger(initial_cash=1000.0)
    order = OrderRequest(order_id="b1", fund_code="000001", side="purchase",
                         trade_date="2024-01-01", amount=1000.0)
    ledger.submit_purchase(order, rule, "2024-01-02")
    ledger.confirm_purchase("b1", 2.0, rule)
    assert ledger.available_shares("000001") == pytest.approx(500.0)
    assert ledger.redeemable_shares("000001", "2024-01-03", rule) == pytest.approx(0.0)
    assert ledger.locked_shares("000001", "2024-01-03", rule) == pytest.approx(500.0)
    assert ledger.redeemable_shares("000001", "2024-01-07", rule) == pytest.approx(500.0)
    assert ledger.locked_shares("000001", "2024-01-07", rule) == pytest.approx(0.0)
    with pytest.raises(InsufficientSharesError):
        ledger.submit_redeem(
            OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                         trade_date="2024-01-06", shares=100.0),
            rule, "2024-01-08", "2024-01-09")


def test_engine_lock_blocks_early_redeem_and_allows_unlock_date():
    rule = _rule(mode="lock", days=5)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", DAYS[0], amount=1000.0),
        OrderRequest("early", "000001", "redeem", "2024-01-06", shares=100.0),
        OrderRequest("ok", "000001", "redeem", "2024-01-07", shares=100.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders)
    assert result.final_reconcile["ok"] is True
    assert len(result.confirmations) == 2
    assert [c.order_id for c in result.confirmations] == ["buy-1", "ok"]
    assert len(result.rejected_orders) == 1
    rej = result.rejected_orders[0]
    assert rej["order_id"] == "early"
    assert "持有期锁定" in rej["reason"]
    assert rej["error_type"] == "InsufficientSharesError"
    redeem_conf = result.confirmations[1]
    assert redeem_conf.side == "redeem"
    assert redeem_conf.shares == pytest.approx(100.0)
    assert redeem_conf.lot_consumptions[0]["lot_id"] == "buy-1:lot"


def test_engine_lock_fifo_skips_locked_lots_and_rejects_partial():
    rule = _rule(mode="lock", days=5)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=3000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        OrderRequest("buy-2", "000001", "purchase", "2024-01-03", amount=1000.0),
        # lot1 确认 01-02（01-07 解锁），lot2 确认 01-04（01-09 解锁）
        OrderRequest("too-many", "000001", "redeem", "2024-01-08", shares=600.0),
        OrderRequest("lot1-only", "000001", "redeem", "2024-01-08", shares=500.0),
        OrderRequest("lot2-ok", "000001", "redeem", "2024-01-09", shares=495.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders)
    assert result.final_reconcile["ok"] is True
    ids = [c.order_id for c in result.confirmations]
    assert ids == ["buy-1", "buy-2", "lot1-only", "lot2-ok"]
    assert len(result.rejected_orders) == 1
    assert result.rejected_orders[0]["order_id"] == "too-many"
    assert "持有期锁定" in result.rejected_orders[0]["reason"]
    lot1_conf = result.confirmations[2]
    lot2_conf = result.confirmations[3]
    assert lot1_conf.lot_consumptions[0]["lot_id"] == "buy-1:lot"
    assert lot2_conf.lot_consumptions[0]["lot_id"] == "buy-2:lot"


def test_engine_rolling_only_open_on_cycle_end_dates():
    rule = _rule(mode="rolling", days=10)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        OrderRequest("r-before", "000001", "redeem", "2024-01-11", shares=100.0),
        OrderRequest("r-open1", "000001", "redeem", "2024-01-12", shares=100.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders)
    assert [c.order_id for c in result.confirmations] == ["buy-1", "r-open1"]
    assert len(result.rejected_orders) == 1
    assert "持有期锁定" in result.rejected_orders[0]["reason"]

    # 第一周期未赎回：滚入第二周期，第二周期到期日可赎回
    orders2 = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        OrderRequest("r-mid", "000001", "redeem", "2024-01-13", shares=100.0),
        OrderRequest("r-open2", "000001", "redeem", "2024-01-22", shares=100.0),
    ]
    result2 = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders2)
    assert [c.order_id for c in result2.confirmations] == ["buy-1", "r-open2"]
    assert len(result2.rejected_orders) == 1
    rej = result2.rejected_orders[0]
    assert rej["order_id"] == "r-mid" and "2024-01-22" in rej["reason"]


def test_engine_dividend_reinvest_lot_uses_own_confirm_date_lock():
    rule = _rule(mode="rolling", days=10)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0, dividend_mode="reinvest")
    div = DividendEvent(fund_code="000001", ex_date="2024-01-05",
                        cash_per_share=0.1, reinvest_nav=2.0, source="test")
    orders = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        # 原批次确认 01-02，滚动 10 天 -> 01-12 开放；再投批次确认 01-05 -> 01-15 开放
        OrderRequest("too-many", "000001", "redeem", "2024-01-12", shares=510.0),
        OrderRequest("orig-ok", "000001", "redeem", "2024-01-12", shares=500.0),
        OrderRequest("div-early", "000001", "redeem", "2024-01-14", shares=25.0),
        OrderRequest("div-ok", "000001", "redeem", "2024-01-15", shares=25.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs(),
                                dividends=[div]).run(orders)
    assert result.final_reconcile["ok"] is True
    ids = [c.order_id for c in result.confirmations]
    assert ids == ["buy-1", "orig-ok", "div-ok"]
    assert len(result.rejected_orders) == 2
    assert {r["order_id"] for r in result.rejected_orders} == {"too-many", "div-early"}
    assert all("持有期锁定" in r["reason"] for r in result.rejected_orders)
    assert result.confirmations[-1].lot_consumptions[0]["lot_id"].startswith("div:")


def test_engine_none_mode_stays_unlocked_backward_compatible():
    rule = _rule(mode="none", days=0)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        OrderRequest("redeem-1", "000001", "redeem", "2024-01-02", shares=100.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders)
    assert [c.order_id for c in result.confirmations] == ["buy-1", "redeem-1"]
    assert result.rejected_orders == ()


# ================================================================ 3. DB 适配与组合
@pytest.fixture()
def holding_db(tmp_path):
    db = tmp_path / "holding.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE fund_master (
            fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT NOT NULL,
            fund_name TEXT NOT NULL DEFAULT '');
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
        CREATE TABLE fund_dividends (
            dividend_id INTEGER PRIMARY KEY AUTOINCREMENT, share_class_id INTEGER NOT NULL,
            record_date TEXT, ex_date TEXT NOT NULL, pay_date TEXT,
            cash_per_share REAL NOT NULL, per_10_raw TEXT NOT NULL,
            dividend_type TEXT NOT NULL DEFAULT 'cash', reinvest_nav REAL,
            source TEXT NOT NULL, source_updated_at TEXT, ingested_at TEXT NOT NULL);
    """)
    conn.executemany(
        "INSERT INTO fund_master VALUES (?,?,?)",
        [(1, "000001", "测试基金A"), (2, "000002", "测试基金B"),
         (4, "000004", "南方誉鼎一年持有期混合型证券投资基金"),
         (5, "000005", "博远鑫享30天滚动持有债券型证券投资基金")])
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, 10.0),
         (502, 2, "000002", "测试基金B", 1, 10.0),
         (504, 4, "000004", "南方誉鼎一年持有期混合型证券投资基金", 1, 10.0),
         (505, 5, "000005", "博远鑫享30天滚动持有债券型证券投资基金", 1, 10.0)])
    for sid in (501, 502, 504, 505):
        for i, d in enumerate(DAYS):
            conn.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                "unit_nav, nav_status) VALUES (?, ?, 'net_value', ?, 'normal')",
                (sid, d, round(2.0 + 0.01 * i, 6)))
        for fee_type, order, rate, lo, hi in [
                ("purchase", 0, 0.0, 0.0, 1_000_000.0),
                ("redemption", 0, 0.0, None, None)]:
            conn.execute(
                "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate) VALUES (?,?,?,?,?,?)",
                (sid, fee_type, order, lo, hi, rate))
    conn.commit()
    conn.close()
    return db


def test_adapter_holding_period_overrides_and_hint_fail_closed(holding_db):
    funds = {f["share_class_code"]: f for f in list_funds_for_backtest(holding_db)}
    assert funds["000001"]["holding_period_hint"] is False
    assert funds["000004"]["holding_period_hint"] is True
    assert funds["000005"]["holding_period_hint"] is True
    # 普通基金默认 none/0
    r = build_rule_from_db(holding_db, "000001")
    assert (r.holding_period_mode, r.holding_period_days) == ("none", 0)
    # 显式覆盖 lock / rolling
    r = build_rule_from_db(holding_db, "000001", holding_period_mode="lock",
                           holding_period_days=10)
    assert (r.holding_period_mode, r.holding_period_days) == ("lock", 10)
    r = build_rule_from_db(holding_db, "000001", holding_period_mode="rolling",
                           holding_period_days=7)
    assert (r.holding_period_mode, r.holding_period_days) == ("rolling", 7)
    # 参数成对与合法性 fail-closed
    for kwargs in (
        {"holding_period_mode": "lock"},
        {"holding_period_days": 10},
        {"holding_period_mode": "lock", "holding_period_days": 0},
        {"holding_period_mode": "none", "holding_period_days": 5},
        {"holding_period_mode": "bad", "holding_period_days": 5},
        {"holding_period_mode": "lock", "holding_period_days": True},
    ):
        with pytest.raises(FundRuleError):
            build_rule_from_db(holding_db, "000001", **kwargs)
    # 名称含持有期但无结构化天数：默认/显式 none 均 fail-closed
    with pytest.raises(FundRuleError):
        build_rule_from_db(holding_db, "000004")
    with pytest.raises(FundRuleError):
        build_rule_from_db(holding_db, "000004", holding_period_mode="none",
                           holding_period_days=0)
    r = build_rule_from_db(holding_db, "000004", holding_period_mode="lock",
                           holding_period_days=365)
    assert (r.holding_period_mode, r.holding_period_days) == ("lock", 365)
    r = build_rule_from_db(holding_db, "000005", holding_period_mode="rolling",
                           holding_period_days=30)
    assert (r.holding_period_mode, r.holding_period_days) == ("rolling", 30)


def test_adapter_run_backtest_with_holding_lock_readonly(holding_db):
    before = hashlib.sha256(Path(holding_db).read_bytes()).hexdigest()
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", "2024-01-01", amount=1000.0),
        OrderRequest("early", "000001", "redeem", "2024-01-06", shares=100.0),
        OrderRequest("ok", "000001", "redeem", "2024-01-07", shares=100.0),
    ]
    result, summary = run_fund_backtest_from_db(
        holding_db, cfg, "000001", orders,
        rule_overrides={"holding_period_mode": "lock", "holding_period_days": 5})
    assert summary.all_reconcile_ok is True
    assert summary.redeem_count == 1
    assert summary.rejected_count == 1
    assert "持有期锁定" in result.rejected_orders[0]["reason"]
    with pytest.raises(FundRuleError):
        run_fund_backtest_from_db(
            holding_db, cfg, "000001", orders,
            rule_overrides={"unknown_holding_key": 1})
    # 名称含持有期且未提供持有期覆盖 -> fail-closed
    with pytest.raises(FundRuleError):
        run_fund_backtest_from_db(holding_db, cfg, "000004", orders)
    after = hashlib.sha256(Path(holding_db).read_bytes()).hexdigest()
    assert after == before


def test_portfolio_holding_lock_and_override_keys(holding_db):
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=5000.0)
    plans = [
        PortfolioFundPlan("000001", amount=1000.0, mode="lump_sum"),
        PortfolioFundPlan("000002", amount=1000.0, mode="lump_sum"),
    ]
    extra = [
        OrderRequest("r-early", "000001", "redeem", "2024-01-06", shares=100.0),
        OrderRequest("r-ok", "000001", "redeem", "2024-01-07", shares=100.0),
    ]
    result, summary = run_portfolio_backtest_from_db(
        holding_db, cfg, plans,
        rule_overrides_by_code={
            "000001": {"holding_period_mode": "lock", "holding_period_days": 5},
            "000002": {"holding_period_mode": "none", "holding_period_days": 0},
        },
        extra_orders=extra)
    assert summary.all_reconcile_ok is True
    assert summary.redeem_count == 1 and summary.rejected_count == 1
    assert result.rejected_orders[0]["order_id"] == "r-early"
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            holding_db, cfg, plans,
            rule_overrides_by_code={"000001": {"bad_key": 1}})
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            holding_db, cfg,
            [PortfolioFundPlan("000004", amount=1000.0, mode="lump_sum")])


def test_pure_portfolio_holding_lock():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=3000.0)
    plans = [
        PortfolioFundPlan("000001", amount=1000.0, mode="lump_sum",
                          rule=_rule("000001", mode="rolling", days=10)),
        PortfolioFundPlan("000002", amount=1000.0, mode="lump_sum",
                          rule=_rule("000002")),
    ]
    navs = {"000001": _navs("000001")["000001"],
            "000002": _navs("000002", 3.0)["000002"]}
    extra = [
        OrderRequest("r1", "000001", "redeem", "2024-01-11", shares=100.0),
        OrderRequest("r2", "000001", "redeem", "2024-01-12", shares=100.0),
    ]
    result, summary = run_portfolio_backtest(cfg, plans, DAYS, navs,
                                             extra_orders=extra)
    assert summary.redeem_count == 1 and summary.rejected_count == 1
    assert result.rejected_orders[0]["order_id"] == "r1"
    assert "持有期锁定" in result.rejected_orders[0]["reason"]


# ================================================================ 4. 页面 helper 与静态检查
def _load_page(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_page6_manual_rule_holding_period_and_static():
    page = _load_page(PAGE6, "fund_backtest_page6_3b16")
    rule = page.build_manual_rule(
        "000002", purchase_rate=0.015, redeem_rates=(0.015, 0.005, 0.0),
        confirmed=True, holding_period_mode="lock", holding_period_days=30)
    assert (rule.holding_period_mode, rule.holding_period_days) == ("lock", 30)
    rule2 = page.build_manual_rule(
        "000002", purchase_rate=0.015, redeem_rates=(0.015, 0.005, 0.0),
        confirmed=True, holding_period_mode="rolling", holding_period_days=7)
    assert (rule2.holding_period_mode, rule2.holding_period_days) == ("rolling", 7)
    for kwargs in ({"holding_period_mode": "bad", "holding_period_days": 0},
                   {"holding_period_mode": "lock", "holding_period_days": 0},
                   {"holding_period_mode": "none", "holding_period_days": 3}):
        with pytest.raises(FundRuleError):
            page.build_manual_rule(
                "000002", purchase_rate=0.015,
                redeem_rates=(0.015, 0.005, 0.0), confirmed=True, **kwargs)
    assert page.validate_holding_period_choice(
        {"holding_period_hint": False}, "lock", 10) == ("lock", 10)
    assert page.validate_holding_period_choice(
        {"holding_period_hint": True}, "rolling", 30) == ("rolling", 30)
    with pytest.raises(FundRuleError):
        page.validate_holding_period_choice(
            {"holding_period_hint": True}, "none", 0)
    with pytest.raises(FundRuleError):
        page.validate_holding_period_choice(
            {"holding_period_hint": True}, "lock", 0)
    text = PAGE6.read_text(encoding="utf-8")
    for needed in ("持有期规则", "最短持有期锁定", "滚动持有期",
                   "holding_period_mode", "holding_period_days",
                   "holding_period_hint"):
        assert needed in text, needed
    for word in FORBIDDEN:
        assert word not in text, word


def test_page8_overrides_holding_period_and_static():
    py_compile.compile(str(PAGE8), doraise=True)
    page = _load_page(PAGE8, "fund_portfolio_page8_3b16")
    ov = page.build_rule_overrides(
        ["000001", "000002"], purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=3, purchase_discount=1.0, purchase_fee_mode="outer")
    assert ov["000001"]["holding_period_mode"] == "none"
    assert ov["000001"]["holding_period_days"] == 0
    ov2 = page.build_rule_overrides(
        ["000001", "000002"], purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=3, purchase_discount=1.0, purchase_fee_mode="outer",
        holding_period_mode="rolling", holding_period_days=30)
    assert ov2["000002"]["holding_period_mode"] == "rolling"
    assert ov2["000002"]["holding_period_days"] == 30
    with pytest.raises(FundRuleError):
        page.build_rule_overrides(
            ["000001"], purchase_confirm_days=1, redeem_confirm_days=1,
            redeem_settle_days=3, purchase_discount=1.0,
            purchase_fee_mode="outer", holding_period_mode="lock",
            holding_period_days=0)
    text = PAGE8.read_text(encoding="utf-8")
    for needed in ("持有期规则", "最短持有期锁定", "滚动持有期",
                   "holding_period_mode", "holding_period_days",
                   "holding_period_hint"):
        assert needed in text, needed
    for word in FORBIDDEN:
        assert word not in text, word
