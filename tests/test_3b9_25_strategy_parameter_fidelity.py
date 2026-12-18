"""阶段 3B-9.25：策略参数指纹、持久化与忠实重放专项测试。

全部临时 SQLite + 人工行情，走真实引擎运行、save_result 落库、API/manifest
读取与 replay_backtest 重放链路。
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
from app.backtest.config import BacktestConfig, CostConfig  # noqa: E402
from app.backtest.engine import BacktestEngine  # noqa: E402
from app.backtest.metrics import compute_performance  # noqa: E402
from app.backtest.storage import save_result  # noqa: E402
from app.backtest.strategies.buy_and_hold import BuyAndHoldStrategy  # noqa: E402
from app.backtest.strategies.ma_trend import MovingAverageTrendStrategy  # noqa: E402
from app.database.db import get_connection  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "test_backtest_integration_base",
    ROOT / "tests" / "test_backtest_integration.py")
_base = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _base
_spec.loader.exec_module(_base)
_seed_market = _base._seed_market


@pytest.fixture(autouse=True)
def _closed_gates_by_default():
    token = gates.set_gate_provider(None)
    try:
        yield
    finally:
        gates.reset_gate_provider(token)


def _run_engine(temp_db, dates, strategy, *, codes=("510300",), costs=None):
    cfg = BacktestConfig(start_date=dates[0], end_date=dates[-1],
                         initial_cash=100000,
                         execution_mode="research_sandbox",
                         costs=costs or CostConfig())
    return BacktestEngine(cfg, strategy, db_path=temp_db).run(
        list(codes), indicator_version=None)


# ================================================================ 1-5. 参数进入 input_hash
def test_ma_window_changes_input_hash(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6})
    r20 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20))
    r60 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=60))
    assert r20.input_hash != r60.input_hash
    assert r20.strategy_params_snapshot["params"]["ma_window"] == 20
    assert r60.strategy_params_snapshot["params"]["ma_window"] == 60
    assert r20.strategy_params_snapshot["proof_status"] == "proven"


def test_same_params_repeat_run_hash_stable(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6})
    r1 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20))
    r2 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20))
    assert r1.input_hash == r2.input_hash
    assert r1.strategy_params_hash == r2.strategy_params_hash


def test_weights_change_input_hash_and_key_order_stable(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6, "510500": [20.0] * 6})
    a = _run_engine(temp_db, dates,
                    BuyAndHoldStrategy(weights={"510300": 0.75, "510500": 0.25}),
                    codes=("510300", "510500"))
    b = _run_engine(temp_db, dates,
                    BuyAndHoldStrategy(weights={"510500": 0.25, "510300": 0.75}),
                    codes=("510300", "510500"))
    c = _run_engine(temp_db, dates,
                    BuyAndHoldStrategy(weights={"510300": 0.5, "510500": 0.5}),
                    codes=("510300", "510500"))
    assert a.input_hash == b.input_hash  # 键顺序不影响
    assert a.strategy_params_hash == b.strategy_params_hash
    assert a.input_hash != c.input_hash
    assert a.strategy_params_snapshot["params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}


def test_cost_change_changes_input_hash(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6})
    r1 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20))
    r2 = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20),
                     costs=CostConfig(commission_rate=0.001))
    assert r1.input_hash != r2.input_hash


# ================================================================ 6/7/14. 持久化与读取
def test_strategy_params_persisted_and_read_back(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6, "510500": [20.0] * 6})
    result = _run_engine(
        temp_db, dates,
        BuyAndHoldStrategy(weights={"510300": 0.75, "510500": 0.25}),
        codes=("510300", "510500"))
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash)
    save_result(result, perf, db_path=temp_db)
    with get_connection(temp_db) as conn:
        row = conn.execute(
            "SELECT config_json, summary_json, input_hash FROM backtest_runs "
            "WHERE run_id=?", (result.run_id,)).fetchone()
    config_json, summary_json, stored_hash = json.loads(row[0]), json.loads(row[1]), row[2]
    snap_cfg = config_json["strategy_params_snapshot"]
    snap_sum = summary_json["strategy_params_snapshot"]
    assert snap_cfg == snap_sum == result.strategy_params_snapshot
    assert config_json["strategy_params_hash"] == result.strategy_params_hash
    assert summary_json["strategy_params_hash"] == result.strategy_params_hash
    assert snap_cfg["schema_version"]
    assert stored_hash == result.input_hash
    # API 读取与实际参数一致
    from app.backtest.api import get_run
    payload = get_run(result.run_id, db_path=temp_db)
    assert payload["strategy_params_snapshot"] == result.strategy_params_snapshot
    assert payload["strategy_params_snapshot"]["params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}
    # manifest 读取完整快照且参数可证明
    from app.replay.manifest import backtest_manifest
    item = next(i for i in backtest_manifest(db_path=temp_db)
                if i["source_id"] == result.run_id)
    assert item["strategy_params_snapshot"]["params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}
    assert item["params_proof"]["strategy_params"] == "snapshot_verified"


# ================================================================ 8. replay 用原始参数
def test_replay_uses_original_weights_not_defaults(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6, "510500": [20.0] * 6})
    result = _run_engine(
        temp_db, dates,
        BuyAndHoldStrategy(weights={"510300": 0.75, "510500": 0.25}),
        codes=("510300", "510500"))
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash)
    save_result(result, perf, db_path=temp_db)
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "research_success", outcome.reason
    assert outcome.extra["params_consistent"] is True
    assert outcome.extra["original_strategy_params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}
    assert outcome.extra["replay_strategy_params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}
    with get_connection(temp_db) as conn:
        summary = json.loads(conn.execute(
            "SELECT summary_json FROM backtest_runs WHERE run_id=?",
            (outcome.replay_id,)).fetchone()[0])
    assert summary["strategy_params_snapshot"]["params"]["weights"] == {
        "510300": 0.75, "510500": 0.25}


# ================================================================ 9/10/11/12. 拒绝与历史原状
def test_historical_missing_weights_refused_and_row_unchanged(temp_db):
    from tests.test_replay_3a3_2_3_1 import _insert_backtest
    _insert_backtest(temp_db, "bt_legacy_noweights", strategy="buy_and_hold")
    # 模拟历史记录：config 中从未保存实际权重（删除刚插入夹具的显式权重键）
    with get_connection(temp_db) as conn:
        raw = conn.execute(
            "SELECT config_json FROM backtest_runs WHERE run_id='bt_legacy_noweights'"
        ).fetchone()[0]
        cfg = json.loads(raw)
        (cfg.get("strategy_params") or {}).pop("weights", None)
        conn.execute(
            "UPDATE backtest_runs SET config_json=? WHERE run_id='bt_legacy_noweights'",
            (json.dumps(cfg),))
    with get_connection(temp_db) as conn:
        before = conn.execute(
            "SELECT * FROM backtest_runs WHERE run_id='bt_legacy_noweights'"
        ).fetchone()
    from app.replay.manifest import backtest_manifest
    item = next(i for i in backtest_manifest(db_path=temp_db)
                if i["source_id"] == "bt_legacy_noweights")
    assert "strategy_param:weights" in item["missing_params"]
    assert item["classification"] == "non_replayable"
    assert item["replayable"] is False
    from app.replay.runner import replay_backtest
    outcome = replay_backtest("bt_legacy_noweights", db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "failed"
    with get_connection(temp_db) as conn:
        after = conn.execute(
            "SELECT * FROM backtest_runs WHERE run_id='bt_legacy_noweights'"
        ).fetchone()
        count = conn.execute("SELECT COUNT(*) FROM backtest_runs").fetchone()[0]
    assert tuple(after) == tuple(before)  # 原行逐字不变，未补造参数
    assert count == 1  # 没有生成重放记录


def _save_ma_run(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0] * 6})
    result = _run_engine(temp_db, dates, MovingAverageTrendStrategy(ma_window=20))
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash)
    save_result(result, perf, db_path=temp_db)
    return result


def _tamper_snapshot(temp_db, run_id, mutate):
    with get_connection(temp_db) as conn:
        raw = conn.execute(
            "SELECT config_json, summary_json FROM backtest_runs WHERE run_id=?",
            (run_id,)).fetchone()
    config_json, summary_json = json.loads(raw[0]), json.loads(raw[1])
    mutate(config_json, summary_json)
    with get_connection(temp_db) as conn:
        conn.execute(
            "UPDATE backtest_runs SET config_json=?, summary_json=? WHERE run_id=?",
            (json.dumps(config_json), json.dumps(summary_json), run_id))


def test_replay_refused_on_params_hash_mismatch(temp_db):
    result = _save_ma_run(temp_db)

    def mutate(cfg, summ):
        cfg["strategy_params_snapshot"]["params"]["ma_window"] = 60
        summ["strategy_params_snapshot"]["params"]["ma_window"] = 60

    _tamper_snapshot(temp_db, result.run_id, mutate)
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "failed"
    assert "参数哈希" in (outcome.reason or "") or "参数" in (outcome.reason or "")


def test_replay_refused_on_unknown_schema_version(temp_db):
    from app.backtest.strategy_params import strategy_params_hash
    result = _save_ma_run(temp_db)

    def mutate(cfg, summ):
        for doc in (cfg, summ):
            snap = doc["strategy_params_snapshot"]
            snap["schema_version"] = "strategy-params-v999"
            doc["strategy_params_hash"] = strategy_params_hash(snap)

    _tamper_snapshot(temp_db, result.run_id, mutate)
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "failed"
    assert "schema" in (outcome.reason or "").lower()


# ================================================================ 13. validation 网格指纹
def test_validation_grid_ma_windows_have_distinct_fingerprints(temp_db):
    from app.validation.runner import _run_backtest
    from app.validation.config import ValidationConfig
    dates = _seed_market(temp_db, {"510300": [10.0] * 10})
    cfg_base = ValidationConfig(execution_mode="research_sandbox")
    hashes = {}
    for window in (5, 20, 60):
        cfg = cfg_base.build_backtest_config(dates[0], dates[-1])
        result, _perf, payload = _run_backtest(
            cfg, MovingAverageTrendStrategy(ma_window=window),
            ["510300"], None, db_path=temp_db)
        hashes[window] = result.input_hash
        assert result.strategy_params_snapshot["params"]["ma_window"] == window
        assert payload["reconciliation_ok"] is True
    assert len(set(hashes.values())) == 3, hashes
