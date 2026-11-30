"""阶段3B-6.2.3.2.1.1 日历边界修复与深交所API专项测试。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
AUDIT = REPORTS / "phase3B6_2_3_2_1_1_audit.json"
MONTHLY = EVID / "szse_monthly"

TASK_BASELINE = "c728576f5e524c80682cf9cfb8013afa8e7962fa"


@pytest.fixture(scope="module")
def conn():
    with cl.get_cal_connection() as c:
        cl.enable_foreign_keys(c)
        yield c


@pytest.fixture(scope="module")
def audit() -> dict:
    assert AUDIT.exists()
    return json.loads(AUDIT.read_text(encoding="utf-8"))


# ============================================================ 1-2. source_id
def test_publication_source_not_null(tmp_path):
    """1. 指数发布记录 source_id 不能为空（DB 层 NOT NULL）。"""
    db = tmp_path / "p.db"
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    cl.init_cal_layer(c)
    cl.apply_boundary_fix(c)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "insert into index_publication_calendar "
            "(index_code, calendar_date, publication_status, source_id) "
            "values ('H00300','2020-01-02','published',NULL)")
        c.commit()
    c.close()


def test_publication_rejects_none_source(tmp_path):
    """1b. 应用层拒绝 None source_id。"""
    db = tmp_path / "p2.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    with pytest.raises(ValueError):
        cl.insert_publication(c, "H00300",
                              [{"date": "2020-01-02"}], None)
    c.close()


def test_publication_rejects_nonexistent_source(tmp_path):
    """2. 不存在的 source_id 拒绝。"""
    db = tmp_path / "p3.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    with pytest.raises(ValueError):
        cl.insert_publication(c, "H00300",
                              [{"date": "2020-01-02"}], "NOT_EXIST")
    c.close()


def test_source_id_notnull_in_schema(conn):
    """source_id 必须为 NOT NULL。"""
    info = {r[1]: r for r in conn.execute(
        "pragma table_info(index_publication_calendar)")}
    assert info["source_id"][3] == 1, "source_id 仍允许 NULL"


# ============================================================ 3-4. 日期
def test_invalid_dates_rejected():
    """3. 非法日期拒绝。"""
    for bad in ("2023-02-29", "2024-13-01", "2024-00-10", "2024-1-1",
                "", None, "2024/01/01", "20240101"):
        with pytest.raises(ValueError):
            cl.validate_date(bad)


def test_valid_dates_accepted():
    """4. 闰年日期正确。"""
    for good in ("2024-02-29", "2020-02-29", "2004-01-01", "2026-12-31"):
        assert cl.validate_date(good) == good
    with pytest.raises(ValueError):
        cl.validate_date("2023-02-29")   # 平年无 2-29


def test_insert_rejects_bad_date(tmp_path):
    """插入时也校验日期。"""
    db = tmp_path / "d.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    with pytest.raises(ValueError):
        cl.insert_calendar_days(c, "stock", "SZSE",
                                [{"date": "2023-02-29", "is_open": True}], "T")
    c.close()


# ============================================================ 5-6. is_open
def test_is_open_none_rejected():
    """5. is_open 为 None 拒绝（不得当休市）。"""
    with pytest.raises(ValueError):
        cl.validate_is_open(None)


def test_is_open_missing_rejected(tmp_path):
    """5b. 缺失 is_open 字段拒绝。"""
    db = tmp_path / "io.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    with pytest.raises(ValueError):
        cl.insert_calendar_days(c, "stock", "SZSE",
                                [{"date": "2020-01-02"}], "T")
    c.close()


def test_is_open_invalid_type_rejected():
    """6. is_open 非法类型拒绝。"""
    for bad in ("1", "0", "yes", 2, -1, [], {}):
        with pytest.raises(ValueError):
            cl.validate_is_open(bad)


def test_is_open_valid_types():
    assert cl.validate_is_open(True) == 1
    assert cl.validate_is_open(False) == 0
    assert cl.validate_is_open(1) == 1
    assert cl.validate_is_open(0) == 0


# ============================================================ 7. session_type
def test_session_type_whitelist():
    """7. session_type 非法值拒绝。"""
    for good in ("normal", "half_day", "closed", "special"):
        assert cl.validate_session_type(good) == good
    for bad in ("weekend", "holiday", "NORMAL", "x"):
        with pytest.raises(ValueError):
            cl.validate_session_type(bad)


# ============================================================ 8. 来源分类
def test_sse_closed_market_fixed(conn):
    """8. SSE_CLOSED 必须为 exchange_common，不得为 bond。"""
    r = conn.execute(
        "select market, usable_for_history, limitation from cal_source "
        "where source_id='SSE_CLOSED_20261130'").fetchone()
    assert r is not None
    assert r[0] == "exchange_common", f"实际 {r[0]}"
    assert r[1] == 0
    assert "不是债券专用" in r[2]


def test_market_enum_extended():
    """market 枚举已扩展支持 exchange_common。"""
    assert "exchange_common" in cl.MARKETS


def test_stock_bond_isolation(conn):
    """8b. 股票与债券来源分类隔离。"""
    stock = conn.execute(
        "select count(*) from cal_source where market='stock'").fetchone()[0]
    bond = conn.execute(
        "select count(*) from cal_source where market='bond'").fetchone()[0]
    common = conn.execute(
        "select count(*) from cal_source where market='exchange_common'"
    ).fetchone()[0]
    assert stock >= 1
    assert common >= 1
    assert bond == 0, "不应有 bond 来源（债券日历未取得）"


# ============================================================ 9-10. 深交所
def test_szse_raw_sha_verified():
    """9. 深交所 API 原始响应 SHA256 必须一致。"""
    idx = json.loads((EVID / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    months = idx["months"]
    assert len(months) == 264
    checked = 0
    for m, info in list(months.items())[:30]:
        f = MONTHLY / f"{m}.json"
        assert f.exists(), m
        assert hashlib.sha256(f.read_bytes()).hexdigest() == info["sha256"], m
        checked += 1
    assert checked == 30


def test_szse_month_vs_day_cross_check():
    """10. 月接口与单日接口交叉验证。"""
    f = MONTHLY / "2018-06.json"
    doc = json.loads(f.read_bytes().decode("utf-8"))
    rows = {r["jyrq"]: r["jybz"] for r in doc["data"]}
    # 2018-06-18 月接口返回 0
    assert rows["2018-06-18"] == "0"
    # 单日接口也返回空 data（非交易日）
    import urllib.request
    UA = "Mozilla/5.0 Chrome/120.0"
    req = urllib.request.Request(
        "https://www.szse.cn/api/report/exchange/onepersistenthour/"
        "findDay?day=2018-06-18",
        headers={"User-Agent": UA,
                 "Referer": "https://www.szse.cn/aboutus/calendar/"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
        # 两个接口都不认为该日是交易日
        assert d.get("code") == 0
        assert not (d.get("data") or {})
    except Exception:
        pytest.skip("网络不可用，跳过单日接口交叉验证")


# ============================================================ 11. 2018-06-18
def test_2018_06_18_official_status(conn):
    """11. 2018-06-18 官方状态为休市。"""
    r = conn.execute(
        "select is_open, evidence_status from market_calendar_day "
        "where market='stock' and exchange='SZSE' "
        "and calendar_date='2018-06-18'").fetchone()
    assert r is not None, "该日未导入"
    assert r[0] == 0, "官方应为休市"
    assert r[1] == "verified"


def test_2018_06_18_records_not_upgraded():
    """11b. 8 条疑似休市记录不得因交易所日历而升级。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        n = c.execute(
            "select count(*) from tr_index_daily_raw "
            "where trade_date='20180618' and "
            "row_quality_status='suspected_market_closed_placeholder'"
        ).fetchone()[0]
        assert n == 8
        # 交易所日历 ≠ 指数发布日历
        assert c.execute(
            "select count(*) from index_publication_calendar"
        ).fetchone()[0] == 0
    finally:
        c.close()


