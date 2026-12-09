"""从现有数据库装载基准版本与成分输入（只读）。

复用既有表：
    benchmark_composite / benchmark_composite_component
    index_master / index_daily
    trade_calendar

**不新建表、不改数据**。

三条硬性纪律：
1. ``index_master.return_basis`` 是**指数自身**收益类型，
   只写入 ``index_native_basis``，**绝不**当作合同口径；
2. 未知生效日期保持 ``None``，**绝不用 1900-01-01 之类伪日期充数**；
3. 成分按**版本区间**过滤，不同版本的成分与权重不得混用。
"""
from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from app.fund.benchmark_engine.basis import (
    BASIS_UNKNOWN, COMPONENT_BOND_INDEX, COMPONENT_CASH, COMPONENT_FIXED,
    COMPONENT_STOCK_INDEX,
)
from app.fund.benchmark_engine.engine import ComponentSeries
from app.fund.benchmark_engine.timeline import (
    VERSION_STATUS_ACTIVE, VERSION_STATUS_CLOSED, VERSION_STATUS_UNKNOWN,
    BenchmarkVersion,
)

DEFAULT_DB = Path(__file__).resolve().parents[3] / "data" / "fund_agent.db"


def open_readonly(db_path: Path | None = None) -> sqlite3.Connection:
    p = Path(db_path or DEFAULT_DB)
    return sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True)


# ---------------------------------------------------------------- 行情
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
    """指数**自身**的收益类型（不是合同口径）。"""
    row = conn.execute(
        "SELECT return_basis FROM index_master WHERE index_code=?",
        (index_code,)).fetchone()
    return row[0] if row else None


def load_index_series_basis(conn: sqlite3.Connection,
                            index_code: str) -> str | None:
    """实际入库行情序列的口径。

    现行库结构里，``index_daily`` 没有独立的口径列，
    其口径由 ``index_master.return_basis`` 决定。
    若该值为 ``unknown``，则**不能**当作任何具体口径使用。
    """
    v = load_index_native_basis(conn, index_code)
    return v or None


def load_latest_index_date(conn: sqlite3.Connection,
                           index_code: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(trade_date) FROM index_daily "
        "WHERE index_code=? AND quality_status='valid'", (index_code,)).fetchone()
    return row[0] if row and row[0] else None


# ---------------------------------------------------------------- 基准登记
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


def load_components(conn: sqlite3.Connection, composite_id: int) -> list:
    cols = {r[1] for r in conn.execute(
        "PRAGMA table_info(benchmark_composite_component)")}
    extra = ", version_id" if "version_id" in cols else ", NULL"
    rows = conn.execute(
        "SELECT component_id, component_type, index_code, component_label, "
        "weight, weight_evidence, weight_effective_from, weight_effective_to, "
        "data_available, unavailable_reason" + extra + " "
        "FROM benchmark_composite_component WHERE composite_id=? "
        "ORDER BY component_id", (composite_id,)).fetchall()
    return [{
        "component_id": r[0], "component_type": r[1], "index_code": r[2],
        "label": r[3], "weight": r[4], "weight_evidence": r[5],
        "weight_effective_from": r[6], "weight_effective_to": r[7],
        "data_available": bool(r[8]), "unavailable_reason": r[9],
        "version_id": r[10],
    } for r in rows]



def has_version_table(conn: sqlite3.Connection) -> bool:
    """库内是否已有结构化的基准版本表（3B-7.0.2 迁移方案）。"""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='benchmark_version'").fetchone()
    return bool(row)


def load_version_rows(conn: sqlite3.Connection,
                      composite_id: int) -> list:
    """从 benchmark_version 读取**结构化的**版本记录。

    表不存在时返回空列表（不是错误），由调用方按旧结构降级处理。
    """
    if not has_version_table(conn):
        return []
    rows = conn.execute(
        "SELECT version_id, version_seq, formula_text, effective_from, "
        "effective_to, status, evidence_source, evidence_level, evidence_page "
        "FROM benchmark_version WHERE composite_id=? "
        "ORDER BY version_seq", (composite_id,)).fetchall()
    return [{
        "version_id": r[0], "version_seq": r[1], "formula_text": r[2],
        "effective_from": r[3], "effective_to": r[4], "status": r[5],
        "evidence_source": r[6], "evidence_level": r[7],
        "evidence_page": r[8],
    } for r in rows]



