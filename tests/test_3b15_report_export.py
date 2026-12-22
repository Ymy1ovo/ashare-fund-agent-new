"""阶段 3B-15：回测结果只读导出报告专项测试（纯内存结果 + tmp_path，不写正式库）。"""
from __future__ import annotations

import csv
import io
import json
import py_compile
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    DividendEvent, FeeTier, FundBacktestConfig, FundBacktestEngine,
    FundBacktestError, FundRuleError, FundRuleSpec, OrderRequest,
    PortfolioFundPlan, build_breakdown_csv, build_confirmations_csv,
    build_dividends_csv, build_equity_curve_csv, build_rejected_orders_csv,
    build_summary_csv, export_backtest_report, format_summary_dict,
    portfolio_breakdown, render_backtest_report_html,
    render_backtest_report_markdown, run_portfolio_backtest,
    summarize_fund_backtest, validate_report_inputs,
)
from app.fund_backtest.report_export import REPORT_NOTE  # noqa: E402

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")
PAGE6 = ROOT / "dashboard" / "pages" / "6_场外基金回测.py"
PAGE8 = ROOT / "dashboard" / "pages" / "8_多基金组合定投回测.py"


def _rule(code: str = "000001", *, purchase_rate: float = 0.015,
          redeem_rate: float = 0.005, discount: float = 0.1) -> FundRuleSpec:
    return FundRuleSpec(
        fund_code=code, purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=purchase_rate,
                                    source="test"),),
        redeem_fee_tiers=(FeeTier(tier_order=0, rate=redeem_rate,
                                  source="test"),),
        purchase_discount=discount)


def _navs(code: str = "000001", start: float = 2.0, step: float = 0.1):
    return {code: {d: round(start + step * i, 6) for i, d in enumerate(DAYS)}}


@pytest.fixture(scope="module")
def sample():
    rule = _rule("000001")
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=10000.0, dividend_mode="cash")
    orders = [
        OrderRequest(order_id="buy-1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=5000.0),
        OrderRequest(order_id="redeem-1", fund_code="000001", side="redeem",
                     trade_date=DAYS[5], shares=500.0),
    ]
    div = DividendEvent(fund_code="000001", ex_date=DAYS[3],
                        cash_per_share=0.1, source="test")
    engine = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs(),
                                dividends=[div])
    result = engine.run(orders)
    summary = summarize_fund_backtest(result)
    return {"result": result, "summary": summary, "rule": rule, "config": cfg}


@pytest.fixture(scope="module")
def short_result():
    rule = _rule("000001", purchase_rate=0.0, redeem_rate=0.0, discount=1.0)
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[0],
                             initial_cash=1000.0)
    engine = FundBacktestEngine(cfg, {"000001": rule}, [DAYS[0]],
                                _navs())
    result = engine.run([])
    summary = summarize_fund_backtest(result)
    return result, summary


@pytest.fixture(scope="module")
def portfolio_sample():
    plans = [
        PortfolioFundPlan("000001", amount=5000.0, mode="lump_sum",
                          rule=_rule("000001", purchase_rate=0.0,
                                     redeem_rate=0.0, discount=1.0)),
        PortfolioFundPlan("000002", amount=3000.0, mode="lump_sum",
                          rule=_rule("000002", purchase_rate=0.0,
                                     redeem_rate=0.0, discount=1.0)),
    ]
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=10000.0)
    navs = {"000001": _navs("000001", 2.0, 0.1)["000001"],
            "000002": _navs("000002", 3.0, 0.05)["000002"]}
    div = DividendEvent(fund_code="000001", ex_date=DAYS[3],
                        cash_per_share=0.05, source="test")
    result, summary = run_portfolio_backtest(cfg, plans, DAYS, navs,
                                             dividends=[div])
    bd = portfolio_breakdown(result, ["000001", "000002"])
    return result, summary, bd


