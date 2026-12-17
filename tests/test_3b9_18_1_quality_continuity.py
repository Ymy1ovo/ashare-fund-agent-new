"""阶段 3B-9.18.1：数据质量评分连续性验证边界专项测试。

复用 3B-9.18 专项的 record 构造器，均通过实际 ``score_fund`` 评分函数验证，
不直接调用质量维度私有函数作为完成标准；不访问正式库。
"""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_base_spec = importlib.util.spec_from_file_location(
    "test_3b9_18_scoring_base", Path(__file__).with_name("test_3b9_18_scoring.py"))
_base = importlib.util.module_from_spec(_base_spec)
sys.modules[_base_spec.name] = _base
_base_spec.loader.exec_module(_base)
_money_record = _base._money_record
_peer_context = _base._peer_context
_record = _base._record
from app.fund.research import scoring as SC  # noqa: E402


def _available_sum(result):
    return round(sum(
        d["score"] for d in result["dimension_scores"].values()
        if d["status"] in ("ok", "partial")
    ), 4)


def test_nav_cannot_verify_gets_no_continuity_full_score():
    rec = _record()
    rec["quality"].update({
        "continuity_verification": "cannot_verify",
        "gap_count_over_threshold": 0,
    })
    r = SC.score_fund(rec, peer_context=_peer_context())
    qd = r["dimension_scores"]["data_quality_verifiability"]
    basis = qd["basis"]
    assert basis["continuity_verification"] == "cannot_verify"
    assert basis["continuity_status"] == "unverified"
    assert basis["components"]["continuity"] is None
    assert basis["components"]["continuity"] != 0
    assert basis["continuity_component_included"] is False
    assert "quality.continuity_verification" in basis["source_paths"]
    assert "quality.gap_count_over_threshold" in basis["source_paths"]
    assert qd["status"] == "partial"
    assert qd["partial"] is True
    assert qd["weight"] == pytest.approx(15.0)
    assert qd["max_score"] == pytest.approx(10.5)
    expected = 15.0 * (
        0.4 * basis["components"]["integrity"]
        + 0.3 * basis["components"]["history_span"]
    )
    assert qd["score"] == pytest.approx(expected, abs=0.001)
    assert qd["score"] < 15.0
    assert r["scoring_status"] == "provisional"
    assert r["max_available_score"] == pytest.approx(95.5)
    assert r["coverage_ratio"] == pytest.approx(0.955)
    assert "data_quality_verifiability" not in r["unavailable_dimensions"]
    assert r["score"] == pytest.approx(_available_sum(r))
    assert r["score"] <= r["max_available_score"]
    assert r["score_is_normalized"] is False
    assert any(
        "连续性" in x and ("尚未验证" in x or "partial" in x.lower()
                           or "部分计分" in x)
        for x in r["limitations"]
    )


def test_nav_unknown_continuity_status_is_not_verified():
    rec = _record()
    rec["quality"].update({
        "continuity_verification": "unknown",
        "gap_count_over_threshold": 0,
    })
    r = SC.score_fund(rec, peer_context=_peer_context())
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["basis"]["continuity_status"] == "unverified"
    assert qd["basis"]["components"]["continuity"] is None
    assert qd["status"] == "partial"
    assert qd["max_score"] == pytest.approx(10.5)
    assert r["max_available_score"] == pytest.approx(95.5)
    assert r["scoring_status"] == "provisional"


def test_money_cannot_verify_gets_no_continuity_full_score():
    rec = _money_record()
    rec["quality"].update({
        "continuity_verification": "cannot_verify",
        "gap_count_over_threshold": 0,
    })
    r = SC.score_fund(rec)
    qd = r["dimension_scores"]["data_quality_verifiability"]
    basis = qd["basis"]
    assert basis["continuity_status"] == "unverified"
    assert basis["components"]["continuity"] is None
    assert basis["continuity_component_included"] is False
    assert qd["status"] == "partial"
    assert qd["weight"] == pytest.approx(35.0)
    assert qd["max_score"] == pytest.approx(24.5)
    assert qd["score"] == pytest.approx(24.5, abs=0.001)
    assert r["scoring_status"] == "provisional"
    assert r["max_available_score"] == pytest.approx(89.5)
    assert r["coverage_ratio"] == pytest.approx(0.895)
    assert r["score"] == pytest.approx(_available_sum(r))
    assert r["score_is_normalized"] is False


def test_missing_gap_count_does_not_default_to_verified_continuity():
    # 即使验证状态写了 verified，缺少 gap_count 也不能默认无缺口。
    rec = _record()
    rec["quality"]["continuity_verification"] = "verified"
    rec["quality"].pop("gap_count_over_threshold", None)
    r = SC.score_fund(rec, peer_context=_peer_context())
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["basis"]["continuity_status"] == "verification_data_missing"
    assert qd["basis"]["gap_count_over_threshold"] is None
    assert qd["basis"]["components"]["continuity"] is None
    assert qd["status"] == "partial"
    assert qd["max_score"] == pytest.approx(10.5)
    assert r["coverage_ratio"] == pytest.approx(0.955)
    assert r["scoring_status"] == "provisional"

    # continuity_verification 本身缺失同样属于验证数据缺失。
    rec2 = _record()
    rec2["quality"].pop("continuity_verification", None)
    rec2["quality"]["gap_count_over_threshold"] = 0
    r2 = SC.score_fund(rec2, peer_context=_peer_context())
    qd2 = r2["dimension_scores"]["data_quality_verifiability"]
    assert qd2["basis"]["continuity_status"] == "verification_data_missing"
    assert qd2["basis"]["components"]["continuity"] is None
    assert qd2["status"] == "partial"
    assert qd2["max_score"] == pytest.approx(10.5)

    money = _money_record()
    money["quality"].pop("gap_count_over_threshold", None)
    rm = SC.score_fund(money)
    qdm = rm["dimension_scores"]["data_quality_verifiability"]
    assert qdm["basis"]["continuity_status"] == "unverified"
    assert qdm["basis"]["components"]["continuity"] is None
    assert qdm["max_score"] == pytest.approx(24.5)


