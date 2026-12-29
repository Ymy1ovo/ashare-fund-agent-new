"""W15：同类组政策落地——货币基金按 product_type 分组（只读，不写正式库）。

背景：W13 后剩余 blocked+low 12 组中，money_market（7 只）peer_key 有效、
verifiable_group=True，但原 benchmark 为存款利率表述非指数族，导致 grouping_source=unknown /
benchmark_confidence=none → low。用户 2026-12-29 授权分类政策变更，按 PRODUCT_TAXONOMY
「money_market.peer_group_key = product_class；独立收益口径，不与净值型混组」与
3B-44 已有 `product_type` 可靠性来源分支，对 money_market 以产品类型分组（高置信），
同时保留原始 benchmark 识别结果 unknown/none，不把存款基准冒称指数基准。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from app.fund.research.classification import classify_fund, peer_group_key
from app.fund_research_workbench.data_access_ro import database_path
from app.fund_research_workbench.data_completeness_priority import (
    build_data_completeness_priorities,
)
from app.fund_research_workbench.peer_group_decision import (
    _group_reliability,
    list_peer_groups,
)

LIVE_DB = Path(database_path())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_money_market_grouping_source_product_type_and_benchmark_preserved():
    for name, benchmark in (
        ("天弘余额宝货币", None),
        ("易方达天天理财货币", "活期存款基准利率×(1－利息税税率)"),
        ("广发钱袋子货币", "活期存款利率（税后）"),
    ):
        c = classify_fund({"fund_name": name, "fund_type_l1": "货币型",
                           "is_index_fund": None})
        assert c["product_class"] == "money_market"
        assert c["confidence"] == "high"
        pg = peer_group_key(c, name, benchmark)
        assert pg["peer_key"] == "money_market"
        assert pg["grouping_source"] == "product_type"
        assert pg["grouping_confidence"] == "high"
        assert pg["verifiable_group"] is True
        # 原始基准依旧如实记录为 unknown/none，不冒称指数基准
        assert pg["benchmark_family"] == "unknown"
        assert pg["benchmark_confidence"] == "none"
        assert "独立收益口径" in pg["grouping_note"]


def test_money_market_reliability_scales_with_member_count():
    c = classify_fund({"fund_name": "某货币基金", "fund_type_l1": "货币型",
                       "is_index_fund": None})
    pg = peer_group_key(c, "某货币基金", None)
    rows = [{"peer_group": pg}]
    expected = {1: "low", 2: "medium", 4: "medium", 5: "high", 7: "high"}
    for n, level in expected.items():
        got, _reasons = _group_reliability("money_market", rows,
                                           {"member_count": n})
        assert got == level, (n, got)


def test_live_money_market_group_policy_effect_and_other_groups_unchanged():
    before_sha = _sha(LIVE_DB)
    res = list_peer_groups(LIVE_DB)
    assert res["research_only"] is True
    assert res["is_formal_advice"] is False
    assert res["ranking_generated"] is False
    assert res["gates"]["ready_for_backtest"] is False
    assert res["gates"]["ready_for_formal_ranking"] is False
    assert res["gates"]["benchmark_fully_reproducible"] is False

    assert res["group_count"] == 25
    counts = {lvl: sum(1 for g in res["groups"] if g["reliability_level"] == lvl)
              for lvl in ("blocked", "low", "medium", "high")}
    assert counts == {"blocked": 4, "low": 7, "medium": 11, "high": 3}

    by_key = {g["peer_key"]: g for g in res["groups"]}
    mm = by_key["money_market"]
    assert mm["reliability_level"] == "high"
    assert mm["member_count"] == 7
    assert mm["grouping_source"] == "product_type"
    assert mm["grouping_confidence"] == "high"
    assert mm["benchmark_confidence"] == "none"
    assert mm["benchmark_family"] == "unknown"
    assert mm["valid_for_batch_decision"] is True

    # 其他 blocked/low 与 high 组保持 W13 结果
    assert {g["peer_key"] for g in res["groups"]
            if g["reliability_level"] == "blocked"} == {
        "active_equity|unknown", "bond_mixed|unknown",
        "bond_pure|unknown", "lof|active|unknown"}
    assert {g["peer_key"] for g in res["groups"]
            if g["reliability_level"] == "high"} == {
        "etf_linked|broad|沪深300", "ordinary_index|broad|中证500",
        "money_market"}
    assert by_key["etf_linked|broad|科创50"]["reliability_level"] == "medium"
    assert by_key["etf_linked|broad|上证50"]["reliability_level"] == "medium"
    assert _sha(LIVE_DB) == before_sha


def test_live_w15_priorities_and_readiness_inputs_read_only():
    before_sha = _sha(LIVE_DB)
    payload = build_data_completeness_priorities(
        LIVE_DB, history_dir=None, as_of_date="2026-12-29")
    assert payload["research_only"] is True
    assert payload["is_formal_advice"] is False
    assert payload["gates"]["ready_for_backtest"] is False
    assert payload["gates"]["ready_for_formal_ranking"] is False
    assert payload["gates"]["benchmark_fully_reproducible"] is False

    pr = payload["peer_reliability_summary"]
    assert pr["group_count"] == 25
    assert pr["reliability_counts"] == {
        "blocked": 4, "low": 7, "medium": 11, "high": 3}
    by_id = {x["item_id"]: x for x in payload["items"]}
    peer = by_id["peer:reliability_blocked_low"]
    assert peer["priority"] == "P1" and peer["count"] == 11
    p1_ids = [x["item_id"] for x in payload["items"] if x["priority"] == "P1"]
    assert p1_ids == ["peer:reliability_blocked_low"]
    assert payload["priority_counts"] == {"P1": 1, "P2": 3, "P3": 1}
    assert _sha(LIVE_DB) == before_sha
