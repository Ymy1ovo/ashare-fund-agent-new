"""阶段 3B-15：场外基金回测结果只读导出报告（Markdown / HTML / CSV）。

只读取内存中的 FundBacktestResult / FundPerformanceSummary（不触碰数据库），
生成带研究沙盒标识与门禁状态的可读报告；对账/标识/终值不一致一律 fail-closed。
"""
from __future__ import annotations

import csv
import html
import io
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from app import gates as gate_module
from app.fund_backtest.engine import FundBacktestResult
from app.fund_backtest.metrics import FundPerformanceSummary, format_summary_dict
from app.fund_backtest.models import FundBacktestError, FundRuleError

REPORT_NOTE = (
    "研究沙盒报告：仅用于历史数据回测研究，不构成任何投资建议；"
    "账本对账通过只代表账目自洽。"
)
DEFAULT_TITLE = "场外基金回测报告（研究沙盒）"
_LIMITATIONS = (
    "本报告为研究沙盒输出，不构成任何正式投资建议或申赎指令。",
    "账本对账通过只代表账目自洽，不代表可实盘交易或正式回测结论。",
    "所有缺失/不可算数值显示 N/A，不填 0。",
)


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f * 100:.4f}%"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f:.6f}"


def _fmt_int(value: Any) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        return "N/A"
    return str(value)


def _fmt_text(value: Any) -> str:
    if value is None or value == "":
        return "N/A"
    return str(value)


def _fmt_bool(value: Any) -> str:
    if value is True:
        return "True"
    if value is False:
        return "False"
    return "N/A"


def _gate_word(value: Any) -> str:
    if value is True:
        return "开启 (True)"
    if value is False:
        return "关闭 (False)"
    return "未知 (unknown)"


def _normalize_gate_state(gate_state: Mapping[str, Any] | None) -> dict[str, Any]:
    if gate_state is None:
        return gate_module.report_gate_dict()
    if not isinstance(gate_state, Mapping):
        raise FundRuleError("gate_state 必须是 Mapping 或 None")
    missing = [k for k in gate_module.GATE_KEYS
               if not isinstance(gate_state.get(k), bool)]
    if missing:
        raise FundRuleError(f"gate_state 缺少布尔门禁键: {missing}")
    out: dict[str, Any] = {k: bool(gate_state[k]) for k in gate_module.GATE_KEYS}
    out["status"] = gate_state.get("status", "ok")
    out["source"] = gate_state.get("source", "provided")
    out["gate_version"] = gate_state.get("gate_version", gate_module.GATE_VERSION)
    return out


def _require_finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FundBacktestError(f"{label} 非数值: {value!r}")
    f = float(value)
    if not math.isfinite(f):
        raise FundBacktestError(f"{label} 非有限数值: {value!r}")
    return f


def _normalize_title(title: Any) -> str:
    if not isinstance(title, str) or not title.strip():
        raise FundRuleError(f"title 必须是非空字符串: {title!r}")
    return " ".join(title.splitlines()).strip()


def _validate_result_only(result: FundBacktestResult) -> None:
    if not isinstance(result, FundBacktestResult):
        raise FundRuleError(f"result 必须是 FundBacktestResult: {result!r}")
    curve = tuple(result.equity_curve or ())
    if not curve:
        raise FundBacktestError("equity_curve 为空，拒绝导出报告（fail-closed）")
    for point in curve:
        if getattr(point, "reconcile_ok", None) is not True:
            raise FundBacktestError(
                f"{point.trade_date} 历史对账字段非 True，拒绝导出报告（fail-closed）")
        _require_finite(point.total_equity, f"{point.trade_date} total_equity")
        _require_finite(point.total_fees_paid, f"{point.trade_date} total_fees_paid")
    if not isinstance(result.final_reconcile, Mapping) \
            or result.final_reconcile.get("ok") is not True:
        raise FundBacktestError("最终对账未通过，拒绝导出报告（fail-closed）")
    final_equity = _require_finite(result.final_equity, "result.final_equity")
    if abs(final_equity - float(curve[-1].total_equity)) > 1e-6:
        raise FundBacktestError(
            f"result.final_equity {final_equity} 与权益曲线末日 "
            f"{curve[-1].total_equity} 不一致（fail-closed）")
    total_fees = _require_finite(result.total_fees_paid, "result.total_fees_paid")
    if abs(total_fees - float(curve[-1].total_fees_paid)) > 1e-6:
        raise FundBacktestError(
            f"result.total_fees_paid {total_fees} 与权益曲线末日 "
            f"{curve[-1].total_fees_paid} 不一致（fail-closed）")
    _require_finite(result.total_dividend_income, "result.total_dividend_income")
    _require_finite(result.total_return, "result.total_return")


