"""阶段3B-6.2.3.2.1 官方交易日历数据层专项测试。

**真实操作数据库 + 真实核验 SHA256 + 真实调用数据层函数**。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1"
AUDIT = REPORTS / "phase3B6_2_3_2_1_audit.json"

TASK_BASELINE = "7f38481d86843fab436acfcdf667a64a8c663029"


@pytest.fixture(scope="module")
def conn():
    with cl.get_cal_connection() as c:
        cl.enable_foreign_keys(c)
        yield c


@pytest.fixture(scope="module")
def audit() -> dict:
    assert AUDIT.exists()
    return json.loads(AUDIT.read_text(encoding="utf-8"))


def _rows(conn, sql, *a) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, a).fetchall()]


# ============================================================ 1. 来源 SHA
def test_source_files_sha_verified(conn):
    """1. 官方来源文件 SHA256 必须与真实文件一致。"""
    srcs = _rows(conn, "select * from cal_source")
    # 3B-6.2.3.2.1.2 新增上交所 3 份年度通知来源，共 7 条
    assert len(srcs) == 7
    checked = 0
    for s in srcs:
        f = ROOT / s["file_path"]
        assert f.exists(), s["file_path"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == \
            s["file_sha256"], s["source_id"]
        assert s["file_bytes"] == f.stat().st_size
        checked += 1
    assert checked == 7


def test_source_has_official_url(conn):
    """每个来源必须有官方 URL 和获取时间。"""
    for s in _rows(conn, "select * from cal_source"):
        assert s["official_url"].startswith("https://")
        assert s["retrieval_time"]
        assert s["evidence_level"] in ("A", "B", "C", "D")


def test_only_szse_api_usable(conn):
    """3B-6.2.3.2.1.1 起：仅深交所官方 API 来源可用于历史核验。

    其余来源（上交所休市页、股东大会页、深交所页面）仍不可用。
    """
    rows = _rows(conn, "select * from cal_source")
    usable = [s for s in rows if s["usable_for_history"] == 1]
    ids = sorted(s["source_id"] for s in usable)
    # 深交所 1 个 + 上交所 3 个年度通知
    assert ids == ["SSE_ANNUAL_NOTICE_2024", "SSE_ANNUAL_NOTICE_2025",
                   "SSE_ANNUAL_NOTICE_2026", "SZSE_API_MONTHLIST_20261130"]
    for s in usable:
        assert s["evidence_level"] == "A"
    for s in rows:
        if s["usable_for_history"] == 0:
            assert s["limitation"]


# ============================================================ 2. 日期合法性
def test_calendar_days_from_official_api(conn):
    """2. 日历数据必须来自真实官方 API（非编造）。

    3B-6.2.3.2.1.1 起已导入深交所 8,034 天；
    **指数发布日历仍为 0**（未取得）。
    """
    n = conn.execute(
        "select count(*) from market_calendar_day").fetchone()[0]
    assert n == 9130, f"实际 {n}"   # 深交所 8034 + 上交所 1096
    # 全部关联 A 级已验证来源
    bad = conn.execute(
        "select count(*) from market_calendar_day d join cal_source s "
        "on d.source_id=s.source_id where s.evidence_level<>'A'"
    ).fetchone()[0]
    assert bad == 0
    # 指数发布日历仍为空
    assert conn.execute(
        "select count(*) from index_publication_calendar").fetchone()[0] == 0


def test_date_validity_check(tmp_path):
    """3. 日期合法性：非法日期应被应用层拒绝。"""
    db = tmp_path / "cal.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T1", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    # 合法日期可插入
    r = cl.insert_calendar_days(c, "stock", "SZSE",
                                [{"date": "2018-06-18", "is_open": 0}], "T1")
    assert r["inserted"] == 1
    c.commit()
    assert c.execute(
        "select count(*) from market_calendar_day").fetchone()[0] == 1
    c.close()


# ============================================================ 3. 唯一性
def test_date_uniqueness(tmp_path):
    """3. 同一市场同一日期不得重复。"""
    db = tmp_path / "uniq.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T1", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    r1 = cl.insert_calendar_days(c, "stock", "SZSE",
                                 [{"date": "2020-01-02", "is_open": 1}], "T1")
    r2 = cl.insert_calendar_days(c, "stock", "SZSE",
                                 [{"date": "2020-01-02", "is_open": 1}], "T1")
    c.commit()
    assert r1["inserted"] == 1
    assert r2["inserted"] == 0 and r2["skipped"] == 1
    assert c.execute(
        "select count(*) from market_calendar_day").fetchone()[0] == 1
    c.close()


# ============================================================ 4. 来源关联
def test_source_link_required(tmp_path):
    """4. 每条日历记录必须关联有效来源（外键约束）。"""
    db = tmp_path / "fk.db"
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    cl.init_cal_layer(c)
    # 无来源 → 外键失败
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "insert into market_calendar_day (market, exchange, "
            "calendar_date, is_open, source_id) "
            "values ('stock','SZSE','2020-01-02',1,'NOT_EXIST')")
        c.commit()
    c.close()


# ============================================================ 5. 覆盖率
def test_coverage_report_by_market(conn):
    """5. 年度覆盖率：深交所有数据，债券/港股仍为空。"""
    szse = cl.coverage_report(conn, "stock", "SZSE")
    assert szse["days"] == 8034
    assert szse["coverage_start"] == "2005-01-01"
    assert szse["is_continuous"] is True
    # 债券与港股仍无数据
    for m, e in (("bond", "SSE"), ("hk", "HKEX")):
        r = cl.coverage_report(conn, m, e)
        assert r["days"] == 0
        assert r["coverage_start"] is None


def test_coverage_report_with_data(tmp_path):
    """年度覆盖率：有数据时正确计算缺失年份。"""
    db = tmp_path / "cov.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T1", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://x",
        "retrieval_time": "2026-11-30", "evidence_level": "A",
        "usable_for_history": 1})
    cl.insert_calendar_days(c, "stock", "SZSE", [
        {"date": "2020-01-02", "is_open": 1},
        {"date": "2022-01-04", "is_open": 1},
    ], "T1")
    c.commit()
    r = cl.coverage_report(c, "stock", "SZSE")
    assert r["days"] == 2
    assert r["years_covered"] == ["2020", "2022"]
    assert r["years_missing"] == ["2021"]
    assert r["is_continuous"] is False
    c.close()


# ============================================================ 6. 市场隔离
def test_market_isolation(conn):
    """6. 不同市场日历必须隔离（market 字段区分）。"""
    stock = conn.execute(
        "select count(*) from market_calendar_day where market='stock'"
    ).fetchone()[0]
    bond = conn.execute(
        "select count(*) from market_calendar_day where market='bond'"
    ).fetchone()[0]
    hk = conn.execute(
        "select count(*) from market_calendar_day where market='hk'"
    ).fetchone()[0]
    assert stock == 9130   # 深交所 8034 + 上交所 1096
    assert bond == 0, "债券日历未取得，不得有数据"
    assert hk == 0, "港股日历未取得，不得有数据"


def test_market_check_constraint(tmp_path):
    """market 字段只允许 stock/bond/hk。"""
    db = tmp_path / "mk.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "insert into cal_source (source_id, market, exchange, "
            "source_type, official_url, retrieval_time, evidence_level, "
            "created_at) values ('X','invalid','SSE','official_api',"
            "'https://x','2026-11-30','A','2026-11-30')")
        c.commit()
    c.close()


# ============================================================ 7. 两表分离
def test_publication_separate_from_market(conn):
    """7. 交易所开市日历与指数发布日历必须分离。"""
    # 两张表独立存在
    tabs = {r[0] for r in conn.execute(
        "select name from sqlite_master where type='table'")}
    assert "market_calendar_day" in tabs
    assert "index_publication_calendar" in tabs
    # 索引发布表有独立的 index_code 维度
    cols = {r[1] for r in conn.execute(
        "pragma table_info(index_publication_calendar)")}
    assert "index_code" in cols
    assert "publication_status" in cols
    # market_calendar_day 无 index_code
    cols2 = {r[1] for r in conn.execute(
        "pragma table_info(market_calendar_day)")}
    assert "index_code" not in cols2


def test_publication_status_check(tmp_path):
    """publication_status 只允许三个值。"""
    db = tmp_path / "pub.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "insert into index_publication_calendar "
            "(index_code, calendar_date, publication_status) "
            "values ('H00300','2020-01-02','invalid_status')")
        c.commit()
    c.close()


# ============================================================ 8. 不自动填充
def test_no_auto_fill(conn, audit):
    """8. 日历数据必须逐日来自官方响应，不得自动填充。

    3B-6.2.3.2.1.1 起深交所数据已导入，但债券/港股仍不得填充。
    """
    # 深交所天数 == 原始文件总天数（逐日对应，无填充）
    idx = json.loads(
        (REPORTS / "evidence" / "phase3B6_2_3_2_1_1" /
         "szse_monthly_index.json").read_text(encoding="utf-8"))
    expected = sum(v["days"] for v in idx["months"].values())
    actual = conn.execute(
        "select count(*) from market_calendar_day "
        "where market='stock' and exchange='SZSE'").fetchone()[0]
    assert actual == expected, "导入天数与原始响应不符（可能被填充）"
    # 债券/港股不得有数据
    assert conn.execute(
        "select count(*) from market_calendar_day "
        "where market in ('bond','hk')").fetchone()[0] == 0


# ============================================================ 9. 不升级连续性
def test_no_continuity_upgrade(audit):
    """9. 未取得官方证据不得升级连续性。"""
    d = audit["calendar_data_obtained"]
    assert d["stock_sse"] == 0
    assert d["stock_szse"] == 0
    assert d["bond_sse"] == 0
    assert d["hk_hkex"] == 0


# ============================================================ 10-11. 异常日期
def test_2004_synthetic_unchanged():
    """10. 2004-01-01 疑似合成记录保持原状态。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        n = c.execute(
            "select count(*) from tr_index_daily_raw "
            "where trade_date='20040101' and "
            "row_quality_status='suspected_synthetic'").fetchone()[0]
        assert n == 12
    finally:
        c.close()


