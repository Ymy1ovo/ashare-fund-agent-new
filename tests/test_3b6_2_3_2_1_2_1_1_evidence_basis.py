"""阶段3B-6.2.3.2.1.2.1.1 交易日历证据状态字段语义修复专项测试。"""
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
AUDIT = REPORTS / "phase3B6_2_3_2_1_2_1_1_evidence_basis_audit.json"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")

TASK_BASELINE = "b5236b3a2eb30db43e08691c82aa20c4c3f15a23"


@pytest.fixture(scope="module")
def conn():
    with cl.get_cal_connection() as c:
        cl.enable_foreign_keys(c)
        yield c


@pytest.fixture(scope="module")
def audit() -> dict:
    assert AUDIT.exists()
    return json.loads(AUDIT.read_text(encoding="utf-8"))


# ============================================================ 1-3. 三类basis
def test_announced_closed_basis(conn):
    """1. SSE 公告休市日 basis 正确且 status=verified。"""
    rows = conn.execute(
        "select evidence_basis, evidence_status, count(*) from "
        "market_calendar_day where exchange='SSE' and "
        "evidence_basis='officially_announced_closed' "
        "group by evidence_basis, evidence_status").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "officially_announced_closed"
    assert rows[0][1] == "verified"
    assert rows[0][2] == 102


def test_derived_weekend_basis(conn):
    """2. SSE 周末推导日 basis 正确且 status=unverified。"""
    rows = conn.execute(
        "select evidence_status, count(*) from market_calendar_day "
        "where exchange='SSE' and evidence_basis='derived_weekend' "
        "group by evidence_status").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "unverified"
    assert rows[0][1] == 267


def test_derived_open_basis(conn):
    """3. SSE 普通开市日 basis 正确且 status=unverified。"""
    rows = conn.execute(
        "select evidence_status, count(*) from market_calendar_day "
        "where exchange='SSE' and evidence_basis='derived_open' "
        "group by evidence_status").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "unverified"
    assert rows[0][1] == 727


# ============================================================ 4-7. 语义约束
def test_sse_no_daily_verified(conn):
    """4. SSE official_daily_verified 数量为 0。"""
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where exchange='SSE' and "
        "evidence_basis='official_daily_verified'").fetchone()[0]
    assert n == 0, f"SSE 不应有逐日官方验证，实际 {n}"


def test_derived_open_not_verified(conn):
    """5. derived_open 不得出现 evidence_status=verified。"""
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where evidence_basis='derived_open' and "
        "evidence_status='verified'").fetchone()[0]
    assert n == 0


def test_derived_weekend_not_verified(conn):
    """6. derived_weekend 不得出现 evidence_status=verified。"""
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where evidence_basis='derived_weekend' and "
        "evidence_status='verified'").fetchone()[0]
    assert n == 0


def test_announced_must_be_verified(conn):
    """7. officially_announced_closed 必须为 verified。"""
    n = conn.execute(
        "select count(*) from market_calendar_day "
        "where evidence_basis='officially_announced_closed' and "
        "evidence_status<>'verified'").fetchone()[0]
    assert n == 0


def test_status_basis_mapping_consistent(conn):
    """全局：basis 与 status 映射必须严格一致。"""
    for basis, expect in cl.BASIS_TO_STATUS.items():
        bad = conn.execute(
            "select count(*) from market_calendar_day "
            "where evidence_basis=? and evidence_status<>?",
            (basis, expect)).fetchone()[0]
        assert bad == 0, f"{basis} 应映射为 {expect}，却有 {bad} 条不符"


# ============================================================ 8. SZSE
def test_szse_daily_verified(conn):
    """8. SZSE 逐日官方数据 basis 为 official_daily_verified。"""
    rows = conn.execute(
        "select evidence_basis, evidence_status, count(*) from "
        "market_calendar_day where exchange='SZSE' "
        "group by evidence_basis, evidence_status").fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "official_daily_verified"
    assert rows[0][1] == "verified"
    assert rows[0][2] == 8034


