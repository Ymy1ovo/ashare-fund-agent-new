"""阶段 3B-19：历史研究日报查看与对比（Streamlit 只读研究沙盒）。"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.fund_research_workbench.daily_report import (  # noqa: E402
    render_daily_report_markdown,
)
from app.fund_research_workbench.daily_report_history import (  # noqa: E402
    compare_daily_reports, list_daily_reports, load_daily_report,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402

SANDBOX_NOTICE = "研究沙盒：仅用于历史日报查看与对比，不构成任何正式投资建议；三项业务门禁当前关闭"


def default_history_dir() -> Path:
    return PROJECT_ROOT / "reports" / "daily_research"


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def history_dataframe(entries: list[dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for e in entries:
        d = e.get("data_summary") or {}
        f = e.get("forward_summary") or {}
        rows.append({
            "报告日期": e.get("report_date"),
            "生成时间": e.get("generated_at"),
            "有效": e.get("valid"),
            "净值条数": d.get("nav_rows_count"),
            "报告日净值条数": d.get("nav_rows_on_report_date"),
            "前瞻观察数": f.get("forward_observations"),
            "报告日新增": f.get("new_observations_on_report_date"),
            "最新前瞻净值": f.get("latest_forward_nav_date"),
            "滞后天数": f.get("lag_days"),
            "含Markdown": e.get("has_markdown"),
            "错误": e.get("error"),
        })
    return pd.DataFrame(rows)


def comparison_frames(cmp: dict[str, Any]) -> tuple[pd.DataFrame, pd.DataFrame]:
    def frame(changes: dict[str, Any]) -> pd.DataFrame:
        return pd.DataFrame([
            {"字段": k, "A": v.get("a"), "B": v.get("b"), "变化": v.get("delta")}
            for k, v in changes.items()
        ])
    return frame(cmp.get("data_changes") or {}), frame(
        cmp.get("forward_changes") or {})


def main() -> None:
    st.set_page_config(page_title="历史研究日报（研究沙盒）", page_icon="🗂️",
                       layout="wide")
    gates = report_gate_dict()
    st.title("历史研究日报查看与对比（研究沙盒）")
    st.caption("研究沙盒：仅用于历史日报查看与对比，不构成任何正式投资建议；不生成申赎操作指引。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "仅只读扫描指定目录，不写入数据库，不覆盖既有日报。")
    hist_dir = st.text_input(
        "历史日报目录（只读）", value=str(default_history_dir()), key="drh_dir")
    if st.button("加载历史列表", key="drh_load"):
        try:
            entries = list_daily_reports(Path(hist_dir), allow_missing=True)
        except (WorkbenchDataError, OSError) as exc:
            st.error(f"历史列表加载失败：{type(exc).__name__}: {exc}")
            entries = []
        if not entries:
            st.info("该目录暂无历史日报（或目录不存在）。")
        else:
            st.dataframe(history_dataframe(entries), use_container_width=True)
            valid_dates = [e["report_date"] for e in entries if e.get("valid")]
            if valid_dates:
                view_day = st.selectbox("查看报告日期", valid_dates, key="drh_view_day")
                if st.button("查看所选日报", key="drh_view"):
                    try:
                        payload = load_daily_report(Path(hist_dir), view_day)
                        st.markdown(render_daily_report_markdown(payload))
                    except (WorkbenchDataError, OSError) as exc:
                        st.error(f"日报读取失败：{type(exc).__name__}: {exc}")
                if len(valid_dates) >= 2:
                    col_a, col_b = st.columns(2)
                    with col_a:
                        date_a = st.selectbox("对比日期 A", valid_dates, key="drh_cmp_a")
                    with col_b:
                        date_b = st.selectbox("对比日期 B", valid_dates,
                                              index=min(1, len(valid_dates) - 1),
                                              key="drh_cmp_b")
                    if st.button("对比两份日报", key="drh_cmp"):
                        try:
                            cmp = compare_daily_reports(Path(hist_dir), date_a, date_b)
                            st.subheader("数据摘要变化")
                            data_df, fwd_df = comparison_frames(cmp)
                            st.dataframe(data_df, use_container_width=True)
                            st.subheader("前瞻摘要变化")
                            st.dataframe(fwd_df, use_container_width=True)
                        except (WorkbenchDataError, OSError) as exc:
                            st.error(f"日报对比失败：{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
