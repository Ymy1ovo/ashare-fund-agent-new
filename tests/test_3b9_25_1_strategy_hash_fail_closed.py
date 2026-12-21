"""阶段 3B-9.25.1：快照存在但参数哈希缺失时必须拒绝（fail closed）。

全部临时 SQLite；通过篡改临时库中 config_json/summary_json 的哈希字段构造缺失。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
from app.backtest.strategy_params import (  # noqa: E402
    strategy_parameter_snapshot, strategy_params_hash, verify_strategy_snapshot,
)
from app.backtest.strategies.ma_trend import MovingAverageTrendStrategy  # noqa: E402
from app.database.db import get_connection  # noqa: E402
from tests.test_3b9_25_strategy_parameter_fidelity import (  # noqa: E402
    _save_ma_run, _tamper_snapshot,
)


@pytest.fixture(autouse=True)
def _closed_gates_by_default():
    token = gates.set_gate_provider(None)
    try:
        yield
    finally:
        gates.reset_gate_provider(token)


def _attempt_count(temp_db) -> int:
    with get_connection(temp_db) as conn:
        exists = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
            "AND name='replay_attempts'").fetchone()[0]
        if not exists:
            return 0
        return conn.execute("SELECT COUNT(*) FROM replay_attempts").fetchone()[0]


def _run_count(temp_db) -> int:
    with get_connection(temp_db) as conn:
        return conn.execute("SELECT COUNT(*) FROM backtest_runs").fetchone()[0]


# ================================================================ 单元校验
@pytest.mark.parametrize("bad_hash", [None, "", "   ", 123])
def test_verify_rejects_missing_or_nonstring_hash(bad_hash):
    snap = strategy_parameter_snapshot(MovingAverageTrendStrategy(ma_window=20))
    ok, reasons = verify_strategy_snapshot(snap, bad_hash)
    assert ok is False
    assert any("hash missing" in r for r in reasons), reasons
    assert not any("hash mismatch" in r for r in reasons), reasons


def test_verify_accepts_correct_hash_and_rejects_mismatch_distinctly():
    snap = strategy_parameter_snapshot(MovingAverageTrendStrategy(ma_window=20))
    good = strategy_params_hash(snap)
    ok, reasons = verify_strategy_snapshot(snap, good)
    assert ok is True and reasons == []
    ok2, reasons2 = verify_strategy_snapshot(snap, "0" * 64)
    assert ok2 is False
    assert any("hash mismatch" in r for r in reasons2), reasons2
    assert not any("hash missing" in r for r in reasons2), reasons2


# ================================================================ 1. manifest 不得标记 snapshot_verified
def test_manifest_not_verified_when_both_hashes_missing(temp_db):
    result = _save_ma_run(temp_db)

    def mutate(cfg, summ):
        cfg.pop("strategy_params_hash", None)
        summ.pop("strategy_params_hash", None)

    _tamper_snapshot(temp_db, result.run_id, mutate)
    from app.replay.manifest import backtest_manifest
    item = next(i for i in backtest_manifest(db_path=temp_db)
                if i["source_id"] == result.run_id)
    assert item["params_proof"]["strategy_params"] != "snapshot_verified"
    assert "strategy_params_hash_missing" in item["missing_params"]
    assert item["replayable"] is False


# ================================================================ 2/3/4. replay 前置拒绝
@pytest.mark.parametrize("bad_hash", ["", None])
def test_replay_rejected_before_attempt_when_hash_missing(temp_db, bad_hash):
    result = _save_ma_run(temp_db)

    def mutate(cfg, summ):
        cfg["strategy_params_hash"] = bad_hash
        summ["strategy_params_hash"] = bad_hash

    _tamper_snapshot(temp_db, result.run_id, mutate)
    from app.replay.runner import replay_backtest
    runs_before, attempts_before = _run_count(temp_db), _attempt_count(temp_db)
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "failed"
    assert "hash missing" in (outcome.reason or ""), outcome.reason
    assert _run_count(temp_db) == runs_before
    assert _attempt_count(temp_db) == attempts_before


# ================================================================ 5. summary 兜底哈希仍可通过
def test_summary_hash_fallback_allows_manifest_and_replay(temp_db):
    result = _save_ma_run(temp_db)

    def mutate(cfg, summ):
        cfg.pop("strategy_params_hash", None)  # config 缺失，summary 保留有效哈希

    _tamper_snapshot(temp_db, result.run_id, mutate)
    from app.replay.manifest import backtest_manifest
    item = next(i for i in backtest_manifest(db_path=temp_db)
                if i["source_id"] == result.run_id)
    assert item["params_proof"]["strategy_params"] == "snapshot_verified"
    assert "strategy_params_hash_missing" not in item["missing_params"]
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "research_success", outcome.reason
    assert outcome.extra["params_consistent"] is True


# ================================================================ 6. 原有效快照仍正常
def test_valid_snapshot_still_manifests_and_replays(temp_db):
    result = _save_ma_run(temp_db)
    from app.replay.manifest import backtest_manifest
    item = next(i for i in backtest_manifest(db_path=temp_db)
                if i["source_id"] == result.run_id)
    assert item["params_proof"]["strategy_params"] == "snapshot_verified"
    assert item["strategy_params_snapshot"]["params"]["ma_window"] == 20
    from app.replay.runner import replay_backtest
    outcome = replay_backtest(result.run_id, db_path=temp_db,
                              execution_mode="research_sandbox", force=True)
    assert outcome.status == "research_success", outcome.reason
    assert outcome.extra["replay_strategy_params"]["ma_window"] == 20
