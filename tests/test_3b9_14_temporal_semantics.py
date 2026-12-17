"""阶段 3B-9.14 第一批 0B-2：基金数据层时间语义与日期可靠性专项测试。

全部使用 tmp_path 临时数据库/临时目录，不联网、不触碰正式库与前瞻资产。
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.forward_observation import store as FWD_STORE  # noqa: E402
from app.fund.forward_observation.parse import ParsedNav  # noqa: E402
from app.fund.ingest import FundIngestor, IngestStats  # noqa: E402
from app.fund.ingest_user_funds import ST_INGESTED, UserFundIngestor  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.models import AumRecord, FundMasterRecord, FundShareClassRecord  # noqa: E402
from app.fund.normalize import to_iso_date  # noqa: E402
from app.fund.repo_base import now_iso, parse_timestamp_utc, timestamp_sort_key  # noqa: E402
from app.fund.repository import FundRepository  # noqa: E402


def _make_db(tmp_path: Path, name: str = "temporal.db") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _rows(db: Path, sql: str, params=()) -> list[dict]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _assert_aware_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    assert dt.tzinfo is not None, ts
    assert dt.utcoffset() == timedelta(0), ts
    return dt


def _basic_fakes():
    def basic(code):
        return {"name": "时间语义测试基金", "full_name": "时间语义测试基金全称",
                "company": "测试基金公司", "type": "股票型-普通",
                "benchmark": "沪深300指数收益率×95%", "custodian": "测试银行",
                "established": "2020-01-01"}

    def nav(code, kind):
        if kind == "unit":
            return [{"nav_date": "2024-01-01", "unit_nav": 1.0},
                    {"nav_date": "2024-01-02", "unit_nav": 1.1}]
        return [{"nav_date": "2024-01-01", "acc_nav": 1.2},
                {"nav_date": "2024-01-02", "acc_nav": 1.3}]

    return basic, nav


# ================================================================ 1. 新写入 ingested_at 带明确时区
def test_now_iso_is_utc_aware_and_close_to_utc_now():
    ts = now_iso()
    dt = _assert_aware_utc(ts)
    assert abs((datetime.now(timezone.utc) - dt).total_seconds()) < 5
    assert ts.endswith("+00:00")


def test_new_ingest_writes_utc_aware_ingested_at(tmp_path):
    db = _make_db(tmp_path)
    basic, nav = _basic_fakes()
    ing = UserFundIngestor(db, fetch_basic=basic, fetch_nav=nav,
                           fetch_dividend=lambda c: [])
    r1 = ing.ingest_one("098001")
    assert r1.status == ST_INGESTED, r1.reason

    # 刷新路径写入的新日期同样使用带时区 UTC 时间。
    def nav2(code, kind):
        rows = [dict(x) for x in nav(code, kind)]
        if kind == "unit":
            rows.append({"nav_date": "2024-01-03", "unit_nav": 1.2})
        else:
            rows.append({"nav_date": "2024-01-03", "acc_nav": 1.4})
        return rows

    ing2 = UserFundIngestor(db, fetch_basic=basic, fetch_nav=nav2,
                            fetch_dividend=lambda c: [])
    r2 = ing2.ingest_one("098001")
    assert r2.status == "refreshed", r2.reason

    for table in ("fund_master", "fund_share_classes", "fund_nav_daily"):
        for row in _rows(db, f"SELECT ingested_at FROM {table}"):
            _assert_aware_utc(row["ingested_at"])
    new_row = _rows(db, "SELECT ingested_at FROM fund_nav_daily "
                        "WHERE nav_date='2024-01-03'")[0]
    _assert_aware_utc(new_row["ingested_at"])


# ================================================================ 2-3. UTC 转换与北京时间净值日期
def test_utc_conversion_and_beijing_nav_date_do_not_shift():
    utc = timezone.utc
    # 2026-11-11 16:00 UTC = 2026-11-12 00:00 Asia/Shanghai
    assert to_iso_date(datetime(2026, 11, 11, 16, 0, tzinfo=utc)) == "2026-11-12"
    assert to_iso_date(datetime(2026, 11, 11, 23, 59, tzinfo=utc)) == "2026-11-12"
    assert to_iso_date(datetime(2026, 11, 11, 15, 59, tzinfo=utc)) == "2026-11-11"
    assert to_iso_date("2026-11-11T16:00:00+00:00") == "2026-11-12"
    assert to_iso_date("2026-11-11T16:00:00Z") == "2026-11-12"
    assert to_iso_date("2026-11-11T15:59:59Z") == "2026-11-11"
    # 上海本地时区输入保持当地日历日
    sh = timezone(timedelta(hours=8))
    assert to_iso_date(datetime(2026, 11, 11, 0, 0, tzinfo=sh)) == "2026-11-11"
    assert to_iso_date(datetime(2026, 11, 11, 23, 30, tzinfo=sh)) == "2026-11-11"
    # naive datetime 与纯日期/无时区字符串不猜时区，保持原日期
    assert to_iso_date(datetime(2026, 11, 11, 16, 0)) == "2026-11-11"
    assert to_iso_date("2026-11-11") == "2026-11-11"
    assert to_iso_date("2026-11-11 00:00:00") == "2026-11-11"
    assert to_iso_date("2024-04-29 00:00:00") == "2024-04-29"
    assert to_iso_date(None) is None


# ================================================================ 4-5. 历史 naive 时间兼容与混合排序
def test_legacy_naive_timestamp_is_readable_and_not_treated_as_utc(tmp_path):
    legacy = "2026-11-19T13:41:30"
    aware_same_instant = "2026-11-19T05:41:30+00:00"
    # 历史 naive 时间来自本地时钟 Asia/Shanghai，仅用于比较时解释，不改写原值
    dt_legacy = parse_timestamp_utc(legacy)
    assert dt_legacy == datetime(2026, 11, 19, 5, 41, 30, tzinfo=timezone.utc)
    assert dt_legacy != datetime(2026, 11, 19, 13, 41, 30, tzinfo=timezone.utc)
    assert parse_timestamp_utc(aware_same_instant) == dt_legacy
    assert parse_timestamp_utc("2026-11-19T13:41:30+08:00") == dt_legacy
    assert parse_timestamp_utc("2026-11-19T05:41:30Z") == dt_legacy

    # 历史 naive 字符串在库中原样保留，新写入为 UTC-aware，不批量重写历史
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary="098002", fund_name="历史时间测试基金",
        source="akshare.fund_individual_basic_info_xq", ingested_at=legacy))
    row = repo.get_master(fid)
    assert row["ingested_at"] == legacy
    assert parse_timestamp_utc(row["ingested_at"]) == dt_legacy


def test_mixed_timestamp_formats_sort_chronologically():
    values = [
        "2026-11-19T13:41:30",          # legacy naive → 05:41:30Z
        "2026-11-19T06:00:00+00:00",    # 06:00Z
        "2026-11-19T05:00:00+00:00",    # 05:00Z
        "2026-11-19T14:00:00+08:00",    # 06:00Z
        "2026-11-19T23:59:59Z",         # 23:59:59Z
        "2026-11-20T00:00:01",          # legacy naive → 2026-11-19T16:00:01Z
    ]
    ordered = sorted(values, key=timestamp_sort_key)
    assert ordered == [
        "2026-11-19T05:00:00+00:00",
        "2026-11-19T13:41:30",
        "2026-11-19T06:00:00+00:00",
        "2026-11-19T14:00:00+08:00",
        "2026-11-20T00:00:01",
        "2026-11-19T23:59:59Z",
    ]
    # 直接比较两个解析结果不抛 TypeError，且同一瞬间相等
    assert parse_timestamp_utc(values[1]) == parse_timestamp_utc(values[3])
    assert parse_timestamp_utc(values[0]) < parse_timestamp_utc(values[1])
    with pytest.raises(ValueError):
        parse_timestamp_utc("not-a-timestamp")


# ================================================================ 6-8. AUM report_date
def _seed_fund(repo: FundRepository, code: str) -> int:
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary=code, fund_name="AUM测试基金" + code,
        source="akshare.fund_individual_basic_info_xq",
        ingested_at=now_iso()))
    repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code=code, share_class_name="AUM测试基金" + code,
        source="akshare.fund_individual_basic_info_xq", ingested_at=now_iso()))
    return fid


def test_aum_missing_report_date_is_null_not_today(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    fid = _seed_fund(repo, "098010")
    ing = FundIngestor(db)
    stats = IngestStats()
    n = ing.ingest_aum("098010", fid, aum_total=123.45, report_date=None, stats=stats)
    assert n == 1
    rows = _rows(db, "SELECT * FROM fund_aum_history WHERE fund_id=?", (fid,))
    assert len(rows) == 1
    assert rows[0]["report_date"] is None
    assert rows[0]["report_date"] != date.today().isoformat()
    _assert_aware_utc(rows[0]["ingested_at"])
    assert rows[0]["aum_total"] == pytest.approx(123.45)

    # 空字符串同样视为未知，不兜底当天；同一基金/来源的未知报告期视为同一幂等桶，不重复插入也不覆盖
    n2 = ing.ingest_aum("098010", fid, aum_total=200.0, report_date="", stats=stats)
    assert n2 == 1
    rows2 = _rows(db, "SELECT * FROM fund_aum_history WHERE fund_id=?", (fid,))
    assert len(rows2) == 1
    assert rows2[0]["report_date"] is None
    assert rows2[0]["aum_total"] == pytest.approx(123.45)

    # 未知报告期重复写入同值/同源保持幂等
    n3 = ing.ingest_aum("098010", fid, aum_total=123.45, report_date=None, stats=stats)
    assert n3 == 1
    rows3 = _rows(db, "SELECT * FROM fund_aum_history WHERE fund_id=?", (fid,))
    assert len(rows3) == 1


def test_aum_explicit_report_date_preserved(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    fid = _seed_fund(repo, "098011")
    ing = FundIngestor(db)
    n = ing.ingest_aum("098011", fid, aum_total=88.8,
                       report_date="2024-12-31", stats=IngestStats())
    assert n == 1
    row = _rows(db, "SELECT * FROM fund_aum_history WHERE fund_id=?", (fid,))[0]
    assert row["report_date"] == "2024-12-31"
    _assert_aware_utc(row["ingested_at"])
    # 重复写入同一报告期幂等
    ing.ingest_aum("098011", fid, aum_total=88.8,
                   report_date="2024-12-31", stats=IngestStats())
    assert len(_rows(db, "SELECT * FROM fund_aum_history WHERE fund_id=?", (fid,))) == 1


def test_aum_unknown_report_date_never_treated_as_latest(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    fid = _seed_fund(repo, "098012")
    src = "akshare.fund_individual_basic_info_xq"
    ts = now_iso()
    for rd, val in (("2024-03-31", 10.0), (None, 30.0), ("2024-12-31", 20.0)):
        repo.add_aum(AumRecord(report_date=rd, source=src, ingested_at=ts,
                               aum_total=val, aum_unit="CNY"), fund_id=fid)
    rows = repo.list_aum(fid)
    assert [r["report_date"] for r in rows] == ["2024-03-31", "2024-12-31", None]
    assert [r["aum_total"] for r in rows] == [10.0, 20.0, 30.0]
    latest = repo.latest_aum(fid)
    assert latest is not None
    assert latest["report_date"] == "2024-12-31"
    assert latest["aum_total"] == pytest.approx(20.0)

    fid2 = _seed_fund(repo, "098013")
    repo.add_aum(AumRecord(report_date=None, source=src, ingested_at=ts,
                           aum_total=5.0, aum_unit="CNY"), fund_id=fid2)
    assert repo.latest_aum(fid2) is None


# ================================================================ 9-10. 前瞻时间字段边界
def test_first_observed_at_not_overwritten_and_published_at_stays_null(tmp_path):
    root = tmp_path / "fwd"
    recs = [ParsedNav(nav_date="2026-12-15", nav_value=1.0, nav_type="net_value")]
    first_ts = "2026-12-15T15:01:00+00:00"
    later_ts = "2026-12-16T15:02:00+00:00"
    r1 = FWD_STORE.record_observations(
        root, "099999", "net_value", "test_source", "L4_third_party_structured",
        recs, first_ts, "obs-1")
    assert r1["new_first"] == 1
    r2 = FWD_STORE.record_observations(
        root, "099999", "net_value", "test_source", "L4_third_party_structured",
        recs, later_ts, "obs-2")
    assert r2["repeated"] == 1 and r2["new_first"] == 0

    reg = FWD_STORE.load_registry(root)
    entry = reg["observations"]["099999|2026-12-15|net_value"]
    assert entry["first_observed_at_utc"] == first_ts
    assert entry["first_observed_at_utc"] != later_ts
    assert [h["observed_at_utc"] for h in entry["history"]] == [first_ts, later_ts]
    # 无官方发布时间证据：published_at 保持缺失/未知，不按首次观察或净值日推断
    assert entry.get("published_at") is None
    assert "published_at" not in entry
    assert entry["first_observed_at_utc"] != entry["nav_date"]
    _assert_aware_utc(entry["first_observed_at_utc"])


# ================================================================ 11. 迁移幂等与数据保留
OLD_AUM_DDL = """
CREATE TABLE fund_aum_history (
    aum_id INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id INTEGER REFERENCES fund_master(fund_id) ON DELETE CASCADE,
    share_class_id INTEGER REFERENCES fund_share_classes(share_class_id) ON DELETE CASCADE,
    report_date TEXT NOT NULL,
    aum_total REAL,
    shares_total REAL,
    aum_unit TEXT,
    source TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    announcement_id TEXT,
    announcement_url TEXT,
    evidence_level TEXT,
    disclosed_at TEXT,
    detail TEXT,
    CHECK (fund_id IS NOT NULL OR share_class_id IS NOT NULL)
);
CREATE INDEX idx_fund_aum_report ON fund_aum_history(report_date);
CREATE UNIQUE INDEX uq_fund_aum_natural
    ON fund_aum_history(
        COALESCE(fund_id, -1), COALESCE(share_class_id, -1), report_date, source);