# ---------------------------------------------------------------- 版本
def build_versions(conn: sqlite3.Connection, fund_code: str) -> list:
    """构造该基金的基准版本列表。

    **生效日期未知时保持 None**，绝不写 1900-01-01。
    旧版本结束日期为空时保持 None，绝不写「新版生效日 - 1 天」。
    """
    comp = load_composite(conn, fund_code)
    if not comp:
        return []

    # 优先使用结构化版本表
    vrows = load_version_rows(conn, comp["composite_id"])
    if vrows:
        return [BenchmarkVersion(
            version_id="v%d" % r["version_seq"],
            formula=r["formula_text"],
            effective_from=r["effective_from"],
            effective_to=r["effective_to"],
            status=r["status"],
            evidence_source=r["evidence_source"],
            evidence_level=r["evidence_level"],
            formula_is_shared=False,
        ) for r in vrows]

    # 降级路径：旧结构只有 weight_effective_from，**没有独立版本公式**。
    # 此时所有版本共用同一条 benchmark_raw_text，标记 formula_is_shared=True，
    # 由引擎判定为「历史公式无法确认」并阻断。
    rows = conn.execute(
        "SELECT DISTINCT weight_effective_from FROM "
        "benchmark_composite_component WHERE composite_id=? "
        "AND weight_effective_from IS NOT NULL "
        "ORDER BY weight_effective_from", (comp["composite_id"],)).fetchall()
    if not rows:
        # 无任何区间信息 -> 单一版本，生效日期**未知**
        return [BenchmarkVersion(
            version_id="v_unbounded",
            formula=comp["benchmark_raw_text"] or comp["benchmark_name"],
            effective_from=None,
            effective_to=None,
            status=VERSION_STATUS_UNKNOWN,
            evidence_source=comp["evidence_source"],
            evidence_level="platform",
            formula_is_shared=True,
        )]
    versions = []
    for i, (start,) in enumerate(rows):
        erow = conn.execute(
            "SELECT MAX(weight_effective_to) FROM "
            "benchmark_composite_component WHERE composite_id=? "
            "AND weight_effective_from=? AND weight_effective_to IS NOT NULL",
            (comp["composite_id"], start)).fetchone()
        end = erow[0] if erow and erow[0] else None
        last = (i == len(rows) - 1)
        if end is None:
            status = VERSION_STATUS_ACTIVE if last else VERSION_STATUS_UNKNOWN
        else:
            status = VERSION_STATUS_CLOSED
        versions.append(BenchmarkVersion(
            version_id="v%d_%s" % (i + 1, start),
            formula=comp["benchmark_raw_text"] or comp["benchmark_name"],
            effective_from=start,
            effective_to=end,
            status=status,
            evidence_source=comp["evidence_source"],
            evidence_level="platform",
            formula_is_shared=True,
        ))
    return versions


# ---------------------------------------------------------------- 成分
_KIND_MAP = {
    "index": COMPONENT_STOCK_INDEX,
    "bond_index": COMPONENT_BOND_INDEX,
    "cash": COMPONENT_CASH,
    "fixed_rate": COMPONENT_FIXED,
}