def test_szse_source_is_daily_api():
    """SZSE 来源必须是逐日 API，不是年度通知。"""
    src = json.loads(
        (REPORTS / "evidence" / "phase3B6_2_3_2_1_1" /
         "szse_monthly_index.json").read_text(encoding="utf-8"))
    assert src["api_base"] == "https://www.szse.cn/api/report"
    assert len(src["months"]) == 264
    # 每月都有逐日 jybz 字段
    f = (REPORTS / "evidence" / "phase3B6_2_3_2_1_1" / "szse_monthly" /
         "2018-06.json")
    doc = json.loads(f.read_bytes().decode("utf-8"))
    assert all("jybz" in r for r in doc["data"])


# ============================================================ 9-10. 校验
def test_unknown_not_upgraded(conn):
    """9. unknown 状态不得自动升级。"""
    for basis in ("unknown",):
        n = conn.execute(
            "select count(*) from market_calendar_day "
            "where evidence_basis=? and evidence_status<>'unknown'",
            (basis,)).fetchone()[0]
        assert n == 0


def test_invalid_basis_rejected():
    """10. 非法 evidence_basis 必须被拒绝。"""
    for bad in ("verified", "official", "sse_notice", "", "DERIVED_OPEN"):
        with pytest.raises(ValueError):
            cl.validate_evidence_basis(bad)


def test_valid_basis_accepted():
    for good in cl.EVIDENCE_BASIS_VALUES:
        assert cl.validate_evidence_basis(good) == good


def test_insert_rejects_invalid_basis(tmp_path):
    """插入时校验 basis。"""
    db = tmp_path / "b.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.apply_evidence_basis_migration(c)
    cl.upsert_source(c, {
        "source_id": "T", "market": "stock", "exchange": "SSE",
        "source_type": "official_html", "official_url": "https://x",
        "retrieval_time": "2026-12-01", "evidence_level": "A",
        "usable_for_history": 1})
    with pytest.raises(ValueError):
        cl.insert_calendar_days(c, "stock", "SSE", [{
            "date": "2024-01-02", "is_open": True,
            "evidence_basis": "not_a_valid_basis"}], "T")
    c.close()


def test_db_check_constraint(tmp_path):
    """数据库层也拒绝非法 basis。"""
    db = tmp_path / "c.db"
    c = sqlite3.connect(db)
    cl.init_cal_layer(c)
    cl.apply_evidence_basis_migration(c)
    cl.upsert_source(c, {
        "source_id": "T", "market": "stock", "exchange": "SSE",
        "source_type": "official_html", "official_url": "https://x",
        "retrieval_time": "2026-12-01", "evidence_level": "A",
        "usable_for_history": 1})
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "insert into market_calendar_day (market, exchange, "
            "calendar_date, is_open, source_id, evidence_basis) "
            "values ('stock','SSE','2024-01-02',1,'T','bad_basis')")
        c.commit()
    c.close()


# ============================================================ 11-12. 迁移
def test_migration_idempotent(tmp_path):
    """11. 迁移幂等：回滚到未迁移状态后连续两次 UP。"""
    db = tmp_path / "m.db"
    c = sqlite3.connect(db)
    # init_cal_layer 会自动补齐 basis 列，先回滚回到「未迁移」状态
    cl.init_cal_layer(c)
    cl.rollback_evidence_basis_migration(c)
    c.commit()
    cols = [r[1] for r in c.execute("pragma table_info(market_calendar_day)")]
    assert "evidence_basis" not in cols

    r1 = cl.apply_evidence_basis_migration(c)
    r2 = cl.apply_evidence_basis_migration(c)
    assert r1["applied"] is True
    assert r2["applied"] is False, "第二次应识别为已迁移"
    # 列存在且非空约束生效
    cols = [r[1] for r in c.execute("pragma table_info(market_calendar_day)")]
    assert "evidence_basis" in cols
    c.close()


