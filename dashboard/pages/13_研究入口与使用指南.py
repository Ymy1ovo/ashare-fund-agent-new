"""阶段 3B-27～3B-29：场外基金研究统一入口与使用指南（只读导航页 + 按需只读摘要）。

集中展示三项业务门禁状态、页面 6～12 导航、常用操作路径、只读研究 API
端点、按需只读数据覆盖摘要与数据安全说明；不写数据库、不采集、不接交易接口。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.database import db as db_module  # noqa: E402
from app.fund_research_workbench.batch_decision import (  # noqa: E402
    build_batch_decision_summary,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.data_gap_audit import audit_data_coverage  # noqa: E402
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision, list_peer_groups,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    compare_decision_snapshots, list_decision_snapshots, load_decision_snapshot,
)
from app.fund_research_workbench.decision_stability import (  # noqa: E402
    summarize_decision_stability,
)
from app.fund_research_workbench.decision_validation import (  # noqa: E402
    validate_snapshot_against_nav, validate_snapshot_multi_window,
)
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
)
from app.fund_research_workbench.formal_readiness import (  # noqa: E402
    build_formal_readiness,
)

SANDBOX_NOTICE = (
    "研究沙盒：仅用于历史数据研究，不构成任何正式投资建议；"
    "三项业务门禁当前关闭，不提供交易或申赎指令"
)

PAGES = (
    (6, "场外基金回测", "单基金回测、持有期锁定、年度费率核对与报告下载"),
    (7, "基金筛选与对比", "研究池筛选、单基金详情、研究判断卡、按代码/同类组批量判断摘要、同类组描述性对比（不排名）"),
    (8, "多基金组合定投回测", "多基金共享现金池、定投/单笔申购与组合报告下载"),
    (9, "每日研究日报", "生成并下载当日研究日报（可选只读前瞻观察目录）"),
    (10, "历史研究日报", "加载历史日报列表、查看与两日对比"),
    (11, "持仓偏离与风险预警", "组合/手工持仓偏离、集中度与风险阈值预警"),
    (12, "用户配置", "保存风险偏好、投资期限、自选基金与风险预警默认阈值"),
)

QUICK_PATHS = (
    "路径 A（查一只基金）：页面 7 → 输入 6 位代码 → 查看详情、指标、评分、研究判断卡、净值走势与限制说明。",
    "路径 A2（同组批量判断）：页面 7 → 研究判断卡标签页 → 输入 2-10 个同组代码或选择同类组 → 生成批量研究判断摘要。",
    "路径 B（同类对比）：页面 7 → 选择至少 2 只同一同类组份额 → 查看共同区间描述性对比。",
    "路径 C（看今日研究）：页面 9 → 选择报告日期（可选填研究判断代码）→ 生成并下载 Markdown/JSON 日报。",
    "路径 D（查风险预警）：页面 11 → 选择组合或粘贴持仓 JSON → 评估并下载结果。",
    "路径 E（保存研究参数）：页面 12 → 设置风险偏好与阈值 → 保存到独立用户配置目录。",
)

API_ENDPOINTS = (
    ("GET", "/api/fund-research/gates", "三项业务门禁状态与研究沙盒标识"),
    ("GET", "/api/fund-research/funds", "只读基金列表与元数据"),
    ("GET", "/api/fund-research/funds/{code}", "单基金详情（可选 share_code）"),
    ("GET", "/api/fund-research/funds/{code}/report", "单基金实用报告摘要（可选 Markdown）"),
    ("GET", "/api/fund-research/funds/{code}/decision", "单基金研究判断卡（可选 Markdown，不依赖持仓）"),
    ("POST", "/api/fund-research/decisions/batch", "同类组多基金批量研究判断摘要（不排名，不依赖持仓）"),
    ("GET", "/api/fund-research/peer-groups", "只读同类组发现列表（不排名）"),
    ("POST", "/api/fund-research/peer-groups/decision", "按 peer_key 自动生成整组研究判断摘要（不排名，不依赖持仓）"),
    ("POST", "/api/fund-research/compare", "同类组多基金描述性对比（不排名）"),
    ("GET", "/api/fund-research/data-gap-audit", "数据覆盖只读审计与缺口清单"),
    ("GET", "/api/fund-research/data-completeness-priorities", "数据完整性与验证样本优先级只读审计"),
    ("GET", "/api/fund-research/formal-readiness", "正式决策就绪度只读审计（不打开门禁）"),
    ("GET", "/api/fund-research/daily-report", "每日研究日报（可选前瞻观察/研究判断/同类组整组判断）"),
    ("GET", "/api/fund-research/daily-report/history", "每日研究日报历史列表（只读目录）"),
    ("GET", "/api/fund-research/daily-report/history/compare", "两份历史研究日报摘要对比"),
    ("GET", "/api/fund-research/daily-report/history/{report_date}", "指定日期历史研究日报（可选 Markdown）"),
    ("GET", "/api/fund-research/decision-snapshots", "研究判断历史快照列表（只读目录）"),
    ("GET", "/api/fund-research/decision-snapshots/compare", "两份历史研究判断快照稳定性/变化对比"),
    ("GET", "/api/fund-research/decision-snapshots/stability", "历史研究判断快照稳定性汇总（按类型/key 分组，只读）"),
    ("GET", "/api/fund-research/decision-snapshots/{snapshot_id}", "指定历史研究判断快照（可选后续净值验证）"),
    ("POST", "/api/fund-research/risk-alerts/evaluate", "纯内存持仓偏离与风险预警评估"),
    ("GET", "/api/fund-research/endpoints", "只读 API 端点发现列表"),
    ("GET", "/api/fund-research/health", "只读数据库健康检查（?mode=ro）"),
)


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"

    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def load_audit_summary(db_path: Path | str) -> dict[str, Any]:
    """按需读取只读数据覆盖摘要（底层 ro_session，不写库）。"""
    return audit_data_coverage(db_path)


def summarize_decision_input(db_path: Path | str,
                             codes_text: str) -> dict[str, Any]:
    """按需读取研究判断速览：1 只单基金、2-10 只同组，或 peer_key 整组判断。"""
    raw = str(codes_text).strip()
    if not raw:
        return {"type": "empty", "status": "empty",
                "reason": "请输入至少 1 个 6 位基金/份额代码或同类组 peer_key",
                "result": None}
    if "|" in raw:
        doc = build_peer_group_decision(Path(db_path), raw)
        return {"type": "peer_group", "status": doc.get("status"),
                "reason": doc.get("reason"), "result": doc}
    tokens = [
        x.strip() for x in raw.replace("，", " ").replace(",", " ").split()
        if x.strip()
    ]
    if len(tokens) == 1:
        doc = build_decision_brief(tokens[0], Path(db_path))
        return {"type": "single", "status": doc.get("status"),
                "reason": doc.get("reason"), "result": doc}
    doc = build_batch_decision_summary(Path(db_path), tokens)
    return {"type": "batch", "status": doc.get("status"),
            "reason": doc.get("reason"), "result": doc}


def peer_group_choices(listing: dict[str, Any]) -> list[tuple[str, int]]:
    """从同类组列表中筛出可整组判断的同类组（按 peer_key 字典序）。"""
    out = []
    for g in listing.get("groups") or []:
        if g.get("valid_for_batch_decision") is True:
            out.append((str(g.get("peer_key")), int(g.get("member_count") or 0)))
    return out


def render_decision_summary(summary: dict[str, Any]) -> None:
    """渲染研究判断速览结果（页面内复用）。"""
    typ = summary.get("type")
    status = summary.get("status")
    result = summary.get("result") or {}
    if typ == "single" and status == "found":
        dec = result.get("decision") or {}
        cols = st.columns(3)
        cols[0].metric("研究判断", dec.get("posture_label") or "N/A")
        cols[1].metric("置信度", dec.get("confidence") or "N/A")
        counts = dec.get("flag_counts") or {}
        cols[2].metric(
            "限制(高/中/低)",
            f"{counts.get('high', 0)}/{counts.get('medium', 0)}/{counts.get('low', 0)}")
        st.markdown("- 关键理由：")
        for item in (dec.get("key_reasons") or [])[:3]:
            st.markdown(f"  - {item}")
        cc = dec.get("confidence_components") or {}
        if cc:
            st.caption(
                f"置信度证据：总体质量 {cc.get('overall_quality_level') or 'N/A'}，"
                f"核心证据齐备={cc.get('core_evidence_all_ok')}，"
                f"高/中优先级限制 {cc.get('high_severity_flag_count', 0)}/"
                f"{cc.get('medium_severity_flag_count', 0)}")
        st.caption(
            f"完整判断卡请到页面 7 查看；"
            f"research_only={result.get('research_only')}，"
            f"is_formal_advice={result.get('is_formal_advice')}")
    elif typ in ("batch", "peer_group") and status == "ok":
        pc = result.get("posture_counts") or {}
        cols = st.columns(4)
        cols[0].metric("同类组", result.get("peer_key") or "N/A")
        cols[1].metric("可进入常规研究", pc.get("research_ready", 0))
        cols[2].metric("有条件研究", pc.get("conditional_research", 0))
        cols[3].metric("证据不足", pc.get("insufficient_evidence", 0))
        for f in result.get("funds") or []:
            st.markdown(
                f"- `{f.get('requested_code')}` {f.get('fund_name')}"
                f"（{f.get('share_code')}）：{f.get('posture_label')}，"
                f"置信度 {f.get('confidence')}")
        st.caption("不按收益/评分排序，不生成正式排名，不依赖持仓。")
        gm = result.get("group_meta") or {}
        if gm.get("reliability_level"):
            reasons = "；".join(
                str(x) for x in (gm.get("reliability_reasons") or [])) or "—"
            st.caption(
                f"同类组划分可靠性：{gm.get('reliability_level')}（{reasons}）")
    else:
        st.warning(
            f"研究判断摘要未生成：{status} —— "
            f"{summary.get('reason') or '未知原因'}")


def format_summary_metric(value: Any, *, thousands: bool = False) -> str:
    """摘要指标展示：缺键/None 显式显示 N/A，不填 0。"""
    if value is None:
        return "N/A"
    if thousands:
        return f"{int(value):,}"
    return str(value)


def audit_summary_metrics(audit: dict[str, Any]) -> list[tuple[str, str]]:
    summary = audit.get("summary") or {}
    return [
        ("基金本体数", format_summary_metric(summary.get("fund_master_count"))),
        ("份额数", format_summary_metric(summary.get("share_class_count"))),
        ("净值记录", format_summary_metric(summary.get("nav_rows_count"), thousands=True)),
        ("最新净值日", str(summary.get("latest_nav_date") or "N/A")),
        ("缺口数", format_summary_metric(audit.get("gap_count"))),
    ]


def default_snapshot_dir() -> Path:
    report_dir = getattr(db_module.settings, "report_dir", None)
    if report_dir is None:
        report_dir = Path(db_module.settings.database_path).parent.parent / "reports"
    return Path(report_dir) / "decision_snapshots"


def snapshot_entry_label(entry: dict[str, Any]) -> str:
    return (
        f"{entry.get('snapshot_date') or 'N/A'} | "
        f"{entry.get('snapshot_type') or 'N/A'} | "
        f"{entry.get('snapshot_key') or 'N/A'} | "
        f"{entry.get('snapshot_id') or 'N/A'}")


def main() -> None:
    st.set_page_config(page_title="场外基金研究入口与使用指南", page_icon="🧭", layout="wide")
    gates = report_gate_dict()
    st.title("场外基金研究入口与使用指南")
    st.caption("研究沙盒：仅用于历史数据研究，不构成任何正式投资建议；不接入支付宝或任何交易接口。")
    st.warning(gate_banner_text(gates))
    st.caption("研究沙盒标识：research_only=True，is_formal_advice=False；三项业务门禁保持关闭。")

    st.subheader("业务门禁状态")
    c1, c2, c3 = st.columns(3)
    c1.metric("回测执行门禁", "关闭" if not gates.get("ready_for_backtest") else "开启")
    c2.metric("正式排名门禁", "关闭" if not gates.get("ready_for_formal_ranking") else "开启")
    c3.metric("基准可复现门禁", "关闭" if not gates.get("benchmark_fully_reproducible") else "开启")

    st.subheader("研究页面导航（页面 6～12）")
    for page_no, title, desc in PAGES:
        st.markdown(f"- **页面 {page_no} {title}**：{desc}")

    st.subheader("常用操作路径")
    for item in QUICK_PATHS:
        st.markdown(f"- {item}")

    st.subheader("只读研究 API（前缀 `/api/fund-research`）")
    st.caption(
        "所有 API 响应均携带 research_only=True、is_formal_advice=False 与三门禁状态；"
        "不提供写入/交易接口。历史判断快照详情支持 ?include_validation=true "
        "只读查看快照日期之后实际净值变化（描述性，不证明预测力），"
        "并支持 /stability 查看按类型/key 分组的稳定性汇总。")
    for method, path, desc in API_ENDPOINTS:
        st.markdown(f"- `{method} {path}`：{desc}")

    st.subheader("只读数据覆盖摘要（按需加载）")
    st.caption("点击后以只读方式读取正式库并汇总数据规模与缺口；不写入任何数据，不伪造、不填 0。")
    if st.button("读取只读数据覆盖摘要", key="entry_audit_btn"):
        try:
            audit = load_audit_summary(db_module.settings.database_path)
        except WorkbenchDataError as exc:
            st.error(f"只读数据覆盖摘要读取失败：{exc}")
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"只读数据覆盖摘要读取失败：{type(exc).__name__}: {exc}")
        else:
            metrics = audit_summary_metrics(audit)
            cols = st.columns(len(metrics))
            for col, (label, value) in zip(cols, metrics):
                col.metric(label, value)
            st.caption(
                f"审计生成时间：{audit.get('generated_at') or 'N/A'}；"
                f"research_only={audit.get('research_only')}，"
                f"is_formal_advice={audit.get('is_formal_advice')}；"
                "缺口显式列出，不伪造、不填 0。")
            for gap in audit.get("gaps") or []:
                st.markdown(
                    f"- **{gap.get('severity')} / {gap.get('gap_id')}**："
                    f"{gap.get('title')}（{gap.get('detail')}）")

    st.subheader("研究判断速览（按需加载）")
    st.caption(
        "输入 6 位代码：单只生成研究判断卡摘要，2-10 只同组代码生成批量判断摘要；"
        "也可输入同类组 peer_key（如 active_equity|中证800）自动整组判断；"
        "不依赖持仓、不写库，详细卡见页面 7。")
    dec_input = st.text_input(
        "研究判断代码（单个/同组多个，逗号分隔）或同类组 peer_key", value="",
        key="entry_decision_codes")
    if st.button("读取研究判断摘要", key="entry_decision_btn"):
        try:
            summary = summarize_decision_input(
                db_module.settings.database_path, dec_input)
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"研究判断读取失败：{type(exc).__name__}: {exc}")
        else:
            render_decision_summary(summary)
    show_groups = st.checkbox(
        "显示可整组判断的同类组列表（只读）", value=False,
        key="entry_show_peer_groups")
    if show_groups:
        try:
            listing = list_peer_groups(db_module.settings.database_path)
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"同类组列表读取失败：{type(exc).__name__}: {exc}")
        else:
            choices = peer_group_choices(listing)
            if not choices:
                st.info("暂无可整组判断的同类组（需可验证 peer_key 且成员 2～10 只）。")
            else:
                rel_map = {
                    g.get("peer_key"): g.get("reliability_level")
                    for g in (listing.get("groups") or [])}
                labels = {
                    pk: f"{pk}（{n} 只，可靠性 {rel_map.get(pk) or 'N/A'}）"
                    for pk, n in choices}
                sel_group = st.selectbox(
                    "选择同类组", list(labels),
                    format_func=lambda k: labels.get(k, k),
                    key="entry_peer_group_select")
                if st.button("用所选同类组生成整组判断",
                             key="entry_peer_group_btn"):
                    try:
                        group_summary = summarize_decision_input(
                            db_module.settings.database_path, sel_group)
                    except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
                        st.error(
                            f"整组判断读取失败：{type(exc).__name__}: {exc}")
                    else:
                        render_decision_summary(group_summary)

    st.subheader("历史研究判断快照（只读）")
    st.caption(
        "未恢复定时任务；快照由手动 CLI（scripts/archive_daily_decision_snapshots.py）"
        "只追加归档，本区只读查看列表、稳定性汇总、详情与两份对比。")
    show_snapshots = st.checkbox(
        "显示历史判断快照列表（只读）", value=False,
        key="entry_show_decision_snapshots")
    if show_snapshots:
        snap_dir = default_snapshot_dir()
        try:
            entries = list_decision_snapshots(snap_dir, allow_missing=True)
            stability = summarize_decision_stability(snap_dir, allow_missing=True)
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"历史判断快照读取失败：{type(exc).__name__}: {exc}")
        else:
            valid_entries = [e for e in entries if e.get("valid") is True]
            st.caption(
                f"快照目录：{snap_dir}；共 {len(entries)} 份"
                f"（有效 {len(valid_entries)}，异常 {len(entries) - len(valid_entries)}）。")
            sm = stability.get("summary") or {}
            cols = st.columns(4)
            cols[0].metric("判断序列", sm.get("series_count", 0))
            cols[1].metric("稳定序列", sm.get("stable_series_count", 0))
            cols[2].metric("历史不足", sm.get("insufficient_history_series_count", 0))
            cols[3].metric("待解释变化", sm.get("unexplained_change_count", 0))
            for s in stability.get("series") or []:
                st.markdown(
                    f"- `{s.get('snapshot_type')}` / `{s.get('snapshot_key')}`："
                    f"{s.get('point_count')} 个快照日，状态 `{s.get('status')}`，"
                    f"档位变化 {s.get('posture_changed_count')}，"
                    f"置信度变化 {s.get('confidence_changed_count')}，"
                    f"证据变化 {s.get('evidence_changed_count')}，"
                    f"待解释 {s.get('unexplained_change_count')}")
            if not entries:
                st.info("暂无历史判断快照；请先手动运行归档 CLI。")
            elif not valid_entries:
                st.warning("当前历史判断快照均损坏，未展示可选详情/对比。")
            else:
                labels = {e["snapshot_id"]: snapshot_entry_label(e)
                          for e in valid_entries}
                sel_id = st.selectbox(
                    "选择历史判断快照", list(labels),
                    format_func=lambda k: labels.get(k, k),
                    key="entry_snapshot_select")
                include_validation = st.checkbox(
                    "同时只读查看快照日后实际净值观察（include_validation）",
                    value=False, key="entry_snapshot_validation")
                if st.button("查看所选历史判断快照",
                             key="entry_snapshot_detail_btn"):
                    try:
                        snap = load_decision_snapshot(snap_dir, sel_id)
                        validation = None
                        validation_windows = None
                        if include_validation:
                            validation = validate_snapshot_against_nav(
                                snap, db_module.settings.database_path)
                            validation_windows = validate_snapshot_multi_window(
                                snap, db_module.settings.database_path)
                    except Exception as exc:  # noqa: BLE001
                        st.error(
                            f"历史判断快照读取失败：{type(exc).__name__}: {exc}")
                    else:
                        dsum = snap.get("decision_summary") or {}
                        dec = dsum.get("decision") or {}
                        st.markdown(
                            f"**`{snap.get('snapshot_id')}`**："
                            f"日期 {snap.get('snapshot_date')}；"
                            f"类型 `{snap.get('snapshot_type')}`；"
                            f"key `{snap.get('snapshot_key')}`")
                        if snap.get("snapshot_type") == "single":
                            st.caption(
                                f"判断 {dec.get('posture_label') or 'N/A'}"
                                f"（`{dec.get('posture')}`），"
                                f"置信度 {dec.get('confidence') or 'N/A'}")
                        else:
                            pc = dsum.get("posture_counts") or {}
                            st.caption(
                                f"成员 {dsum.get('count')} 只；可常规研究 "
                                f"{pc.get('research_ready', 0)} / 有条件 "
                                f"{pc.get('conditional_research', 0)} / 证据不足 "
                                f"{pc.get('insufficient_evidence', 0)}")
                        if validation is not None:
                            st.caption(
                                f"后续净值观察：`{validation.get('status')}`；"
                                "仅描述性，不证明判断预测能力。")
                            for r in validation.get("results") or []:
                                extra = (
                                    f"，后续累计变化 "
                                    f"{r.get('post_snapshot_cumulative_change')}"
                                    if r.get("post_snapshot_cumulative_change") is not None
                                    else "")
                                st.markdown(
                                    f"  - `{r.get('share_code')}`："
                                    f"`{r.get('status')}`，观察 "
                                    f"{r.get('observations', 0)} 条{extra}")
                        if validation_windows is not None:
                            ws = validation_windows.get("window_summary") or []
                            st.caption(
                                "多窗口观察（首个 N 条快照后净值）："
                                + "；".join(
                                    f"{x.get('window')}条={x.get('overall_status')}"
                                    for x in ws))
                if len(valid_entries) >= 2:
                    ids = list(labels)
                    left_id = st.selectbox(
                        "对比左侧快照", ids,
                        format_func=lambda k: labels.get(k, k),
                        key="entry_snapshot_left")
                    right_id = st.selectbox(
                        "对比右侧快照", ids,
                        index=min(1, len(ids) - 1),
                        format_func=lambda k: labels.get(k, k),
                        key="entry_snapshot_right")
                    if st.button("对比所选历史判断快照",
                                 key="entry_snapshot_compare_btn"):
                        try:
                            cmp = compare_decision_snapshots(
                                snap_dir, left_id, right_id)
                        except Exception as exc:  # noqa: BLE001
                            st.error(
                                f"历史判断快照对比失败：{type(exc).__name__}: {exc}")
                        else:
                            if cmp.get("status") != "ok":
                                st.warning(
                                    f"不可对比：`{cmp.get('status')}` —— "
                                    f"{cmp.get('reason')}")
                            else:
                                cs = cmp.get("summary") or {}
                                st.caption(
                                    f"稳定性 `{cs.get('overall_stability')}`；"
                                    f"档位变化 {cs.get('posture_changed_count')}，"
                                    f"置信度变化 {cs.get('confidence_changed_count')}，"
                                    f"证据变化 {cs.get('evidence_changed_count')}，"
                                    f"需解释={cs.get('explanation_required')}")
                                for e in cmp.get("entities") or []:
                                    if e.get("change") != "compared":
                                        st.markdown(
                                            f"- `{e.get('entity_key')}`："
                                            f"`{e.get('change')}`")
                                    else:
                                        st.markdown(
                                            f"- `{e.get('entity_key')}`："
                                            f"{e.get('posture_before')} → "
                                            f"{e.get('posture_after')}，"
                                            f"置信度 {e.get('confidence_before')} → "
                                            f"{e.get('confidence_after')}，"
                                            f"稳定={e.get('stable')}，"
                                            f"需解释={e.get('explanation_required')}")

    st.subheader("数据完整性与验证样本优先级（只读）")
    st.caption(
        "只读汇总数据覆盖缺口、同类组可靠性、净值新鲜度与快照样本不足；"
        "不自动补数、不写库。")
    if st.button("读取数据完整性优先级", key="entry_completeness_btn"):
        try:
            prio = build_data_completeness_priorities(
                db_module.settings.database_path,
                history_dir=default_snapshot_dir())
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"数据完整性优先级读取失败：{type(exc).__name__}: {exc}")
        else:
            pc = prio.get("priority_counts") or {}
            cols = st.columns(3)
            cols[0].metric("P1", pc.get("P1", 0))
            cols[1].metric("P2", pc.get("P2", 0))
            cols[2].metric("P3", pc.get("P3", 0))
            for item in prio.get("items") or []:
                st.markdown(
                    f"- **[{item.get('priority')}] {item.get('title')}**"
                    f"（`{item.get('item_id')}`）：{item.get('detail')}；"
                    f"下一步：{item.get('next_action')}")
            st.caption(
                f"as_of_date={prio.get('as_of_date')}；"
                "仅只读优先级，不自动写入正式库。")

    st.subheader("正式决策就绪度（只读）")
    st.caption(
        "只读检查门禁、数据新鲜度、验证样本、快照稳定性、同类组可靠性与数据完整性；"
        "不打开门禁、不写库、不构成正式投资建议。")
    if st.button("读取正式决策就绪度", key="entry_formal_readiness_btn"):
        try:
            readiness = build_formal_readiness(
                db_module.settings.database_path,
                history_dir=default_snapshot_dir())
        except Exception as exc:  # noqa: BLE001 - 页面需显示可理解错误
            st.error(f"正式决策就绪度审计失败：{type(exc).__name__}: {exc}")
        else:
            st.markdown(
                f"**当前状态：`{readiness.get('status')}`**；"
                f"ready_for_formal_investment="
                f"{readiness.get('ready_for_formal_investment')}；"
                f"阻塞项 {readiness.get('blocking_reason_count', 0)} 个")
            for c in readiness.get("checks") or []:
                mark = "通过" if c.get("passed") else "未通过"
                st.markdown(
                    f"- {mark} `{c.get('key')}` {c.get('title')}："
                    f"{c.get('detail')}")
            st.caption(
                f"策略版本 {readiness.get('policy_version')}；"
                "本检查不修改 app/gates.py 门禁策略。")

    st.subheader("数据与安全说明")
    st.markdown(
        "- 正式数据库 `data/fund_agent.db` 仅以只读方式打开（SQLite URI `?mode=ro`），不写入净值、费率、分红或组合表。\n"
        "- 数据缺失、费率缺失或规则缺失时系统会明确提示或阻断（fail-closed），不伪造数据、不填 0。\n"
        "- 所有页面与 API 输出均带 `research_only=True`、`is_formal_advice=False` 标识；三项业务门禁保持关闭。\n"
        "- 原每日 23:00 前瞻观察定时任务已删除；当前前瞻观察仅通过手动运行 runner 采集，页面与 API 只读。"
    )
    st.caption("阶段 3B-47 · 本页为只读导航与按需只读摘要，不写数据库；原 23:00 定时任务已删除。")


if __name__ == "__main__":
    main()
