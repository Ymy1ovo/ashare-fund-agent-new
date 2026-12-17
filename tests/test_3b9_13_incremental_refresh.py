"""阶段 3B-9.13 第一批 0B-1：场外基金净值增量刷新与历史值保护。"""
from __future__ import annotations

import math
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.ingest_user_funds import (  # noqa: E402
    ST_ALREADY_PRESENT, ST_FAILED, ST_INGESTED, ST_REJECTED, ST_REFRESHED,
    UserFundIngestor, db_fingerprint,
)
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.models import FundMasterRecord, FundShareClassRecord, NavRecord  # noqa: E402
from app.fund.repo_nav import NavRepository  # noqa: E402
from app.fund.repository import FundRepository  # noqa: E402

NAV_CODE = "099001"
MONEY_CODE = "099002"
SOURCE_NAV = "akshare.fund_open_fund_info_em"


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "refresh.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _dates(start: str, n: int) -> list[str]:
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _nav_rows(start: str, unit_values: list, acc_values: list | None = None):
    dates = _dates(start, len(unit_values))
    unit = [{"nav_date": d, "unit_nav": v} for d, v in zip(dates, unit_values)]
    if acc_values is None:
        acc = []
    else:
        acc = [{"nav_date": d, "acc_nav": v} for d, v in zip(dates, acc_values)]
    return unit, acc


def _basic(name="测试增量股票基金", ftype="股票型-普通"):
    return lambda code: {
        "name": name, "full_name": name + "全称", "company": "测试基金公司",
        "type": ftype, "benchmark": "沪深300指数收益率×95%",
        "custodian": "测试银行", "established": "2020-01-01",
    }


def _nav_ingestor(db: Path, code: str, unit: list, acc: list, *,
                  fetch_basic=None, fetch_nav=None):
    if fetch_nav is None:
        def fetch_nav(c, kind):
            rows = unit if kind == "unit" else acc
            return [dict(r) for r in rows]
    return UserFundIngestor(
        db, fetch_basic=fetch_basic or _basic(), fetch_nav=fetch_nav,
        fetch_dividend=lambda c: [],
    )


def _money_ingestor(db: Path, code: str, rows: list, *, fetch_money=None,
                    fetch_basic=None):
    return UserFundIngestor(
        db,
        fetch_basic=fetch_basic or _basic("测试货币基金", "货币型"),
        fetch_nav=lambda c, k: [],
        fetch_money=fetch_money or (lambda c: [dict(r) for r in rows]),
        fetch_dividend=lambda c: [],
    )


def _existing_nav(db: Path, start="2024-01-01", n=4, base=1.0):
    unit_values = [round(base + i * 0.01, 6) for i in range(n)]
    acc_values = [round(v + 0.2, 6) for v in unit_values]
    unit, acc = _nav_rows(start, unit_values, acc_values)
    first = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert first.status == ST_INGESTED, first.reason
    return unit_values, acc_values


def _all_rows(db: Path, sql: str, params=()) -> list[dict]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _money_rows(start: str, p10_values: list, seven_values: list | None = None):
    dates = _dates(start, len(p10_values))
    if seven_values is None:
        seven_values = [2.5] * len(p10_values)
    return [{"nav_date": d, "per_10k_yield": p, "seven_day_annual": s}
            for d, p, s in zip(dates, p10_values, seven_values)]


def _refresh_key_counts(r) -> dict:
    return {k: r.refresh[k] for k in
            ("inserted", "unchanged", "updated", "rejected", "failed")}


# ================================================================ 首次导入与增量
def test_new_fund_initial_ingest_reports_inserted(tmp_path):
    db = _make_db(tmp_path)
    unit, acc = _nav_rows("2024-01-01", [1.0, 1.1, 1.2], [1.2, 1.3, 1.4])
    r = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert r.status == ST_INGESTED
    assert r.refresh["outcome"] == "inserted"
    assert _refresh_key_counts(r) == {
        "inserted": 3, "unchanged": 0, "updated": 0, "rejected": 0, "failed": 0}
    assert r.as_dict()["refresh"]["inserted"] == 3