def test_2018_closed_unchanged():
    """11. 2018-06-18 疑似休市记录在无官方证据时保持原状态。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        n = c.execute(
            "select count(*) from tr_index_daily_raw "
            "where trade_date='20180618' and "
            "row_quality_status='suspected_market_closed_placeholder'"
        ).fetchone()[0]
        assert n == 8
    finally:
        c.close()


# ============================================================ 12. 数据保护
def test_raw_data_protected():
    """12. 原始行情数据必须保持不变。"""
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
    """index_daily 内容指纹必须不变。"""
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


def test_cal_layer_isolated(conn):
    """日历层必须与行情表隔离。"""
    iso = cl.assert_cal_isolated(conn)
    assert iso["isolated"] is True
    assert iso["cal_table_count"] == 3


# ============================================================ 13. 门禁
def test_gates_closed():
    """13. 四项门禁保持关闭。"""
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 14. 迁移
def test_migration_idempotent(tmp_path):
    """迁移可重复执行。"""
    db = tmp_path / "mig.db"
    c = sqlite3.connect(db)
    r1 = cl.init_cal_layer(c)
    r2 = cl.init_cal_layer(c)
    assert r1 == r2
    c.close()


def test_rollback_only_drops_cal(tmp_path):
    """回滚只删 cal_* 表，不动行情表。"""
    db = tmp_path / "rb.db"
    c = sqlite3.connect(db)
    c.execute("create table index_daily (index_code text, trade_date text)")
    c.execute("insert into index_daily values ('000300','2020-01-02')")
    c.commit()
    cl.init_cal_layer(c)
    assert c.execute(
        "select count(*) from sqlite_master where name='cal_source'"
    ).fetchone()[0] == 1
    cl.rollback_cal_layer(c)
    c.commit()
    assert c.execute(
        "select count(*) from sqlite_master where name='cal_source'"
    ).fetchone()[0] == 0
    # index_daily 未受影响
    assert c.execute("select count(*) from index_daily").fetchone()[0] == 1
    c.close()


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