def validate_report_inputs(result: FundBacktestResult,
                           summary: FundPerformanceSummary) -> None:
    """校验结果与汇总一致性；任何不一致/非研究标识均 fail-closed。"""
    _validate_result_only(result)
    if not isinstance(summary, FundPerformanceSummary):
        raise FundRuleError(f"summary 必须是 FundPerformanceSummary: {summary!r}")
    if summary.research_only is not True or summary.is_formal_advice is not False:
        raise FundBacktestError("汇总研究沙盒标识非法（research_only/is_formal_advice）")
    if summary.all_reconcile_ok is not True:
        raise FundBacktestError("汇总对账字段非 True，拒绝导出报告（fail-closed）")
    curve = tuple(result.equity_curve or ())
    if summary.start_date != curve[0].trade_date \
            or summary.end_date != curve[-1].trade_date:
        raise FundBacktestError("汇总起止日期与权益曲线不一致（fail-closed）")
    for label, value in (
            ("summary.final_equity", summary.final_equity),
            ("summary.total_fees_paid", summary.total_fees_paid),
            ("summary.purchase_fees_paid", summary.purchase_fees_paid),
            ("summary.redeem_fees_paid", summary.redeem_fees_paid),
            ("summary.total_return", summary.total_return),
            ("summary.initial_cash", summary.initial_cash),
            ("summary.total_dividend_income", summary.total_dividend_income),
            ("summary.dividend_cash_income", summary.dividend_cash_income),
            ("summary.dividend_reinvest_income",
             summary.dividend_reinvest_income)):
        _require_finite(value, label)
    if abs(float(summary.final_equity) - float(result.final_equity)) > 1e-6:
        raise FundBacktestError(
            f"汇总终值 {summary.final_equity} 与 result.final_equity "
            f"{result.final_equity} 不一致（fail-closed）")
    if abs(float(summary.total_fees_paid) - float(result.total_fees_paid)) > 1e-6:
        raise FundBacktestError(
            f"汇总总费用 {summary.total_fees_paid} 与 result.total_fees_paid "
            f"{result.total_fees_paid} 不一致（fail-closed）")
    if abs(float(summary.initial_cash) - float(result.config.initial_cash)) > 1e-6:
        raise FundBacktestError("汇总初始资金与 result.config.initial_cash 不一致（fail-closed）")
    if abs(float(summary.total_return) - float(result.total_return)) > 1e-6:
        raise FundBacktestError("汇总总收益率与 result.total_return 不一致（fail-closed）")
    if abs(float(summary.purchase_fees_paid) + float(summary.redeem_fees_paid)
           - float(summary.total_fees_paid)) > 1e-6:
        raise FundBacktestError("汇总申购+赎回费用与总费用不一致（fail-closed）")
    if abs(float(summary.total_dividend_income)
           - float(result.total_dividend_income)) > 1e-6:
        raise FundBacktestError("汇总分红收入与 result.total_dividend_income 不一致（fail-closed）")
    if abs(float(summary.dividend_cash_income)
           + float(summary.dividend_reinvest_income)
           - float(summary.total_dividend_income)) > 1e-6:
        raise FundBacktestError("汇总现金+再投分红与总分红不一致（fail-closed）")
    confs = tuple(result.confirmations or ())
    expected_counts = {
        "trading_days_count": len(curve),
        "purchase_count": sum(1 for c in confs if getattr(c, "side", None) == "purchase"),
        "redeem_count": sum(1 for c in confs if getattr(c, "side", None) == "redeem"),
        "rejected_count": len(result.rejected_orders or ()),
        "pending_at_end_count": len(result.pending_orders_at_end or ()),
        "dividend_count": len(getattr(result, "dividend_receipts", ()) or ()),
    }
    for key, expected in expected_counts.items():
        actual = getattr(summary, key)
        if isinstance(actual, bool) or not isinstance(actual, int) or actual != expected:
            raise FundBacktestError(
                f"汇总字段 {key}={actual!r} 与回测结果 {expected} 不一致（fail-closed）")


