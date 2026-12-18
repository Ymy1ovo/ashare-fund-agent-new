"""阶段 3B-9.20：场外基金组合分析工作台（Streamlit）。

只读取/维护本地组合表；不执行迁移、不调用 init_db、不连接支付宝、
不生成买卖/申赎指令。组合历史收益为静态权重回溯，不代表真实账户收益。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.portfolio import analysis as PA  # noqa: E402
from app.portfolio import dashboard_service as DS  # noqa: E402
from app.portfolio import store as PS  # noqa: E402
from app.portfolio.migration import (  # noqa: E402
    PortfolioSchemaMissingError,
)

st.set_page_config(page_title="场外基金组合分析工作台", page_icon="💼", layout="wide")


# ---------------------------------------------------------------- 状态与提示
def _flash(message: str, kind: str = "success") -> None:
    st.session_state.setdefault("_pf_flashes", []).append((kind, message))


def _show_flashes() -> None:
    for kind, message in st.session_state.pop("_pf_flashes", []):
        getattr(st, kind, st.info)(message)


def _safe_load(label: str, fn, *args, **kwargs):
    """加载分析结果；数据/业务错误返回 None 并在页面显示可理解错误。"""
    try:
        return fn(*args, **kwargs)
    except PortfolioSchemaMissingError as exc:
        st.warning("组合数据库表尚未初始化：" + str(exc))
    except PS.PortfolioValidationError as exc:
        st.error(f"{label}参数不合法：{exc}")
    except PS.PortfolioNotFoundError as exc:
        st.error(f"{label}记录不存在：{exc}")
    except Exception as exc:  # noqa: BLE001 - 页面需要展示可理解错误而非崩溃
        st.error(f"{label}加载失败：{type(exc).__name__}: {exc}")
    return None


def _to_float_or_none(text: str | None) -> float | None:
    if text is None:
        return None
    text = str(text).strip()
    if not text:
        return None
    return float(text)


def _blank_or_text(text: str | None) -> str | None:
    if text is None:
        return None
    text = str(text).strip()
    return text or None


db_path = DS.database_path()
st.title("场外基金组合分析工作台")
st.caption(
    "投资研究辅助，不是自动投资系统。组合收益为静态权重回溯，不代表真实账户历史收益；"
    "不接入支付宝、不生成买卖/申赎指令；不构成投资建议，不展示或包装暂定评分为正式排名。"
)
_show_flashes()

# ---------------------------------------------------------------- 安全加载组合列表
try:
    portfolios = PS.list_portfolios(db_path)
except PortfolioSchemaMissingError:
    st.warning("组合数据库表尚未初始化，当前无法使用组合工作台。")
    st.info(
        "组合表不会自动创建。需要经过独立授权的迁移流程，由操作者备份数据库后显式执行：\n\n"
        "`python -m app.portfolio.migration_cli --check --db <数据库路径>`（只读检查）\n\n"
        "`python -m app.portfolio.migration_cli --apply --db <临时数据库路径>`"
        "（必须先备份并验证，本阶段禁止对正式数据库执行迁移）"
    )
    st.caption(
        "本页面不会调用迁移 CLI 或 init_db，不会修改数据库结构；"
        "正式基金主数据和净值只读。"
    )
    st.stop()
except Exception as exc:  # noqa: BLE001
    st.error(f"组合列表加载失败：{type(exc).__name__}: {exc}")
    st.stop()

st.divider()

# ---------------------------------------------------------------- 1. 组合管理
st.subheader("1. 组合管理")
if not portfolios:
    st.info("还没有组合。请先在下方创建第一个研究组合，然后录入或导入持仓。")
else:
    names = {p["portfolio_id"]: f"#{p['portfolio_id']} · {p['portfolio_name']}" for p in portfolios}
    if st.session_state.get("pf_portfolio_selector") not in names:
        st.session_state["pf_portfolio_selector"] = next(iter(names))
    selected_id = st.selectbox(
        "选择当前组合", list(names), format_func=lambda i: names[i],
        key="pf_portfolio_selector")
    portfolio = next(p for p in portfolios if p["portfolio_id"] == selected_id)
    try:
        holdings_now = PS.list_holdings(selected_id, db_path=db_path)
    except Exception as exc:  # noqa: BLE001
        st.error(f"持仓加载失败：{type(exc).__name__}: {exc}")
        holdings_now = []
    info_cols = st.columns(4)
    info_cols[0].metric("组合 ID", selected_id)
    info_cols[1].metric("币种", portfolio.get("currency") or "未知")
    info_cols[2].metric("持仓数量", len(holdings_now))
    info_cols[3].metric("组合名称", portfolio.get("portfolio_name") or "—")
    st.caption(
        f"创建时间：{portfolio.get('created_at') or '未知'}；"
        f"更新时间：{portfolio.get('updated_at') or '未知'}"
    )
    with st.expander("修改组合名称和币种", expanded=False):
        with st.form("pf_update_portfolio_form"):
            new_name = st.text_input("组合名称", value=portfolio.get("portfolio_name") or "",
                                     key="pf_update_name")
            new_currency = st.text_input("币种（3 位字母，如 CNY）",
                                         value=portfolio.get("currency") or "CNY",
                                         key="pf_update_currency")
            submit_update = st.form_submit_button("保存修改", key="pf_update_submit")
        if submit_update:
            try:
                PS.update_portfolio(selected_id, {
                    "portfolio_name": new_name, "currency": new_currency,
                }, db_path=db_path)
                _flash("组合名称/币种已更新")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"更新失败：{exc}")

    # 删除组合二次确认
    if st.session_state.get("pf_confirm_delete_portfolio") == selected_id:
        st.warning(
            f"确认删除组合 #{selected_id}「{portfolio.get('portfolio_name')}」？"
            "其当前持仓与历史快照也将一并删除，此操作不可撤销。")
        c1, c2 = st.columns(2)
        if c1.button("确认删除组合（不可撤销）", key="pf_confirm_delete_portfolio_yes"):
            try:
                PS.delete_portfolio(selected_id, db_path=db_path)
                st.session_state.pop("pf_portfolio_selector", None)
                st.session_state.pop("pf_confirm_delete_portfolio", None)
                _flash("组合已删除")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"删除失败：{exc}")
        if c2.button("取消删除组合", key="pf_confirm_delete_portfolio_no"):
            st.session_state.pop("pf_confirm_delete_portfolio", None)
            st.rerun()
    else:
        if st.button("删除当前组合", key="pf_ask_delete_portfolio"):
            st.session_state["pf_confirm_delete_portfolio"] = selected_id
            st.rerun()

with st.expander("新建组合", expanded=not portfolios):
    with st.form("pf_create_portfolio_form"):
        create_name = st.text_input("新组合名称", key="pf_create_name")
        create_currency = st.text_input("币种", value="CNY", key="pf_create_currency")
        submit_create = st.form_submit_button("创建组合", key="pf_create_submit")
    if submit_create:
        try:
            created = PS.create_portfolio({
                "portfolio_name": create_name, "currency": create_currency,
            }, db_path=db_path)
            st.session_state["pf_portfolio_selector"] = created["portfolio_id"]
            _flash(f"已创建组合 #{created['portfolio_id']}「{created['portfolio_name']}」")
            st.rerun()
        except Exception as exc:  # noqa: BLE001
            st.error(f"创建失败：{exc}")

if not portfolios:
    st.stop()

# 当前组合重新读取（创建后可能刚刷新）
try:
    holdings_now = PS.list_holdings(selected_id, db_path=db_path)
    portfolio = PS.get_portfolio(selected_id, db_path=db_path, include_holdings=False)
except Exception as exc:  # noqa: BLE001
    st.error(f"组合读取失败：{type(exc).__name__}: {exc}")
    st.stop()

# 快照列表（用于分析视角选择）
try:
    snapshots = PS.list_snapshots(selected_id, db_path=db_path)
except Exception as exc:  # noqa: BLE001
    snapshots = []
    st.warning(f"历史快照加载失败：{type(exc).__name__}: {exc}")

st.divider()

# 分析视角：当前持仓 vs 历史快照
view_options = ["current"] + [f"snap:{s['snapshot_id']}" for s in snapshots]
view_labels = {"current": "当前持仓（非历史快照）"}
for s in snapshots:
    view_labels[f"snap:{s['snapshot_id']}"] = (
        f"历史快照 #{s['snapshot_id']} · {s['snapshot_date']} · {s['holding_count']} 条持仓")
if st.session_state.get("pf_view_selector") not in view_options:
    st.session_state["pf_view_selector"] = "current"
view_choice = st.selectbox(
    "分析视角（概览/收益风险/相关性/压力测试的数据源）", view_options,
    format_func=lambda v: view_labels[v], key="pf_view_selector")
view_snapshot_id = None if view_choice == "current" else int(view_choice.split(":")[1])
if view_snapshot_id is not None:
    st.info(
        f"当前使用历史快照 #{view_snapshot_id} 的持仓权重做分析；"
        "历史快照权重回溯仍不是完整真实账户收益，不等于当前持仓。")

# ---------------------------------------------------------------- 2. 持仓录入
st.subheader("2. 持仓录入与当前持仓")
st.caption(
    "份额代码可留空（引擎按主数据默认份额解析）；基金代码 6 位数字但主数据不存在的记录会保留并标记未匹配，"
    "不会自动猜测名称。金额/份额不能为负，成本净值需大于 0，赎回费率用 0-1 小数。")

with st.expander("A. 页面表单录入持仓", expanded=len(holdings_now) == 0):
    with st.form("pf_add_holding_form"):
        c1, c2, c3 = st.columns(3)
        h_code = c1.text_input("基金代码（必填）", key="pf_h_fund_code")
        h_name = c2.text_input("基金名称（可选）", key="pf_h_fund_name")
        h_share = c3.text_input("份额代码（可选）", key="pf_h_share_code")
        c4, c5, c6 = st.columns(3)
        h_shares = c4.text_input("持有份额", key="pf_h_shares")
        h_mv = c5.text_input("当前市值（元）", key="pf_h_market_value")
        h_cost = c6.text_input("持仓成本金额（元）", key="pf_h_cost_amount")
        c7, c8, c9 = st.columns(3)
        h_cost_nav = c7.text_input("成本净值（可选）", key="pf_h_cost_nav")
        h_pdate = c8.text_input("买入日期（YYYY-MM-DD，可选）", key="pf_h_purchase_date")
        h_fee = c9.text_input("赎回费率（0-1，可选）", key="pf_h_redeem_fee_rate")
        submit_add = st.form_submit_button("添加持仓", key="pf_add_holding_submit")
    if submit_add:
        try:
            payload = {
                "fund_code": h_code, "fund_name": _blank_or_text(h_name),
                "share_code": _blank_or_text(h_share),
                "shares": _to_float_or_none(h_shares),
                "market_value": _to_float_or_none(h_mv),
                "cost_amount": _to_float_or_none(h_cost),
                "cost_nav": _to_float_or_none(h_cost_nav),
                "purchase_date": _blank_or_text(h_pdate),
                "redeem_fee_rate": _to_float_or_none(h_fee),
            }
            added = PS.add_holding(selected_id, payload, db_path=db_path)
            _flash(f"已添加持仓 #{added['holding_id']} {added['fund_code']}（匹配状态：{added['match_status']}）")
            st.rerun()
        except ValueError as exc:
            st.error(f"添加失败：{exc}")
        except Exception as exc:  # noqa: BLE001
            st.error(f"添加失败：{type(exc).__name__}: {exc}")

with st.expander("B. CSV 批量导入（先预览，再确认提交）", expanded=False):
    st.caption("CSV 表头（UTF-8，第一行）：" + ",".join(DS.CSV_COLUMNS))
    st.download_button(
        "下载 CSV 模板", data=DS.csv_template_bytes(),
        file_name=DS.CSV_TEMPLATE_NAME, mime="text/csv", key="pf_csv_template_download")
    with st.expander("CSV 各列说明"):
        st.dataframe(pd.DataFrame([
            {"列名": k, "说明": v} for k, v in DS.CSV_COLUMN_LABELS.items()
        ]), width="stretch", hide_index=True)
    uploaded = st.file_uploader(
        "上传持仓 CSV", type=["csv"], key="pf_csv_uploader")
    parsed = None
    if uploaded is not None:
        raw_bytes = uploaded.getvalue()
        parsed = _safe_load("CSV 解析", DS.parse_holdings_csv, raw_bytes, db_path)
    if parsed is not None:
        st.caption(f"文件：{uploaded.name}；识别到 {parsed.get('total_rows', 0)} 条数据行")
        if parsed.get("header_error"):
            st.error("CSV 表头错误：" + parsed["header_error"])
        errors = parsed.get("errors") or []
        if errors:
            st.error(f"发现 {len(errors)} 个错误；存在错误行时不允许导入（不会静默忽略任何错误行）。")
            st.dataframe(DS.errors_frame(errors), width="stretch", hide_index=True)
        rows = parsed.get("rows") or []
        if rows:
            st.markdown("**待导入预览（校验通过的行）**")
            st.dataframe(DS.preview_frame(rows), width="stretch", hide_index=True)
            unmatched = [r for r in rows if r.get("match_status") != "matched"]
            if unmatched:
                st.warning(
                    "预览中存在主数据未完全匹配的持仓（不会猜测名称/份额）："
                    + "；".join(f"{r['fund_code']}→{r['match_status']}" for r in unmatched))
        if not errors and rows and not parsed.get("header_error"):
            if st.button(f"确认导入 {len(rows)} 条持仓（原子提交）", key="pf_csv_confirm_import"):
                try:
                    payloads = parsed.get("payloads") or []
                    result = PS.import_holdings(selected_id, payloads, db_path=db_path)
                    _flash(f"CSV 批量导入成功：{result['imported_count']} 条（全部原子写入）")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.error(f"批量导入失败（整批未写入）：{exc}")
        elif not rows and not errors and not parsed.get("header_error"):
            st.info("CSV 没有数据行。")

st.markdown("**当前持仓明细**")
if not holdings_now:
    st.info("当前组合还没有持仓。可使用上方表单或 CSV 模板录入。")
else:
    display_rows = []
    for h in holdings_now:
        matched = h.get("match_status") == "matched"
        display_rows.append({
            "持仓ID": h.get("holding_id"),
            "基金代码": h.get("fund_code"),
            "基金名称": h.get("fund_name"),
            "份额代码": h.get("share_code") or "",
            "持有份额": h.get("shares"),
            "当前市值": h.get("market_value"),
            "成本金额": h.get("cost_amount"),
            "成本净值": h.get("cost_nav"),
            "买入日期": h.get("purchase_date") or "",
            "赎回费率": h.get("redeem_fee_rate"),
            "主数据匹配状态": "已匹配" if matched else f"未完全匹配（{h.get('match_status')}）",
            "匹配说明": h.get("match_reason") or "",
        })
    st.dataframe(pd.DataFrame(display_rows), width="stretch", hide_index=True)
    unmatched_now = [h for h in holdings_now if h.get("match_status") != "matched"]
    if unmatched_now:
        st.warning(
            f"有 {len(unmatched_now)} 条持仓主数据未完全匹配（未匹配基金不会自动猜测名称/份额，"
            "相关历史分析会降级并披露）：" +
            "；".join(f"{h['fund_code']}→{h.get('match_status')}" for h in unmatched_now))
    for h in holdings_now:
        hid = h["holding_id"]
        title = f"持仓 #{hid} · {h.get('fund_code')} {h.get('fund_name') or ''}"
        with st.expander(title, expanded=False):
            with st.form(f"pf_edit_holding_form_{hid}"):
                e1, e2, e3 = st.columns(3)
                e_code = e1.text_input("基金代码", value=h.get("fund_code") or "",
                                       key=f"pf_edit_code_{hid}")
                e_name = e2.text_input("基金名称（留空=使用主数据名称）",
                                       value=h.get("fund_name") or "",
                                       key=f"pf_edit_name_{hid}")
                e_share = e3.text_input("份额代码", value=h.get("share_code") or "",
                                        key=f"pf_edit_share_{hid}")
                e4, e5, e6 = st.columns(3)
                e_shares = e4.text_input(
                    "持有份额", value="" if h.get("shares") is None else str(h.get("shares")),
                    key=f"pf_edit_shares_{hid}")
                e_mv = e5.text_input(
                    "当前市值（元）", value="" if h.get("market_value") is None else str(h.get("market_value")),
                    key=f"pf_edit_mv_{hid}")
                e_cost = e6.text_input(
                    "持仓成本金额（元）", value="" if h.get("cost_amount") is None else str(h.get("cost_amount")),
                    key=f"pf_edit_cost_{hid}")
                e7, e8, e9 = st.columns(3)
                e_nav = e7.text_input(
                    "成本净值", value="" if h.get("cost_nav") is None else str(h.get("cost_nav")),
                    key=f"pf_edit_nav_{hid}")
                e_pdate = e8.text_input(
                    "买入日期", value=h.get("purchase_date") or "",
                    key=f"pf_edit_pdate_{hid}")
                e_fee = e9.text_input(
                    "赎回费率", value="" if h.get("redeem_fee_rate") is None else str(h.get("redeem_fee_rate")),
                    key=f"pf_edit_fee_{hid}")
                save_edit = st.form_submit_button("保存持仓修改", key=f"pf_edit_submit_{hid}")
            if save_edit:
                try:
                    PS.update_holding(selected_id, hid, {
                        "fund_code": e_code, "fund_name": _blank_or_text(e_name),
                        "share_code": _blank_or_text(e_share),
                        "shares": _to_float_or_none(e_shares),
                        "market_value": _to_float_or_none(e_mv),
                        "cost_amount": _to_float_or_none(e_cost),
                        "cost_nav": _to_float_or_none(e_nav),
                        "purchase_date": _blank_or_text(e_pdate),
                        "redeem_fee_rate": _to_float_or_none(e_fee),
                    }, db_path=db_path)
                    _flash(f"持仓 #{hid} 已更新")
                    st.rerun()
                except ValueError as exc:
                    st.error(f"持仓 #{hid} 更新失败：{exc}")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"持仓 #{hid} 更新失败：{type(exc).__name__}: {exc}")
            if st.session_state.get("pf_confirm_delete_holding") == hid:
                st.warning(f"确认删除持仓 #{hid}（{h.get('fund_code')}）？此操作不可撤销。")
                d1, d2 = st.columns(2)
                if d1.button("确认删除持仓", key=f"pf_confirm_delete_holding_yes_{hid}"):
                    try:
                        PS.delete_holding(selected_id, hid, db_path=db_path)
                        st.session_state.pop("pf_confirm_delete_holding", None)
                        _flash(f"持仓 #{hid} 已删除")
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"删除失败：{exc}")
                if d2.button("取消", key=f"pf_confirm_delete_holding_no_{hid}"):
                    st.session_state.pop("pf_confirm_delete_holding", None)
                    st.rerun()
            else:
                if st.button("删除该持仓", key=f"pf_ask_delete_holding_{hid}"):
                    st.session_state["pf_confirm_delete_holding"] = hid
                    st.rerun()

st.divider()

# ---------------------------------------------------------------- 3. 组合概览
st.subheader("3. 组合概览")
structure = _safe_load("组合结构", PA.analyze_structure, selected_id, db_path,
                       snapshot_id=view_snapshot_id)
if structure is None:
    st.info("组合结构暂不可用。")
else:
    if not structure.get("weights_complete"):
        st.warning(
            "持仓市值不完整或合计为 0：不能假装组合总市值/权重完整。"
            + (" 原因：" + str(structure.get("weight_reason")) if structure.get("weight_reason") else "")
            + (" 缺少市值的持仓ID：" + str(structure.get("missing_market_value_holding_ids"))
               if structure.get("missing_market_value_holding_ids") else ""))
    cols = st.columns(4)
    cols[0].metric("组合总市值（元）",
                   DS.fmt_money(structure.get("total_market_value")))
    cols[1].metric("已知市值合计（元）",
                   DS.fmt_money(structure.get("known_market_value")))
    if structure.get("weights_complete"):
        coverage_text = "100.00%（全部持仓已录入市值）"
    else:
        coverage_text = "不可计算（存在缺失市值）"
    cols[2].metric("已知市值覆盖率", coverage_text)
    cols[3].metric("持仓数量", structure.get("holding_count", 0))
    cols2 = st.columns(4)
    cols2[0].metric("最大单只持仓权重", DS.fmt_pct(structure.get("max_single_weight")))
    cols2[1].metric("前三大持仓集中度", DS.fmt_pct(structure.get("top3_weight")))
    cols2[2].metric("前五大持仓集中度", DS.fmt_pct(structure.get("top5_weight")))
    cols2[3].metric("权重分母", "持仓市值合计" if structure.get("weights_complete") else "不可用")
    st.caption(
        "权重定义：单只持仓 weight = 该持仓 market_value / 全部持仓 market_value 合计；"
        f"分母={DS.fmt_money(structure.get('total_market_value')) if structure.get('weights_complete') else '数据不足'}。"
        "未知基金类型单独列为“其他无法明确分类”。")
    if structure.get("snapshot_id") is not None:
        st.info(f"当前结构来自历史快照 #{structure.get('snapshot_id')}，不是当前持仓。")
    else:
        st.caption("当前结构来自当前持仓。")
    holdings_struct = structure.get("holdings") or []
    if holdings_struct:
        weight_df = pd.DataFrame([
            {"基金": f"{h.get('fund_code')} {h.get('fund_name') or ''}（持仓#{h.get('holding_id')}）",
             "权重": h.get("weight")}
            for h in holdings_struct if h.get("weight") is not None])
        if not weight_df.empty:
            st.markdown("**单只基金权重（条形图）**")
            st.bar_chart(weight_df, x="基金", y="权重")
        st.dataframe(pd.DataFrame([
            {"持仓ID": h.get("holding_id"), "基金代码": h.get("fund_code"),
             "基金名称": h.get("fund_name"), "份额代码": h.get("resolved_share_code") or "",
             "持仓市值": h.get("market_value"), "组合权重": h.get("weight"),
             "基金类型": h.get("type_group"), "产品类别": h.get("product_class"),
             "投资子类型": h.get("investment_subtype"), "指数方向": h.get("index_scope"),
             "主数据匹配": "已匹配" if h.get("matched") else f"未匹配（{h.get('match_status')}）"}
            for h in holdings_struct]), width="stretch", hide_index=True)
    st.markdown("**基金类型分布**")
    type_df = pd.DataFrame([
        {"类型": g.get("key"), "持仓数": g.get("holding_count"),
         "市值": g.get("market_value"), "权重": g.get("weight")}
        for g in structure.get("by_type_group") or []])
    if type_df.empty:
        st.info("暂无持仓类型数据。")
    else:
        st.bar_chart(type_df.dropna(subset=["权重"]), x="类型", y="权重") if type_df["权重"].notna().any() else None
        st.dataframe(type_df, width="stretch", hide_index=True)
    with st.expander("投资子类型分布与指数/市场方向暴露"):
        subtype_df = pd.DataFrame([
            {"投资子类型": g.get("key"), "持仓数": g.get("holding_count"),
             "权重": g.get("weight")}
            for g in structure.get("by_investment_subtype") or []])
        st.dataframe(subtype_df, width="stretch", hide_index=True)
        idx_df = pd.DataFrame([
            {"指数暴露": g.get("key"), "持仓数": g.get("holding_count"),
             "权重": g.get("weight"), "证据": g.get("evidence")}
            for g in structure.get("index_exposure") or []])
        if idx_df.empty:
            st.info("当前没有可确认的指数暴露（不支持的数据暴露显示为未知，不做猜测）。")
        else:
            st.dataframe(idx_df, width="stretch", hide_index=True)
        st.caption("指数/投资方向暴露仅来自基金类型、跟踪指数、基准文本字段；"
                   "不代表底层股票持仓穿透，未知项不会猜测。")
    for item in structure.get("limitations") or []:
        st.caption("· " + str(item))

st.divider()

# ---------------------------------------------------------------- 4. 组合收益与风险
st.subheader("4. 组合收益与风险")
performance = _safe_load("组合收益风险", PA.analyze_performance, selected_id,
                         db_path, snapshot_id=view_snapshot_id)
if performance is None:
    st.info("组合收益风险暂不可用。")
else:
    if not performance.get("uses_historical_snapshots"):
        st.warning("静态权重回溯，不代表真实账户历史收益。")
    else:
        st.warning(
            "当前为历史快照权重回溯（非完整真实账户收益，仍不含交易流水/现金流）；"
            "不等同于当前持仓的真实历史表现。")
    if performance.get("status") != "ok":
        st.error("组合收益/风险数据不足：" + str(performance.get("reason") or "未知原因"))
        st.caption("数据不足时不输出虚假的低风险结论；以下指标显示为“数据不足”，不填 0。")
    mode_label = performance.get("return_mode_label") or performance.get("mode") or ""
    st.caption(f"计算模式：{mode_label}；`is_real_account_return=False`；"
               "不使用单基金评分推导组合收益/风险。")
    rets = performance.get("returns") or {}
    metric_cols = st.columns(5)
    window_items = [("近1个月", "ret_1m"), ("近3个月", "ret_3m"), ("近6个月", "ret_6m"),
                    ("近12个月", "ret_12m"), ("近36个月", "ret_36m")]
    for col, (label, key) in zip(metric_cols, window_items[:4]):
        node = rets.get(key) or {}
        value = node.get("return_value") if node.get("status") == "ok" else None
        col.metric(label, DS.fmt_pct(value))
    cols_b = st.columns(4)
    cols_b[0].metric("累计收益（回溯）", DS.fmt_pct(performance.get("cumulative_return")))
    ann = performance.get("annualized_return") or {}
    ann_val = ann.get("annualized_return", ann.get("value")) if ann.get("status") == "ok" else None
    cols_b[1].metric("年化收益（可计算时）", DS.fmt_pct(ann_val))
    risk = performance.get("risk") or {}
    vol = risk.get("volatility") or {}
    mdd = risk.get("max_drawdown") or {}
    cols_b[2].metric("年化波动率（可计算时）",
                     DS.fmt_pct(vol.get("value")) if vol.get("status") == "ok" else "数据不足")
    cols_b[3].metric("最大回撤",
                     DS.fmt_pct(mdd.get("value")) if mdd.get("status") == "ok" else "数据不足")
    cols_c = st.columns(2)
    downside = risk.get("downside_volatility") or {}
    cols_c[0].metric("下行风险（可计算时）",
                     DS.fmt_pct(downside.get("value")) if downside.get("status") == "ok" else "数据不足")
    worst = risk.get("worst_interval")
    cols_c[1].metric(
        "最差区间",
        (f"{worst.get('peak_date')} ~ {worst.get('trough_date')}，回撤 {DS.fmt_pct(worst.get('max_drawdown'))}"
         if worst else "数据不足"))
    st.caption(
        f"实际起止日期：{performance.get('actual_start_date') or '数据不足'} ~ "
        f"{performance.get('actual_end_date') or '数据不足'}；"
        f"有效净值样本数：{performance.get('sample_count', 0)}；"
        f"有效收益样本数：{performance.get('return_sample_count', '—')}")
    alignment = performance.get("date_alignment") or {}
    gaps = alignment.get("gaps_over_threshold") or []
    st.caption(
        f"日期对齐：{alignment.get('method') or '共同有效日期交集'}；"
        f"共同日期数：{alignment.get('common_date_count', '—')}；"
        f"超阈值缺口：{len(gaps) if gaps else 0} 处"
        + ("（" + "; ".join(
            str(g.get("from")) + "→" + str(g.get("to")) + "（" + str(g.get("days")) + "天）"
            for g in gaps[:3]) + "）"
           if gaps else "；不跨越超过 15 天的缺口"))
    series = performance.get("series") or []
    if series:
        st.markdown("**组合收益曲线（合成净值，起点=1.0，静态权重回溯）**")
        chart_df = pd.DataFrame(series)
        st.line_chart(chart_df, x="date", y="level")
        st.caption("纵轴为合成净值（起点 1.0）；横轴为共同有效净值日期；不是真实账户净值。")
    else:
        st.info("没有可绘制的组合收益序列（数据不足，不填 0）。")
    st.markdown("**窗口指标明细（数据日期 / 有效样本 / 缺口 / 计算方法 / 原因）**")
    detail_rows = []
    for key, node in rets.items():
        detail_rows.append({
            "指标": node.get("label") or key,
            "状态": node.get("status"),
            "收益": node.get("return_value") if node.get("status") == "ok" else None,
            "实际起始": node.get("actual_start_date") or "—",
            "实际结束": node.get("actual_end_date") or "—",
            "有效样本": node.get("sample_count"),
            "缺口天数": node.get("missing_days"),
            "计算方法": node.get("calculation_method") or "—",
            "原因": node.get("reason") or "—",
        })
    st.dataframe(pd.DataFrame(detail_rows), width="stretch", hide_index=True)
    st.markdown("**风险指标明细**")
    risk_rows = []
    for label, node in (("最大回撤", mdd), ("波动率", vol), ("下行波动率", downside)):
        risk_rows.append({
            "指标": label, "状态": node.get("status"),
            "数值": node.get("value") if node.get("status") == "ok" else None,
            "年化": node.get("annualized"),
            "降级": node.get("degraded"),
            "完整区间": node.get("complete_interval"),
            "有效样本": node.get("sample_size"),
            "原因/限制": node.get("reason") or node.get("degraded_reason")
            or node.get("annualization_blocked_reason") or "—",
        })
    st.dataframe(pd.DataFrame(risk_rows), width="stretch", hide_index=True)
    st.caption("风险指标实际采用日期：" + str(risk.get("actual_start_date") or "数据不足")
               + " ~ " + str(risk.get("actual_end_date") or "数据不足")
               + f"；数据质量状态：{risk.get('data_quality_status') or '—'}"
               + f"；计算方法：{risk.get('calculation_method') or '—'}")
    st.caption("最大回撤由组合收益序列计算，不是各基金最大回撤加权相加。")
    excluded = performance.get("excluded_funds") or []
    if excluded:
        st.warning("以下持仓无法进入组合收益/风险计算（已披露，未默默剔除）："
                   + "；".join(f"{x.get('fund_code')}:{x.get('reason')}" for x in excluded))
    for item in performance.get("limitations") or []:
        st.caption("· " + str(item))

st.divider()

# ---------------------------------------------------------------- 5. 相关性与重复暴露
st.subheader("5. 相关性与重复暴露")
st.info("收益相关性不等于底层股票持仓重叠。当前数据库没有基金底层股票持仓数据，"
        "不把相关性称为股票持仓重合率；高相关只表示历史收益走势相似。")
correlations = _safe_load("相关性", PA.analyze_correlations, selected_id,
                          db_path, snapshot_id=view_snapshot_id)
if correlations is None:
    st.info("相关性暂不可用。")
else:
    st.caption(
        f"方法：{correlations.get('method')}；最低共同有效收益样本："
        f"{correlations.get('minimum_common_samples')}；高相关阈值：|r|≥"
        f"{correlations.get('high_correlation_threshold')}；"
        f"可计算基金对 {correlations.get('valid_pair_count', 0)} / "
        f"{correlations.get('pair_count', 0)}，数据不足基金对 "
        f"{correlations.get('insufficient_pair_count', 0)}")
    if correlations.get("status") != "ok":
        st.warning("相关性数据不足：" + str(correlations.get("reason") or "没有满足条件的基金对"))
    matrix_source = {"holdings": structure.get("holdings") or [], "pairs": correlations.get("pairs") or []}
    corr_matrix, sample_matrix = DS.correlation_matrix(
        {"pairs": correlations.get("pairs") or []},
        matrix_source["holdings"])
    if corr_matrix.empty:
        st.info("没有可展示的基金对。")
    else:
        st.markdown("**基金两两收益相关系数矩阵**")
        st.dataframe(corr_matrix.round(4), width="stretch")
        st.caption("空值=数据不足/不可计算（不填 0，不当作低相关）。")
        st.markdown("**共同有效样本数矩阵**")
        st.dataframe(sample_matrix, width="stretch")
    st.markdown("**基金对明细（含不足原因）**")
    pairs_df = DS.pairs_frame(correlations)
    if pairs_df.empty:
        st.info("组合少于 2 条持仓，暂无基金对。")
    else:
        st.dataframe(pairs_df, width="stretch", hide_index=True)
        st.markdown("**高相关基金组合（|r|≥0.8）**")
        high = correlations.get("high_positive_correlation_pairs") or []
        if high:
            st.dataframe(pd.DataFrame([
                {"基金A": p.get("fund_code_a"), "基金B": p.get("fund_code_b"),
                 "相关系数": p.get("correlation"), "共同样本数": p.get("common_sample_count"),
                 "日期区间": f"{p.get('date_min')} ~ {p.get('date_max')}",
                 "说明": "高相关仅表示历史走势相似，不代表底层股票持仓重叠"}
                for p in high]), width="stretch", hide_index=True)
        else:
            st.info("没有满足 |r|≥0.8 的高相关基金对（或样本不足）。")
        insufficient = [p for p in correlations.get("pairs") or []
                        if p.get("status") != "ok"]
        if insufficient:
            st.markdown("**不可计算的相关性基金对及原因**")
            st.dataframe(pd.DataFrame([
                {"基金A": p.get("fund_code_a"), "基金B": p.get("fund_code_b"),
                 "共同样本数": p.get("common_sample_count"),
                 "原因": p.get("reason") or "数据不足"}
                for p in insufficient]), width="stretch", hide_index=True)
    st.caption("底层股票持仓重叠识别：" +
               ("未知（数据库无基金底层持仓数据，未声称识别）"
                if not correlations.get("underlying_holdings_overlap_known") else "引擎已声明"))
    for item in correlations.get("limitations") or []:
        st.caption("· " + str(item))

st.divider()

# ---------------------------------------------------------------- 6. 压力测试
st.subheader("6. 压力测试")
st.warning("压力测试是静态假设情景，不是收益预测。")
stress = _safe_load("压力测试", PA.analyze_stress_test, selected_id,
                    db_path, snapshot_id=view_snapshot_id)
if stress is None:
    st.info("压力测试暂不可用。")
else:
    if stress.get("status") != "ok":
        st.error("压力测试不可用：" + str(stress.get("reason") or "持仓权重不完整"))
    else:
        st.caption(
            f"假设基础：{stress.get('shock_basis')}；静态假设={stress.get('is_static_scenario')}；"
            f"预测={stress.get('is_prediction')}；真实压力模型={stress.get('is_real_stress_model')}。")
        single_df = DS.stress_single_frame(stress)
        if not single_df.empty:
            st.markdown("**单只基金下跌 5% / 10% / 20% 的组合影响**")
            single_show = single_df.copy()
            single_show["组合权重"] = single_show["组合权重"].map(DS.fmt_pct)
            single_show["损失金额"] = single_show["损失金额"].map(DS.fmt_money)
            single_show["影响比例"] = single_show["影响比例"].map(DS.fmt_pct)
            st.dataframe(single_show, width="stretch", hide_index=True)
        group_df = DS.stress_group_frame(stress)
        if not group_df.empty:
            st.markdown("**股票型/指数型基金同步下跌 10% 的组合影响**")
            group_show = group_df.copy()
            group_show["暴露权重"] = group_show["暴露权重"].map(DS.fmt_pct)
            group_show["暴露市值"] = group_show["暴露市值"].map(DS.fmt_money)
            group_show["损失金额"] = group_show["损失金额"].map(DS.fmt_money)
            group_show["影响比例"] = group_show["影响比例"].map(DS.fmt_pct)
            st.dataframe(group_show, width="stretch", hide_index=True)
        st.caption("分类重叠说明：" + str(stress.get("double_counting_note") or
                                          "按互斥 type_group 分组，不重复计算。"))
    for item in stress.get("limitations") or []:
        st.caption("· " + str(item))

st.divider()

# ---------------------------------------------------------------- 7. 历史快照
st.subheader("7. 历史快照")
st.caption("当前持仓与历史持仓快照物理隔离；快照创建后为只读副本，之后编辑当前持仓不会改快照。"
           "历史快照权重回溯也不是完整真实账户收益。")
with st.expander("创建当前持仓快照", expanded=False):
    with st.form("pf_create_snapshot_form"):
        snap_date = st.text_input("快照日期（YYYY-MM-DD，可留空=今天）", key="pf_snap_date")
        snap_note = st.text_input("备注（可选）", key="pf_snap_note")
        submit_snap = st.form_submit_button("创建快照", key="pf_snapshot_submit")
    if submit_snap:
        try:
            payload = {}
            if snap_date.strip():
                payload["snapshot_date"] = snap_date.strip()
            if snap_note.strip():
                payload["note"] = snap_note.strip()
            snap = PS.create_snapshot(selected_id, payload, db_path=db_path)
            _flash(f"已创建历史快照 #{snap['snapshot_id']}（{snap['snapshot_date']}，{len(snap['holdings'])} 条持仓）")
            st.rerun()
        except Exception as exc:  # noqa: BLE001
            st.error(f"创建快照失败：{exc}")

try:
    snapshots = PS.list_snapshots(selected_id, db_path=db_path)
except Exception as exc:  # noqa: BLE001
    snapshots = []
    st.error(f"快照列表加载失败：{type(exc).__name__}: {exc}")
if not snapshots:
    st.info("还没有历史快照。可在上方创建当前持仓快照；创建后可查看快照持仓结构并比较两个快照。")
else:
    snap_df = pd.DataFrame([
        {"快照ID": s["snapshot_id"], "快照日期": s["snapshot_date"],
         "持仓数": s.get("holding_count"), "备注": s.get("note") or "",
         "创建时间": s.get("created_at")}
        for s in snapshots])
    st.dataframe(snap_df, width="stretch", hide_index=True)
    snap_labels = {s["snapshot_id"]: f"#{s['snapshot_id']} · {s['snapshot_date']} · {s.get('holding_count')} 条"
                   for s in snapshots}
    if st.session_state.get("pf_snapshot_view_id") not in snap_labels:
        st.session_state["pf_snapshot_view_id"] = snapshots[-1]["snapshot_id"]
    chosen_snap_id = st.selectbox(
        "选择一个历史快照查看其持仓结构", list(snap_labels),
        format_func=lambda i: snap_labels[i], key="pf_snapshot_view_id")
    snap_full = _safe_load("快照持仓", PS.get_snapshot, chosen_snap_id, db_path=db_path)
    if snap_full is not None:
        st.markdown(f"**历史快照 #{chosen_snap_id}（{snap_full.get('snapshot_date')}）的持仓明细**")
        st.caption("以下为历史快照副本，不是当前持仓。")
        st.dataframe(pd.DataFrame([
            {"基金代码": h.get("fund_code"), "基金名称": h.get("fund_name"),
             "份额代码": h.get("share_code") or "", "持有份额": h.get("shares"),
             "当前市值（快照时点）": h.get("market_value"),
             "成本金额": h.get("cost_amount"), "买入日期": h.get("purchase_date") or "",
             "主数据匹配状态": h.get("match_status")}
            for h in snap_full.get("holdings") or []]), width="stretch", hide_index=True)
        snap_structure = _safe_load("快照结构", PA.analyze_structure, selected_id,
                                    db_path, snapshot_id=chosen_snap_id)
        if snap_structure is not None:
            st.markdown(f"**历史快照 #{chosen_snap_id} 的结构分析**")
            s_cols = st.columns(4)
            s_cols[0].metric("快照总市值（元）", DS.fmt_money(snap_structure.get("total_market_value")))
            s_cols[1].metric("最大单只权重", DS.fmt_pct(snap_structure.get("max_single_weight")))
            s_cols[2].metric("前三大集中度", DS.fmt_pct(snap_structure.get("top3_weight")))
            s_cols[3].metric("持仓数", snap_structure.get("holding_count", 0))
            if not snap_structure.get("weights_complete"):
                st.warning("该快照持仓市值不完整或合计为 0，权重/集中度不可用（不填 0）。")
            if snap_structure.get("by_type_group"):
                st.dataframe(pd.DataFrame([
                    {"类型": g.get("key"), "持仓数": g.get("holding_count"),
                     "市值": g.get("market_value"), "权重": g.get("weight")}
                    for g in snap_structure["by_type_group"]]), width="stretch", hide_index=True)
    if len(snapshots) >= 2:
        st.markdown("**比较两个历史快照的持仓变化**")
        cc1, cc2 = st.columns(2)
        default_b = snapshots[-1]["snapshot_id"]
        default_a = snapshots[-2]["snapshot_id"]
        if st.session_state.get("pf_diff_a") not in snap_labels:
            st.session_state["pf_diff_a"] = default_a
        if st.session_state.get("pf_diff_b") not in snap_labels:
            st.session_state["pf_diff_b"] = default_b
        a_id = cc1.selectbox("快照 A（基准）", list(snap_labels), format_func=lambda i: snap_labels[i],
                             key="pf_diff_a")
        b_id = cc2.selectbox("快照 B（对比）", list(snap_labels), format_func=lambda i: snap_labels[i],
                             key="pf_diff_b")
        if a_id == b_id:
            st.info("请选择两个不同的快照进行比较。")
        else:
            sa = _safe_load("快照A", PS.get_snapshot, a_id, db_path=db_path)
            sb = _safe_load("快照B", PS.get_snapshot, b_id, db_path=db_path)
            if sa is not None and sb is not None:
                diff_df = DS.snapshot_diff(sa, sb)
                if diff_df.empty:
                    st.info("两个快照都没有持仓。")
                else:
                    st.dataframe(diff_df, width="stretch", hide_index=True)
                    st.caption("按基金代码+份额代码匹配；状态=新增/移除/变更/未变；"
                               "金额/份额变化为快照 B − 快照 A（数值直接相减，不做权重推断）。")
    else:
        st.info("至少需要两个历史快照才能比较持仓变化。")
