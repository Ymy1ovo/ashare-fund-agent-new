"""阶段 3B-14：多基金组合级定投回测专项测试（纯内存 + 临时 SQLite，不写正式库）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import py_compile
import sqlite3
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    DividendEvent, FeeTier, FundBacktestConfig, FundBacktestError, FundRuleError,
    FundRuleSpec, OrderRequest, PortfolioFundPlan, build_portfolio_orders,
    format_portfolio_summary_dict, portfolio_breakdown, run_portfolio_backtest,
    run_portfolio_backtest_from_db,
)

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]
PAGE = ROOT / "dashboard" / "pages" / "8_多基金组合定投回测.py"


def _rule(code: str = "000001", *, purchase_rate: float = 0.0,
          redeem_rate: float = 0.0, discount: float = 1.0,
          **overrides) -> FundRuleSpec:
    kwargs = dict(
        fund_code=code, purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=purchase_rate,
                                    source="test"),),
        redeem_fee_tiers=(FeeTier(tier_order=0, rate=redeem_rate,
                                  source="test"),),
        purchase_discount=discount,
    )
    kwargs.update(overrides)
    return FundRuleSpec(**kwargs)


def _navs(code: str, start: float = 2.0, step: float = 0.1) -> dict[str, float]:
    return {d: round(start + step * i, 6) for i, d in enumerate(DAYS)}


def _plan(code: str, rule: FundRuleSpec | None, **kwargs) -> PortfolioFundPlan:
    return PortfolioFundPlan(fund_code=code, rule=rule, **kwargs)


# ================================================================ 1. 计划与订单
@pytest.mark.parametrize("kwargs", [
    {"fund_code": "", "amount": 100.0},
    {"fund_code": "000001", "amount": 0.0},
    {"fund_code": "000001", "amount": -1.0},
    {"fund_code": "000001", "amount": float("nan")},
    {"fund_code": "000001", "amount": float("inf")},
    {"fund_code": "000001", "amount": True},
    {"fund_code": "000001", "amount": 100.0, "mode": "bad"},
    {"fund_code": "000001", "amount": 100.0, "frequency": "bad"},
    {"fund_code": "000001", "amount": 100.0, "step": 0},
    {"fund_code": "000001", "amount": 100.0, "step": True},
    {"fund_code": "000001", "amount": 100.0, "start_date": "bad-date"},
    {"fund_code": "000001", "amount": 100.0,
     "start_date": "2024-02-01", "end_date": "2024-01-01"},
    {"fund_code": "000001", "amount": 100.0, "rule": _rule("000002")},
])
def test_plan_validation_fail_closed(kwargs):
    with pytest.raises(FundRuleError):
        PortfolioFundPlan(**kwargs)


def test_build_portfolio_orders_deterministic_and_plan_priority():
    plans = [
        _plan("000001", None, amount=1000.0, mode="dca",
              frequency="every_n_days", step=5),
        _plan("000002", None, amount=2000.0, mode="lump_sum",
              start_date=DAYS[2], end_date=DAYS[5]),
    ]
    orders = build_portfolio_orders(DAYS, plans)
    assert [o.order_id for o in orders] == [
        f"dca-000001-{DAYS[0]}-0", f"dca-000001-{DAYS[5]}-1",
        f"dca-000001-{DAYS[10]}-2", f"lump-000002-{DAYS[2]}",
    ]
    assert [o.fund_code for o in orders] == ["000001", "000001", "000001", "000002"]
    assert all(o.side == "purchase" for o in orders)
    # 同日多计划：plan 顺序即引擎处理顺序（先 000001 后 000002）
    extra = OrderRequest(order_id="x1", fund_code="000001", side="redeem",
                         trade_date=DAYS[5], shares=10.0)
    orders2 = build_portfolio_orders(DAYS, plans, extra_orders=[extra])
    assert orders2[-1].order_id == "x1"


def test_build_portfolio_orders_monthly_first_and_fail_closed():
    days = ["2024-01-31", "2024-02-01", "2024-02-02", "2024-03-01"]
    plans = [_plan("000001", None, amount=500.0, mode="dca",
                   frequency="monthly_first")]
    orders = build_portfolio_orders(days, plans)
    assert [o.trade_date for o in orders] == ["2024-01-31", "2024-02-01", "2024-03-01"]
    with pytest.raises(FundRuleError):
        build_portfolio_orders(DAYS, [
            _plan("000001", None, amount=100.0, mode="dca",
                  start_date="2025-01-01", end_date="2025-02-01")])
    with pytest.raises(FundRuleError):
        build_portfolio_orders(DAYS, [
            _plan("000001", None, amount=100.0, mode="lump_sum",
                  start_date="2025-01-01", end_date="2025-02-01")])
    with pytest.raises(FundRuleError):
        build_portfolio_orders(DAYS, [
            _plan("000001", None, amount=100.0),
            _plan("000001", None, amount=200.0)])
    with pytest.raises(FundRuleError):
        build_portfolio_orders(DAYS, [])
    with pytest.raises(FundRuleError):
        build_portfolio_orders([], [_plan("000001", None, amount=100.0)])
    with pytest.raises(FundRuleError):
        build_portfolio_orders(DAYS, [_plan("000001", None, amount=100.0)],
                               extra_orders=["not-an-order"])


# ================================================================ 2. 纯内存多基金回测
def test_run_portfolio_backtest_shared_cash_and_breakdown():
    plans = [
        _plan("000001", _rule("000001"), amount=2000.0, mode="dca",
              frequency="every_n_days", step=5),
        _plan("000002", _rule("000002"), amount=3000.0, mode="lump_sum"),
    ]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=20000.0)
    navs = {"000001": _navs("000001", 2.0, 0.1),
            "000002": _navs("000002", 3.0, 0.05)}
    result, summary = run_portfolio_backtest(cfg, plans, DAYS, navs)
    assert summary.purchase_count == 4
    assert summary.redeem_count == 0
    assert summary.rejected_count == 0
    assert summary.all_reconcile_ok is True
    assert summary.total_fees_paid == pytest.approx(0.0)
    # A: 1000 + 800 + 666.6667 份；B: 1000 份；终值 NAV 3.4 / 3.7；现金 11000
    expected_a = 2000.0 / 2.0 + 2000.0 / 2.5 + 2000.0 / 3.0
    expected_equity = 11000.0 + expected_a * 3.4 + 1000.0 * 3.7
    assert summary.final_equity == pytest.approx(expected_equity, abs=1e-6)
    assert summary.total_return == pytest.approx(expected_equity / 20000.0 - 1.0,
                                                 abs=1e-9)
    assert result.final_reconcile["ok"] is True
    bd = portfolio_breakdown(result, ["000001", "000002"])
    assert bd["research_only"] is True and bd["is_formal_advice"] is False
    a, b = bd["by_fund"]["000001"], bd["by_fund"]["000002"]
    assert a["purchase_count"] == 3
    assert a["purchase_gross"] == pytest.approx(6000.0)
    assert b["purchase_count"] == 1
    assert b["purchase_gross"] == pytest.approx(3000.0)
    assert bd["totals"]["total_fees"] == pytest.approx(0.0)
    assert bd["totals"]["rejected_count"] == 0
    payload = format_portfolio_summary_dict(summary, bd)
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    assert payload["portfolio_breakdown"]["by_fund"]["000001"]["purchase_count"] == 3
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def test_run_portfolio_backtest_redeem_fee_and_breakdown():
    rule = _rule("000001", redeem_rate=0.01)
    plans = [_plan("000001", rule, amount=2000.0, mode="lump_sum")]
    extra = [OrderRequest(order_id="redeem-1", fund_code="000001",
                          side="redeem", trade_date=DAYS[5], shares=400.0)]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=5000.0)
    navs = {"000001": _navs("000001", 2.0, 0.1)}
    result, summary = run_portfolio_backtest(
        cfg, plans, DAYS, navs, extra_orders=extra)
    assert summary.purchase_count == 1 and summary.redeem_count == 1
    assert summary.purchase_fees_paid == pytest.approx(0.0)
    assert summary.redeem_fees_paid == pytest.approx(10.0)
    assert summary.total_fees_paid == pytest.approx(10.0)
    # 400 份 * T日净值 2.5 * 1% = 10；净额 990；余 600 份 * 3.4 + 现金 3990
    assert summary.final_equity == pytest.approx(3990.0 + 600.0 * 3.4, abs=1e-6)
    bd = portfolio_breakdown(result, ["000001"])
    rec = bd["by_fund"]["000001"]
    assert rec["redeem_count"] == 1
    assert rec["redeem_gross"] == pytest.approx(1000.0)
    assert rec["redeem_fees"] == pytest.approx(10.0)
    assert rec["redeem_net"] == pytest.approx(990.0)
    assert bd["totals"]["redeem_fees"] == pytest.approx(10.0)


@pytest.mark.parametrize("mode", ["cash", "reinvest"])
def test_run_portfolio_backtest_dividend_modes_and_breakdown(mode):
    plans = [_plan("000001", _rule("000001"), amount=2000.0, mode="lump_sum")]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=5000.0, dividend_mode=mode)
    navs = {"000001": _navs("000001", 2.0, 0.1)}
    div = DividendEvent(fund_code="000001", ex_date=DAYS[3],
                        cash_per_share=0.1, source="test")
    result, summary = run_portfolio_backtest(cfg, plans, DAYS, navs,
                                             dividends=[div])
    assert summary.dividend_count == 1
    assert summary.total_dividend_income == pytest.approx(100.0)
    if mode == "cash":
        assert summary.dividend_cash_income == pytest.approx(100.0)
        assert summary.dividend_reinvest_income == pytest.approx(0.0)
        assert summary.final_equity == pytest.approx(3100.0 + 1000.0 * 3.4, abs=1e-6)
    else:
        assert summary.dividend_reinvest_income == pytest.approx(100.0)
        assert summary.dividend_cash_income == pytest.approx(0.0)
        new_shares = 100.0 / 2.3
        assert summary.final_equity == pytest.approx(
            3000.0 + (1000.0 + new_shares) * 3.4, abs=1e-6)
    bd = portfolio_breakdown(result, ["000001"])
    rec = bd["by_fund"]["000001"]
    assert rec["dividend_count"] == 1
    assert rec["total_dividend_income"] == pytest.approx(100.0)
    assert rec["dividend_cash_income"] == pytest.approx(100.0 if mode == "cash" else 0.0)
    assert rec["dividend_reinvest_income"] == pytest.approx(100.0 if mode == "reinvest" else 0.0)


def test_run_portfolio_backtest_insufficient_cash_rejects_later_plan():
    plans = [
        _plan("000001", _rule("000001"), amount=2000.0, mode="lump_sum"),
        _plan("000002", _rule("000002"), amount=1000.0, mode="lump_sum"),
    ]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2500.0)
    navs = {"000001": _navs("000001", 2.0, 0.1),
            "000002": _navs("000002", 3.0, 0.05)}
    result, summary = run_portfolio_backtest(cfg, plans, DAYS, navs)
    assert summary.purchase_count == 1
    assert summary.rejected_count == 1
    assert result.rejected_orders[0]["fund_code"] == "000002"
    assert "可用现金不足" in result.rejected_orders[0]["reason"]
    bd = portfolio_breakdown(result, ["000001", "000002"])
    assert bd["by_fund"]["000001"]["rejected_count"] == 0
    assert bd["by_fund"]["000002"]["rejected_count"] == 1
    assert bd["totals"]["rejected_count"] == 1


def test_run_portfolio_backtest_fail_closed_paths():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=20000.0)
    navs = {"000001": _navs("000001", 2.0, 0.1),
            "000002": _navs("000002", 3.0, 0.05)}
    with pytest.raises(FundRuleError):
        run_portfolio_backtest(cfg, [_plan("000001", None, amount=1000.0)],
                               DAYS, navs)
    with pytest.raises(FundRuleError):
        run_portfolio_backtest(
            cfg, [_plan("000001", _rule("000001"), amount=1000.0),
                  _plan("000001", _rule("000001"), amount=1000.0)], DAYS, navs)
    with pytest.raises(FundRuleError):
        run_portfolio_backtest(
            cfg, [_plan("000003", _rule("000003"), amount=1000.0)], DAYS, navs)
    bad_navs = {"000001": dict(navs["000001"]), "000002": dict(navs["000002"])}
    del bad_navs["000001"][DAYS[5]]
    with pytest.raises(FundRuleError):
        run_portfolio_backtest(
            cfg, [_plan("000001", _rule("000001"), amount=2000.0,
                        mode="lump_sum")], DAYS, bad_navs)
    bad_navs2 = {"000001": dict(navs["000001"]), "000002": dict(navs["000002"])}
    bad_navs2["000001"][DAYS[0]] = float("nan")
    with pytest.raises(FundRuleError):
        run_portfolio_backtest(
            cfg, [_plan("000001", _rule("000001"), amount=1000.0)], DAYS, bad_navs2)


def test_portfolio_breakdown_fail_closed_on_mismatch():
    plans = [_plan("000001", _rule("000001"), amount=1000.0, mode="lump_sum"),
             _plan("000002", _rule("000002"), amount=1000.0, mode="lump_sum")]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=5000.0)
    navs = {"000001": _navs("000001", 2.0, 0.1),
            "000002": _navs("000002", 3.0, 0.05)}
    result, _ = run_portfolio_backtest(cfg, plans, DAYS, navs)
    with pytest.raises(FundBacktestError):
        portfolio_breakdown(result, ["000001"])  # 漏声明 000002
    with pytest.raises(FundRuleError):
        portfolio_breakdown(result, ["000001", "000001"])
    with pytest.raises(FundRuleError):
        portfolio_breakdown(result, [])
    with pytest.raises(FundRuleError):
        portfolio_breakdown("not-a-result", ["000001"])

# ================================================================ 3. DB 只读适配
@pytest.fixture()
def fund_db(tmp_path):
    db = tmp_path / "portfolio_funds.db"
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
         (3, "000003", "无费率基金")])
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, 10.0),
         (502, 2, "000002", "测试基金B", 1, 10.0),
         (503, 3, "000003", "无费率基金", 1, 10.0)])
    for i, d in enumerate(DAYS):
        conn.execute(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
            "unit_nav, acc_nav, nav_status, source, ingested_at) "
            "VALUES (501,?, 'net_value', ?, ?, 'normal', 'test', '')",
            (d, round(2.0 + 0.05 * i, 6), round(2.1 + 0.05 * i, 6)))
        conn.execute(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
            "unit_nav, acc_nav, nav_status, source, ingested_at) "
            "VALUES (502,?, 'net_value', ?, ?, 'normal', 'test', '')",
            (d, round(3.0 + 0.03 * i, 6), round(3.1 + 0.03 * i, 6)))
    fee_rows = []
    for sid in (501, 502):
        fee_rows.extend([
            (sid, "purchase", 0, 0.0, 1_000_000.0, 0.015, None, None, None),
            (sid, "redemption", 0, None, None, 0.015, 0, 7, 0),
            (sid, "redemption", 1, None, None, 0.005, 7, 30, 0),
            (sid, "redemption", 2, None, None, 0.0, 30, None, 0),
        ])
    conn.executemany(
        "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
        "lower_bound, upper_bound, rate, holding_days_min, holding_days_max, "
        "holding_days_max_inclusive) VALUES (?,?,?,?,?,?,?,?,?)", fee_rows)
    conn.execute(
        "INSERT INTO fund_dividends (share_class_id, record_date, ex_date, "
        "pay_date, cash_per_share, per_10_raw, dividend_type, reinvest_nav, "
        "source, source_updated_at, ingested_at) "
        "VALUES (501, ?, ?, ?, 0.05, '每10份派现金0.5000元', 'cash', NULL, "
        "'test', NULL, '')",
        (DAYS[4], DAYS[5], DAYS[6]))
    conn.commit()
    conn.close()
    return db


def test_db_adapter_multi_fund_readonly_and_breakdown(fund_db):
    before = hashlib.sha256(Path(fund_db).read_bytes()).hexdigest()
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100000.0)
    plans = [
        PortfolioFundPlan("000001", amount=10000.0, mode="lump_sum"),
        PortfolioFundPlan("000002", amount=5000.0, mode="lump_sum"),
    ]
    result, summary = run_portfolio_backtest_from_db(fund_db, cfg, plans)
    assert summary.purchase_count == 2
    assert summary.rejected_count == 0
    assert summary.dividend_count == 1
    assert summary.total_dividend_income > 0
    assert summary.all_reconcile_ok is True
    assert summary.research_only is True and summary.is_formal_advice is False
    bd = portfolio_breakdown(result, ["000001", "000002"])
    assert bd["by_fund"]["000001"]["dividend_count"] == 1
    assert bd["by_fund"]["000002"]["dividend_count"] == 0
    assert bd["totals"]["total_dividend_income"] == pytest.approx(
        summary.total_dividend_income)
    assert bd["totals"]["total_fees"] == pytest.approx(summary.total_fees_paid)
    after = hashlib.sha256(Path(fund_db).read_bytes()).hexdigest()
    assert after == before


def test_db_adapter_fail_closed_and_rule_overrides(fund_db, tmp_path):
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100000.0)
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, cfg, [PortfolioFundPlan("000003", amount=1000.0,
                                             mode="lump_sum")])
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, cfg, [PortfolioFundPlan("000001", amount=1000.0),
                           PortfolioFundPlan("000001", amount=1000.0)])
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, cfg, [PortfolioFundPlan("000001", amount=1000.0)],
            rule_overrides_by_code={"999999": {"purchase_discount": 0.1}})
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, cfg, [PortfolioFundPlan("000001", amount=1000.0)],
            rule_overrides_by_code={"000001": {"unknown_key": 1}})
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, cfg,
            [PortfolioFundPlan("000001", amount=1000.0, mode="lump_sum",
                               rule=_rule("000001"))],
            rule_overrides_by_code={"000001": {"purchase_discount": 0.1}})
    # 区间外无净值 fail-closed
    bad_cfg = FundBacktestConfig(start_date="2025-01-01",
                                 end_date="2025-02-01", initial_cash=100000.0)
    with pytest.raises(FundRuleError):
        run_portfolio_backtest_from_db(
            fund_db, bad_cfg,
            [PortfolioFundPlan("000001", amount=1000.0, mode="lump_sum")])
    # 折扣覆盖生效：1折比原价费用低
    plans = [
        PortfolioFundPlan("000001", amount=10000.0, mode="lump_sum"),
        PortfolioFundPlan("000002", amount=5000.0, mode="lump_sum"),
    ]
    _, s_full = run_portfolio_backtest_from_db(fund_db, cfg, plans)
    _, s_disc = run_portfolio_backtest_from_db(
        fund_db, cfg, plans,
        rule_overrides_by_code={
            "000001": {"purchase_discount": 0.1},
            "000002": {"purchase_discount": 0.1},
        })
    assert s_full.purchase_fees_paid > 0
    # 外扣法：fee = gross * eff / (1 + eff)，eff = 0.015 * 0.1
    eff = 0.015 * 0.1
    expected_disc = (10000.0 + 5000.0) * eff / (1.0 + eff)
    assert s_disc.purchase_fees_paid == pytest.approx(expected_disc)
    assert s_disc.purchase_fees_paid < s_full.purchase_fees_paid
    # 旧库无分红表时按无分红兼容（不因缺表崩溃，但坏数据仍 fail-closed）
    nodiv = tmp_path / "nodiv.db"
    import shutil
    shutil.copy2(fund_db, nodiv)
    con = sqlite3.connect(nodiv)
    try:
        con.execute("DROP TABLE fund_dividends")
        con.commit()
    finally:
        con.close()
    _, s_nodiv = run_portfolio_backtest_from_db(nodiv, cfg, plans)
    assert s_nodiv.dividend_count == 0
    assert s_nodiv.purchase_count == 2


# ================================================================ 4. 页面
def _load_page():
    spec = importlib.util.spec_from_file_location("fund_portfolio_page8", PAGE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_page_static_helpers_and_no_forbidden_language():
    py_compile.compile(str(PAGE), doraise=True)
    text = PAGE.read_text(encoding="utf-8")
    for needed in ("研究沙盒", "不构成任何正式投资建议", "research_only",
                   "is_formal_advice", "report_gate_dict", "mode=ro",
                   "run_portfolio_backtest_from_db"):
        assert needed in text, needed
    for forbidden in ("init_db", "建议买入", "建议卖出", "推荐买入",
                      "推荐卖出", "立即买入", "立即卖出", "应当申购", "应当赎回"):
        assert forbidden not in text, forbidden
    page = _load_page()
    banner = page.gate_banner_text({
        "ready_for_backtest": False, "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False})
    assert "研究沙盒" in banner and "回测执行=关闭" in banner
    assert page.pct_text(0.1234) == "12.34%"
    assert page.pct_text(None) == "N/A"
    plans = page.build_plans(
        ["000001", "000002"], {"000001": 1000.0, "000002": 2000.0},
        mode="dca", frequency="monthly_first", step=5,
        start_day=date(2024, 1, 1), end_day=date(2024, 1, 19))
    assert [p.fund_code for p in plans] == ["000001", "000002"]
    assert [p.amount for p in plans] == [1000.0, 2000.0]
    with pytest.raises(FundRuleError):
        page.build_plans(["000001"], {}, mode="dca", frequency="monthly_first",
                         step=5, start_day=date(2024, 1, 1),
                         end_day=date(2024, 1, 19))
    with pytest.raises(FundRuleError):
        page.build_plans(["000001", "000001"], {"000001": 1000.0},
                         mode="dca", frequency="monthly_first", step=5,
                         start_day=date(2024, 1, 1),
                         end_day=date(2024, 1, 19))
    ov = page.build_rule_overrides(
        ["000001", "000002"], purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=3, purchase_discount=0.1, purchase_fee_mode="outer")
    assert set(ov) == {"000001", "000002"}
    assert ov["000001"]["purchase_discount"] == pytest.approx(0.1)
    with pytest.raises(FundRuleError):
        page.build_rule_overrides(
            ["000001"], purchase_confirm_days=1, redeem_confirm_days=1,
            redeem_settle_days=3, purchase_discount=0.0,
            purchase_fee_mode="outer")
    with pytest.raises(FundRuleError):
        page.build_rule_overrides(
            ["000001"], purchase_confirm_days=2, redeem_confirm_days=2,
            redeem_settle_days=1, purchase_discount=1.0,
            purchase_fee_mode="outer")
    bd_df = page.breakdown_dataframe({
        "fund_codes": ["000001"],
        "by_fund": {"000001": {"purchase_count": 2, "purchase_gross": 2000.0}},
    })
    assert list(bd_df["基金代码"]) == ["000001"]


def test_page_app_test_renders_with_temp_db(monkeypatch, fund_db):
    from streamlit.testing.v1 import AppTest
    import app.config as config_module
    import app.database.db as db_module
    sentinel = SimpleNamespace(
        database_path=fund_db, data_dir=fund_db.parent,
        log_dir=fund_db.parent, report_dir=fund_db.parent)
    monkeypatch.setattr(db_module, "settings", sentinel)
    monkeypatch.setattr(config_module, "settings", sentinel)
    at = AppTest.from_file(str(PAGE), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = []
    for kind in ("title", "markdown", "caption", "warning", "info",
                 "error", "success", "subheader"):
        for el in at.get(kind):
            texts.append(str(getattr(el, "value", "")))
    joined = "\n".join(texts)
    assert "多基金组合级定投回测研究沙盒" in joined
    assert "研究沙盒" in joined
    assert "research_only=True" in joined
    assert "回测执行=关闭" in joined
    assert not at.error, [str(e.value) for e in at.error]