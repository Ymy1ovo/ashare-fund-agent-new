"""阶段 3B-13：场外基金筛选与对比工作台只读数据层。

纪律：
- 所有连接均以 SQLite URI ``?mode=ro`` 与 ``PRAGMA query_only=ON`` 打开；
- 只读查询，不建表、不迁移、不写入数据库；
- 缺失/非法值 fail-closed，不用 0、前值或默认规则伪造。
"""
from __future__ import annotations

import json
import math
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

from app.fund.research.classification import (
    ONSHORE_ETF_CODES, classify_fund, index_scope, is_offmarket_pool,
    peer_group_key,
)
from app.fund.research.data_access import NavSeries, audit_nav_series
from app.fund.return_contract import MAX_GAP_DAYS_FOR_RETURN


class WorkbenchDataError(RuntimeError):
    """研究对比工作台只读数据读取/校验失败（fail-closed）。"""


def database_path() -> Path:
    """动态读取当前数据库路径（与 app.database.db 的 settings 保持一致）。"""
    from app.database.db import settings as db_settings
    return Path(db_settings.database_path)


def ro_connect(db_path: Path | str) -> sqlite3.Connection:
    """只读连接（URI mode=ro + query_only）；文件缺失直接 fail-closed。"""
    path = Path(db_path)
    if str(path) == ":memory:":
        raise WorkbenchDataError("研究对比工作台不接受内存/匿名连接")
    if not path.exists() or not path.is_file():
        raise WorkbenchDataError(f"数据库文件不存在: {path}")
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA query_only = ON")
        return conn
    except sqlite3.Error as exc:
        raise WorkbenchDataError(f"只读数据库连接失败: {path}: {exc}") from exc


