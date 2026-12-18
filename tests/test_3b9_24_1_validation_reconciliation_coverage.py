"""阶段 3B-9.24.1：验证流程全部内部回测的账本对账覆盖专项测试。

regime 用真实引擎路径（test_replay_fix 的 _regime_fixture）；
benchmark/insufficient 用真实构建器 + 边界打桩（_run_backtest 边界，
与既有审计测试同风格）；汇总必须 fail closed，不得只看主回测。
全部临时 SQLite，不写正式库。
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.gates as gates  # noqa: E402
import app.backtest.metrics as metrics_mod  # noqa: E402
from app.validation import audit  # noqa: E402
from app.validation import runner as vrunner  # noqa: E402
from tests.test_replay_fix_3a3_2_3_6_1 import _regime_fixture  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "test_backtest_integration_base",
    ROOT / "tests" / "test_backtest_integration.py")
_base = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _base
_spec.loader.exec_module(_base)
_seed_market = _base._seed_market
_FixedStrategy = _base._FixedStrategy

OPEN = {"ready_for_backtest": True, "ready_for_formal_ranking": True,
        "benchmark_fully_reproducible": True}


@pytest.fixture(autouse=True)
def _closed_gates_by_default():
    token = gates.set_gate_provider(None)
    try:
        yield
    finally:
        gates.reset_gate_provider(token)


def _ok_payload():
    return {"reconciliation_ok": True,
            "reconciliation": {"ok": True, "errors": []}}


def _summarize(**kw):
    base = dict(collected=[], is_metrics=_ok_payload(), oos_metrics=_ok_payload(),
                window_rows=[], regime_payload={}, bench_rows=[], stress_rows=[])
    base.update(kw)
    return vrunner._summarize_validation_reconciliation(**base)


# ================================================================ 1/2/3. regime 路径
def test_regime_reconciliation_success_enters_payload(temp_db):
    cfg, split, oos_cfg, strategy = _regime_fixture(temp_db, "val_9241_regime_ok")
    ctx, token = audit.bind("val_9241_regime_ok")
    try:
        with gates.gate_provider_override(lambda: dict(OPEN)):
            payload = vrunner._build_regime_payload(
                cfg, split, oos_cfg, strategy, ["510300"], temp_db)
    finally:
        audit.reset(token)
    assert payload["labels_available"] is True, payload.get("error")
    assert payload["reconciliation_ok"] is True
    assert payload["reconciliation"]["ok"] is True
    assert payload["reconciliation"]["errors"] == []


def test_regime_reconciliation_failure_blocks_formal(temp_db, monkeypatch):
    cfg, split, oos_cfg, strategy = _regime_fixture(temp_db, "val_9241_regime_bad")
    monkeypatch.setattr(metrics_mod, "reconcile",
                        lambda *a, **kw: {"ok": False,
                                          "errors": ["模拟 regime 对账失败"]})
    ctx, token = audit.bind("val_9241_regime_bad")
    try:
        with gates.gate_provider_override(lambda: dict(OPEN)):
            with pytest.raises(vrunner.ValidationError) as exc:
                vrunner._build_regime_payload(
                    cfg, split, oos_cfg, strategy, ["510300"], temp_db)
    finally:
        audit.reset(token)
    assert "对账" in str(exc.value)


def test_regime_reconciliation_failure_recorded_in_sandbox(temp_db, monkeypatch):
    cfg, split, _oos_cfg, strategy = _regime_fixture(temp_db, "val_9241_regime_sb")
    cfg = replace(cfg, execution_mode="research_sandbox")
    oos_cfg = cfg.build_backtest_config(cfg.oos_start, cfg.oos_end)
    monkeypatch.setattr(metrics_mod, "reconcile",
                        lambda *a, **kw: {"ok": False,
                                          "errors": ["模拟 regime 对账失败"]})
    ctx, token = audit.bind("val_9241_regime_sb")
    try:
        payload = vrunner._build_regime_payload(
            cfg, split, oos_cfg, strategy, ["510300"], temp_db)
    finally:
        audit.reset(token)
    assert payload["labels_available"] is True, payload.get("error")
    assert payload["reconciliation_ok"] is False
    assert payload["reconciliation"]["errors"] == ["模拟 regime 对账失败"]


# ================================================================ 4/5/11. benchmark 路径
def _bench_rows(temp_db, vid, payload, fixture=None):
    cfg, split, _oos_cfg, _strategy = fixture or _regime_fixture(temp_db, vid)
    fake_result = SimpleNamespace(daily=[], trades=[], orders=[], initial_cash=100000.0)
    original = vrunner._run_backtest
    vrunner._run_backtest = lambda *a, **kw: (fake_result, {}, dict(payload))
    ctx, token = audit.bind(vid)
    try:
        return vrunner._build_benchmarks_rows(
            cfg, split, ["510300"], 5, temp_db), cfg
    finally:
        audit.reset(token)
        vrunner._run_backtest = original


def test_benchmark_reconciliation_failure_fails_final_summary(temp_db):
    rows, _cfg = _bench_rows(
        temp_db, "val_9241_bench_bad",
        {"reconciliation_ok": False,
         "reconciliation": {"ok": False, "errors": ["模拟基准对账失败"]}})
    success = [r for r in rows if r.get("status") == "success"]
    assert success, rows
    ok, errors = _summarize(bench_rows=rows)
    assert ok is False
    assert any("benchmark" in e or "基准" in e for e in errors), errors


def test_benchmark_missing_reconciliation_field_fails_summary(temp_db):
    rows, _cfg = _bench_rows(temp_db, "val_9241_bench_missing", {})
    success = [r for r in rows if r.get("status") == "success"]
    assert success and all(r["metrics"] == {} for r in success), rows
    ok, errors = _summarize(bench_rows=rows)
    assert ok is False
    assert any("reconciliation_ok" in e for e in errors), errors


# ================================================================ 6. insufficient 清空 metrics 后保留对账
def test_insufficient_stress_preserves_reconciliation_after_metrics_cleared(temp_db, monkeypatch):
    from app.validation.stress import build_scenarios
    cfg, split, _oos_cfg, _strategy = _regime_fixture(temp_db, "val_9241_insuff")
    scenario = next(s for s in build_scenarios(["insufficient"])
                    if s.key == "insufficient")
    fake_result = SimpleNamespace(daily=[object()] * 41)
    payload = {**_ok_payload(), "sharpe_ratio": 9.9, "cagr": 8.8}
    monkeypatch.setattr(vrunner, "_run_backtest",
                        lambda *a, **kw: (fake_result, {}, dict(payload)))
    ctx, token = audit.bind("val_9241_insuff")
    try:
        row = vrunner._run_data_stress(
            scenario, cfg, split, ["510300"], 5, temp_db,
            validation_id="val_9241_insuff")
    finally:
        audit.reset(token)
    assert row["metrics"] == {}  # 指标隐藏行为保留
    assert row["reconciliation_ok"] is True
    assert row["reconciliation"]["ok"] is True
    # 最终汇总必须能读到它（且与全 True 主回测一起才为 True）
    ok, _errors = _summarize(stress_rows=[row])
    assert ok is True


def test_insufficient_stress_reconciliation_failure_surfaces(temp_db, monkeypatch):
    from app.validation.stress import build_scenarios
    cfg, split, _oos_cfg, _strategy = _regime_fixture(temp_db, "val_9241_insuff_bad")
    scenario = next(s for s in build_scenarios(["insufficient"])
                    if s.key == "insufficient")
    fake_result = SimpleNamespace(daily=[object()] * 41)
    payload = {"sharpe_ratio": 1.0, "cagr": 0.1, "reconciliation_ok": False,
               "reconciliation": {"ok": False, "errors": ["模拟 insufficient 对账失败"]}}
    monkeypatch.setattr(vrunner, "_run_backtest",
                        lambda *a, **kw: (fake_result, {}, dict(payload)))
    ctx, token = audit.bind("val_9241_insuff_bad")
    try:
        row = vrunner._run_data_stress(
            scenario, cfg, split, ["510300"], 5, temp_db,
            validation_id="val_9241_insuff_bad")
    finally:
        audit.reset(token)
    assert row["metrics"] == {}
    assert row["reconciliation_ok"] is False
    ok, errors = _summarize(stress_rows=[row])
    assert ok is False
    assert any("insufficient" in e for e in errors), errors


# ================================================================ 7/8. WF 与 stress 缺失/失败
def test_walk_forward_completed_missing_reconciliation_fails_summary():
    window_rows = [{
        "index": 0, "status": "success",
        "train_metrics": {},  # 已完成但缺少 reconciliation_ok
        "test_metrics": _ok_payload(),
    }]
    ok, errors = _summarize(window_rows=window_rows)
    assert ok is False
    assert any("train" in e and "reconciliation_ok" in e for e in errors), errors


def test_stress_completed_reconciliation_failure_fails_summary():
    stress_rows = [{
        "key": "cost_penalty", "status": "success",
        "metrics": {"reconciliation_ok": False,
                    "reconciliation": {"ok": False, "errors": ["模拟 stress 对账失败"]}},
    }]
    ok, errors = _summarize(stress_rows=stress_rows)
    assert ok is False
    assert any("stress" in e or "cost_penalty" in e for e in errors), errors


# ================================================================ 9/10/11. 汇总 fail closed 与不可掩盖
def test_all_reconciliations_true_allows_summary_true(temp_db):
    cfg, split, oos_cfg, strategy = _regime_fixture(temp_db, "val_9241_all_ok")
    ctx, token = audit.bind("val_9241_all_ok")
    try:
        with gates.gate_provider_override(lambda: dict(OPEN)):
            regime_payload = vrunner._build_regime_payload(
                cfg, split, oos_cfg, strategy, ["510300"], temp_db)
    finally:
        audit.reset(token)
    assert regime_payload["reconciliation_ok"] is True
    bench_rows, _ = _bench_rows(
        temp_db, "val_9241_all_ok", _ok_payload(),
        fixture=(cfg, split, oos_cfg, strategy))
    ok, errors = _summarize(regime_payload=regime_payload, bench_rows=bench_rows)
    assert ok is True, errors


def test_main_pass_cannot_mask_regime_failure(temp_db, monkeypatch):
    cfg, split, _oos_cfg, strategy = _regime_fixture(temp_db, "val_9241_mask_regime")
    cfg_sb = replace(cfg, execution_mode="research_sandbox")
    oos_cfg = cfg_sb.build_backtest_config(cfg_sb.oos_start, cfg_sb.oos_end)
    monkeypatch.setattr(metrics_mod, "reconcile",
                        lambda *a, **kw: {"ok": False, "errors": ["regime 对账失败"]})
    ctx, token = audit.bind("val_9241_mask_regime")
    try:
        regime_payload = vrunner._build_regime_payload(
            cfg_sb, split, oos_cfg, strategy, ["510300"], temp_db)
    finally:
        audit.reset(token)
    assert regime_payload["reconciliation_ok"] is False
    # 主回测（IS/OOS）全部 True 也不能掩盖 regime 失败
    ok, errors = _summarize(regime_payload=regime_payload)
    assert ok is False
    from app.validation.runner import decide_conclusion

    class _Analysis:
        best_sharpe = 1.0
        risk_flags = []

    conclusion, reasons = decide_conclusion(
        _Analysis(), {"sharpe_ratio": 1.0, "total_return": 0.2, "max_drawdown": -0.05},
        [{"status": "success", "test_metrics": {"total_return": 0.1}}] * 3,
        {"labels_available": True,
         "stats": {"bull": {"status": "ok"}, "bear": {"status": "ok"},
                   "range": {"status": "ok"}}},
        [], reconciliation_ok=ok)
    assert conclusion != "通过"
    assert any("对账" in r for r in reasons)


def test_main_pass_cannot_mask_benchmark_failure(temp_db):
    rows, _cfg = _bench_rows(
        temp_db, "val_9241_mask_bench",
        {"reconciliation_ok": False,
         "reconciliation": {"ok": False, "errors": ["benchmark 对账失败"]}})
    assert [r for r in rows if r.get("status") == "success"]
    ok, errors = _summarize(bench_rows=rows)
    assert ok is False, errors


def test_collector_records_missing_reconciliation_from_real_run_backtest(temp_db, monkeypatch):
    """真实 _run_backtest 路径：payload 被打桩缺字段时，收集器必须记为缺失并计失败。"""
    from app.backtest.config import BacktestConfig
    dates = _seed_market(temp_db, {"510300": [10.0, 11.0, 12.0, 13.0]})
    monkeypatch.setattr(vrunner, "_metrics_payload", lambda *a, **kw: {})
    cfg = BacktestConfig(start_date=dates[0], end_date=dates[-1], initial_cash=100000,
                         execution_mode="research_sandbox")
    with vrunner._collect_reconciliations() as collected:
        vrunner._run_backtest(cfg, _FixedStrategy({}), ["510300"], None,
                              db_path=temp_db)
    assert collected, "真实 _run_backtest 必须登记收集条目"
    assert collected[0]["reconciliation_ok"] is None
    ok, errors = _summarize(collected=collected)
    assert ok is False
    assert any("reconciliation_ok" in e for e in errors), errors
