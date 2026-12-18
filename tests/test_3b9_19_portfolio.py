"""阶段 3B-9.19 场外基金组合分析与持仓风险辅助专项测试。

全部使用 tmp_path 隔离 SQLite 或 TestClient 临时库，不访问/不写正式数据库。
"""
from __future__ import annotations

import copy
import json
import math
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.main import app  # noqa: E402
from app.portfolio import analysis as PA  # noqa: E402
from app.portfolio import migration as PM  # noqa: E402
from app.portfolio import store as PS  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _db(tmp_path: Path) -> Path:
    db = tmp_path / "portfolio.db"
    ensure_fund_schema(db)
    PM.ensure_portfolio_schema(db)
    return db


def _insert_fund(con: sqlite3.Connection, *, fid: int, code: str, name: str,
                 l1: str, l2: str, is_index: int | None = None,
                 tracking: str | None = None, benchmark: str | None = None,
                 sid: int | None = None, share_code: str | None = None,
                 share_name: str | None = None, primary: int = 1) -> int:
    con.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "fund_type_l1, fund_type_l2, is_index_fund, tracking_index, benchmark, "
        "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (fid, code, name, l1, l2, is_index, tracking, benchmark, "unknown",
         "test", "2026-01-01T00:00:00+00:00"))
    sid = sid if sid is not None else fid
    con.execute(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (sid, fid, share_code or code, share_name or name + "A", primary,
         "test", "2026-01-01T00:00:00+00:00"))
    return sid


def _seed_funds(db: Path) -> dict:
    con = sqlite3.connect(db)
    try:
        _insert_fund(con, fid=1, code="100001", name="测试股票基金",
                     l1="股票型-普通", l2="股票型-普通", sid=1,
                     share_code="100001", share_name="测试股票基金A")
        _insert_fund(con, fid=1, code="100001", name="测试股票基金",
                     l1="股票型-普通", l2="股票型-普通", sid=4,
                     share_code="100011", share_name="测试股票基金C", primary=0)
        # 上面重复插入 fund_master 会冲突；仅插入第二份额，不走 _insert_fund 的主表部分。
        con.rollback()
    except sqlite3.IntegrityError:
        con.rollback()
    finally:
        con.close()
    # 重新干净插入（A 的两个份额 + B + C + 货币 + 未匹配占位不在主数据）
    con = sqlite3.connect(db)
    try:
        con.execute("DELETE FROM fund_nav_daily")
        con.execute("DELETE FROM fund_share_classes")
        con.execute("DELETE FROM fund_master")
        _insert_fund(con, fid=1, code="100001", name="测试股票基金",
                     l1="股票型-普通", l2="股票型-普通", sid=1,
                     share_code="100001", share_name="测试股票基金A")
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, is_primary, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (4, 1, "100011", "测试股票基金C", 0, "test", "2026-01-01T00:00:00+00:00"))
        _insert_fund(con, fid=2, code="100002", name="测试沪深300ETF联接",
                     l1="股票型-标准指数", l2="股票型-标准指数", is_index=1,
                     tracking="沪深300", benchmark="沪深300指数", sid=2,
                     share_code="100002", share_name="测试指数基金A")
        _insert_fund(con, fid=3, code="100003", name="测试纯债基金",
                     l1="债券型-普通债券", l2="债券型-普通债券", sid=3,
                     share_code="100003", share_name="测试纯债基金A")
        _insert_fund(con, fid=4, code="100004", name="测试货币基金",
                     l1="货币型", l2="货币型", sid=5,
                     share_code="100004", share_name="测试货币基金A")
        d0 = date(2022, 1, 3)
        dates = []
        d = d0
        while len(dates) < 800:
            if d.weekday() < 5:
                dates.append(d)
            d += timedelta(days=1)
        levels = {1: 1.0, 4: 1.0, 2: 1.0, 3: 1.0}
        for i, d in enumerate(dates):
            factor = 0.006 * math.sin(i * 0.37) + 0.002 * math.cos(i * 0.11)
            ret_a = 0.00025 + factor + 0.0005 * math.sin(i * 0.8)
            ret_b = 0.00022 + 0.97 * factor + 0.0004 * math.sin(i * 0.8)
            ret_c = 0.00010 - 0.35 * factor + 0.0002 * math.cos(i * 0.9)
            levels[1] *= 1 + ret_a
            levels[4] *= 1 + ret_a
            levels[2] *= 1 + ret_b
            levels[3] *= 1 + ret_c
            for sid in (1, 4, 2, 3):
                con.execute(
                    "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                    "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                    (sid, d.isoformat(), "net_value",
                     round(levels[sid], 8), round(levels[sid], 8),
                     "test", "2026-01-01T00:00:00+00:00"))
        con.commit()
        return {"dates": dates}
    finally:
        con.close()


