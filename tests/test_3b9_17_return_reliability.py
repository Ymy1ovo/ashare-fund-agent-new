"""阶段 3B-9.17：基金收益计算可靠性治理专项测试。

全部使用人工构造序列/tmp_path 临时 SQLite，只读正式库外的数据；
不联网、不修改历史净值/前瞻资产/调度任务/门禁。
"""
from __future__ import annotations

import calendar
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.benchmark_engine.basis import (  # noqa: E402
    BASIS_TOTAL, COMPONENT_STOCK_INDEX,
)
from app.fund.benchmark_engine.engine import (  # noqa: E402
    STATUS_BLOCKED, STATUS_COMPUTABLE, ComponentSeries, compute_daily_benchmark,
    compute_range,
)
from app.fund.benchmark_engine.timeline import BenchmarkVersion  # noqa: E402
from app.fund.composite_benchmark import (  # noqa: E402
    COMPONENT_INDEX, add_component, assess_index_component, create_composite,
    evaluate_composite,
)
from app.fund.index_layer import (  # noqa: E402
    RETURN_BASIS_TOTAL, get_index_connection, init_index_layer,
    upsert_index_master,
)
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.research.data_access import audit_nav_series, load_nav_series  # noqa: E402
from app.fund.research.indicators import compute_nav_indicators  # noqa: E402
from app.fund.research.peer_comparison import rolling_windows, window_return  # noqa: E402
from app.fund.research import tr_history_quality as trq  # noqa: E402


# ---------------------------------------------------------------- 构造工具
def _series(rows, *, code="T00017", share_id=1, fund_id=1):
    """rows: [(date_str, unit_nav, acc_nav)]"""
    raw = [{"nav_date": d, "unit_nav": u, "acc_nav": a} for d, u, a in rows]
    return audit_nav_series(code, share_id, fund_id, code, "net_value", raw)


def _daily(start: str, end: str, *, base=1.0, step=0.001,
           acc_offset=0.05) -> list[tuple[str, float, float]]:
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    out = []
    i = 0
    d = d0
    while d <= d1:
        unit = round(base + i * step, 6)
        out.append((d.isoformat(), unit, round(unit + acc_offset, 6)))
        d += timedelta(days=1)
        i += 1
    return out


def _weekdays(start: str, end: str, *, base=1.0, step=0.001,
              skip: set[str] | None = None, acc_offset=0.05):
    skip = skip or set()
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    out = []
    i = 0
    d = d0
    while d <= d1:
        if d.weekday() < 5 and d.isoformat() not in skip:
            unit = round(base + i * step, 6)
            out.append((d.isoformat(), unit, round(unit + acc_offset, 6)))
            i += 1
        d += timedelta(days=1)
    return out


def _subtract_months(d: date, months: int) -> date:
    total = d.year * 12 + (d.month - 1) - months
    y, m0 = divmod(total, 12)
    m = m0 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ================================================================ 1. 正常收益与统一结构
def test_normal_window_return_uses_real_dates_and_unified_structure():
    rows = _daily("2023-06-01", "2024-06-30")
    s = _series(rows)
    ind = compute_nav_indicators(s, field_name="acc_nav")
    r = ind["returns"]["ret_1m"]
    assert r["status"] == "ok", r
    assert r["value"] == r["return_value"]
    assert r["value"] == pytest.approx(
        r["end_value"] / r["start_value"] - 1, abs=2e-6)
    for key in ("status", "return_value", "annualized_return", "start_date",
                "end_date", "actual_start_date", "actual_end_date",
                "sample_count", "missing_days", "calculation_method", "reason"):
        assert key in r, key
    assert r["actual_start_date"] == r["start_date"]
    assert r["actual_end_date"] == r["end_date"] == "2024-06-30"
    assert r["sample_count"] > 0
    assert r["missing_days"] == 0
    assert r["calculation_method"]
    assert ind["acc_usable_as_total_return"] is True