@contextmanager
def ro_session(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = ro_connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def query(conn: sqlite3.Connection, sql: str, params: tuple | list = (),
          *, what: str = "只读查询") -> list[sqlite3.Row]:
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.Error as exc:
        raise WorkbenchDataError(f"{what}失败: {exc}") from exc


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    rows = query(conn, "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                 (table,), what=f"{table} 表存在性检查")
    return bool(rows)


def finite_number(value: Any) -> float | None:
    """有限数值；bool / NaN / Inf / 字符串一律返回 None（不静默转 0）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def valid_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or len(value.strip()) < 10:
        return False
    try:
        date.fromisoformat(value.strip()[:10])
        return True
    except ValueError:
        return False


def load_universe_ro(conn: sqlite3.Connection, *,
                     include_terminated: bool = False,
                     include_onshore_etf: bool = False) -> list[dict[str, Any]]:
    """只读加载场外基金研究池（与 data_access.load_universe 同构）。"""
    sql = """
        SELECT m.fund_id, m.fund_code_primary, m.fund_name, m.fund_full_name,
               m.fund_company, m.fund_type_l1, m.fund_type_l2, m.is_index_fund,
               m.tracking_index, m.benchmark, m.established_date,
               m.lifecycle_status, s.share_class_id, s.share_class_code,
               s.share_class_name, s.is_primary
        FROM fund_master m
        JOIN fund_share_classes s ON s.fund_id = m.fund_id
    """
    if not include_terminated:
        sql += " WHERE m.lifecycle_status <> 'terminated'"
    sql += " ORDER BY m.fund_code_primary, s.share_class_code"
    rows = [dict(r) for r in query(conn, sql, what="基金研究池查询")]
    out: list[dict[str, Any]] = []
    for r in rows:
        c = classify_fund(r)
        if not include_onshore_etf and not is_offmarket_pool(
                c, r["fund_code_primary"]):
            continue
        pg = peer_group_key(c, r["fund_name"], r["benchmark"],
                            tracking_index=r["tracking_index"])
        out.append({
            "fund_id": int(r["fund_id"]),
            "fund_code": r["fund_code_primary"],
            "fund_name": r["fund_name"],
            "fund_company": r["fund_company"],
            "fund_type_l1": r["fund_type_l1"],
            "fund_type_l2": r["fund_type_l2"],
            "benchmark": r["benchmark"],
            "tracking_index": r["tracking_index"],
            "established_date": r["established_date"],
            "lifecycle_status": r["lifecycle_status"],
            "share_class_id": int(r["share_class_id"]),
            "share_code": r["share_class_code"],
            "share_name": r["share_class_name"],
            "is_primary": r["is_primary"],
            **c,
            "index_scope": index_scope(r["fund_name"]),
            "peer_group": pg,
        })
    return out


def load_nav_series_ro(conn: sqlite3.Connection,
                       code: str) -> NavSeries | None:
    """只读加载单份额净值为 NavSeries（质量审计纯函数复用 3B-5.1）。"""
    rows = query(
        conn,
        "SELECT share_class_id, fund_id, share_class_code, share_class_name "
        "FROM fund_share_classes WHERE share_class_code=? "
        "ORDER BY share_class_id LIMIT 1",
        (code,), what=f"份额 {code} 查询")
    if not rows:
        return None
    sc = rows[0]
    nav_rows = [dict(r) for r in query(
        conn,
        "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily "
        "WHERE share_class_id=? AND nav_kind='net_value' ORDER BY nav_date",
        (int(sc["share_class_id"]),), what=f"份额 {code} 净值查询")]
    return audit_nav_series(
        sc["share_class_code"], int(sc["share_class_id"]), int(sc["fund_id"]),
        sc["share_class_name"], "net_value", nav_rows)


def load_money_rows_ro(conn: sqlite3.Connection,
                       share_class_id: int) -> list[dict[str, Any]]:
    rows = query(
        conn,
        "SELECT nav_date, per_10k_yield, seven_day_annual FROM fund_nav_daily "
        "WHERE share_class_id=? AND nav_kind='money_yield' ORDER BY nav_date",
        (int(share_class_id),), what="货币基金收益查询")
    return [dict(r) for r in rows]


def load_money_series_ro(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """只读加载货币基金收益序列摘要（与 data_access.load_money_series 同构）。"""
    rows = query(
        conn,
        "SELECT share_class_id, fund_id, share_class_code, share_class_name "
        "FROM fund_share_classes WHERE share_class_code=? "
        "ORDER BY share_class_id LIMIT 1",
        (code,), what=f"货币份额 {code} 查询")
    if not rows:
        return {}
    sc = rows[0]
    raw = load_money_rows_ro(conn, int(sc["share_class_id"]))
    dates = [r["nav_date"] for r in raw]
    gaps: list[dict[str, Any]] = []
    max_gap = 0
    for a, b in zip(dates, dates[1:]):
        try:
            da = datetime.strptime(str(a), "%Y-%m-%d")
            db_ = datetime.strptime(str(b), "%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise WorkbenchDataError(
                f"货币基金 {code} 净值日期非法: {a!r} / {b!r}") from exc
        delta = (db_ - da).days
        if delta > max_gap:
            max_gap = delta
        if delta > MAX_GAP_DAYS_FOR_RETURN:
            gaps.append({"from": a, "to": b, "days": delta})
    return {
        "code": sc["share_class_code"],
        "share_class_id": int(sc["share_class_id"]),
        "fund_id": int(sc["fund_id"]),
        "share_class_name": sc["share_class_name"],
        "nav_kind": "money_yield",
        "rows": len(raw),
        "date_min": dates[0] if dates else None,
        "date_max": dates[-1] if dates else None,
        "null_per_10k": sum(1 for r in raw if r["per_10k_yield"] is None),
        "null_seven_day": sum(1 for r in raw if r["seven_day_annual"] is None),
        "max_gap_days": max_gap,
        "gap_count_over_threshold": len(gaps),
        "gaps_sample": gaps[:5],
        "continuity_verification": "cannot_verify",
        "uses_unit_nav": False,
    }

def _money_stats_from_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """货币基金统计（纯函数，口径与 indicators._money_stats 一致）。"""
    if not rows:
        return {"status": "insufficient_data", "reason": "无货币收益记录"}
    vals: list[tuple[str, float]] = []
    sevens: list[tuple[str, float]] = []
    for r in rows:
        d = r.get("nav_date")
        if not valid_iso_date(d):
            raise WorkbenchDataError(f"货币收益记录日期非法: {d!r}")
        if r.get("per_10k_yield") is not None:
            v = finite_number(r.get("per_10k_yield"))
            if v is None:
                raise WorkbenchDataError(
                    f"货币收益记录 per_10k_yield 非有限数值: {d}: {r.get('per_10k_yield')!r}")
            vals.append((str(d)[:10], v))
        if r.get("seven_day_annual") is not None:
            v = finite_number(r.get("seven_day_annual"))
            if v is None:
                raise WorkbenchDataError(
                    f"货币收益记录 seven_day_annual 非有限数值: {d}: {r.get('seven_day_annual')!r}")
            sevens.append((str(d)[:10], v))
    out: dict[str, Any] = {
        "rows": len(rows),
        "date_min": str(rows[0]["nav_date"])[:10],
        "date_max": str(rows[-1]["nav_date"])[:10],
    }
    if vals:
        total = sum(v for _, v in vals)
        out["per_10k_yield"] = {
            "status": "ok",
            "sample_days": len(vals),
            "cumulative_per_10k": round(total, 6),
            "cumulative_as_return": round(total / 10000.0, 8),
            "cumulative_as_return_pct": round(total / 10000.0 * 100, 6),
            "mean_per_day": round(total / len(vals), 8),
            "min": round(min(v for _, v in vals), 6),
            "max": round(max(v for _, v in vals), 6),
            "unit": "元/万份/日",
            "definition": ("累计万份收益 = Σ 每日每万份收益；"
                           "累计收益率 ≈ 累计金额 / 10000，"
                           "这是**近似折算**，未考虑复利与再投资"),
            "warning": "这是金额累加，不是净值、不是官方累计收益",
        }
    if sevens:
        sv = [v for _, v in sevens]
        out["seven_day_annual"] = {
            "status": "ok",
            "sample_days": len(sv),
            "latest": round(sv[-1], 6),
            "latest_date": sevens[-1][0],
            "mean": round(sum(sv) / len(sv), 6),
            "min": round(min(sv), 6),
            "max": round(max(sv), 6),
            "unit": "%",
            "warning": ("7日年化是滚动换算的**参考值**，"
                        "不是已实现收益，也不是承诺收益"),
        }
    try:
        last_d = datetime.strptime(out["date_max"], "%Y-%m-%d").date()
    except ValueError as exc:
        raise WorkbenchDataError(f"货币收益截止日期非法: {out['date_max']!r}") from exc
    for label, days in (("近1年", 365), ("近3年", 1095)):
        cutoff = (last_d - timedelta(days=days)).isoformat()
        seg = [v for d, v in vals if d >= cutoff]
        out[f"cumulative_per_10k_{label}"] = (
            {"status": "ok", "sample_days": len(seg),
             "value": round(sum(seg), 6),
             "as_return_pct": round(sum(seg) / 10000.0 * 100, 6)}
            if seg else {"status": "insufficient_data", "reason": f"{label}无数据"})
    out["not_applicable"] = {
        "max_drawdown": "货币基金用每万份收益口径，不计算净值型最大回撤",
        "volatility": "同上，不计算净值型波动率",
        "sharpe": "同上",
        "unit_nav_returns": "不使用单位净值",
    }
    return out


def compute_money_indicators_ro(conn: sqlite3.Connection,
                                money: dict[str, Any]) -> dict[str, Any]:
    """只读版货币基金指标组装（输出结构与 indicators.compute_money_indicators 一致）。"""
    if not money or not money.get("rows"):
        return {"code": money.get("code") if money else None,
                "status": "insufficient_data",
                "reason": "无货币收益数据"}
    raw = load_money_rows_ro(conn, int(money["share_class_id"]))
    stats = _money_stats_from_rows(raw)
    return {
        "stats": stats,
        "code": money["code"],
        "nav_kind": "money_yield",
        "rows": money["rows"],
        "date_min": money["date_min"],
        "date_max": money["date_max"],
        "continuity_verification": money["continuity_verification"],
        "uses_unit_nav": False,
        "nav_based_indicators": {
            "status": "not_applicable",
            "reason": ("货币基金不使用 unit_nav / acc_nav，"
                       "**不得**计算净值型收益、回撤、波动率"),
        },
        "per_10k_yield": {
            "label": "每万份收益（元/万份）",
            "unit": "元/万份/日",
            "null_count": money["null_per_10k"],
            "note": "这是每日每万份收益金额，**不是收益率、不是净值**",
            "usable_for_net_value_comparison": False,
        },
        "seven_day_annual": {
            "label": "7日年化收益率",
            "unit": "%",
            "null_count": money["null_seven_day"],
            "note": "年化换算后的**参考值**，不是已实现收益",
            "usable_for_net_value_comparison": False,
        },
        "max_gap_days": money["max_gap_days"],
        "gap_count_over_threshold": money["gap_count_over_threshold"],
        "comparison_rule": "只能与其他货币基金比较，禁止与净值型基金同榜",
    }


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = query(conn, f"PRAGMA table_info({table})", what=f"{table} 列信息查询")
    return {str(r[1]) for r in rows}


def _parse_detail(detail: Any) -> dict[str, Any]:
    if isinstance(detail, dict):
        return detail
    if not isinstance(detail, str) or not detail.strip():
        return {}
    try:
        obj = json.loads(detail)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError):
        return {}


def load_aum_info_ro(conn: sqlite3.Connection, *,
                     fund_id: int | None = None,
                     share_class_id: int | None = None) -> dict[str, Any]:
    """只读最新规模记录及可信度（与 scoring.load_aum_info 同构）。"""
    if not table_exists(conn, "fund_aum_history"):
        return {"available": False, "reason": "fund_aum_history 表不存在"}
    cols = _table_columns(conn, "fund_aum_history")
    wanted = [c for c in (
        "aum_id", "fund_id", "share_class_id", "report_date", "aum_total",
        "shares_total", "aum_unit", "source", "ingested_at", "evidence_level",
        "detail", "disclosed_at") if c in cols]
    if not {"fund_id", "share_class_id", "report_date", "aum_total",
            "aum_unit", "source"}.issubset(cols):
        return {"available": False, "reason": "fund_aum_history 关键列缺失"}
    where = []
    params: list[Any] = []
    if share_class_id is not None:
        where.append("share_class_id=?")
        params.append(int(share_class_id))
    if fund_id is not None:
        where.append("fund_id=?")
        params.append(int(fund_id))
    if not where:
        return {"available": False, "reason": "缺少 fund_id/share_class_id"}
    sql = (
        f"SELECT {', '.join(wanted)} FROM fund_aum_history "
        f"WHERE ({' OR '.join(where)}) AND report_date IS NOT NULL "
        "AND aum_total IS NOT NULL "
        "ORDER BY CASE WHEN share_class_id=? THEN 0 ELSE 1 END, "
        "report_date DESC, aum_id DESC LIMIT 1")
    params.append(int(share_class_id) if share_class_id is not None else -1)
    rows = query(conn, sql, params, what="基金规模查询")
    if not rows:
        return {"available": False, "reason": "no_aum_record"}
    rec = dict(rows[0])
    detail = _parse_detail(rec.get("detail"))
    value = finite_number(rec.get("aum_total"))
    unit = rec.get("aum_unit")
    yi = None
    if value is not None:
        if unit in ("亿元", "亿"):
            yi = value
        elif unit == "万元":
            yi = value / 10000.0
        elif unit in ("元", "CNY", "RMB"):
            yi = value / 1e8
    level = rec.get("evidence_level")
    if level not in ("A", "B", "C", "D"):
        level = "C" if rec.get("source") else "unknown"
    pit = detail.get("point_in_time_usable")
    return {
        "available": True,
        "aum_total": value,
        "aum_unit": unit,
        "normalized_aum_yi": None if yi is None else round(yi, 6),
        "report_date": rec.get("report_date"),
        "source": rec.get("source"),
        "evidence_level": rec.get("evidence_level"),
        "credibility_level": level,
        "date_semantics": detail.get("date_semantics", "unknown"),
        "period_end_verified": detail.get("period_end_verified"),
        "publication_date_verified": detail.get("publication_date_verified"),
        "point_in_time_usable": bool(pit) if isinstance(pit, bool) else False,
        "pit_evidence": "explicit" if isinstance(pit, bool) else "unknown",
        "disclosed_at": rec.get("disclosed_at"),
        "record": rec,
    }


def load_subscription_info_ro(conn: sqlite3.Connection,
                              share_class_id: int | None) -> dict[str, Any]:
    """只读最新申赎状态快照（与 scoring.load_subscription_info 同构）。"""
    if share_class_id is None:
        return {"available": False, "reason": "缺少 share_class_id"}
    if not table_exists(conn, "fund_subscription_status"):
        return {"available": False, "reason": "fund_subscription_status 表不存在"}
    cols = _table_columns(conn, "fund_subscription_status")
    wanted = [c for c in (
        "status_id", "share_class_id", "as_of_date", "purchase_status",
        "redeem_status", "daily_limit", "min_purchase", "next_open_date",
        "alipay_purchasable", "source", "ingested_at") if c in cols]
    if "share_class_id" not in cols:
        return {"available": False, "reason": "fund_subscription_status 关键列缺失"}
    order = "as_of_date DESC, status_id DESC" if "as_of_date" in cols else "rowid DESC"
    rows = query(
        conn,
        f"SELECT {', '.join(wanted)} FROM fund_subscription_status "
        f"WHERE share_class_id=? ORDER BY {order} LIMIT 1",
        (int(share_class_id),), what="申赎状态查询")
    if not rows:
        return {"available": False, "reason": "no_subscription_status"}
    return {"available": True, **dict(rows[0])}


def load_fee_info_ro(conn: sqlite3.Connection, code: str) -> dict[str, Any]:
    """只读费率信息摘要（与 data_access.load_fee_info 同构），不假设 0 费率。"""
    sc = query(
        conn,
        "SELECT share_class_id FROM fund_share_classes "
        "WHERE share_class_code=? ORDER BY share_class_id LIMIT 1",
        (code,), what=f"份额 {code} 费率归属查询")
    if not sc:
        return {"available": False, "reason": "share_class_not_found"}
    sid = int(sc[0]["share_class_id"])
    rows = [dict(r) for r in query(
        conn,
        "SELECT fee_type, tier_order, rate_original, rate_platform, "
        "platform_name, is_annual, effective_from, effective_to, "
        "evidence_level, announcement_id, detail FROM fund_fee_rules "
        "WHERE share_class_id=? ORDER BY fee_type, tier_order",
        (sid,), what=f"份额 {code} 费率查询")]
    annual: dict[str, Any] = {}
    for r in rows:
        if not r.get("is_annual"):
            continue
        annual[r["fee_type"]] = {
            "rate_original": r["rate_original"],
            "effective_from": r["effective_from"],
            "evidence_level": r["evidence_level"],
            "announcement_id": r["announcement_id"],
            "usable_for_current_scenario": r["rate_original"] is not None,
            "usable_for_historical": r["effective_from"] is not None,
            "status": "ok" if r["rate_original"] is not None else "not_available",
        }
    purchase = [r for r in rows if r["fee_type"] == "purchase"]
    redemption = [r for r in rows if r["fee_type"] == "redemption"]

    def summarize(tiers: list[dict[str, Any]], kind: str) -> dict[str, Any]:
        if not tiers:
            return {"available": False, "reason": f"no_{kind}_tiers",
                    "usable_for_historical": False,
                    "usable_for_current_scenario": False}
        with_rate = [t for t in tiers if t["rate_original"] is not None]
        with_eff = [t for t in tiers if t["effective_from"]]
        return {
            "available": True,
            "tier_count": len(tiers),
            "tiers_with_rate": len(with_rate),
            "tiers_with_effective_from": len(with_eff),
            "usable_for_current_scenario": bool(with_rate),
            "usable_for_historical": len(with_eff) == len(tiers) and bool(tiers),
            "holding_days_basis": "unknown",
            "platform_note": "平台优惠费率仅代表天天基金，不代表支付宝",
        }

    return {
        "available": bool(rows),
        "annual_fees": annual,
        "purchase_fee": summarize(purchase, "purchase"),
        "redemption_fee": summarize(redemption, "redemption"),
        "alipay_fee": {"status": "unknown",
                       "reason": "支付宝实际费率无公开合法数据源"},
        "evidence_note": "年化费率 C 级；有公告生效日的记 A-（经公告库转发）",
    }

def load_dividend_history_ro(conn: sqlite3.Connection,
                             share_class_id: int) -> dict[str, Any]:
    """只读分红历史；坏日期/非正或非有限金额显式标 valid=False，不静默清洗。"""
    if not table_exists(conn, "fund_dividends"):
        return {
            "table_available": False, "rows": [], "valid_count": 0,
            "invalid_count": 0,
            "note": "fund_dividends 表不存在，无法展示分红历史（不补造记录）",
        }
    raw = [dict(r) for r in query(
        conn,
        "SELECT dividend_id, record_date, ex_date, pay_date, cash_per_share, "
        "per_10_raw, dividend_type, reinvest_nav, source FROM fund_dividends "
        "WHERE share_class_id=? ORDER BY ex_date ASC, dividend_id ASC",
        (int(share_class_id),), what="分红历史查询")]
    rows: list[dict[str, Any]] = []
    valid_count = 0
    for r in raw:
        issues: list[str] = []
        ex_date = r.get("ex_date")
        if not valid_iso_date(ex_date):
            issues.append("ex_date 缺失或非法日期")
        for fld in ("record_date", "pay_date"):
            val = r.get(fld)
            if val is not None and str(val).strip() != "" and not valid_iso_date(val):
                issues.append(f"{fld} 非法日期: {val!r}")
        cash = finite_number(r.get("cash_per_share"))
        if cash is None or cash <= 0:
            issues.append("cash_per_share 缺失或非有限正数")
        reinvest_raw = r.get("reinvest_nav")
        reinvest = None
        if reinvest_raw is not None:
            reinvest = finite_number(reinvest_raw)
            if reinvest is None or reinvest <= 0:
                issues.append("reinvest_nav 缺失或非有限正数")
        valid = not issues
        if valid:
            valid_count += 1
        rows.append({
            "dividend_id": r.get("dividend_id"),
            "record_date": r.get("record_date"),
            "ex_date": ex_date,
            "pay_date": r.get("pay_date"),
            "cash_per_share": cash if cash is not None and cash > 0 else None,
            "per_10_raw": r.get("per_10_raw"),
            "dividend_type": r.get("dividend_type"),
            "reinvest_nav": reinvest if (reinvest is not None and reinvest > 0) else None,
            "source": r.get("source"),
            "valid": valid,
            "issues": issues,
        })
    return {
        "table_available": True,
        "rows": rows,
        "valid_count": valid_count,
        "invalid_count": len(rows) - valid_count,
        "note": ("分红记录不完整（3B-4.4 已核验），仅展示原始历史记录，"
                 "不用于修复/推算收益；坏值行显式标记为无效"),
    }


def load_benchmark_info_ro(db_path: Path, fund_code: str) -> dict[str, Any]:
    """只读基准评估摘要（assess_fund_benchmark 内部用 mode=ro 连接）。"""
    try:
        from app.fund.benchmark_engine.service import assess_fund_benchmark
        res = assess_fund_benchmark(fund_code, db_path=db_path)
    except Exception as exc:  # noqa: BLE001 - 上游证据表缺失/阻断不影响其它基金
        return {"status": "blocked", "benchmark_daily_return": None,
                "blocked_reasons": [f"benchmark_assess_unavailable: {exc}"],
                "can_compute_formal_return": False}
    sample = res.get("sample_result") if isinstance(res, dict) else None
    daily = None
    if isinstance(sample, dict):
        daily = sample.get("benchmark_daily_return")
    status = res.get("status") if isinstance(res, dict) else "blocked"
    return {
        "status": status,
        "sample_result": sample,
        "benchmark_daily_return": daily,
        "blocked_reasons": (res.get("blocked_reasons") or [])
        if isinstance(res, dict) else [],
        "can_compute_formal_return": bool(
            status in ("computable", "ok")
            and finite_number(daily) is not None),
    }


def load_fee_coverage_map_ro(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    """只读汇总各份额申购/赎回费档位数量（仅描述性列示，不用于费率计算）。"""
    rows = query(
        conn,
        "SELECT share_class_id, fee_type, COUNT(*) AS n FROM fund_fee_rules "
        "WHERE fee_type IN ('purchase', 'redemption') "
        "GROUP BY share_class_id, fee_type",
        what="费率覆盖查询")
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        sid = int(r["share_class_id"])
        rec = out.setdefault(sid, {
            "purchase_tier_count": 0,
            "redemption_tier_count": 0,
            "has_complete_fees": False,
        })
        if r["fee_type"] == "purchase":
            rec["purchase_tier_count"] = int(r["n"])
        elif r["fee_type"] == "redemption":
            rec["redemption_tier_count"] = int(r["n"])
    for rec in out.values():
        rec["has_complete_fees"] = bool(
            rec["purchase_tier_count"] > 0 and rec["redemption_tier_count"] > 0)
    return out