def test_existing_fund_refresh_inserts_new_dates_then_is_idempotent(tmp_path):
    db = _make_db(tmp_path)
    unit_values = [1.0, 1.01, 1.02, 1.03]
    acc_values = [1.2, 1.21, 1.22, 1.23]
    unit, acc = _nav_rows("2024-01-01", unit_values, acc_values)
    first = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert first.status == ST_INGESTED

    ext_unit_values = unit_values + [1.04, 1.05]
    ext_acc_values = acc_values + [1.24, 1.25]
    ext_unit, ext_acc = _nav_rows("2024-01-01", ext_unit_values, ext_acc_values)
    r2 = _nav_ingestor(db, NAV_CODE, ext_unit, ext_acc).ingest_one(NAV_CODE)
    assert r2.status == ST_REFRESHED, r2.reason
    assert r2.refresh["outcome"] == "inserted"
    assert _refresh_key_counts(r2) == {
        "inserted": 2, "unchanged": 4, "updated": 0, "rejected": 0, "failed": 0}
    assert r2.nav_rows_written == 2
    assert r2.nav_rows_total == 6
    assert r2.fund_id == first.fund_id
    assert r2.share_ids == first.share_ids
    rows = _all_rows(
        db, "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily "
            "WHERE nav_kind='net_value' ORDER BY nav_date")
    assert [r["nav_date"] for r in rows] == _dates("2024-01-01", 6)
    assert [r["unit_nav"] for r in rows] == ext_unit_values
    assert [r["acc_nav"] for r in rows] == ext_acc_values
    assert _all_rows(db, "SELECT COUNT(*) n FROM fund_master")[0]["n"] == 1
    assert _all_rows(db, "SELECT COUNT(*) n FROM fund_share_classes")[0]["n"] == 1

    fp2 = r2.fingerprint_after["sha256"]
    r3 = _nav_ingestor(db, NAV_CODE, ext_unit, ext_acc).ingest_one(NAV_CODE)
    assert r3.status == ST_ALREADY_PRESENT
    assert r3.refresh["outcome"] == "unchanged"
    assert _refresh_key_counts(r3) == {
        "inserted": 0, "unchanged": 6, "updated": 0, "rejected": 0, "failed": 0}
    assert r3.nav_rows_written == 0
    assert r3.nav_rows_total == 6
    assert r3.fingerprint_after["sha256"] == fp2
    assert _all_rows(db, "SELECT COUNT(*) n FROM fund_nav_daily")[0]["n"] == 6


# ================================================================ 历史值保护
def test_refresh_does_not_overwrite_acc_with_null_or_unit_with_null(tmp_path):
    db = _make_db(tmp_path)
    unit_values, acc_values = _existing_nav(db)
    unit, acc = _nav_rows("2024-01-01", unit_values, [None] * len(unit_values))
    r = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert r.status == ST_ALREADY_PRESENT
    assert _refresh_key_counts(r) == {
        "inserted": 0, "unchanged": 4, "updated": 0, "rejected": 0, "failed": 0}
    rows = _all_rows(db, "SELECT acc_nav FROM fund_nav_daily ORDER BY nav_date")
    assert [row["acc_nav"] for row in rows] == acc_values
    fp = db_fingerprint(db)["sha256"]

    unit_bad, acc_bad = _nav_rows("2024-01-01", unit_values, acc_values)
    unit_bad[1]["unit_nav"] = None
    r2 = _nav_ingestor(db, NAV_CODE, unit_bad, acc_bad).ingest_one(NAV_CODE)
    assert r2.status == ST_REJECTED
    assert r2.refresh["outcome"] == "rejected"
    assert r2.refresh["rejected"] == 1
    assert r2.refresh["inserted"] == 0
    assert r2.fingerprint_after["sha256"] == fp
    rows2 = _all_rows(
        db, "SELECT unit_nav, acc_nav FROM fund_nav_daily ORDER BY nav_date")
    assert [row["unit_nav"] for row in rows2] == unit_values
    assert [row["acc_nav"] for row in rows2] == acc_values


