"""基金收益计算统一结果契约（阶段 3B-9.17，纯函数）。

所有收益结果至少保留：状态、收益值、年化收益、请求/实际起止日期、
有效样本数、缺口天数与计算方法；计算失败时收益值为 NULL，绝不填 0。
"""
from __future__ import annotations

import calendar
from datetime import date


# 连续缺口阈值（自然日）：超过即视为异常缺口，收益不得跨越
MAX_GAP_DAYS_FOR_RETURN = 15


def subtract_months(day: date, months: int) -> date:
    """日历月回退；目标月没有对应日时取该月最后一天（不按固定 30 天近似）。"""
    total = day.year * 12 + (day.month - 1) - int(months)
    year, month0 = divmod(total, 12)
    month = month0 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def make_return_result(*, status: str, reason: str | None = None,
                       return_value: float | None = None,
                       annualized_return: float | None = None,
                       start_date: str | None = None,
                       end_date: str | None = None,
                       actual_start_date: str | None = None,
                       actual_end_date: str | None = None,
                       requested_start_date: str | None = None,
                       requested_end_date: str | None = None,
                       sample_count: int = 0, missing_days: int = 0,
                       calculation_method: str = "", **extra) -> dict:
    result = {
        "status": status,
        "reason": reason,
        "return_value": return_value,
        "annualized_return": annualized_return,
        # 兼容既有字段：start_date/end_date 始终是真实采用的净值日期
        "start_date": start_date if start_date is not None else actual_start_date,
        "end_date": end_date if end_date is not None else actual_end_date,
        "actual_start_date": actual_start_date,
        "actual_end_date": actual_end_date,
        "requested_start_date": requested_start_date,
        "requested_end_date": requested_end_date,
        "sample_count": int(sample_count or 0),
        "missing_days": int(missing_days or 0),
        "calculation_method": calculation_method,
        # 旧调用方读取 value；与新 return_value 完全一致
        "value": return_value,
    }
    result.update(extra)
    return result