def test_calendar_month_windows_with_weekend_targets_use_nearest_prior_nav():
    rows = _weekdays("2020-12-01", "2024-04-30")
    s = _series(rows)
    values = {d: a for d, _, a in rows}
    ind = compute_nav_indicators(s, field_name="acc_nav")
    end = date(2024, 4, 30)
    dates = [date.fromisoformat(d) for d, _, _ in rows]
    for key, months in (("ret_1m", 1), ("ret_3m", 3), ("ret_6m", 6),
                        ("ret_12m", 12), ("ret_36m", 36)):
        r = ind["returns"][key]
        target = _subtract_months(end, months)
        actual = max(d for d in dates if d <= target)
        assert r["status"] == "ok", (key, r)
        assert r["window_months"] == months
        assert r["requested_start_date"] == target.isoformat()
        assert r["actual_start_date"] == actual.isoformat()
        assert r["start_date"] == actual.isoformat()
        assert r["actual_end_date"] == "2024-04-30"
        assert r["end_date"] == "2024-04-30"
        assert r["return_value"] == pytest.approx(
            round(values[end.isoformat()] / values[actual.isoformat()] - 1, 6))
        assert r["sample_count"] == sum(
            1 for d in dates if actual <= d <= end)
        assert r["missing_days"] == 0
    # 1 个月目标 2024-03-30 是周六；12 个月目标 2023-04-30 是周日
    assert ind["returns"]["ret_1m"]["requested_start_date"] == "2024-03-30"
    assert ind["returns"]["ret_1m"]["actual_start_date"] == "2024-03-29"
    assert ind["returns"]["ret_12m"]["requested_start_date"] == "2023-04-30"
    assert ind["returns"]["ret_12m"]["actual_start_date"] == "2023-04-28"


def test_holiday_target_uses_previous_valid_nav_not_exact_endpoint():
    holidays = {f"2024-02-{d:02d}" for d in range(9, 17)}  # 春节休市区间
    rows = _weekdays("2023-11-01", "2024-03-15", skip=holidays)
    s = _series(rows)
    r = compute_nav_indicators(s, field_name="acc_nav")["returns"]["ret_1m"]
    assert r["status"] == "ok", r
    assert r["requested_start_date"] == "2024-02-15"  # 休市日
    assert r["actual_start_date"] == "2024-02-08"
    assert r["actual_end_date"] == "2024-03-15"
    assert r["return_value"] is not None
    assert r["return_value"] == pytest.approx(
        round(r["end_value"] / r["start_value"] - 1, 6))


# ================================================================ 2. 缺口/缺失/异常值
def test_gap_inside_window_blocks_and_reports_missing_days():
    remove = {f"2024-05-{d:02d}" for d in range(10, 30)}
    rows = [x for x in _daily("2024-01-01", "2024-06-05")
            if x[0] not in remove]
    s = _series(rows)
    r = compute_nav_indicators(s, field_name="acc_nav")["returns"]["ret_1m"]
    assert r["status"] == "insufficient_data"
    assert r["return_value"] is None
    assert "缺口" in r["reason"]
    assert r["missing_days"] >= 20
    assert r["gaps"]
    assert r["sample_count"] > 0


def test_interior_missing_value_blocks_window_return():
    rows = _daily("2024-01-01", "2024-03-31")
    rows[70] = (rows[70][0], rows[70][1], None)  # 2024-03-11，位于 1m 窗口内
    s = _series(rows)
    ind = compute_nav_indicators(s, field_name="acc_nav")
    r = ind["returns"]["ret_1m"]
    assert r["status"] == "insufficient_data"
    assert r["return_value"] is None
    assert "缺失" in r["reason"] or "为空" in r["reason"]
    assert r["invalid_value_count"] >= 1
    assert r["actual_end_date"] == "2024-03-31"


@pytest.mark.parametrize("bad", [0.0, -1.0, float("inf"), float("nan")])
def test_nonpositive_or_nonfinite_acc_blocks_returns_and_degrades_drawdown(bad):
    rows = _daily("2024-01-01", "2024-06-30")
    rows[70] = (rows[70][0], rows[70][1], bad)  # 2024-03-11，区间内
    s = _series(rows)
    assert s.quality.acc_usable_as_total_return is False
    assert s.quality.nonpositive_acc >= 1 or s.quality.nonfinite_acc >= 1
    ind = compute_nav_indicators(s, field_name="acc_nav")
    r = ind["returns"]["ret_1m"]
    assert r["status"] == "insufficient_data"
    assert r["return_value"] is None
    mdd = ind["risk"]["max_drawdown"]
    assert mdd["degraded"] is True
    assert mdd["complete_interval"] is False
    assert mdd["invalid_value_count"] >= 1
    # 不跨异常点输出年化收益
    assert ind["annualized_return"]["status"] != "ok"
    assert ind["annualized_return"]["value"] is None