def test_repository_null_incoming_never_erases_existing_values(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    nav = NavRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary="099900", fund_name="仓储测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    sc = repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code="099900", share_class_name="仓储测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    original = NavRecord(nav_date="2024-01-02", unit_nav=1.5, acc_nav=1.7,
                         source=SOURCE_NAV, ingested_at="2026-01-01T00:00:00")
    nav.upsert_nav_batch(sc, [original])

    incoming = NavRecord(nav_date="2024-01-02", unit_nav=None, acc_nav=None,
                         source=SOURCE_NAV, ingested_at="2026-01-02T00:00:00")
    st = nav.upsert_nav_batch(sc, [incoming])
    assert st["inserted"] == 0
    assert st["updated"] == 0
    assert st["unchanged"] == 1
    assert st["rejected"] == 0
    row = nav.list_nav(sc)[0]
    assert row["unit_nav"] == 1.5
    assert row["acc_nav"] == 1.7
    assert row["source"] == SOURCE_NAV


def test_repository_updates_only_missing_field_from_same_source(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    nav = NavRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary="099901", fund_name="仓储更新测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    sc = repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code="099901", share_class_name="仓储更新测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", unit_nav=1.5, acc_nav=None,
        source=SOURCE_NAV, ingested_at="2026-01-01T00:00:00")])

    fill = nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", unit_nav=1.5, acc_nav=1.6,
        source=SOURCE_NAV, ingested_at="2026-01-02T00:00:00")])
    assert fill["inserted"] == 0
    assert fill["updated"] == 1
    assert fill["rejected"] == 0
    row = nav.list_nav(sc)[0]
    assert row["unit_nav"] == 1.5
    assert row["acc_nav"] == 1.6
    assert row["source"] == SOURCE_NAV

    conflict = nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", unit_nav=1.5, acc_nav=1.7,
        source=SOURCE_NAV, ingested_at="2026-01-03T00:00:00")])
    assert conflict["inserted"] == 0
    assert conflict["updated"] == 0
    assert conflict["rejected"] == 1
    assert conflict["reject_details"]
    assert "acc_nav" in str(conflict["reject_details"][0])
    assert nav.list_nav(sc)[0]["acc_nav"] == 1.6


def test_repository_cross_source_conflict_never_last_write_wins(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    nav = NavRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary="099902", fund_name="来源冲突测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    sc = repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code="099902", share_class_name="来源冲突测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    nav.upsert_nav_batch(sc, [
        NavRecord(nav_date="2024-01-02", unit_nav=1.5, acc_nav=1.7,
                  source="manual", ingested_at="2026-01-01T00:00:00"),
        NavRecord(nav_date="2024-01-03", unit_nav=1.5, acc_nav=None,
                  source="manual", ingested_at="2026-01-01T00:00:00"),
    ])

    # 更高置信度来源试图改写既有有效值 → 拒绝，旧值保留。
    res = nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", unit_nav=1.5, acc_nav=1.8,
        source="official_contract", ingested_at="2026-01-02T00:00:00")])
    assert res["rejected"] == 1 and res["updated"] == 0
    rows = {r["nav_date"]: r for r in nav.list_nav(sc)}
    assert rows["2024-01-02"]["acc_nav"] == 1.7
    assert rows["2024-01-02"]["source"] == "manual"

    # 跨来源即使只是补空也不允许改写既有记录。
    res2 = nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-03", unit_nav=1.5, acc_nav=1.6,
        source="official_contract", ingested_at="2026-01-02T00:00:00")])
    assert res2["rejected"] == 1 and res2["updated"] == 0
    rows = {r["nav_date"]: r for r in nav.list_nav(sc)}
    assert rows["2024-01-03"]["acc_nav"] is None
    assert rows["2024-01-03"]["source"] == "manual"


# ================================================================ 结果分类与整批事务
def test_refresh_fills_missing_same_source_acc_reports_updated(tmp_path):
    db = _make_db(tmp_path)
    unit_values = [1.0, 1.1, 1.2]
    unit, acc = _nav_rows("2024-01-01", unit_values, None)
    first = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert first.status == ST_INGESTED
    assert [r["acc_nav"] for r in _all_rows(
        db, "SELECT acc_nav FROM fund_nav_daily ORDER BY nav_date")] == [None] * 3

    acc_values = [1.2, 1.3, 1.4]
    unit2, acc2 = _nav_rows("2024-01-01", unit_values, acc_values)
    r2 = _nav_ingestor(db, NAV_CODE, unit2, acc2).ingest_one(NAV_CODE)
    assert r2.status == ST_REFRESHED
    assert r2.refresh["outcome"] == "updated"
    assert _refresh_key_counts(r2) == {
        "inserted": 0, "unchanged": 0, "updated": 3, "rejected": 0, "failed": 0}
    assert r2.nav_rows_written == 3
    rows = _all_rows(
        db, "SELECT unit_nav, acc_nav FROM fund_nav_daily ORDER BY nav_date")
    assert [r["unit_nav"] for r in rows] == unit_values
    assert [r["acc_nav"] for r in rows] == acc_values