# ================================================================ 1. Markdown
def test_markdown_report_contains_metrics_flags_and_gates(sample, portfolio_sample):
    result, summary = sample["result"], sample["summary"]
    md = render_backtest_report_markdown(
        result, summary, title="测试回测报告",
        generated_at="2026-12-22T10:00:00+08:00")
    assert "# 测试回测报告" in md
    assert REPORT_NOTE in md
    assert "research_only: True" in md
    assert "is_formal_advice: False" in md
    assert "generated_at: 2026-12-22T10:00:00+08:00" in md
    for key in ("ready_for_backtest", "ready_for_formal_ranking",
                "benchmark_fully_reproducible"):
        assert f"| {key} | 关闭 (False) |" in md
    assert "gate_source: static_closed" in md
    assert "gate_version: 3B-9.23.v1" in md
    assert f"| 期末权益 | {summary.final_equity:.6f} |" in md
    assert f"| 总收益率 | {summary.total_return * 100:.4f}% |" in md
    assert f"| 总费用 | {summary.total_fees_paid:.6f} |" in md
    assert f"| 累计分红收入 | {summary.total_dividend_income:.6f} |" in md
    assert "| 申购确认笔数 | 1 |" in md
    assert "| 赎回确认笔数 | 1 |" in md
    assert "| 逐日对账通过 | 是 |" in md
    assert "## 限制" in md
    for word in FORBIDDEN:
        assert word not in md
    # 带组合拆解
    p_result, p_summary, p_bd = portfolio_sample
    md2 = render_backtest_report_markdown(
        p_result, p_summary, breakdown=p_bd,
        generated_at="2026-12-22T10:00:00+08:00")
    assert "## 分基金拆解" in md2
    assert "000001" in md2 and "000002" in md2
    for word in FORBIDDEN:
        assert word not in md2


def test_markdown_none_values_are_na_not_zero(short_result):
    result, summary = short_result
    assert summary.annualized_return is None
    assert summary.annualized_volatility is None
    assert summary.sharpe_ratio is None
    md = render_backtest_report_markdown(result, summary)
    assert "| 年化收益率 | N/A |" in md
    assert "| 年化波动率 | N/A |" in md
    assert "| 夏普比率 | N/A |" in md
    assert "| 年化收益率 | 0" not in md


# ================================================================ 2. HTML
def test_html_report_escapes_dynamic_text_and_sections(sample, portfolio_sample):
    result, summary = sample["result"], sample["summary"]
    evil_title = '<script>alert("x")</script> & "title"'
    html_text = render_backtest_report_html(
        result, summary, title=evil_title,
        generated_at='<img src=x onerror=1>')
    assert html_text.startswith("<!DOCTYPE html>")
    assert "<script>" not in html_text
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &quot;title&quot;" in html_text
    assert "&lt;img src=x onerror=1&gt;" in html_text
    assert "research_only: True" in html_text
    assert "is_formal_advice: False" in html_text
    assert "ready_for_backtest" in html_text
    assert "关闭 (False)" in html_text
    assert "核心指标" in html_text and "订单与权益概况" in html_text
    assert "分基金拆解" not in html_text
    for word in FORBIDDEN:
        assert word not in html_text
    p_result, p_summary, p_bd = portfolio_sample
    html2 = render_backtest_report_html(
        p_result, p_summary, title="组合报告", breakdown=p_bd)
    assert "分基金拆解" in html2 and "000001" in html2 and "000002" in html2