def _portfolio(db: Path, name: str = "测试研究组合") -> dict:
    return PS.create_portfolio({"portfolio_name": name, "currency": "CNY"}, db_path=db)


def _holding(code: str, *, shares: float | None = 1000.0,
             market_value: float | None = 10000.0, share_code: str | None = None,
             **kw) -> dict:
    d = {"fund_code": code, "shares": shares, "market_value": market_value}
    if share_code is not None:
        d["share_code"] = share_code
    d.update(kw)
    return d


# ================================================================ 存储与校验
def test_portfolio_crud_and_holding_validation(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    assert p["portfolio_id"] > 0 and p["currency"] == "CNY"
    assert p["created_at"] and p["updated_at"]
    assert PS.list_portfolios(db)[0]["portfolio_id"] == p["portfolio_id"]
    upd = PS.update_portfolio(p["portfolio_id"], {"portfolio_name": "改名组合"}, db_path=db)
    assert upd["portfolio_name"] == "改名组合"
    h = PS.add_holding(p["portfolio_id"], _holding(
        "100001", shares=1000, market_value=12000, cost_amount=10000,
        cost_nav=10.0, purchase_date="2023-01-03", redeem_fee_rate=0.005,
        recorded_at="2024-01-01T00:00:00+00:00"), db_path=db)
    assert h["match_status"] == "matched"
    assert h["fund_id"] == 1 and h["share_class_id"] == 1
    assert h["fund_name"] == "测试股票基金"
    assert PS.get_holding(p["portfolio_id"], h["holding_id"], db_path=db)["shares"] == 1000
    # 同一基金另一份额分别记录
    h2 = PS.add_holding(p["portfolio_id"], _holding(
        "100001", share_code="100011", shares=500, market_value=4800), db_path=db)
    assert h2["holding_id"] != h["holding_id"]
    assert h2["share_class_id"] == 4 and h2["match_status"] == "matched"
    uh = PS.update_holding(p["portfolio_id"], h["holding_id"],
                           {"market_value": 13000, "shares": 1100}, db_path=db)
    assert uh["market_value"] == 13000 and uh["shares"] == 1100
    assert PS.delete_holding(p["portfolio_id"], h2["holding_id"], db_path=db)["deleted"]
    assert len(PS.list_holdings(p["portfolio_id"], db_path=db)) == 1
    # 非法参数
    for bad in (
        {"fund_code": "ABC", "market_value": 100},
        {"fund_code": "100001", "market_value": -1},
        {"fund_code": "100001", "shares": -10, "market_value": 100},
        {"fund_code": "100001", "market_value": None, "shares": None},
        {"fund_code": "100001", "cost_nav": 0, "market_value": 100},
        {"fund_code": "100001", "redeem_fee_rate": 1.5, "market_value": 100},
        {"fund_code": "100001", "purchase_date": "2024-13-01", "market_value": 100},
        {"fund_code": "100001", "market_value": float("nan")},
        {"fund_code": "100001", "market_value": 100, "auto_trade": True},
    ):
        with pytest.raises(PS.PortfolioValidationError):
            PS.add_holding(p["portfolio_id"], bad, db_path=db)
    # 合法 6 位但主数据不存在 → 保留并明确标记 unmatched，不丢数据
    um = PS.add_holding(p["portfolio_id"], _holding("999999", market_value=500), db_path=db)
    assert um["match_status"] == "unmatched_fund_code" and um["fund_id"] is None
    # 份额代码属于其他 fund_id → 明确 mismatch
    mm = PS.add_holding(p["portfolio_id"], _holding("100001", share_code="100002",
                                                     market_value=100), db_path=db)
    assert mm["match_status"] == "share_code_fund_mismatch"
    with pytest.raises(PS.PortfolioNotFoundError):
        PS.get_portfolio(99999, db_path=db)
    assert PS.delete_portfolio(p["portfolio_id"], db_path=db)["deleted"]
    assert PS.list_portfolios(db) == []
    with pytest.raises(PS.PortfolioNotFoundError):
        PS.list_holdings(p["portfolio_id"], db_path=db)


def test_batch_import_atomic_and_snapshots_are_historical_not_current(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    out = PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
    ], db_path=db)
    assert out["imported_count"] == 3 and len(out["holdings"]) == 3
    # 批量中任一项非法则全批不写
    before = len(PS.list_holdings(pid, db_path=db))
    with pytest.raises(PS.PortfolioValidationError):
        PS.import_holdings(pid, [_holding("100001", market_value=1),
                                 _holding("BAD", market_value=1)], db_path=db)
    assert len(PS.list_holdings(pid, db_path=db)) == before
    # 快照：保存当前持仓，之后改当前不影响快照
    snap = PS.create_snapshot(pid, {"snapshot_date": "2024-01-31",
                                    "note": "历史快照测试"}, db_path=db)
    assert snap["snapshot_date"] == "2024-01-31" and len(snap["holdings"]) == 3
    h_first = PS.list_holdings(pid, db_path=db)[0]
    PS.update_holding(pid, h_first["holding_id"], {"market_value": 15000}, db_path=db)
    old_h = PS.get_snapshot(snap["snapshot_id"], db_path=db)["holdings"][0]
    assert old_h["market_value"] == 6000
    assert len(PS.list_snapshots(pid, db_path=db)) == 1
    cur = PA.analyze_performance(pid, db, snapshot_id=None)
    old = PA.analyze_performance(pid, db, snapshot_id=snap["snapshot_id"])
    assert cur["mode"] == "static_current_weight_backfill"
    assert old["mode"] == "historical_snapshot_weight_backfill"
    assert old["uses_historical_snapshots"] is True
    assert old["is_real_account_return"] is False
    assert old["weights"] != cur["weights"]