# ================================================================ 3. 收益口径与累计净值代理
def test_acc_nav_proxy_rules_labels_and_unit_nav_separation():
    rows = _daily("2023-01-01", "2024-06-30", acc_offset=0.05)
    s = _series(rows)
    assert s.quality.has_dividend_effect is True
    assert s.quality.acc_usable_as_total_return is True
    ind = compute_nav_indicators(s, field_name="acc_nav")
    assert ind["is_official_total_return"] is False
    assert ind["return_basis"] == "acc_nav_cumulative_proxy"
    assert "不能" in ind["return_field_note"]
    assert "累计净值" in ind["return_field_note"]
    assert "非官方" in ind["return_field_note"] or "不是官方" in ind["return_field_note"]
    assert ind["returns"]["ret_1m"]["status"] == "ok"

    # 无分红（acc==unit）的完整序列也可作为描述性代理，但明确不是官方总回报
    rows2 = _daily("2023-01-01", "2024-06-30", acc_offset=0.0)
    s2 = _series(rows2)
    assert s2.quality.has_dividend_effect is False
    assert s2.quality.acc_usable_as_total_return is True
    ind2 = compute_nav_indicators(s2, field_name="acc_nav")
    assert ind2["returns"]["ret_1m"]["status"] == "ok"

    unit = compute_nav_indicators(s, field_name="unit_nav")
    assert unit["return_basis"] == "unit_nav_price_only"
    assert unit["is_official_total_return"] is False
    assert "不含分红" in unit["return_field_note"]
    assert "不能" in unit["return_field_note"]
    assert unit["returns"]["ret_1m"]["status"] == "ok"


def test_incomplete_or_conflicting_acc_series_restricts_all_acc_returns():
    rows = _daily("2023-01-01", "2024-06-30", acc_offset=0.05)
    # 在一月窗口之外制造一个 acc_nav 缺失：全局代理资格不成立，任何窗口都不得冒充可用
    rows[0] = (rows[0][0], rows[0][1], None)
    s = _series(rows)
    assert s.quality.acc_usable_as_total_return is False
    ind = compute_nav_indicators(s, field_name="acc_nav")
    for key in ("ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_36m",
                "ret_since_inception"):
        r = ind["returns"][key]
        assert r["status"] != "ok", (key, r)
        assert r["return_value"] is None
    assert "acc_nav" in ind["returns"]["ret_1m"]["reason"]
    assert "代理" in ind["returns"]["ret_1m"]["reason"]
    # unit_nav 口径不受 acc 缺失影响
    u = compute_nav_indicators(s, field_name="unit_nav")
    assert u["returns"]["ret_1m"]["status"] == "ok"

    # 同日冲突重复：不得静默采用第一条
    rows2 = _daily("2024-01-01", "2024-03-31", acc_offset=0.05)
    rows2.append((rows2[10][0], rows2[10][1], rows2[10][2] + 0.5))
    s2 = _series(rows2)
    assert s2.quality.duplicate_value_conflicts >= 1
    assert s2.quality.acc_usable_as_total_return is False
    assert "重复" in compute_nav_indicators(s2)["returns"]["ret_1m"]["reason"]


# ================================================================ 4. 年化边界与结构
def test_annualized_boundary_and_unified_structure():
    rows = _daily("2023-01-01", "2024-01-01", base=1.0, step=0.0005)
    s = _series(rows)
    a = compute_nav_indicators(s, field_name="acc_nav")["annualized_return"]
    assert a["status"] == "ok", a
    assert a["span_days"] == 365
    assert a["actual_start_date"] == "2023-01-01"
    assert a["actual_end_date"] == "2024-01-01"
    assert a["start_date"] == "2023-01-01"
    assert a["end_date"] == "2024-01-01"
    assert a["sample_count"] == len(rows)
    assert a["missing_days"] == 0
    assert a["return_value"] == pytest.approx(
        round(a["end_value"] / a["start_value"] - 1, 6), abs=2e-6)
    assert a["annualized_return"] == a["value"]
    assert a["calculation_method"]

    short = _series(_daily("2023-01-01", "2023-12-31"))
    a2 = compute_nav_indicators(short, field_name="acc_nav")["annualized_return"]
    assert a2["status"] == "insufficient_data"
    assert "不足 1 年" in a2["reason"]
    assert a2["value"] is None and a2["annualized_return"] is None
    assert a2["return_value"] is None
    assert a2["actual_start_date"] == "2023-01-01"
    assert a2["actual_end_date"] == "2023-12-31"