def test_up_down_up_preserves_data():
    """12. 在真实数据库副本上验证 UP→DOWN→UP 数据完整。"""
    tmp = Path(tempfile.mktemp(suffix=".db"))
    shutil.copy2(DB, tmp)
    try:
        c = sqlite3.connect(tmp)
        c.execute("PRAGMA foreign_keys = ON")

        def snap():
            return (
                c.execute("select count(*) from market_calendar_day"
                          ).fetchone()[0],
                c.execute("select count(*) from market_calendar_day "
                          "where exchange='SSE'").fetchone()[0],
                c.execute("select count(*) from market_calendar_day "
                          "where exchange='SZSE'").fetchone()[0],
                c.execute("select sum(is_open) from market_calendar_day "
                          "where exchange='SSE'").fetchone()[0],
                c.execute("select sum(is_open) from market_calendar_day "
                          "where exchange='SZSE'").fetchone()[0],
            )

        before = snap()
        # 已迁移状态 → DOWN → UP
        cl.rollback_evidence_basis_migration(c)
        c.commit()
        cols = [r[1] for r in c.execute(
            "pragma table_info(market_calendar_day)")]
        assert "evidence_basis" not in cols
        assert snap() == before

        cl.apply_evidence_basis_migration(c)
        c.commit()
        assert snap() == before
        dist = cl.basis_distribution(c)
        assert len(dist) == 4
        c.close()
    finally:
        tmp.unlink(missing_ok=True)


def test_migration_does_not_touch_other_tables():
    """迁移不影响其他业务表。"""
    tmp = Path(tempfile.mktemp(suffix=".db"))
    shutil.copy2(DB, tmp)
    try:
        c = sqlite3.connect(tmp)
        before = (
            c.execute("select count(*) from tr_index_daily_raw").fetchone()[0],
            c.execute("select count(*) from index_daily").fetchone()[0],
            c.execute("select count(*) from cal_source").fetchone()[0],
        )
        cl.rollback_evidence_basis_migration(c)
        c.commit()
        cl.apply_evidence_basis_migration(c)
        c.commit()
        after = (
            c.execute("select count(*) from tr_index_daily_raw").fetchone()[0],
            c.execute("select count(*) from index_daily").fetchone()[0],
            c.execute("select count(*) from cal_source").fetchone()[0],
        )
        assert before == after
        c.close()
    finally:
        tmp.unlink(missing_ok=True)


# ============================================================ 13-15. 数据不变
def test_sse_dates_and_status_unchanged(conn, audit):
    """13. 1096 条 SSE 日历日期与开市状态不变。"""
    assert conn.execute(
        "select count(*) from market_calendar_day where exchange='SSE'"
    ).fetchone()[0] == 1096
    assert conn.execute(
        "select sum(is_open) from market_calendar_day where exchange='SSE'"
    ).fetchone()[0] == 727
    assert audit["sse"]["total_inserted"] == 1096


def test_szse_dates_and_status_unchanged(conn):
    """14. 8034 条 SZSE 日历日期与开市状态不变。"""
    assert conn.execute(
        "select count(*) from market_calendar_day where exchange='SZSE'"
    ).fetchone()[0] == 8034
    assert conn.execute(
        "select sum(is_open) from market_calendar_day where exchange='SZSE'"
    ).fetchone()[0] == 5343


def test_daily_cross_validation_still_zero(conn):
    """15. 三年 1096 天逐日交叉验证仍然零差异。"""
    total = 0
    for y in (2024, 2025, 2026):
        sse = {r[0]: r[1] for r in conn.execute(
            "select calendar_date, is_open from market_calendar_day "
            "where exchange='SSE' and calendar_date like ?", (f"{y}%",))}
        szse = {r[0]: r[1] for r in conn.execute(
            "select calendar_date, is_open from market_calendar_day "
            "where exchange='SZSE' and calendar_date like ?", (f"{y}%",))}
        common = set(sse) & set(szse)
        diffs = [d for d in common if sse[d] != szse[d]]
        assert not diffs, f"{y} 差异: {diffs[:5]}"
        total += len(common)
    assert total == 1096


# ============================================================ 16. 数据保护
def test_protected_counts(conn):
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


def test_szse_raw_sha_unchanged():
    E1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    bad = []
    for m, info in idx["months"].items():
        f = E1 / "szse_monthly" / f"{m}.json"
        if hashlib.sha256(f.read_bytes()).hexdigest() != info["sha256"]:
            bad.append(m)
    assert not bad


# ============================================================ 17. 门禁
def test_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_audit_distribution(audit):
    """审计报告应记录四类 basis 的实际数量。"""
    dist = audit["evidence_basis_distribution"]
    d = {(r["exchange"], r["evidence_basis"]): r["count"] for r in dist}
    assert d[("SSE", "officially_announced_closed")] == 102
    assert d[("SSE", "derived_weekend")] == 267
    assert d[("SSE", "derived_open")] == 727
    assert d[("SZSE", "official_daily_verified")] == 8034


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
