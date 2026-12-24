"""阶段 3B-18：场外基金每日研究日报（Streamlit 只读研究沙盒）。"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.fund_research_workbench.daily_report import (  # noqa: E402
    build_daily_research_report, export_daily_report,
    render_daily_report_markdown,
)
from app.fund_research_workbench.data_access_ro import (  # noqa: E402
    WorkbenchDataError, database_path,
)

SANDBOX_NOTICE = "研究沙盒：仅用于历史数据与前瞻观察记录汇总，不构成任何正式投资建议；三项业务门禁当前关闭"


def default_forward_root() -> Path:
    return PROJECT_ROOT / "data" / "forward_observation"


def default_history_dir() -> Path:
    return PROJECT_ROOT / "reports" / "daily_research"


def gate_banner_text(gates: dict) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def main() -> None:
    st.set_page_config(page_title="每日基金研究日报（研究沙盒）", page_icon="📰",
                       layout="wide")
    gates = report_gate_dict()
    st.title("场外基金每日研究日报（研究沙盒）")
    st.caption("研究沙盒：仅用于历史数据与前瞻观察记录汇总，不构成任何正式投资建议；不生成申赎操作指引。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "数据库以 SQLite URI ?mode=ro 只读打开，不写入正式库。")
    col_a, col_b = st.columns(2)
    with col_a:
        report_day = st.date_input("报告日期", value=date.today(), key="dr_date")
    with col_b:
        forward_root = st.text_input(
            "前瞻观察目录（只读）", value=str(default_forward_root()),
            key="dr_forward")
    decision_codes = st.text_input(
        "可选：研究判断代码（1 只单基金，或 2-10 只同组代码，逗号分隔）",
        value="", key="dr_decision_codes")
    decision_peer_key = st.text_input(
        "可选：或输入同类组 peer_key（如 active_equity|中证800，自动整组判断；与上方代码二选一）",
        value="", key="dr_decision_peer_key")
    archive_history = st.checkbox(
        "同时归档到历史日报目录 reports/daily_research（拒绝覆盖）",
        value=False, key="dr_archive_history")
    if st.button("生成每日研究日报", key="dr_run"):
        try:
            payload = build_daily_research_report(
                database_path(), report_date=report_day.isoformat(),
                forward_root=Path(forward_root), require_forward=False,
                decision_codes=decision_codes,
                decision_peer_key=decision_peer_key)
            md_text = render_daily_report_markdown(payload)
            json_text = json.dumps(payload, ensure_ascii=False, indent=2,
                                   allow_nan=False)
        except (WorkbenchDataError, ValueError, OSError) as exc:
            st.error(f"日报生成失败：{type(exc).__name__}: {exc}")
            return
        if archive_history:
            try:
                archived = export_daily_report(payload, default_history_dir())
            except (FileExistsError, WorkbenchDataError, OSError, ValueError) as exc:
                st.error(f"日报归档失败：{type(exc).__name__}: {exc}")
            else:
                st.success(
                    "已归档：" + "；".join(str(p) for p in archived.values()))
        ds = payload.get("decision_summary")
        if isinstance(ds, dict) and ds.get("status") not in ("found", "ok"):
            st.warning(
                f"研究判断摘要未生成：{ds.get('status')} —— {ds.get('reason')}")
        st.markdown(md_text)
        st.download_button(
            "下载 Markdown 日报", data=md_text,
            file_name=f"daily_research_report_{report_day.isoformat()}.md",
            mime="text/markdown", key="dr_dl_md")
        st.download_button(
            "下载 JSON 日报", data=json_text,
            file_name=f"daily_research_report_{report_day.isoformat()}.json",
            mime="application/json", key="dr_dl_json")


if __name__ == "__main__":
    main()
