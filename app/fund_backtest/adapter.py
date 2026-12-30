"""只读 DB 适配层（3B-10.4）：app.fund 数据表 -> app.fund_backtest 纯内存对象。

严格只读：所有连接均以 SQLite URI `mode=ro` 打开，禁止任何写入/建表/迁移。
缺净值/异常状态/非法数值经 nav_records_to_map 严格校验 fail-closed；
费率档位复用 FeeTier.from_fee_rule_record，缺失不填默认费率。
"""
from __future__ import annotations

import inspect
import math
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import quote

from app.fund.models import NavRecord
from app.fund_backtest.engine import (
    FundBacktestConfig, FundBacktestEngine, FundBacktestResult, nav_records_to_map,
)
from app.fund_backtest.holding import (
    detect_holding_period_hint, normalize_holding_period,
)
from app.fund_backtest.metrics import FundPerformanceSummary, summarize_fund_backtest
from app.fund_backtest.models import (
    DividendEvent, FeeTier, FundRuleError, FundRuleSpec, OpenClosedPeriod,
    OrderRequest, normalize_open_closed_periods,
)
from dataclasses import replace as _dc_replace


def _ro_connect(db_path) -> sqlite3.Connection:
    """只读连接（URI mode=ro）；文件不存在时 fail-closed。"""
    path = Path(db_path)
    if str(path) != ":memory:" and not path.exists():
        raise FundRuleError(f"数据库文件不存在: {path}")
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        return conn
    except sqlite3.Error as exc:
        raise FundRuleError(f"只读连接失败: {path}: {exc}") from exc


