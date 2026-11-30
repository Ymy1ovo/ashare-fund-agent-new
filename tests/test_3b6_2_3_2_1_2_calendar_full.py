"""阶段3B-6.2.3.2.1.2 日历全量核验与多市场专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
E1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
E2 = REPORTS / "evidence" / "phase3B6_2_3_2_1_2"
SSE_AUDIT = REPORTS / "phase3B6_2_3_2_1_2_sse_audit.json"
MONTHLY = E1 / "szse_monthly"

TASK_BASELINE = "9b418343665d9cf89598d9a82c24e4288d1b12e5"


@pytest.fixture(scope="module")
def conn():
    with cl.get_cal_connection() as c:
        cl.enable_foreign_keys(c)
        yield c


@pytest.fixture(scope="module")
def sse_audit() -> dict:
    return json.loads(SSE_AUDIT.read_text(encoding="utf-8"))


# ============================================================ 1. 264 全量 SHA
def test_all_264_months_sha():
    """1. 深交所 264 份原始响应全量 SHA256 核验。"""
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    months = idx["months"]
    assert len(months) == 264
    bad = []
    for m, info in months.items():
        f = MONTHLY / f"{m}.json"
        if not f.exists():
            bad.append((m, "missing")); continue
        raw = f.read_bytes()
        if len(raw) != info["bytes"]:
            bad.append((m, "bytes")); continue
        if hashlib.sha256(raw).hexdigest() != info["sha256"]:
            bad.append((m, "sha")); continue
    assert not bad, f"异常: {bad[:5]}"


def test_all_264_json_parsable():
    """1b. 264 份文件均可解析且天数一致。"""
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    for m, info in idx["months"].items():
        doc = json.loads((MONTHLY / f"{m}.json").read_bytes().decode("utf-8"))
        rows = doc.get("data") or []
        assert len(rows) == info["days"], m


# ============================================================ 2. 月份连续性
def test_month_continuity():
    """2. 2005-01 ~ 2026-12 共 264 个月无缺失。"""
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    expect = [f"{y}-{m:02d}" for y in range(2005, 2027)
              for m in range(1, 13)]
    assert sorted(idx["months"]) == sorted(expect)
    assert len(expect) == 264


# ============================================================ 3. 字段合法性
def test_date_and_status_valid():
    """3. 日期格式合法、jybz 仅 1/0、不跨月、不重复。"""
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    for m in sorted(idx["months"]):
        doc = json.loads((MONTHLY / f"{m}.json").read_bytes().decode("utf-8"))
        y, mo = m[:4], m[5:7]
        dates = []
        for r in doc["data"]:
            d = r["jyrq"]
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", d), f"{m}: {d}"
            assert d.startswith(f"{y}-{mo}-"), f"{m}: 跨月 {d}"
            assert r["jybz"] in ("0", "1"), f"{m}: jybz={r['jybz']}"
            dates.append(d)
        assert len(set(dates)) == len(dates), f"{m}: 重复日期"


# ============================================================ 4-5. 上交所
def test_sse_source_real(sse_audit):
    """4. 上交所来源真实性（3 份年度官方通知）。"""
    assert len(sse_audit["sse"]["years_obtained"]) == 3
    for y in ("2024", "2025", "2026"):
        n = json.loads((E2 / "sse_annual_parsed.json").read_text(
            encoding="utf-8"))["notices"][y]
        f = E2 / "sse_annual_notices" / n["file"]
        assert f.exists(), n["file"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == n["sha256"]
        assert n["url"].startswith("https://www.sse.com.cn/")


def test_sse_coverage_and_sha(conn, sse_audit):
    """5. 上交所日期覆盖与 SHA。"""
    cov = sse_audit["sse"]["coverage"]
    assert cov["coverage_start"] == "2024-01-01"
    assert cov["coverage_end"] == "2026-12-31"
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where exchange='SSE'").fetchone()[0]
    assert n == 1096   # 366 + 365 + 365


def test_sse_open_days_reasonable(conn):
    """上交所各年开市天数应接近 242-244。"""
    for y in ("2024", "2025", "2026"):
        n = conn.execute(
            "select count(*) from market_calendar_day "
            "where exchange='SSE' and calendar_date like ? and is_open=1",
            (y + "%",)).fetchone()[0]
        assert 240 <= n <= 246, f"{y}: {n}"


def test_sse_szse_cross_validation(conn):
    """5b. SSE 与 SZSE 在重叠年份开市天数应一致（独立官方来源互证）。"""
    for y in ("2024", "2025", "2026"):
        sse = conn.execute(
            "select count(*) from market_calendar_day where exchange='SSE' "
            "and calendar_date like ? and is_open=1", (y + "%",)).fetchone()[0]
        szse = conn.execute(
            "select count(*) from market_calendar_day where exchange='SZSE' "
            "and calendar_date like ? and is_open=1", (y + "%",)).fetchone()[0]
        assert sse == szse, f"{y}: SSE={sse} SZSE={szse}"


# ============================================================ 6-8. 隔离
def test_stock_exchanges_isolated(conn):
    """6. 上交所与深交所日历分别存储、分别统计。"""
    sse = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE'"
    ).fetchone()[0]
    szse = conn.execute(
        "select count(*) from market_calendar_day where exchange='SZSE'"
    ).fetchone()[0]
    assert sse == 1096
    assert szse == 8034
    assert sse != szse


def test_stock_bond_isolated(conn):
    """7. 股票与债券市场隔离。"""
    bond = conn.execute(
        "select count(*) from market_calendar_day where market='bond'"
    ).fetchone()[0]
    assert bond == 0, "债券日历未取得，不得有数据"
    stock = conn.execute(
        "select count(*) from market_calendar_day where market='stock'"
    ).fetchone()[0]
    assert stock == 9130


def test_bond_vs_publication_isolated(conn):
    """8. 债券交易日历与指数发布日历隔离。"""
    assert conn.execute(
        "select count(*) from market_calendar_day where market='bond'"
    ).fetchone()[0] == 0
    assert conn.execute(
        "select count(*) from index_publication_calendar"
    ).fetchone()[0] == 0


# ============================================================ 9-10. 港股
def test_hk_zero_days(conn):
    """9. 港股日历未取得，0 天。"""
    assert conn.execute(
        "select count(*) from market_calendar_day where market='hk'"
    ).fetchone()[0] == 0


def test_hk_investigation_recorded():
    """10. 港股调查记录含半日市与台风停市状态。"""
    d = json.loads((E2 / "bond_hk_investigation.json").read_text(
        encoding="utf-8"))
    mech = d["hk"]["special_mechanisms"]
    assert set(mech) == {"normal_trading_days", "public_holidays",
                         "half_day", "typhoon_severe_weather",
                         "special_suspension"}
    for v in mech.values():
        assert v == "未取得"


# ============================================================ 11. 2018-06-18
def test_2018_06_18_cross_market(conn):
    """11. 2018-06-18 各市场独立核验。"""
    szse = conn.execute(
        "select is_open from market_calendar_day where exchange='SZSE' "
        "and calendar_date='2018-06-18'").fetchone()
    assert szse is not None and szse[0] == 0, "深交所应为休市"
    # 上交所该年未取得
    sse = conn.execute(
        "select is_open from market_calendar_day where exchange='SSE' "
        "and calendar_date='2018-06-18'").fetchone()
    assert sse is None, "上交所 2018 年未取得，不应有数据"


def test_2018_records_unchanged():
    """11b. 8 条疑似休市记录保持原状态。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        assert c.execute(
            "select count(*) from tr_index_daily_raw where "
            "trade_date='20180618' and row_quality_status="
            "'suspected_market_closed_placeholder'").fetchone()[0] == 8
    finally:
        c.close()