_BREAKDOWN_INT_FIELDS = (
    "purchase_count", "redeem_count", "dividend_count", "rejected_count")
_BREAKDOWN_FLOAT_FIELDS = (
    "purchase_gross", "purchase_fees", "purchase_net",
    "redeem_gross", "redeem_fees", "redeem_net",
    "dividend_cash_income", "dividend_reinvest_income",
    "total_dividend_income")


def _validate_breakdown(breakdown: Mapping[str, Any] | None,
                        result: FundBacktestResult | None = None,
                        ) -> dict[str, Any] | None:
    if breakdown is None:
        return None
    if not isinstance(breakdown, Mapping) or "by_fund" not in breakdown \
            or not isinstance(breakdown.get("by_fund"), Mapping):
        raise FundRuleError("breakdown 必须是包含 by_fund 的 Mapping")
    if breakdown.get("research_only") is not True \
            or breakdown.get("is_formal_advice") is not False:
        raise FundBacktestError("breakdown 研究沙盒标识非法")
    by_fund = breakdown.get("by_fund")
    assert isinstance(by_fund, Mapping)
    if not by_fund:
        raise FundRuleError("breakdown.by_fund 不能为空")
    codes = breakdown.get("fund_codes")
    if codes is not None:
        if isinstance(codes, (str, bytes)) or not isinstance(codes, (list, tuple)) \
                or not codes:
            raise FundRuleError("breakdown.fund_codes 必须是非空序列")
        if any(not isinstance(c, str) or not c.strip() for c in codes) \
                or len(set(codes)) != len(codes):
            raise FundRuleError("breakdown.fund_codes 含非法或重复代码")
        if set(codes) != set(by_fund.keys()):
            raise FundRuleError("breakdown.fund_codes 与 by_fund 键不一致")
    int_sums = {f: 0 for f in _BREAKDOWN_INT_FIELDS}
    float_sums = {f: 0.0 for f in _BREAKDOWN_FLOAT_FIELDS}
    for code, rec in by_fund.items():
        if not isinstance(code, str) or not code.strip():
            raise FundRuleError(f"breakdown 基金代码非法: {code!r}")
        if not isinstance(rec, Mapping):
            raise FundBacktestError(f"breakdown 缺少基金拆解记录: {code!r}")
        if rec.get("research_only") is not True \
                or rec.get("is_formal_advice") is not False:
            raise FundBacktestError(f"breakdown 基金 {code} 研究沙盒标识非法")
        for field in _BREAKDOWN_INT_FIELDS:
            if field not in rec:
                raise FundBacktestError(f"breakdown {code} 缺字段 {field}（fail-closed）")
            val = rec[field]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise FundBacktestError(
                    f"breakdown {code} {field} 非非负整数: {val!r}")
            int_sums[field] += val
        for field in _BREAKDOWN_FLOAT_FIELDS:
            if field not in rec:
                raise FundBacktestError(f"breakdown {code} 缺字段 {field}（fail-closed）")
            val = _require_finite(rec[field], f"breakdown {code} {field}")
            if val < 0:
                raise FundBacktestError(
                    f"breakdown {code} {field} 为负: {val!r}")
            float_sums[field] += val
    computed: dict[str, Any] = {
        "purchase_fees": float_sums["purchase_fees"],
        "redeem_fees": float_sums["redeem_fees"],
        "total_fees": float_sums["purchase_fees"] + float_sums["redeem_fees"],
        "total_dividend_income": float_sums["total_dividend_income"],
        "rejected_count": int_sums["rejected_count"],
    }
    totals = breakdown.get("totals")
    if totals is not None:
        if not isinstance(totals, Mapping):
            raise FundRuleError("breakdown.totals 必须是 Mapping")
        for key, expected in computed.items():
            if key not in totals:
                raise FundBacktestError(f"breakdown.totals 缺字段 {key}（fail-closed）")
            if key == "rejected_count":
                val = totals[key]
                if isinstance(val, bool) or not isinstance(val, int) or val != expected:
                    raise FundBacktestError(
                        f"breakdown.totals.rejected_count {val!r} 与明细合计 "
                        f"{expected} 不一致（fail-closed）")
            else:
                val = _require_finite(totals[key], f"breakdown.totals.{key}")
                if abs(val - float(expected)) > 1e-6:
                    raise FundBacktestError(
                        f"breakdown.totals.{key} {val} 与明细合计 "
                        f"{expected} 不一致（fail-closed）")
    if result is not None:
        if abs(computed["total_fees"] - float(result.total_fees_paid)) > 1e-6:
            raise FundBacktestError(
                f"breakdown 费用合计 {computed['total_fees']:.6f} 与 "
                f"result.total_fees_paid {result.total_fees_paid:.6f} 不一致（fail-closed）")
        if abs(computed["total_dividend_income"]
               - float(result.total_dividend_income)) > 1e-6:
            raise FundBacktestError(
                f"breakdown 分红合计 {computed['total_dividend_income']:.6f} 与 "
                f"result.total_dividend_income {result.total_dividend_income:.6f} "
                "不一致（fail-closed）")
        if computed["rejected_count"] != len(result.rejected_orders or ()):
            raise FundBacktestError("breakdown 被拒订单合计与 result.rejected_orders 不一致（fail-closed）")
        confs = tuple(result.confirmations or ())
        expected_p = sum(1 for c in confs if getattr(c, "side", None) == "purchase")
        expected_r = sum(1 for c in confs if getattr(c, "side", None) == "redeem")
        if int_sums["purchase_count"] != expected_p \
                or int_sums["redeem_count"] != expected_r:
            raise FundBacktestError("breakdown 申赎笔数合计与 result.confirmations 不一致（fail-closed）")
        if int_sums["dividend_count"] != len(getattr(result, "dividend_receipts", ()) or ()):
            raise FundBacktestError("breakdown 分红笔数合计与 result.dividend_receipts 不一致（fail-closed）")
    return dict(breakdown)


