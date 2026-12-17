"""复合基准日收益计算核心。

计算规则：
    benchmark_daily_return = Σ(weight_i × component_daily_return_i)

硬性前置条件（任一不满足即不得计算）：
1. 每个成分的收益口径明确（:mod:`basis` 判定通过）；
2. 每个成分的数据序列可用，且**当日与前一有效日都存在**；
3. 权重有官方证据，且合计在容差内等于 100%；
4. 计算日期处于**已确认**的基准版本适用区间内；
5. 不使用未来数据；不跨缺口计算；不做前向填充。

禁止：把点位当收益率、重复差分、缺失日当 0 收益。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Sequence

from app.fund.return_contract import MAX_GAP_DAYS_FOR_RETURN
from app.fund.benchmark_engine.basis import (
    BASIS_CASH_RATE, BASIS_UNKNOWN, COMPONENT_BOND_INDEX, COMPONENT_CASH,
    COMPONENT_FIXED, COMPONENT_STOCK_INDEX, BasisAssessment,
    assess_component_basis, check_series_matches_contract_basis,
    daily_cash_return, mixed_basis_conflict,
)
from app.fund.benchmark_engine.evidence import (
    validate_weight_evidence, weight_applies_on,
)
from app.fund.benchmark_engine.timeline import (
    BenchmarkVersion, assess_timeline, select_version_for_date,
)

STATUS_COMPUTABLE = "computable"
STATUS_PARTIAL = "partial"
STATUS_BLOCKED = "blocked"

# 权重合计容差：0.5 个基点
WEIGHT_TOTAL_TOLERANCE = 1e-4


class BenchmarkEngineError(ValueError):
    """引擎内部不可恢复的错误（调用方参数错误等）。"""


@dataclass
class ComponentSeries:
    """单个成分的输入数据。"""
    component_id: str
    component_kind: str
    weight: float
    # 指数点位序列（date_str -> close），仅指数类成分使用
    points: dict = field(default_factory=dict)
    # 指数自身的收益类型（来自 index_master），**不等于合同口径**
    index_native_basis: str | None = None
    index_code: str | None = None
    index_code_specified_by_contract: bool = False
    # **实际加载的行情序列**属于哪种口径（必须与合同口径一致）
    series_basis: str | None = None
    # 合同指定的收益口径
    contract_basis: str | None = None
    contract_basis_evidence: str | None = None
    basis_evidence_level: str | None = None
    # 现金计息规则
    cash_rule: dict | None = None
    weight_evidence: str | None = None
    weight_evidence_level: str | None = None
    weight_effective_from: str | None = None
    weight_effective_to: str | None = None


@dataclass
class DailyBenchmarkResult:
    """单日计算结果与完整诊断信息。"""
    trade_date: str
    status: str
    benchmark_daily_return: float | None = None
    # 诊断
    version_id: str | None = None
    formula: str | None = None
    version_selected_status: str | None = None
    blocked_reasons: list = field(default_factory=list)
    missing_components: list = field(default_factory=list)
    basis_status: dict = field(default_factory=dict)
    timeline_status: dict = field(default_factory=dict)
    data_quality: dict = field(default_factory=dict)
    component_returns: dict = field(default_factory=dict)
    weight_total: float | None = None
    lookback_date: str | None = None

    def as_dict(self) -> dict:
        return {
            "trade_date": self.trade_date,
            "status": self.status,
            "benchmark_daily_return": self.benchmark_daily_return,
            "version_id": self.version_id,
            "formula": self.formula,
            "version_selected_status": self.version_selected_status,
            "blocked_reasons": list(self.blocked_reasons),
            "missing_components": list(self.missing_components),
            "basis_status": self.basis_status,
            "timeline_status": self.timeline_status,
            "data_quality": self.data_quality,
            "component_returns": self.component_returns,
            "weight_total": self.weight_total,
            "lookback_date": self.lookback_date,
            "traceable": {
                "version_id": self.version_id,
                "evidence": self.basis_status,
                "data_source": self.data_quality,
            },
        }


def _finite_positive(v) -> bool:
    if v is None:
        return False
    try:
        f = float(v)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f) and f > 0


def _previous_point_date(points: dict, day: str) -> str | None:
    """取严格早于 ``day`` 的最近一个有效数据日。

    **不填充、不插值**：只在真实存在的日期里找最近一个。
    """
    earlier = [d for d, v in points.items() if d < day and _finite_positive(v)]
    return max(earlier) if earlier else None


def _component_daily_return(cs: ComponentSeries, day: str,
                            result: DailyBenchmarkResult) -> float | None:
    """计算单个成分在 ``day`` 的简单收益率。

    指数类：``close_day / close_prev - 1``，其中 ``prev`` 必须是
    序列中**真实存在**的前一有效日期；若不存在则返回 None。
    现金类：按已确认计息规则算单日。
    """
    if cs.component_kind in (COMPONENT_CASH, COMPONENT_FIXED):
        try:
            return daily_cash_return(cs.cash_rule or {})
        except ValueError as exc:
            result.blocked_reasons.append(
                "%s 现金收益无法计算: %s" % (cs.component_id, exc))
            return None

    if cs.component_kind not in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX):
        result.blocked_reasons.append(
            "%s 成分类型 %r 不支持" % (cs.component_id, cs.component_kind))
        return None

    if day not in cs.points:
        result.missing_components.append(
            "%s 在 %s 无行情" % (cs.component_id, day))
        return None
    cur = cs.points.get(day)
    if not _finite_positive(cur):
        result.missing_components.append(
            "%s 在 %s 的收盘价不可用" % (cs.component_id, day))
        return None

    prev_day = _previous_point_date(cs.points, day)
    if prev_day is None:
        result.missing_components.append(
            "%s 在 %s 之前没有可用基准点，无法计算首日收益"
            % (cs.component_id, day))
        return None
    prev = cs.points.get(prev_day)
    if not _finite_positive(prev):
        result.missing_components.append(
            "%s 前一有效点 %s 不可用" % (cs.component_id, prev_day))
        return None
    gap_days = (date.fromisoformat(day) - date.fromisoformat(prev_day)).days
    if gap_days > MAX_GAP_DAYS_FOR_RETURN:
        result.missing_components.append(
            "%s 在 %s 与前一有效点 %s 间隔 %d 天 > %d 天缺口，"
            "不跨缺口计算单日收益"
            % (cs.component_id, day, prev_day, gap_days,
               MAX_GAP_DAYS_FOR_RETURN))
        return None

    result.lookback_date = prev_day
    r = float(cur) / float(prev) - 1.0
    if not math.isfinite(r):
        result.missing_components.append(
            "%s 收益计算出非有限值" % cs.component_id)
        return None
    return r



def _derive_common_as_of(components) -> str | None:
    """从各成分行情序列推算**共同可用截止日**。

    取所有指数成分有效行情的**最小**最新日期：
    只有这一天之前，全部成分才都有数据，才谈得上「没有未来数据」。

    任一指数成分没有任何行情 -> 返回 None（无法确认）。
    现金类成分不提供行情，不参与。
    """
    if not components:
        return None
    latest = []
    has_index = False
    for cs in components:
        if cs.component_kind not in (COMPONENT_STOCK_INDEX,
                                     COMPONENT_BOND_INDEX):
            continue
        has_index = True
        pts = [d for d, v in (cs.points or {}).items() if _finite_positive(v)]
        if not pts:
            return None
        latest.append(max(pts))
    if not has_index or not latest:
        return None
    return min(latest)


def compute_daily_benchmark(*, trade_date: str,
                            versions: Sequence[BenchmarkVersion],
                            components: Sequence[ComponentSeries],
                            as_of: str | None = None) -> DailyBenchmarkResult:
    """计算某日的复合基准收益。

    ``as_of``：数据可用截止日（默认等于 ``trade_date``）。
    若 ``trade_date > as_of`` 视为使用**未来数据**，直接阻断。
    """
    res = DailyBenchmarkResult(trade_date=trade_date, status=STATUS_BLOCKED)

    # ---- 0. 数据截止日与未来数据检查 ----
    # **不得**把 trade_date 默认当作可信数据截止日（自证循环）。
    # 未显式提供 as_of 时，由引擎从各成分行情序列推算共同可用截止日；
    # 推不出来就阻断，绝不默认放行。
    cutoff = as_of
    if cutoff is None:
        derived = _derive_common_as_of(components)
        if derived is None:
            res.blocked_reasons.append(
                "未提供 as_of 且无法从成分行情序列推算共同数据截止日："
                "无法确认是否存在未来数据，禁止计算")
            res.timeline_status = assess_timeline(versions).as_dict()
            res.data_quality["as_of_source"] = "unavailable"
            return res
        cutoff = derived
        res.data_quality["as_of_source"] = "derived_from_components"
    else:
        res.data_quality["as_of_source"] = "caller_provided"
    res.data_quality["as_of"] = cutoff

    if trade_date > cutoff:
        res.blocked_reasons.append(
            "计算日期 %s 晚于数据截止日 %s：禁止使用未来数据"
            % (trade_date, cutoff))
        res.timeline_status = assess_timeline(versions, as_of=cutoff).as_dict()
        return res

    # ---- 1. 版本选择 ----
    tl = assess_timeline(versions, as_of=cutoff)
    res.timeline_status = tl.as_dict()
    sel = select_version_for_date(versions, trade_date)
    res.version_selected_status = sel["status"]
    version_ok = sel["status"] == "selected"
    if not version_ok:
        res.blocked_reasons.append(sel["reason"])
        res.data_quality["uncertain_versions"] = sel.get("uncertain", [])
        # 不立即返回：继续做静态诊断（口径 / 权重），
        # 让调用方一次看到「版本不确定」之外的其它阻断项。
    ver = sel.get("version")
    if ver is not None:
        res.version_id = ver.version_id
        res.formula = ver.formula
        # 多个版本共用同一条公式文本 -> 无法确认该版本的真实公式
        if ver.formula_is_shared and len(versions) > 1:
            res.blocked_reasons.append(
                "版本 %s 的公式与其它版本共用同一条文本，"
                "无法确认该版本的真实基准公式，禁止用当前公式反推历史"
                % ver.version_id)
    else:
        res.formula = None

    # ---- 2. 权重校验 ----
    if not components:
        res.blocked_reasons.append("没有任何基准成分")
        return res

    # 纯现金成分没有任何行情序列，无法推算共同截止日。
    # 此时若调用方也没给 as_of，等于「数据截止日不可确认」，必须阻断。
    if as_of is None and all(
            c.component_kind in (COMPONENT_CASH, COMPONENT_FIXED)
            for c in components):
        res.blocked_reasons.append(
            "未提供 as_of，且全部成分均为现金类（无行情序列），"
            "无法确认数据截止日，禁止计算")
        res.data_quality["as_of_source"] = "unavailable"
        return res
    weights = [float(c.weight) for c in components]
    total = sum(weights)
    res.weight_total = total
    if abs(total - 1.0) > WEIGHT_TOTAL_TOLERANCE:
        res.blocked_reasons.append(
            "权重合计 %.6f 不等于 100%%（容差 %.0e），禁止计算"
            % (total, WEIGHT_TOTAL_TOLERANCE))
        return res
    bad_w = [c.component_id for c in components if float(c.weight) < 0]
    if bad_w:
        res.blocked_reasons.append("存在负权重: %s" % "、".join(bad_w))
        return res

    # ---- 2b. 权重证据强制校验（权重合计 100% 不能替代证据）----
    weight_issues = []
    for cs in components:
        v = validate_weight_evidence(
            cs.weight_evidence, evidence_level=cs.weight_evidence_level,
            effective_from=cs.weight_effective_from,
            effective_to=cs.weight_effective_to)
        res.data_quality.setdefault("weight_evidence", {})[
            cs.component_id] = v
        if not v["valid"]:
            for p_ in v["problems"]:
                weight_issues.append("%s: %s" % (cs.component_id, p_))
            continue
        # 权重适用区间必须覆盖本次计算日
        if not weight_applies_on(cs.weight_effective_from,
                                 cs.weight_effective_to, trade_date):
            weight_issues.append(
                "%s: 权重适用区间不覆盖 %s（from=%s, to=%s）"
                % (cs.component_id, trade_date, cs.weight_effective_from,
                   cs.weight_effective_to))
    if weight_issues:
        res.blocked_reasons.extend(weight_issues)
        res.status = STATUS_BLOCKED
        return res

    # ---- 3. 口径校验 ----
    basis_map = {}
    for cs in components:
        ba: BasisAssessment = assess_component_basis(
            component_kind=cs.component_kind,
            basis=cs.contract_basis,
            index_code=cs.index_code,
            index_code_specified_by_contract=
                cs.index_code_specified_by_contract,
            evidence_source=cs.contract_basis_evidence,
            evidence_level=cs.basis_evidence_level,
            cash_rule=cs.cash_rule,
        )
        basis_map[cs.component_id] = ba
        res.basis_status[cs.component_id] = ba.as_dict()
        if not ba.known:
            for p in ba.problems:
                res.blocked_reasons.append("%s: %s" % (cs.component_id, p))

        # 指数类成分：合同口径必须与实际加载序列口径一致
        if cs.component_kind in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX):
            chk = check_series_matches_contract_basis(
                contract_basis=cs.contract_basis,
                series_basis=cs.series_basis,
                index_code=cs.index_code)
            res.data_quality.setdefault("series_basis_check", {})[
                cs.component_id] = chk
            if not chk["ok"]:
                res.blocked_reasons.append(
                    "%s: %s" % (cs.component_id, chk["reason"]))

    # 指数自身口径与合同口径冲突提示（只提示，不阻断——
    # 因为合同口径优先；但若合同口径缺失则上面已阻断）
    for cs in components:
        if (cs.index_native_basis and cs.contract_basis
                and cs.index_native_basis != cs.contract_basis
                and cs.contract_basis != BASIS_UNKNOWN):
            res.data_quality.setdefault("native_basis_notes", []).append(
                "%s 指数自身口径为 %s，合同指定口径为 %s，按合同口径计算"
                % (cs.component_id, cs.index_native_basis, cs.contract_basis))

    # 同类成分口径混用
    conflicts = mixed_basis_conflict(
        {cs.component_id: (cs.component_kind, cs.contract_basis or BASIS_UNKNOWN)
         for cs in components})
    for c in conflicts:
        res.blocked_reasons.append(c["reason"] + "：" + "、".join(c["components"]))
    if conflicts:
        return res

    if res.blocked_reasons:
        # 口径问题优先（含版本不确定）
        res.status = STATUS_BLOCKED
        return res
    if not version_ok:
        res.status = STATUS_BLOCKED
        return res

    # ---- 4. 逐成分计算 ----
    weighted = 0.0
    ok_count = 0
    for cs in components:
        r = _component_daily_return(cs, trade_date, res)
        if r is None:
            continue
        res.component_returns[cs.component_id] = r
        weighted += float(cs.weight) * r
        ok_count += 1

    # ---- 5. 汇总状态 ----
    n = len(components)
    res.data_quality["component_count"] = n
    res.data_quality["computable_count"] = ok_count
    res.data_quality["missing_count"] = len(res.missing_components)

    if ok_count == n and not res.missing_components:
        res.status = STATUS_COMPUTABLE
        res.benchmark_daily_return = weighted
    elif ok_count > 0:
        # 有成分缺失：不给出「正式基准收益」
        res.status = STATUS_PARTIAL
        res.blocked_reasons.append(
            "%d/%d 个成分可计算，缺少成分数据，"
            "不能形成完整正式基准收益" % (ok_count, n))
        res.data_quality["partial_weighted_return"] = weighted
        res.benchmark_daily_return = None
    else:
        res.status = STATUS_BLOCKED
        if not res.blocked_reasons:
            res.blocked_reasons.append("所有成分均无法取得可用数据")
        res.benchmark_daily_return = None

    return res


def _benchmark_range_summary(*, start_date: str, end_date: str,
                             versions: Sequence[BenchmarkVersion],
                             components: Sequence[ComponentSeries],
                             as_of: str | None, components_by_version: dict | None,
                             results: list[dict]) -> dict:
    """从逐日基准结果汇总区间收益；任何一天不可算则区间不可算。

    区间收益使用区间首日的真实收盘点位作为基期，仅复利**首日之后**的
    每日权重收益；首日的单日收益是相对其前一交易日，不属于区间收益。
    """
    method = "daily_compounded_weighted_component_returns"

    def fail(reason: str, *, missing_days: int = 0, sample_count: int = 0,
             actual_start: str | None = None, actual_end: str | None = None) -> dict:
        return {
            "status": "insufficient_data", "reason": reason,
            "return_value": None, "annualized_return": None, "value": None,
            "start_date": actual_start, "end_date": actual_end,
            "actual_start_date": actual_start, "actual_end_date": actual_end,
            "requested_start_date": start_date, "requested_end_date": end_date,
            "sample_count": sample_count, "missing_days": missing_days,
            "calculation_method": method,
        }

    if not results:
        return fail("区间无可用基准交易日/结果")
    if results[0]["trade_date"] != start_date or results[-1]["trade_date"] != end_date:
        return fail("区间起止日期不在基准可用结果中；不跳过、不外推")
    sel = select_version_for_date(versions, start_date)
    if sel["status"] != "selected":
        return fail("基准起始日无确定版本：" + str(sel.get("reason")))
    version_id = sel["version"].version_id
    if components_by_version:
        comps = components_by_version.get(version_id)
        if not comps:
            return fail("基准起始版本没有绑定成分数据")
    else:
        comps = list(components)

    # 验证起始日版本/权重/口径/证据均可计算：用等价的“前一日同收盘”探测，
    # 该点只用于探测，不进入任何输出收益。
    probe_comps = []
    prev_day = (date.fromisoformat(start_date) - timedelta(days=1)).isoformat()
    for cs in comps:
        if cs.component_kind in (COMPONENT_STOCK_INDEX, COMPONENT_BOND_INDEX):
            v = (cs.points or {}).get(start_date)
            if not _finite_positive(v):
                return fail(f"基准起始日 {start_date} 成分 {cs.component_id} 无有效点位")
            probe_points = dict(cs.points)
            probe_points[prev_day] = v
            probe_comps.append(replace(cs, points=probe_points))
        else:
            probe_comps.append(cs)
    probe = compute_daily_benchmark(
        trade_date=start_date, versions=versions, components=probe_comps,
        as_of=as_of)
    if probe.status != STATUS_COMPUTABLE:
        probes = (list(probe.blocked_reasons) + list(probe.missing_components)
                  or [probe.status])
        return fail("基准起始日不可计算（版本/权重/口径/证据未通过）："
                    + "；".join(str(x) for x in probes[:3]))

    later = results[1:]
    if not later:
        return fail("区间仅一个日期，无有效收益期",
                    actual_start=start_date, actual_end=start_date)
    missing = []
    valid_returns = []
    for row in later:
        if (row.get("status") != STATUS_COMPUTABLE
                or row.get("benchmark_daily_return") is None):
            missing.append({
                "trade_date": row["trade_date"], "status": row.get("status"),
                "reasons": (list(row.get("blocked_reasons") or [])
                            + list(row.get("missing_components") or [])),
            })
        else:
            valid_returns.append(float(row["benchmark_daily_return"]))
    if missing:
        return fail(
            f"区间内有 {len(missing)} 个交易日基准收益不可计算"
            "（缺口/缺失/状态不全），不跨越缺口累计基准收益",
            missing_days=len(missing), sample_count=len(valid_returns),
            actual_start=start_date)
    product = 1.0
    for r in valid_returns:
        product *= (1.0 + r)
        if not math.isfinite(product) or product <= 0:
            return fail("累计基准收益得到非有限/非正值", missing_days=0,
                        sample_count=len(valid_returns), actual_start=start_date)
    span_days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days
    ann = None
    if span_days >= 365 and product > 0:
        ann = round(product ** (365.25 / span_days) - 1.0, 8)
    total = round(product - 1.0, 8)
    return {
        "status": "ok", "reason": None, "return_value": total,
        "annualized_return": ann, "value": total,
        "start_date": start_date, "end_date": end_date,
        "actual_start_date": start_date, "actual_end_date": end_date,
        "requested_start_date": start_date, "requested_end_date": end_date,
        "sample_count": len(valid_returns), "missing_days": 0,
        "calculation_method": method,
        "annualization_status": "ok" if ann is not None else "insufficient_data",
    }


def compute_range(*, start_date: str, end_date: str,
                  versions: Sequence[BenchmarkVersion],
                  components: Sequence[ComponentSeries],
                  as_of: str | None = None,
                  calendar: Sequence[str] | None = None,
                  components_by_version: dict | None = None) -> dict:
    """区间计算：**逐日独立选择版本与成分**。

    跨基准变更日时，旧版日期只吃旧版成分与权重，新版日期只吃新版，
    绝不用同一份成分跑完整个区间。

    ``components_by_version``：``{version_id: [ComponentSeries, ...]}``。
    提供时，每个交易日按当日命中版本取对应成分；
    未提供时退化为「全部日期共用 components」，并记为
    ``component_binding="global"``（仅用于单版本区间）。

    ``as_of`` 缺省时不做任何默认放行：由各日计算自行推算截止日，
    推不出来即当日阻断。
    """
    if start_date > end_date:
        raise BenchmarkEngineError("起始日期晚于结束日期")

    by_ver = components_by_version or {}

    # 多版本区间**禁止**使用全局成分：否则同一份成分会在版本间复用，
    # 等于把新版权重套到旧版日期上。这里直接整段阻断。
    if len(versions) > 1 and not by_ver:
        reason = (
            "区间内有 %d 个基准版本，必须提供 components_by_version；"
            "禁止用同一份全局成分跨版本复用" % len(versions))
        return {
            "start_date": start_date,
            "end_date": end_date,
            "day_count": 0,
            "status_counts": {},
            "version_usage": {},
            "component_binding": "global_forbidden",
            "blocked_reason": reason,
            "status": "insufficient_data",
            "reason": reason,
            "return_value": None,
            "annualized_return": None,
            "value": None,
            "actual_start_date": None,
            "actual_end_date": None,
            "requested_start_date": start_date,
            "requested_end_date": end_date,
            "sample_count": 0,
            "missing_days": 0,
            "calculation_method": "daily_compounded_weighted_component_returns",
            "results": [],
        }

    if calendar is not None:
        days = sorted(d for d in calendar if start_date <= d <= end_date)
    else:
        days = set()
        for cs in components:
            if cs.component_kind in (COMPONENT_STOCK_INDEX,
                                     COMPONENT_BOND_INDEX):
                days.update((cs.points or {}).keys())
        for group in by_ver.values():
            for cs in group:
                if cs.component_kind in (COMPONENT_STOCK_INDEX,
                                         COMPONENT_BOND_INDEX):
                    days.update((cs.points or {}).keys())
        days = sorted(d for d in days if start_date <= d <= end_date)

    results = []
    for d in days:
        sel = select_version_for_date(versions, d)
        if sel["status"] != "selected":
            # 未知版本 / 重叠 / 空档 -> 当日阻断，不影响其它日期
            row = DailyBenchmarkResult(trade_date=d, status=STATUS_BLOCKED)
            row.version_selected_status = sel["status"]
            row.blocked_reasons.append(sel["reason"])
            row.timeline_status = assess_timeline(
                versions, as_of=as_of).as_dict()
            results.append(row.as_dict())
            continue

        ver = sel["version"]
        if by_ver:
            comps = by_ver.get(ver.version_id)
            if not comps:
                row = DailyBenchmarkResult(trade_date=d,
                                           status=STATUS_BLOCKED)
                row.version_id = ver.version_id
                row.version_selected_status = "selected"
                row.blocked_reasons.append(
                    "版本 %s 没有绑定成分数据，禁止用其它版本的成分替代"
                    % ver.version_id)
                results.append(row.as_dict())
                continue
            binding = "per_version"
        else:
            comps = components
            binding = "global"
            # 单版本可以用全局成分，但必须验证其适用区间覆盖该日
            bad = []
            for cs in comps:
                cf = getattr(cs, "weight_effective_from", None)
                ct = getattr(cs, "weight_effective_to", None)
                if cf and d < cf:
                    bad.append("%s 起始 %s 晚于 %s" % (cs.component_id, cf, d))
                elif ct and d > ct:
                    bad.append("%s 结束 %s 早于 %s" % (cs.component_id, ct, d))
            if bad:
                row = DailyBenchmarkResult(trade_date=d, status=STATUS_BLOCKED)
                row.version_id = ver.version_id
                row.version_selected_status = "selected"
                row.blocked_reasons.extend(
                    ["成分适用区间不覆盖当日: " + x for x in bad])
                results.append(row.as_dict())
                continue

        r = compute_daily_benchmark(
            trade_date=d, versions=versions, components=comps, as_of=as_of)
        dct = r.as_dict()
        dct["component_binding"] = binding
        results.append(dct)

    by_status: dict = {}
    for r in results:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1

    ver_used: dict = {}
    for r in results:
        v = r.get("version_id")
        if v:
            ver_used[v] = ver_used.get(v, 0) + 1

    summary = _benchmark_range_summary(
        start_date=start_date, end_date=end_date, versions=versions,
        components=components, as_of=as_of,
        components_by_version=by_ver or None, results=results)
    return {
        "start_date": start_date,
        "end_date": end_date,
        "day_count": len(results),
        "status_counts": by_status,
        "version_usage": ver_used,
        "component_binding": ("per_version" if by_ver else "global"),
        "results": results,
        **summary,
    }
