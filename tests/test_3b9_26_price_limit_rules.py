"""阶段 3B-9.26：ETF 涨跌幅限制规则可靠性专项测试。

规则来源（官方）：
- 深交所：创业板存量股票及相关基金涨跌幅限制自 2020-08-24 调整为 20%
  （《深圳证券交易所创业板交易特别规定》,2020-08-21 答记者问/新闻发布会）。
- 上交所：科创板竞价交易涨跌幅比例 20%（《科创板股票交易特别规定》，
  科创板 2019-07-22 开市）。
全部临时 SQLite / 人工构造 Quote；撮合用例走真实 Broker/Engine 路径。
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
from app.backtest.config import BacktestConfig, rule_for  # noqa: E402
from app.backtest.execution import Quote, fill_price, limit_blocked, limit_prices  # noqa: E402
from app.backtest.price_limits import (  # noqa: E402
    CHINEXT_20_EFFECTIVE, STAR_20_EFFECTIVE, resolve_price_limit,
)
from app.database.db import get_connection  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "test_backtest_integration_base",
    ROOT / "tests" / "test_backtest_integration.py")
_base = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _base
_spec.loader.exec_module(_base)
_seed_market = _base._seed_market
_FixedStrategy = _base._FixedStrategy


@pytest.fixture(autouse=True)
def _closed_gates_by_default():
    token = gates.set_gate_provider(None)
    try:
        yield
    finally:
        gates.reset_gate_provider(token)


def _quote(day, price, prev=10.0):
    return Quote(trade_date=day, open=price, high=price, low=price,
                 close=price, volume=100000.0, prev_close=prev)


def _chinext_rule():
    return rule_for("159915", "宽基指数ETF", name="创业板ETF易方达",
                    tracking_index="创业板指数(价格)")


# ================================================================ 1/2. 159915 代码历史
def test_chinext_159915_rule_changes_on_2020_08_24():
    before = resolve_price_limit(
        "159915", date(2020, 8, 21), name="创业板ETF易方达",
        tracking_index="创业板指数(价格)", category_known=True)
    assert before.pct == pytest.approx(0.10)
    assert before.board == "chinext"
    assert before.status == "known"
    on = resolve_price_limit(
        "159915", CHINEXT_20_EFFECTIVE, name="创业板ETF易方达",
        tracking_index="创业板指数(价格)", category_known=True)
    assert on.pct == pytest.approx(0.20)
    assert on.effective_from == CHINEXT_20_EFFECTIVE
    assert "深圳证券交易所" in on.source
    # 同一 rule 对象的历史/当前规则互不覆盖
    rule = _chinext_rule()
    assert rule.price_limit_pct_on(date(2020, 8, 21)) == pytest.approx(0.10)
    assert rule.price_limit_pct_on(date(2024, 1, 2)) == pytest.approx(0.20)
    assert rule.board == "chinext"


def test_star_588_rule_from_board_effective_date():
    before = resolve_price_limit("588000", date(2019, 7, 21),
                                 name="科创50ETF华夏", category_known=True)
    assert before.status == "unknown"
    assert before.pct is None
    on = resolve_price_limit("588000", STAR_20_EFFECTIVE,
                             name="科创50ETF华夏", category_known=True)
    assert on.pct == pytest.approx(0.20)
    assert on.board == "star"
    assert "上海证券交易所" in on.source


# ================================================================ 2-5. 边界与撮合
@pytest.mark.parametrize("day,price,blocked", [
    (date(2020, 8, 21), 11.0, "limit_up_blocked"),   # 生效前 10%: 11.0=涨停
    (date(2020, 8, 21), 9.0, None),                   # 生效前跌停价边界外侧(买入@9.0买方不受跌停影响)
    (date(2020, 8, 24), 12.0, "limit_up_blocked"),   # 生效后 20%: 12.0=涨停
    (date(2020, 8, 24), 11.5, None),                  # +15% 在 20% 内可买
])
def test_chinext_buy_limit_boundaries_by_date(day, price, blocked):
    rule = _chinext_rule()
    assert limit_blocked(_quote(day, price), rule, "buy", price) == blocked


def test_chinext_sell_limit_boundaries_by_date():
    rule = _chinext_rule()
    # 生效前跌停 9.0: 卖出价 9.0 阻断，8.5(异常低于跌停)->钳制后仍阻断
    assert limit_blocked(_quote(date(2020, 8, 21), 9.0), rule, "sell", 9.0) \
        == "limit_down_blocked"
    # 生效后跌停 8.0: 8.5 可卖，8.0 阻断
    assert limit_blocked(_quote(date(2020, 8, 24), 8.5), rule, "sell", 8.5) is None
    assert limit_blocked(_quote(date(2020, 8, 24), 8.0), rule, "sell", 8.0) \
        == "limit_down_blocked"
    up, down = limit_prices(_quote(date(2020, 8, 24), 10.0), rule)
    assert up == pytest.approx(12.0) and down == pytest.approx(8.0)


def test_beyond_limit_prices_blocked_via_fill_price():
    rule = _chinext_rule()
    cfg = BacktestConfig(start_date="2020-08-24", end_date="2020-08-24",
                         execution_mode="research_sandbox")
    # 超过涨停的异常开盘 12.5: 钳制到 12.0 后买入仍阻断
    _price, reason = fill_price(_quote(date(2020, 8, 24), 12.5), "buy", rule, cfg)
    assert reason == "limit_up_blocked"
    _price, reason = fill_price(_quote(date(2020, 8, 24), 7.5), "sell", rule, cfg)
    assert reason == "limit_down_blocked"
    # 正常日价格可成交
    _price, reason = fill_price(_quote(date(2020, 8, 24), 11.5), "buy", rule, cfg)
    assert reason is None


# ================================================================ 6. 普通 ETF 回归
def test_main_board_etf_keeps_10pct_at_all_dates():
    rule = rule_for("510300", "宽基指数ETF", name="沪深300ETF华泰柏瑞")
    for day in (date(2019, 1, 2), date(2020, 8, 21), date(2024, 1, 2)):
        assert rule.price_limit_pct_on(day) == pytest.approx(0.10)
    assert limit_blocked(_quote(date(2024, 1, 2), 11.0), rule, "buy", 11.0) \
        == "limit_up_blocked"
    assert limit_blocked(_quote(date(2024, 1, 2), 10.5), rule, "buy", 10.5) is None


# ================================================================ 7/8. 未知降级
def test_unknown_security_does_not_default_to_10pct():
    decision = resolve_price_limit("999999", date(2024, 1, 2))
    assert decision.status == "unknown"
    assert decision.pct is None
    # 仅代码前缀相同但无可验证元数据时也不得猜板块
    bare = resolve_price_limit("159915", date(2024, 1, 2))
    assert bare.status == "unknown" and bare.pct is None
    rule = rule_for("999999", "不存在类别XYZ")
    assert rule.price_limit_pct_on(date(2024, 1, 2)) is None
    assert rule.price_limit_status == "unknown"


def test_unknown_rule_blocks_matching_instead_of_assuming():
    rule = rule_for("999999", "不存在类别XYZ")
    reason = limit_blocked(_quote(date(2024, 1, 2), 10.0), rule, "buy", 10.0)
    assert reason == "price_limit_unknown"
    cfg = BacktestConfig(start_date="2024-01-02", end_date="2024-01-02",
                         execution_mode="research_sandbox")
    _price, reason2 = fill_price(_quote(date(2024, 1, 2), 10.0), "buy", rule, cfg)
    assert reason2 == "price_limit_unknown"


def test_missing_effective_date_metadata_degrades_to_unknown():
    # 无证券名/跟踪指数且类别未知 -> 不猜板块、不限定日期也能确定地降级
    decision = resolve_price_limit("159915", date(2020, 8, 24),
                                   category_known=False)
    assert decision.status == "unknown"
    assert decision.pct is None
    assert decision.reason


def test_explicit_override_wins_with_known_status():
    rule = rule_for("159915", "宽基指数ETF",
                    overrides={"159915": {"price_limit_pct": 0.30}},
                    name="创业板ETF易方达")
    assert rule.price_limit_pct_on(date(2020, 8, 21)) == pytest.approx(0.30)
    assert rule.price_limit_pct_on(date(2024, 1, 2)) == pytest.approx(0.30)


# ================================================================ 3B-9.26.1 override 作用域回归
def test_partial_override_does_not_lock_price_limit():
    """只覆盖非涨跌幅字段时不得把类别默认 10% 误当显式涨跌幅 override。"""
    rule = rule_for("159915", "宽基指数ETF",
                    overrides={"159915": {"settlement_days": 0}},
                    name="创业板ETF易方达", tracking_index="创业板指数(价格)")
    assert rule.settlement_days == 0
    assert rule.price_limit_override_pct is None
    assert rule.price_limit_pct_on(date(2020, 8, 21)) == pytest.approx(0.10)
    assert rule.price_limit_pct_on(date(2020, 8, 24)) == pytest.approx(0.20)
    assert rule.price_limit_pct_on(date(2024, 1, 2)) == pytest.approx(0.20)
    # 显式涨跌幅 override 仍全日期生效
    explicit = rule_for("159915", "宽基指数ETF",
                        overrides={"159915": {"price_limit_pct": 0.30}},
                        name="创业板ETF易方达")
    assert explicit.price_limit_override_pct == pytest.approx(0.30)
    assert explicit.price_limit_pct_on(date(2020, 8, 21)) == pytest.approx(0.30)
    assert explicit.price_limit_pct_on(date(2024, 1, 2)) == pytest.approx(0.30)
    # 显式 None 不得当作有效覆盖或触发报错，继续走日期感知解析
    none_rule = rule_for("159915", "宽基指数ETF",
                         overrides={"159915": {"price_limit_pct": None}},
                         name="创业板ETF易方达")
    assert none_rule.price_limit_override_pct is None
    assert none_rule.price_limit_pct_on(date(2024, 1, 2)) == pytest.approx(0.20)


# ================================================================ 9. 引擎按日期使用规则
def _seeded_chinext(temp_db, prices, start):
    dates = _seed_market(temp_db, {"159915": prices}, start=start)
    with get_connection(temp_db) as conn:
        conn.execute(
            "UPDATE etf_pool SET name='创业板ETF易方达', "
            "tracking_index='创业板指数(价格)' WHERE code='159915'")
    return dates


def test_engine_uses_20pct_from_effective_date(temp_db):
    from app.backtest.engine import BacktestEngine
    from app.backtest.strategies.base import TargetWeight
    # 2020-08-20(四) 收10, 08-21(五) 收10, 08-24(一) 开11.5(+15%), 08-25 收11.5
    dates = _seeded_chinext(temp_db, [10.0, 10.0, 11.5, 11.5], start="2020-08-20")
    assert dates[2] == "2020-08-24"
    plan = {dates[1]: [TargetWeight("159915", 1.0)]}  # 08-21 信号 -> 08-24 成交
    cfg = BacktestConfig(start_date=dates[0], end_date=dates[-1], initial_cash=100000,
                         execution_mode="research_sandbox")
    result = BacktestEngine(cfg, _FixedStrategy(plan), db_path=temp_db).run(
        ["159915"], indicator_version=None)
    fills = [t for t in result.trades if t.trade_date.isoformat() == "2020-08-24"]
    assert fills, result.orders
    assert fills[0].quantity > 0


def test_engine_uses_10pct_before_effective_date(temp_db):
    from app.backtest.engine import BacktestEngine
    from app.backtest.strategies.base import TargetWeight
    # 2020-08-19(三)10, 08-20(四)10, 08-21(五)开11.5(超10%上限11.0), 08-24收11.5, 08-25收11.5
    dates = _seeded_chinext(temp_db, [10.0, 10.0, 11.5, 11.5, 11.5],
                             start="2020-08-19")
    assert dates[2] == "2020-08-21"
    plan = {dates[1]: [TargetWeight("159915", 1.0)]}  # 08-20 信号 -> 08-21 尝试成交
    cfg = BacktestConfig(start_date=dates[0], end_date=dates[-1], initial_cash=100000,
                         execution_mode="research_sandbox")
    result = BacktestEngine(cfg, _FixedStrategy(plan), db_path=temp_db).run(
        ["159915"], indicator_version=None)
    on_0821 = [t for t in result.trades if t.trade_date.isoformat() == "2020-08-21"]
    assert on_0821 == []  # 10% 规则下 11.5 超涨停上限，买入阻断/延期
    reasons = " ".join(o.reason or "" for o in result.orders)
    assert "limit_up" in reasons