def _summary_rows(summary: FundPerformanceSummary) -> list[tuple[str, str]]:
    return [
        ("开始日期", _fmt_text(summary.start_date)),
        ("结束日期", _fmt_text(summary.end_date)),
        ("交易日数", _fmt_int(summary.trading_days_count)),
        ("自然日数", _fmt_int(summary.calendar_days)),
        ("初始资金", _fmt_num(summary.initial_cash)),
        ("期末权益", _fmt_num(summary.final_equity)),
        ("总收益率", _fmt_pct(summary.total_return)),
        ("年化收益率", _fmt_pct(summary.annualized_return)),
        ("最大回撤", _fmt_pct(summary.max_drawdown)),
        ("最大回撤峰值日", _fmt_text(summary.max_drawdown_peak_date)),
        ("最大回撤谷值日", _fmt_text(summary.max_drawdown_trough_date)),
        ("年化波动率", _fmt_pct(summary.annualized_volatility)),
        ("夏普比率", _fmt_num(summary.sharpe_ratio)),
        ("总费用", _fmt_num(summary.total_fees_paid)),
        ("申购费用", _fmt_num(summary.purchase_fees_paid)),
        ("赎回费用", _fmt_num(summary.redeem_fees_paid)),
        ("费用拖累率", _fmt_pct(summary.fee_drag_ratio)),
        ("申购确认笔数", _fmt_int(summary.purchase_count)),
        ("赎回确认笔数", _fmt_int(summary.redeem_count)),
        ("被拒订单数", _fmt_int(summary.rejected_count)),
        ("期末在途订单数", _fmt_int(summary.pending_at_end_count)),
        ("逐日对账通过", "是" if summary.all_reconcile_ok is True else "否"),
        ("现金分红收入", _fmt_num(summary.dividend_cash_income)),
        ("红利再投收入", _fmt_num(summary.dividend_reinvest_income)),
        ("累计分红收入", _fmt_num(summary.total_dividend_income)),
        ("分红笔数", _fmt_int(summary.dividend_count)),
        ("research_only", _fmt_bool(summary.research_only)),
        ("is_formal_advice", _fmt_bool(summary.is_formal_advice)),
        ("说明", _fmt_text(summary.note)),
    ]


def _breakdown_headers() -> list[str]:
    return ["基金代码", "申购笔数", "申购金额", "申购费用", "申购净额",
            "赎回笔数", "赎回金额", "赎回费用", "赎回净额",
            "分红笔数", "现金分红", "红利再投", "被拒订单"]


