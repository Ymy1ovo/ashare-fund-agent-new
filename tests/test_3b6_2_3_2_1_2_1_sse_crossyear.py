"""阶段3B-6.2.3.2.1.2.1 上交所跨年解析与逐日交叉验证专项测试。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_3b6_2_3_2_1_2_1_sse import (  # noqa: E402
    ST_ANNOUNCED, ST_DERIVED_OPEN, ST_DAILY_VERIFIED, ST_WEEKEND,
    AmbiguousYearError, InvertedRangeError, build_year_calendar,
    parse_closed_ranges)

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1_2"
AUDIT = REPORTS / "phase3B6_2_3_2_1_2_1_sse_audit.json"
TASK_BASELINE = "62272d56eef727ff4838de9e11642b6e8dfa5c05"[:40] + "3"


@pytest.fixture(scope="module")
def conn():
    from app.fund import calendar_layer as cl
    with cl.get_cal_connection() as c:
        cl.enable_foreign_keys(c)
        yield c


@pytest.fixture(scope="module")
def notices() -> dict:
    return json.loads((EVID / "sse_annual_parsed.json").read_text(
        encoding="utf-8"))["notices"]


@pytest.fixture(scope="module")
def audit() -> dict:
    return json.loads(AUDIT.read_text(encoding="utf-8"))


# ============================================================ 1. 跨年解析
def test_2024_crossyear_range(notices):
    """1. 2024 跨年区间必须解析为 2023-12-30 ~ 2024-01-01。"""
    pr = parse_closed_ranges(notices["2024"]["body_segment"], 2024)
    cross = [(s, e) for s, e in pr["ranges"] if s.year != e.year]
    assert len(cross) == 1
    s, e = cross[0]
    assert s == date(2023, 12, 30)
    assert e == date(2024, 1, 1)


def test_2024_crossyear_truncated_to_target_year(notices):
    """跨年区间必须截取到目标年份内。"""
    pr = parse_closed_ranges(notices["2024"]["body_segment"], 2024)
    days = build_year_calendar(2024, pr)
    assert len(days) == 366
    # 2023 年的日期不应出现在 2024 日历中
    assert all(d["date"].startswith("2024-") for d in days)
    # 2024-01-01 应为公告休市
    jan1 = next(d for d in days if d["date"] == "2024-01-01")
    assert jan1["is_open"] is False
    assert jan1["note"] == ST_ANNOUNCED


# ============================================================ 2-5. 数据库
def test_2024_01_01_closed(conn):
    """2. 2024-01-01 数据库为休市。"""
    r = conn.execute(
        "select is_open, note from market_calendar_day "
        "where exchange='SSE' and calendar_date='2024-01-01'").fetchone()
    assert r is not None
    assert r[0] == 0
    assert r[1] == ST_ANNOUNCED


def test_2024_01_02_open(conn):
    """3. 2024-01-02 数据库为开市。"""
    r = conn.execute(
        "select is_open, note from market_calendar_day "
        "where exchange='SSE' and calendar_date='2024-01-02'").fetchone()
    assert r is not None
    assert r[0] == 1
    assert r[1] == ST_DERIVED_OPEN


def test_2025_01_01_closed(conn):
    """4. 2025-01-01 数据库为休市。"""
    r = conn.execute(
        "select is_open, note from market_calendar_day "
        "where exchange='SSE' and calendar_date='2025-01-01'").fetchone()
    assert r is not None and r[0] == 0
    assert r[1] == ST_ANNOUNCED


def test_2026_01_01_closed(conn):
    """5. 2026-01-01 数据库为休市。"""
    r = conn.execute(
        "select is_open, note from market_calendar_day "
        "where exchange='SSE' and calendar_date='2026-01-01'").fetchone()
    assert r is not None and r[0] == 0
    assert r[1] == ST_ANNOUNCED


# ============================================================ 6-7. 边界
def test_inverted_range_rejected():
    """6. 倒置区间必须抛异常，不得静默忽略。"""
    with pytest.raises(InvertedRangeError):
        parse_closed_ranges("1月10日至1月5日休市", 2024)


def test_explicit_year_preserved():
    """7. 明确写出的年份必须保留。"""
    pr = parse_closed_ranges(
        "2025年12月31日（星期三）至2026年1月3日（星期六）休市", 2026)
    assert len(pr["ranges"]) == 1
    s, e = pr["ranges"][0]
    assert s == date(2025, 12, 31)
    assert e == date(2026, 1, 3)


def test_same_year_range():
    """同年普通区间正确。"""
    pr = parse_closed_ranges("2月9日（星期五）至2月17日（星期六）休市", 2024)
    assert pr["ranges"] == [(date(2024, 2, 9), date(2024, 2, 17))]


def test_single_day():
    """单日休市正确。"""
    pr = parse_closed_ranges("元旦：1月1日（星期三）休市", 2025)
    assert date(2025, 1, 1) in pr["singles"]


def test_no_year_uses_notice_year():
    """无年份时使用通知年度。"""
    pr = parse_closed_ranges("1月1日（星期四）至1月3日（星期六）休市", 2026)
    s, e = pr["ranges"][0]
    assert s == date(2026, 1, 1)
    assert e == date(2026, 1, 3)


def test_unparseable_date_reported_not_guessed():
    """无法解析的日期必须记入 errors 并停止生成，不得猜测。"""
    pr = parse_closed_ranges("13月40日（星期一）至1月5日休市", 2024)
    # 非法日期不得被静默转成某个猜测值
    assert pr["ranges"] == []
    assert pr["errors"], "非法日期必须记录错误"
    assert "13月40日" in pr["errors"][0]


def test_ambiguous_year_token_raises():
    """_parse_one 对无法解析的片段抛 AmbiguousYearError。"""
    from scripts.build_3b6_2_3_2_1_2_1_sse import _parse_one
    with pytest.raises(AmbiguousYearError):
        _parse_one("某月某日", 2024)


# ============================================================ 8. 证据状态
def test_evidence_states_distinguished(conn):
    """8. derived 与 official_daily_verified 必须区分。"""
    notes = {r[0] for r in conn.execute(
        "select distinct note from market_calendar_day "
        "where exchange='SSE'")}
    assert ST_ANNOUNCED in notes
    assert ST_WEEKEND in notes
    assert ST_DERIVED_OPEN in notes
    # SSE 数据来自年度通知，**不存在**逐日官方验证
    assert ST_DAILY_VERIFIED not in notes


def test_announced_vs_derived_not_mixed(conn):
    """公告休市日不得被标为 derived_weekend。"""
    r = conn.execute(
        "select note from market_calendar_day where exchange='SSE' "
        "and calendar_date='2024-02-09'").fetchone()
    assert r[0] == ST_ANNOUNCED   # 除夕，官方明确列出


def test_weekend_marked_derived(conn):
    """普通周末标为 derived_weekend。"""
    r = conn.execute(
        "select is_open, note from market_calendar_day where exchange='SSE' "
        "and calendar_date='2024-03-02'").fetchone()   # 周六
    assert r[0] == 0 and r[1] == ST_WEEKEND


def test_derived_open_not_verified(conn):
    """推导开市日标为 derived_open，不得标为 official_daily_verified。"""
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE' "
        "and note=?", (ST_DAILY_VERIFIED,)).fetchone()[0]
    assert n == 0


# ============================================================ 9-11. 逐日交叉
def _cross(conn, year: int) -> dict:
    sse = {r[0]: r[1] for r in conn.execute(
        "select calendar_date, is_open from market_calendar_day "
        "where exchange='SSE' and calendar_date like ?", (f"{year}%",))}
    szse = {r[0]: r[1] for r in conn.execute(
        "select calendar_date, is_open from market_calendar_day "
        "where exchange='SZSE' and calendar_date like ?", (f"{year}%",))}
    common = set(sse) & set(szse)
    diffs = [(d, sse[d], szse[d]) for d in sorted(common) if sse[d] != szse[d]]
    return {"sse": len(sse), "szse": len(szse), "common": len(common),
            "only_sse": sorted(set(sse) - set(szse)),
            "only_szse": sorted(set(szse) - set(sse)), "diffs": diffs}


def test_2024_daily_cross_validation(conn):
    """9. 2024 年 366 天逐日交叉验证。"""
    r = _cross(conn, 2024)
    assert r["sse"] == 366 and r["szse"] == 366
    assert r["common"] == 366
    assert r["only_sse"] == [] and r["only_szse"] == []
    assert r["diffs"] == [], f"差异: {r['diffs'][:5]}"


def test_2025_daily_cross_validation(conn):
    """10. 2025 年 365 天逐日交叉验证。"""
    r = _cross(conn, 2025)
    assert r["sse"] == 365 and r["szse"] == 365
    assert r["common"] == 365
    assert r["only_sse"] == [] and r["only_szse"] == []
    assert r["diffs"] == [], f"差异: {r['diffs'][:5]}"


def test_2026_daily_cross_validation(conn):
    """11. 2026 年 365 天逐日交叉验证。"""
    r = _cross(conn, 2026)
    assert r["sse"] == 365 and r["szse"] == 365
    assert r["common"] == 365
    assert r["only_sse"] == [] and r["only_szse"] == []
    assert r["diffs"] == [], f"差异: {r['diffs'][:5]}"


def test_cross_validation_total(conn):
    """三年合计 1,096 天逐日零差异。"""
    total = sum(_cross(conn, y)["common"] for y in (2024, 2025, 2026))
    assert total == 1096


# ============================================================ 12. 数据保护
def test_szse_protected(conn):
    """12. 深交所 8,034 天不变。"""
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where exchange='SZSE'").fetchone()[0]
    assert n == 8034
    cov = conn.execute(
        "select min(calendar_date), max(calendar_date) from "
        "market_calendar_day where exchange='SZSE'").fetchone()
    assert cov[0] == "2005-01-01" and cov[1] == "2026-12-31"


def test_szse_raw_files_unchanged():
    """深交所 264 份原始响应 SHA 不变。"""
    E1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    bad = []
    for m, info in idx["months"].items():
        f = E1 / "szse_monthly" / f"{m}.json"
        if hashlib.sha256(f.read_bytes()).hexdigest() != info["sha256"]:
            bad.append(m)
    assert not bad, f"SHA 变化: {bad[:5]}"


def test_counts_protected(conn):
    """各表行数保持不变。"""
    assert conn.execute("select count(*) from cal_source").fetchone()[0] == 7
    assert conn.execute(
        "select count(*) from market_calendar_day").fetchone()[0] == 9130
    assert conn.execute(
        "select count(*) from index_publication_calendar"
    ).fetchone()[0] == 0
    assert conn.execute(
        "select count(*) from market_calendar_day where market='bond'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "select count(*) from market_calendar_day where market='hk'"
    ).fetchone()[0] == 0


def test_raw_data_protected():
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        assert c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0] == 55942
        assert c.execute(
            "select count(*) from index_daily").fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        assert c.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0] == 0.0
    finally:
        c.close()


def test_index_daily_fingerprint():
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        rows = c.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}\n".encode())
        assert h.hexdigest() == \
            "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6"
    finally:
        c.close()


def test_sse_open_days(audit):
    """上交所各年开市天数。"""
    ys = audit["sse"]["year_stats"]
    assert ys["2024"]["open"] == 242
    assert ys["2025"]["open"] == 243
    assert ys["2026"]["open"] == 242
    assert audit["sse"]["total_inserted"] == 1096


def test_audit_self_check(audit):
    for k, v in audit["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
        if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.Or):
            if any(isinstance(v, ast.Constant) and v.value is True
                   for v in e.values):
                raise AssertionError(f"含 or True 于第 {node.lineno} 行")
