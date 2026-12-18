"""阶段 3B-9.23：回测运行时门禁强制执行与历史标签安全专项测试。

全部使用 tmp_path 临时 SQLite / monkeypatch 门禁 provider，不写正式数据库。
默认门禁必须是关闭（fail closed）；打开门禁只通过显式 provider 注入模拟，
用于验证“门禁真的打开时”的路径。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
from app.backtest.config import BacktestConfig  # noqa: E402
from app.backtest.engine import BacktestEngine  # noqa: E402
from app.backtest.metrics import compute_performance  # noqa: E402
from app.backtest.storage import save_result  # noqa: E402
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
def _default_closed_gates():
    token = gates.set_gate_provider(None)
    try:
        yield
    finally:
        gates.reset_gate_provider(token)


OPEN_ALL = {
    "ready_for_backtest": True,
    "ready_for_formal_ranking": True,
    "benchmark_fully_reproducible": True,
}


def _config(start, end, mode):
    return BacktestConfig(start_date=start, end_date=end, initial_cash=100000,
                          execution_mode=mode)


def _seeded_engine_run(temp_db, mode, provider=...):
    dates = _seed_market(temp_db, {"510300": [10.0, 11.0, 12.0, 13.0]})
    from app.backtest.strategies.base import TargetWeight
    strategy = _FixedStrategy({dates[0]: [TargetWeight("510300", 1.0)]})
    if provider is ...:
        return BacktestEngine(_config(dates[0], dates[-1], mode), strategy,
                              db_path=temp_db).run(["510300"], indicator_version=None)
    with gates.gate_provider_override(provider):
        return BacktestEngine(_config(dates[0], dates[-1], mode), strategy,
                              db_path=temp_db).run(["510300"], indicator_version=None)


# ================================================================ 1/3/4/9. 门禁读取与组合
def test_default_gate_state_is_closed_and_single_source():
    state = gates.get_gate_state()
    assert state["ready_for_backtest"] is False
    assert state["ready_for_formal_ranking"] is False
    assert state["benchmark_fully_reproducible"] is False
    assert state["status"] == "ok"
    assert state["source"] == "static_closed"
    # 既有报告入口必须与唯一事实来源一致，不得各自硬编码矛盾状态
    from app.fund.benchmark_engine.service import overall_gate
    from app.fund.benchmark_engine.integration import gate_state
    assert overall_gate()["ready_for_backtest"] is False
    assert gate_state()["ready_for_formal_ranking"] is False
    with pytest.raises(gates.GateBlockedError) as exc:
        gates.require_gate("ready_for_backtest", purpose="测试正式回测")
    assert exc.value.blocked_gates == ["ready_for_backtest"]
    assert exc.value.gate_state["ready_for_backtest"] is False


@pytest.mark.parametrize("provider", [
    lambda: (_ for _ in ()).throw(RuntimeError("gate backend down")),
    lambda: {"ready_for_backtest": True},  # 缺字段 -> unknown
    lambda: {"ready_for_backtest": 1, "ready_for_formal_ranking": True,
             "benchmark_fully_reproducible": True},  # 非 bool 1 不是 True
    lambda: None,
    lambda: "open",
])
def test_unknown_or_failing_gate_read_fails_closed(provider):
    with gates.gate_provider_override(provider):
        state = gates.get_gate_state()
        assert state["status"] == "unknown"
        assert state["ready_for_backtest"] is False
        assert state["ready_for_formal_ranking"] is False
        with pytest.raises(gates.GateBlockedError) as exc:
            gates.require_gate("ready_for_backtest", purpose="正式回测")
        assert exc.value.gate_state["status"] == "unknown"


def test_gate_combinations_produce_correct_block_reasons():
    only_backtest = {**OPEN_ALL, "ready_for_formal_ranking": False,
                     "benchmark_fully_reproducible": False}
    with gates.gate_provider_override(lambda: dict(only_backtest)):
        state = gates.require_gate("ready_for_backtest", purpose="正式回测")
        assert state["ready_for_backtest"] is True
        with pytest.raises(gates.GateBlockedError) as exc:
            gates.require_gate("ready_for_formal_ranking", purpose="正式排名")
        assert exc.value.blocked_gates == ["ready_for_formal_ranking"]
        with pytest.raises(gates.GateBlockedError) as exc2:
            gates.require_gates(["ready_for_backtest", "benchmark_fully_reproducible"],
                                purpose="正式可复现估值")
        assert exc2.value.blocked_gates == ["benchmark_fully_reproducible"]


# ================================================================ 1/2. 引擎正式阻断 / 沙盒运行
def test_formal_backtest_engine_blocked_when_gates_closed(temp_db):
    dates = _seed_market(temp_db, {"510300": [10.0, 11.0, 12.0, 13.0]})
    from app.backtest.strategies.base import TargetWeight
    strategy = _FixedStrategy({dates[0]: TargetWeight("510300", 1.0)})
    with pytest.raises(gates.GateBlockedError) as exc:
        BacktestEngine(_config(dates[0], dates[-1], "formal"), strategy,
                       db_path=temp_db)
    assert "ready_for_backtest" in str(exc.value)
    assert exc.value.gate_state["ready_for_backtest"] is False


def test_research_sandbox_runs_and_is_explicitly_non_formal(temp_db):
    result = _seeded_engine_run(temp_db, "research_sandbox")
    assert result.trades
    assert result.execution_mode == "research_sandbox"
    assert result.formal_valuation is False
    assert result.effective_formal_valuation is False
    assert result.gate_state["ready_for_backtest"] is False
    meta = result.as_meta()
    assert meta["execution_mode"] == "research_sandbox"
    assert meta["effective_formal_valuation"] is False
    assert meta["gate_state"]["ready_for_backtest"] is False


def test_formal_engine_runs_only_when_backtest_gate_open(temp_db):
    result = _seeded_engine_run(
        temp_db, "formal",
        provider=lambda: {**OPEN_ALL, "ready_for_formal_ranking": False})
    assert result.execution_mode == "formal"
    assert result.formal_valuation is True
    assert result.effective_formal_valuation is True
    assert result.gate_state["ready_for_formal_ranking"] is False


def test_gate_read_failure_blocks_formal_but_sandbox_still_runs(temp_db):
    def boom():
        raise RuntimeError("gate source unavailable")
    dates = _seed_market(temp_db, {"510300": [10.0, 11.0, 12.0, 13.0]})
    from app.backtest.strategies.base import TargetWeight
    strategy = _FixedStrategy({dates[0]: [TargetWeight("510300", 1.0)]})
    with gates.gate_provider_override(boom):
        with pytest.raises(gates.GateBlockedError):
            BacktestEngine(_config(dates[0], dates[-1], "formal"), strategy,
                           db_path=temp_db)
        result = BacktestEngine(
            _config(dates[0], dates[-1], "research_sandbox"), strategy,
            db_path=temp_db).run(["510300"], indicator_version=None)
    assert result.effective_formal_valuation is False
    assert result.gate_state["status"] == "unknown"


# ================================================================ 5/7/8. 历史标签/API/报告
def test_api_historical_formal_true_is_not_currently_formal(temp_db, monkeypatch):
    # 先在门禁打开时生成并保存一条正式口径历史记录（临时库）。
    result = _seeded_engine_run(temp_db, "formal", provider=lambda: dict(OPEN_ALL))
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash, annualization=252,
                               risk_free_rate=0.0)
    saved = save_result(result, perf, db_path=temp_db)
    assert saved["formal_valuation"] is True
    with get_connection(temp_db) as conn:
        raw_before = conn.execute(
            "SELECT summary_json FROM backtest_runs WHERE run_id=?",
            (result.run_id,)).fetchone()[0]
    # 关闭门禁（默认）后通过 API 读取：历史字段保留，但当前正式有效必须降级。
    from app.backtest.api import get_run, list_runs
    payload = get_run(result.run_id, db_path=temp_db)
    assert payload["formal_valuation"] is True  # 历史会计估计标签原样保留在兼容字段
    assert payload["historical_formal_valuation"] is True
    assert payload["effective_formal_valuation"] is False
    assert payload["current_formal_valid"] is False
    assert payload["formal_status"] != "current_formal_valid"
    assert "ready_for_backtest" in payload["formal_block_reasons"]
    assert payload["current_gates"]["ready_for_backtest"] is False
    listed = [x for x in list_runs(20, db_path=temp_db) if x["run_id"] == result.run_id]
    assert listed and listed[0]["current_formal_valid"] is False
    # 历史记录不被删除/伪造：数据库 summary 与保存时完全一致
    with get_connection(temp_db) as conn:
        raw_after = conn.execute(
            "SELECT summary_json FROM backtest_runs WHERE run_id=?",
            (result.run_id,)).fetchone()[0]
    assert raw_after == raw_before


def test_backtest_report_distinguishes_research_sandbox(temp_db):
    from app.backtest.report import render_report
    result = _seeded_engine_run(temp_db, "research_sandbox")
    perf = compute_performance(result.daily, result.trades, result.orders,
                               result.initial_cash, annualization=252,
                               risk_free_rate=0.0)
    text = render_report(result, perf)
    assert "研究沙盒" in text
    assert "非正式估值" in text or "当前门禁未开放正式回测" in text
    assert "ready_for_backtest" in text


# ================================================================ 6. 验证入口
def test_run_validation_formal_blocked_by_closed_gates(temp_db):
    from app.validation.config import ValidationConfig
    from app.validation.runner import run_validation
    from app.validation.storage import init_validation_schema
    init_validation_schema(temp_db)
    with pytest.raises(gates.GateBlockedError):
        run_validation(ValidationConfig(execution_mode="formal"), db_path=temp_db)
    with get_connection(temp_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM validation_runs").fetchone()[0] == 0


def test_run_validation_sandbox_downgrades_formal_conclusion(temp_db, monkeypatch):
    from app.validation.config import ValidationConfig
    from app.validation import runner as runner_mod
    fake = SimpleNamespace(
        validation_id="vid_sandbox", status="ok", conclusion="通过",
        conclusion_reasons=["证据支持"], codes=["510300"],
        split={"is_days": 1, "oos_days": 1}, excluded=[],
        is_metrics={}, oos_metrics={}, grid={}, windows=[],
        regime={"labels_available": False}, benchmarks=[], stress=[],
        notes=[], data_fingerprint={},
    )

    def fake_unlocked(config=None, **kwargs):
        return fake

    monkeypatch.setattr(runner_mod, "_run_validation_unlocked", fake_unlocked)
    result = runner_mod.run_validation(
        ValidationConfig(execution_mode="research_sandbox"),
        db_path=temp_db, lock_dir=temp_db.parent)
    assert result.status == "ok"
    assert result.execution_mode == "research_sandbox"
    assert result.formal_valid is False
    assert result.gate_state["ready_for_backtest"] is False
    assert result.conclusion.startswith("研究结果")
    assert result.conclusion != "通过"
    assert any("门禁" in n for n in result.notes)


def test_validation_report_distinguishes_research_result():
    from app.validation.config import ValidationConfig
    from app.validation.report import render_validation_report
    from app.validation.runner import ValidationResult
    result = ValidationResult(
        validation_id="vid_report", config=ValidationConfig(execution_mode="research_sandbox"),
        codes=["510300"], excluded=[],
        split={"is_start": "2024-01-01", "is_end": "2024-06-30",
               "oos_start": "2024-07-01", "oos_end": "2024-12-31",
               "is_days": 120, "oos_days": 120, "overlap": False},
        is_metrics={}, oos_metrics={}, grid={"best_param": 20}, windows=[],
        regime={"labels_available": False, "error": "不可用"}, benchmarks=[],
        stress=[], conclusion="通过", conclusion_reasons=["证据支持"],
        execution_mode="research_sandbox", formal_valid=False,
        gate_state=gates.get_gate_state(),
    )
    text = render_validation_report(result)
    assert "研究结果" in text
    assert "**通过**" not in text
    assert "正式门禁" in text or "ready_for_backtest" in text


# ================================================================ 重放入口
def _insert_replay_backtest(temp_db):
    from tests.test_replay_3a3_2_3_1 import _seed_replayable_backtest
    _seed_replayable_backtest(temp_db)
    return "bt_runnable"


def test_replay_formal_blocked_when_gates_closed(temp_db):
    proc = _insert_replay_backtest(temp_db)
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(proc, db_path=temp_db)
    assert outcome.status == "failed"
    assert "ready_for_backtest" in (outcome.reason or "")
    with get_connection(temp_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM backtest_runs").fetchone()[0] == 1


def test_replay_sandbox_runs_without_formal_success_stamp(temp_db):
    proc = _insert_replay_backtest(temp_db)
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(proc, db_path=temp_db,
                              execution_mode="research_sandbox")
    assert outcome.status == "research_success"
    assert outcome.extra["execution_mode"] == "research_sandbox"
    assert outcome.extra["effective_formal_valuation"] is False
    with get_connection(temp_db) as conn:
        row = conn.execute(
            "SELECT summary_json FROM backtest_runs WHERE run_id=?",
            (outcome.replay_id,)).fetchone()
    assert row is not None
    summary = json.loads(row[0])
    assert summary["formal_valuation"] is False
    assert summary["gate_assessment"]["current_formal_valid"] is False


# ================================================================ 脚本入口
def test_run_backtest_script_formal_blocked_before_init_db(monkeypatch, capsys):
    import scripts.run_backtest as script

    def forbidden_init():
        raise AssertionError("formal gate blocked must happen before init_db")

    monkeypatch.setattr(script, "init_db", forbidden_init)
    monkeypatch.setattr(sys, "argv", [
        "run_backtest.py", "--execution-mode", "formal",
        "--start", "2024-01-01", "--end", "2024-02-01", "--codes", "510300"])
    code = script.main()
    out = capsys.readouterr().out
    assert code != 0
    assert "ready_for_backtest" in out


def test_run_validation_script_formal_blocked_before_init_db(monkeypatch, capsys):
    import scripts.run_validation as script

    def forbidden_init():
        raise AssertionError("formal gate blocked must happen before init_db")

    monkeypatch.setattr(script, "init_db", forbidden_init)
    monkeypatch.setattr(sys, "argv", [
        "run_validation.py", "--execution-mode", "formal"])
    code = script.main()
    out = capsys.readouterr().out
    assert code != 0
    assert "ready_for_backtest" in out


def test_finalize_replay_script_blocked_when_gates_closed(monkeypatch, capsys, tmp_path):
    import scripts.finalize_replay_records as script

    def forbidden_conn(*args, **kwargs):
        raise AssertionError("gate must block before database writes")

    monkeypatch.setattr(script, "get_connection", forbidden_conn)
    monkeypatch.setattr(sys, "argv", [
        "finalize_replay_records.py", "--json", str(tmp_path / "missing.json")])
    code = script.main()
    out = capsys.readouterr().out
    assert code != 0
    assert "ready_for_backtest" in out


# ================================================================ 唯一事实来源/可追溯
def test_gate_state_traceable_snapshot_changes_with_provider():
    closed = gates.get_gate_state()
    assert closed["source"] == "static_closed"
    assert closed["gate_version"]
    with gates.gate_provider_override(lambda: dict(OPEN_ALL)):
        opened = gates.get_gate_state()
    assert opened["ready_for_backtest"] is True
    assert opened != closed
    assert opened["source"] == "injected_provider"
    # 恢复后回到默认关闭状态
    assert gates.get_gate_state()["ready_for_backtest"] is False


def test_overall_gate_and_gate_state_delegate_to_single_source():
    from app.fund.benchmark_engine.integration import gate_state
    from app.fund.benchmark_engine.service import overall_gate
    with gates.gate_provider_override(lambda: {**OPEN_ALL,
                                               "ready_for_formal_ranking": False}):
        assert overall_gate()["ready_for_backtest"] is True
        assert overall_gate()["ready_for_formal_ranking"] is False
        assert gate_state()["ready_for_backtest"] is True
        assert gate_state()["benchmark_fully_reproducible"] is True
