"""阶段3B-6.2.3.2.1.2.1.2 迁移回滚语义修复专项测试。

**全部在数据库副本上执行，不在正式库上做破坏性实验。**
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")
TASK_BASELINE = "bf4ee97626472e4126582521ed2e4bb65dd1f8ab"


# ---------------------------------------------------------------- 副本 fixture
@pytest.fixture(scope="module")
def copy_db(tmp_path_factory):
    # 使用 pytest 的临时目录，避免在项目根目录留下 .db 残file
    tmp = tmp_path_factory.mktemp("mig") / "copy.db"
    shutil.copy2(DB, tmp)
    yield tmp


@pytest.fixture
def conn(copy_db):
    c = sqlite3.connect(copy_db)
    c.isolation_level = None
    c.execute("PRAGMA foreign_keys = ON")
    yield c
    c.close()


def _mk_conn_with_basis(tmp_path) -> sqlite3.Connection:
    """构造含五种 basis 的临时库（用于 unknown 等边缘场景）。"""
    db = tmp_path / "synthetic.db"
    c = sqlite3.connect(db)
    c.isolation_level = None
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T1", "market": "stock", "exchange": "SSE",
        "source_type": "official_html", "official_url": "https://x",
        "retrieval_time": "2026-12-01", "evidence_level": "A",
        "usable_for_history": 1})
    cl.insert_calendar_days(c, "stock", "SSE", [
        {"date": "2024-01-01", "is_open": False,
         "evidence_basis": "officially_announced_closed",
         "note": "officially_announced_closed"},
        {"date": "2024-03-02", "is_open": False,
         "evidence_basis": "derived_weekend", "note": "derived_weekend"},
        {"date": "2024-01-02", "is_open": True,
         "evidence_basis": "derived_open", "note": "derived_open"},
        {"date": "2024-05-06", "is_open": True,
         "evidence_basis": "unknown", "note": "no_evidence"},
    ], "T1")
    cl.upsert_source(c, {
        "source_id": "T2", "market": "stock", "exchange": "SZSE",
        "source_type": "official_api", "official_url": "https://y",
        "retrieval_time": "2026-12-01", "evidence_level": "A",
        "usable_for_history": 1})
    cl.insert_calendar_days(c, "stock", "SZSE", [
        {"date": "2024-01-02", "is_open": True,
         "evidence_basis": "official_daily_verified",
         "note": "szse jybz=1 zrxh=2"},
    ], "T2")
    return c


# ============================================================ 1-5. 五种映射
def test_announced_rollback_stays_verified(conn):
    """1. officially_announced_closed 回滚后仍为 verified。"""
    r = cl.rollback_evidence_basis_migration(conn)
    assert r["rolled_back"] is True
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE' "
        "and calendar_date in (select calendar_date from market_calendar_day "
        "where note='officially_announced_closed') "
        "and evidence_status='verified'").fetchone()[0]
    assert n == 102


def test_daily_verified_rollback_stays_verified(conn):
    """2. official_daily_verified 回滚后仍为 verified。"""
    cl.rollback_evidence_basis_migration(conn)
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SZSE' "
        "and evidence_status='verified'").fetchone()[0]
    assert n == 8034


def test_derived_weekend_rollback_unverified(conn):
    """3. derived_weekend 回滚后为 unverified（不得升级）。"""
    cl.rollback_evidence_basis_migration(conn)
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE' "
        "and evidence_status='unverified' and is_open=0 "
        "and note='derived_weekend'").fetchone()[0]
    assert n == 267


def test_derived_open_rollback_unverified(conn):
    """4. derived_open 回滚后为 unverified（不得升级）。"""
    cl.rollback_evidence_basis_migration(conn)
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE' "
        "and evidence_status='unverified' and is_open=1 "
        "and note='derived_open'").fetchone()[0]
    assert n == 727


def test_unknown_rollback_stays_unknown(tmp_path):
    """5. unknown 回滚后仍为 unknown（不得升级为 verified/unverified）。"""
    c = _mk_conn_with_basis(tmp_path)
    before = c.execute(
        "select evidence_status from market_calendar_day "
        "where calendar_date='2024-05-06'").fetchone()[0]
    assert before == "unknown"
    cl.rollback_evidence_basis_migration(c)
    after = c.execute(
        "select evidence_status from market_calendar_day "
        "where calendar_date='2024-05-06'").fetchone()[0]
    assert after == "unknown", f"unknown 被错误改为 {after}"
    c.close()


def test_rollback_never_promotes(tmp_path):
    """回滚后不得有任何 derived/unknown 被提升为 verified。"""
    c = _mk_conn_with_basis(tmp_path)
    cl.rollback_evidence_basis_migration(c)
    # 注意：SSE 与 SZSE 存在同一天（2024-01-02），必须按 (exchange, date) 取键
    rows = dict(c.execute(
        "select exchange || '|' || calendar_date, evidence_status "
        "from market_calendar_day").fetchall())
    assert rows["SSE|2024-01-01"] == "verified"       # announced
    assert rows["SSE|2024-03-02"] == "unverified"     # derived_weekend
    assert rows["SSE|2024-01-02"] == "unverified"     # derived_open
    assert rows["SSE|2024-05-06"] == "unknown"        # unknown
    assert rows["SZSE|2024-01-02"] == "verified"      # daily_verified
    c.close()


# ============================================================ 6-8. 结构
def test_column_dropped_after_down(conn):
    """6. DOWN 执行后不存在 evidence_basis 字段。"""
    cl.rollback_evidence_basis_migration(conn)
    cols = [r[1] for r in conn.execute(
        "pragma table_info(market_calendar_day)")]
    assert "evidence_basis" not in cols
    assert "evidence_status" in cols


def test_row_count_unchanged(conn):
    """7. DOWN 后记录总数不变。"""
    before = conn.execute(
        "select count(*) from market_calendar_day").fetchone()[0]
    cl.rollback_evidence_basis_migration(conn)
    after = conn.execute(
        "select count(*) from market_calendar_day").fetchone()[0]
    assert before == after == 9130


def test_exchange_counts_unchanged(conn):
    """8. DOWN 后各交易所记录数不变。"""
    before = dict(conn.execute(
        "select exchange, count(*) from market_calendar_day "
        "group by exchange").fetchall())
    cl.rollback_evidence_basis_migration(conn)
    after = dict(conn.execute(
        "select exchange, count(*) from market_calendar_day "
        "group by exchange").fetchall())
    assert before == after
    assert after == {"SSE": 1096, "SZSE": 8034}


# ============================================================ 9-12. 字段不变
def test_is_open_unchanged(conn):
    """9. DOWN 不得修改 is_open。"""
    before = dict(conn.execute(
        "select calendar_date || '|' || exchange, is_open "
        "from market_calendar_day").fetchall())
    cl.rollback_evidence_basis_migration(conn)
    after = dict(conn.execute(
        "select calendar_date || '|' || exchange, is_open "
        "from market_calendar_day").fetchall())
    assert before == after


def test_calendar_date_unchanged(conn):
    """10. DOWN 不得修改 calendar_date。"""
    before = sorted(r[0] for r in conn.execute(
        "select calendar_date from market_calendar_day"))
    cl.rollback_evidence_basis_migration(conn)
    after = sorted(r[0] for r in conn.execute(
        "select calendar_date from market_calendar_day"))
    assert before == after


def test_source_id_unchanged(conn):
    """11. DOWN 不得修改 source_id。"""
    before = sorted(r[0] for r in conn.execute(
        "select source_id from market_calendar_day"))
    cl.rollback_evidence_basis_migration(conn)
    after = sorted(r[0] for r in conn.execute(
        "select source_id from market_calendar_day"))
    assert before == after


def test_note_unchanged(conn):
    """12. DOWN 不得修改 note。"""
    before = sorted(r[0] or "" for r in conn.execute(
        "select note from market_calendar_day"))
    cl.rollback_evidence_basis_migration(conn)
    after = sorted(r[0] or "" for r in conn.execute(
        "select note from market_calendar_day"))
    assert before == after


# ============================================================ 13-14. DOWN→UP
def test_down_up_no_unknown_promotion(tmp_path):
    """13. DOWN→UP 不会将 unknown 自动升级。"""
    c = _mk_conn_with_basis(tmp_path)
    cl.rollback_evidence_basis_migration(c)
    cl.apply_evidence_basis_migration(c)
    row = c.execute(
        "select evidence_basis, evidence_status from market_calendar_day "
        "where calendar_date='2024-05-06'").fetchone()
    assert row[0] == "unknown", f"basis 被猜为 {row[0]}"
    assert row[1] == "unknown", f"status 被改为 {row[1]}"
    c.close()


def test_down_up_no_derived_promotion(conn):
    """14. DOWN→UP 不会把 derived 恢复成官方逐日确认。"""
    cl.rollback_evidence_basis_migration(conn)
    cl.apply_evidence_basis_migration(conn)
    n = conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE' "
        "and evidence_basis='official_daily_verified'").fetchone()[0]
    assert n == 0, f"SSE 不应出现 official_daily_verified，实际 {n}"
    # derived 两类应通过 note 恢复（见报告限制说明）
    d = dict(conn.execute(
        "select evidence_basis, count(*) from market_calendar_day "
        "where exchange='SSE' group by evidence_basis").fetchall())
    assert d.get("derived_open") == 727
    assert d.get("derived_weekend") == 267
    assert d.get("officially_announced_closed") == 102


# ============================================================ 15-16. 幂等
def test_double_down_no_error(conn):
    """15. 连续执行两次 DOWN 不产生异常。"""
    r1 = cl.rollback_evidence_basis_migration(conn)
    r2 = cl.rollback_evidence_basis_migration(conn)
    assert r1["rolled_back"] is True
    assert r2["rolled_back"] is False
    assert "无需回滚" in r2["reason"]


def test_double_up_no_error(conn):
    """16. 连续执行两次 UP 不产生异常。"""
    cl.rollback_evidence_basis_migration(conn)
    r1 = cl.apply_evidence_basis_migration(conn)
    r2 = cl.apply_evidence_basis_migration(conn)
    assert r1["applied"] is True
    assert r2["applied"] is False
    assert "已迁移" in r2["reason"]


# ============================================================ 17. 原子性
def test_no_half_migrated_state(tmp_path):
    """17. 迁移失败时不得留下半迁移状态。"""
    db = tmp_path / "atomic.db"
    c = sqlite3.connect(db)
    c.isolation_level = None
    cl.init_cal_layer(c)
    cl.upsert_source(c, {
        "source_id": "T1", "market": "stock", "exchange": "SSE",
        "source_type": "official_html", "official_url": "https://x",
        "retrieval_time": "2026-12-01", "evidence_level": "A",
        "usable_for_history": 1})
    cl.insert_calendar_days(c, "stock", "SSE", [
        {"date": "2024-01-02", "is_open": True,
         "evidence_basis": "derived_open", "note": "derived_open"}], "T1")
    cl.rollback_evidence_basis_migration(c)
    assert "evidence_basis" not in [
        r[1] for r in c.execute("pragma table_info(market_calendar_day)")]

    # 注入一条会失败的语句（CHECK 约束冲突），验证整体回滚
    bad_sql = (
        "ALTER TABLE market_calendar_day ADD COLUMN evidence_basis TEXT "
        "NOT NULL DEFAULT 'unknown' "
        "CHECK (evidence_basis IN ('derived_open'));"
        "UPDATE market_calendar_day SET evidence_basis='invalid_value';"
    )
    with pytest.raises(sqlite3.Error):
        cl._run_atomic_script(c, bad_sql)
    # 失败后列不应残留
    cols = [r[1] for r in c.execute("pragma table_info(market_calendar_day)")]
    assert "evidence_basis" not in cols, "迁移失败却留下半迁移列"
    c.close()


# ============================================================ 18. 其他表
def test_other_tables_untouched(copy_db):
    """18. 其他业务表不受影响。"""
    c = sqlite3.connect(copy_db)
    c.isolation_level = None
    c.execute("PRAGMA foreign_keys = ON")
    before = {
        "tr_index_daily_raw": c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0],
        "index_daily": c.execute(
            "select count(*) from index_daily").fetchone()[0],
        "cal_source": c.execute(
            "select count(*) from cal_source").fetchone()[0],
        "index_publication_calendar": c.execute(
            "select count(*) from index_publication_calendar").fetchone()[0],
    }
    cl.rollback_evidence_basis_migration(c)
    cl.apply_evidence_basis_migration(c)
    after = {
        "tr_index_daily_raw": c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0],
        "index_daily": c.execute(
            "select count(*) from index_daily").fetchone()[0],
        "cal_source": c.execute(
            "select count(*) from cal_source").fetchone()[0],
        "index_publication_calendar": c.execute(
            "select count(*) from index_publication_calendar").fetchone()[0],
    }
    assert before == after
    assert after["tr_index_daily_raw"] == 55942
    assert after["index_daily"] == 50603
    c.close()


# ============================================================ 附加：正式库状态
def test_live_db_still_migrated():
    """正式库仍处于已迁移状态，五类分布正确。"""
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        dist = dict(c.execute(
            "select evidence_basis, count(*) from market_calendar_day "
            "group by evidence_basis").fetchall())
        assert dist == {
            "officially_announced_closed": 102,
            "derived_weekend": 267,
            "derived_open": 727,
            "official_daily_verified": 8034,
        }
    finally:
        c.close()


def test_no_unconditional_verified_in_down_sql():
    """DOWN SQL 不得包含无条件 verified 更新。"""
    sql = (ROOT / "migrations" /
           "phase3b6_2_3_2_1_2_1_1_evidence_basis_down.sql").read_text(
        encoding="utf-8")
    # 去掉注释行
    body = "\n".join(ln for ln in sql.splitlines()
                     if not ln.strip().startswith("--"))
    assert "SET evidence_status = 'verified'" in body
    # 每条 verified 更新都必须带 WHERE evidence_basis 条件
    for stmt in body.split(";"):
        s = stmt.strip()
        if "SET evidence_status = 'verified'" in s:
            assert "WHERE evidence_basis" in s, f"无条件升级: {s[:80]}"


def test_baseline_recorded():
    assert TASK_BASELINE == "bf4ee97626472e4126582521ed2e4bb65dd1f8ab"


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