# ================================================================ 5. 同类区间窗口
def test_peer_window_aligns_weekend_targets_and_records_actual_dates():
    rows = _weekdays("2023-12-01", "2024-05-31")
    s = _series(rows)
    values = {d: a for d, _, a in rows}
    # 起点周六，终点周日
    r = window_return(s, "2024-03-30", "2024-04-28")
    assert r["status"] == "ok", r
    assert r["requested_start_date"] == "2024-03-30"
    assert r["requested_end_date"] == "2024-04-28"
    assert r["actual_start_date"] == "2024-03-29"
    assert r["actual_end_date"] == "2024-04-26"
    assert r["start_date"] == "2024-03-29"
    assert r["end_date"] == "2024-04-26"
    assert r["return_value"] == pytest.approx(
        values["2024-04-26"] / values["2024-03-29"] - 1, abs=1e-8)
    assert r["value"] == r["return_value"]
    assert r["sample_count"] > 0
    assert r["missing_days"] == 0
    assert r["calculation_method"]

    # 终点远在未来：最近有效点距目标 > 阈值，不能拿旧值冒充
    bad = window_return(s, "2024-01-02", "2099-12-31")
    assert bad["status"] == "insufficient_data"
    assert bad["return_value"] is None
    assert "终点" in bad["reason"]


def test_peer_window_interior_null_or_gap_is_blocked():
    rows = _daily("2024-01-01", "2024-06-30")
    rows[100] = (rows[100][0], rows[100][1], None)  # 2024-04-10 inside window
    s = _series(rows)
    r = window_return(s, "2024-02-01", "2024-06-15")
    assert r["status"] == "insufficient_data"
    assert r["return_value"] is None
    assert "缺口" in r["reason"] or "缺失" in r["reason"] or "为空" in r["reason"]

    # 内部 40 天缺口
    rows2 = [x for x in _daily("2024-01-01", "2024-06-30")
             if not ("2024-03-01" <= x[0] <= "2024-04-10")]
    s2 = _series(rows2)
    r2 = window_return(s2, "2024-02-01", "2024-06-15")
    assert r2["status"] == "insufficient_data"
    assert r2["return_value"] is None
    assert "缺口" in r2["reason"]
    assert r2["missing_days"] >= 40


def test_peer_rolling_windows_align_weekend_end_dates():
    rows = _weekdays("2024-01-01", "2024-07-31")
    s = _series(rows)
    r = rolling_windows(s, window_days=30, step_days=1)
    assert r["status"] == "ok", r
    assert r["valid_count"] >= 5
    shifted = [w for w in r["windows"]
               if w["requested_end_date"] != w["actual_end_date"]]
    assert shifted, "应至少有一个周末目标终点被对齐到之前的真实净值日"
    actual_end_dates = {d for d, _, _ in rows}
    for w in r["windows"]:
        assert w["actual_start_date"] in actual_end_dates
        assert w["actual_end_date"] in actual_end_dates
        assert w["actual_start_date"] < w["actual_end_date"]


# ================================================================ 6. 多份额隔离 & 历史只读
def _temp_fund_db_with_two_shares(tmp_path: Path):
    db = tmp_path / "shares.db"
    ensure_fund_schema(db)
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "lifecycle_status, source, ingested_at) VALUES (1,'099A01','测试共享基金',"
            "'unknown','test','2026-01-01T00:00:00+00:00')")
        conn.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, source, ingested_at) VALUES "
            "(1,1,'099A01','测试共享基金A',1,'test','2026-01-01T00:00:00+00:00'),"
            "(2,1,'099C01','测试共享基金C',0,'test','2026-01-01T00:00:00+00:00')")
        for i, (d, unit, acc) in enumerate(_daily("2024-01-01", "2024-04-30")):
            conn.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                (1, d, "net_value", unit, acc, "test",
                 "2026-01-01T00:00:00+00:00"))
            conn.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                (2, d, "net_value", round(1.0 + i * 0.002, 6),
                 round(1.05 + i * 0.002, 6), "test",
                 "2026-01-01T00:00:00+00:00"))
        conn.commit()
        before = [tuple(r) for r in conn.execute(
            "SELECT share_class_id, nav_date, unit_nav, acc_nav FROM fund_nav_daily "
            "ORDER BY share_class_id, nav_date").fetchall()]
    finally:
        conn.close()
    return db, before


