"""W25 全市场基金快照、8% 目标策略与决策 Agent 专项测试（离线夹具，无外网）。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.market_agent.agent import (  # noqa: E402
    answer_question,
    diagnose_holdings,
    lookup_fund,
    render_holdings_markdown,
)
from app.market_agent.market_analysis import (  # noqa: E402
    analyze_market,
    build_daily_brief,
    render_brief_markdown,
    save_brief_files,
)
from app.market_agent.store import (  # noqa: E402
    ensure_market_schema,
    get_fund_by_code,
    get_latest_snapshot,
    get_market_db_status,
    load_strategy_history,
    refresh_market_universe,
    save_strategy_history,
    search_funds,
    seed_strategy_history,
)
from app.market_agent.strategy import (  # noqa: E402
    CANDIDATES,
    DEFENSIVE_CODE,
    build_target_portfolio,
    build_target_weights,
    compute_signals,
    run_backtest_8pct,
)
from app.market_agent.utils import (  # noqa: E402
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    classify_trade_state,
    compute_performance_metrics,
    compute_total_return_index,
    format_pct,
    normalize_code,
    parse_dividend_text,
    parse_fee_rate,
    parse_percent_fraction,
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _universe_fixture() -> pd.DataFrame:
    rows = [
        ("110020", "YFD", "易方达沪深300ETF联接A", "指数型-股票", "YIFANGDA"),
        ("090010", "DC", "大成中证红利指数A", "指数型-股票", "DACHENG"),
        ("050025", "BS", "博时标普500ETF联接A", "QDII-指数", "BOSHI"),
        ("270042", "GF", "广发纳斯达克100ETF联接A", "QDII-指数", "GUANGFA"),
        ("000216", "HA", "华安黄金ETF联接A", "指数型-其他", "HUAAN"),
        ("000015", "HX", "华夏纯债A", "债券型-长债", "HUAXIA"),
        ("000001", "TEST", "测试混合A", "混合型-偏股", "CESHI"),
        ("000002", "TEST2", "测试债券A", "债券型-长债", "CESHI2"),
        ("000003", "TEST3", "测试指数A", "指数型-股票", "CESHI3"),
        ("999999", "DUP", "重复代码基金", "混合型-偏股", "CHONGFU"),
    ]
    return pd.DataFrame(rows, columns=["基金代码", "拼音缩写", "基金简称", "基金类型", "拼音全称"])


def _snapshot_fixture() -> pd.DataFrame:
    rows = [
        {
            "基金代码": "110020", "基金简称": "易方达沪深300ETF联接A",
            "2022-12-30-单位净值": 1.50, "2022-12-30-累计净值": 1.50,
            "2022-12-29-单位净值": 1.49, "2022-12-29-累计净值": 1.49,
            "日增长值": 0.01, "日增长率": 0.671, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.12%",
        },
        {
            "基金代码": "090010", "基金简称": "大成中证红利指数A",
            "2022-12-30-单位净值": 2.20, "2022-12-30-累计净值": 2.20,
            "2022-12-29-单位净值": 2.19, "2022-12-29-累计净值": 2.19,
            "日增长值": 0.01, "日增长率": 0.456, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.10%",
        },
        {
            "基金代码": "050025", "基金简称": "博时标普500ETF联接A",
            "2022-12-30-单位净值": 3.00, "2022-12-30-累计净值": 3.00,
            "2022-12-29-单位净值": 3.01, "2022-12-29-累计净值": 3.01,
            "日增长值": -0.01, "日增长率": -0.332, "申购状态": "暂停申购",
            "赎回状态": "开放赎回", "手续费": "---",
        },
        {
            "基金代码": "270042", "基金简称": "广发纳斯达克100ETF联接A",
            "2022-12-30-单位净值": 4.00, "2022-12-30-累计净值": 4.00,
            "2022-12-29-单位净值": 3.95, "2022-12-29-累计净值": 3.95,
            "日增长值": 0.05, "日增长率": 1.266, "申购状态": "限大额",
            "赎回状态": "开放赎回", "手续费": "0.13%",
        },
        {
            "基金代码": "000216", "基金简称": "华安黄金ETF联接A",
            "2022-12-30-单位净值": 1.20, "2022-12-30-累计净值": 1.20,
            "2022-12-29-单位净值": 1.20, "2022-12-29-累计净值": 1.20,
            "日增长值": 0.0, "日增长率": 0.0, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.06%",
        },
        {
            "基金代码": "000015", "基金简称": "华夏纯债A",
            "2022-12-30-单位净值": 1.10, "2022-12-30-累计净值": 1.30,
            "2022-12-29-单位净值": 1.099, "2022-12-29-累计净值": 1.299,
            "日增长值": 0.001, "日增长率": 0.091, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.08%",
        },
        {
            "基金代码": "000001", "基金简称": "测试混合A",
            "2022-12-30-单位净值": 1.30, "2022-12-30-累计净值": 1.30,
            "2022-12-29-单位净值": 1.27, "2022-12-29-累计净值": 1.27,
            "日增长值": 0.03, "日增长率": 2.362, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.15%",
        },
        {
            "基金代码": "000002", "基金简称": "测试债券A",
            "2022-12-30-单位净值": 1.01, "2022-12-30-累计净值": 1.01,
            "2022-12-29-单位净值": 1.0099, "2022-12-29-累计净值": 1.0099,
            "日增长值": 0.0001, "日增长率": 0.01, "申购状态": "暂停申购",
            "赎回状态": "暂停赎回", "手续费": "0.08%",
        },
        {
            "基金代码": "000003", "基金简称": "测试指数A",
            "2022-12-30-单位净值": 1.40, "2022-12-30-累计净值": 1.40,
            "2022-12-29-单位净值": 1.385, "2022-12-29-累计净值": 1.385,
            "日增长值": 0.015, "日增长率": 1.083, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.12%",
        },
        {
            "基金代码": "000004", "基金简称": "缺失净值基金",
            "2022-12-30-单位净值": "---", "2022-12-30-累计净值": "---",
            "2022-12-29-单位净值": "---", "2022-12-29-累计净值": "---",
            "日增长值": "---", "日增长率": "---", "申购状态": "---",
            "赎回状态": "---", "手续费": "---",
        },
        {
            "基金代码": "999999", "基金简称": "重复代码基金(差)",
            "2022-12-30-单位净值": "---", "2022-12-30-累计净值": "---",
            "2022-12-29-单位净值": "---", "2022-12-29-累计净值": "---",
            "日增长值": "---", "日增长率": "---", "申购状态": "---",
            "赎回状态": "---", "手续费": "---",
        },
        {
            "基金代码": "999999", "基金简称": "重复代码基金",
            "2022-12-30-单位净值": 1.00, "2022-12-30-累计净值": 1.00,
            "2022-12-29-单位净值": 0.99, "2022-12-29-累计净值": 0.99,
            "日增长值": 0.01, "日增长率": 1.01, "申购状态": "开放申购",
            "赎回状态": "开放赎回", "手续费": "0.10%",
        },
    ]
    return pd.DataFrame(rows)


def _business_days(start: str, end: str) -> list[str]:
    cur = date.fromisoformat(start)
    stop = date.fromisoformat(end)
    out = []
    while cur <= stop:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _synthetic_histories(days: list[str], reverse_after: int | None = None) -> dict[str, list[dict]]:
    """生成 6 只候选基金的合成总收益历史（先涨后跌用于触发趋势开关）。"""
    histories: dict[str, list[dict]] = {}
    for cand in CANDIDATES:
        code = cand["fund_code"]
        rows = []
        tri = 1.0
        for idx, day in enumerate(days):
            if idx > 0:
                if cand["defensive"]:
                    daily_ret = 0.00018
                else:
                    if reverse_after is not None and idx >= reverse_after:
                        daily_ret = -0.0020 if code in ("110020", "090010") else -0.0015
                    else:
                        daily_ret = 0.0012 if code in ("110020", "090010") else 0.0010
                tri *= 1.0 + daily_ret
            rows.append({
                "trade_date": day,
                "unit_nav": round(tri, 6),
                "acc_nav": None,
                "dividend_per_share": 0.0,
                "total_return_index": round(tri, 8),
                "source": "synthetic_test",
            })
        histories[code] = rows
    return histories


def _seed_market_db(db_path: Path, days: list[str], reverse_after: int | None = None) -> dict[str, list[dict]]:
    refresh_market_universe(
        db_path,
        fetch_fn=lambda: {"universe": _universe_fixture(), "snapshot": _snapshot_fixture()},
        fetched_at="2026-12-30T10:00:00+08:00",
    )
    histories = _synthetic_histories(days, reverse_after=reverse_after)
    meta = [
        {
            "fund_code": c["fund_code"], "fund_name": c["fund_name"],
            "asset_class": c["asset_class"], "role": c["role"],
            "base_weight": c["base_weight"], "source": "synthetic_test",
        }
        for c in CANDIDATES
    ]
    save_strategy_history(db_path, histories, meta, fetched_at="2026-12-30T10:00:00+08:00")
    return histories


# ---------------------------------------------------------------------------
# 通用工具测试
# ---------------------------------------------------------------------------

def test_utils_normalization_and_total_return_index():
    assert normalize_code("15") == "000015"
    assert normalize_code(110020) == "110020"
    assert normalize_code("110020.0") == "110020"
    assert normalize_code("abc") is None
    assert classify_trade_state("开放申购") == "open"
    assert classify_trade_state("限大额") == "limited"
    assert classify_trade_state("暂停申购") == "suspended"
    assert classify_trade_state("---") == "unknown"
    assert parse_percent_fraction("0.39%") == pytest.approx(0.0039)
    assert parse_percent_fraction(4.72) == pytest.approx(0.0472)
    assert parse_fee_rate("0.15%") == pytest.approx(0.0015)
    assert parse_fee_rate("免费") == 0.0
    assert parse_dividend_text("每10份派现金0.2100元") == pytest.approx(0.021)
    # 分红再投总收益指数：d3 除息 0.05，净值 1.05 -> 收益因子 (1.05+0.05)/1.10 = 1.0
    rows = compute_total_return_index(
        {"2024-01-01": 1.0, "2024-01-02": 1.1, "2024-01-03": 1.05},
        {"2024-01-03": 0.05},
    )
    assert [round(r["total_return_index"], 6) for r in rows] == [1.0, 1.1, 1.1]
    assert rows[-1]["dividend_per_share"] == pytest.approx(0.05)
    # 分红日期非净值日时归入其后首个净值日
    rows2 = compute_total_return_index(
        {"2024-01-01": 1.0, "2024-01-05": 1.0}, {"2024-01-03": 0.02}
    )
    assert rows2[-1]["total_return_index"] == pytest.approx(1.02)
    with pytest.raises(MarketAgentError):
        compute_total_return_index({})


def test_performance_metrics_basic():
    dates = ["2020-01-01", "2020-12-31", "2021-12-31"]
    equity = [1.0, 1.10, 1.122]
    m = compute_performance_metrics(dates, equity, rf=0.0)
    assert m["total_return"] == pytest.approx(0.122)
    assert m["cagr"] == pytest.approx(0.0593, abs=1e-3)
    assert m["max_drawdown"] == 0.0
    assert "2020" in m["yearly_returns"] and m["yearly_returns"]["2020"] == pytest.approx(0.10)
    assert m["yearly_returns"]["2021"] == pytest.approx(0.02)
    m2 = compute_performance_metrics(["2020-01-01", "2020-01-02", "2020-01-03"], [1.0, 1.2, 0.9])
    assert m2["max_drawdown"] == pytest.approx(-0.25)
    with pytest.raises(MarketAgentError):
        compute_performance_metrics(["2020-01-01"], [1.0])


# ---------------------------------------------------------------------------
# 市场快照库测试
# ---------------------------------------------------------------------------

def test_refresh_market_universe_schema_merge_and_idempotency(tmp_path):
    db_path = tmp_path / "market_agent.db"
    ensure_market_schema(db_path)
    ensure_market_schema(db_path)
    res = refresh_market_universe(
        db_path,
        fetch_fn=lambda: (_universe_fixture(), _snapshot_fixture()),
        fetched_at="2026-12-30T10:00:00+08:00",
    )
    assert res["snapshot_date"] == "2022-12-30"
    assert res["universe_total"] == 10
    assert res["snapshot_total"] == 11
    meta = res["meta"]
    assert meta["raw_count"] == 12
    assert meta["duplicates_dropped"] == 1
    stats = res["stats"]
    # 重复 999999 保留信息更完整的行
    assert stats["valid_nav_count"] == 10
    assert stats["up_count"] == 8
    assert stats["down_count"] == 1
    assert stats["flat_count"] == 1
    assert stats["unknown_return_count"] == 1
    assert stats["purchase_state_counts"] == {"open": 7, "limited": 1, "suspended": 2, "unknown": 1}
    assert stats["redeem_state_counts"] == {"open": 9, "limited": 0, "suspended": 1, "unknown": 1}
    type_map = {t["fund_type"]: t for t in stats["type_summary"]}
    assert type_map["指数型-股票"]["fund_count"] == 3
    assert type_map["指数型-股票"]["median_return"] > 0
    # 快照缺失类型的代码（000004 不在 universe 夹具中）保留为 unknown
    assert type_map["unknown"]["fund_count"] == 1
    assert type_map["QDII-指数"]["fund_count"] == 2
    # 幂等重复刷新不产生重复行
    refresh_market_universe(
        db_path,
        fetch_fn=lambda: (_universe_fixture(), _snapshot_fixture()),
        fetched_at="2026-12-30T10:05:00+08:00",
    )
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM market_nav_snapshot").fetchone()[0] == 11
        assert conn.execute("SELECT COUNT(*) FROM market_universe_snapshots").fetchone()[0] == 1
        # universe 10 只 + 仅在快照中出现的 000004
        assert conn.execute("SELECT COUNT(*) FROM market_universe").fetchone()[0] == 11
    finally:
        conn.close()
    snap = get_latest_snapshot(db_path)
    assert snap["snapshot_date"] == "2022-12-30"
    assert snap["universe_total"] == 10
    fund = get_fund_by_code(db_path, "110020")
    assert fund["fund_name"] == "易方达沪深300ETF联接A"
    assert fund["unit_nav"] == pytest.approx(1.50)
    assert fund["purchase_state"] == "open"
    assert fund["fee_rate"] == pytest.approx(0.0012)
    dup = get_fund_by_code(db_path, "999999")
    assert dup["unit_nav"] == pytest.approx(1.00)
    assert dup["fund_name"] == "重复代码基金"
    # 搜索与状态筛选
    assert len(search_funds(db_path, query="高盛", limit=5)) == 0
    hits = search_funds(db_path, query="纳斯达克", limit=5)
    assert hits and hits[0]["fund_code"] == "270042"
    limited = search_funds(db_path, purchase_state="limited", limit=5)
    assert [x["fund_code"] for x in limited] == ["270042"]
    status = get_market_db_status(db_path)
    assert status["exists"] and status["has_snapshot"] and status["universe_count"] == 11


def test_market_store_refuses_formal_db_path(tmp_path):
    formal_like = tmp_path / "fund_agent.db"
    with pytest.raises(MarketAgentError):
        refresh_market_universe(
            formal_like,
            fetch_fn=lambda: (_universe_fixture(), _snapshot_fixture()),
        )
    assert not formal_like.exists()
    with pytest.raises(MarketAgentError):
        ensure_market_schema(formal_like)


def test_market_analysis_brief_and_files(tmp_path):
    db_path = tmp_path / "market_agent.db"
    days = _business_days("2018-01-01", "2022-12-30")
    _seed_market_db(db_path, days, reverse_after=len(days) - 120)
    analysis = analyze_market(
        db_path, formal_db_path=tmp_path / "missing_formal.db",
        min_type_return_count=1,
    )
    assert analysis["available"]
    assert analysis["snapshot_date"] == "2022-12-30"
    assert analysis["regime"] in ("risk_on", "neutral", "risk_off")
    assert analysis["breadth"]["return_count"] == 10
    assert analysis["trade_status"]["purchase_allowed_count"] == 8
    assert analysis["leaders"]
    brief = build_daily_brief(
        db_path, formal_db_path=tmp_path / "missing_formal.db",
        brief_date="2022-12-30", save_to_db=True,
    )
    md = brief["markdown"]
    assert "市场分析与决策研究简报" in md
    assert "8%目标" in md
    assert "research_only=True" in md
    assert "不构成任何正式投资建议" in md
    assert brief["saved"]
    out = save_brief_files(brief, tmp_path / "out")
    assert Path(out["markdown"]).exists() and Path(out["json"]).exists()
    payload = json.loads(Path(out["json"]).read_text(encoding="utf-8"))
    assert payload["research_only"] is True
    assert payload["is_formal_advice"] is False
    json.dumps(payload, ensure_ascii=False, allow_nan=False)
    # 无空快照时返回明确提示
    empty_db = tmp_path / "empty.db"
    ensure_market_schema(empty_db)
    empty_analysis = analyze_market(empty_db, formal_db_path=tmp_path / "missing_formal.db")
    assert empty_analysis["available"] is False
    assert "refresh-universe" in empty_analysis["message"]


# ---------------------------------------------------------------------------
# 8% 策略测试
# ---------------------------------------------------------------------------

def test_strategy_signals_target_weights_and_no_lookahead():
    days = _business_days("2020-01-01", "2022-06-30")
    reverse_after = len(days) - 180
    histories = _synthetic_histories(days, reverse_after=reverse_after)
    full_signals = compute_signals(histories)
    assert len(full_signals) == 6
    by_code = {s["fund_code"]: s for s in full_signals}
    assert by_code[DEFENSIVE_CODE]["active"] is True
    # 截止上涨末期的信号不应受后续下跌数据影响
    cutoff = days[reverse_after - 60]
    hist_cut = {c: [r for r in rows if r["trade_date"] <= cutoff] for c, rows in histories.items()}
    cut_signals = compute_signals(hist_cut, as_of=cutoff)
    full_at_cut = compute_signals(histories, as_of=cutoff)
    for s1, s2 in zip(cut_signals, full_at_cut):
        assert s1["fund_code"] == s2["fund_code"]
        assert s1["active"] == s2["active"]
        assert s1["ma200"] == s2["ma200"]
    # 上涨阶段风险资产趋势有效；末尾风险资产趋势失效
    assert any(s["active"] for s in cut_signals if not s["defensive"])
    assert all(not s["active"] for s in full_signals if not s["defensive"])
    w_all_off = build_target_weights(full_signals)
    assert w_all_off[DEFENSIVE_CODE] == pytest.approx(1.0)
    assert sum(w_all_off.values()) == pytest.approx(1.0)
    # 上涨阶段信号下目标权重合计为 1，且仅含基准权重
    w_up = build_target_weights(cut_signals)
    assert sum(w_up.values()) == pytest.approx(1.0)
    # 单只 risk 失效时仓位转入债券
    signals = [
        {"fund_code": "110020", "active": False, "defensive": False},
        {"fund_code": "090010", "active": True, "defensive": False},
        {"fund_code": "050025", "active": False, "defensive": False},
        {"fund_code": "270042", "active": False, "defensive": False},
        {"fund_code": "000216", "active": False, "defensive": False},
        {"fund_code": DEFENSIVE_CODE, "active": True, "defensive": True},
    ]
    w = build_target_weights(signals)
    assert w["090010"] == pytest.approx(0.10)
    assert w[DEFENSIVE_CODE] == pytest.approx(0.90)
    # 未来数据变化不影响截止日的回测结果
    res_full = run_backtest_8pct(
        histories=histories, market_db_path=None, end_date=cutoff,
        include_curve=True, with_benchmarks=False, with_cost_sensitivity=False,
    )
    hist_future_changed = {c: [dict(r) for r in rows] for c, rows in histories.items()}
    for rows in hist_future_changed.values():
        for r in rows:
            if r["trade_date"] > cutoff:
                r["total_return_index"] = r["total_return_index"] * 10.0
    res_changed = run_backtest_8pct(
        histories=hist_future_changed, market_db_path=None, end_date=cutoff,
        include_curve=False, with_benchmarks=False, with_cost_sensitivity=False,
    )
    assert res_full["metrics"]["cagr"] == pytest.approx(res_changed["metrics"]["cagr"])
    assert res_full["metrics"]["total_return"] == pytest.approx(res_changed["metrics"]["total_return"])
    assert res_full["equity_curve"][-1]["equity"] == pytest.approx(
        res_changed["metrics"]["total_return"] + 1.0)


def test_strategy_backtest_costs_target_and_fail_closed(tmp_path):
    db_path = tmp_path / "market_agent.db"
    days = _business_days("2018-01-01", "2022-12-30")
    histories = _seed_market_db(db_path, days, reverse_after=len(days) - 150)
    res0 = run_backtest_8pct(
        histories=histories, market_db_path=db_path,
        cost_oneway=0.0, include_curve=True, with_cost_sensitivity=True,
    )
    res2 = run_backtest_8pct(
        histories=histories, market_db_path=db_path,
        cost_oneway=0.002, include_curve=False, with_benchmarks=True,
    )
    m = res2["metrics"]
    assert res2["start_date"] == days[0]
    assert res2["end_date"] == days[-1]
    assert m["cagr"] < res0["metrics"]["cagr"]
    assert m["turnover_per_year"] > 0
    assert m["rebalance_count"] > 0
    assert m["target_annual_return"] == pytest.approx(0.08)
    assert set(res2["cost_sensitivity"]) == {"0.000", "0.001", "0.002", "0.003", "0.005"}
    assert res2["cost_sensitivity"]["0.000"]["cagr"] == pytest.approx(res0["metrics"]["cagr"])
    assert "static_60_40" in res2["benchmarks"] and "csi300_100" in res2["benchmarks"]
    assert res2["research_only"] is True and res2["is_formal_advice"] is False
    target = res2["target_portfolio"]
    assert target["available"] is True
    assert sum(target["target_weights"].values()) == pytest.approx(1.0)
    assert len(target["constituents"]) == 6
    by_code = {c["fund_code"]: c for c in target["constituents"]}
    # 合成数据末尾风险资产全部跌破 MA200 -> 目标 100% 债券
    assert by_code[DEFENSIVE_CODE]["target_weight"] == pytest.approx(1.0)
    assert by_code[DEFENSIVE_CODE]["purchase_status"] == "开放申购"
    # 快照暂停申购的候选产生可执行性提示
    assert any("050025" in w for w in target["warnings"])
    json.dumps(res2, ensure_ascii=False, allow_nan=False)
    # 缺少候选历史 fail-closed
    broken = dict(histories)
    broken.pop("000216")
    with pytest.raises(MarketAgentError):
        run_backtest_8pct(histories=broken, market_db_path=None, include_curve=False)
    with pytest.raises(MarketAgentError):
        run_backtest_8pct(histories={}, market_db_path=None, include_curve=False)
    with pytest.raises(MarketAgentError):
        run_backtest_8pct(
            histories=histories, market_db_path=None, cost_oneway=-0.1,
            include_curve=False,
        )


def test_seed_strategy_history_formal_readonly_and_injected_fetch(tmp_path):
    market_db = tmp_path / "market_agent.db"
    formal_db = tmp_path / "fake_formal.db"
    conn = sqlite3.connect(formal_db)
    try:
        conn.executescript(
            """
            CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_name TEXT, fund_type_l1 TEXT, fund_type_l2 TEXT, lifecycle_status TEXT);
            CREATE TABLE fund_share_classes (share_class_id INTEGER PRIMARY KEY, fund_id INTEGER, share_class_code TEXT, share_class_name TEXT, is_primary INTEGER);
            CREATE TABLE fund_nav_daily (share_class_id INTEGER, nav_date TEXT, nav_kind TEXT, unit_nav REAL, acc_nav REAL, nav_status TEXT);
            CREATE TABLE fund_dividends (dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER, ex_date TEXT, cash_per_share REAL);
            """
        )
        conn.execute("INSERT INTO fund_master VALUES (1, '易方达沪深300ETF联接', '指数型', NULL, 'active')")
        conn.execute("INSERT INTO fund_share_classes VALUES (1, 1, '110020', '易方达沪深300ETF联接A', 1)")
        days = _business_days("2021-01-01", "2021-12-31")
        for idx, day in enumerate(days):
            conn.execute(
                "INSERT INTO fund_nav_daily VALUES (1, ?, 'net_value', ?, ?, 'normal')",
                (day, round(1.0 + idx * 0.001, 6), round(1.0 + idx * 0.001, 6)),
            )
        conn.execute("INSERT INTO fund_dividends VALUES (1, 1, ?, 0.05)", (days[50],))
        conn.commit()
    finally:
        conn.close()
    formal_before = _sha(formal_db)
    fetch_calls: list[str] = []

    def fake_fetch(code: str):
        fetch_calls.append(code)
        days = _business_days("2021-01-01", "2021-12-31")
        nav_rows = [
            {"净值日期": d, "单位净值": round(1.0 + i * 0.0005, 6), "日增长率": 0.05}
            for i, d in enumerate(days)
        ]
        div_rows = [{"除息日": days[30], "每10份分红": "每10份派现金0.1000元"}]
        return nav_rows, div_rows

    summary = seed_strategy_history(
        market_db, formal_db, fetch_fn=fake_fetch, fetch_missing=True,
        now="2026-12-30T10:00:00+08:00",
    )
    assert summary["fund_codes"] == 6
    assert summary["errors"] == []
    assert "110020" not in fetch_calls
    assert set(fetch_calls) == {"090010", "050025", "270042", "000216", "000015"}
    assert _sha(formal_db) == formal_before
    meta, histories = load_strategy_history(market_db)
    assert len(meta) == 6 and len(histories) == 6
    assert histories["110020"][0]["source"] == "formal_fund_agent_db"
    assert histories["110020"][0]["total_return_index"] == pytest.approx(1.0)
    # 除息日当天总收益指数应体现分红再投：nav_t + 0.05
    div_row = next(r for r in histories["110020"] if r["dividend_per_share"] > 0)
    assert div_row["dividend_per_share"] == pytest.approx(0.05)
    fetched_rows = histories["090010"]
    assert fetched_rows[0]["source"] == "injected_fetch_fn"
    div_idx = next(i for i, r in enumerate(fetched_rows) if r["dividend_per_share"] > 0)
    prev_nav = fetched_rows[div_idx - 1]["unit_nav"]
    cur_nav = fetched_rows[div_idx]["unit_nav"]
    expected_factor = (cur_nav + 0.01) / prev_nav
    actual_factor = fetched_rows[div_idx]["total_return_index"] / fetched_rows[div_idx - 1]["total_return_index"]
    assert actual_factor == pytest.approx(expected_factor, rel=1e-6)


# ---------------------------------------------------------------------------
# Agent 问答与持仓诊断
# ---------------------------------------------------------------------------

def test_agent_question_routing_and_holdings_diagnosis(tmp_path):
    db_path = tmp_path / "market_agent.db"
    formal_missing = tmp_path / "missing_formal.db"
    days = _business_days("2018-01-01", "2022-12-30")
    _seed_market_db(db_path, days, reverse_after=len(days) - 120)

    q_market = answer_question(
        "今天市场什么状态？哪些类型涨得好？",
        market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_market["intent"] == "market"
    assert q_market["research_only"] is True and q_market["is_formal_advice"] is False
    assert "研究沙盒输出" in q_market["answer"]
    assert "上涨" in q_market["answer"]

    q_cov = answer_question(
        "全市场覆盖多少只基金？", market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_cov["intent"] == "market_coverage"
    assert "10" in q_cov["answer"]

    q_strategy = answer_question(
        "8% 策略怎么配置？回测和回撤如何？",
        market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_strategy["intent"] == "strategy"
    assert "年化收益" in q_strategy["answer"]
    assert q_strategy["data"]["metrics"]["target_annual_return"] == pytest.approx(0.08)
    assert sum(q_strategy["data"]["target_portfolio"]["target_weights"].values()) == pytest.approx(1.0)

    q_code = answer_question(
        "查一下 110020 的最新净值和申赎状态",
        market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_code["intent"] == "fund_lookup"
    assert q_code["data"]["found"] is True
    assert "易方达沪深300ETF联接A" in q_code["answer"]
    assert "1.5" in q_code["answer"]

    q_missing_code = answer_question(
        "查一下 888888", market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_missing_code["intent"] == "fund_lookup"
    assert q_missing_code["data"]["found"] is False

    q_help = answer_question(
        "你好", market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_help["intent"] in ("brief_summary", "help")
    assert "可继续询问" in q_help["answer"] or "请输入问题" in q_help["answer"]

    q_hold = answer_question(
        "我的持仓偏离多少？",
        market_db_path=db_path, formal_db_path=formal_missing,
        holdings={"110020": 0.5, DEFENSIVE_CODE: 0.5},
    )
    assert q_hold["intent"] == "holdings_diagnosis"
    diag = q_hold["data"]
    assert diag["available"] is True
    assert len(diag["deviation_rows"]) == 2
    rows = {r["fund_code"]: r for r in diag["deviation_rows"]}
    assert rows["110020"]["flag"] == "目标外持仓"
    assert rows[DEFENSIVE_CODE]["flag"] == "低于目标"
    assert sum(diag["holdings"].values()) == pytest.approx(1.0)
    # 字符串宽松解析（PowerShell 去引号场景）
    diag_str = diagnose_holdings(
        "{110020:0.5,000015:0.5}",
        market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert diag_str["holdings"]["110020"] == pytest.approx(0.5)
    # 列表格式 + 未知代码
    diag_list = diagnose_holdings(
        [{"fund_code": "110020", "weight": 700}, {"code": "777777", "weight": 300}],
        market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert diag_list["holdings"]["110020"] == pytest.approx(0.7)
    assert "777777" in diag_list["unknown_codes"]
    assert any("777777" in w for w in diag_list["warnings"])
    md = render_holdings_markdown(diag_list)
    assert "research_only=True" in md
    # 无持仓时提示输入
    q_hold_help = answer_question(
        "帮我诊断持仓", market_db_path=db_path, formal_db_path=formal_missing,
    )
    assert q_hold_help["intent"] == "holdings_help"
    # 全部结果可严格 JSON 序列化
    for item in (q_market, q_cov, q_strategy, q_code, q_hold, q_hold_help):
        json.dumps(item, ensure_ascii=False, allow_nan=False)


def test_target_portfolio_without_history_and_lookup_name(tmp_path):
    db_path = tmp_path / "empty_market.db"
    ensure_market_schema(db_path)
    refresh_market_universe(
        db_path,
        fetch_fn=lambda: (_universe_fixture(), _snapshot_fixture()),
    )
    target = build_target_portfolio(db_path, formal_db_path=tmp_path / "missing.db")
    assert target["available"] is False
    res = lookup_fund("纳斯达克", market_db_path=db_path, formal_db_path=tmp_path / "missing.db")
    assert res["found"] is True and res["mode"] == "name_search"
    assert any(m["fund_code"] == "270042" for m in res["matches"])
    with pytest.raises(MarketAgentError):
        diagnose_holdings("not-json", market_db_path=db_path)
    with pytest.raises(MarketAgentError):
        diagnose_holdings({}, market_db_path=db_path)


# ---------------------------------------------------------------------------
# 看板页面 14 测试（静态 + AppTest，使用临时库，不访问外网）
# ---------------------------------------------------------------------------

def test_dashboard_page14_static_and_apptest_render(tmp_path, monkeypatch):
    import py_compile
    page = ROOT / "dashboard" / "pages" / "14_市场分析与决策Agent.py"
    assert page.is_file()
    py_compile.compile(str(page), doraise=True)
    text = page.read_text(encoding="utf-8")
    for needed in (
        "市场分析与决策 Agent", "研究沙盒", "不构成任何正式投资建议",
        "research_only=True", "is_formal_advice=False", "report_gate_dict",
        "刷新全市场快照", "刷新策略候选历史", "运行 Agent 问答", "仅做持仓诊断",
        "全市场基金快照", "目标配置", "持仓 JSON",
    ):
        assert needed in text, needed
    assert "8%" in text and "目标" in text
    assert "init_db" not in text

    market_db = tmp_path / "market_agent.db"
    days = _business_days("2018-01-01", "2022-12-30")
    _seed_market_db(market_db, days, reverse_after=len(days) - 120)
    formal_missing = tmp_path / "missing_formal.db"
    monkeypatch.setenv("MARKET_AGENT_DB_PATH", str(market_db))
    monkeypatch.setenv("FUND_AGENT_DB_PATH", str(formal_missing))

    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(page), default_timeout=90)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]
    titles = [t.value for t in at.title]
    assert any("市场分析与决策 Agent" in t for t in titles)
    metric_labels = [m.label for m in at.metric]
    assert "全市场基金清单" in metric_labels
    assert "历史年化收益 CAGR" in metric_labels
    labels = {m.label: m.value for m in at.metric}
    assert labels["全市场基金清单"] == "10 只"
    assert labels["净值快照覆盖"] == "11 只"
    # 页面不应写入正式库；临时市场库仍可读
    assert formal_missing.exists() is False
    status = get_market_db_status(market_db)
    assert status["has_snapshot"]