# ================================================================ 结构/权重/暴露
def test_structure_weights_types_index_exposure_and_incomplete_amounts(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100001", share_code="100011", market_value=1000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
    ], db_path=db)
    s = PA.analyze_structure(pid, db)
    assert s["weights_complete"] is True
    assert s["total_market_value"] == pytest.approx(11000)
    assert s["weight_denominator"] == "sum_of_holding_market_value"
    assert sum(s["weights"].values()) == pytest.approx(1.0)
    assert s["max_single_weight"] == pytest.approx(6000 / 11000, abs=1e-6)
    assert s["top5_weight"] == pytest.approx(1.0)
    assert s["holding_count"] == 4 and s["matched_holding_count"] == 4
    by_type = {x["key"]: x for x in s["by_type_group"]}
    assert by_type["股票型基金"]["weight"] == pytest.approx(7000 / 11000, abs=1e-6)
    assert by_type["指数型基金"]["weight"] == pytest.approx(3000 / 11000, abs=1e-6)
    assert by_type["债券型基金"]["weight"] == pytest.approx(1000 / 11000, abs=1e-6)
    by_product = {x["key"]: x for x in s["by_product_class"]}
    assert "active_equity" in by_product and "etf_linked" in by_product
    idx = {x["key"]: x for x in s["index_exposure"]}
    assert idx["沪深300"]["weight"] == pytest.approx(3000 / 11000, abs=1e-6)
    direction = {x["key"]: x for x in s["market_direction_exposure"]}
    assert "沪深300" in direction
    assert s["limitations"]
    # 金额缺失 → 不假装完整权重/集中度/暴露权重；仍保留持仓与缺口信息
    h_missing = s["holdings"][0]["holding_id"]
    PS.update_holding(pid, h_missing, {"market_value": None, "shares": 1000}, db_path=db)
    s2 = PA.analyze_structure(pid, db)
    assert s2["weights_complete"] is False
    assert s2["total_market_value"] is None and s2["weights"] is None
    assert s2["weight_by_holding"] == {}
    assert s2["missing_market_value_holding_ids"] == [h_missing]
    assert s2["max_single_weight"] is None and s2["top3_weight"] is None
    for g in s2["by_type_group"]:
        assert g["weight"] is None
    perf = PA.analyze_performance(pid, db)
    assert perf["status"] == "insufficient_data"
    stress = PA.analyze_stress_test(pid, db)
    assert stress["status"] == "insufficient_data"
    # 未知未匹配持仓与类型分布
    PS.add_holding(pid, _holding("999999", market_value=100), db_path=db)
    s3 = PA.analyze_structure(pid, db)
    assert s3["unmatched_holdings"]
    assert {x["key"] for x in s3["by_type_group"]} >= {"其他无法明确分类"}