def test_share_classes_returns_are_isolated_and_history_rows_unchanged(tmp_path):
    db, before = _temp_fund_db_with_two_shares(tmp_path)
    a = load_nav_series(db, code="099A01")
    c = load_nav_series(db, code="099C01")
    assert a is not None and c is not None
    assert a.share_class_id == 1 and c.share_class_id == 2
    ra = compute_nav_indicators(a, field_name="acc_nav")["returns"]["ret_1m"]
    rc = compute_nav_indicators(c, field_name="acc_nav")["returns"]["ret_1m"]
    assert ra["status"] == "ok" and rc["status"] == "ok"
    assert ra["actual_end_date"] == rc["actual_end_date"] == "2024-04-30"
    assert ra["return_value"] != rc["return_value"]
    assert ra["return_value"] < rc["return_value"]
    # 不同份额 A/C 使用各自真实日期/净值，A 的 C 类资产不串入
    assert ra["actual_start_date"] == rc["actual_start_date"]
    conn = sqlite3.connect(db)
    try:
        after = [tuple(r) for r in conn.execute(
            "SELECT share_class_id, nav_date, unit_nav, acc_nav FROM fund_nav_daily "
            "ORDER BY share_class_id, nav_date").fetchall()]
    finally:
        conn.close()
    assert after == before


# ================================================================ 7. 基准引擎缺口与统一结构
def _stock(points, *, basis=BASIS_TOTAL):
    return ComponentSeries(
        component_id="s1", component_kind=COMPONENT_STOCK_INDEX, weight=1.0,
        points=points, contract_basis=basis, index_code="000300",
        index_code_specified_by_contract=True, series_basis=basis,
        weight_evidence="001938_contract_20261130.pdf 第12页",
        weight_evidence_level="official_contract",
        weight_effective_from="2026-01-01", weight_effective_to=None)


def _version():
    from app.fund.benchmark_engine.timeline import VERSION_STATUS_ACTIVE
    return BenchmarkVersion(version_id="v1", formula="test",
                            effective_from="2026-01-01", effective_to=None,
                            status=VERSION_STATUS_ACTIVE)


def _valid_evidence(comp):
    """独立确认 helper 构造的基准证据字段可用。"""
    return comp.weight_evidence and comp.contract_basis


def test_benchmark_daily_return_blocked_across_long_gap():
    comp = _stock({"2026-01-01": 100.0, "2026-01-20": 110.0})
    assert _valid_evidence(comp)
    r = compute_daily_benchmark(trade_date="2026-01-20", versions=[_version()],
                                components=[comp], as_of="2026-01-20")
    assert r.status in (STATUS_BLOCKED, "partial")
    assert r.status != STATUS_COMPUTABLE
    assert r.benchmark_daily_return is None
    assert any("缺口" in str(x) or "间隔" in str(x)
               for x in r.missing_components + r.blocked_reasons)


def test_benchmark_range_summary_blocks_gap_and_calendar_missing_day():
    gap_points = {"2026-01-01": 100.0, "2026-01-02": 110.0,
                  "2026-02-20": 121.0}
    out = compute_range(
        start_date="2026-01-01", end_date="2026-02-20",
        versions=[_version()], components=[_stock(gap_points)],
        as_of="2026-02-20",
        calendar=["2026-01-01", "2026-01-02", "2026-02-20"])
    assert out.get("return_value") is None
    assert out.get("status") != "ok"
    assert out.get("missing_days", 0) >= 1
    assert "缺口" in str(out.get("reason")) or "间隔" in str(out.get("reason"))

    # 日历要求了基准没有的日期：不能跳过该日累计
    miss = compute_range(
        start_date="2026-01-01", end_date="2026-01-05",
        versions=[_version()],
        components=[_stock({"2026-01-01": 100.0, "2026-01-02": 110.0,
                            "2026-01-05": 121.0})],
        as_of="2026-01-05",
        calendar=["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-05"])
    assert miss.get("return_value") is None
    assert miss.get("missing_days", 0) >= 1
    assert miss.get("status") != "ok"


