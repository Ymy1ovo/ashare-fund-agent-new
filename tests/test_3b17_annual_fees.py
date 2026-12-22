"""阶段 3B-17：管理费/托管费显式核对专项测试（纯内存 + 临时 SQLite）。"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import math
import py_compile
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    FeeTier, FundBacktestConfig, FundBacktestEngine, FundBacktestError,
    FundRuleError, FundRuleSpec, OrderRequest,
)
from app.fund_backtest.annual_fees import (  # noqa: E402
    ANNUAL_FEE_NOTE, ANNUAL_FEE_TYPES, REQUIRED_ANNUAL_FEE_TYPES,
    AnnualFeeRates, load_annual_fee_rates, reconcile_annual_fees,
)

DAYS = [f"2024-01-{d:02d}" for d in range(1, 16)]
PAGE6 = ROOT / "dashboard" / "pages" / "6_场外基金回测.py"
PAGE8 = ROOT / "dashboard" / "pages" / "8_多基金组合定投回测.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _rule(code: str = "000001") -> FundRuleSpec:
    return FundRuleSpec(
        fund_code=code, purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=0.0, source="test"),),
        redeem_fee_tiers=(FeeTier(tier_order=0, rate=0.0, source="test"),),
        purchase_discount=1.0,
    )


def _navs(code: str = "000001", start: float = 2.0, step: float = 0.05):
    return {code: {d: round(start + step * i, 6) for i, d in enumerate(DAYS)}}


def _sample_result():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=2000.0)
    orders = [
        OrderRequest("buy-1", "000001", "purchase", DAYS[0], amount=1000.0),
        OrderRequest("redeem-1", "000001", "redeem", DAYS[5], shares=100.0),
    ]
    return FundBacktestEngine(cfg, {"000001": _rule()}, DAYS, _navs()).run(orders)


def _create_db(path: Path, *, include_share_fee_cols: bool = True,
               include_annual_cols: bool = True) -> Path:
    conn = sqlite3.connect(path)
    sc_extra = (", management_fee REAL, custody_fee REAL, sales_service_fee REAL"
                if include_share_fee_cols else "")
    annual_cols = (
        ", is_annual INTEGER, announcement_id TEXT, evidence_level TEXT DEFAULT 'C'"
        if include_annual_cols else "")
    conn.executescript(f"""
        CREATE TABLE fund_master (
            fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT NOT NULL,
            fund_name TEXT NOT NULL DEFAULT '');
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER NOT NULL,
            share_class_code TEXT NOT NULL, share_class_name TEXT NOT NULL DEFAULT '',
            is_primary INTEGER NOT NULL DEFAULT 1, min_purchase REAL{sc_extra});
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY AUTOINCREMENT, share_class_id INTEGER NOT NULL,
            fee_type TEXT NOT NULL, tier_order INTEGER NOT NULL DEFAULT 0,
            lower_bound REAL, upper_bound REAL, rate REAL,
            holding_days_min INTEGER, holding_days_max INTEGER,
            holding_days_max_inclusive INTEGER,
            effective_from TEXT, effective_to TEXT,
            source TEXT NOT NULL DEFAULT 'test',
            ingested_at TEXT NOT NULL DEFAULT ''{annual_cols});
    """)
    conn.executemany(
        "INSERT INTO fund_master VALUES (?,?,?)",
        [(1, "000001", "测试基金A"), (2, "000002", "测试基金B"),
         (3, "000003", "测试基金C"), (4, "000004", "测试基金D")])
    if include_share_fee_cols:
        conn.executemany(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, min_purchase, management_fee, custody_fee, "
            "sales_service_fee) VALUES (?,?,?,?,?,?,?,?,?)",
            [(501, 1, "000001", "测试基金A", 1, 10.0, None, None, None),
             (502, 2, "000002", "测试基金B", 1, 10.0, None, None, None),
             (503, 3, "000003", "测试基金C", 1, 10.0, 0.015, 0.0025, 0.0),
             (504, 4, "000004", "测试基金D", 1, 10.0, 0.02, None, None)])
    else:
        conn.executemany(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, min_purchase) VALUES (?,?,?,?,?,?)",
            [(501, 1, "000001", "测试基金A", 1, 10.0),
             (502, 2, "000002", "测试基金B", 1, 10.0),
             (503, 3, "000003", "测试基金C", 1, 10.0),
             (504, 4, "000004", "测试基金D", 1, 10.0)])
    if include_annual_cols:
        rows = [
            (501, "management", 0, 0.015, 1, "2024-01-01", None, "src", "A-", "AN1"),
            (501, "custody", 0, 0.0025, 1, "2024-01-01", None, "src", "A-", "AN1"),
            (501, "sales_service", 0, 0.0, 1, None, None, "src", "C", None),
            (503, "management", 0, 0.015, 1, "2024-01-01", None, "src", "A-", "AN1"),
            (503, "custody", 0, 0.0025, 1, "2024-01-01", None, "src", "A-", "AN1"),
            (503, "sales_service", 0, 0.0, 1, None, None, "src", "C", None),
            (504, "management", 0, 0.02, 1, "2024-01-01", None, "src", "A-", "AN1"),
        ]
        conn.executemany(
            "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, rate, "
            "is_annual, effective_from, effective_to, source, evidence_level, "
            "announcement_id) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


@pytest.fixture()
def fee_db(tmp_path):
    return _create_db(tmp_path / "fees.db")


# ================================================================ 1. 只读加载
def test_load_annual_fee_rates_complete_and_missing(fee_db):
    before = hashlib.sha256(Path(fee_db).read_bytes()).hexdigest()
    r = load_annual_fee_rates(fee_db, "000001")
    assert isinstance(r, AnnualFeeRates)
    assert r.complete is True and r.missing == ()
    assert r.management_fee == pytest.approx(0.015)
    assert r.custody_fee == pytest.approx(0.0025)
    assert r.sales_service_fee == pytest.approx(0.0)
    assert r.combined_management_custody_rate == pytest.approx(0.0175)
    assert r.research_only is True and r.is_formal_advice is False
    assert r.note == ANNUAL_FEE_NOTE
    assert r.sources["management"]["effective_from"] == "2024-01-01"
    assert r.sources["management"]["announcement_id"] == "AN1"
    # 缺管理费/托管费：默认 fail-closed；require_complete=False 返回 None 而非 0
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(fee_db, "000002")
    r2 = load_annual_fee_rates(fee_db, "000002", require_complete=False)
    assert r2.complete is False
    assert r2.management_fee is None and r2.custody_fee is None
    assert r2.sales_service_fee is None
    assert r2.combined_management_custody_rate is None
    assert r2.missing == ("management", "custody")
    # 部分缺失（只有管理费）
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(fee_db, "000004")
    r4 = load_annual_fee_rates(fee_db, "000004", require_complete=False)
    assert r4.management_fee == pytest.approx(0.02)
    assert r4.custody_fee is None
    assert r4.combined_management_custody_rate is None
    assert r4.missing == ("custody",)
    # 与 share_class 列一致
    r3 = load_annual_fee_rates(fee_db, "000003")
    assert r3.complete is True and r3.management_fee == pytest.approx(0.015)
    after = hashlib.sha256(Path(fee_db).read_bytes()).hexdigest()
    assert after == before


def test_load_annual_fee_rates_invalid_and_conflicts_fail_closed(tmp_path):
    # 非法费率 / is_annual=0 / 重复规则 / 列冲突 / 缺表 / 未知基金
    db = _create_db(tmp_path / "bad.db")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE fund_fee_rules SET rate=-0.01 WHERE share_class_id=501 "
                 "AND fee_type='management'")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db, "000001")

    db2 = _create_db(tmp_path / "bad2.db")
    conn = sqlite3.connect(db2)
    conn.execute("UPDATE fund_fee_rules SET rate=0.5 WHERE share_class_id=501 "
                 "AND fee_type='management'")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db2, "000001")

    db3 = _create_db(tmp_path / "bad3.db")
    conn = sqlite3.connect(db3)
    conn.execute("UPDATE fund_fee_rules SET is_annual=0 WHERE share_class_id=501 "
                 "AND fee_type='management'")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db3, "000001")

    db4 = _create_db(tmp_path / "bad4.db")
    conn = sqlite3.connect(db4)
    conn.execute(
        "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, rate, "
        "is_annual, source, evidence_level) VALUES (501, 'management', 1, 0.015, 1, "
        "'dup', 'C')")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db4, "000001")

    db5 = _create_db(tmp_path / "bad5.db")
    conn = sqlite3.connect(db5)
    conn.execute("UPDATE fund_share_classes SET management_fee=0.01 "
                 "WHERE share_class_id=503")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db5, "000003")

    db6 = _create_db(tmp_path / "bad6.db")
    conn = sqlite3.connect(db6)
    conn.execute("UPDATE fund_share_classes SET custody_fee=0.002 "
                 "WHERE share_class_id=502")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db6, "000002", require_complete=False)

    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db, "999999")
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(empty, "000001")


def test_load_annual_fee_rates_old_schema_compatible(tmp_path):
    db = _create_db(tmp_path / "old.db", include_share_fee_cols=False,
                    include_annual_cols=False)
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db, "000001")
    r = load_annual_fee_rates(db, "000001", require_complete=False)
    assert r.complete is False and r.missing == ("management", "custody")
    assert r.management_fee is None and r.custody_fee is None
    # 旧库若存在 annual 类型记录但没有 is_annual 列，无法核验年度标记 -> fail-closed
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, "
                 "rate, source) VALUES (501, 'management', 0, 0.015, 'old')")
    conn.commit()
    conn.close()
    with pytest.raises(FundRuleError):
        load_annual_fee_rates(db, "000001", require_complete=False)


# ================================================================ 2. 显式核对
def test_reconcile_annual_fees_with_result_no_double_count(fee_db):
    result = _sample_result()
    final_before = result.final_equity
    avg_mv = sum(p.holdings_market_value for p in result.equity_curve) / len(
        result.equity_curve)
    assert avg_mv > 0
    audit = reconcile_annual_fees(fee_db, "000001", result=result,
                                  require_complete=True)
    assert audit["fund_code"] == "000001"
    assert audit["status"] == "ok"
    assert audit["complete"] is True and audit["missing"] == []
    assert audit["management_fee"] == pytest.approx(0.015)
    assert audit["custody_fee"] == pytest.approx(0.0025)
    assert audit["combined_management_custody_rate"] == pytest.approx(0.0175)
    assert audit["average_holdings_market_value"] == pytest.approx(avg_mv)
    assert audit["estimated_annual_management_fee"] == pytest.approx(avg_mv * 0.015)
    assert audit["estimated_annual_custody_fee"] == pytest.approx(avg_mv * 0.0025)
    assert audit["estimated_annual_management_custody_fee"] == pytest.approx(
        avg_mv * 0.0175)
    assert audit["already_embedded_in_nav"] is True
    assert audit["deducted_from_equity"] is False
    assert audit["estimate_only"] is True
    assert audit["research_only"] is True and audit["is_formal_advice"] is False
    assert audit["note"] == ANNUAL_FEE_NOTE
    assert result.final_equity == final_before
    json.dumps(audit, ensure_ascii=False, allow_nan=False)

    # 缺项不填 0
    audit2 = reconcile_annual_fees(fee_db, "000002", result=result,
                                   require_complete=False)
    assert audit2["status"] == "incomplete"
    assert audit2["complete"] is False
    assert audit2["missing"] == ["management", "custody"]
    assert audit2["management_fee"] is None and audit2["custody_fee"] is None
    assert audit2["estimated_annual_management_fee"] is None
    assert audit2["estimated_annual_custody_fee"] is None
    assert audit2["estimated_annual_management_custody_fee"] is None
    with pytest.raises(FundRuleError):
        reconcile_annual_fees(fee_db, "000002", result=result,
                              require_complete=True)

    # 不传 result 只披露费率
    audit3 = reconcile_annual_fees(fee_db, "000001")
    assert audit3["average_holdings_market_value"] is None
    assert audit3["estimated_annual_management_fee"] is None
    assert audit3["status"] == "ok"


def test_reconcile_annual_fees_invalid_result_fail_closed(fee_db):
    result = _sample_result()
    with pytest.raises(FundRuleError):
        reconcile_annual_fees(fee_db, "000001", result="not-result")
    empty = replace(result, equity_curve=())
    with pytest.raises(FundBacktestError):
        reconcile_annual_fees(fee_db, "000001", result=empty)
    bad_point = replace(result.equity_curve[0],
                        holdings_market_value=float("nan"))
    bad_curve = (bad_point,) + result.equity_curve[1:]
    with pytest.raises(FundBacktestError):
        reconcile_annual_fees(fee_db, "000001",
                              result=replace(result, equity_curve=bad_curve))
    neg_point = replace(result.equity_curve[0], holdings_market_value=-1.0)
    bad_curve2 = (neg_point,) + result.equity_curve[1:]
    with pytest.raises(FundBacktestError):
        reconcile_annual_fees(fee_db, "000001",
                              result=replace(result, equity_curve=bad_curve2))


# ================================================================ 3. 页面集成
def _load_page(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_pages_annual_fee_audit_helpers_and_static(fee_db):
    result = _sample_result()
    p6 = _load_page(PAGE6, "fund_backtest_page6_3b17")
    row = p6.build_annual_fee_audit_row(fee_db, "000001", result)
    assert row["基金代码"] == "000001"
    assert row["管理费率(年)"] == pytest.approx(0.015)
    assert row["托管费率(年)"] == pytest.approx(0.0025)
    assert row["管理+托管合计"] == pytest.approx(0.0175)
    assert row["状态"] == "ok"
    missing_row = p6.build_annual_fee_audit_row(fee_db, "000002", result)
    assert missing_row["状态"] == "incomplete"
    assert missing_row["管理费率(年)"] is None
    assert missing_row["托管费率(年)"] is None
    assert "management" in missing_row["缺失项"]

    p8 = _load_page(PAGE8, "fund_portfolio_page8_3b17")
    rows = p8.build_annual_fee_audit_rows(fee_db, ["000001", "000002"], result)
    assert [r["基金代码"] for r in rows] == ["000001", "000002"]
    assert rows[0]["状态"] == "ok" and rows[1]["状态"] == "incomplete"
    assert rows[1]["管理费率(年)"] is None

    for page in (PAGE6, PAGE8):
        py_compile.compile(str(page), doraise=True)
        text = page.read_text(encoding="utf-8")
        for needed in ("管理费/托管费显式核对", "reconcile_annual_fees",
                       "已嵌入净值", "不重复扣减"):
            assert needed in text, (page.name, needed)
        for word in FORBIDDEN:
            assert word not in text, (page.name, word)