def test_verified_no_gap_allows_full_continuity_component():
    rec = _record()
    rec["quality"].update({
        "continuity_verification": "verified",
        "gap_count_over_threshold": 0,
    })
    r = SC.score_fund(rec, peer_context=_peer_context())
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["basis"]["continuity_status"] == "verified_no_gap"
    assert qd["basis"]["components"]["continuity"] == pytest.approx(1.0)
    assert qd["basis"]["continuity_component_included"] is True
    assert qd["status"] == "ok"
    assert qd["max_score"] == pytest.approx(15.0)
    assert r["scoring_status"] == "scored"
    assert r["max_available_score"] == pytest.approx(100.0)
    assert r["coverage_ratio"] == pytest.approx(1.0)

    money = _money_record()
    money["quality"].update({
        "continuity_verification": "verified",
        "gap_count_over_threshold": 0,
    })
    rm = SC.score_fund(money)
    qdm = rm["dimension_scores"]["data_quality_verifiability"]
    assert qdm["basis"]["components"]["continuity"] == pytest.approx(1.0)
    assert qdm["score"] == pytest.approx(35.0)
    assert rm["scoring_status"] == "scored"
    assert rm["max_available_score"] == pytest.approx(100.0)


def test_verified_with_gap_reduces_continuity_component():
    no_gap = _record()
    no_gap["quality"].update({
        "continuity_verification": "verified",
        "gap_count_over_threshold": 0,
    })
    one_gap = copy.deepcopy(no_gap)
    one_gap["quality"]["gap_count_over_threshold"] = 1
    three_gap = copy.deepcopy(no_gap)
    three_gap["quality"]["gap_count_over_threshold"] = 3
    r0 = SC.score_fund(no_gap, peer_context=_peer_context())
    r1 = SC.score_fund(one_gap, peer_context=_peer_context())
    r3 = SC.score_fund(three_gap, peer_context=_peer_context())
    q0 = r0["dimension_scores"]["data_quality_verifiability"]
    q1 = r1["dimension_scores"]["data_quality_verifiability"]
    q3 = r3["dimension_scores"]["data_quality_verifiability"]
    assert q1["basis"]["continuity_status"] == "verified_with_gap"
    assert q1["basis"]["components"]["continuity"] == pytest.approx(2 / 3)
    assert q3["basis"]["components"]["continuity"] == pytest.approx(0.0)
    assert q1["status"] == "ok"
    assert q1["max_score"] == pytest.approx(15.0)
    # 净值型：每多一个超阈值缺口，连续性子项少 15*0.3/3=1.5 分。
    assert q0["score"] - q1["score"] == pytest.approx(1.5, abs=0.001)
    assert q1["score"] - q3["score"] == pytest.approx(3.0, abs=0.001)
    assert r1["scoring_status"] == "scored"
    assert r1["max_available_score"] == pytest.approx(100.0)


def test_partial_quality_coverage_can_force_insufficient_data():
    rec = _record()
    rec["quality"].update({
        "continuity_verification": "cannot_verify",
        "gap_count_over_threshold": 0,
    })
    rec["indicators"]["risk"]["max_drawdown"].update({
        "degraded": True, "complete_interval": False,
        "invalid_value_count": 2,
    })
    # peer_context=None 同类维度不可用；核心收益可用但覆盖率不足 60%。
    r = SC.score_fund(rec, peer_context=None)
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["status"] == "partial"
    assert qd["max_score"] == pytest.approx(10.5)
    assert r["dimension_scores"]["return"]["status"] == "ok"
    assert "risk_control" in r["unavailable_dimensions"]
    assert "peer_relative" in r["unavailable_dimensions"]
    assert "data_quality_verifiability" not in r["unavailable_dimensions"]
    assert r["max_available_score"] == pytest.approx(55.5)
    assert r["coverage_ratio"] == pytest.approx(0.555)
    assert r["coverage_ratio"] < SC.MIN_COVERAGE_RATIO
    assert r["scoring_status"] == "insufficient_data"
    assert r["score"] is None
    assert r["score_is_normalized"] is False


def test_partial_scoring_remains_traceable_and_not_renormalized():
    rec = _record()
    rec["quality"].update({
        "continuity_verification": "cannot_verify",
        "gap_count_over_threshold": 0,
    })
    ctx = _peer_context()
    frozen_rec = copy.deepcopy(rec)
    frozen_ctx = copy.deepcopy(ctx)
    r = SC.score_fund(rec, peer_context=ctx)
    assert rec == frozen_rec and ctx == frozen_ctx
    for dim in r["dimension_scores"].values():
        if dim["status"] in ("ok", "partial"):
            assert dim["score"] is not None
            assert 0 <= dim["score"] <= dim["max_score"] + 1e-9
            assert dim["max_score"] <= dim["weight"] + 1e-9
        else:
            assert dim["score"] is None
    assert r["score"] == pytest.approx(_available_sum(r))
    assert r["max_available_score"] == pytest.approx(sum(
        d["max_score"] for d in r["dimension_scores"].values()
        if d["status"] in ("ok", "partial")
    ))
    assert r["score_is_normalized"] is False
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["basis"]["excluded_components"] == ["continuity"]
    assert qd["basis"]["components"]["continuity"] is None
    assert any("部分计分" in x for x in r["limitations"])