def load_contract_index_codes(conn: sqlite3.Connection,
                              fund_code: str) -> dict:
    """读取该基金**已核验**的合同指定指数代码。

    表不存在或无记录时返回空 dict，表示「合同未指定」。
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


def components_for_version(conn: sqlite3.Connection, fund_code: str,
                           version: BenchmarkVersion | None,
                           *, diagnostics: dict | None = None) -> list:
    """取出**严格属于某版本**的成分。

    归属判定（按优先级，命中即定，**不交叉回退**）：

    1. 成分 ``version_id`` 非空时，**只**允许与版本数据库主键相等。
       不匹配即排除，**绝不退化为按日期匹配**。
    2. 成分 ``version_id`` 为空时，允许按「经明确核验的完整起止区间」匹配：
       - 版本生效日已知时，成分 ``weight_effective_from`` 必须**等于**它；
       - 版本生效日未知（None）时，只接受区间同样为 None 的成分；
       - 这种「无 version_id 靠区间推断」的归属会被标记
         ``binding="date_inferred"``，调用方若要严格模式可据此阻断。

    权重区间双端校验（仅对已确定归属的成分执行）：
    - 权重结束日 < 版本起始日 -> 排除；
    - 版本结束日已知且权重结束日 > 版本结束日 -> 排除；
    - 版本结束日已知但权重结束日未知 -> 排除（无法确认完整覆盖）；
    - 日期非法（无法解析）-> 排除，不允许字符串比较绕过。

    ``diagnostics``：传入 dict 时写入排除原因统计，供报告使用。
    """
    comp = load_composite(conn, fund_code)
    if not comp:
        return []
    allc = load_components(conn, comp["composite_id"])
    if version is None:
        return allc

    vf = version.effective_from
    vt = version.effective_to
    vdb = version.db_version_id
    # 版本 ID 的两种形态都要能对上：业务 ID 字符串或数据库主键整数
    vid_candidates = {str(version.version_id)}
    if vdb is not None:
        vid_candidates.add(str(vdb))

    out = []
    reasons = []

    for c in allc:
        cdb = c.get("version_id")
        cf = c.get("weight_effective_from")
        ct = c.get("weight_effective_to")

        # ---- 步骤 1：version_id 优先，且不允许回退 ----
        if cdb is not None and str(cdb).strip() != "":
            if str(cdb) not in vid_candidates:
                reasons.append({
                    "component_id": c["component_id"],
                    "reason": "version_id_mismatch",
                    "component_version_id": cdb,
                    "version_candidates": sorted(vid_candidates),
                })
                continue
            # version_id 匹配，仍需做日期双端校验（步骤 2）
        else:
            # ---- 步骤 2：无 version_id，必须完整起止区间一致 ----
            # 只匹配起始日是不够的：成分结束日早于版本结束日时，
            # 该成分并未覆盖整个版本区间，不能当作本版本的成分。
            rng = _check_full_range_identity(cf, ct, vf, vt)
            if rng is not None:
                reasons.append({
                    "component_id": c["component_id"],
                    "reason": rng,
                    "component_from": cf, "component_to": ct,
                    "version_from": vf, "version_to": vt,
                })
                continue

        # ---- 步骤 3：权重区间双端校验 ----
        bad = _check_range_against_version(cf, ct, vf, vt)
        if bad:
            reasons.append({
                "component_id": c["component_id"],
                "reason": bad,
                "component_from": cf, "component_to": ct,
                "version_from": vf, "version_to": vt,
            })
            continue

        rec = dict(c)
        rec["binding"] = ("version_id" if (cdb is not None
                                           and str(cdb).strip() != "")
                          else "date_inferred")
        out.append(rec)

    if diagnostics is not None:
        diagnostics["excluded"] = reasons
        diagnostics["selected"] = [c["component_id"] for c in out]
        diagnostics["binding_modes"] = sorted(
            {c.get("binding") for c in out})
    return out



def _check_full_range_identity(cf, ct, vf, vt) -> str | None:
    """无 version_id 时的完整起止区间一致性校验。

    只有**两端都完全一致**才允许归入该版本：

    | 版本起始 | 成分起始 | 结果 |
    | --- | --- | --- |
    | 已知 | 完全相等 | 继续检查结束日 |
    | 已知 | 不相等或为空 | 排除 |
    | 未知 | 也为空 | 继续检查结束日 |
    | 未知 | 有日期 | 排除 |

    | 版本结束 | 成分结束 | 结果 |
    | --- | --- | --- |
    | 已知 | 完全相等 | 通过 |
    | 已知 | 不相等或为空 | 排除 |
    | 未知 | 也为空 | 通过 |
    | 未知 | 有日期 | 排除 |

    返回 ``None`` 表示通过，否则返回排除原因码。
    """
    # 日期合法性：任一非空但无法解析 -> 拒绝，不允许字符串比较绕过
    for raw, code in ((cf, "invalid_component_from"),
                      (ct, "invalid_component_to"),
                      (vf, "invalid_version_from"),
                      (vt, "invalid_version_to")):
        if raw is not None and _parse_day(raw) is None:
            return code

    cfs = _parse_day(cf)
    cts = _parse_day(ct)
    vfs = _parse_day(vf)
    vts = _parse_day(vt)

    # ---- 起始端 ----
    if vfs is None:
        if cfs is not None:
            return "date_range_mismatch"
    else:
        if cfs != vfs:
            return "date_range_mismatch"

    # ---- 结束端 ----
    if vts is None:
        if cts is not None:
            return "date_range_mismatch"
    else:
        if cts != vts:
            return "date_range_mismatch"

    return None


def _parse_day(value) -> str | None:
    """校验并规范化日日期字符串。非法日期返回 None。"""
    if value is None or str(value).strip() == "":
        return None
    txt = str(value).strip()
    try:
        return date.fromisoformat(txt).isoformat()
    except ValueError:
        return None


def _check_range_against_version(cf, ct, vf, vt) -> str | None:
    """权重区间 vs 版本区间的双端校验。

    返回 ``None`` 表示通过，否则返回排除原因码。
    """
    # 日期合法性：任一非空但无法解析 -> 拒绝（不允许字符串比较绕过）
    if cf is not None and _parse_day(cf) is None:
        return "invalid_component_from"
    if ct is not None and _parse_day(ct) is None:
        return "invalid_component_to"
    if vf is not None and _parse_day(vf) is None:
        return "invalid_version_from"
    if vt is not None and _parse_day(vt) is None:
        return "invalid_version_to"

    cfs = _parse_day(cf)
    cts = _parse_day(ct)
    vfs = _parse_day(vf)
    vts = _parse_day(vt)

    # 权重起始日必须与版本起始日一致（无 version_id 时已在步骤2保证；
    # 有 version_id 时同样要求不早于版本起始）
    if cfs and vfs and cfs < vfs:
        return "weight_starts_before_version"
    if cfs and vts and cfs > vts:
        return "weight_starts_after_version_end"

    # 权重结束日不得早于版本起始日
    if cts and vfs and cts < vfs:
        return "weight_ends_before_version_start"

    # 版本结束日已知时，权重结束日不得超出版本结束日
    if vts and cts and cts > vts:
        return "weight_ends_after_version_end"

    # 版本结束日已知但权重结束日未知 -> 无法确认完整覆盖
    if vts and cts is None:
        return "weight_end_unknown_version_end_known"

    # 版本结束日未知时不补齐，直接通过（保持双方都未知）
    return None


def build_component_series(conn: sqlite3.Connection, fund_code: str, *,
                           version: BenchmarkVersion | None = None,
                           start: str | None = None,
                           end: str | None = None,
                           contract_bases: dict | None = None,
                           cash_rules: dict | None = None,
                           weight_levels: dict | None = None) -> list:
    """构造成分序列（可选按版本过滤）。

    ``contract_bases`` / ``cash_rules`` / ``weight_levels``
    必须由调用方从**合同证据**提供；不提供时相关成分会被判为
    证据不足并阻断——这是预期行为，**不要补默认值**。
    """
    comp_rows = components_for_version(conn, fund_code, version)
    if not comp_rows:
        return []
    contract_codes = load_contract_index_codes(conn, fund_code)
    contract_bases = contract_bases or {}
    cash_rules = cash_rules or {}
    weight_levels = weight_levels or {}

    out = []
    for c in comp_rows:
        kind = _KIND_MAP.get(c["component_type"])
        if kind is None:
            continue
        code = c["index_code"]
        points = {}
        native = None
        series_basis = None
        if kind in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX) and code:
            points = load_index_points(conn, code, start=start, end=end)
            native = load_index_native_basis(conn, code)
            series_basis = load_index_series_basis(conn, code)
        cid = str(c["component_id"])
        basis = contract_bases.get(cid) or contract_bases.get(code)
        specified = bool(code and code in contract_codes)
        code_ev = contract_codes.get(code, {}) or {}
        out.append(ComponentSeries(
            component_id=cid,
            component_kind=kind,
            weight=float(c["weight"] or 0.0),
            points=points,
            index_native_basis=native,
            index_code=code,
            index_code_specified_by_contract=specified,
            series_basis=series_basis,
            contract_basis=basis,
            contract_basis_evidence=code_ev.get("evidence_file"),
            basis_evidence_level=code_ev.get("source_level"),
            cash_rule=cash_rules.get(cid) or cash_rules.get(c["component_id"]),
            weight_evidence=c.get("weight_evidence"),
            weight_evidence_level=weight_levels.get(cid)
                                 or weight_levels.get(c["component_id"]),
            weight_effective_from=c.get("weight_effective_from"),
            weight_effective_to=c.get("weight_effective_to"),
        ))
    return out


def load_trade_days(conn: sqlite3.Connection, start: str,
                    end: str) -> list:
    return [d for (d,) in conn.execute(
        "SELECT trade_date FROM trade_calendar "
        "WHERE trade_date>=? AND trade_date<=? ORDER BY trade_date",
        (start, end))]


def latest_available_data_date(conn: sqlite3.Connection,
                               fund_code: str) -> str | None:
    """该基金**实际可用行情数据**的最新日期。

    取所有指数成分 ``index_daily`` 有效行的 MAX(trade_date)，
    而不是交易日历的末日——后者是「未来预期」而非「已有数据」。
    """
    comp = load_composite(conn, fund_code)
    if not comp:
        return None
    codes = [c["index_code"] for c in load_components(conn, comp["composite_id"])
             if c["index_code"]]
    dates = [d for d in (load_latest_index_date(conn, c) for c in codes) if d]
    return min(dates) if dates else None
