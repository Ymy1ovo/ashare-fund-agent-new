"""阶段 3B-9.20：组合分析工作台页面辅助（CSV 模板/校验、矩阵、快照差异、格式化）。

只读辅助；不执行迁移、不写数据库（CSV 校验只调用 store 的只读规范化函数）。
"""
from __future__ import annotations

import csv
import io
from typing import Any

import pandas as pd

from app.portfolio import store as PS

CSV_COLUMNS = (
    "fund_code", "fund_name", "share_code", "shares", "market_value",
    "cost_amount", "cost_nav", "purchase_date", "redeem_fee_rate",
    "recorded_at",
)
CSV_REQUIRED_COLUMNS = ("fund_code",)
CSV_NUMERIC_COLUMNS = (
    "shares", "market_value", "cost_amount", "cost_nav", "redeem_fee_rate",
)
CSV_TEMPLATE_NAME = "portfolio_holdings_template.csv"

CSV_COLUMN_LABELS = {
    "fund_code": "基金代码（必填，6位数字）",
    "fund_name": "基金名称（可选，主数据会校验/补全）",
    "share_code": "份额代码（可选，6位数字）",
    "shares": "持有份额（非负数，与市值至少一项）",
    "market_value": "当前市值（非负数，与份额至少一项）",
    "cost_amount": "持仓成本金额（非负数）",
    "cost_nav": "成本净值（大于0）",
    "purchase_date": "买入日期（YYYY-MM-DD）",
    "redeem_fee_rate": "赎回费率（0-1小数，如0.005=0.5%）",
    "recorded_at": "记录时间（ISO日期时间，可空默认当前时间）",
}


def database_path():
    """动态读取数据库路径（与 store.get_connection 实际使用的 settings 保持一致）。"""
    from app.database.db import settings as db_settings
    return db_settings.database_path


def csv_template_text() -> str:
    """仅表头的 CSV 模板（UTF-8 BOM 便于 Excel 中文打开）。"""
    return "\ufeff" + ",".join(CSV_COLUMNS) + "\n"


def csv_template_bytes() -> bytes:
    return csv_template_text().encode("utf-8")


def parse_holdings_csv(content: bytes | str,
                       db_path=None) -> dict[str, Any]:
    """解析并逐行校验持仓 CSV；返回 preview rows 与错误行（不写数据库）。

    任何一行/字段错误都会进入 errors；不静默忽略错误行。批量导入必须整批
    通过校验后由 store.import_holdings 原子写入。
    """
    errors: list[dict] = []
    if isinstance(content, bytes):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return {"rows": [], "errors": [{
                "row": 1, "field": "文件", "message": "CSV 必须是 UTF-8 编码"}],
                "total_rows": 0, "header_error": "CSV 必须是 UTF-8 编码",
                "columns": []}
    else:
        text = str(content or "").lstrip("\ufeff")
    if not text.strip():
        return {"rows": [], "errors": [{
            "row": 1, "field": "文件", "message": "CSV 内容为空"}],
            "total_rows": 0, "header_error": "CSV 内容为空", "columns": []}
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return {"rows": [], "errors": [{
            "row": 1, "field": "表头", "message": "缺少表头"}],
            "total_rows": 0, "header_error": "缺少表头", "columns": []}
    raw_fields = list(reader.fieldnames)
    fields = [str(f).strip() if f is not None else "" for f in raw_fields]
    unknown = [f for f in fields if f not in CSV_COLUMNS]
    missing = [f for f in CSV_REQUIRED_COLUMNS if f not in fields]
    duplicates = sorted({f for f in fields if fields.count(f) > 1})
    header_errors = []
    if unknown:
        header_errors.append("未知列: " + ", ".join(unknown))
    if missing:
        header_errors.append("缺少必填列: " + ", ".join(missing))
    if duplicates:
        header_errors.append("重复列: " + ", ".join(duplicates))
    if header_errors:
        message = "；".join(header_errors)
        return {"rows": [], "errors": [{
            "row": 1, "field": "表头", "message": message}],
            "total_rows": 0, "header_error": message, "columns": fields}
    reader.fieldnames = fields
    rows: list[dict] = []
    payloads: list[dict] = []
    total_rows = 0
    with PS._conn(db_path) as conn:
        for raw in reader:
            if None in raw:
                errors.append({"row": reader.line_num, "field": "行",
                               "message": "该行字段数多于表头，无法导入"})
                total_rows += 1
                continue
            values = {
                k: (v.strip() if isinstance(v, str) else v)
                for k, v in raw.items() if k in CSV_COLUMNS
            }
            if all(v in (None, "") for v in values.values()):
                continue
            total_rows += 1
            row_errors = []
            payload: dict[str, Any] = {}
            for field in CSV_COLUMNS:
                value = values.get(field)
                if value in (None, ""):
                    payload[field] = None
                    continue
                if field in CSV_NUMERIC_COLUMNS:
                    try:
                        payload[field] = float(value)
                    except (TypeError, ValueError):
                        row_errors.append({
                            "row": reader.line_num, "field": field,
                            "message": f"{field} 必须是数值，实际为 {value!r}"})
                        continue
                else:
                    payload[field] = value
            if row_errors:
                errors.extend(row_errors)
                continue
            try:
                normalized = PS._normalize_holding(conn, payload)
                rows.append(normalized)
                payloads.append(payload)
            except PS.PortfolioValidationError as exc:
                errors.append({"row": reader.line_num, "field": "行",
                               "message": str(exc)})
    return {
        "rows": rows,
        "payloads": payloads,
        "errors": errors,
        "total_rows": total_rows,
        "header_error": None,
        "columns": fields,
    }


