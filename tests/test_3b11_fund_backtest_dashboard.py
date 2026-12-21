"""阶段 3B-11：Streamlit 场外基金回测工作台专项测试（无浏览器，临时库）。"""
from __future__ import annotations

import importlib.util
import py_compile
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import FundRuleError  # noqa: E402
from app.fund_backtest.adapter import _ro_connect, list_funds_for_backtest  # noqa: E402

PAGE = ROOT / "dashboard" / "pages" / "6_场外基金回测.py"
DAYS = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]


@pytest.fixture()
def fund_db(tmp_path):
    db = tmp_path / "funds.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT NOT NULL,
                                  fund_name TEXT NOT NULL DEFAULT '');
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER NOT NULL,
            share_class_code TEXT NOT NULL, share_class_name TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 1, min_purchase REAL);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER NOT NULL, nav_date TEXT NOT NULL,
            nav_kind TEXT NOT NULL DEFAULT 'net_value', unit_nav REAL,
            acc_nav REAL, per_10k_yield REAL, seven_day_annual REAL,
            daily_return REAL, nav_status TEXT NOT NULL DEFAULT 'normal',
            source TEXT NOT NULL DEFAULT 'test', ingested_at TEXT NOT NULL DEFAULT '');
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY AUTOINCREMENT, share_class_id INTEGER NOT NULL,
            fee_type TEXT NOT NULL, tier_order INTEGER NOT NULL,
            lower_bound REAL, upper_bound REAL, rate REAL,
            holding_days_min INTEGER, holding_days_max INTEGER,
            holding_days_max_inclusive INTEGER,
            effective_from TEXT, effective_to TEXT,
            source TEXT NOT NULL DEFAULT 'test', evidence_level TEXT NOT NULL DEFAULT 'C',
            ingested_at TEXT NOT NULL DEFAULT '');
    """)
    conn.execute("INSERT INTO fund_master VALUES (1, '000001', '测试基金一')")
    conn.execute("INSERT INTO fund_share_classes VALUES (501, 1, '000001', '测试基金一A', 1, 10.0)")
    conn.execute("INSERT INTO fund_master VALUES (2, '000002', '测试基金二')")
    conn.execute("INSERT INTO fund_share_classes VALUES (502, 2, '000002', '测试基金二A', 1, 10.0)")
    for d in DAYS:
        for sid in (501, 502):
            conn.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, unit_nav, nav_status) "
                "VALUES (?, ?, 'net_value', 2.0, 'normal')", (sid, d))
    for fee_type, order, rate, lo, hi in [
            ('purchase', 0, 0.015, 0.0, None), ('redemption', 0, 0.005, None, None)]:
        conn.execute(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, lower_bound, "
            "upper_bound, rate) VALUES (501, ?, ?, ?, ?, ?)",
            (fee_type, order, rate, lo, hi))
    conn.commit()
    conn.close()
    return db


def _load_page():
    spec = importlib.util.spec_from_file_location("fund_backtest_page6", PAGE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ================================================================ 1. 基金列表只读 helper
def test_list_funds_metadata_and_fee_flags(fund_db):
    funds = list_funds_for_backtest(fund_db)
    by_code = {f["share_class_code"]: f for f in funds}
    assert by_code["000001"]["nav_count"] == 5
    assert by_code["000001"]["min_nav_date"] == DAYS[0]
    assert by_code["000001"]["max_nav_date"] == DAYS[-1]
    assert by_code["000001"]["has_complete_fees"] is True
    assert by_code["000002"]["has_complete_fees"] is False
    assert by_code["000002"]["purchase_tier_count"] == 0
    conn = _ro_connect(fund_db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO fund_master VALUES (9, '999999', 'x')")
            conn.commit()
    finally:
        conn.close()


# ================================================================ 2/3. 手动费率 fail-closed 与标记
def test_manual_rule_requires_explicit_confirmation():
    page = _load_page()
    with pytest.raises(FundRuleError):
        page.build_manual_rule("000002", purchase_rate=0.015,
                               redeem_rates=(0.015, 0.005, 0.0), confirmed=False)
    rule = page.build_manual_rule("000002", purchase_rate=0.015,
                                  redeem_rates=(0.015, 0.005, 0.0), confirmed=True)
    assert rule.rule_verified is False
    assert "未验证" in rule.rule_source
    assert rule.purchase_fee_tiers[0].rate == pytest.approx(0.015)
    assert [t.rate for t in rule.redeem_fee_tiers] == pytest.approx([0.015, 0.005, 0.0])
    assert rule.redeem_fee_tiers[0].holding_days_max == 7
    assert rule.redeem_fee_tiers[1].holding_days_min == 7
    assert rule.redeem_fee_tiers[2].holding_days_min == 30
    with pytest.raises(FundRuleError):
        page.build_manual_rule("000002", purchase_rate=0.5,
                               redeem_rates=(0.015, 0.005, 0.0), confirmed=True)


# ================================================================ 4. 页面静态检查
def test_page_syntax_notice_and_no_advice_language():
    py_compile.compile(str(PAGE), doraise=True)
    text = PAGE.read_text(encoding="utf-8")
    assert "研究沙盒" in text
    assert "不构成正式投资建议" in text
    assert "三项业务门禁当前关闭" in text
    assert "report_gate_dict" in text
    assert "run_fund_backtest_from_db" in text
    for forbidden in ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
                      "立即买入", "立即卖出", "应当申购", "应当赎回"):
        assert forbidden not in text, forbidden
    page = _load_page()
    banner = page.gate_banner_text({
        "ready_for_backtest": False, "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False})
    assert banner.startswith("研究沙盒")
    assert "[有费率]" in page.fund_label({
        "share_class_code": "000001", "fund_name": "测试基金一A", "nav_count": 5,
        "min_nav_date": DAYS[0], "max_nav_date": DAYS[-1], "has_complete_fees": True})
    assert "[需手动假设费率]" in page.fund_label({
        "share_class_code": "000002", "fund_name": "测试基金二A", "nav_count": 5,
        "min_nav_date": DAYS[0], "max_nav_date": DAYS[-1], "has_complete_fees": False})


# ================================================================ 5. AppTest 无报错渲染（环境支持时）
def test_page_app_test_renders_without_exception():
    try:
        from streamlit.testing.v1 import AppTest
    except Exception:
        pytest.skip("当前环境不支持 streamlit AppTest")
    at = AppTest.from_file(str(PAGE), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