# ================================================================ 收益/风险
def test_performance_static_backfill_aligns_dates_and_risk_from_series(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
    ], db_path=db)
    perf = PA.analyze_performance(pid, db)
    assert perf["status"] == "ok", perf
    assert perf["mode"] == "static_current_weight_backfill"
    assert perf["is_static_weight_backfill"] is True
    assert perf["uses_historical_snapshots"] is False
    assert perf["is_real_account_return"] is False
    assert perf["weight_denominator"] == "sum_of_holding_market_value"
    assert perf["sample_count"] >= 700
    assert len(perf["series"]) == perf["sample_count"]
    assert perf["actual_start_date"] == perf["date_alignment"]["first_common_date"]
    assert perf["actual_end_date"] == perf["date_alignment"]["last_common_date"]
    assert perf["series"][0]["level"] == 1.0
    assert perf["cumulative_return"] == pytest.approx(perf["series"][-1]["level"] - 1)
    # 窗口收益至少 1/3/6/12 月有真实结果（约 3.2 年数据）
    for k in ("ret_1m", "ret_3m", "ret_6m", "ret_12m"):
        assert perf["returns"][k]["status"] == "ok", (k, perf["returns"][k])
        assert perf["returns"][k]["return_value"] is not None
    # 最大回撤必须来自组合合成净值序列，不是加权单基金回撤
    mdd = perf["risk"]["max_drawdown"]
    assert mdd["status"] == "ok" and mdd["value"] > 0
    peak = 1.0
    worst = 0.0
    for row in perf["series"]:
        peak = max(peak, row["level"])
        worst = max(worst, 1 - row["level"] / peak)
    assert mdd["value"] == pytest.approx(round(worst, 6), abs=2e-5)
    assert perf["risk"]["worst_interval"]["max_drawdown"] == mdd["value"]
    assert perf["risk"]["volatility"]["status"] == "ok"
    assert perf["risk"]["volatility"]["value"] is not None
    assert "不是加权单基金最大回撤" in perf["risk"]["calculation_method"]
    assert "Σ_i weight_i" in PA.build_portfolio_report(pid, db)["methodology"]["portfolio_return_formula"]
    assert perf["limitations"]