def test_benchmark_range_compounds_only_days_after_start_and_reports_dates():
    points = {"2026-01-01": 100.0, "2026-01-02": 110.0, "2026-01-05": 121.0}
    out = compute_range(
        start_date="2026-01-01", end_date="2026-01-05",
        versions=[_version()], components=[_stock(points)],
        as_of="2026-01-05",
        calendar=["2026-01-01", "2026-01-02", "2026-01-05"])
    assert out.get("status") == "ok", out
    assert out["return_value"] == pytest.approx(0.21, abs=1e-9)
    assert out["actual_start_date"] == "2026-01-01"
    assert out["actual_end_date"] == "2026-01-05"
    assert out["sample_count"] == 2
    assert out["missing_days"] == 0
    assert out["calculation_method"]
    # 兼容旧字段
    assert out["day_count"] == 3
    assert out["status_counts"].get(STATUS_COMPUTABLE, 0) >= 1


# ================================================================ 8. 复合基准组件缺口
def _index_db(tmp_path: Path):
    path = tmp_path / "index_gap.db"
    with get_index_connection(path) as initial:
        init_index_layer(initial)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _insert_index_rows(conn, code, dates, *, basis=RETURN_BASIS_TOTAL):
    upsert_index_master(conn, index_code=code, index_name=code + "指数",
                        data_source="test", return_basis=basis)
    for i, d in enumerate(dates):
        conn.execute(
            "INSERT INTO index_daily (index_code, trade_date, close, source, "
            "collected_at, row_fingerprint, quality_status) VALUES (?,?,?,?,?,?,?)",
            (code, d, 1000.0 + i, "test", "2020-01-01T00:00:00",
             f"fp_{code}_{d}", "valid"))
    conn.commit()


def test_composite_component_long_gap_is_unavailable(tmp_path):
    conn = _index_db(tmp_path)
    try:
        _insert_index_rows(conn, "T900",
                           ["2020-01-02", "2020-01-03", "2020-03-01"])
        v = assess_index_component(conn, "T900")
        assert v["available"] == 0
        assert "缺口" in (v["reason"] or "") or "间隔" in (v["reason"] or "")
        assert v.get("max_gap_days", 0) > 15
    finally:
        conn.close()


def test_composite_with_gap_not_reproducible(tmp_path):
    conn = _index_db(tmp_path)
    try:
        _insert_index_rows(conn, "T901",
                           ["2020-01-02", "2020-01-03", "2020-03-01"])
        _insert_index_rows(conn, "T902",
                           ["2020-01-02", "2020-01-03", "2020-03-01"])
        cid = create_composite(conn, benchmark_name="缺口测试",
                               benchmark_raw_text="x")
        add_component(conn, cid, component_type=COMPONENT_INDEX,
                      component_label="A", index_code="T901", weight=0.5)
        add_component(conn, cid, component_type=COMPONENT_INDEX,
                      component_label="B", index_code="T902", weight=0.5)
        verdict = evaluate_composite(conn, cid)
        assert verdict["is_reproducible"] is False
        assert "缺口" in (verdict.get("missing_reason") or "")
    finally:
        conn.close()


# ================================================================ 9. TR 原型也不跨缺口累计
def test_tr_cumulative_and_annualized_do_not_cross_blocked_gap():
    rows = [
        {"tradeDate": "20240102", "close": 100.0},
        {"tradeDate": "20240103", "close": 110.0},
        {"tradeDate": "20240104", "close": 121.0},
        {"tradeDate": "20240301", "close": 133.1},
        {"tradeDate": "20240304", "close": 135.0},
    ]
    calc = trq.compute_returns(rows, "X", "gross_total_return")
    assert any(b["reason"] == "gap_exceeded" for b in calc["blocked_days"])
    assert len(calc["returns"]) >= 2
    # 缺口后的连续段不能与缺口前连乘成一个总累计收益率
    assert trq.compute_cumulative(calc["returns"]) == []
    assert trq.compute_annualized(calc["returns"]) is None
    # 连续段仍正常计算，既有公式不变
    cont = trq.compute_returns(rows[:3], "X", "gross_total_return")
    cum = trq.compute_cumulative(cont["returns"])
    assert cum[-1]["cum"] == pytest.approx(0.21)
