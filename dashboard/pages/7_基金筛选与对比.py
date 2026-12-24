"""阶段 3B-13：场外基金筛选、详情与多基金对比工作台（Streamlit 研究沙盒）。

只读访问 data/fund_agent.db（SQLite URI mode=ro）；不修改数据库、不生成
正式排名或申赎指令。所有输出显式带 research_only=True / is_formal_advice=False。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.fund_research_workbench import service as WB  # noqa: E402
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief, decision_to_json, render_decision_brief_markdown,
)
from app.fund_research_workbench.batch_decision import (  # noqa: E402
    batch_decision_to_json, build_batch_decision_summary,
    render_batch_decision_markdown,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision,
)
from app.gates import report_gate_dict  # noqa: E402

SANDBOX_NOTICE = WB.SANDBOX_NOTICE
NAV_METRIC_KEYS = (
    "ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_36m",
    "annualized_return", "max_drawdown", "volatility", "stability", "sharpe",
)
METRIC_LABELS = {
    "ret_1m": "近1月", "ret_3m": "近3月", "ret_6m": "近6月",
    "ret_12m": "近12月", "ret_36m": "近36月",
    "annualized_return": "年化收益", "max_drawdown": "最大回撤",
    "volatility": "年化波动率", "stability": "滚动90日正收益比例",
    "sharpe": "夏普比率（无风险利率缺失时不可算）",
}


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def format_pct(value: Any, digits: int = 2) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f * 100:.{digits}f}%"


def format_number(value: Any, digits: int = 2) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f:.{digits}f}"


def parse_optional_float(text: str | None) -> float | None:
    if text is None:
        return None
    s = str(text).strip()
    if not s:
        return None
    try:
        v = float(s)
    except ValueError as exc:
        raise ValueError(f"不是合法数字：{s!r}") from exc
    if not math.isfinite(v):
        raise ValueError(f"不能输入 NaN/Inf：{s!r}")
    return v


def parse_optional_int(text: str | None) -> int | None:
    if text is None or not str(text).strip():
        return None
    s = str(text).strip()
    try:
        v = int(s)
    except ValueError as exc:
        raise ValueError(f"必须是整数：{s!r}") from exc
    if v < 0:
        raise ValueError(f"不能为负数：{v}")
    return v


def parse_optional_pct(text: str | None) -> float | None:
    v = parse_optional_float(text)
    if v is not None and v < 0:
        raise ValueError("百分比不能为负数")
    return None if v is None else v / 100.0


def build_filter_config(
    *,
    product_classes: list[str] | None = None,
    type_groups: list[str] | None = None,
    investment_subtypes: list[str] | None = None,
    min_history_days_text: str | None = None,
    min_nav_rows_text: str | None = None,
    ret_12m_min_pct_text: str | None = None,
    ret_36m_min_pct_text: str | None = None,
    max_drawdown_max_pct_text: str | None = None,
    volatility_max_pct_text: str | None = None,
    stability_min_text: str | None = None,
    require_quality_ok: bool = False,
    require_peer_available: bool = False,
) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if product_classes:
        cfg["product_classes"] = [str(x) for x in product_classes]
    if type_groups:
        cfg["type_groups"] = [str(x) for x in type_groups]
    if investment_subtypes:
        cfg["investment_subtypes"] = [str(x) for x in investment_subtypes]
    hist = parse_optional_int(min_history_days_text)
    if hist is not None:
        cfg["min_history_days"] = hist
    rows = parse_optional_int(min_nav_rows_text)
    if rows is not None:
        cfg["min_nav_rows"] = rows
    ret_min: dict[str, float] = {}
    r12 = parse_optional_pct(ret_12m_min_pct_text)
    if r12 is not None:
        ret_min["ret_12m"] = r12
    r36 = parse_optional_pct(ret_36m_min_pct_text)
    if r36 is not None:
        ret_min["ret_36m"] = r36
    if ret_min:
        cfg["return_min"] = ret_min
    mdd = parse_optional_pct(max_drawdown_max_pct_text)
    if mdd is not None:
        cfg["max_drawdown_max"] = mdd
    vol = parse_optional_pct(volatility_max_pct_text)
    if vol is not None:
        cfg["volatility_max"] = vol
    stab = parse_optional_float(stability_min_text)
    if stab is not None:
        if not (0.0 <= stab <= 1.0):
            raise ValueError("滚动90日正收益比例必须在 0~1 之间")
        cfg["stability_min"] = stab
    if require_quality_ok:
        cfg["require_quality_ok"] = True
    if require_peer_available:
        cfg["require_peer_available"] = True
    return cfg


@st.cache_data(show_spinner=False)
def cached_snapshot(db_path: str, mtime_ns: int, size: int) -> dict[str, Any]:
    return WB.load_research_snapshot(db_path)


@st.cache_data(show_spinner=False)
def cached_comparison(db_path: str, mtime_ns: int, size: int,
                      codes: tuple[str, ...], start_date: str | None,
                      end_date: str | None) -> dict[str, Any]:
    return WB.build_comparison(db_path, list(codes), start_date=start_date,
                               end_date=end_date)


def db_identity(db_path: Path) -> tuple[int, int]:
    stat = db_path.stat()
    return int(stat.st_mtime_ns), int(stat.st_size)


def screening_table_df(items: list[dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for it in items:
        m = it.get("metrics") or {}
        score = it.get("score") or {}
        fee = it.get("fee") or {}
        rows.append({
            "基金代码": it.get("fund_code"),
            "基金名称": it.get("fund_name"),
            "代表份额": it.get("share_code"),
            "类型组": it.get("type_group"),
            "产品类别": it.get("product_class"),
            "投资子类型": it.get("investment_subtype"),
            "记录数": it.get("rows") if it.get("rows") is not None else "N/A",
            "起始日期": it.get("date_min") or "N/A",
            "截止日期": it.get("date_max") or "N/A",
            "近12月": format_pct((m.get("ret_12m") or {}).get("value")),
            "近36月": format_pct((m.get("ret_36m") or {}).get("value")),
            "年化收益": format_pct((m.get("annualized_return") or {}).get("value")),
            "最大回撤": format_pct((m.get("max_drawdown") or {}).get("value")),
            "年化波动": format_pct((m.get("volatility") or {}).get("value")),
            "稳定性(90日)": format_number((m.get("stability") or {}).get("value"), 3),
            "口径": "货币(万份/7日年化)" if it.get("is_money_fund") else "净值(acc_nav代理)",
            "研究评分": format_number(score.get("score"), 2),
            "评分状态": score.get("scoring_status") or "N/A",
            "筛选状态": it.get("screening_status") or "N/A",
            "费率完整": "是" if fee.get("has_complete_fees") else "否",
        })
    return pd.DataFrame(rows)

def _render_detail(detail: dict[str, Any]) -> None:
    status = detail.get("status")
    if status == "invalid_code":
        st.error(f"代码非法：{detail.get('reason')}")
        return
    if status == "not_found":
        st.warning(f"未找到：{detail.get('reason')}")
        return
    basic = detail.get("basic_info") or {}
    if basic:
        st.subheader(f"{basic.get('fund_code', '')} {basic.get('fund_name', '')}")
        cols = st.columns(4)
        cols[0].metric("基金代码", basic.get("fund_code") or "N/A")
        cols[1].metric("当前份额", basic.get("share_code") or "N/A")
        cols[2].metric("成立日期", basic.get("established_date") or "N/A")
        cols[3].metric("生命周期", basic.get("lifecycle_status") or "N/A")
        st.caption(
            f"基金公司：{basic.get('fund_company') or 'N/A'}；类型："
            f"{basic.get('fund_type_l1') or 'N/A'} / {basic.get('fund_type_l2') or 'N/A'}；"
            f"基准：{basic.get('benchmark') or 'N/A'}；跟踪指数：{basic.get('tracking_index') or 'N/A'}")
    if status in ("terminated", "excluded_product", "no_nav_data"):
        st.warning(f"状态：{status} —— {detail.get('reason')}")
        if status != "no_nav_data":
            return
    shares = detail.get("shares") or []
    if shares:
        with st.expander("份额列表", expanded=False):
            sdf = pd.DataFrame([{
                "份额代码": s.get("share_code"), "份额名称": s.get("share_name"),
                "主份额": "是" if s.get("is_primary") else "否",
                "数据状态": s.get("data_status"), "记录数": s.get("rows"),
                "起始": s.get("date_min"), "截止": s.get("date_max"),
                "代表份额": "是" if s.get("is_representative") else "否",
            } for s in shares])
            st.dataframe(sdf, use_container_width=True, hide_index=True)
    cls = detail.get("classification") or {}
    pg = cls.get("peer_group") or {}
    st.caption(
        f"产品分类：{cls.get('product_class')}；投资子类型：{cls.get('investment_subtype')}；"
        f"同类组：{pg.get('peer_key')}；分组依据：{pg.get('grouping_source')}；"
        f"verifiable_group={pg.get('verifiable_group')}")
    score = detail.get("score") or {}
    if score:
        st.markdown(
            f"**研究评分（基金本体，代表份额 {detail.get('score_share_code')}）**")
        sc_cols = st.columns(4)
        sc_cols[0].metric(
            "研究评分", "N/A" if score.get("score") is None else f"{score.get('score'):.2f}")
        sc_cols[1].metric(
            "最高可得", "N/A" if score.get("max_available_score") is None
            else f"{score.get('max_available_score'):.2f}")
        sc_cols[2].metric("覆盖率", format_pct(score.get("coverage_ratio"), 1))
        sc_cols[3].metric("评分状态", score.get("scoring_status") or "N/A")
        st.caption("研究评分不是正式排名、投资资格或未来预测；不代表支付宝实际费率或可购买状态。")
        dims = score.get("dimension_scores") or {}
        if dims:
            dim_rows = []
            for key, d in dims.items():
                dim_rows.append({
                    "维度": d.get("label") or key,
                    "权重": d.get("weight"),
                    "状态": d.get("status"),
                    "得分": "N/A" if d.get("score") is None else round(float(d.get("score")), 4),
                    "最高可得": d.get("max_score"),
                    "原因/限制": d.get("reason") or (d.get("basis") or {}).get("continuity_reason") or "",
                })
            st.dataframe(pd.DataFrame(dim_rows), use_container_width=True, hide_index=True)
    ms = detail.get("metrics_summary")
    if isinstance(ms, dict):
        st.markdown("**核心指标（描述性历史观察）**")
        if detail.get("is_money_fund"):
            mm = detail.get("money_metrics_summary") or {}
            rows = []
            for label, key in (
                    ("累计万份收益", "per_10k_yield"),
                    ("7日年化", "seven_day_annual"),
                    ("近1年累计万份收益", "cumulative_per_10k_近1年"),
                    ("近3年累计万份收益", "cumulative_per_10k_近3年")):
                node = mm.get(key) or {}
                rows.append({
                    "指标": label,
                    "数值/折算": json.dumps(node, ensure_ascii=False),
                    "口径": "货币基金独立口径（每万份收益/7日年化），非净值收益",
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            mcols = st.columns(5)
            for idx, key in enumerate(("ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_36m")):
                node = ms.get(key) or {}
                mcols[idx].metric(METRIC_LABELS[key], format_pct(node.get("value")),
                                  help=f"状态：{node.get('status')}")
            mcols2 = st.columns(5)
            for idx, key in enumerate((
                    "annualized_return", "max_drawdown", "volatility",
                    "stability", "sharpe")):
                node = ms.get(key) or {}
                text = (format_number(node.get("value"), 3)
                        if key in ("stability", "sharpe")
                        else format_pct(node.get("value")))
                if node.get("status") != "ok":
                    text = f"N/A（{node.get('status')}）"
                mcols2[idx].metric(METRIC_LABELS[key], text)
            st.caption(
                "收益/回撤/波动基于 acc_nav 描述性代理（非官方复权总回报）；"
                "不可算项显示 N/A 与状态，不填 0；unit_nav 不含分红，仅供走势对照。")
    quality = detail.get("quality")
    if isinstance(quality, dict):
        with st.expander("数据质量摘要", expanded=False):
            st.code(json.dumps(quality, ensure_ascii=False, indent=2), language="json")
    if detail.get("is_money_fund"):
        st.markdown("**货币基金收益走势（独立口径）**")
        money_pts = detail.get("money_series") or []
        if money_pts:
            mdf = pd.DataFrame(money_pts).rename(columns={
                "date": "日期", "per_10k_yield": "每万份收益（元/万份/日）",
                "seven_day_annual": "7日年化（%）（参考值）"})
            mdf["日期"] = pd.to_datetime(mdf["日期"])
            st.line_chart(mdf.set_index("日期"))
        else:
            st.info("无货币收益记录，不补造走势。")
    else:
        st.markdown("**净值走势**")
        nav = detail.get("nav_series") or []
        if nav:
            ndf = pd.DataFrame(nav).rename(columns={
                "date": "日期", "unit_nav": "单位净值（不含分红）",
                "acc_nav": "累计净值（描述性代理，非官方复权总回报）"})
            ndf["日期"] = pd.to_datetime(ndf["日期"])
            st.line_chart(ndf.set_index("日期"))
        else:
            st.info("无净值记录，不补造走势。")
    st.caption(detail.get("nav_series_note") or "")
    div = detail.get("dividend_history") or {}
    st.markdown("**分红历史**")
    if not div.get("table_available"):
        st.info(div.get("note") or "无分红表")
    else:
        drows = div.get("rows") or []
        if div.get("invalid_count"):
            st.warning(
                f"存在 {div['invalid_count']} 条无效分红记录（显式标出，不做清洗/补造）")
        if drows:
            ddf = pd.DataFrame([{
                "除息日": r.get("ex_date"), "登记日": r.get("record_date"),
                "派息日": r.get("pay_date"),
                "每份分红（元）": r.get("cash_per_share"),
                "原始文本": r.get("per_10_raw"),
                "再投净值": r.get("reinvest_nav"),
                "来源": r.get("source"),
                "有效": "有效" if r.get("valid")
                else "无效：" + "；".join(r.get("issues") or []),
            } for r in drows])
            st.dataframe(ddf, use_container_width=True, hide_index=True)
        else:
            st.info("无分红记录（不代表从未分红；分红记录完整性未验证）。")
        st.caption(div.get("note") or "")
    with st.expander("费率与规模信息（只读摘要）", expanded=False):
        st.write("费率摘要")
        st.code(json.dumps(detail.get("fee_info"), ensure_ascii=False, indent=2),
                language="json")
        st.write("规模摘要")
        st.code(json.dumps(detail.get("aum_info"), ensure_ascii=False, indent=2),
                language="json")
        st.write("申赎状态")
        st.code(json.dumps(detail.get("subscription_info"), ensure_ascii=False, indent=2),
                language="json")
    if detail.get("limitations"):
        st.caption("已知限制：" + "；".join(str(x) for x in detail["limitations"]))
    st.caption(
        f"研究沙盒标识：research_only={detail.get('research_only')}，"
        f"is_formal_advice={detail.get('is_formal_advice')}")


def _render_comparison(cmp: dict[str, Any]) -> None:
    if cmp.get("status") != "ok":
        st.warning(f"对比未通过（{cmp.get('status')}）：{cmp.get('reason')}")
        funds = cmp.get("funds") or []
        if funds:
            frows = [{
                "请求代码": f.get("requested_code"),
                "基金": f.get("fund_name") or f.get("fund_code"),
                "份额": f.get("share_code"),
                "状态": f.get("status") or "参考",
                "说明": f.get("reason")
                or ((f.get("window_return") or {}).get("reason")),
            } for f in funds]
            st.dataframe(pd.DataFrame(frows), use_container_width=True, hide_index=True)
        return
    cw = cmp.get("common_window") or {}
    cols = st.columns(4)
    cols[0].metric("共同区间起点", cw.get("date_min") or "N/A")
    cols[1].metric("共同区间终点", cw.get("date_max") or "N/A")
    cols[2].metric("区间天数", cw.get("span_days") if cw.get("span_days") is not None else "N/A")
    cols[3].metric("共同有效日期数", cw.get("common_date_count") or 0)
    st.info(cmp.get("basis_note") or "")
    funds = cmp.get("funds") or []
    frows = []
    for f in funds:
        ann = f.get("annualized") or {}
        frows.append({
            "基金代码": f.get("fund_code"),
            "基金名称": f.get("fund_name"),
            "份额": f.get("share_code"),
            "同类组": f.get("peer_key"),
            "起点": f.get("actual_start_date"),
            "终点": f.get("actual_end_date"),
            "区间天数": f.get("span_days"),
            "区间累计净值变化率（描述性代理）": format_pct(f.get("cumulative_nav_change_rate")),
            "年化（自然日，>=365天）": (
                format_pct(ann.get("value")) if ann.get("status") == "ok"
                else f"N/A（{ann.get('status') or 'insufficient_data'}）"),
        })
    st.dataframe(pd.DataFrame(frows), use_container_width=True, hide_index=True)
    curves = cmp.get("curves") or {}
    frames = {}
    for series in curves.values():
        pts = series.get("points") or []
        if not pts:
            continue
        label = (f"{series.get('fund_code')} {series.get('fund_name')}"
                 f"（{series.get('share_code')}）")
        frames[label] = pd.Series(
            {pd.Timestamp(p["date"]): p["normalized_acc_nav"] for p in pts},
            name=label)
    if frames:
        st.markdown("**归一化累计净值走势（共同起点=1.0，描述性代理）**")
        st.line_chart(pd.DataFrame(frames).sort_index())
    st.caption("；".join(str(x) for x in (cmp.get("limitations") or [])))
    st.caption(
        f"研究沙盒标识：research_only={cmp.get('research_only')}，"
        f"is_formal_advice={cmp.get('is_formal_advice')}；"
        f"ranking_generated={cmp.get('ranking_generated')}")


def _render_decision_brief(doc: dict[str, Any]) -> None:
    d = doc.get("decision") or {}
    if doc.get("status") != "found":
        st.warning(
            f"未生成研究判断：{doc.get('status')} —— {doc.get('reason')}")
        return
    cols = st.columns(3)
    cols[0].metric("研究判断", d.get("posture_label") or "N/A")
    cols[1].metric("置信度", d.get("confidence") or "N/A")
    counts = d.get("flag_counts") or {}
    cols[2].metric(
        "限制(高/中/低)",
        f"{counts.get('high', 0)}/{counts.get('medium', 0)}/{counts.get('low', 0)}")
    st.caption(
        "研究判断卡不依赖用户持仓，只基于历史数据完整性与证据等级；"
        "不预测未来收益，不构成正式投资建议或交易指令。")
    cc = d.get("confidence_components") or {}
    if cc:
        checks = cc.get("core_evidence_checks") or {}
        checks_text = "、".join(
            f"{k}={'是' if v else '否'}" for k, v in checks.items()) or "N/A"
        st.caption(
            f"置信度证据分解：总体质量 {cc.get('overall_quality_level') or 'N/A'} / "
            f"序列质量 {cc.get('series_quality_level') or 'N/A'} / "
            f"来源质量 {cc.get('source_quality_level') or 'N/A'}；"
            f"核心证据齐备={cc.get('core_evidence_all_ok')}（{checks_text}）；"
            f"高/中优先级限制 {cc.get('high_severity_flag_count', 0)}/"
            f"{cc.get('medium_severity_flag_count', 0)}；"
            f"可计算指标 {cc.get('computable_indicators')} / "
            f"不可计算 {cc.get('not_computable_indicators')} / "
            f"不适用 {cc.get('not_applicable_indicators')}")
    st.markdown(render_decision_brief_markdown(doc))
    st.download_button(
        "下载研究判断卡JSON（含沙盒标识）",
        data=decision_to_json(doc),
        file_name=f"decision_brief_{doc.get('query')}.json",
        mime="application/json", key="wb_dl_decision_json")
    st.download_button(
        "下载研究判断卡Markdown",
        data=render_decision_brief_markdown(doc),
        file_name=f"decision_brief_{doc.get('query')}.md",
        mime="text/markdown", key="wb_dl_decision_md")


def peer_group_options(items: list[dict[str, Any]]) -> list[tuple[str, int]]:
    """从筛选结果中提取可用于批量判断的同类组（按 peer_key 字典序）。"""
    grouped: dict[str, set[str]] = {}
    for it in items:
        pk = it.get("peer_key")
        if not isinstance(pk, str) or not pk.strip():
            continue
        key = pk.strip()
        if key.startswith("unknown") or key.endswith("|unknown"):
            continue
        fund_key = str(it.get("fund_code") or it.get("share_code") or "")
        if fund_key:
            grouped.setdefault(key, set()).add(fund_key)
    return [
        (pk, len(grouped[pk]))
        for pk in sorted(grouped)
        if 2 <= len(grouped[pk]) <= 10
    ]


def _render_batch_decision(doc: dict[str, Any]) -> None:
    if doc.get("status") != "ok":
        st.warning(
            f"未生成批量判断摘要：{doc.get('status')} —— {doc.get('reason')}")
        return
    pc = doc.get("posture_counts") or {}
    cols = st.columns(4)
    cols[0].metric("同类组", doc.get("peer_key") or "N/A")
    cols[1].metric("可进入常规研究", pc.get("research_ready", 0))
    cols[2].metric("有条件研究", pc.get("conditional_research", 0))
    cols[3].metric("证据不足", pc.get("insufficient_evidence", 0))
    st.caption(
        "批量摘要按输入顺序展示，不按收益或评分排序、不生成正式排名；"
        "只允许同一可验证同类组，不依赖持仓。")
    gm = doc.get("group_meta") or {}
    if gm.get("reliability_level"):
        reasons = "；".join(
            str(x) for x in (gm.get("reliability_reasons") or [])) or "—"
        st.caption(
            f"同类组划分可靠性：{gm.get('reliability_level')}（{reasons}）")
    st.markdown(render_batch_decision_markdown(doc))
    st.download_button(
        "下载批量判断摘要JSON（含沙盒标识）",
        data=batch_decision_to_json(doc),
        file_name="batch_decision_brief.json",
        mime="application/json", key="wb_dl_batch_decision_json")
    st.download_button(
        "下载批量判断摘要Markdown",
        data=render_batch_decision_markdown(doc),
        file_name="batch_decision_brief.md",
        mime="text/markdown", key="wb_dl_batch_decision_md")


def main() -> None:
    st.set_page_config(page_title="场外基金筛选与对比工作台", page_icon="🔎", layout="wide")
    gates = report_gate_dict()
    st.title("场外基金筛选、详情与多基金对比工作台")
    st.caption("研究沙盒：仅用于历史数据研究，不构成任何正式投资建议；不生成正式排名或申赎指令。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "数据库以 SQLite URI ?mode=ro 只读打开，不写入正式库。")
    db_path = WB.database_path()
    try:
        mtime_ns, size = db_identity(db_path)
    except OSError as exc:
        st.error(f"数据库不可用：{type(exc).__name__}: {exc}")
        st.stop()
    try:
        with st.spinner("正在只读加载基金研究池、指标与评分（首次约 1 分钟，缓存后即时）..."):
            snapshot = cached_snapshot(str(db_path), mtime_ns, size)
    except WorkbenchDataError as exc:
        st.error(f"只读数据加载失败：{type(exc).__name__}: {exc}")
        st.stop()
    except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
        st.error(f"工作台初始化失败：{type(exc).__name__}: {exc}")
        st.stop()
    with st.sidebar:
        st.header("筛选条件（复用 3B-9.18 筛选器）")
        with st.form("wb_filter_form"):
            pc = st.multiselect("产品类别", snapshot["options"]["product_classes"],
                                key="wb_pc")
            tg = st.multiselect("基金类型组", snapshot["options"]["type_groups"],
                                key="wb_tg")
            sub = st.multiselect("投资子类型", snapshot["options"]["investment_subtypes"],
                                 key="wb_sub")
            min_hist = st.text_input("最小历史长度（自然日，留空不限）", key="wb_hist")
            min_rows = st.text_input("最小净值/收益记录数（留空不限）", key="wb_rows")
            r12 = st.text_input("近12月收益下限（%，留空不限）", key="wb_r12")
            r36 = st.text_input("近36月收益下限（%，留空不限）", key="wb_r36")
            mdd = st.text_input("最大回撤上限（%，如 20，留空不限）", key="wb_mdd")
            vol = st.text_input("年化波动率上限（%，如 15，留空不限）", key="wb_vol")
            stab = st.text_input("滚动90日正收益比例下限（0~1，留空不限）", key="wb_stab")
            req_q = st.checkbox("要求净值数据质量合格", key="wb_req_q")
            req_p = st.checkbox("要求同类比较数据可用", key="wb_req_p")
            st.form_submit_button("应用筛选")
        st.caption("说明：筛选只过滤、不排序、不排名；条件为空表示不限。")
    try:
        config = build_filter_config(
            product_classes=pc, type_groups=tg, investment_subtypes=sub,
            min_history_days_text=min_hist, min_nav_rows_text=min_rows,
            ret_12m_min_pct_text=r12, ret_36m_min_pct_text=r36,
            max_drawdown_max_pct_text=mdd, volatility_max_pct_text=vol,
            stability_min_text=stab, require_quality_ok=req_q,
            require_peer_available=req_p)
        workspace = WB.apply_screening(snapshot, config)
    except (ValueError, WorkbenchDataError) as exc:
        st.error(f"筛选条件非法：{type(exc).__name__}: {exc}")
        st.stop()
    st.subheader("筛选结果概览")
    sum_cols = st.columns(6)
    sum_cols[0].metric("研究池基金", workspace["summary"].get("fund_count", 0))
    sum_cols[1].metric("研究池份额", workspace["summary"].get("share_count", 0))
    sum_cols[2].metric("通过筛选", workspace["summary"].get("pass", 0))
    sum_cols[3].metric("未通过", workspace["summary"].get("fail", 0))
    sum_cols[4].metric("数据不足", workspace["summary"].get("insufficient_data", 0))
    all_closed = not any(gates.get(k) for k in (
        "ready_for_backtest", "ready_for_formal_ranking",
        "benchmark_fully_reproducible"))
    sum_cols[5].metric("门禁", "全部关闭" if all_closed else "存在开启项")
    passed = [it for it in workspace["items"] if it.get("screening_status") == "pass"]
    others = [it for it in workspace["items"] if it.get("screening_status") != "pass"]
    tab_screen, tab_detail, tab_compare, tab_decision = st.tabs(
        ["筛选结果", "单基金详情", "多基金对比", "研究判断卡"])
    with tab_screen:
        st.info(
            "筛选复用 3B-9.18 既有筛选器；只过滤、不排序、不做跨类型排名。"
            "表格按基金代码稳定顺序展示，所有 N/A 均为不可算/缺失，不填 0。")
        if passed:
            st.dataframe(screening_table_df(passed), use_container_width=True,
                         hide_index=True)
        else:
            st.warning("没有通过当前筛选条件的基金；可在侧栏放宽条件。")
        if others:
            with st.expander(f"查看未通过/数据不足（{len(others)}）", expanded=False):
                st.dataframe(screening_table_df(others), use_container_width=True,
                             hide_index=True)
        pub = {k: v for k, v in workspace.items() if not str(k).startswith("_")}
        st.download_button(
            "下载筛选研究JSON（含沙盒标识）",
            data=json.dumps(pub, ensure_ascii=False, indent=2, default=str),
            file_name="fund_screening_workspace.json",
            mime="application/json", key="wb_dl_ws")
    with tab_detail:
        pool = passed if passed else workspace["items"]
        code_map = {
            it["fund_code"]: f"{it['fund_code']} {it['fund_name']}（代表份额 {it['share_code']}）"
            for it in pool
        }
        sel_fund = (
            st.selectbox("选择基金", list(code_map),
                         format_func=lambda c: code_map.get(c, c),
                         key="wb_detail_fund")
            if code_map else None)
        override = st.text_input(
            "或直接输入 6 位基金/份额代码（留空使用上方选择）",
            key="wb_detail_code").strip()
        detail_code = override or sel_fund
        if not detail_code:
            st.info("暂无可选基金，请调整筛选条件或直接输入 6 位代码。")
        elif not (len(detail_code) == 6 and detail_code.isdigit()):
            st.error("请输入 6 位数字基金/份额代码。")
        else:
            try:
                detail = WB.build_fund_detail(
                    str(db_path), detail_code, snapshot=snapshot)
            except WorkbenchDataError as exc:
                st.error(f"详情加载失败：{type(exc).__name__}: {exc}")
            else:
                _render_detail(detail)
    with tab_compare:
        all_items = workspace["items"]
        share_map = {
            it["share_code"]: (
                f"{it['fund_code']} {it['fund_name']}（{it['share_code']}，"
                f"{it.get('peer_key')}）")
            for it in all_items
        }
        if "wb_compare_codes" not in st.session_state:
            by_peer: dict[str, list[str]] = {}
            for it in all_items:
                if it.get("peer_key") and not it.get("is_money_fund"):
                    by_peer.setdefault(it["peer_key"], []).append(it["share_code"])
            st.session_state["wb_compare_codes"] = next(
                (codes[:2] for codes in by_peer.values() if len(codes) >= 2), [])
        chosen = st.multiselect(
            "选择至少 2 只同一同类组的基金份额", list(share_map),
            format_func=lambda c: share_map.get(c, c), key="wb_compare_codes")
        c1, c2 = st.columns(2)
        start_txt = c1.text_input("可选：起始日期 YYYY-MM-DD",
                                  key="wb_cmp_start").strip() or None
        end_txt = c2.text_input("可选：截止日期 YYYY-MM-DD",
                                key="wb_cmp_end").strip() or None
        st.caption(
            "对比复用共同历史区间与 acc_nav 描述性累计口径；仅允许同一 peer_key 同类组，"
            "不生成排名、超额收益或申赎信号。")
        if len(chosen) < 2:
            st.info("请选择至少 2 只基金份额进行对比。")
        else:
            try:
                cmp = cached_comparison(
                    str(db_path), mtime_ns, size, tuple(chosen), start_txt, end_txt)
            except WorkbenchDataError as exc:
                st.error(f"对比加载失败：{type(exc).__name__}: {exc}")
            else:
                _render_comparison(cmp)
                if cmp.get("status") == "ok":
                    pub = {k: v for k, v in cmp.items()
                           if not str(k).startswith("_")}
                    st.download_button(
                        "下载对比研究JSON（含沙盒标识）",
                        data=json.dumps(pub, ensure_ascii=False, indent=2,
                                        default=str),
                        file_name="fund_comparison.json",
                        mime="application/json", key="wb_dl_cmp")
    with tab_decision:
        st.info(
            "研究判断卡只基于基金历史数据完整性与证据等级，不依赖任何持仓信息；"
            "输出研究判断、理由、限制与改变条件，不输出正式买卖指令。")
        dec_code = st.text_input(
            "输入 6 位基金/份额代码", key="wb_decision_code").strip()
        if st.button("生成研究判断卡", key="wb_decision_btn"):
            if not (len(dec_code) == 6 and dec_code.isdigit()):
                st.error("请输入 6 位数字基金/份额代码。")
            else:
                try:
                    decision_doc = build_decision_brief(dec_code, db_path)
                except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
                    st.error(f"研究判断卡生成失败：{type(exc).__name__}: {exc}")
                else:
                    _render_decision_brief(decision_doc)
        st.divider()
        st.subheader("批量研究判断摘要（同组基金）")
        st.caption(
            "输入 2-10 个同一可验证同类组代码（逗号或空格分隔）；"
            "跨组或货币/净值混合会被拒绝；按输入顺序展示，不生成正式排名。")
        batch_text = st.text_input(
            "输入同组代码", key="wb_batch_decision_codes").strip()
        if st.button("生成批量判断摘要", key="wb_batch_decision_btn"):
            batch_codes = [
                x.strip() for x in batch_text.replace("，", " ").replace(",", " ").split()
                if x.strip()
            ]
            try:
                batch_doc = build_batch_decision_summary(db_path, batch_codes)
            except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
                st.error(f"批量判断摘要生成失败：{type(exc).__name__}: {exc}")
            else:
                _render_batch_decision(batch_doc)
        peer_opts = peer_group_options(all_items)
        if peer_opts:
            peer_labels = {pk: f"{pk}（{n} 只）" for pk, n in peer_opts}
            sel_peer = st.selectbox(
                "或选择同类组自动生成整组判断", list(peer_labels),
                format_func=lambda k: peer_labels.get(k, k),
                key="wb_peer_group_decision")
            if st.button("按同类组生成判断摘要", key="wb_peer_group_decision_btn"):
                try:
                    peer_doc = build_peer_group_decision(db_path, sel_peer)
                except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
                    st.error(f"整组判断摘要生成失败：{type(exc).__name__}: {exc}")
                else:
                    _render_batch_decision(peer_doc)


if __name__ == "__main__":
    main()