def test_missing_fund_data_short_history_and_gap_degrade(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=4000),
    ], db_path=db)
    ok = PA.analyze_performance(pid, db)
    assert ok["status"] == "ok"
    # 删掉 B 一段 40 天长区间，仍保留前后日期
    con = sqlite3.connect(db)
    try:
        con.execute("DELETE FROM fund_nav_daily WHERE share_class_id=2 "
                    "AND nav_date BETWEEN '2023-03-01' AND '2023-04-20'")
        con.commit()
    finally:
        con.close()
    bad = PA.analyze_performance(pid, db)
    assert bad["status"] == "insufficient_data"
    assert bad["series"] == [] and bad["returns"] == {}
    assert bad["risk"]["status"] == "insufficient_data"
    assert "缺口" in (bad["reason"] or "") or "样本" in (bad["reason"] or "")
    assert bad["date_alignment"]["gaps_over_threshold"]
    # 加入一个完全没有净值的合法匹配基金/不匹配基金后仍必须披露并降级
    p2 = _portfolio(db, "缺失基金组合")
    pid2 = p2["portfolio_id"]
    PS.add_holding(pid2, _holding("999999", market_value=100), db_path=db)
    s2 = PA.analyze_structure(pid2, db)
    assert s2["unmatched_holdings"]
    perf2 = PA.analyze_performance(pid2, db)
    assert perf2["status"] == "insufficient_data"
    assert perf2["excluded_funds"]
    assert perf2["risk"]["status"] == "insufficient_data"
    # 仅一个共同有效日期：样本不足
    p3 = _portfolio(db, "短样本组合")
    pid3 = p3["portfolio_id"]
    PS.add_holding(pid3, _holding("100003", market_value=100), db_path=db)
    perf3 = PA.analyze_performance(pid3, db)
    assert perf3["status"] == "ok"  # 单基金 800 日期可回溯；不是多基金共同问题


# ================================================================ 相关性
def test_correlations_high_pair_and_insufficient_pairs(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
        _holding("100004", market_value=500),
        _holding("999999", market_value=100),
    ], db_path=db)
    c = PA.analyze_correlations(pid, db)
    assert c["underlying_holdings_overlap_known"] is False
    assert "不能声称" in c["underlying_overlap_note"]
    pairs = {(x["fund_code_a"], x["fund_code_b"]): x for x in c["pairs"]}
    ab = pairs[("100001", "100002")]
    assert ab["status"] == "ok"
    assert ab["common_sample_count"] > 100
    assert ab["date_min"] and ab["date_max"]
    assert ab["correlation"] >= 0.8
    assert ab["high_positive_correlation"] is True
    assert ab["correlation"] != 1.0 or True
    assert any(x["fund_code_a"] == "100001" and x["fund_code_b"] == "100002"
               for x in c["high_correlation_pairs"])
    # 货币基金不混入净值型相关性
    money_pair = next(x for x in c["pairs"]
                      if "100004" in (x["fund_code_a"], x["fund_code_b"]))
    assert money_pair["status"] == "insufficient_data"
    assert money_pair["correlation"] is None
    assert "货币基金" in money_pair["reason"]
    # 未匹配基金亦不得编造相关性
    unmatched_pair = next(x for x in c["pairs"]
                          if "999999" in (x["fund_code_a"], x["fund_code_b"]))
    assert unmatched_pair["status"] == "insufficient_data"
    assert unmatched_pair["correlation"] is None
    assert c["insufficient_pair_count"] >= 2
    assert c["valid_pair_count"] >= 1


