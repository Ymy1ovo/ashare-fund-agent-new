"""阶段 3B-9.16：首次导入/增量导入/仓储写入的数据质量治理专项测试。

全部使用 tmp_path 临时 SQLite 与假抓取器，不联网、不触碰正式库与前瞻资产。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.ingest import FundIngestor, IngestStats  # noqa: E402
from app.fund.ingest_user_funds import (  # noqa: E402
    ST_INGESTED, ST_REJECTED, UserFundIngestor, db_fingerprint,
)
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.models import (  # noqa: E402
    FundMasterRecord, FundShareClassRecord, NavRecord,
)
from app.fund.normalize import to_float, to_iso_date  # noqa: E402
from app.fund.repo_base import now_iso  # noqa: E402
from app.fund.repo_nav import NavRepository  # noqa: E402
from app.fund.repository import FundRepository  # noqa: E402


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "quality.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _count(db: Path, table: str) -> int:
    conn = sqlite3.connect(db)
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    finally:
        conn.close()


def _rows(db: Path, sql: str, params=()) -> list[dict]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _basic(code, name="测试质量基金", ftype="股票型-普通"):
    return {"name": name, "full_name": name + "全称", "company": "测试基金公司",
            "type": ftype, "benchmark": "沪深300指数收益率×95%",
            "custodian": "测试银行", "established": "2020-01-01"}


def _nav_initial(db: Path, unit_rows: list, acc_rows: list,
                 code: str = "099101") -> UserFundIngestor:
    unit = [dict(r) for r in unit_rows]
    acc = [dict(r) for r in acc_rows]
    return UserFundIngestor(
        db,
        fetch_basic=lambda c: _basic(c),
        fetch_nav=lambda c, kind: unit if kind == "unit" else acc,
        fetch_dividend=lambda c: [],
    )


def _money_initial(db: Path, rows: list, code: str = "099102") -> UserFundIngestor:
    data = [dict(r) for r in rows]
    return UserFundIngestor(
        db,
        fetch_basic=lambda c: _basic(c, name="测试货币基金", ftype="货币型-普通货币"),
        fetch_nav=lambda c, kind: [],
        fetch_money=lambda c: data,
        fetch_dividend=lambda c: [],
    )


def _repo_with_share(db: Path, code: str = "099201"):
    repo = FundRepository(db)
    fid = repo.upsert_master(FundMasterRecord(
        fund_code_primary=code, fund_name="仓储质量测试基金",
        source="akshare.fund_individual_basic_info_xq", ingested_at=now_iso()))
    sid = repo.upsert_share_class(fid, FundShareClassRecord(
        share_class_code=code, share_class_name="仓储质量测试基金",
        source="akshare.fund_individual_basic_info_xq", ingested_at=now_iso()))
    return repo, NavRepository(db), sid


# ================================================================ 1. 归一化基础：非有限值与严格日期
@pytest.mark.parametrize("bad", [
    float("nan"), float("inf"), float("-inf"), "nan", "inf", "-inf",
    "Infinity", "-Infinity"])
def test_to_float_rejects_nonfinite_values(bad):
    assert to_float(bad) is None
    assert to_float(0.0) == 0.0
    assert to_float(-1.5) == pytest.approx(-1.5)
    assert to_float("1.23") == pytest.approx(1.23)


@pytest.mark.parametrize("bad", [
    "2024-02-30", "2023-02-29", "2024-13-01", "2024-00-10",
    "2024-04-29junk", "not-a-date", "2024/04/29", "15",
])
def test_to_iso_date_rejects_invalid_calendar_or_garbage(bad):
    assert to_iso_date(bad) is None
    assert to_iso_date("2024-02-29") == "2024-02-29"
    assert to_iso_date("2024-04-29 00:00:00") == "2024-04-29"


# ================================================================ 2. 首次导入拒绝非法单位/累计净值
@pytest.mark.parametrize("bad_unit", [
    float("nan"), float("inf"), float("-inf"), 0.0, -0.5, "nan", "inf"])
def test_initial_import_rejects_invalid_unit_nav_without_writes(tmp_path, bad_unit):
    db = _make_db(tmp_path)
    unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": bad_unit},
    ]
    acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": 1.3},
    ]
    before = db_fingerprint(db)["sha256"]
    r = _nav_initial(db, unit, acc).ingest_one("099101")
    assert r.status == ST_REJECTED, r.reason
    assert r.refresh.get("outcome") == "rejected"
    assert r.refresh.get("rejected") == 1
    reasons = r.refresh.get("reasons") or []
    assert any("unit_nav" in str(x) for x in reasons), reasons
    assert r.nav_rows_written == 0
    assert _count(db, "fund_nav_daily") == 0
    assert _count(db, "fund_master") == 0
    assert _count(db, "fund_share_classes") == 0
    assert db_fingerprint(db)["sha256"] == before


@pytest.mark.parametrize("bad_acc", [
    0.0, -1.0, float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_initial_import_rejects_invalid_acc_nav_and_marks_reason(tmp_path, bad_acc):
    db = _make_db(tmp_path)
    unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": 1.1},
    ]
    acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": bad_acc},
    ]
    before = db_fingerprint(db)["sha256"]
    r = _nav_initial(db, unit, acc).ingest_one("099101")
    assert r.status == ST_REJECTED, r.reason
    assert r.refresh.get("rejected") == 1
    reasons = r.refresh.get("reasons") or []
    assert any("acc_nav" in str(x) for x in reasons), reasons
    assert _count(db, "fund_nav_daily") == 0
    assert _count(db, "fund_master") == 0
    assert db_fingerprint(db)["sha256"] == before


# ================================================================ 3. 日期：非法、未来、过早、闰年
@pytest.mark.parametrize("bad_date,token", [
    ("2024-02-30", "日期非法"),
    ("2023-02-29", "日期非法"),
    ("2024-13-01", "日期非法"),
    ("2024-01-02garbage", "日期非法"),
    ("2099-01-01", "未来"),
    ("1980-01-01", "过早"),
])
def test_initial_import_rejects_bad_future_and_unreasonable_dates(tmp_path, bad_date, token):
    db = _make_db(tmp_path)
    unit = [{"nav_date": bad_date, "unit_nav": 1.0}]
    acc = [{"nav_date": bad_date, "acc_nav": 1.2}]
    r = _nav_initial(db, unit, acc).ingest_one("099101")
    assert r.status == ST_REJECTED, r.reason
    reasons = r.refresh.get("reasons") or []
    assert any(token in str(x) for x in reasons), reasons
    assert _count(db, "fund_nav_daily") == 0


def test_valid_leap_day_and_normal_negative_return_are_accepted(tmp_path):
    db = _make_db(tmp_path)
    unit = [{"nav_date": "2024-02-29", "unit_nav": 1.2345}]
    acc = [{"nav_date": "2024-02-29", "acc_nav": 2.3456}]
    r = _nav_initial(db, unit, acc).ingest_one("099101")
    assert r.status == ST_INGESTED, r.reason
    row = _rows(db, "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily")[0]
    assert row == {"nav_date": "2024-02-29", "unit_nav": 1.2345, "acc_nav": 2.3456}

    _, nav, sid = _repo_with_share(db, "099202")
    st = nav.upsert_nav_batch(sid, [NavRecord(
        nav_date="2024-03-01", unit_nav=1.0, acc_nav=1.1,
        daily_return=-0.0567, source="test", ingested_at=now_iso())])
    assert st["inserted"] == 1
    ret_row = _rows(db, "SELECT daily_return FROM fund_nav_daily "
                        "WHERE share_class_id=?", (sid,))[0]
    assert ret_row["daily_return"] == pytest.approx(-0.0567)


# ================================================================ 4. unit/acc 独立与缺失值
def test_unit_and_acc_are_validated_separately_and_missing_acc_stays_null(tmp_path):
    db = _make_db(tmp_path)
    unit = [{"nav_date": "2024-01-02", "unit_nav": 1.25}]
    # 没有 acc 行：单位净值单独有效，acc_nav 必须保持 NULL，不能复制 unit_nav
    r = _nav_initial(db, unit, []).ingest_one("099101")
    assert r.status == ST_INGESTED, r.reason
    row = _rows(db, "SELECT unit_nav, acc_nav FROM fund_nav_daily")[0]
    assert row["unit_nav"] == 1.25 and row["acc_nav"] is None

    # acc 合法、unit 非正：不能因为 acc 正常就放行 unit；拒绝原因只指向 unit_nav
    db2 = tmp_path / "unit_bad.db"
    ensure_fund_schema(db2)
    ensure_3b4_2_schema(db2)
    ensure_3b4_4_schema(db2)
    r2 = _nav_initial(
        db2,
        [{"nav_date": "2024-01-02", "unit_nav": -1.0}],
        [{"nav_date": "2024-01-02", "acc_nav": 2.0}],
    ).ingest_one("099101")
    assert r2.status == ST_REJECTED
    reasons = "；".join(r2.refresh.get("reasons") or [])
    assert "unit_nav" in reasons and "acc_nav" not in reasons


# ================================================================ 5. 首次 vs 增量一致：非法 acc / 未来日期
@pytest.mark.parametrize("bad_kind,bad_value,token", [
    ("acc_nav", -1.0, "acc_nav"),
    ("acc_nav", float("inf"), "acc_nav"),
    ("acc_nav", float("nan"), "acc_nav"),
    ("unit_nav", 0.0, "unit_nav"),
])
def test_initial_and_refresh_consistently_reject_invalid_values(
        tmp_path, bad_kind, bad_value, token):
    db = _make_db(tmp_path)
    base_unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": 1.1},
    ]
    base_acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": 1.3},
    ]
    r0 = _nav_initial(db, base_unit, base_acc).ingest_one("099101")
    assert r0.status == ST_INGESTED, r0.reason
    before = db_fingerprint(db)["sha256"]

    new_unit = base_unit + [{"nav_date": "2024-01-04", "unit_nav": 1.2}]
    new_acc = base_acc + [{"nav_date": "2024-01-04", "acc_nav": 1.4}]
    target = new_unit if bad_kind == "unit_nav" else new_acc
    target[-1][bad_kind] = bad_value
    r = _nav_initial(db, new_unit, new_acc).ingest_one("099101")
    assert r.status == ST_REJECTED, r.reason
    assert r.refresh.get("rejected") == 1
    assert any(token in str(x) for x in (r.refresh.get("reasons") or []))
    assert _count(db, "fund_nav_daily") == 2
    assert db_fingerprint(db)["sha256"] == before

    # 首次导入同样值 → 完全不写
    db2 = tmp_path / "first.db"
    ensure_fund_schema(db2)
    ensure_3b4_2_schema(db2)
    ensure_3b4_4_schema(db2)
    unit_bad = [dict(x) for x in base_unit]
    acc_bad = [dict(x) for x in base_acc]
    (unit_bad if bad_kind == "unit_nav" else acc_bad)[0][bad_kind] = bad_value
    r_first = _nav_initial(db2, unit_bad, acc_bad).ingest_one("099101")
    assert r_first.status == ST_REJECTED
    assert _count(db2, "fund_nav_daily") == 0
    assert any(token in str(x) for x in (r_first.refresh.get("reasons") or []))


def test_future_date_rejected_in_initial_and_refresh(tmp_path):
    db = _make_db(tmp_path)
    base_unit = [{"nav_date": "2024-01-02", "unit_nav": 1.0}]
    base_acc = [{"nav_date": "2024-01-02", "acc_nav": 1.2}]
    assert _nav_initial(db, base_unit, base_acc).ingest_one("099101").status == ST_INGESTED
    before = db_fingerprint(db)["sha256"]
    r = _nav_initial(
        db,
        base_unit + [{"nav_date": "2099-01-01", "unit_nav": 1.1}],
        base_acc + [{"nav_date": "2099-01-01", "acc_nav": 1.3}],
    ).ingest_one("099101")
    assert r.status == ST_REJECTED
    assert any("未来" in str(x) for x in (r.refresh.get("reasons") or []))
    assert db_fingerprint(db)["sha256"] == before


# ================================================================ 6. 重复数据：同值幂等、异值拒绝
def test_initial_duplicate_same_value_collapses_and_conflict_rejects(tmp_path):
    db = _make_db(tmp_path)
    unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
    ]
    acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
    ]
    r = _nav_initial(db, unit, acc).ingest_one("099101")
    assert r.status == ST_INGESTED, r.reason
    assert _count(db, "fund_nav_daily") == 1

    db2 = tmp_path / "conflict.db"
    ensure_fund_schema(db2)
    ensure_3b4_2_schema(db2)
    ensure_3b4_4_schema(db2)
    unit2 = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-02", "unit_nav": 1.1},
    ]
    acc2 = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
    ]
    r2 = _nav_initial(db2, unit2, acc2).ingest_one("099101")
    assert r2.status == ST_REJECTED, r2.reason
    assert any("重复" in str(x) and "冲突" in str(x)
               for x in (r2.refresh.get("reasons") or []))
    assert _count(db2, "fund_nav_daily") == 0
    assert _count(db2, "fund_master") == 0


def test_refresh_conflicting_duplicate_same_date_rejects_without_writes(tmp_path):
    db = _make_db(tmp_path)
    base_unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": 1.1},
    ]
    base_acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": 1.3},
    ]
    assert _nav_initial(db, base_unit, base_acc).ingest_one("099101").status == ST_INGESTED
    before = db_fingerprint(db)["sha256"]
    dup_unit = base_unit + [{"nav_date": "2024-01-04", "unit_nav": 1.2},
                            {"nav_date": "2024-01-04", "unit_nav": 1.25}]
    dup_acc = base_acc + [{"nav_date": "2024-01-04", "acc_nav": 1.4},
                          {"nav_date": "2024-01-04", "acc_nav": 1.4}]
    r = _nav_initial(db, dup_unit, dup_acc).ingest_one("099101")
    assert r.status == ST_REJECTED
    assert any("重复" in str(x) and "冲突" in str(x)
               for x in (r.refresh.get("reasons") or []))
    assert _count(db, "fund_nav_daily") == 2
    assert db_fingerprint(db)["sha256"] == before


# ================================================================ 7. 仓储直写绕过校验
@pytest.mark.parametrize("kwargs,field", [
    ({"unit_nav": float("nan")}, "unit_nav"),
    ({"unit_nav": float("inf")}, "unit_nav"),
    ({"unit_nav": float("-inf")}, "unit_nav"),
    ({"unit_nav": 0.0}, "unit_nav"),
    ({"unit_nav": -0.25}, "unit_nav"),
    ({"unit_nav": 1.0, "acc_nav": -0.1}, "acc_nav"),
    ({"unit_nav": 1.0, "acc_nav": 0.0}, "acc_nav"),
    ({"unit_nav": 1.0, "acc_nav": float("inf")}, "acc_nav"),
    ({"unit_nav": 1.0, "daily_return": float("nan")}, "daily_return"),
    ({"unit_nav": 1.0, "daily_return": float("inf")}, "daily_return"),
    ({"unit_nav": 1.0, "daily_return": float("-inf")}, "daily_return"),
])
def test_repository_rejects_nonfinite_nonpositive_nav_and_return(tmp_path, kwargs, field):
    db = _make_db(tmp_path)
    _, nav, sid = _repo_with_share(db)
    rec = NavRecord(nav_date="2024-01-02", source="test", ingested_at=now_iso(),
                    **kwargs)
    st = nav.upsert_nav_batch(sid, [rec])
    assert st["inserted"] == 0
    assert st["rejected"] == 1, st
    assert st["skipped"] == 1
    assert st["reject_details"], st
    detail = st["reject_details"][0]
    assert field in detail["fields"], detail
    assert detail["reason"], detail
    assert nav.count_nav() == 0


@pytest.mark.parametrize("bad_date", [
    "2024-02-30", "2023-02-29", "2024-13-01", "2024-01-02xyz",
    "2099-01-01", "1980-01-01",
])
def test_repository_rejects_bad_dates_directly(tmp_path, bad_date):
    db = _make_db(tmp_path)
    _, nav, sid = _repo_with_share(db)
    st = nav.upsert_nav_batch(sid, [NavRecord(
        nav_date=bad_date, unit_nav=1.0, source="test", ingested_at=now_iso())])
    assert st["inserted"] == 0
    assert st["rejected"] == 1
    assert "nav_date" in st["reject_details"][0]["fields"]
    assert nav.count_nav() == 0


# ================================================================ 8. 货币基金非有限收益
@pytest.mark.parametrize("bad_kind,bad_value,token", [
    ("per_10k_yield", float("inf"), "per_10k_yield"),
    ("per_10k_yield", float("nan"), "per_10k_yield"),
    ("seven_day_annual", float("inf"), "seven_day_annual"),
    ("seven_day_annual", float("-inf"), "seven_day_annual"),
    ("seven_day_annual", float("nan"), "seven_day_annual"),
])
def test_initial_money_fund_rejects_nonfinite_yields(tmp_path, bad_kind, bad_value, token):
    db = _make_db(tmp_path)
    rows = [
        {"nav_date": "2024-01-02", "per_10k_yield": 0.7, "seven_day_annual": 2.5},
        {"nav_date": "2024-01-03", "per_10k_yield": 0.8, "seven_day_annual": 2.6},
    ]
    rows[1][bad_kind] = bad_value
    r = _money_initial(db, rows).ingest_one("099102")
    assert r.status == ST_REJECTED, r.reason
    assert r.refresh.get("rejected") == 1
    assert any(token in str(x) for x in (r.refresh.get("reasons") or []))
    assert _count(db, "fund_nav_daily") == 0


def test_initial_money_fund_allows_missing_seven_day_as_null(tmp_path):
    db = _make_db(tmp_path)
    rows = [{"nav_date": "2024-01-02", "per_10k_yield": 0.7,
             "seven_day_annual": None}]
    r = _money_initial(db, rows).ingest_one("099102")
    assert r.status == ST_INGESTED, r.reason
    row = _rows(db, "SELECT per_10k_yield, seven_day_annual FROM fund_nav_daily "
                    "WHERE nav_kind='money_yield'")[0]
    assert row["per_10k_yield"] == pytest.approx(0.7)
    assert row["seven_day_annual"] is None


# ================================================================ 9. 旧 FundIngestor 入口
@pytest.mark.parametrize("bad_kind,bad_value,token", [
    ("unit_nav", float("inf"), "unit_nav"),
    ("unit_nav", 0.0, "unit_nav"),
    ("acc_nav", -1.0, "acc_nav"),
    ("acc_nav", float("nan"), "acc_nav"),
])
def test_fund_ingestor_ingest_nav_rejects_invalid_values(tmp_path, bad_kind, bad_value, token):
    db = _make_db(tmp_path)
    _, nav, sid = _repo_with_share(db, "099301")
    unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": 1.1},
    ]
    acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": 1.3},
    ]
    (unit if bad_kind == "unit_nav" else acc)[1][bad_kind] = bad_value
    ing = FundIngestor(
        db,
        fetch_nav=lambda code, kind: unit if kind == "unit" else acc,
        fetch_money=lambda code: [],
    )
    stats = IngestStats()
    res = ing.ingest_nav("099301", sid, is_money=False, stats=stats)
    assert res["inserted"] == 0, res
    assert res["rejected"] == 1, res
    assert any(token in str(x) for x in res["reject_details"])
    assert nav.count_nav() == 0
    assert stats.nav_written == 0


def test_fund_ingestor_ingest_nav_rejects_future_date(tmp_path):
    db = _make_db(tmp_path)
    _, nav, sid = _repo_with_share(db, "099301")
    unit = [{"nav_date": "2099-01-01", "unit_nav": 1.0}]
    acc = [{"nav_date": "2099-01-01", "acc_nav": 1.2}]
    ing = FundIngestor(
        db,
        fetch_nav=lambda code, kind: unit if kind == "unit" else acc,
        fetch_money=lambda code: [],
    )
    res = ing.ingest_nav("099301", sid, is_money=False, stats=IngestStats())
    assert res["inserted"] == 0 and res["rejected"] >= 1
    assert any("未来" in str(x) for x in res["reject_details"])
    assert nav.count_nav() == 0


# ================================================================ 10. 历史兼容：失败不动历史，成功后历史行保持
def test_historical_rows_untouched_by_rejected_refresh_and_valid_refresh_keeps_them(tmp_path):
    db = _make_db(tmp_path)
    unit = [
        {"nav_date": "2024-01-02", "unit_nav": 1.0},
        {"nav_date": "2024-01-03", "unit_nav": 1.1},
    ]
    acc = [
        {"nav_date": "2024-01-02", "acc_nav": 1.2},
        {"nav_date": "2024-01-03", "acc_nav": 1.3},
    ]
    first = _nav_initial(db, unit, acc).ingest_one("099101")
    assert first.status == ST_INGESTED, first.reason
    # 模拟历史遗留 naive ingested_at（只在临时库）
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE fund_nav_daily SET ingested_at=?",
                     ("2026-11-19T13:41:30",))
        conn.commit()
    finally:
        conn.close()
    historical = _rows(db, "SELECT * FROM fund_nav_daily ORDER BY nav_date")
    fp = db_fingerprint(db)["sha256"]

    bad_unit = unit + [{"nav_date": "2024-01-04", "unit_nav": float("inf")}]
    bad_acc = acc + [{"nav_date": "2024-01-04", "acc_nav": 1.4}]
    rejected = _nav_initial(db, bad_unit, bad_acc).ingest_one("099101")
    assert rejected.status == ST_REJECTED
    assert db_fingerprint(db)["sha256"] == fp
    assert _rows(db, "SELECT * FROM fund_nav_daily ORDER BY nav_date") == historical

    ok_unit = unit + [{"nav_date": "2024-01-04", "unit_nav": 1.2}]
    ok_acc = acc + [{"nav_date": "2024-01-04", "acc_nav": 1.4}]
    refreshed = _nav_initial(db, ok_unit, ok_acc).ingest_one("099101")
    assert refreshed.status == "refreshed", refreshed.reason
    after = _rows(db, "SELECT * FROM fund_nav_daily ORDER BY nav_date")
    assert after[:2] == historical
    assert after[2]["nav_date"] == "2024-01-04"
    assert after[2]["unit_nav"] == 1.2 and after[2]["acc_nav"] == 1.4
