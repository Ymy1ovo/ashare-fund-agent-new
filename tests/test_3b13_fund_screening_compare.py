"""阶段 3B-13：场外基金筛选、详情与多基金对比工作台专项测试。

所有用例仅使用 tmp_path / tmp_path_factory 创建的临时 SQLite，
不写正式库 data/fund_agent.db；验证只读连接、fail-closed、研究沙盒标识与页面渲染。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import py_compile
import shutil
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_research_workbench import (  # noqa: E402
    WorkbenchDataError, apply_screening, build_comparison, build_fund_detail,
    build_screening_workspace, load_research_snapshot, ro_connect, ro_session,
)

PAGE = ROOT / "dashboard" / "pages" / "7_基金筛选与对比.py"


def _weekdays(start: date, count: int) -> list[str]:
    out = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _seed_db(db: Path) -> dict:
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    full_dates = _weekdays(date(2021, 1, 4), 1043)
    bond_dates = full_dates[:600]
    con = sqlite3.connect(db)
    try:
        # 6 只同一同类组的主动股票基金（fund 1 额外带 C 份额）
        for fid in range(1, 7):
            code = f"10000{fid}"
            con.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
                "is_index_fund, tracking_index, benchmark, established_date, "
                "lifecycle_status, source, ingested_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid, code, f"测试股票基金{fid}", f"测试股票基金{fid}全称",
                 "测试基金公司", "股票型-普通", "股票型-普通", None, None,
                 "沪深300指数", "2020-12-01", "unknown", "test",
                 "2026-01-01T00:00:00+00:00"))
            con.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, is_primary, min_purchase, "
                "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
                (fid, fid, code, f"测试股票基金{fid}A", 1, 10.0, "test",
                 "2026-01-01T00:00:00+00:00"))
        # fund 1 的 C 份额（代码 100011，不为主份额）
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, is_primary, min_purchase, "
            "source, ingested_at) VALUES (11, 1, '100011', '测试股票基金1C', 0, "
            "10.0, 'test', '2026-01-01T00:00:00+00:00')")
        # 债券基金 fund 7（不同 peer_group）
        con.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
            "is_index_fund, tracking_index, benchmark, established_date, "
            "lifecycle_status, source, ingested_at) "
            "VALUES (7,'100007','测试纯债基金','测试纯债基金全称','测试基金公司',"
            "'债券型-普通债券','债券型-普通债券',NULL,NULL,'中债综合指数',"
            "'2020-12-01','unknown','test','2026-01-01T00:00:00+00:00')")
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, is_primary, min_purchase, "
            "source, ingested_at) VALUES (7,7,'100007','测试纯债基金',1,10.0,"
            "'test','2026-01-01T00:00:00+00:00')")
        # 货币基金 fund 8
        con.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
            "is_index_fund, tracking_index, benchmark, established_date, "
            "lifecycle_status, source, ingested_at) "
            "VALUES (8,'100008','测试货币基金','测试货币基金全称','测试基金公司',"
            "'货币型','货币型',NULL,NULL,NULL,'2020-12-01','unknown','test',"
            "'2026-01-01T00:00:00+00:00')")
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, is_primary, min_purchase, "
            "source, ingested_at) VALUES (8,8,'100008','测试货币基金',1,1.0,"
            "'test','2026-01-01T00:00:00+00:00')")
        # 已清盘 fund 9 / 排除池 QDII fund 10 / 无净值 fund 12
        for fid, code, name, l1, status in (
                (9, "100009", "测试清盘基金", "股票型-普通", "terminated"),
                (10, "100010", "测试QDII基金", "QDII-普通股票", "unknown"),
                (12, "100012", "测试无净值基金", "股票型-普通", "unknown")):
            con.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
                "is_index_fund, tracking_index, benchmark, established_date, "
                "lifecycle_status, source, ingested_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid, code, name, name + "全称", "测试基金公司", l1, l1,
                 None, None, "沪深300指数", "2020-12-01", status, "test",
                 "2026-01-01T00:00:00+00:00"))
            con.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, "
                "share_class_code, share_class_name, is_primary, min_purchase, "
                "source, ingested_at) VALUES (?,?,?,?,?,?,?,?)",
                (fid, fid, code, name, 1, 10.0, "test",
                 "2026-01-01T00:00:00+00:00"))

        nav_rows = []
        for share_id, fund_id in [(i, i) for i in range(1, 7)] + [(11, 1)]:
            level = 1.0 + 0.02 * (share_id % 5)
            for idx, d in enumerate(full_dates):
                drift = 0.00012 + 0.00003 * (fund_id % 5)
                wave = 0.0018 * math.sin((idx + share_id) * 0.07) \
                    + 0.0004 * math.cos(idx * 0.13 + share_id)
                if share_id == 11:
                    wave += 0.0001 * math.sin(idx * 0.31)
                level *= 1.0 + drift + wave
                nav_rows.append((
                    share_id, d, "net_value", round(level, 4),
                    round(level * 1.08, 6), "test",
                    "2026-01-01T00:00:00+00:00"))
        level = 1.0
        for idx, d in enumerate(bond_dates):
            level *= 1.0 + 0.00008 + 0.0002 * math.sin(idx * 0.11)
            nav_rows.append((
                7, d, "net_value", round(level, 4), round(level * 1.02, 6),
                "test", "2026-01-01T00:00:00+00:00"))
        for idx, d in enumerate(full_dates):
            nav_rows.append((
                8, d, "money_yield", None, None, "test",
                "2026-01-01T00:00:00+00:00"))
        # 上一条 nav_rows 缺少 per_10k_yield/seven_day_annual，重新构造货币行
        nav_rows = [r for r in nav_rows if not (r[0] == 8 and r[2] == "money_yield")]
        con.executemany(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
            "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
            nav_rows)
        money_rows = []
        for idx, d in enumerate(full_dates):
            money_rows.append((
                8, d, "money_yield", None, None,
                round(0.55 + 0.05 * math.sin(idx * 0.05), 6),
                round(2.0 + 0.15 * math.sin(idx * 0.03), 6),
                "test", "2026-01-01T00:00:00+00:00"))
        con.executemany(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
            "unit_nav, acc_nav, per_10k_yield, seven_day_annual, source, "
            "ingested_at) VALUES (?,?,?,?,?,?,?,?,?)", money_rows)

        # fund 1 一笔有效分红 + 一笔坏值分红（负数应显式标无效）
        con.execute(
            "INSERT INTO fund_dividends (share_class_id, record_date, ex_date, "
            "pay_date, cash_per_share, per_10_raw, dividend_type, reinvest_nav, "
            "source, ingested_at) VALUES (1,'2023-06-14','2023-06-15',"
            "'2023-06-16',0.05,'每10份派现金0.5000元','cash',1.5,'test',"
            "'2026-01-01T00:00:00+00:00')")
        con.execute(
            "INSERT INTO fund_dividends (share_class_id, record_date, ex_date, "
            "pay_date, cash_per_share, per_10_raw, dividend_type, reinvest_nav, "
            "source, ingested_at) VALUES (1,'2023-06-21','2023-06-22',"
            "'2023-06-23',-0.01,'坏值测试','cash',-1.0,'test_bad',"
            "'2026-01-01T00:00:00+00:00')")
        # 费率：fund 1 份额完整；其余多缺费率
        con.executemany(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
            "rate, rate_original, is_annual, evidence_level, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            [(1, "purchase", 0, 0.0015, 0.0015, 0, "C", "test",
              "2026-01-01T00:00:00+00:00"),
             (1, "redemption", 0, 0.005, 0.005, 0, "C", "test",
              "2026-01-01T00:00:00+00:00")])
        con.execute(
            "INSERT INTO fund_aum_history (fund_id, share_class_id, report_date, "
            "aum_total, aum_unit, source, ingested_at, evidence_level, detail) "
            "VALUES (1,1,'2024-12-31',12.5,'亿元','test',"
            "'2026-01-01T00:00:00+00:00','C','{}')")
        con.execute(
            "INSERT INTO fund_subscription_status (share_class_id, as_of_date, "
            "purchase_status, redeem_status, alipay_purchasable, source, "
            "ingested_at) VALUES (1,'2024-12-31','open','open','unknown',"
            "'test','2026-01-01T00:00:00+00:00')")
        con.commit()
    finally:
        con.close()
    return {"dates": full_dates, "bond_dates": bond_dates}


@pytest.fixture(scope="module")
def wb_env(tmp_path_factory):
    base = tmp_path_factory.mktemp("workbench_3b13")
    db = base / "wb_funds.db"
    meta = _seed_db(db)
    return {"db": db, "meta": meta}


@pytest.fixture(scope="module")
def snapshot(wb_env):
    return load_research_snapshot(wb_env["db"])


@pytest.fixture(autouse=True)
def _restore_main_module():
    original = sys.modules.get("__main__")
    try:
        yield
    finally:
        if original is not None:
            sys.modules["__main__"] = original

# ================================================================ 1. 只读与快照
def test_ro_connection_denies_writes_and_missing_path_fails_closed(wb_env):
    db = wb_env["db"]
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    conn = ro_connect(db)
    try:
        assert conn.execute("PRAGMA query_only").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            conn.execute(
                "INSERT INTO fund_master (fund_code_primary, fund_name, "
                "lifecycle_status, source, ingested_at) "
                "VALUES ('999998','x','unknown','t','t')")
    finally:
        conn.close()
    with pytest.raises(WorkbenchDataError):
        ro_connect(db.parent / "missing.db")
    ws = build_screening_workspace(db)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    assert ws["research_only"] is True and ws["is_formal_advice"] is False


def test_snapshot_universe_scoring_and_money_caliber(wb_env, snapshot):
    assert snapshot["research_only"] is True
    assert snapshot["is_formal_advice"] is False
    assert snapshot["gates"]["ready_for_backtest"] is False
    assert snapshot["gates"]["ready_for_formal_ranking"] is False
    assert snapshot["gates"]["benchmark_fully_reproducible"] is False
    assert snapshot["universe"]["share_count"] == 10
    assert snapshot["universe"]["fund_count"] == 9
    codes = {it["fund_code"] for it in snapshot["items"]}
    assert {"100001", "100008", "100012"} <= codes
    assert "100009" not in codes and "100010" not in codes
    for it in snapshot["items"]:
        assert it["research_only"] is True and it["is_formal_advice"] is False
    stock = next(it for it in snapshot["items"] if it["fund_code"] == "100001")
    assert stock["share_code"] == "100001"
    assert stock["fee"]["has_complete_fees"] is True
    assert stock["metrics"]["ret_12m"]["value"] is not None
    money = next(it for it in snapshot["items"] if it["fund_code"] == "100008")
    assert money["is_money_fund"] is True and money["metric_basis"] == "money_yield"
    assert money["metrics"]["ret_12m"]["status"] == "not_applicable"
    assert money["money_metrics"]["seven_day_annual"]["status"] == "ok"
    nod = next(it for it in snapshot["items"] if it["fund_code"] == "100012")
    assert nod["score"]["scoring_status"] == "insufficient_data"
    assert nod["score"]["score"] is None
    assert nod["metrics"]["ret_12m"]["value"] is None
    assert snapshot["scoring_summary"]["ranking_generated"] is False
    assert snapshot["scoring_summary"]["cross_type_comparison_allowed"] is False
    json.dumps(snapshot["items"], ensure_ascii=False, allow_nan=False)


# ================================================================ 2. 筛选
def test_screening_filters_and_flags(snapshot):
    ws = apply_screening(snapshot, {})
    assert ws["screening"]["summary"] == {
        "total": 9, "pass": 9, "fail": 0, "insufficient_data": 0}
    assert ws["screening"]["ranking_generated"] is False
    assert ws["screening"]["cross_type_comparison_allowed"] is False
    assert ws["summary"]["research_only"] is True
    assert ws["summary"]["is_formal_advice"] is False
    assert [it["fund_code"] for it in ws["items"]] == [
        it["fund_code"] for it in snapshot["items"]]

    ws_stock = apply_screening(snapshot, {
        "type_groups": ["股票型基金"], "min_history_days": 1000})
    by_code = {it["fund_code"]: it for it in ws_stock["items"]}
    assert by_code["100001"]["screening_status"] == "pass"
    assert by_code["100007"]["screening_status"] == "fail"
    assert by_code["100008"]["screening_status"] == "fail"
    assert by_code["100012"]["screening_status"] == "insufficient_data"
    assert ws_stock["screening"]["summary"]["pass"] == 6
    assert ws_stock["screening"]["summary"]["insufficient_data"] == 1

    ws_ret = apply_screening(snapshot, {"return_min": {"ret_12m": 999.0}})
    by_ret = {it["fund_code"]: it for it in ws_ret["items"]}
    assert ws_ret["screening"]["summary"]["pass"] == 0
    assert by_ret["100001"]["screening_status"] == "fail"
    assert by_ret["100008"]["screening_status"] == "insufficient_data"
    assert by_ret["100012"]["screening_status"] == "insufficient_data"
    json.dumps(ws_ret, ensure_ascii=False, allow_nan=False)

    for bad in ({"unknown_key": 1}, {"stability_min": 2.0},
                {"return_min": {"ret_12m": float("nan")}},
                {"min_history_days": -1}, {"require_quality_ok": "yes"}):
        with pytest.raises(WorkbenchDataError):
            apply_screening(snapshot, bad)


# ================================================================ 3. 详情
def test_detail_includes_indicators_score_dividends_and_flags(wb_env, snapshot):
    db = wb_env["db"]
    d = build_fund_detail(db, "100001")
    assert d["status"] == "found"
    assert d["research_only"] is True and d["is_formal_advice"] is False
    assert d["selected_share_code"] == "100001"
    assert d["representative_share_code"] == "100001"
    assert {s["share_code"] for s in d["shares"]} == {"100001", "100011"}
    assert d["score"] is not None
    assert d["score"]["ranking_generated"] is False
    assert "dimension_scores" in d["score"]
    assert len(d["nav_series"]) == 1043
    assert d["metrics_summary"]["ret_12m"]["value"] is not None
    div = d["dividend_history"]
    assert div["table_available"] is True
    assert div["valid_count"] == 1 and div["invalid_count"] == 1
    invalid = [r for r in div["rows"] if not r["valid"]]
    assert invalid and any("cash_per_share" in i for i in invalid[0]["issues"])
    assert d["fee_info"]["available"] is True
    assert d["fee_info"]["purchase_fee"]["available"] is True
    assert d["aum_info"]["available"] is True
    assert d["aum_info"]["normalized_aum_yi"] == pytest.approx(12.5)
    assert d["subscription_info"]["available"] is True
    json.dumps(d, ensure_ascii=False, allow_nan=False)
    d2 = build_fund_detail(db, "100001", snapshot=snapshot)
    assert d2["selected_share_code"] == "100001"
    assert d2["metrics_summary"]["ret_12m"] == d["metrics_summary"]["ret_12m"]
    assert d2["score"]["scoring_status"] == d["score"]["scoring_status"]


def test_detail_c_share_money_and_status_boundaries(wb_env, snapshot):
    db = wb_env["db"]
    c = build_fund_detail(db, "100011", snapshot=snapshot)
    assert c["status"] == "found" and c["selected_share_code"] == "100011"
    assert c["representative_share_code"] == "100001"
    assert build_fund_detail(
        db, "100001", share_code="100011",
        snapshot=snapshot)["selected_share_code"] == "100011"

    m = build_fund_detail(db, "100008", snapshot=snapshot)
    assert m["status"] == "found" and m["is_money_fund"] is True
    assert m["metric_basis"] == "money_yield"
    assert len(m["money_series"]) == 1043 and m["nav_series"] == []
    assert m["indicators"]["uses_unit_nav"] is False
    assert m["metrics_summary"]["ret_12m"]["status"] == "not_applicable"
    assert m["money_metrics_summary"]["seven_day_annual"]["latest_date"] is not None
    assert m["score"]["scoring_profile"] == "money_market_v1"
    json.dumps(m, ensure_ascii=False, allow_nan=False)

    assert build_fund_detail(db, "abc")["status"] == "invalid_code"
    assert build_fund_detail(db, "999999")["status"] == "not_found"
    assert build_fund_detail(db, "100009")["status"] == "terminated"
    assert build_fund_detail(db, "100010")["status"] == "excluded_product"
    nod = build_fund_detail(db, "100012", snapshot=snapshot)
    assert nod["status"] == "no_nav_data"
    assert nod["indicators"] is None and nod["nav_series"] == []
    assert nod["score"] is None
    assert nod["research_only"] is True and nod["is_formal_advice"] is False


# ================================================================ 4. 多基金对比
def test_comparison_ok_same_peer_window_and_curves(wb_env):
    db = wb_env["db"]
    cmp = build_comparison(db, ["100001", "100002"])
    assert cmp["status"] == "ok"
    assert cmp["research_only"] is True and cmp["is_formal_advice"] is False
    assert cmp["ranking_generated"] is False
    assert cmp["cross_group_comparison_allowed"] is False
    assert cmp["excess_return_status"] == "not_available"
    cw = cmp["common_window"]
    assert cw["date_min"] == wb_env["meta"]["dates"][0]
    assert cw["date_max"] == wb_env["meta"]["dates"][-1]
    assert set(cmp["curves"]) == {"100001", "100002"}
    for cv in cmp["curves"].values():
        pts = cv["points"]
        assert pts[0]["date"] == cw["date_min"]
        assert pts[-1]["date"] == cw["date_max"]
        assert pts[0]["normalized_acc_nav"] == pytest.approx(1.0)
        assert pts[0]["cumulative_nav_change_rate"] == pytest.approx(0.0)
        assert len(pts) == cw["common_date_count"]
    for f in cmp["funds"]:
        assert f["window_return"]["status"] == "ok"
        assert f["actual_start_date"] == cw["date_min"]
    json.dumps(cmp, ensure_ascii=False, allow_nan=False)

    dates = wb_env["meta"]["dates"]
    bounded = build_comparison(
        db, ["100001", "100003"], start_date=dates[100], end_date=dates[500])
    assert bounded["status"] == "ok"
    assert bounded["common_window"]["date_min"] == dates[100]
    assert bounded["common_window"]["date_max"] == dates[500]
    assert build_comparison(db, ["100001", "100002"],
                            start_date="2024-01-01",
                            end_date="2020-01-01")["status"] == "invalid_request"


def test_comparison_blocks_cross_group_money_and_invalid(wb_env):
    db = wb_env["db"]
    cross = build_comparison(db, ["100001", "100007"])
    assert cross["status"] == "not_comparable"
    assert cross["same_peer_group"] is False and cross["curves"] == {}
    money = build_comparison(db, ["100001", "100008"])
    assert money["status"] == "insufficient_data"
    assert "货币基金" in money["reason"] and money["curves"] == {}
    assert build_comparison(db, ["100001"])["status"] == "invalid_request"
    assert build_comparison(db, ["100001", "100001"])["status"] == "invalid_request"
    assert build_comparison(db, ["100001", "abc"])["status"] == "invalid_code"
    assert build_comparison(db, ["100001", "999999"])["status"] == "insufficient_data"
    for r in (cross, money):
        assert r["research_only"] is True and r["is_formal_advice"] is False


def test_comparison_blocks_gap_over_threshold(wb_env, tmp_path):
    dst = tmp_path / "gap.db"
    shutil.copy2(wb_env["db"], dst)
    cut = wb_env["meta"]["dates"][300:320]
    con = sqlite3.connect(dst)
    try:
        con.executemany(
            "DELETE FROM fund_nav_daily WHERE share_class_id=2 "
            "AND nav_kind='net_value' AND nav_date=?", [(d,) for d in cut])
        con.commit()
    finally:
        con.close()
    cmp = build_comparison(dst, ["100001", "100002"])
    assert cmp["status"] == "insufficient_data"
    assert "缺口" in cmp["reason"] or "不可算" in cmp["reason"]
    assert cmp["curves"] == {}


# ================================================================ 5. 页面
def _load_page():
    spec = importlib.util.spec_from_file_location("fund_workbench_page7", PAGE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_page_static_helpers_and_no_forbidden_language():
    py_compile.compile(str(PAGE), doraise=True)
    text = PAGE.read_text(encoding="utf-8")
    for needed in ("研究沙盒", "不构成任何正式投资建议", "research_only",
                   "is_formal_advice", "report_gate_dict", "mode=ro"):
        assert needed in text, needed
    for forbidden in ("init_db", "建议买入", "建议卖出", "推荐买入",
                      "推荐卖出", "立即买入", "立即卖出", "应当申购", "应当赎回"):
        assert forbidden not in text, forbidden
    report = (ROOT / "reports" / "phase3B12_fund_dividends.md").read_text(
        encoding="utf-8")
    assert "FULL_PYTEST_RESULT" not in report
    page = _load_page()
    banner = page.gate_banner_text({
        "ready_for_backtest": False, "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False})
    assert "研究沙盒" in banner and "回测执行=关闭" in banner
    assert page.format_pct(0.1234) == "12.34%"
    assert page.format_pct(None) == "N/A"
    assert page.format_number(0.5, 3) == "0.500"
    with pytest.raises(ValueError):
        page.parse_optional_float("nan")
    cfg = page.build_filter_config(
        product_classes=["active_equity"], type_groups=["股票型基金"],
        min_history_days_text="1000", min_nav_rows_text="600",
        ret_12m_min_pct_text="5", ret_36m_min_pct_text="",
        max_drawdown_max_pct_text="20", stability_min_text="0.5",
        require_quality_ok=True, require_peer_available=True)
    assert cfg["product_classes"] == ["active_equity"]
    assert cfg["min_history_days"] == 1000 and cfg["min_nav_rows"] == 600
    assert cfg["return_min"]["ret_12m"] == pytest.approx(0.05)
    assert cfg["max_drawdown_max"] == pytest.approx(0.20)
    assert cfg["stability_min"] == pytest.approx(0.5)
    assert cfg["require_quality_ok"] is True
    assert cfg["require_peer_available"] is True
    with pytest.raises(ValueError):
        page.build_filter_config(stability_min_text="2")


def test_page_app_test_renders_with_temp_db(monkeypatch, wb_env):
    from streamlit.testing.v1 import AppTest
    import app.config as config_module
    import app.database.db as db_module
    db = wb_env["db"]
    sentinel = SimpleNamespace(
        database_path=db, data_dir=db.parent, log_dir=db.parent,
        report_dir=db.parent)
    monkeypatch.setattr(db_module, "settings", sentinel)
    monkeypatch.setattr(config_module, "settings", sentinel)
    at = AppTest.from_file(str(PAGE), default_timeout=90)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = []
    for kind in ("title", "markdown", "caption", "warning", "info",
                 "error", "success", "subheader"):
        for el in at.get(kind):
            texts.append(str(getattr(el, "value", "")))
    joined = "\n".join(texts)
    assert "场外基金筛选" in joined
    assert "研究沙盒" in joined
    assert "research_only=True" in joined
    assert "回测执行=关闭" in joined
    assert not at.error, [str(e.value) for e in at.error]