CREATE INDEX idx_fund_aum_evidence ON fund_aum_history(evidence_level);
"""


def _old_aum_db(tmp_path: Path) -> Path:
    db = tmp_path / "old_aum.db"
    conn = sqlite3.connect(db)
    try:
        conn.executescript(OLD_AUM_DDL)
        conn.execute(
            "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, "
            "shares_total, aum_unit, source, ingested_at, evidence_level, detail) "
            "VALUES (1,'2024-03-31',10.0,100.0,'亿元','src_a','2026-11-19T13:38:56','C','{}')")
        conn.execute(
            "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, "
            "aum_unit, source, ingested_at) "
            "VALUES (1,'2024-12-31',20.0,'亿元','src_a','2026-11-19T13:38:57')")
        conn.commit()
    finally:
        conn.close()
    return db


def test_migration_makes_report_date_nullable_idempotently_and_preserves_rows(tmp_path):
    from app.fund.migration_3b9_14 import ensure_aum_report_date_nullable

    db = _old_aum_db(tmp_path)
    before = _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id")
    before_cols = [r["name"] for r in _rows(db, "PRAGMA table_info(fund_aum_history)")]
    info = {r["name"]: r for r in _rows(db, "PRAGMA table_info(fund_aum_history)")}
    assert info["report_date"]["notnull"] == 1  # old: NOT NULL

    r1 = ensure_aum_report_date_nullable(db)
    assert r1["changed"] is True
    assert r1["rows"] == 2
    after = _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id")
    assert after == before
    info2 = {r["name"]: r for r in _rows(db, "PRAGMA table_info(fund_aum_history)")}
    assert info2["report_date"]["notnull"] == 0  # now nullable
    assert [r["name"] for r in _rows(db, "PRAGMA table_info(fund_aum_history)")] == before_cols
    # 唯一索引已重建并兼容 NULL
    idx_sql = {r["name"]: r["sql"] for r in _rows(
        db, "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='fund_aum_history'")}
    assert "COALESCE(report_date" in idx_sql["uq_fund_aum_natural"]
    assert "idx_fund_aum_report" in idx_sql
    # 迁移后可写入未知报告期
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, "
            "aum_unit, source, ingested_at) VALUES (1, NULL, 30.0, '亿元', 'src_b', ?)",
            (now_iso(),))
        conn.commit()
        # 同源同基金重复未知报告期被唯一索引拒绝
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO fund_aum_history (fund_id, report_date, aum_total, "
                "aum_unit, source, ingested_at) VALUES (1, NULL, 31.0, '亿元', 'src_b', ?)",
                (now_iso(),))
    finally:
        conn.close()

    # 重复执行不改变已迁移数据
    snapshot = _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id")
    r2 = ensure_aum_report_date_nullable(db)
    assert r2["changed"] is False
    assert _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id") == snapshot
    assert _rows(db, "PRAGMA integrity_check")[0]["integrity_check"] == "ok"


def test_migration_rolls_back_on_failure(tmp_path):
    from app.database.db import get_connection
    from app.fund.migration_3b9_14 import ensure_aum_report_date_nullable

    db = _old_aum_db(tmp_path)
    before = _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id")
    with pytest.raises(RuntimeError, match="injected"):
        with get_connection(db) as conn:
            ensure_aum_report_date_nullable(conn)
            raise RuntimeError("injected failure after migration")
    info = {r["name"]: r for r in _rows(db, "PRAGMA table_info(fund_aum_history)")}
    assert info["report_date"]["notnull"] == 1  # 回滚：仍是旧 NOT NULL 结构
    assert _rows(db, "SELECT * FROM fund_aum_history ORDER BY aum_id") == before


def test_fresh_schema_is_already_nullable_and_migration_is_noop(tmp_path):
    from app.fund.migration_3b9_14 import ensure_aum_report_date_nullable

    db = _make_db(tmp_path)
    info = {r["name"]: r for r in _rows(db, "PRAGMA table_info(fund_aum_history)")}
    assert info["report_date"]["notnull"] == 0
    r = ensure_aum_report_date_nullable(db)
    assert r["changed"] is False


def test_ingest_3b4_4_aum_ingested_at_is_utc_and_missing_date_is_unknown(tmp_path):
    from app.fund import ingest_3b4_4 as M

    db = _make_db(tmp_path)
    # 构造最小 share_class 供 ingest_aum 写入（000051 存在于 aum_history.json）
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "lifecycle_status, source, ingested_at) VALUES (1,'000051','测试', 'unknown','t', ?)",
            (now_iso(),))
        conn.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, source, ingested_at) VALUES (1,1,'000051','测试',1,'t',?)",
            (now_iso(),))
        conn.commit()
    finally:
        conn.close()
    st = M.ingest_aum(db)
    assert st["inserted"] > 0
    rows = _rows(db, "SELECT report_date, ingested_at FROM fund_aum_history")
    assert rows
    for row in rows:
        assert row["report_date"]  # 来自 JSON 的明确日期保持原日期
        _assert_aware_utc(row["ingested_at"])
        assert row["ingested_at"] != "2026-11-20T13:45:00"