def test_refresh_mixed_new_date_and_fill_counts_both_categories(tmp_path):
    db = _make_db(tmp_path)
    unit_values = [1.0, 1.1, 1.2]
    unit, acc = _nav_rows("2024-01-01", unit_values, None)
    first = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert first.status == ST_INGESTED

    ext_unit_values = unit_values + [1.3]
    acc_values = [1.2, 1.3, 1.4, 1.5]
    unit2, acc2 = _nav_rows("2024-01-01", ext_unit_values, acc_values)
    r2 = _nav_ingestor(db, NAV_CODE, unit2, acc2).ingest_one(NAV_CODE)
    assert r2.status == ST_REFRESHED
    assert r2.refresh["outcome"] == "inserted"
    assert _refresh_key_counts(r2) == {
        "inserted": 1, "unchanged": 0, "updated": 3, "rejected": 0, "failed": 0}
    rows = _all_rows(
        db, "SELECT unit_nav, acc_nav FROM fund_nav_daily ORDER BY nav_date")
    assert [r["unit_nav"] for r in rows] == ext_unit_values
    assert [r["acc_nav"] for r in rows] == acc_values


def test_refresh_conflict_rolls_back_earlier_new_date_insert(tmp_path):
    db = _make_db(tmp_path)
    old_unit = [1.0, 1.1]
    old_acc = [1.2, 1.3]
    unit, acc = _nav_rows("2024-01-10", old_unit, old_acc)
    first = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert first.status == ST_INGESTED
    fp = db_fingerprint(db)["sha256"]

    # 新增更早日期（排序会在冲突前 INSERT），但既有 2024-01-10 被改写。
    unit2, acc2 = _nav_rows("2024-01-09", [1.0, 9.9, 1.1], [1.2, 1.3, 1.3])
    r = _nav_ingestor(db, NAV_CODE, unit2, acc2).ingest_one(NAV_CODE)
    assert r.status == ST_REJECTED
    assert r.refresh["outcome"] == "rejected"
    assert r.refresh["inserted"] == 0
    assert r.refresh["updated"] == 0
    assert r.refresh["rejected"] == 1
    assert r.nav_rows_written == 0
    assert r.fingerprint_after["sha256"] == fp
    rows = _all_rows(
        db, "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily ORDER BY nav_date")
    assert [x["nav_date"] for x in rows] == ["2024-01-10", "2024-01-11"]
    assert [x["unit_nav"] for x in rows] == old_unit
    assert [x["acc_nav"] for x in rows] == old_acc


def test_refresh_rejects_nonpositive_or_nonfinite_nav_before_write(tmp_path):
    db = _make_db(tmp_path)
    old_unit, old_acc = _existing_nav(db)
    fp = db_fingerprint(db)["sha256"]
    unit, acc = _nav_rows("2024-01-01", old_unit + [0.0], old_acc + [1.3])
    r = _nav_ingestor(db, NAV_CODE, unit, acc).ingest_one(NAV_CODE)
    assert r.status == ST_REJECTED
    assert r.refresh["outcome"] == "rejected"
    assert r.refresh["rejected"] == 1
    assert r.refresh["inserted"] == 0
    assert r.fingerprint_after["sha256"] == fp
    assert _all_rows(db, "SELECT COUNT(*) n FROM fund_nav_daily")[0]["n"] == 4

    unit_inf, acc_inf = _nav_rows("2024-01-01", old_unit + [math.inf], old_acc + [1.3])
    r2 = _nav_ingestor(db, NAV_CODE, unit_inf, acc_inf).ingest_one(NAV_CODE)
    assert r2.status == ST_REJECTED
    assert r2.refresh["rejected"] == 1
    assert r2.fingerprint_after["sha256"] == fp


