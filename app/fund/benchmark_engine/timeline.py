"""基准版本时间线：区间选择与完整性判定。

严格规则（来自 3B-6.2.3.4.6.x 的审计结论）：
1. **新版本生效日期已知 ≠ 旧版本结束日期已取得独立证据**；
2. 旧版本 ``effective_to`` 为 ``None`` 时**不得写入推断日期**
   （尤其禁止写成「新版生效日 - 1 天」）；
3. **不得假设两个版本之间没有中间版本**；
4. 历史区间不完整时必须标记 ``timeline_complete=False``；
5. 当前有效版本可用开放结束区间，但必须标记为 ``active``。
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date
from typing import Sequence

# 明确禁止的伪日期：出现即判为「伪造生效日」
FORBIDDEN_PLACEHOLDER_DATES = (
    "1900-01-01", "1970-01-01", "0001-01-01", "1970-01-02", "0000-00-00",
)

VERSION_STATUS_ACTIVE = "active"
VERSION_STATUS_CLOSED = "closed"
VERSION_STATUS_UNKNOWN = "unknown"

_DATE_FMT = "%Y-%m-%d"


def _parse(value) -> date | None:
    """解析日期。非法/伪日期返回 None，**不抛异常**。"""
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    txt = str(value).strip()
    if txt in FORBIDDEN_PLACEHOLDER_DATES:
        return None
    try:
        return date.fromisoformat(txt)
    except ValueError:
        return None


def _fmt(d: date | None) -> str | None:
    return d.strftime(_DATE_FMT) if d else None


@dataclass(frozen=True)
class BenchmarkVersion:
    """一个基准版本。

    ``effective_from`` **允许为 None**：表示「真实生效日期未取得」。
    此时该版本**不覆盖任何日期**，也不得被当作「从远古起生效」。

    ``effective_to`` 为 None 表示「原文未给出结束日期」，
    **不是**表示「持续到无限远」。
    """
    # 业务版本标识（字符串，如 "v1"），用于对外展示与 components_by_version 键
    version_id: str
    formula: str
    effective_from: str | None = None
    effective_to: str | None = None
    status: str = VERSION_STATUS_UNKNOWN
    evidence_source: str | None = None
    evidence_level: str | None = None
    # 该版本的公式是否为「与其它版本共用的同一条文本」
    # （旧库结构只有一条 benchmark_raw_text，无法区分版本公式）
    formula_is_shared: bool = False
    components: tuple = ()
    # 数据库主键（benchmark_version.version_id，整数）。
    # **与 version_id 是两套东西**：前者是业务ID，后者是表主键。
    # 为 None 表示库内没有结构化版本记录，无法与成分的 version_id 对应。
    db_version_id: int | None = None

    def start_date(self) -> date | None:
        return _parse(self.effective_from)

    def has_placeholder_start(self) -> bool:
        """生效日是否为人为构造的伪日期。"""
        if self.effective_from is None:
            return False
        return str(self.effective_from).strip() in FORBIDDEN_PLACEHOLDER_DATES

    def end_date(self) -> date | None:
        return _parse(self.effective_to)

    def covers(self, day: date | str) -> bool:
        """该版本是否覆盖某日。

        **生效日期未知（None）或为伪日期时，一律不覆盖任何日期。**
        ``effective_to`` 为 None 时，只要 day >= from 就算覆盖
        （开放区间）；但调用方必须同时检查 ``status``，
        因为「覆盖」不等于「已确认」。
        """
        d = _parse(day)
        if d is None:
            return False
        if self.has_placeholder_start():
            return False
        s = self.start_date()
        if s is None or d < s:
            return False
        e = self.end_date()
        if e is None:
            return True
        return d <= e


@dataclass
class TimelineAssessment:
    """时间线整体判定。"""
    timeline_complete: bool
    reason: str
    open_ended_versions: list = field(default_factory=list)
    unknown_gaps: list = field(default_factory=list)
    overlapping: list = field(default_factory=list)
    version_count: int = 0

    def as_dict(self) -> dict:
        return {
            "timeline_complete": self.timeline_complete,
            "reason": self.reason,
            "open_ended_versions": list(self.open_ended_versions),
            "unknown_gaps": list(self.unknown_gaps),
            "overlapping": list(self.overlapping),
            "version_count": self.version_count,
        }


def _next_day(d: date) -> date:
    return date.fromordinal(d.toordinal() + 1)


def _prev_day(d: date) -> date:
    return date.fromordinal(d.toordinal() - 1)


def assess_timeline(versions: Sequence[BenchmarkVersion], *,
                    as_of: str | None = None) -> TimelineAssessment:
    """判定时间线是否完整、有无空档与重叠。

    完整性要求（全部满足才算 complete）：
    - 至少一个版本；
    - 每个已排序版本的 ``effective_from`` 不为空；
    - 相邻版本之间**无空档**：前一个版本的 ``effective_to`` 必须存在，
      且等于后一版本 ``effective_from`` 的前一天；
    - 末尾版本允许开放结束，但必须 ``status == active``；
    - 无重叠区间。
    """
    vs = sorted(versions, key=lambda v: _parse(v.effective_from) or date.max)
    n = len(vs)
    if n == 0:
        return TimelineAssessment(
            timeline_complete=False,
            reason="没有任何基准版本记录",
            version_count=0)

    open_ended = []
    gaps = []
    overlaps = []

    for i, v in enumerate(vs):
        if v.has_placeholder_start():
            gaps.append({
                "version_id": v.version_id,
                "reason": "effective_from 使用了伪日期 %r，不能作为真实生效日"
                          % (v.effective_from,),
            })
            continue
        s = v.start_date()
        e = v.end_date()
        if s is None:
            gaps.append({"version_id": v.version_id,
                         "reason": "生效日期未知（effective_from 为 None），"
                                   "无法确定适用区间"})
            continue
        if e is None:
            if v.status != VERSION_STATUS_ACTIVE:
                # 非 active 的开放版本 => 旧版本结束日期缺失
                open_ended.append(v.version_id)
                gaps.append({
                    "version_id": v.version_id,
                    "reason": "effective_to 为 None，旧版本结束日期未取得独立证据",
                })
            else:
                # 当前版本允许开放
                if i != n - 1:
                    open_ended.append(v.version_id)
                    gaps.append({
                        "version_id": v.version_id,
                        "reason": "active 版本不是最后一个版本，顺序存疑",
                    })
        # 重叠检查
        for w in vs[i + 1:]:
            ws = w.start_date()
            if ws is None:
                continue
            if e is None:
                overlaps.append([v.version_id, w.version_id])
            elif ws <= e:
                overlaps.append([v.version_id, w.version_id])

    # 空档检查：前一版本结束日 + 1 必须等于后一版本开始日
    for a, b in zip(vs, vs[1:]):
        ae = a.end_date()
        bs = b.start_date()
        if ae is None or bs is None:
            continue
        if _next_day(ae) != bs:
            gaps.append({
                "from_version": a.version_id,
                "to_version": b.version_id,
                "gap_start": _fmt(_next_day(ae)),
                "gap_end": _fmt(_prev_day(bs)),
                "reason": "相邻版本之间存在未知空档，可能有中间版本",
            })

    complete = not open_ended and not gaps and not overlaps and n >= 1
    if complete:
        reason = "所有版本区间首尾相接，无空档、无重叠"
    else:
        parts = []
        if open_ended:
            parts.append("%d 个旧版本结束日期缺失" % len(open_ended))
        if gaps:
            parts.append("%d 处空档或区间缺失" % len(gaps))
        if overlaps:
            parts.append("%d 处重叠" % len(overlaps))
        reason = "时间线不完整：" + "；".join(parts)

    return TimelineAssessment(
        timeline_complete=complete,
        reason=reason,
        open_ended_versions=open_ended,
        unknown_gaps=gaps,
        overlapping=overlaps,
        version_count=n,
    )


def select_version_for_date(versions: Sequence[BenchmarkVersion],
                            day: date | str) -> dict:
    """为某日选择基准版本。

    返回::

        {
          "version": BenchmarkVersion | None,
          "status": "selected" | "not_covered" | "ambiguous",
          "reason": str,
          "candidates": [version_id, ...],
        }

    多个版本同时覆盖该日 -> ``ambiguous``，**不擅自择一**。
    """
    d = _parse(day)
    if d is None:
        return {"version": None, "status": "invalid_date",
                "reason": "日期无法解析: %r" % (day,), "candidates": []}

    hits = [v for v in versions if v.covers(d)]
    if not hits:
        return {"version": None, "status": "not_covered",
                "reason": "%s 不在任何已登记基准版本的适用区间内" % _fmt(d),
                "candidates": [], "uncertain": []}

    # 区分「确定性覆盖」与「不确定覆盖」：
    # 旧版本 effective_to=None 且 status!=active 时，其区间上界**未知**
    # （不是「延伸至无限远」）。这类版本只能算「不确定覆盖」，
    # 不得压过有明确生效证据的版本，但必须把不确定性记录下来。
    certain = []
    uncertain = []
    for v in hits:
        if v.effective_to is None and v.status != VERSION_STATUS_ACTIVE:
            uncertain.append(v)
        else:
            certain.append(v)

    if len(certain) > 1:
        return {"version": None, "status": "ambiguous",
                "reason": "%s 被 %d 个已确认版本同时覆盖，不擅自择一"
                          % (_fmt(d), len(certain)),
                "candidates": [v.version_id for v in certain],
                "uncertain": [v.version_id for v in uncertain]}
    if len(certain) == 1:
        v = certain[0]
        note = "命中版本 %s（%s 起）" % (v.version_id, v.effective_from)
        if uncertain:
            note += "；另有 %d 个旧版本结束日期未知，区间存在不确定" % len(
                uncertain)
        return {"version": v, "status": "selected", "reason": note,
                "candidates": [v.version_id],
                "uncertain": [x.version_id for x in uncertain]}
    # 只有不确定覆盖 -> 无法确定
    return {"version": None, "status": "uncertain",
            "reason": ("%s 仅被结束日期未知的旧版本覆盖，"
                       "无法确定适用版本" % _fmt(d)),
            "candidates": [],
            "uncertain": [v.version_id for v in uncertain]}


def month_range(year: int, month: int) -> tuple[str, str]:
    """返回某月的首末日期字符串，供区间计算使用。"""
    last = calendar.monthrange(year, month)[1]
    return ("%04d-%02d-01" % (year, month),
            "%04d-%02d-%02d" % (year, month, last))