# ================================================================ 3. CSV
def test_csv_exports_parse_and_match_values(sample, short_result, portfolio_sample):
    result, summary = sample["result"], sample["summary"]
    # summary CSV
    s_text = build_summary_csv(result, summary)
    rows = list(csv.DictReader(io.StringIO(s_text)))
    assert len(rows) == 1
    row = rows[0]
    expected = format_summary_dict(summary)
    for key in expected:
        assert key in row
    assert float(row["final_equity"]) == pytest.approx(summary.final_equity)
    assert float(row["total_fees_paid"]) == pytest.approx(summary.total_fees_paid)
    assert row["research_only"] == "true"
    assert row["is_formal_advice"] == "false"
    assert row["ready_for_backtest"] == "false"
    assert row["gate_source"] == "static_closed"
    assert row["gate_version"] == "3B-9.23.v1"
    assert row["note"]
    # None in short summary -> empty, not 0
    _, s_short = short_result
    short_row = list(csv.DictReader(io.StringIO(
        build_summary_csv(short_result[0], s_short))))[0]
    assert short_row["annualized_return"] == ""
    assert short_row["sharpe_ratio"] == ""
    # equity CSV
    eq_rows = list(csv.DictReader(io.StringIO(build_equity_curve_csv(result))))
    assert len(eq_rows) == len(result.equity_curve)
    assert float(eq_rows[-1]["total_equity"]) == pytest.approx(
        result.equity_curve[-1].total_equity)
    assert eq_rows[0]["trade_date"] == DAYS[0]
    assert all(r["reconcile_ok"] == "true" for r in eq_rows)
    # confirmations CSV
    cf_rows = list(csv.DictReader(io.StringIO(
        build_confirmations_csv(result))))
    assert len(cf_rows) == len(result.confirmations) == 2
    assert {r["order_id"] for r in cf_rows} == {"buy-1", "redeem-1"}
    assert all(r["fund_code"] == "000001" for r in cf_rows)
    # dividends CSV
    dv_rows = list(csv.DictReader(io.StringIO(build_dividends_csv(result))))
    assert len(dv_rows) == 1
    assert float(dv_rows[0]["gross_cash"]) == pytest.approx(
        result.total_dividend_income)
    assert dv_rows[0]["mode"] == "cash"
    # rejected orders CSV（现金不足样本）
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100.0)
    rule = _rule("000001", purchase_rate=0.0, redeem_rate=0.0, discount=1.0)
    rej_result = FundBacktestEngine(
        cfg, {"000001": rule}, DAYS, _navs()).run([
            OrderRequest(order_id="too-big", fund_code="000001",
                         side="purchase", trade_date=DAYS[0],
                         amount=1000.0)])
    rj_rows = list(csv.DictReader(io.StringIO(
        build_rejected_orders_csv(rej_result))))
    assert len(rj_rows) == 1
    assert rj_rows[0]["order_id"] == "too-big"
    assert "可用现金不足" in rj_rows[0]["reason"]
    # breakdown CSV
    _, _, p_bd = portfolio_sample
    bd_rows = list(csv.DictReader(io.StringIO(build_breakdown_csv(p_bd))))
    assert [r["fund_code"] for r in bd_rows] == ["000001", "000002"]
    assert float(bd_rows[0]["purchase_gross"]) == pytest.approx(5000.0)
    assert float(bd_rows[1]["purchase_gross"]) == pytest.approx(3000.0)

# ================================================================ 4. 文件导出
def test_export_files_and_refuse_overwrite(tmp_path, portfolio_sample):
    result, summary, bd = portfolio_sample
    out = tmp_path / "report_out"
    targets = export_backtest_report(
        result, summary, out, formats=("md", "html", "csv"),
        prefix="portfolio_report", title="组合导出测试", breakdown=bd,
        generated_at="2026-12-22T10:00:00+08:00")
    expected_keys = {"markdown", "html", "summary_csv", "equity_curve_csv",
                     "confirmations_csv", "dividends_csv",
                     "rejected_orders_csv", "breakdown_csv"}
    assert set(targets) == expected_keys
    for key, path in targets.items():
        assert path.is_file() and path.stat().st_size > 0, key
        assert path.parent == out
    assert targets["markdown"].name == "portfolio_report.md"
    assert targets["html"].name == "portfolio_report.html"
    assert targets["summary_csv"].name == "portfolio_report_summary.csv"
    assert targets["breakdown_csv"].name == "portfolio_report_breakdown.csv"
    md_text = targets["markdown"].read_text(encoding="utf-8")
    assert md_text.startswith("# 组合导出测试")
    assert "分基金拆解" in md_text
    assert "research_only: True" in md_text
    html_text = targets["html"].read_text(encoding="utf-8")
    assert html_text.startswith("<!DOCTYPE html>")
    assert "组合导出测试" in html_text
    before = {k: p.read_bytes() for k, p in targets.items()}
    with pytest.raises(FileExistsError):
        export_backtest_report(result, summary, out, formats=("md",),
                               prefix="portfolio_report", breakdown=bd)
    assert {k: p.read_bytes() for k, p in targets.items()} == before

    # 仅 CSV 且无 breakdown 时不产生 breakdown_csv
    out2 = tmp_path / "csv_only"
    targets2 = export_backtest_report(result, summary, out2, formats=("csv",),
                                      prefix="r", title="t")
    assert "breakdown_csv" not in targets2
    assert set(targets2) == {"summary_csv", "equity_curve_csv",
                             "confirmations_csv", "dividends_csv",
                             "rejected_orders_csv"}