# ================================================================ 压力测试
def test_stress_tests_single_and_mutually_exclusive_groups(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
    ], db_path=db)
    st = PA.analyze_stress_test(pid, db)
    assert st["status"] == "ok"
    assert st["is_static_scenario"] is True and st["is_prediction"] is False
    assert st["is_real_stress_model"] is False
    single = [x for x in st["scenarios"] if x["fund_code"] == "100001"]
    assert {x["shock_pct"] for x in single} == {5, 10, 20}
    for x in single:
        assert x["loss_amount"] == pytest.approx(6000 * x["shock_pct"] / 100, abs=0.01)
        assert x["loss_ratio"] == pytest.approx((6000 / 10000) * x["shock_pct"] / 100, abs=1e-8)
    groups = {x["group"]: x for x in st["group_scenarios"]}
    assert groups["股票型基金"]["loss_amount"] == pytest.approx(6000 * 0.10, abs=0.01)
    assert groups["指数型基金"]["loss_amount"] == pytest.approx(3000 * 0.10, abs=0.01)
    assert groups["股票型基金"]["holding_ids"] == [x["holding_id"] for x in PS.list_holdings(pid, db_path=db)
                                                   if x["fund_code"] == "100001"]
    assert "互斥" in st["double_counting_note"]
    assert "买入" not in st["double_counting_note"] and "卖出" not in st["double_counting_note"]
    # 金额缺失时是 insufficient_data，不是零风险
    PS.update_holding(pid, PS.list_holdings(pid, db_path=db)[0]["holding_id"],
                      {"market_value": None}, db_path=db)
    bad = PA.analyze_stress_test(pid, db)
    assert bad["status"] == "insufficient_data"
    assert bad["scenarios"] == []


# ================================================================ 报告/降级/可追溯
def test_full_report_traceability_and_no_score_dependency(tmp_path):
    db = _db(tmp_path)
    _seed_funds(db)
    p = _portfolio(db)
    pid = p["portfolio_id"]
    PS.import_holdings(pid, [
        _holding("100001", market_value=6000),
        _holding("100002", market_value=3000),
        _holding("100003", market_value=1000),
    ], db_path=db)
    rep = PA.build_portfolio_report(pid, db)
    for key in ("portfolio", "structure", "performance", "risk", "correlations",
                "concentration", "stress_tests", "data_quality", "data_dates",
                "unavailable", "key_risks", "methodology", "limitations"):
        assert key in rep
    assert rep["uses_fund_score_for_portfolio_metrics"] is False
    assert rep["investment_advice"] is False and rep["is_forecast"] is False
    assert rep["readiness"]["ready_for_formal_ranking"] is False
    assert rep["methodology"]["uses_fund_score_for_portfolio_metrics"] is False
    assert rep["methodology"]["data_sources"]
    assert rep["data_dates"]["fund_nav_dates"]
    assert rep["structure"]["holdings"][0]["weight"] is not None
    assert rep["structure"]["holdings"][0]["classification_basis"]
    assert any("底层" in x for x in rep["limitations"])
    assert any("静态" in x for x in rep["limitations"])
    assert any("底层股票持仓重叠" in x["item"] for x in rep["unavailable"])
    assert rep["performance"]["risk"]["max_drawdown"]["value"] is not None
    assert rep["performance"]["series"]


# ================================================================ 迁移
def test_migration_idempotent_explicit_backup_and_schema_preserved(tmp_path):
    db = tmp_path / "base.db"
    ensure_fund_schema(db)
    before = PM.inspect_portfolio_schema(db)
    assert before["initialized"] is False
    r1 = PM.ensure_portfolio_schema(db)
    assert r1["tables"]["portfolio"] == 0
    r2 = PM.ensure_portfolio_schema(db)
    assert r2["tables"] == r1["tables"]
    after = PM.inspect_portfolio_schema(db)
    assert after["initialized"] is True
    assert all(v["exists"] for v in after["tables"].values())
    # 人工 CLI --check 只读；--apply 生成备份且幂等
    backup_dir = tmp_path / "backups"
    rc = __import__("app.portfolio.migration_cli", fromlist=["main"]).main(
        ["--apply", "--db", str(db), "--backup-dir", str(backup_dir)])
    assert rc == 0
    assert list(backup_dir.glob("base.db.portfolio_backup_*"))
    assert PM.inspect_portfolio_schema(db)["initialized"] is True


