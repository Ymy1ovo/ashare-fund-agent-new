"""阶段 3B-9.24：ETF 回测账本对账与现金分红应收一致性专项测试。

全部使用 tests/test_corporate_actions.py 的临时库种子与人工行情，
逐项断言具体金额（手算），不只检查字段存在。
执行模式：默认 sandbox（研究运行，账本机制与 formal 共用）；formal 路径由
gate_provider_override 打开门禁后验证。
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
from app.backtest.metrics import reconcile  # noqa: E402
from app.backtest.models import DailySnapshot  # noqa: E402
from app.backtest.portfolio import Portfolio, PortfolioError  # noqa: E402
from app.backtest.strategies.base import TargetWeight  # noqa: E402
from app.backtest.corporate_actions import ACTION_CASH_DISTRIBUTION  # noqa: E402
from tests.test_corporate_actions import _insert_action, _run, _seed  # noqa: E402


def _by_date(result):
    return {d.trade_date.isoformat(): d for d in result.daily}


def _reconcile_result(result):
    return reconcile(
        result.daily, result.trades, result.initial_cash,
        dividend_confirmations=getattr(result, "dividend_confirmations", None),
        dividend_settlements=getattr(result, "dividend_settlements", None),
        corporate_action_cashflows=getattr(result, "corporate_action_ledger", None),
    )


def _trade_cash_flow(trades):
    total = 0.0
    for t in trades:
        total += (-t.gross_amount if t.side == "buy" else t.gross_amount) - t.total_fees
    return total


# ================================================================ 1. 无分红普通持仓手算
def test_no_dividend_ledger_reconciles_with_hand_calc(temp_db):
    dates = _seed(temp_db, {"510300": [10.0] * 6})
    plan = {dates[0]: [TargetWeight("510300", 1.0)]}
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    check = _reconcile_result(result)
    assert check["ok"], check["errors"]
    assert result.trades, "应有买入成交"
    buy = result.trades[0]
    # 手算：期初现金 - 买入金额 - 交易费用 = 买入后现金；价格全程 10 不变
    assert result.daily[0].cash == pytest.approx(100000.0)
    assert result.daily[1].cash == pytest.approx(
        100000.0 - buy.gross_amount - buy.total_fees, abs=1e-6)
    assert result.daily[-1].cash == pytest.approx(
        100000.0 + _trade_cash_flow(result.trades), abs=1e-4)
    for item in result.daily:
        assert item.dividend_receivable == pytest.approx(0.0)
        assert item.total_assets == pytest.approx(
            item.cash + item.market_value + item.dividend_receivable, abs=1e-6)
    assert result.daily[-1].fees_paid_cumulative == pytest.approx(
        sum(t.total_fees for t in result.trades), abs=1e-6)


# ================================================================ 2-5. 分红确认/持有/到账/不重复
def test_dividend_receivable_confirm_hold_settle_hand_calc(temp_db):
    dates = _seed(temp_db, {"510300": [10.0] * 7})
    # 信号日 dates[0] 买入 -> dates[1] 成交；登记日 dates[2]；除息 dates[3]；到账 dates[5]
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[5],
    )
    plan = {dates[0]: [TargetWeight("510300", 1.0)]}
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    by = _by_date(result)
    shares = by[dates[2]].positions["510300"]
    assert shares > 0
    expected = shares * 0.5
    # 除息日前：无应收
    assert by[dates[2]].dividend_receivable == pytest.approx(0.0)
    # 除息日：只确认应收，现金与登记日相同（无当日成交），总额含应收
    assert by[dates[3]].dividend_receivable == pytest.approx(expected, abs=1e-6)
    assert by[dates[3]].cash == pytest.approx(by[dates[2]].cash, abs=1e-6)
    # 除息到到账之间：应收持续挂账，现金不变（价格恒定、无成交）
    assert by[dates[4]].dividend_receivable == pytest.approx(expected, abs=1e-6)
    assert by[dates[4]].cash == pytest.approx(by[dates[3]].cash, abs=1e-6)
    # 到账日：应收清零，现金恰好增加 expected，总资产不因到账重复增加（价格恒定）
    assert by[dates[5]].dividend_receivable == pytest.approx(0.0)
    assert by[dates[5]].cash - by[dates[4]].cash == pytest.approx(expected, abs=1e-6)
    assert by[dates[5]].total_assets == pytest.approx(by[dates[4]].total_assets, abs=1e-6)
    # 种子行情价格恒定为 10（未模拟除息日价格下调），故确认应收当日总资产
    # 恰好增加 expected；真实行情下价格下调与应收增加相抵。
    assert by[dates[3]].total_assets - by[dates[2]].total_assets == pytest.approx(
        expected, abs=1e-6)
    # 结果留痕的确认/到账明细与手算金额一致
    assert len(result.dividend_confirmations) == 1
    assert result.dividend_confirmations[0]["amount"] == pytest.approx(expected, abs=1e-6)
    assert result.dividend_confirmations[0]["confirm_date"] == dates[3]
    assert len(result.dividend_settlements) == 1
    assert result.dividend_settlements[0]["amount"] == pytest.approx(expected, abs=1e-6)
    assert result.dividend_settlements[0]["settled_on"] == dates[5]
    check = _reconcile_result(result)
    assert check["ok"], check["errors"]
    # 期末现金手算：期初 + 交易现金流 + 分红到账
    assert result.daily[-1].cash == pytest.approx(
        100000.0 + _trade_cash_flow(result.trades) + expected, abs=1e-4)


# ================================================================ 6. 除息后卖出仍收分红
def test_dividend_locked_at_record_survives_sale_after_ex(temp_db):
    dates = _seed(temp_db, {"510300": [10.0] * 7})
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[5],
    )
    # dates[0] 信号买入；dates[3](除息日)收盘后信号清仓 -> dates[4] 卖出（到账前）
    plan = {
        dates[0]: [TargetWeight("510300", 1.0)],
        dates[3]: [TargetWeight("510300", 0.0)],
    }
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    by = _by_date(result)
    shares = by[dates[2]].positions["510300"]
    expected = shares * 0.5
    assert by[dates[4]].positions.get("510300", 0) == 0  # 已卖出
    assert by[dates[4]].dividend_receivable == pytest.approx(expected, abs=1e-6)
    assert by[dates[5]].dividend_receivable == pytest.approx(0.0)
    assert by[dates[5]].cash - by[dates[4]].cash == pytest.approx(expected, abs=1e-6)
    check = _reconcile_result(result)
    assert check["ok"], check["errors"]
    assert result.daily[-1].cash == pytest.approx(
        100000.0 + _trade_cash_flow(result.trades) + expected, abs=1e-4)


# ================================================================ 7. 除息日买入不得分红
def test_buy_on_ex_date_gets_no_dividend(temp_db):
    dates = _seed(temp_db, {"510300": [10.0] * 7})
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[5],
    )
    # 信号在登记日 dates[2] -> 成交在除息日 dates[3]；登记日收盘持仓为 0
    plan = {dates[2]: [TargetWeight("510300", 1.0)]}
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    assert result.trades and result.trades[0].trade_date.isoformat() == dates[3]
    assert all(d.dividend_receivable == pytest.approx(0.0) for d in result.daily)
    assert result.dividend_confirmations == []
    assert result.dividend_settlements == []
    check = _reconcile_result(result)
    assert check["ok"], check["errors"]


# ================================================================ 8. 多次分红重叠
def test_multiple_overlapping_dividends_sum_and_settle(temp_db):
    dates = _seed(temp_db, {"510300": [10.0] * 8})
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[6],
    )
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[5], effective_date=dates[5], cash_per_share=0.25,
        record_date=dates[4], pay_date=dates[7],
    )
    plan = {dates[0]: [TargetWeight("510300", 1.0)]}
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    by = _by_date(result)
    shares = by[dates[2]].positions["510300"]
    first, second = shares * 0.5, shares * 0.25
    assert by[dates[3]].dividend_receivable == pytest.approx(first, abs=1e-6)
    # 第二笔除息后两笔应收叠加
    assert by[dates[5]].dividend_receivable == pytest.approx(first + second, abs=1e-6)
    # 第一笔到账后只剩第二笔；现金恰好 +first
    assert by[dates[6]].dividend_receivable == pytest.approx(second, abs=1e-6)
    assert by[dates[6]].cash - by[dates[5]].cash == pytest.approx(first, abs=1e-6)
    assert by[dates[7]].dividend_receivable == pytest.approx(0.0)
    assert by[dates[7]].cash - by[dates[6]].cash == pytest.approx(second, abs=1e-6)
    check = _reconcile_result(result)
    assert check["ok"], check["errors"]


# ================================================================ 9/10. 异常金额与不完整数据阻断
@pytest.mark.parametrize("bad_cps", [0.0, -0.5, None])
def test_invalid_dividend_per_share_blocks_run(temp_db, bad_cps):
    from app.backtest.engine import CorporateActionLoadError
    from app.database.db import get_connection
    dates = _seed(temp_db, {"510300": [10.0] * 6})
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[4],
    )
    # 绕过构造层校验直写异常值，模拟库内已存在的不完整/异常分红数据
    with get_connection(temp_db) as conn:
        conn.execute(
            "UPDATE corporate_actions SET cash_per_share=? "
            "WHERE action_type='cash_distribution'", (bad_cps,))
    plan = {dates[0]: [TargetWeight("510300", 1.0)]}
    with pytest.raises(CorporateActionLoadError):
        _run(temp_db, dates, ["510300"], plan=plan,
             execution_mode="research_sandbox")


def test_zero_and_negative_receivable_portfolio_guards():
    pf = Portfolio(initial_cash=1000.0)
    pf.confirm_dividend_receivable("510300", 0.0, action_id=1,
                                   ex_date=date(2024, 1, 3), pay_date=date(2024, 1, 5))
    assert pf.dividend_receivable == pytest.approx(0.0)
    assert pf.receivables == []
    with pytest.raises(PortfolioError):
        pf.confirm_dividend_receivable("510300", -1.0, action_id=2)


# ================================================================ reconcile 公式单元
def _manual_daily():
    return [
        DailySnapshot(trade_date=date(2024, 1, 2), cash=900.0, market_value=100.0,
                      total_assets=1000.0, nav=1.0, dividend_receivable=0.0,
                      fees_paid_cumulative=0.0),
        DailySnapshot(trade_date=date(2024, 1, 3), cash=900.0, market_value=90.0,
                      total_assets=1020.0, nav=1.02, dividend_receivable=30.0,
                      fees_paid_cumulative=0.0),
        DailySnapshot(trade_date=date(2024, 1, 4), cash=930.0, market_value=90.0,
                      total_assets=1020.0, nav=1.02, dividend_receivable=0.0,
                      fees_paid_cumulative=0.0),
    ]


def test_reconcile_identity_includes_receivable_and_settlement():
    daily = _manual_daily()
    check = reconcile(daily, [], 900.0,
                      dividend_confirmations=[{"amount": 30.0, "confirm_date": "2024-01-03"}],
                      dividend_settlements=[{"amount": 30.0, "settled_on": "2024-01-04"}],
                      corporate_action_cashflows=[])
    assert check["ok"], check["errors"]
    # 缺明细时应收无法对账 -> fail closed，不得判 ok
    check_missing = reconcile(daily, [], 900.0)
    assert check_missing["ok"] is False
    assert any("分红" in e or "应收" in e for e in check_missing["errors"])
    # 篡改到账金额 -> 现金推演失败
    daily2 = _manual_daily()
    check_bad = reconcile(
        daily2, [], 900.0,
        dividend_confirmations=[{"amount": 30.0, "confirm_date": "2024-01-03"}],
        dividend_settlements=[{"amount": 25.0, "settled_on": "2024-01-04"}],
        corporate_action_cashflows=[])
    assert check_bad["ok"] is False
    # 篡改总资产 -> 每日恒等式失败
    daily3 = _manual_daily()
    daily3[1].total_assets = 999.0
    check_bad2 = reconcile(
        daily3, [], 900.0,
        dividend_confirmations=[{"amount": 30.0, "confirm_date": "2024-01-03"}],
        dividend_settlements=[{"amount": 30.0, "settled_on": "2024-01-04"}],
        corporate_action_cashflows=[])
    assert check_bad2["ok"] is False
    assert any("总资产" in e for e in check_bad2["errors"])


def test_reconcile_includes_corporate_cash_compensation_in_cash_evolution():
    daily = _manual_daily()
    daily[1].cash = 950.0
    daily[1].total_assets = 1070.0
    daily[2].cash = 980.0
    daily[2].total_assets = 1070.0
    check = reconcile(
        daily, [], 900.0,
        dividend_confirmations=[{"amount": 30.0, "confirm_date": "2024-01-03"}],
        dividend_settlements=[{"amount": 30.0, "settled_on": "2024-01-04"}],
        corporate_action_cashflows=[
            {"compensation_cash": 50.0, "effective_date": "2024-01-03"}])
    assert check["ok"], check["errors"]


# ================================================================ 12. 验证层对账
def test_validation_metrics_payload_carries_real_reconciliation(temp_db):
    from app.validation.runner import _metrics_payload
    dates = _seed(temp_db, {"510300": [10.0] * 7})
    _insert_action(
        temp_db, code="510300", action_type=ACTION_CASH_DISTRIBUTION,
        ex_date=dates[3], effective_date=dates[3], cash_per_share=0.5,
        record_date=dates[2], pay_date=dates[5],
    )
    plan = {dates[0]: [TargetWeight("510300", 1.0)]}
    result, _engine = _run(temp_db, dates, ["510300"], plan=plan,
                           execution_mode="research_sandbox")
    from app.backtest.metrics import compute_performance
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash)
    payload = _metrics_payload(perf, result)
    assert payload["reconciliation_ok"] is True
    assert payload["reconciliation"]["ok"] is True


def test_decide_conclusion_blocked_by_reconciliation_failure():
    from app.validation.runner import decide_conclusion

    class _Analysis:
        best_sharpe = 1.0
        risk_flags = []

    good_metrics = {"sharpe_ratio": 1.0, "total_return": 0.2, "max_drawdown": -0.05}
    windows = [{"status": "success", "test_metrics": {"total_return": 0.1}}] * 3
    regime = {"labels_available": True,
              "stats": {"bull": {"status": "ok"}, "bear": {"status": "ok"},
                        "range": {"status": "ok"}}}
    conclusion, reasons = decide_conclusion(
        _Analysis(), good_metrics, windows, regime, [], reconciliation_ok=False)
    assert conclusion != "通过"
    assert any("对账" in r for r in reasons)
    # 缺失对账同样不得当作成功
    conclusion2, reasons2 = decide_conclusion(
        _Analysis(), good_metrics, windows, regime, [])
    assert conclusion2 != "通过"
    assert any("对账" in r for r in reasons2)
    conclusion3, _ = decide_conclusion(
        _Analysis(), good_metrics, windows, regime, [], reconciliation_ok=True)
    assert conclusion3 == "通过"


def test_formal_validation_run_reconcile_failure_raises(temp_db, monkeypatch):
    """正式模式下任一内部回测对账失败，_run_backtest 必须阻断而不是继续。"""
    import app.backtest.metrics as metrics_mod
    from app.validation import runner as runner_mod
    from app.validation.config import ValidationConfig

    original = metrics_mod.reconcile

    def fake_reconcile(daily, trades, initial_cash, **kwargs):
        return {"ok": False, "errors": ["模拟对账失败：期末现金不一致"]}

    monkeypatch.setattr(metrics_mod, "reconcile", fake_reconcile)
    dates = _seed(temp_db, {"510300": [10.0] * 5})
    cfg = ValidationConfig(execution_mode="formal").build_backtest_config(dates[0], dates[-1])
    from app.backtest.strategies.buy_and_hold import BuyAndHoldStrategy
    from app.validation.runner import ValidationError
    with gates.gate_provider_override(lambda: {
            "ready_for_backtest": True, "ready_for_formal_ranking": True,
            "benchmark_fully_reproducible": True}):
        _ctx, _tok = runner_mod.audit.bind("vid_gate_924")
        try:
            with runner_mod.audit.audit_scope(runner_mod.audit.ROLE_IN_SAMPLE, "test"):
                try:
                    runner_mod._run_backtest(cfg, BuyAndHoldStrategy(), ["510300"], None,
                                             db_path=temp_db)
                    raised = None
                except Exception as exc:  # noqa: BLE001
                    raised = exc
        finally:
            runner_mod.audit.reset(_tok)
    assert raised is not None
    assert isinstance(raised, (ValidationError, Exception))
    assert "对账" in str(raised)
