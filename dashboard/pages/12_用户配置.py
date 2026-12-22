"""阶段 3B-22：用户参数配置页面（Streamlit 研究沙盒；仅写独立配置目录）。"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.gates import report_gate_dict  # noqa: E402
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.user_config import (  # noqa: E402
    USER_CONFIG_NOTE, VALID_RISK_PREFERENCES, UserConfig, list_config_history,
    load_user_config, save_user_config, validate_user_config,
)

SANDBOX_NOTICE = "研究沙盒：用户配置仅用于研究参数默认值，不构成任何正式投资建议；三项业务门禁当前关闭"


def default_config_dir() -> Path:
    return PROJECT_ROOT / "data" / "user_config"


def gate_banner_text(gates: dict[str, Any]) -> str:
    def word(key: str) -> str:
        return "开启" if gates.get(key) else "关闭"
    return (
        f"{SANDBOX_NOTICE}（门禁状态：回测执行={word('ready_for_backtest')}，"
        f"正式排名={word('ready_for_formal_ranking')}，"
        f"基准可复现={word('benchmark_fully_reproducible')}）"
    )


def parse_watchlist_text(text: str | None) -> list[str]:
    if text is None or not str(text).strip():
        return []
    parts = [p.strip() for p in re.split(r"[,，\s]+", str(text)) if p.strip()]
    return parts


def config_from_form_inputs(
    *,
    risk_preference: str,
    investment_horizon_years: float,
    max_acceptable_drawdown: float,
    watchlist_text: str,
    max_single_fund_weight: float,
    max_top3_weight: float,
    max_cash_weight: float,
    max_drawdown_warn: float,
    max_volatility_warn: float,
    max_stale_days: int,
    deviation_tolerance: float,
    note: str = "",
) -> dict[str, Any]:
    """把页面表单输入组装并校验为用户配置 dict。"""
    return validate_user_config({
        "risk_preference": risk_preference,
        "investment_horizon_years": investment_horizon_years,
        "max_acceptable_drawdown": max_acceptable_drawdown,
        "watchlist": parse_watchlist_text(watchlist_text),
        "max_single_fund_weight": max_single_fund_weight,
        "max_top3_weight": max_top3_weight,
        "max_cash_weight": max_cash_weight,
        "max_drawdown_warn": max_drawdown_warn,
        "max_volatility_warn": max_volatility_warn,
        "max_stale_days": max_stale_days,
        "deviation_tolerance": deviation_tolerance,
        "note": note,
    })


def save_from_form(config_dir: Path | str, **form: Any) -> dict[str, Any]:
    cfg = config_from_form_inputs(**form)
    return save_user_config(config_dir, cfg, note=form.get("note", ""))


def main() -> None:
    st.set_page_config(page_title="用户参数配置（研究沙盒）", page_icon="⚙️",
                       layout="wide")
    gates = report_gate_dict()
    st.title("用户参数配置（研究沙盒）")
    st.caption("研究沙盒：用户配置仅用于研究参数默认值，不构成任何正式投资建议；不生成申赎操作指引。")
    st.warning(gate_banner_text(gates))
    st.caption(
        "研究沙盒标识：research_only=True，is_formal_advice=False；"
        "配置仅写入独立用户配置目录（current.json + history.jsonl），不写入正式数据库。")
    config_dir = default_config_dir()
    current = None
    history: list[dict[str, Any]] = []
    try:
        current = load_user_config(config_dir)
        history = list_config_history(config_dir)
    except WorkbenchDataError as exc:
        st.error(f"用户配置读取失败：{type(exc).__name__}: {exc}")
    if current:
        st.subheader("当前配置")
        st.json(current)
    else:
        st.info("尚未保存用户配置，以下表单使用默认值。")
    defaults = dict(current["config"]) if current else UserConfig().to_dict()
    if history:
        st.subheader("配置历史")
        st.dataframe(pd.DataFrame([
            {"保存时间": h["saved_at"], "风险偏好": h["config"]["risk_preference"],
             "投资期限(年)": h["config"]["investment_horizon_years"],
             "可接受回撤": h["config"]["max_acceptable_drawdown"],
             "自选基金": ",".join(h["config"]["watchlist"]), "备注": h["note"]}
            for h in history
        ]), use_container_width=True)
    col_a, col_b = st.columns(2)
    with col_a:
        risk_pref = st.selectbox(
            "风险偏好", list(VALID_RISK_PREFERENCES),
            index=list(VALID_RISK_PREFERENCES).index(defaults["risk_preference"]),
            key="uc_risk")
        horizon = st.number_input(
            "投资期限（年）", min_value=0.5, max_value=50.0,
            value=float(defaults["investment_horizon_years"]), step=0.5,
            key="uc_horizon")
        max_dd = st.number_input(
            "可接受最大回撤", min_value=0.01, max_value=1.0,
            value=float(defaults["max_acceptable_drawdown"]), step=0.05,
            key="uc_max_dd")
        watchlist_text = st.text_input(
            "自选基金代码（逗号分隔，6 位数字）",
            value=",".join(defaults.get("watchlist") or []), key="uc_watchlist")
        note = st.text_input("备注（可选）", value=defaults.get("note", ""), key="uc_note")
    with col_b:
        max_single = st.number_input(
            "风险预警：单基金权重上限", min_value=0.01, max_value=1.0,
            value=float(defaults["max_single_fund_weight"]), step=0.05, key="uc_single")
        max_top3 = st.number_input(
            "风险预警：前三大权重上限", min_value=0.01, max_value=1.0,
            value=float(defaults["max_top3_weight"]), step=0.05, key="uc_top3")
        max_cash = st.number_input(
            "风险预警：现金比例上限", min_value=0.0, max_value=1.0,
            value=float(defaults["max_cash_weight"]), step=0.05, key="uc_cash")
        max_vol = st.number_input(
            "风险预警：年化波动率阈值", min_value=0.01, max_value=2.0,
            value=float(defaults["max_volatility_warn"]), step=0.05, key="uc_vol")
        max_stale = st.number_input(
            "风险预警：净值滞后天数阈值", min_value=0, value=int(defaults["max_stale_days"]),
            step=1, key="uc_stale")
        tol = st.number_input(
            "风险预警：目标偏离容差", min_value=0.001, max_value=1.0,
            value=float(defaults["deviation_tolerance"]), step=0.01, key="uc_tol")
    if st.button("保存配置", key="uc_save"):
        try:
            entry = save_from_form(
                config_dir,
                risk_preference=risk_pref,
                investment_horizon_years=float(horizon),
                max_acceptable_drawdown=float(max_dd),
                watchlist_text=watchlist_text,
                max_single_fund_weight=float(max_single),
                max_top3_weight=float(max_top3),
                max_cash_weight=float(max_cash),
                max_drawdown_warn=float(defaults["max_drawdown_warn"]),
                max_volatility_warn=float(max_vol),
                max_stale_days=int(max_stale),
                deviation_tolerance=float(tol),
                note=note)
        except (WorkbenchDataError, ValueError, OSError) as exc:
            st.error(f"配置保存失败：{type(exc).__name__}: {exc}")
            return
        st.success("配置已保存到独立用户配置目录（未写入正式数据库）。")
        st.json(entry)
    st.caption(USER_CONFIG_NOTE)


if __name__ == "__main__":
    main()
