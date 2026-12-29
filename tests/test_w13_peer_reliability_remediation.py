"""W13：同类组可靠性只读盘点与两处分类名称匹配缺口修复测试（只读，不写正式库）。

覆盖：
- ETF 联接基金官方简称变体「ETF发起联接」「ETF发起式联接」识别为 etf_linked；
- 宽基关键词补充「科创50」别名，避免同一跟踪指数被拆成 broad/unknown 两组；
- 真实库只读复算：同类组 28→25、blocked+low 15→12、high 2 不变、政策类限制仍 fail-closed；
- 3B-46 优先级 peer 计数 15→12、正式库内容不变。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.fund.research.classification import (
    classify_fund,
    index_scope,
    is_offmarket_pool,
    normalize_benchmark,
    peer_group_key,
)
from app.fund_research_workbench.data_access_ro import database_path
from app.fund_research_workbench.data_completeness_priority import (
    build_data_completeness_priorities,
)
from app.fund_research_workbench.peer_group_decision import list_peer_groups

LIVE_DB = Path(database_path())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ================================================================ 1. 分类名称匹配缺口修复
def test_etf_feeder_official_name_variants_classified_as_etf_linked():
    for name in ("建信上证50ETF发起联接", "广发科创50ETF发起式联接",
                 "华夏沪深300ETF联接"):
        r = classify_fund({"fund_name": name, "fund_type_l1": "股票型-标准指数",
                           "is_index_fund": 1})
        assert r["product_class"] == "etf_linked", name
        assert r["investment_subtype"] == "index", name
        assert r["confidence"] == "high"
        assert is_offmarket_pool(r, "005880") is True

    # 非联接/非指数基金不受影响
    r_enh = classify_fund({"fund_name": "建信中证500指数增强",
                           "fund_type_l1": "指数型-股票", "is_index_fund": 1})
    assert r_enh["product_class"] == "ordinary_index"
    r_equity = classify_fund({"fund_name": "易方达消费行业股票",
                              "fund_type_l1": "股票型", "is_index_fund": None})
    assert r_equity["product_class"] == "active_equity"
    # 场内 ETF 代码仍被排除
    r_etf = classify_fund({"fund_name": "某ETF", "fund_type_l1": "指数型-股票",
                           "is_index_fund": 1})
    assert is_offmarket_pool(r_etf, "511000") is False


def test_kechuang50_broad_keyword_alias_and_scope():
    for name in ("易方达上证科创50ETF联接", "华夏科创50ETF联接",
                 "广发科创50ETF发起式联接", "华泰柏瑞科创板50ETF联接"):
        assert index_scope(name) == "broad", name
    assert index_scope("国联安中证半导体ETF联接") == "sector"
    assert index_scope("某某混合") == "unknown"

    n = normalize_benchmark("上证科创板50成份指数")
    assert n["family"] == "科创50" and n["confidence"] == "high"

    etf = classify_fund({"fund_name": "易方达上证科创50ETF联接",
                         "fund_type_l1": "股票型-标准指数", "is_index_fund": 1})
    pg = peer_group_key(etf, "易方达上证科创50ETF联接",
                        "上证科创板50成份指数收益率×95%＋活期存款利率（税后）×5%",
                        tracking_index="上证科创板50成份指数")
    assert pg["peer_key"] == "etf_linked|broad|科创50"
    assert pg["grouping_source"] == "tracking_index"
    assert pg["benchmark_confidence"] == "high"


# ================================================================ 2. 真实库只读复算
def test_live_w13_peer_groups_remediated_and_fail_closed_read_only():
    before_sha = _sha(LIVE_DB)
    res = list_peer_groups(LIVE_DB)
    assert res["phase"] == "3B-41" and res["status"] == "ok"
    assert res["research_only"] is True
    assert res["is_formal_advice"] is False
    assert res["ranking_generated"] is False
    assert res["gates"]["ready_for_backtest"] is False
    assert res["gates"]["ready_for_formal_ranking"] is False
    assert res["gates"]["benchmark_fully_reproducible"] is False

    assert res["group_count"] == 25
    counts = {lvl: sum(1 for g in res["groups"] if g["reliability_level"] == lvl)
              for lvl in ("blocked", "low", "medium", "high")}
    # W15 政策后：money_market 由 low 升为 high（product_type 分组），其余 W13 结果不变
    assert counts == {"blocked": 4, "low": 7, "medium": 11, "high": 3}
    by_key = {g["peer_key"]: g for g in res["groups"]}

    g_kj = by_key["etf_linked|broad|科创50"]
    assert g_kj["reliability_level"] == "medium"
    assert g_kj["member_count"] == 4
    assert {m["fund_code"] for m in g_kj["members"]} == {
        "011608", "011610", "011612", "013810"}
    assert g_kj["grouping_source"] == "tracking_index"
    assert g_kj["benchmark_confidence"] == "high"
    assert g_kj["valid_for_batch_decision"] is True

    g_sz50 = by_key["etf_linked|broad|上证50"]
    assert g_sz50["reliability_level"] == "medium"
    assert g_sz50["member_count"] == 4
    assert "005880" in {m["fund_code"] for m in g_sz50["members"]}

    # 原拆分组键消失，未新增组
    assert "etf_linked|unknown|科创50" not in by_key
    assert "ordinary_index|broad|上证50" not in by_key
    assert "ordinary_index|unknown|科创50" not in by_key

    # 政策/结构上限导致的 blocked/low 保持不动（money_market 按 W15 授权政策单独升为 high）
    assert {g["peer_key"] for g in res["groups"]
            if g["reliability_level"] == "blocked"} == {
        "active_equity|unknown", "bond_mixed|unknown",
        "bond_pure|unknown", "lof|active|unknown"}
    assert by_key["money_market"]["reliability_level"] == "high"
    assert by_key["money_market"]["member_count"] == 7
    assert by_key["etf_linked|broad|沪深300"]["reliability_level"] == "high"
    assert by_key["ordinary_index|broad|中证500"]["reliability_level"] == "high"
    assert _sha(LIVE_DB) == before_sha


def test_policy_limits_remain_fail_closed_no_grade_inflation():
    # 复合基准多指数族仍拒绝强行归组
    multi = normalize_benchmark("沪深300指数收益率×65%+中债综合指数收益率×35%")
    assert multi["family"] == "unknown" and multi["confidence"] == "none"
    bond_bm = normalize_benchmark("中债-优选投资级信用债全价(总值)指数收益率")
    assert bond_bm["family"] == "unknown" and bond_bm["confidence"] == "none"

    equity = classify_fund({"fund_name": "富国宏观策略灵活配置混合",
                            "fund_type_l1": "混合型-宏观策略", "is_index_fund": None})
    pg_eq = peer_group_key(
        equity, "富国宏观策略灵活配置混合",
        "沪深300指数收益率×65%+中债综合指数收益率×35%")
    assert pg_eq["peer_key"] == "active_equity|unknown"
    assert pg_eq["verifiable_group"] is False

    # 纯债/混合债无久期/信用/转债桶数据：即使基准可识别，组键仍为 |unknown
    bond = classify_fund({"fund_name": "华夏纯债债券",
                          "fund_type_l1": "债券型-长债", "is_index_fund": None})
    pg_bond = peer_group_key(bond, "华夏纯债债券", "中债综合指数")
    assert pg_bond["peer_key"] == "bond_pure|unknown"

    # 货币基金：W15 授权政策按 product_type 分组（独立收益口径）；原始基准仍如实标 unknown，
    # 分组置信度与基准置信度分开记录，不把存款利率基准冒称指数基准
    mm = classify_fund({"fund_name": "易方达天天理财货币",
                        "fund_type_l1": "货币型", "is_index_fund": None})
    pg_mm = peer_group_key(mm, "易方达天天理财货币",
                           "活期存款基准利率×(1－利息税税率)")
    assert pg_mm["peer_key"] == "money_market"
    assert pg_mm["grouping_source"] == "product_type"
    assert pg_mm["grouping_confidence"] == "high"
    assert pg_mm["benchmark_family"] == "unknown"
    assert pg_mm["benchmark_confidence"] == "none"
    assert pg_mm["verifiable_group"] is True


def test_live_priorities_peer_count_11_and_db_unchanged():
    before_sha = _sha(LIVE_DB)
    payload = build_data_completeness_priorities(
        LIVE_DB, history_dir=None, as_of_date="2026-12-28")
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
    assert _sha(LIVE_DB) == before_sha