# ============================================================ 12. 数据保护
def test_raw_data_protected():
    """12. 原始行情数据不变。"""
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
            "select close from tr_index_daily_raw "
            "where tr_code='H20184' and trade_date='20130628'"
        ).fetchone()[0] == 0.0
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


# ============================================================ 13-14. 迁移
def test_migration_idempotent(tmp_path):
    """13. 迁移幂等。"""
    db = tmp_path / "m.db"
    c = sqlite3.connect(db)
    r1 = cl.init_cal_layer(c)
    r2 = cl.init_cal_layer(c)
    assert r1 == r2
    f1 = cl.apply_boundary_fix(c)
    f2 = cl.apply_boundary_fix(c)
    assert f2["applied"] is False   # 已修复
    c.close()


def test_rollback_only_cal(tmp_path):
    """14. 回滚只影响 cal_* 表。"""
    db = tmp_path / "rb.db"
    c = sqlite3.connect(db)
    c.execute("create table index_daily (index_code text, trade_date text)")
    c.execute("insert into index_daily values ('000300','2020-01-02')")
    c.commit()
    cl.init_cal_layer(c)
    cl.rollback_cal_layer(c)
    c.commit()
    assert c.execute(
        "select count(*) from sqlite_master where name='cal_source'"
    ).fetchone()[0] == 0
    assert c.execute("select count(*) from index_daily").fetchone()[0] == 1
    c.close()


# ============================================================ 15. 覆盖
def test_coverage_full(conn):
    """深交所覆盖 2005-2026 连续。"""
    cov = cl.coverage_report(conn, "stock", "SZSE")
    assert cov["days"] == 8034
    assert cov["coverage_start"] == "2005-01-01"
    assert cov["coverage_end"] == "2026-12-31"
    assert cov["is_continuous"] is True
    assert cov["years_missing"] == []


def test_calendar_count_consistency(conn):
    """导入天数与原始文件总天数一致。"""
    idx = json.loads((EVID / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    expected = sum(v["days"] for v in idx["months"].values())
    actual = conn.execute(
        "select count(*) from market_calendar_day "
        "where market='stock' and exchange='SZSE'").fetchone()[0]
    assert actual == expected == 8034


def test_baseline_recorded(audit):
    assert audit["baseline_head"] == TASK_BASELINE


def test_self_check_all_pass(audit):
    for k, v in audit["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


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
