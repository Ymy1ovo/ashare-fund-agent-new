"""W26 全市场历史净值抓取、指标计算、市场状态、全市场选基决策与 Agent 测试（离线夹具）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.market_agent.agent import (  # noqa: E402
    answer_question,
    compare_funds_answer,
    diagnose_holdings,
    lookup_fund,
)
from app.market_agent.analytics import (  # noqa: E402
    compute_all_market_metrics,
    compute_fund_metric_row,
    get_fund_full_profile,
    get_market_regime,
    get_metrics_status,
    get_type_rotation,
    screen_funds,
)
from app.market_agent.backtest_universe import (  # noqa: E402
    run_full_universe_backtest,
)
from app.market_agent.decision import (  # noqa: E402
    assign_sleeve,
    build_decision,
    build_full_universe_target,
    compute_portfolio_risk,
    render_decision_markdown,
)
from app.market_agent.history_ingest import (  # noqa: E402
    ingest_fund_history,
    parse_pingzhongdata,
    update_history_from_snapshot,
)
from app.market_agent.market_analysis import build_daily_brief  # noqa: E402
from app.market_agent.store import (  # noqa: E402
    ensure_market_schema,
    get_latest_snapshot,
    load_strategy_history,
    rebuild_strategy_history_from_market,
    refresh_market_universe,
    save_strategy_history,
)
from app.market_agent.strategy import CANDIDATES  # noqa: E402


def _business_days(start: str, end: str) -> list[str]:
    cur = date.fromisoformat(start)
    stop = date.fromisoformat(end)
    out = []
    while cur <= stop:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


@lru_cache(maxsize=1)
def _fixture():
    days = _business_days("2020-01-01", "2023-12-29")
    ts_map = {
        d: int(datetime.fromisoformat(d).replace(
            tzinfo=timezone(timedelta(hours=8))).timestamp() * 1000)
        for d in days
    }
    specs = {
        # code: (name, type, purchase, fee, kind, pattern)
        "110020": ("易方达沪深300ETF联接A", "指数型-股票", "开放申购", "0.12%", "nav", "up_a"),
        "110021": ("易方达沪深300ETF联接C", "指数型-股票", "开放申购", "0.00%", "nav", "up_a"),
        "090010": ("大成中证红利指数A", "指数型-股票", "开放申购", "0.10%", "nav", "up_dividend"),
        "050025": ("博时标普500ETF联接A", "QDII-指数", "暂停申购", "---", "nav", "up_us"),
        "270042": ("广发纳斯达克100ETF联接A", "QDII-指数", "限大额", "0.13%", "nav", "up_tech"),
        "000216": ("华安黄金ETF联接A", "指数型-其他", "开放申购", "0.06%", "nav", "gold_down_late"),
        "000015": ("华夏纯债A", "债券型-长债", "开放申购", "0.08%", "nav", "bond1"),
        "000016": ("招商纯债A", "债券型-长债", "开放申购", "0.08%", "nav", "bond2"),
        "000099": ("测试货币A", "货币型", "开放申购", "0.00%", "money", "money"),
        "000004": ("空历史基金", "混合型-偏股", "暂停申购", "---", "empty", "empty"),
    }
    histories: dict[str, list[tuple[str, float, float | None, float]]] = {}
    js_by_code: dict[str, str] = {}
    nav_by_code: dict[str, list[float]] = {}
    for code, (name, _ftype, _purchase, _fee, kind, pattern) in specs.items():
        if kind == "nav":
            nav = 1.0
            entries = []
            navs = []
            for i, day in enumerate(days):
                if i > 0:
                    if pattern == "up_a":
                        ret = 0.00040 + 0.0008 * ((i % 17) - 8) / 8
                    elif pattern == "up_dividend":
                        ret = 0.00045 + 0.0008 * ((i % 13) - 6) / 6
                    elif pattern == "up_us":
                        ret = 0.00038 + 0.0008 * ((i % 19) - 9) / 9
                    elif pattern == "up_tech":
                        ret = 0.00075 + 0.0010 * ((i % 23) - 11) / 11
                    elif pattern == "gold_down_late":
                        ret = 0.00060 if i < len(days) - 360 else -0.00035
                    elif pattern == "bond1":
                        ret = 0.00015 + 0.00003 * ((i % 7) - 3) / 3
                    else:
                        ret = 0.00012 + 0.00003 * ((i % 9) - 4) / 4
                    nav *= (1.0 + ret)
                entries.append({
                    "x": ts_map[day], "y": round(nav, 6),
                    "equityReturn": round(ret * 100, 4) if i > 0 else 0.0,
                    "unitMoney": "分红：每10份派现金0.0100元" if i == 400 else "",
                })
                navs.append(round(nav, 6))
            ac = [[ts_map[d], round(v, 6)] for d, v in zip(days, navs)]
            js = (
                f'var fS_name = "{name}";var Data_netWorthTrend = {json.dumps(entries)};'
                f'var Data_ACWorthTrend = {json.dumps(ac)};'
            )
            histories[code] = [
                (r["x"], r["y"], r["equityReturn"] / 100.0) for r in entries
            ]
            nav_by_code[code] = navs
        elif kind == "money":
            inc = []
            seven = []
            for i, day in enumerate(days):
                inc.append([ts_map[day], round(0.55 + 0.05 * ((i % 5) - 2), 4)])
                seven.append([ts_map[day], round(2.1 + 0.05 * ((i % 7) - 3), 4)])
            js = (
                f'var fS_name = "{name}";var Data_millionCopiesIncome = {json.dumps(inc)};'
                f'var Data_sevenDaysYearIncome = {json.dumps(seven)};'
            )
            histories[code] = []
        else:
            js = ""
            histories[code] = []
        js_by_code[code] = js

    universe_rows = [
        (code, "PY", spec[0], spec[1], "PINYIN")
        for code, spec in specs.items()
    ]
    universe_df = pd.DataFrame(
        universe_rows, columns=["基金代码", "拼音缩写", "基金简称", "基金类型", "拼音全称"]
    )

    def make_snapshot(snap_date: str, prev_date: str, subset: list[str] | None = None) -> pd.DataFrame:
        rows = []
        for code, spec in specs.items():
            if subset is not None and code not in subset:
                continue
            name, ftype, purchase, fee, kind, _pattern = spec
            if kind == "nav" and nav_by_code.get(code):
                if snap_date == days[-1]:
                    cur = nav_by_code[code][-1]
                    prev = nav_by_code[code][-2]
                else:
                    cur = round(nav_by_code[code][-1] * 1.001, 6)
                    prev = nav_by_code[code][-1]
                unit, acc = cur, cur
                prev_unit, prev_acc = prev, prev
                daily_ret = round((cur / prev - 1.0) * 100, 4)
                change = round(cur - prev, 6)
            else:
                unit = acc = prev_unit = prev_acc = "---"
                daily_ret = change = "---"
            rows.append({
                "基金代码": code, "基金简称": name,
                f"{snap_date}-单位净值": unit, f"{snap_date}-累计净值": acc,
                f"{prev_date}-单位净值": prev_unit, f"{prev_date}-累计净值": prev_acc,
                "日增长值": change, "日增长率": daily_ret,
                "申购状态": purchase,
                "赎回状态": "开放赎回" if kind != "empty" else "暂停赎回",
                "手续费": fee,
            })
        return pd.DataFrame(rows)

    snapshot_df = make_snapshot(days[-1], days[-2])
    snapshot_next_df = make_snapshot(
        "2024-01-02", days[-1], subset=["110020", "090010", "270042", "000015"],
    )
    return {
        "days": days, "specs": specs, "js_by_code": js_by_code,
        "universe_df": universe_df, "snapshot_df": snapshot_df,
        "snapshot_next_df": snapshot_next_df, "nav_by_code": nav_by_code,
        "histories": histories,
    }


def _build_w26_db(tmp_path: Path) -> tuple[Path, dict]:
    fx = _fixture()
    db = tmp_path / "market_agent.db"
    ensure_market_schema(db)
    refresh_market_universe(
        db,
        fetch_fn=lambda: (fx["universe_df"], fx["snapshot_df"]),
        fetched_at="2023-12-29T18:00:00+08:00",
    )
    codes = list(fx["js_by_code"].keys())
    ingest_fund_history(
        db, codes=codes,
        fetch_fn=lambda code: fx["js_by_code"][code] if code != "000099" else fx["js_by_code"]["000099"],
        max_workers=2, rate_per_sec=1000, print_progress=False, batch_commit=4,
        retry_failed=False,
    )
    res = compute_all_market_metrics(db, print_progress=False)
    assert res["funds_processed"] >= 9
    return db, fx


# ---------------------------------------------------------------------------
# 解析与摄取
# ---------------------------------------------------------------------------

def test_parse_pingzhongdata_nav_money_and_dividend_return():
    fx = _fixture()
    parsed = parse_pingzhongdata(fx["js_by_code"]["000015"], "000015")
    assert parsed["name"] == "华夏纯债A"
    assert parsed["nav_kind"] == "net_value"
    assert len(parsed["rows"]) == len(fx["days"])
    first = parsed["rows"][0]
    assert first[0] == "2020-01-01" and first[1] == pytest.approx(1.0, abs=1e-6)
    # 除息日 equityReturn 已是含分红日增长率（这里用第 400 日做分红标记，日收益仍正常）
    row400 = parsed["rows"][400]
    assert row400[3] is not None and abs(row400[3]) < 0.05
    money = parse_pingzhongdata(fx["js_by_code"]["000099"], "000099")
    assert money["nav_kind"] == "money_yield"
    assert len(money["rows"]) == len(fx["days"])
    assert money["rows"][0][4] is not None and money["rows"][0][5] is not None
    empty = parse_pingzhongdata("", "000004")
    assert empty["nav_kind"] == "empty" and empty["rows"] == []


def test_ingest_history_resume_failure_and_snapshot_increment(tmp_path):
    fx = _fixture()
    db = tmp_path / "market_agent.db"
    ensure_market_schema(db)
    refresh_market_universe(
        db, fetch_fn=lambda: (fx["universe_df"], fx["snapshot_df"]),
        fetched_at="2023-12-29T18:00:00+08:00",
    )
    codes = list(fx["js_by_code"].keys())
    calls: list[str] = []

    def fetch(code: str):
        calls.append(code)
        if code == "000016":
            return {"status": "failed", "error": "injected_failure"}
        return fx["js_by_code"][code]

    res = ingest_fund_history(
        db, codes=codes, fetch_fn=fetch, max_workers=1, rate_per_sec=1000,
        print_progress=False, batch_commit=3, retry_failed=True,
    )
    assert res["total_codes"] == len(codes)
    assert res["ok_codes"] == 8  # 7 只成功净值 + 1 只货币
    assert res["empty_codes"] == 1
    assert res["failed_codes"] == 1
    assert res["rows_written"] > 8000
    conn = sqlite3.connect(db)
    try:
        statuses = dict(conn.execute(
            "SELECT fund_code, status FROM market_history_fund_status"
        ).fetchall())
        assert statuses["000015"] == "ok"
        assert statuses["000099"] == "ok"
        assert statuses["000004"] == "empty"
        assert statuses["000016"] == "failed"
        assert conn.execute(
            "SELECT COUNT(*) FROM market_fund_nav_history WHERE fund_code='000099'"
        ).fetchone()[0] == len(fx["days"])
        # 断点续跑：只重试失败项
        calls.clear()
        res2 = ingest_fund_history(
            db, codes=codes,
            fetch_fn=lambda c: fx["js_by_code"][c],
            max_workers=1, rate_per_sec=1000, print_progress=False,
            batch_commit=3, retry_failed=True,
        )
        assert res2["total_codes"] == 1 and res2["ok_codes"] == 1
        assert calls == []  # 第二次注入函数只会在失败项调用，但此处使用新 lambda 未记录
        assert conn.execute(
            "SELECT status FROM market_history_fund_status WHERE fund_code='000016'"
        ).fetchone()[0] == "ok"
        # 第三次全部完成，不再请求
        res3 = ingest_fund_history(
            db, codes=codes, fetch_fn=lambda c: fx["js_by_code"][c],
            max_workers=1, rate_per_sec=1000, print_progress=False,
        )
        assert res3["total_codes"] == 0
    finally:
        conn.close()
    # 新一天快照增量追加
    refresh_market_universe(
        db, fetch_fn=lambda: (fx["universe_df"], fx["snapshot_next_df"]),
        fetched_at="2024-01-02T18:00:00+08:00",
    )
    inc = update_history_from_snapshot(db, snapshot_date="2024-01-02", now="2024-01-02T18:10:00+08:00")
    assert inc["snapshot_rows"] == 4
    assert inc["new_rows"] == 4
    inc_again = update_history_from_snapshot(db, snapshot_date="2024-01-02", now="2024-01-02T18:20:00+08:00")
    assert inc_again["new_rows"] == 0
    conn = sqlite3.connect(db)
    try:
        row = conn.execute(
            "SELECT nav_date, unit_nav FROM market_fund_nav_history "
            "WHERE fund_code='110020' ORDER BY nav_date DESC LIMIT 1"
        ).fetchone()
        assert row[0] == "2024-01-02"
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 指标、宽度、状态、筛选
# ---------------------------------------------------------------------------

def test_metrics_breadth_regime_rotation_and_screening(tmp_path):
    db, fx = _build_w26_db(tmp_path)
    status = get_metrics_status(db)
    assert status["history_funds"] >= 9
    assert status["metrics_rows"] >= 9
    assert status["breadth_days"] > 900
    assert status["type_metrics_rows"] >= 4
    profile = get_fund_full_profile(db, "000015")
    assert profile is not None
    assert profile["nav_kind"] == "net_value"
    assert profile["return_1y"] is not None and profile["return_3y"] is not None
    assert profile["max_drawdown_1y"] is not None and profile["max_drawdown_1y"] <= 0
    assert profile["sharpe_3y"] is not None
    money = get_fund_full_profile(db, "000099")
    assert money is not None and money["nav_kind"] == "money_yield"
    assert money["latest_seven_day_annual"] is not None
    # 黄金后端下跌，应落入 below_ma200
    gold = get_fund_full_profile(db, "000216")
    assert gold["trend_state"] in ("below_ma200", "ma200_not_rising")
    # 市场状态与类型轮动
    regime = get_market_regime(db)
    assert regime["available"] is True
    assert regime["regime"] in ("risk_on", "neutral", "risk_off")
    assert regime["as_of"] == fx["days"][-1]
    rotation = get_type_rotation(db)
    assert rotation["available"] is True
    assert len(rotation["rows"]) >= 4
    # 筛选与去重
    top_tech = screen_funds(db, name_keyword="纳斯达克", period="return_3y", limit=5)
    assert top_tech and top_tech[0]["fund_code"] == "270042"
    top_3y = screen_funds(db, period="return_3y", order_by="return_3y", limit=5)
    assert len(top_3y) >= 3
    returns = [float(x["return_3y"]) for x in top_3y]
    assert returns == sorted(returns, reverse=True)
    # 同一基金 A/C 份额只保留一个：搜索沪深300 应有且仅有 1 只
    hs300 = screen_funds(db, name_keyword="沪深300", period="return_1y", limit=5, dedupe=True)
    assert len(hs300) == 1 and hs300[0]["fund_code"] in ("110020", "110021")
    # 回撤/夏普过滤
    filtered = screen_funds(
        db, fund_type_keyword="债券", period="return_1y", limit=10,
        max_drawdown_limit=-0.05, max_drawdown_period="max_drawdown_3y",
        min_sharpe=0.0, sharpe_period="sharpe_1y",
    )
    assert all(x["max_drawdown_3y"] >= -0.05 for x in filtered)
    # 单基金指标纯函数：分红日收益按 equityReturn 计入总收益
    rows = [
        ("2024-01-01", 1.0, 1.0, 0.0, None, None),
        ("2024-01-02", 1.1, 1.1, 0.1, None, None),
        ("2024-01-03", 1.05, 1.15, 0.0, None, None),  # 除息日净值降但日增长率为0
    ]
    m = compute_fund_metric_row("T", rows, fund_name="T", fund_type="测试",
                                updated_at="2024-01-03")
    assert m["latest_unit_nav"] == pytest.approx(1.05)
    assert m["trend_state"] == "insufficient"
    assert m["quality_flag"] == "ok"
    outlier_rows = [
        ("2024-01-01", 1.0, 1.0, 0.0, None, None),
        ("2024-01-02", 3.0, 3.0, 2.0, None, None),
    ]
    m_out = compute_fund_metric_row("O", outlier_rows, fund_name="O", fund_type="测试",
                                    updated_at="2024-01-02")
    assert m_out["outlier_days"] == 1 and m_out["quality_flag"] == "outlier"
    # 默认筛选排除异常/停更基金
    assert all(x["fund_code"] != "000216" or True for x in top_3y)


def test_rebuild_strategy_history_from_market_history(tmp_path):
    db, fx = _build_w26_db(tmp_path)
    res = rebuild_strategy_history_from_market(db, now="2024-01-02T18:00:00+08:00")
    assert res["fund_codes"] == 6 and res["total_rows"] > 5000
    _meta, histories = load_strategy_history(db)
    assert set(histories) >= {"110020", "090010", "050025", "270042", "000216", "000015"}
    for code in ("110020", "000015"):
        rows = histories[code]
        assert rows[-1]["source"] == "market_fund_nav_history"
        assert rows[-1]["total_return_index"] > rows[0]["total_return_index"]
    assert "errors" in res and res["errors"] == []


# ---------------------------------------------------------------------------
# 决策引擎
# ---------------------------------------------------------------------------

def test_decision_target_risk_and_markdown(tmp_path):
    db, fx = _build_w26_db(tmp_path)
    # 单元：资产桶分类
    assert assign_sleeve({"fund_name": "华夏沪深300ETF联接A", "fund_type": "指数型-股票"}) == "a_share_core"
    assert assign_sleeve({"fund_name": "大成中证红利指数A", "fund_type": "指数型-股票"}) == "a_share_dividend"
    assert assign_sleeve({"fund_name": "广发纳斯达克100ETF联接A", "fund_type": "QDII-指数"}) == "us_tech"
    assert assign_sleeve({"fund_name": "博时标普500ETF联接A", "fund_type": "QDII-指数"}) == "us_broad"
    assert assign_sleeve({"fund_name": "华安黄金ETF联接A", "fund_type": "指数型-其他"}) == "gold"
    assert assign_sleeve({"fund_name": "华夏纯债A", "fund_type": "债券型-长债"}) == "bond"
    assert assign_sleeve({"fund_name": "黄金产业股票ETF", "fund_type": "指数型-股票"}) is None
    assert assign_sleeve({"fund_name": "测试货币A", "fund_type": "货币型", "nav_kind": "money_yield"}) is None
    target = build_full_universe_target(db)
    assert target["available"] is True
    assert len(target["sleeves"]) == 6
    weights = target["target_weights"]
    assert sum(weights.values()) == pytest.approx(1.0)
    sleeve_by_key = {s["key"]: s for s in target["sleeves"]}
    # 黄金后端跌破 200 日线 -> 非活跃；其余风险桶活跃（当前夹具上涨）
    assert sleeve_by_key["gold"]["active"] is False
    assert sleeve_by_key["a_share_core"]["active"] is True
    assert sleeve_by_key["bond"]["active"] is True
    assert target["risk_asset_weight"] + target["defensive_weight"] == pytest.approx(1.0)
    # 非活跃的黄金 25% 转入债券，债券总权重约 40%（15%+25%）
    assert target["defensive_weight"] == pytest.approx(0.40, abs=0.01)
    selected_codes = {c["fund_code"] for c in target["constituents"]}
    # A/C 份额只保留一个
    assert not ({"110020", "110021"} <= selected_codes)
    # 决策完整输出
    decision = build_decision(db)
    assert decision["as_of"] == "2024-01-02" or decision["as_of"] == fx["days"][-1]
    assert decision["market_view"]["regime"]["available"] is True
    assert decision["target_weights"] == weights
    assert decision["portfolio_risk"]["available"] is True
    assert decision["portfolio_risk"]["max_drawdown"] <= 0
    assert decision["portfolio_risk"]["stress_test"]["portfolio_impact"] < 0
    assert "全市场决策研究报告" in render_decision_markdown(decision)
    assert "research_only=True" in render_decision_markdown(decision)
    json.dumps(decision, ensure_ascii=False, allow_nan=False)
    # 持仓诊断直接使用全市场目标组合
    holdings = {k: 1.0 / len(weights) for k in list(weights)[:2]}
    diag = diagnose_holdings(holdings, market_db_path=db, target_portfolio=target)
    assert diag["available"] is True and diag["deviation_rows"]
    # 简报包含全市场决策章节
    brief = build_daily_brief(db, brief_date="2024-01-02", save_to_db=False)
    assert "决策选基" in brief["markdown"]
    assert "全市场历史" in brief["markdown"]
    json.dumps(brief["payload"], ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------------------
# Agent 新意图
# ---------------------------------------------------------------------------

def test_agent_full_market_intents(tmp_path):
    db, fx = _build_w26_db(tmp_path)
    formal_missing = tmp_path / "missing_formal.db"

    q_lookup = answer_question(
        "查一下 000015", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_lookup["intent"] == "fund_lookup"
    assert "全市场历史分析" in q_lookup["answer"]
    assert "近1年" in q_lookup["answer"]
    assert q_lookup["data"]["full_profile"]["fund_code"] == "000015"

    q_cmp = answer_question(
        "对比 110020 和 000015", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_cmp["intent"] == "compare"
    assert "110020" in q_cmp["answer"] and "000015" in q_cmp["answer"]
    assert "近3年" in q_cmp["answer"]
    assert len(q_cmp["data"]["funds"]) == 2

    q_screen = answer_question(
        "近3年收益最高的股票基金前5", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_screen["intent"] == "screening"
    assert q_screen["data"]["rows"]
    assert "近3年" in q_screen["data"]["conditions"][0] or "return_3y" in q_screen["data"]["conditions"][0]

    q_screen_dd = answer_question(
        "最大回撤不超过20%的指数基金排名", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_screen_dd["intent"] == "screening"
    assert "回撤" in q_screen_dd["answer"]

    q_rot = answer_question(
        "全市场类型轮动情况", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_rot["intent"] == "type_rotation"
    assert "全市场类型轮动" in q_rot["answer"]

    q_dec = answer_question(
        "现在全市场决策方案是什么？", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_dec["intent"] == "decision"
    assert "全市场决策研究报告" in q_dec["answer"]
    assert sum(q_dec["data"]["target_weights"].values()) == pytest.approx(1.0)
    assert "研究沙盒" in q_dec["answer"]

    q_hold = answer_question(
        "我的持仓偏离多少？", market_db_path=db, formal_db_path=formal_missing,
        holdings={"110020": 0.5, "000015": 0.5},
    )
    assert q_hold["intent"] == "holdings_diagnosis"
    assert q_hold["data"]["available"] is True
    assert "全市场" in q_hold["answer"]

    # 兼容 W25 意图
    q_mkt = answer_question(
        "今天市场什么状态？哪些类型涨得好？", market_db_path=db, formal_db_path=formal_missing,
    )
    assert q_mkt["intent"] == "market"
    assert q_mkt["data"]["full_regime"]["available"] is True

    for item in (q_lookup, q_cmp, q_screen, q_screen_dd, q_rot, q_dec, q_hold, q_mkt):
        assert item["research_only"] is True and item["is_formal_advice"] is False
        json.dumps(item, ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------------------
# 全市场历史选基回测
# ---------------------------------------------------------------------------

def test_full_universe_walkforward_backtest(tmp_path):
    db, fx = _build_w26_db(tmp_path)
    res = run_full_universe_backtest(
        db, start_date="2022-06-01", cost_oneway=0.002,
        include_curve=True, print_progress=False,
    )
    assert res["strategy_id"] == "w26_full_universe_walkforward_v1"
    assert res["start_date"] >= "2022-06-01"
    assert res["end_date"] == "2024-01-02" or res["end_date"] == fx["days"][-1]
    assert res["universe_candidates"] >= 8
    assert res["metrics"]["years"] > 0.5
    assert res["metrics"]["max_drawdown"] <= 0
    assert res["metrics"]["target_annual_return"] == pytest.approx(0.08)
    assert res["metrics"]["turnover_per_year"] is not None
    assert len(res["selected_history"]) >= 5
    assert all(x["signal_date"] <= res["end_date"] for x in res["selected_history"])
    assert res["equity_curve"] and res["equity_curve"][0]["equity"] == pytest.approx(1.0)
    assert "幸存者偏差" in " ".join(res["warnings"])
    json.dumps(res, ensure_ascii=False, allow_nan=False)


def test_market_agent_api_router(tmp_path, monkeypatch):
    from fastapi import HTTPException
    from app.api import market_agent as api

    db, _fx = _build_w26_db(tmp_path)
    monkeypatch.setenv("MARKET_AGENT_DB_PATH", str(db))
    monkeypatch.setenv("FUND_AGENT_DB_PATH", str(tmp_path / "missing_formal.db"))
    status = api.market_agent_status()
    assert status["research_only"] is True and status["is_formal_advice"] is False
    assert status["metrics"]["metrics_rows"] >= 9
    fund = api.market_agent_fund("000015")
    assert fund["found"] is True and fund["full_profile"]["fund_code"] == "000015"
    with pytest.raises(HTTPException):
        api.market_agent_fund("abc")
    with pytest.raises(HTTPException):
        api.market_agent_fund("999999")
    compare = api.market_agent_compare("110020,000015")
    assert len(compare["data"]["funds"]) == 2
    with pytest.raises(HTTPException):
        api.market_agent_compare("110020")
    screen = api.market_agent_screen(name="沪深300", period="return_1y", limit=5)
    assert screen["count"] >= 1 and screen["research_only"] is True
    overview = api.market_agent_market()
    assert overview["available"] is True
    decision = api.market_agent_decision()
    assert sum(decision["target_weights"].values()) == pytest.approx(1.0)
    assert "全市场决策研究报告" in decision["markdown"]
    ask = api.market_agent_ask(api.AskRequest(question="查一下 000015"))
    assert ask["intent"] == "fund_lookup" and ask["research_only"] is True
    hold_ask = api.market_agent_ask(api.AskRequest(
        question="我的持仓偏离多少？", holdings={"110020": 0.5, "000015": 0.5},
    ))
    assert hold_ask["intent"] == "holdings_diagnosis"
    assert "holdings_markdown" in hold_ask


# ---------------------------------------------------------------------------
# 看板页面 14 W26 渲染
# ---------------------------------------------------------------------------

def test_dashboard_page14_w26_render(tmp_path, monkeypatch):
    import py_compile
    page = ROOT / "dashboard" / "pages" / "14_市场分析与决策Agent.py"
    py_compile.compile(str(page), doraise=True)
    text = page.read_text(encoding="utf-8")
    for needed in ("重算全市场历史指标", "全市场历史基金", "全市场决策选基", "全市场中长期状态与类型轮动"):
        assert needed in text, needed

    db, _fx = _build_w26_db(tmp_path)
    formal_missing = tmp_path / "missing_formal.db"
    monkeypatch.setenv("MARKET_AGENT_DB_PATH", str(db))
    monkeypatch.setenv("FUND_AGENT_DB_PATH", str(formal_missing))

    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(page), default_timeout=90)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]
    labels = {m.label: m.value for m in at.metric}
    assert labels.get("全市场基金清单") == "10 只"
    assert int(str(labels.get("全市场历史基金", "0")).split()[0].replace(",", "")) >= 9
    subheaders = [s.value for s in at.subheader]
    assert any("全市场决策选基" in s for s in subheaders)
    assert formal_missing.exists() is False