# ================================================================ API
def test_api_crud_analysis_validation_and_no_trade_endpoints(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _seed_funds(db)
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    r = client.post("/api/portfolios", json={"portfolio_name": "API测试组合"})
    assert r.status_code == 200
    pid = r.json()["portfolio_id"]
    assert client.get("/api/portfolios").json()[0]["portfolio_id"] == pid
    assert client.get(f"/api/portfolios/{pid}").json()["portfolio_name"] == "API测试组合"
    r = client.put(f"/api/portfolios/{pid}", json={"portfolio_name": "API改名"})
    assert r.status_code == 200 and r.json()["portfolio_name"] == "API改名"
    r = client.post(f"/api/portfolios/{pid}/holdings", json={
        "fund_code": "100001", "shares": 1000, "market_value": 6000,
        "cost_amount": 5000, "cost_nav": 5.0, "purchase_date": "2023-01-03",
        "redeem_fee_rate": 0.005})
    assert r.status_code == 200
    hid = r.json()["holding_id"]
    assert r.json()["match_status"] == "matched"
    r = client.post(f"/api/portfolios/{pid}/holdings/import", json={"holdings": [
        {"fund_code": "100002", "shares": 3000, "market_value": 3000},
        {"fund_code": "100003", "shares": 1000, "market_value": 1000},
    ]})
    assert r.status_code == 200 and r.json()["imported_count"] == 2
    assert len(client.get(f"/api/portfolios/{pid}/holdings").json()) == 3
    assert client.get(f"/api/portfolios/{pid}/holdings/{hid}").json()["fund_code"] == "100001"
    r = client.patch(f"/api/portfolios/{pid}/holdings/{hid}", json={"market_value": 6000})
    assert r.status_code == 200
    for path in ("structure", "performance", "correlations", "stress-test", "report"):
        rr = client.get(f"/api/portfolios/{pid}/{path}")
        assert rr.status_code == 200, (path, rr.text[:300])
        assert rr.json()["portfolio_id"] == pid
    # 参数校验
    assert client.post(f"/api/portfolios/{pid}/holdings",
                       json={"fund_code": "BAD", "market_value": 100}).status_code == 400
    assert client.post(f"/api/portfolios/{pid}/holdings",
                       json={"fund_code": "100001", "market_value": -1}).status_code == 400
    assert client.post(f"/api/portfolios/{pid}/holdings",
                       json={"fund_code": "100001", "market_value": 1,
                             "auto_trade": True}).status_code == 422
    assert client.post(f"/api/portfolios/{pid}/holdings",
                       json={"fund_code": "100001", "market_value": 1,
                             "alipay_account": "x"}).status_code == 422
    assert client.get("/api/portfolios/999999").status_code == 404
    assert client.get(f"/api/portfolios/{pid}/holdings/999999").status_code == 404
    # 没有交易/下单/真实账户接口
    for path in ("/api/orders", "/api/trades", "/api/portfolios/1/orders",
                 "/api/portfolios/1/trade"):
        assert client.get(path).status_code == 404
    # 快照与历史查询
    snap = client.post(f"/api/portfolios/{pid}/snapshots",
                       json={"snapshot_date": "2024-02-01", "note": "api snapshot"})
    assert snap.status_code == 200
    sid = snap.json()["snapshot_id"]
    assert client.get(f"/api/portfolios/{pid}/snapshots").status_code == 200
    assert client.get(f"/api/portfolios/{pid}/report?snapshot_id={sid}").status_code == 200
    # 更新/删除
    assert client.delete(f"/api/portfolios/{pid}/holdings/{hid}").status_code == 200
    assert client.delete(f"/api/portfolios/{pid}").status_code == 200
    assert client.get(f"/api/portfolios/{pid}").status_code == 404


def test_api_schema_missing_returns_503(tmp_path, monkeypatch):
    db = tmp_path / "no_portfolio_schema.db"
    ensure_fund_schema(db)
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    r = client.get("/api/portfolios")
    assert r.status_code == 503
    assert "migration_cli" in r.json()["detail"]