def preview_frame(rows: list[dict]) -> pd.DataFrame:
    """预览/展示用的中文列。"""
    if not rows:
        return pd.DataFrame()
    out = []
    for r in rows:
        out.append({
            "基金代码": r.get("fund_code"),
            "基金名称": r.get("fund_name"),
            "份额代码": r.get("share_code") or "",
            "持有份额": r.get("shares"),
            "当前市值": r.get("market_value"),
            "成本金额": r.get("cost_amount"),
            "成本净值": r.get("cost_nav"),
            "买入日期": r.get("purchase_date") or "",
            "赎回费率": r.get("redeem_fee_rate"),
            "记录时间": r.get("recorded_at"),
            "主数据匹配状态": r.get("match_status"),
            "匹配说明": r.get("match_reason") or "",
        })
    return pd.DataFrame(out)


def errors_frame(errors: list[dict]) -> pd.DataFrame:
    if not errors:
        return pd.DataFrame()
    return pd.DataFrame([
        {"CSV行号": e.get("row"), "字段": e.get("field"), "错误原因": e.get("message")}
        for e in errors])


def _fmt_value(value: Any, kind: str) -> str:
    if value is None or value == "":
        return "数据不足"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "数据不足"
    if kind == "pct":
        return f"{number * 100:.2f}%"
    if kind == "money":
        return f"{number:,.2f}"
    if kind == "int":
        return f"{int(number):,}"
    return f"{number:.4f}"


def fmt_pct(value: Any) -> str:
    return _fmt_value(value, "pct")


def fmt_money(value: Any) -> str:
    return _fmt_value(value, "money")


def fmt_int(value: Any) -> str:
    return _fmt_value(value, "int")


def fmt_num(value: Any) -> str:
    return _fmt_value(value, "num")


def _label(holding: dict) -> str:
    code = holding.get("fund_code") or "?"
    name = holding.get("fund_name") or ""
    hid = holding.get("holding_id")
    suffix = f"（持仓#{hid}）" if hid is not None else ""
    return f"{code} {name}{suffix}".strip()


def correlation_matrix(correlations: dict, holdings: list[dict]):
    """由 pairs 构建相关系数矩阵与共同样本数矩阵（空值=数据不足，不填0）。"""
    labels = {}
    for h in holdings:
        labels[str(h.get("holding_id"))] = _label(h)
    for p in correlations.get("pairs") or []:
        for side in ("a", "b"):
            hid = p.get(f"holding_id_{side}")
            code = p.get(f"fund_code_{side}")
            labels.setdefault(str(hid), f"{code}（持仓#{hid}）")
    keys = list(labels)
    corr = pd.DataFrame(index=[labels[k] for k in keys],
                        columns=[labels[k] for k in keys], dtype=float)
    samples = pd.DataFrame(index=[labels[k] for k in keys],
                           columns=[labels[k] for k in keys], dtype=float)
    for p in correlations.get("pairs") or []:
        ka, kb = str(p.get("holding_id_a")), str(p.get("holding_id_b"))
        if ka not in labels or kb not in labels:
            continue
        la, lb = labels[ka], labels[kb]
        value = p.get("correlation")
        if p.get("status") == "ok" and value is not None:
            corr.loc[la, lb] = float(value)
            corr.loc[lb, la] = float(value)
        samples.loc[la, lb] = p.get("common_sample_count") or 0
        samples.loc[lb, la] = p.get("common_sample_count") or 0
    for k in keys:
        label = labels[k]
        corr.loc[label, label] = 1.0 if any(
            p.get("status") == "ok" and str(p.get("holding_id_a")) == k
            for p in correlations.get("pairs") or []) else float("nan")
        samples.loc[label, label] = float("nan")
    return corr, samples