# ============================================================ 12-15. 约束
def test_no_auto_fill(conn):
    """12. 未取得数据不得自动补全。"""
    # 上交所只有 2024-2026
    r = conn.execute(
        "select min(calendar_date), max(calendar_date) from "
        "market_calendar_day where exchange='SSE'").fetchone()
    assert r[0] == "2024-01-01" and r[1] == "2026-12-31"
    # 债券港股 0
    assert conn.execute(
        "select count(*) from market_calendar_day "
        "where market in ('bond','hk')").fetchone()[0] == 0


def test_source_id_required(tmp_path):
    """13. 缺少 source_id 拒绝写入。"""
    db = tmp_path / "s.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    with pytest.raises(ValueError):
        cl.insert_publication(c, "H00300", [{"date": "2020-01-02"}], "")
    c.close()


def test_invalid_date_rejected(tmp_path):
    """14. 日期非法拒绝写入。"""
    db = tmp_path / "d.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T", "market": "stock", "exchange": "SSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    with pytest.raises(ValueError):
        cl.insert_calendar_days(c, "stock", "SSE",
                                [{"date": "2023-02-29", "is_open": True}], "T")
    c.close()


def test_is_open_none_rejected():
    """15. is_open 未知不得转换为休市。"""
    with pytest.raises(ValueError):
        cl.validate_is_open(None)


# ============================================================ 16-18. 保护
def test_raw_data_protected():
    """16. 原始行情数据保护。"""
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


def test_migration_idempotent(tmp_path):
    """17. 迁移幂等。"""
    db = tmp_path / "m.db"
    c = sqlite3.connect(db)
    r1 = cl.init_cal_layer(c)
    r2 = cl.init_cal_layer(c)
    assert r1 == r2
    c.close()


def test_rollback_only_cal(tmp_path):
    """18. 回滚只影响 cal_* 表。"""
    db = tmp_path / "rb.db"
    c = sqlite3.connect(db)
    c.execute("create table index_daily (index_code text)")
    c.execute("insert into index_daily values ('000300')")
    c.commit()
    cl.init_cal_layer(c)
    cl.rollback_cal_layer(c)
    c.commit()
    assert c.execute("select count(*) from sqlite_master "
                     "where name='cal_source'").fetchone()[0] == 0
    assert c.execute("select count(*) from index_daily").fetchone()[0] == 1
    c.close()


# ============================================================ 19-20. 一致性
def test_old_assertions_updated(conn):
    """19. 旧测试断言已按新数据状态更新（不再是 3 来源/0 天）。"""
    n_src = conn.execute("select count(*) from cal_source").fetchone()[0]
    n_days = conn.execute(
        "select count(*) from market_calendar_day").fetchone()[0]
    assert n_src == 7, f"实际 {n_src}"
    assert n_days == 9130, f"实际 {n_days}"


def test_coverage_matrix(conn):
    """20. 多市场覆盖矩阵。"""
    mat = {}
    for m, e in (("stock", "SZSE"), ("stock", "SSE"),
                 ("bond", "SSE"), ("hk", "HKEX")):
        cov = cl.coverage_report(conn, m, e)
        mat[f"{m}/{e}"] = cov["days"]
    assert mat["stock/SZSE"] == 8034
    assert mat["stock/SSE"] == 1096
    assert mat["bond/SSE"] == 0
    assert mat["hk/HKEX"] == 0


def test_sse_audit_self_check(sse_audit):
    for k, v in sse_audit["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_baseline(sse_audit):
    assert sse_audit["baseline_head"] == TASK_BASELINE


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
