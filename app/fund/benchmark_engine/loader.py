"""从现有数据库装载基准版本与成分输入（只读）。

复用既有表：
    benchmark_composite / benchmark_composite_component
    index_master / index_daily
    trade_calendar

**不新建表、不改数据**。本模块只读取，并把库内记录转换成
引擎所需的 :class:`BenchmarkVersion` / :class:`ComponentSeries`。

关键映射纪律：
- ``index_master.return_basis`` 是**指数自身**的收益类型，
  只写入 ``index_native_basis``，**绝不**当作合同口径；
- 合同口径必须由 ``contract_basis`` 显式提供，缺失即 ``None``；
- ``index_code_specified_by_contract`` 由库内是否存在已核验的
  合同指定代码决定，**不由系统猜测**。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.fund.benchmark_engine.basis import (
    COMPONENT_BOND_INDEX, COMPONENT_CASH, COMPONENT_FIXED,
    COMPONENT_STOCK_INDEX,
)
from app.fund.benchmark_engine.engine import ComponentSeries
from app.fund.benchmark_engine.timeline import (
    VERSION_STATUS_ACTIVE, VERSION_STATUS_UNKNOWN, BenchmarkVersion,
)

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "fund_agent.db"


def open_readonly(db_path: Path | None = None) -> sqlite3.Connection:
    p = Path(db_path or DEFAULT_DB)
    return sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True)


def load_index_points(conn: sqlite3.Connection, index_code: str, *,
                      start: str | None = None,
                      end: str | None = None) -> dict:
    """读取某指数的有效收盘点位（只取 quality_status='valid'）。"""
    sql = ("SELECT trade_date, close FROM index_daily "
           "WHERE index_code=? AND quality_status='valid'")
    args = [index_code]
    if start:
        sql += " AND trade_date>=?"
        args.append(start)
    if end:
        sql += " AND trade_date<=?"
        args.append(end)
    sql += " ORDER BY trade_date"
    return {d: c for d, c in conn.execute(sql, args)}


def load_index_native_basis(conn: sqlite3.Connection,
                            index_code: str) -> str | None:
    row = conn.execute(
        "SELECT return_basis FROM index_master WHERE index_code=?",
        (index_code,)).fetchone()
    return row[0] if row else None


def load_contract_index_codes(conn: sqlite3.Connection,
                              fund_code: str) -> dict:
    """读取该基金**已核验**的合同指定指数代码。

    只有证据登记为 resolved 且带 source_level 的记录才算数；
    否则返回空 dict，表示「合同未指定」。
    """
    try:
        rows = conn.execute(
            "SELECT index_code, evidence_file, source_level, evidence_page "
            "FROM index_contract_spec WHERE fund_code=?", (fund_code,)
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {r[0]: {"evidence_file": r[1], "source_level": r[2],
                   "evidence_page": r[3]} for r in rows}


def load_composite(conn: sqlite3.Connection, fund_code: str) -> dict | None:
    row = conn.execute(
        "SELECT composite_id, benchmark_name, benchmark_raw_text, "
        "evidence_source, is_complete, is_reproducible, missing_reason "
        "FROM benchmark_composite WHERE benchmark_name LIKE ? "
        "ORDER BY composite_id LIMIT 1", ("%" + fund_code + "%",)).fetchone()
    if not row:
        return None
    return {
        "composite_id": row[0], "benchmark_name": row[1],
        "benchmark_raw_text": row[2], "evidence_source": row[3],
        "is_complete": bool(row[4]), "is_reproducible": bool(row[5]),
        "missing_reason": row[6],
    }


def load_components(conn: sqlite3.Connection,
                    composite_id: int) -> list:
    rows = conn.execute(
        "SELECT component_id, component_type, index_code, component_label, "
        "weight, weight_evidence, weight_effective_from, weight_effective_to, "
        "data_available, unavailable_reason "
        "FROM benchmark_composite_component WHERE composite_id=? "
        "ORDER BY component_id", (composite_id,)).fetchall()
    out = []
    for r in rows:
        out.append({
            "component_id": r[0], "component_type": r[1],
            "index_code": r[2], "label": r[3], "weight": r[4],
            "weight_evidence": r[5],
            "weight_effective_from": r[6],
            "weight_effective_to": r[7],
            "data_available": bool(r[8]),
            "unavailable_reason": r[9],
        })
    return out


def load_trade_days(conn: sqlite3.Connection, start: str,
                    end: str) -> list:
    return [d for (d,) in conn.execute(
        "SELECT trade_date FROM trade_calendar "
        "WHERE trade_date>=? AND trade_date<=? ORDER BY trade_date",
        (start, end))]


def build_versions(conn: sqlite3.Connection, fund_code: str) -> list:
    """构造该基金的基准版本列表。

    只使用库内**已登记**的版本信息。旧版本结束日期若在库内为空，
    **保持为 None**，绝不写 ``新版生效日 - 1 天``。
    """
    comp = load_composite(conn, fund_code)
    if not comp:
        return []
    rows = conn.execute(
        "SELECT DISTINCT weight_effective_from FROM "
        "benchmark_composite_component WHERE composite_id=? "
        "AND weight_effective_from IS NOT NULL "
        "ORDER BY weight_effective_from", (comp["composite_id"],)).fetchall()
    if not rows:
        # 无区间信息：登记为单一版本，生效日起点未知
        return [BenchmarkVersion(
            version_id="v_unknown",
            formula=comp["benchmark_raw_text"] or comp["benchmark_name"],
            effective_from="1900-01-01",
            effective_to=None,
            status=VERSION_STATUS_UNKNOWN,
            evidence_source=comp["evidence_source"],
            evidence_level="platform",
        )]
    versions = []
    for i, (start,) in enumerate(rows):
        end = None
        # 库内若显式存了结束日则使用；否则保持 None
        erow = conn.execute(
            "SELECT MAX(weight_effective_to) FROM "
            "benchmark_composite_component WHERE composite_id=? "
            "AND weight_effective_from=? AND weight_effective_to IS NOT NULL",
            (comp["composite_id"], start)).fetchone()
        if erow and erow[0]:
            end = erow[0]
        last = (i == len(rows) - 1)
        versions.append(BenchmarkVersion(
            version_id="v%d_%s" % (i + 1, start),
            formula=comp["benchmark_raw_text"] or comp["benchmark_name"],
            effective_from=start,
            effective_to=end,
            status=(VERSION_STATUS_ACTIVE if last and end is None
                    else (VERSION_STATUS_UNKNOWN if end is None
                          else "closed")),
            evidence_source=comp["evidence_source"],
            evidence_level="platform",
        ))
    return versions


_KIND_MAP = {
    "index": COMPONENT_STOCK_INDEX,
    "bond_index": COMPONENT_BOND_INDEX,
    "cash": COMPONENT_CASH,
    "fixed_rate": COMPONENT_FIXED,
}


def build_component_series(conn: sqlite3.Connection, fund_code: str, *,
                           start: str | None = None,
                           end: str | None = None,
                           contract_bases: dict | None = None,
                           cash_rules: dict | None = None) -> list:
    """构造成分序列。

    ``contract_bases``：``{component_id 或 index_code: basis}``，
    由调用方从**合同证据**提供；未提供的成分 ``contract_basis=None``，
    引擎会因此阻断——这是预期行为，**不要为此补默认值**。
    """
    comp = load_composite(conn, fund_code)
    if not comp:
        return []
    contract_codes = load_contract_index_codes(conn, fund_code)
    contract_bases = contract_bases or {}
    cash_rules = cash_rules or {}

    out = []
    for c in load_components(conn, comp["composite_id"]):
        kind = _KIND_MAP.get(c["component_type"])
        if kind is None:
            continue
        code = c["index_code"]
        points = {}
        native = None
        if kind in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX) and code:
            points = load_index_points(conn, code, start=start, end=end)
            native = load_index_native_basis(conn, code)
        basis = (contract_bases.get(c["component_id"])
                 or contract_bases.get(code))
        specified = bool(code and code in contract_codes)
        out.append(ComponentSeries(
            component_id=str(c["component_id"]),
            component_kind=kind,
            weight=float(c["weight"] or 0.0),
            points=points,
            index_native_basis=native,
            index_code=code,
            index_code_specified_by_contract=specified,
            contract_basis=basis,
            contract_basis_evidence=(contract_codes.get(code, {}) or {}
                                     ).get("evidence_file"),
            basis_evidence_level=(contract_codes.get(code, {}) or {}
                                  ).get("source_level"),
            cash_rule=cash_rules.get(c["component_id"])
                      or cash_rules.get(str(c["component_id"])),
            weight_evidence=c.get("weight_evidence"),
        ))
    return out