def pairs_frame(correlations: dict) -> pd.DataFrame:
    rows = []
    for p in correlations.get("pairs") or []:
        rows.append({
            "基金A": p.get("fund_code_a"),
            "基金B": p.get("fund_code_b"),
            "状态": p.get("status"),
            "相关系数": p.get("correlation"),
            "共同样本数": p.get("common_sample_count"),
            "起始日期": p.get("date_min") or "—",
            "结束日期": p.get("date_max") or "—",
            "高相关": "是" if p.get("high_positive_correlation") else "否",
            "同基金不同份额": "是" if p.get("same_fund_different_share") else "否",
            "原因": p.get("reason") or "—",
        })
    return pd.DataFrame(rows)


def stress_single_frame(stress: dict) -> pd.DataFrame:
    rows = []
    for s in stress.get("scenarios") or []:
        rows.append({
            "基金代码": s.get("fund_code"),
            "基金名称": s.get("fund_name"),
            "持仓ID": s.get("holding_id"),
            "下跌幅度": f"-{s.get('shock_pct')}%",
            "组合权重": s.get("weight"),
            "损失金额": s.get("loss_amount"),
            "影响比例": s.get("loss_ratio"),
        })
    return pd.DataFrame(rows)


def stress_group_frame(stress: dict) -> pd.DataFrame:
    rows = []
    for s in stress.get("group_scenarios") or []:
        rows.append({
            "情景": ("股票型基金同步下跌" if s.get("group") == "股票型基金"
                    else "指数型基金同步下跌" if s.get("group") == "指数型基金"
                    else s.get("scenario")),
            "类型组": s.get("group"),
            "覆盖基金数": s.get("holding_count"),
            "暴露权重": s.get("exposed_weight"),
            "暴露市值": s.get("exposed_market_value"),
            "下跌幅度": f"-{s.get('shock_pct')}%",
            "损失金额": s.get("loss_amount"),
            "影响比例": s.get("loss_ratio"),
        })
    return pd.DataFrame(rows)


def snapshot_diff(snapshot_a: dict, snapshot_b: dict) -> pd.DataFrame:
    """两个历史快照的持仓变化（按 fund_code + share_code 匹配）。"""
    def keyed(snap):
        out = {}
        for h in snap.get("holdings") or []:
            out[(h.get("fund_code"), h.get("share_code") or "")] = h
        return out
    a, b = keyed(snapshot_a), keyed(snapshot_b)
    rows = []
    for key in sorted(set(a) | set(b)):
        ha, hb = a.get(key), b.get(key)
        name = (hb or ha or {}).get("fund_name")
        code, share = key
        if ha is None:
            status = "新增"
        elif hb is None:
            status = "移除"
        else:
            changed = False
            for field in ("shares", "market_value", "cost_amount", "cost_nav",
                          "purchase_date", "redeem_fee_rate"):
                va, vb = ha.get(field), hb.get(field)
                if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                    if abs(float(va) - float(vb)) > 1e-9:
                        changed = True
                elif va != vb:
                    changed = True
            status = "变更" if changed else "未变"
        def delta(field):
            va = (ha or {}).get(field)
            vb = (hb or {}).get(field)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                return round(float(vb) - float(va), 6)
            return None
        rows.append({
            "基金代码": code, "基金名称": name, "份额代码": share or "",
            "状态": status,
            "份额_快照A": (ha or {}).get("shares"),
            "份额_快照B": (hb or {}).get("shares"),
            "份额变化": delta("shares"),
            "市值_快照A": (ha or {}).get("market_value"),
            "市值_快照B": (hb or {}).get("market_value"),
            "市值变化": delta("market_value"),
            "成本金额_快照A": (ha or {}).get("cost_amount"),
            "成本金额_快照B": (hb or {}).get("cost_amount"),
            "成本金额变化": delta("cost_amount"),
        })
    return pd.DataFrame(rows)