def _parse_day(value: Any, field_name: str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期: {value!r}") from exc


def _query(conn: sqlite3.Connection, sql: str, params=(), what: str = "查询"):
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.Error as exc:
        raise FundRuleError(f"{what}失败（表可能缺失）: {exc}") from exc


def _resolve_share_class(conn: sqlite3.Connection, fund_code: str):
    """按份额代码解析（优先），其次按主代码取主份额。返回 (share_class_id, min_purchase)。"""
    if not isinstance(fund_code, str) or not fund_code.strip():
        raise FundRuleError(f"fund_code 非法: {fund_code!r}")
    rows = _query(
        conn,
        "SELECT share_class_id, min_purchase FROM fund_share_classes "
        "WHERE share_class_code=? ORDER BY is_primary DESC, share_class_id LIMIT 1",
        (fund_code,), what=f"{fund_code} 份额查询")
    if rows:
        return int(rows[0]["share_class_id"]), rows[0]["min_purchase"]
    master = _query(
        conn, "SELECT fund_id FROM fund_master WHERE fund_code_primary=?",
        (fund_code,), what=f"{fund_code} 主数据查询")
    if not master:
        raise FundRuleError(f"基金不存在: {fund_code}")
    rows = _query(
        conn,
        "SELECT share_class_id, min_purchase FROM fund_share_classes "
        "WHERE fund_id=? ORDER BY is_primary DESC, share_class_id LIMIT 1",
        (int(master[0]["fund_id"]),), what=f"{fund_code} 主份额查询")
    if not rows:
        raise FundRuleError(f"基金 {fund_code} 无份额类别记录")
    return int(rows[0]["share_class_id"]), rows[0]["min_purchase"]


def load_fund_nav_map(db_path, fund_codes, start_date, end_date):
    """只读加载区间净值，返回 (nav_by_date, trading_days)。

    trading_days 为所请求基金在区间内实际出现过的有效净值日期并集（升序去重）；
    缺失日不填造。异常状态/非法净值经 nav_records_to_map fail-closed 抛错。
    """
    start = _parse_day(start_date, "start_date")
    end = _parse_day(end_date, "end_date")
    if start > end:
        raise FundRuleError(f"start_date 不能晚于 end_date: {start} > {end}")
    codes = list(fund_codes or [])
    if not codes or any(not isinstance(c, str) or not c for c in codes):
        raise FundRuleError("fund_codes 必须是非空基金代码列表")
    conn = _ro_connect(db_path)
    try:
        pairs: list[tuple[str, NavRecord]] = []
        resolved: dict[str, int] = {}
        for code in codes:
            share_id, _min = _resolve_share_class(conn, code)
            resolved[code] = share_id
            rows = _query(
                conn,
                "SELECT nav_date, unit_nav, nav_status FROM fund_nav_daily "
                "WHERE share_class_id=? AND nav_kind='net_value' "
                "AND nav_date>=? AND nav_date<=? ORDER BY nav_date",
                (share_id, start, end), what=f"{code} 净值查询")
            for row in rows:
                pairs.append((code, NavRecord(
                    nav_date=str(row["nav_date"]),
                    nav_kind="net_value",
                    unit_nav=row["unit_nav"],
                    nav_status=str(row["nav_status"] or ""))))
    finally:
        conn.close()
    nav_map = nav_records_to_map(pairs)
    for code in codes:
        nav_map.setdefault(code, {})
    trading_days = sorted({d for per in nav_map.values() for d in per})
    return nav_map, trading_days


def load_fund_fee_tiers(db_path, fund_code):
    """只读加载申购/赎回费档位，返回 (purchase_tiers, redeem_tiers)。

    兼容旧库：若 fund_fee_rules 尚无 holding_days_basis/closed_period_full 列，
    等价按 NULL 读取（holding_days 基准）；closed_period 档缺列时 fail-closed。
    """
    conn = _ro_connect(db_path)
    try:
        share_id, _min = _resolve_share_class(conn, fund_code)
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(fund_fee_rules)")}
        select_cols = [
            "fee_type", "tier_order", "lower_bound", "upper_bound", "rate",
            "holding_days_min", "holding_days_max", "holding_days_max_inclusive",
            "source", "evidence_level", "ingested_at",
        ]
        select_cols.append("holding_days_basis" if "holding_days_basis" in cols
                           else "NULL AS holding_days_basis")
        select_cols.append("closed_period_full" if "closed_period_full" in cols
                           else "NULL AS closed_period_full")
        rows = _query(
            conn,
            f"SELECT {', '.join(select_cols)} FROM fund_fee_rules "
            "WHERE share_class_id=? AND fee_type IN ('purchase', 'redemption') "
            "ORDER BY tier_order",
            (share_id,), what=f"{fund_code} 费率查询")
    finally:
        conn.close()
    purchase: list[FeeTier] = []
    redeem: list[FeeTier] = []
    for row in rows:
        from app.fund.models import FeeRuleRecord
        record = FeeRuleRecord(
            fee_type=str(row["fee_type"]), source=str(row["source"] or ""),
            ingested_at=str(row["ingested_at"] or ""),
            tier_order=int(row["tier_order"] or 0),
            lower_bound=row["lower_bound"], upper_bound=row["upper_bound"],
            rate=row["rate"],
            holding_days_min=row["holding_days_min"],
            holding_days_max=row["holding_days_max"],
            evidence_level=str(row["evidence_level"] or "unverified"))
        tier = FeeTier.from_fee_rule_record(record)
        max_incl = row["holding_days_max_inclusive"]
        if max_incl is not None:
            tier = _dc_replace(tier, holding_days_max_inclusive=bool(max_incl))
        basis_val = str(row["holding_days_basis"] or "").strip()
        if basis_val not in ("", "closed_period"):
            raise FundRuleError(
                f"{fund_code} 不支持的 holding_days_basis: {basis_val!r}")
        cpf = row["closed_period_full"]
        if cpf is not None:
            if cpf not in (0, 1):
                raise FundRuleError(
                    f"{fund_code} closed_period_full 非法（仅 0/1）: {cpf!r}")
            if basis_val != "closed_period" or row["fee_type"] != "redemption":
                raise FundRuleError(
                    f"{fund_code} closed_period_full 仅允许用于 redemption/closed_period 基准")
            tier = _dc_replace(tier, closed_period_full=bool(cpf))
        elif basis_val == "closed_period":
            raise FundRuleError(
                f"{fund_code} holding_days_basis=closed_period 但 closed_period_full 为空")
        (purchase if row["fee_type"] == "purchase" else redeem).append(tier)
    return tuple(purchase), tuple(redeem)


def load_open_closed_periods(db_path, fund_code) -> tuple[OpenClosedPeriod, ...]:
    """只读加载份额的开放/封闭期日历；旧库无该表或未登记返回空元组。"""
    conn = _ro_connect(db_path)
    try:
        share_id, _min = _resolve_share_class(conn, fund_code)
        found = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='fund_open_closed_periods'").fetchone()
        if found is None:
            return ()
        rows = _query(
            conn,
            "SELECT period_kind, start_date, end_date FROM fund_open_closed_periods "
            "WHERE share_class_id=? ORDER BY start_date, end_date",
            (share_id,), what=f"{fund_code} 开放/封闭期日历查询")
    finally:
        conn.close()
    return normalize_open_closed_periods([
        {"period_kind": r["period_kind"], "start_date": r["start_date"],
         "end_date": r["end_date"]} for r in rows])


def build_rule_from_db(db_path, fund_code, *, purchase_confirm_days: int = 1,
                       redeem_confirm_days: int = 1, redeem_settle_days: int = 3,
                       purchase_discount: float = 1.0,
                       purchase_fee_mode: str = "outer",
                       require_fee_tiers: bool = True,
                       holding_period_mode: str | None = None,
                       holding_period_days: int | None = None) -> FundRuleSpec:
    """从 DB 费率档位构造规则；require_fee_tiers 时任一侧为空即 fail-closed。

    持有期规则：DB 无结构化持有期天数字段，默认 none/0；若基金名称含
    持有期/滚动持有特征，必须显式提供 holding_period_mode/holding_period_days，
    否则 fail-closed（禁止静默按普通开放式基金处理）。
    """
    purchase_tiers, redeem_tiers = load_fund_fee_tiers(db_path, fund_code)
    if require_fee_tiers and (not purchase_tiers or not redeem_tiers):
        raise FundRuleError(
            f"{fund_code} 费率档位缺失（purchase={len(purchase_tiers)}, "
            f"redeem={len(redeem_tiers)}），拒绝构造规则（fail-closed）")
    min_purchase = 10.0
    hint = False
    open_closed_periods: tuple[OpenClosedPeriod, ...] = ()
    conn = _ro_connect(db_path)
    try:
        share_id, raw_min = _resolve_share_class(conn, fund_code)
        if isinstance(raw_min, (int, float)) and not isinstance(raw_min, bool) \
                and math.isfinite(float(raw_min)) and float(raw_min) > 0:
            min_purchase = float(raw_min)
        name_rows = _query(
            conn,
            "SELECT share_class_name, fund_id FROM fund_share_classes "
            "WHERE share_class_id = ?", (share_id,), what=f"{fund_code} 名称查询")
        if name_rows:
            share_name = name_rows[0]["share_class_name"]
            master_name = ""
            try:
                master_rows = conn.execute(
                    "SELECT fund_name FROM fund_master WHERE fund_id = ?",
                    (name_rows[0]["fund_id"],)).fetchall()
                if master_rows:
                    master_name = master_rows[0]["fund_name"]
            except sqlite3.Error:
                # 旧库 fund_master 可能无 fund_name 列；仅影响名称提示，不阻断旧库兼容
                master_name = ""
            hint = detect_holding_period_hint(share_name, master_name)
        structured_hp = None
        try:
            hp_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='fund_holding_period_rules'").fetchone()
            if hp_table is not None:
                hp_rows = conn.execute(
                    "SELECT holding_period_mode, holding_period_days "
                    "FROM fund_holding_period_rules WHERE share_class_id=?",
                    (share_id,)).fetchall()
                if len(hp_rows) > 1:
                    raise FundRuleError(
                        f"{fund_code} 存在多条结构化持有期规则（fail-closed）")
                if hp_rows:
                    structured_hp = normalize_holding_period(
                        hp_rows[0]["holding_period_mode"],
                        hp_rows[0]["holding_period_days"])
        except sqlite3.Error:
            # 结构化持有期表结构不完整时 fail-closed
            raise FundRuleError(
                f"{fund_code} fund_holding_period_rules 表查询失败（fail-closed）")
        try:
            ocp_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='fund_open_closed_periods'").fetchone()
            if ocp_table is not None:
                ocp_rows = conn.execute(
                    "SELECT period_kind, start_date, end_date "
                    "FROM fund_open_closed_periods WHERE share_class_id=? "
                    "ORDER BY start_date, end_date", (share_id,)).fetchall()
                open_closed_periods = normalize_open_closed_periods([
                    {"period_kind": r["period_kind"], "start_date": r["start_date"],
                     "end_date": r["end_date"]} for r in ocp_rows])
        except sqlite3.Error:
            raise FundRuleError(
                f"{fund_code} fund_open_closed_periods 表查询失败（fail-closed）")
    finally:
        conn.close()
    if (holding_period_mode is None) != (holding_period_days is None):
        raise FundRuleError(
            "holding_period_mode 与 holding_period_days 必须同时提供（fail-closed）")
    if holding_period_mode is None:
        if structured_hp is not None:
            if hint and structured_hp[0] == "none":
                raise FundRuleError(
                    f"{fund_code} 名称含持有期特征但结构化规则为 none（fail-closed）")
            hp_mode, hp_days = structured_hp
        elif hint:
            raise FundRuleError(
                f"{fund_code} 名称含持有期/滚动持有特征，但库内无结构化持有期天数，"
                "必须显式提供 holding_period_mode/holding_period_days（fail-closed）")
        else:
            hp_mode, hp_days = "none", 0
    else:
        hp_mode, hp_days = normalize_holding_period(
            holding_period_mode, holding_period_days)
        if hint and hp_mode == "none":
            raise FundRuleError(
                f"{fund_code} 名称含持有期/滚动持有特征，禁止显式按无持有期处理"
                "（fail-closed）")
    flags = [t.closed_period_full for t in redeem_tiers]
    if any(f is not None for f in flags):
        if not all(f is not None for f in flags):
            raise FundRuleError(
                f"{fund_code} 赎回档混用 closed_period_full 与持有天数档（fail-closed）")
        redeem_fee_basis = "closed_period"
    else:
        redeem_fee_basis = "holding_days"
    return FundRuleSpec(
        fund_code=fund_code,
        purchase_confirm_days=purchase_confirm_days,
        redeem_confirm_days=redeem_confirm_days,
        redeem_settle_days=redeem_settle_days,
        purchase_fee_tiers=purchase_tiers,
        redeem_fee_tiers=redeem_tiers,
        purchase_fee_mode=purchase_fee_mode,
        purchase_discount=purchase_discount,
        min_purchase_amount=min_purchase,
        holding_period_mode=hp_mode,
        holding_period_days=hp_days,
        open_closed_periods=open_closed_periods,
        redeem_fee_basis=redeem_fee_basis)


def load_fund_dividends(db_path, fund_code, start_date, end_date) -> list[DividendEvent]:
    """只读加载区间分红事件（按 ex_date）；坏值经 DividendEvent 校验 fail-closed。"""
    start = _parse_day(start_date, "start_date")
    end = _parse_day(end_date, "end_date")
    if start > end:
        raise FundRuleError(f"start_date 不能晚于 end_date: {start} > {end}")
    conn = _ro_connect(db_path)
    try:
        share_id, _min = _resolve_share_class(conn, fund_code)
        rows = _query(
            conn,
            "SELECT record_date, ex_date, pay_date, cash_per_share, "
            "reinvest_nav, source FROM fund_dividends "
            "WHERE share_class_id=? AND ex_date>=? AND ex_date<=? "
            "ORDER BY ex_date",
            (share_id, start, end), what=f"{fund_code} 分红查询")
    finally:
        conn.close()
    events: list[DividendEvent] = []
    for row in rows:
        events.append(DividendEvent(
            fund_code=fund_code, ex_date=str(row["ex_date"]),
            cash_per_share=row["cash_per_share"],
            record_date=str(row["record_date"]) if row["record_date"] else None,
            pay_date=str(row["pay_date"]) if row["pay_date"] else None,
            reinvest_nav=row["reinvest_nav"],
            source=str(row["source"] or "")))
    return events


def list_funds_for_backtest(db_path) -> list[dict[str, Any]]:
    """只读列出可回测份额基金（有净值记录者）的元数据与费率完整性标记。"""
    conn = _ro_connect(db_path)
    try:
        rows = _query(conn, """
            SELECT sc.share_class_code AS code,
                   COALESCE(NULLIF(sc.share_class_name, ''), m.fund_name,
                            sc.share_class_code) AS fund_name,
                   sc.share_class_name AS share_class_name,
                   m.fund_name AS master_fund_name,
                   COUNT(n.nav_date) AS nav_count,
                   MIN(n.nav_date) AS min_nav_date,
                   MAX(n.nav_date) AS max_nav_date,
                   (SELECT COUNT(*) FROM fund_fee_rules f
                     WHERE f.share_class_id = sc.share_class_id
                       AND f.fee_type = 'purchase') AS purchase_tier_count,
                   (SELECT COUNT(*) FROM fund_fee_rules f
                     WHERE f.share_class_id = sc.share_class_id
                       AND f.fee_type = 'redemption') AS redeem_tier_count
            FROM fund_share_classes sc
            JOIN fund_master m ON m.fund_id = sc.fund_id
            LEFT JOIN fund_nav_daily n
                   ON n.share_class_id = sc.share_class_id AND n.nav_kind = 'net_value'
            GROUP BY sc.share_class_id, sc.share_class_code, sc.share_class_name, m.fund_name
            HAVING COUNT(n.nav_date) > 0
            ORDER BY sc.share_class_code
        """, what="基金列表查询")
    finally:
        conn.close()
    out: list[dict[str, Any]] = []
    for row in rows:
        purchase_count = int(row["purchase_tier_count"] or 0)
        redeem_count = int(row["redeem_tier_count"] or 0)
        out.append({
            "share_class_code": str(row["code"]),
            "fund_name": str(row["fund_name"] or row["code"]),
            "holding_period_hint": detect_holding_period_hint(
                row["share_class_name"], row["master_fund_name"]),
            "nav_count": int(row["nav_count"] or 0),
            "min_nav_date": str(row["min_nav_date"]) if row["min_nav_date"] else None,
            "max_nav_date": str(row["max_nav_date"]) if row["max_nav_date"] else None,
            "purchase_tier_count": purchase_count,
            "redeem_tier_count": redeem_count,
            "has_complete_fees": purchase_count > 0 and redeem_count > 0,
        })
    return out


def run_fund_backtest_from_db(db_path, config: FundBacktestConfig, fund_code: str,
                              orders_builder, *,
                              rule_overrides=None,
                              ) -> tuple[FundBacktestResult, FundPerformanceSummary]:
    """一步串联：只读加载净值/交易日与规则 -> 构造订单 -> 引擎运行 -> 汇总。

    orders_builder 可为订单列表，或 callable：参数按签名为 (trading_days)
    或 (trading_days, nav_by_date)。rule_overrides 可为 FundRuleSpec，
    或传给 build_rule_from_db 的关键字参数 dict。
    """
    nav_map, trading_days = load_fund_nav_map(
        db_path, [fund_code], config.start_date, config.end_date)
    if isinstance(rule_overrides, FundRuleSpec):
        rule = rule_overrides
        if rule.fund_code != fund_code:
            raise FundRuleError(f"规则基金与目标不一致: {rule.fund_code} vs {fund_code}")
    elif isinstance(rule_overrides, Mapping):
        allowed = {"purchase_confirm_days", "redeem_confirm_days",
                   "redeem_settle_days", "purchase_discount",
                   "purchase_fee_mode", "require_fee_tiers",
                   "holding_period_mode", "holding_period_days"}
        unknown = set(rule_overrides) - allowed
        if unknown:
            raise FundRuleError(f"rule_overrides 含未知键: {sorted(unknown)}")
        rule = build_rule_from_db(db_path, fund_code, **dict(rule_overrides))
    elif rule_overrides is None:
        rule = build_rule_from_db(db_path, fund_code)
    else:
        raise FundRuleError(f"rule_overrides 必须是 FundRuleSpec/dict/None: {rule_overrides!r}")
    if callable(orders_builder):
        params = [p for p in inspect.signature(orders_builder).parameters.values()
                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        orders = (orders_builder(trading_days, nav_map) if len(params) >= 2
                  else orders_builder(trading_days))
    else:
        orders = list(orders_builder or [])
    try:
        dividends = load_fund_dividends(db_path, fund_code,
                                        config.start_date, config.end_date)
    except FundRuleError as exc:
        if "no such table" not in str(exc):
            raise
        dividends = []  # 旧库无分红表时按无分红处理（兼容），坏数据本身仍 fail-closed
    engine = FundBacktestEngine(config, {fund_code: rule}, trading_days, nav_map,
                                dividends=dividends)
    result = engine.run(orders)
    summary = summarize_fund_backtest(result)
    return result, summary