def test_export_invalid_arguments_fail_closed(tmp_path, sample, portfolio_sample):
    result, summary = sample["result"], sample["summary"]
    _, _, bd = portfolio_sample
    out = tmp_path / "out"
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, out, formats=("pdf",))
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, out, formats=())
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, out, prefix="../evil")
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, out, prefix="a/b")
    file_out = tmp_path / "not_a_dir"
    file_out.write_text("x", encoding="utf-8")
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, file_out)
    with pytest.raises(FundRuleError):
        render_backtest_report_markdown(result, summary,
                                        gate_state={"ready_for_backtest": False})
    with pytest.raises(FundBacktestError):
        export_backtest_report(result, summary, out, formats=("md",),
                               breakdown={"by_fund": {"000001": {}}})
    with pytest.raises(FundBacktestError):
        build_breakdown_csv({"by_fund": {}})
    with pytest.raises(FundRuleError):
        build_breakdown_csv("bad-breakdown")
    with pytest.raises(FundRuleError):
        render_backtest_report_markdown(result, summary, title="   ")
    with pytest.raises(FundRuleError):
        export_backtest_report(result, summary, "   ")
    # breakdown 缺字段不得填 0，必须 fail-closed
    bad_bd = {"by_fund": {"000001": {
        "research_only": True, "is_formal_advice": False,
        "purchase_count": 1,
    }}, "research_only": True, "is_formal_advice": False}
    with pytest.raises(FundBacktestError):
        build_breakdown_csv(bad_bd)
    with pytest.raises(FundBacktestError):
        render_backtest_report_markdown(result, summary, breakdown=bad_bd)


# ================================================================ 5. 输入校验
def test_validation_fail_closed_on_tampered_inputs(sample):
    result, summary = sample["result"], sample["summary"]
    validate_report_inputs(result, summary)
    bad_summaries = [
        replace(summary, final_equity=summary.final_equity + 1.0),
        replace(summary, total_fees_paid=summary.total_fees_paid + 1.0),
        replace(summary, research_only=False),
        replace(summary, is_formal_advice=True),
        replace(summary, all_reconcile_ok=False),
        replace(summary, start_date="2024-01-02"),
    ]
    for bad in bad_summaries:
        with pytest.raises(FundBacktestError):
            validate_report_inputs(result, bad)
        with pytest.raises(FundBacktestError):
            render_backtest_report_markdown(result, bad)
    bad_results = [
        replace(result, final_reconcile={"ok": False}),
        replace(result, final_equity=result.final_equity + 1.0),
        replace(result, total_fees_paid=result.total_fees_paid + 1.0),
        replace(result, equity_curve=(replace(result.equity_curve[0],
                                              reconcile_ok=False),
                                      ) + result.equity_curve[1:]),
        replace(result, equity_curve=result.equity_curve[:-1]
                + (replace(result.equity_curve[-1],
                           total_equity=result.equity_curve[-1].total_equity + 1.0),)),
    ]
    for bad in bad_results:
        with pytest.raises(FundBacktestError):
            validate_report_inputs(bad, summary)
    with pytest.raises(FundBacktestError):
        validate_report_inputs(result, replace(summary, purchase_count=99))
    with pytest.raises(FundBacktestError):
        validate_report_inputs(result, replace(summary, trading_days_count=99))
    with pytest.raises(FundBacktestError):
        validate_report_inputs(result, replace(summary, total_return=0.99))
    with pytest.raises(FundRuleError):
        render_backtest_report_markdown("not-a-result", summary)
    with pytest.raises(FundRuleError):
        render_backtest_report_html(result, "not-a-summary")
    with pytest.raises(FundRuleError):
        build_summary_csv(result, summary, gate_state="bad")