def test_refresh_distinguishes_request_parse_and_db_failures_with_rollback(tmp_path):
    db = _make_db(tmp_path)
    _existing_nav(db)
    before = db_fingerprint(db)["sha256"]

    def request_boom(code, kind):
        raise RuntimeError("上游请求失败")

    r_req = _nav_ingestor(db, NAV_CODE, [], [], fetch_nav=request_boom).ingest_one(NAV_CODE)
    assert r_req.status == ST_FAILED
    assert r_req.refresh["outcome"] == "failed"
    assert r_req.refresh["failed"] >= 1
    assert r_req.fingerprint_after["sha256"] == before

    def bad_payload(code, kind):
        return ["not-a-mapping"] if kind == "unit" else []

    r_parse = _nav_ingestor(db, NAV_CODE, [], [], fetch_nav=bad_payload).ingest_one(NAV_CODE)
    assert r_parse.status == ST_FAILED
    assert r_parse.refresh["outcome"] == "failed"
    assert r_parse.refresh["failed"] >= 1
    assert "解析" in r_parse.reason
    assert r_parse.fingerprint_after["sha256"] == before

    unit, acc = _nav_rows("2024-01-01", [1.0, 1.01, 1.02, 1.03, 1.04],
                          [1.2, 1.21, 1.22, 1.23, 1.24])
    ing = _nav_ingestor(db, NAV_CODE, unit, acc)
    original = ing.nav.upsert_nav_batch

    def half_write_then_boom(share_class_id, recs, *, conn=None):
        original(share_class_id, recs[:1], conn=conn)
        raise RuntimeError("注入数据库写入失败")

    ing.nav.upsert_nav_batch = half_write_then_boom
    r_db = ing.ingest_one(NAV_CODE)
    assert r_db.status == ST_FAILED
    assert r_db.refresh["outcome"] == "failed"
    assert r_db.refresh["failed"] >= 1
    assert "回滚" in r_db.reason
    assert r_db.nav_rows_written == 0
    assert r_db.fingerprint_after["sha256"] == before
    assert _all_rows(db, "SELECT COUNT(*) n FROM fund_nav_daily")[0]["n"] == 4


# ================================================================ 货币基金
def test_money_fund_incremental_refresh_and_null_protection(tmp_path):
    db = _make_db(tmp_path)
    rows = _money_rows("2024-01-01", [0.7, 0.8], [2.5, 2.6])
    first = _money_ingestor(db, MONEY_CODE, rows).ingest_one(MONEY_CODE)
    assert first.status == ST_INGESTED
    assert first.refresh["inserted"] == 2

    ext = _money_rows("2024-01-01", [0.7, 0.8, 0.9], [None, None, 2.7])
    r2 = _money_ingestor(db, MONEY_CODE, ext).ingest_one(MONEY_CODE)
    assert r2.status == ST_REFRESHED
    assert r2.refresh["outcome"] == "inserted"
    assert _refresh_key_counts(r2) == {
        "inserted": 1, "unchanged": 2, "updated": 0, "rejected": 0, "failed": 0}
    data = _all_rows(
        db, "SELECT nav_date, per_10k_yield, seven_day_annual FROM fund_nav_daily "
            "WHERE nav_kind='money_yield' ORDER BY nav_date")
    assert [x["per_10k_yield"] for x in data] == [0.7, 0.8, 0.9]
    assert [x["seven_day_annual"] for x in data] == [2.5, 2.6, 2.7]
    fp2 = r2.fingerprint_after["sha256"]

    r3 = _money_ingestor(db, MONEY_CODE, ext).ingest_one(MONEY_CODE)
    assert r3.status == ST_ALREADY_PRESENT
    assert r3.refresh["outcome"] == "unchanged"
    assert _refresh_key_counts(r3) == {
        "inserted": 0, "unchanged": 3, "updated": 0, "rejected": 0, "failed": 0}
    assert r3.fingerprint_after["sha256"] == fp2

    bad = _money_rows("2024-01-01", [0.1, 0.8, 0.9], [2.5, 2.6, 2.7])
    r4 = _money_ingestor(db, MONEY_CODE, bad).ingest_one(MONEY_CODE)
    assert r4.status == ST_REJECTED
    assert r4.refresh["rejected"] == 1 and r4.refresh["inserted"] == 0
    assert r4.fingerprint_after["sha256"] == fp2


def test_money_fund_repository_null_does_not_erase_existing_values(tmp_path):
    db = _make_db(tmp_path)
    repo = FundRepository(db)
    nav = NavRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary="099903", fund_name="货币仓储测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    sc = repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code="099903", share_class_name="货币仓储测试基金",
        source="akshare.fund_individual_basic_info_xq",
        ingested_at="2026-01-01T00:00:00"))
    src = "akshare.fund_money_fund_info_em"
    nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", nav_kind="money_yield", per_10k_yield=0.7,
        seven_day_annual=2.5, source=src, ingested_at="2026-01-01T00:00:00")])
    st = nav.upsert_nav_batch(sc, [NavRecord(
        nav_date="2024-01-02", nav_kind="money_yield", per_10k_yield=0.7,
        seven_day_annual=None, source=src, ingested_at="2026-01-02T00:00:00")])
    assert st["unchanged"] == 1 and st["updated"] == 0 and st["rejected"] == 0
    row = nav.list_nav(sc, nav_kind="money_yield")[0]
    assert row["per_10k_yield"] == 0.7
    assert row["seven_day_annual"] == 2.5