def _breakdown_rows(breakdown: Mapping[str, Any]) -> list[list[str]]:
    by_fund = breakdown.get("by_fund") or {}
    codes = breakdown.get("fund_codes")
    if not isinstance(codes, (list, tuple)) or not codes:
        codes = list(by_fund.keys())
    rows: list[list[str]] = []
    for code in codes:
        r = by_fund.get(code) or {}
        rows.append([
            _fmt_text(code),
            _fmt_int(r.get("purchase_count")),
            _fmt_num(r.get("purchase_gross")),
            _fmt_num(r.get("purchase_fees")),
            _fmt_num(r.get("purchase_net")),
            _fmt_int(r.get("redeem_count")),
            _fmt_num(r.get("redeem_gross")),
            _fmt_num(r.get("redeem_fees")),
            _fmt_num(r.get("redeem_net")),
            _fmt_int(r.get("dividend_count")),
            _fmt_num(r.get("dividend_cash_income")),
            _fmt_num(r.get("dividend_reinvest_income")),
            _fmt_int(r.get("rejected_count")),
        ])
    return rows


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(_md_cell(h) for h in headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
    return "\n".join(lines)


def _html_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    out = ["<table><thead><tr>"]
    for h in headers:
        out.append(f"<th>{html.escape(str(h))}</th>")
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>")
        for c in row:
            out.append(f"<td>{html.escape(str(c))}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _order_overview_rows(result: FundBacktestResult) -> list[tuple[str, str]]:
    curve = tuple(result.equity_curve or ())
    first, last = curve[0], curve[-1]
    return [
        ("确认回执笔数", str(len(result.confirmations or ()))),
        ("被拒订单数", str(len(result.rejected_orders or ()))),
        ("期末在途订单数", str(len(result.pending_orders_at_end or ()))),
        ("权益曲线点数", str(len(curve))),
        ("权益曲线首日", _fmt_text(first.trade_date)),
        ("权益曲线末日", _fmt_text(last.trade_date)),
        ("首日期末权益", _fmt_num(first.total_equity)),
        ("末日期末权益", _fmt_num(last.total_equity)),
        ("最终对账状态", "通过" if result.final_reconcile.get("ok") is True else "未通过"),
    ]

def render_backtest_report_markdown(
    result: FundBacktestResult,
    summary: FundPerformanceSummary,
    *,
    title: str = DEFAULT_TITLE,
    breakdown: Mapping[str, Any] | None = None,
    generated_at: str | None = None,
    gate_state: Mapping[str, Any] | None = None,
) -> str:
    """生成 Markdown 研究沙盒报告（纯字符串，不写文件/数据库）。"""
    validate_report_inputs(result, summary)
    title_text = _normalize_title(title)
    bd = _validate_breakdown(breakdown, result)
    gates = _normalize_gate_state(gate_state)
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    lines: list[str] = [
        f"# {title_text}",
        "",
        f"> {REPORT_NOTE}",
        "",
        f"- research_only: {_fmt_bool(summary.research_only)}",
        f"- is_formal_advice: {_fmt_bool(summary.is_formal_advice)}",
        f"- generated_at: {ts}",
        "",
        "## 门禁状态",
        "",
        _md_table(["门禁", "状态"],
                  [(k, _gate_word(gates.get(k))) for k in gate_module.GATE_KEYS]),
        "",
        f"- gate_source: {_fmt_text(gates.get('source'))}",
        f"- gate_version: {_fmt_text(gates.get('gate_version'))}",
        "",
        "## 核心指标",
        "",
        _md_table(["指标", "值"], _summary_rows(summary)),
        "",
        "## 订单与权益概况",
        "",
        _md_table(["项目", "值"], _order_overview_rows(result)),
        "",
    ]
    if bd is not None:
        lines.extend([
            "## 分基金拆解",
            "",
            _md_table(_breakdown_headers(), _breakdown_rows(bd)),
            "",
        ])
    lines.extend(["## 限制", ""])
    lines.extend(f"- {item}" for item in _LIMITATIONS)
    lines.append("")
    return "\n".join(lines)


def render_backtest_report_html(
    result: FundBacktestResult,
    summary: FundPerformanceSummary,
    *,
    title: str = DEFAULT_TITLE,
    breakdown: Mapping[str, Any] | None = None,
    generated_at: str | None = None,
    gate_state: Mapping[str, Any] | None = None,
) -> str:
    """生成 HTML 研究沙盒报告（所有动态文本 HTML 转义）。"""
    validate_report_inputs(result, summary)
    title_text = _normalize_title(title)
    bd = _validate_breakdown(breakdown, result)
    gates = _normalize_gate_state(gate_state)
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    parts: list[str] = [
        "<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
        f"<title>{html.escape(title_text)}</title>",
        "<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;margin:24px;"
        "color:#222}table{border-collapse:collapse;margin:12px 0;width:100%}"
        "th,td{border:1px solid #ccc;padding:6px 10px;text-align:left}"
        "th{background:#f3f5f7}.notice{background:#fff7e6;border:1px solid #f0c36d;"
        "padding:10px}.flag{color:#8a4b00;font-weight:600}</style></head><body>",
        f"<h1>{html.escape(title_text)}</h1>",
        f"<p class=\"notice\">{html.escape(REPORT_NOTE)}</p>",
        "<ul>",
        f"<li class=\"flag\">research_only: {html.escape(_fmt_bool(summary.research_only))}</li>",
        f"<li class=\"flag\">is_formal_advice: {html.escape(_fmt_bool(summary.is_formal_advice))}</li>",
        f"<li>generated_at: {html.escape(str(ts))}</li>",
        "</ul>",
        "<h2>门禁状态</h2>",
        _html_table(["门禁", "状态"],
                    [(k, _gate_word(gates.get(k))) for k in gate_module.GATE_KEYS]),
        f"<p>gate_source: {html.escape(_fmt_text(gates.get('source')))}；"
        f"gate_version: {html.escape(_fmt_text(gates.get('gate_version')))}</p>",
        "<h2>核心指标</h2>",
        _html_table(["指标", "值"], _summary_rows(summary)),
        "<h2>订单与权益概况</h2>",
        _html_table(["项目", "值"], _order_overview_rows(result)),
    ]
    if bd is not None:
        parts.append("<h2>分基金拆解</h2>")
        parts.append(_html_table(_breakdown_headers(), _breakdown_rows(bd)))
    parts.append("<h2>限制</h2><ul>")
    for item in _LIMITATIONS:
        parts.append(f"<li>{html.escape(item)}</li>")
    parts.append("</ul>")
    parts.append(f"<footer>generated_at: {html.escape(str(ts))}</footer>")
    parts.append("</body></html>")
    return "\n".join(parts)


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        f = float(value)
        if not math.isfinite(f):
            raise FundBacktestError(f"CSV 导出遇到非有限数值: {value!r}")
        return str(value)
    return str(value)


def _write_csv(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow([_csv_value(v) for v in row])
    return buf.getvalue()


def build_summary_csv(result: FundBacktestResult,
                      summary: FundPerformanceSummary, *,
                      gate_state: Mapping[str, Any] | None = None) -> str:
    """导出汇总指标 CSV（单行机器可读，含研究标识与门禁列）。"""
    validate_report_inputs(result, summary)
    gates = _normalize_gate_state(gate_state)
    payload = format_summary_dict(summary)
    fieldnames = list(payload.keys()) + list(gate_module.GATE_KEYS) \
        + ["gate_status", "gate_source", "gate_version"]
    row: dict[str, Any] = dict(payload)
    for key in gate_module.GATE_KEYS:
        row[key] = gates.get(key)
    row["gate_status"] = gates.get("status")
    row["gate_source"] = gates.get("source")
    row["gate_version"] = gates.get("gate_version")
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerow({k: _csv_value(row.get(k)) for k in fieldnames})
    return buf.getvalue()


def build_equity_curve_csv(result: FundBacktestResult) -> str:
    _validate_result_only(result)
    headers = ["trade_date", "available_cash", "pending_purchase_cash",
               "pending_redeem_cash", "holdings_market_value", "total_equity",
               "total_fees_paid", "realized_pnl", "unrealized_pnl", "reconcile_ok"]
    rows = []
    for p in result.equity_curve:
        for label, value in (
                ("available_cash", p.available_cash),
                ("pending_purchase_cash", p.pending_purchase_cash),
                ("pending_redeem_cash", p.pending_redeem_cash),
                ("holdings_market_value", p.holdings_market_value),
                ("total_equity", p.total_equity),
                ("total_fees_paid", p.total_fees_paid),
                ("realized_pnl", p.realized_pnl),
                ("unrealized_pnl", p.unrealized_pnl)):
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not math.isfinite(float(value)):
                raise FundBacktestError(
                    f"{p.trade_date} {label} 非有限数值: {value!r}")
        rows.append([
            p.trade_date, p.available_cash, p.pending_purchase_cash,
            p.pending_redeem_cash, p.holdings_market_value, p.total_equity,
            p.total_fees_paid, p.realized_pnl, p.unrealized_pnl,
            p.reconcile_ok,
        ])
    return _write_csv(headers, rows)


def build_confirmations_csv(result: FundBacktestResult) -> str:
    _validate_result_only(result)
    headers = ["order_id", "fund_code", "side", "trade_date", "confirm_date",
               "settle_date", "nav_used", "gross_amount", "fee_rate",
               "discount", "effective_rate", "fee_amount", "net_amount",
               "shares", "cash_delta", "lot_holding_days"]
    rows = []
    for conf in result.confirmations or ():
        fee = conf.fee
        for label, value in (("nav_used", conf.nav_used),
                             ("gross_amount", fee.gross_amount),
                             ("fee_amount", fee.fee_amount),
                             ("net_amount", fee.net_amount),
                             ("shares", conf.shares),
                             ("cash_delta", conf.cash_delta)):
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not math.isfinite(float(value)):
                raise FundBacktestError(
                    f"{conf.order_id} {label} 非有限数值: {value!r}")
        holding_days = ";".join(
            str(item.get("holding_days")) for item in conf.lot_consumptions)
        rows.append([
            conf.order_id, conf.fund_code, conf.side, conf.trade_date,
            conf.confirm_date, conf.settle_date, conf.nav_used,
            fee.gross_amount, fee.fee_rate, fee.discount, fee.effective_rate,
            fee.fee_amount, fee.net_amount, conf.shares, conf.cash_delta,
            holding_days,
        ])
    return _write_csv(headers, rows)


def build_dividends_csv(result: FundBacktestResult) -> str:
    _validate_result_only(result)
    headers = ["event_id", "fund_code", "ex_date", "pay_date", "mode",
               "eligible_shares", "cash_per_share", "gross_cash",
               "reinvest_nav", "new_shares", "lot_id"]
    rows = []
    for receipt in getattr(result, "dividend_receipts", ()) or ():
        for label, value in (("eligible_shares", receipt.eligible_shares),
                             ("cash_per_share", receipt.cash_per_share),
                             ("gross_cash", receipt.gross_cash),
                             ("new_shares", receipt.new_shares)):
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not math.isfinite(float(value)):
                raise FundBacktestError(
                    f"{receipt.event_id} {label} 非有限数值: {value!r}")
        if receipt.reinvest_nav is not None and (
                isinstance(receipt.reinvest_nav, bool)
                or not isinstance(receipt.reinvest_nav, (int, float))
                or not math.isfinite(float(receipt.reinvest_nav))):
            raise FundBacktestError(
                f"{receipt.event_id} reinvest_nav 非有限数值: {receipt.reinvest_nav!r}")
        rows.append([
            receipt.event_id, receipt.fund_code, receipt.ex_date,
            receipt.pay_date, receipt.mode, receipt.eligible_shares,
            receipt.cash_per_share, receipt.gross_cash, receipt.reinvest_nav,
            receipt.new_shares, receipt.lot_id,
        ])
    return _write_csv(headers, rows)


def build_rejected_orders_csv(result: FundBacktestResult) -> str:
    _validate_result_only(result)
    headers = ["order_id", "fund_code", "side", "trade_date", "reason", "error_type"]
    rows = []
    for item in result.rejected_orders or ():
        if not isinstance(item, Mapping):
            raise FundBacktestError(f"被拒订单不是 Mapping: {item!r}")
        rows.append([
            item.get("order_id"), item.get("fund_code"), item.get("side"),
            item.get("trade_date"), item.get("reason"), item.get("error_type"),
        ])
    return _write_csv(headers, rows)


def build_breakdown_csv(breakdown: Mapping[str, Any]) -> str:
    """导出多基金组合分基金拆解 CSV。"""
    bd = _validate_breakdown(breakdown)
    assert bd is not None
    headers = ["fund_code", "purchase_count", "purchase_gross", "purchase_fees",
               "purchase_net", "redeem_count", "redeem_gross", "redeem_fees",
               "redeem_net", "dividend_count", "dividend_cash_income",
               "dividend_reinvest_income", "total_dividend_income",
               "rejected_count"]
    by_fund = bd.get("by_fund") or {}
    codes = bd.get("fund_codes")
    if not isinstance(codes, (list, tuple)) or not codes:
        codes = list(by_fund.keys())
    rows = []
    for code in codes:
        r = by_fund.get(code)
        if not isinstance(r, Mapping):
            raise FundBacktestError(f"breakdown 缺少基金拆解记录: {code!r}")
        rows.append([
            code, r["purchase_count"], r["purchase_gross"],
            r["purchase_fees"], r["purchase_net"],
            r["redeem_count"], r["redeem_gross"],
            r["redeem_fees"], r["redeem_net"],
            r["dividend_count"], r["dividend_cash_income"],
            r["dividend_reinvest_income"],
            r["total_dividend_income"], r["rejected_count"],
        ])
    return _write_csv(headers, rows)


def export_backtest_report(
    result: FundBacktestResult,
    summary: FundPerformanceSummary,
    out_dir: Path | str,
    *,
    formats: Sequence[str] = ("md", "html", "csv"),
    prefix: str = "fund_backtest_report",
    title: str = DEFAULT_TITLE,
    breakdown: Mapping[str, Any] | None = None,
    generated_at: str | None = None,
    gate_state: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    """把报告写入指定目录（只写报告文件，不触碰数据库；不覆盖既有文件）。"""
    validate_report_inputs(result, summary)
    title_text = _normalize_title(title)
    bd = _validate_breakdown(breakdown, result)
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise FundRuleError(f"out_dir 非法: {out_dir!r}")
    if not isinstance(prefix, str) or not prefix.strip() \
            or "/" in prefix or "\\" in prefix or ".." in prefix:
        raise FundRuleError(f"prefix 非法: {prefix!r}")
    if isinstance(formats, (str, bytes)) or not isinstance(formats, (list, tuple, set)):
        raise FundRuleError("formats 必须是格式名称序列")
    norm_formats: list[str] = []
    for fmt in formats:
        key = str(fmt).lower()
        if key == "markdown":
            key = "md"
        if key not in ("md", "html", "csv"):
            raise FundRuleError(f"不支持的报告格式: {fmt!r}")
        if key not in norm_formats:
            norm_formats.append(key)
    if not norm_formats:
        raise FundRuleError("formats 不能为空")
    texts: dict[str, str] = {}
    suffixes: dict[str, str] = {}
    if "md" in norm_formats:
        texts["markdown"] = render_backtest_report_markdown(
            result, summary, title=title_text, breakdown=bd,
            generated_at=generated_at, gate_state=gate_state)
        suffixes["markdown"] = ".md"
    if "html" in norm_formats:
        texts["html"] = render_backtest_report_html(
            result, summary, title=title_text, breakdown=bd,
            generated_at=generated_at, gate_state=gate_state)
        suffixes["html"] = ".html"
    if "csv" in norm_formats:
        texts["summary_csv"] = build_summary_csv(result, summary,
                                                 gate_state=gate_state)
        texts["equity_curve_csv"] = build_equity_curve_csv(result)
        texts["confirmations_csv"] = build_confirmations_csv(result)
        texts["dividends_csv"] = build_dividends_csv(result)
        texts["rejected_orders_csv"] = build_rejected_orders_csv(result)
        suffixes.update({
            "summary_csv": "_summary.csv",
            "equity_curve_csv": "_equity_curve.csv",
            "confirmations_csv": "_confirmations.csv",
            "dividends_csv": "_dividends.csv",
            "rejected_orders_csv": "_rejected_orders.csv",
        })
        if bd is not None:
            texts["breakdown_csv"] = build_breakdown_csv(bd)
            suffixes["breakdown_csv"] = "_breakdown.csv"
    out = Path(out_dir)
    if out.exists() and not out.is_dir():
        raise FundRuleError(f"out_dir 不是目录: {out}")
    targets = {key: out / f"{prefix}{suffixes[key]}" for key in texts}
    existing = [str(p) for p in targets.values() if p.exists()]
    if existing:
        raise FileExistsError(f"拒绝覆盖既有报告文件: {existing}")
    out.mkdir(parents=True, exist_ok=True)
    for key, path in targets.items():
        path.write_text(texts[key], encoding="utf-8")
    return targets