def test_tampered_breakdown_fail_closed(portfolio_sample):
    result, summary, bd = portfolio_sample
    render_backtest_report_markdown(result, summary, breakdown=bd)
    bad_flags = dict(bd, research_only=False)
    with pytest.raises(FundBacktestError):
        render_backtest_report_html(result, summary, breakdown=bad_flags)
    # 明细费用被篡改：与 result.total_fees_paid 不一致
    row = dict(bd["by_fund"]["000001"])
    row["purchase_fees"] = row["purchase_fees"] + 1.0
    bad_fee = dict(bd, by_fund={"000001": row, "000002": bd["by_fund"]["000002"]})
    with pytest.raises(FundBacktestError):
        export_backtest_report(result, summary, ".", formats=("md",),
                               breakdown=bad_fee)
    with pytest.raises(FundBacktestError):
        build_breakdown_csv(bad_fee)
    # totals 被篡改
    bad_totals = dict(bd, totals=dict(bd["totals"], total_fees=123.456))
    with pytest.raises(FundBacktestError):
        build_breakdown_csv(bad_totals)
    # 缺少研究标识的明细
    row2 = dict(bd["by_fund"]["000001"], research_only=False)
    bad_row_flag = dict(bd, by_fund={"000001": row2, "000002": bd["by_fund"]["000002"]})
    with pytest.raises(FundBacktestError):
        render_backtest_report_markdown(result, summary, breakdown=bad_row_flag)


def test_all_rendered_outputs_have_no_forbidden_words(sample, portfolio_sample):
    result, summary = sample["result"], sample["summary"]
    p_result, p_summary, p_bd = portfolio_sample
    texts = [
        render_backtest_report_markdown(result, summary),
        render_backtest_report_html(result, summary),
        render_backtest_report_markdown(p_result, p_summary, breakdown=p_bd),
        render_backtest_report_html(p_result, p_summary, breakdown=p_bd),
        build_summary_csv(result, summary),
        build_equity_curve_csv(result),
        build_confirmations_csv(result),
        build_dividends_csv(result),
        build_rejected_orders_csv(result),
        build_breakdown_csv(p_bd),
    ]
    for text in texts:
        for word in FORBIDDEN:
            assert word not in text, word


# ================================================================ 6. 页面集成静态检查
def test_pages_expose_report_export_downloads():
    for page in (PAGE6, PAGE8):
        py_compile.compile(str(page), doraise=True)
        text = page.read_text(encoding="utf-8")
        for needed in ("render_backtest_report_markdown",
                       "render_backtest_report_html", "build_summary_csv",
                       "build_equity_curve_csv", "build_confirmations_csv",
                       "build_dividends_csv", "build_rejected_orders_csv",
                       "报告导出"):
            assert needed in text, (page.name, needed)
        for word in FORBIDDEN:
            assert word not in text, (page.name, word)
    assert "build_breakdown_csv" in PAGE8.read_text(encoding="utf-8")
    assert "research_only=True" in PAGE6.read_text(encoding="utf-8")
    assert "research_only=True" in PAGE8.read_text(encoding="utf-8")