"""阶段3B-7.0 复合业绩比较基准计算引擎。

设计原则：
1. **证据不足必须诚实阻断**——不猜口径、不补日期、不填缺口；
2. **口径严格分离**——价格/全收益/净收益、全价/净价/财富，互不替代；
3. **版本区间驱动**——按已确认的生效区间选择基准版本；
4. **状态三态**——computable / partial / blocked，且必须给出具体原因。

本包不修改任何历史证据文件，也不打开任何门禁。
"""
from app.fund.benchmark_engine.timeline import (
    VERSION_STATUS_ACTIVE, VERSION_STATUS_CLOSED, VERSION_STATUS_UNKNOWN,
    BenchmarkVersion, TimelineAssessment, assess_timeline,
    select_version_for_date,
)
from app.fund.benchmark_engine.basis import (
    BASIS_PRICE, BASIS_TOTAL, BASIS_NET, BASIS_FULL_PRICE, BASIS_NET_PRICE,
    BASIS_WEALTH, BASIS_CASH_RATE, BASIS_UNKNOWN, COMPONENT_KINDS,
    BasisAssessment, assess_component_basis,
)
from app.fund.benchmark_engine.engine import (
    STATUS_BLOCKED, STATUS_COMPUTABLE, STATUS_PARTIAL,
    BenchmarkEngineError, ComponentSeries, DailyBenchmarkResult,
    compute_daily_benchmark, compute_range,
)

__all__ = [
    "VERSION_STATUS_ACTIVE", "VERSION_STATUS_CLOSED", "VERSION_STATUS_UNKNOWN",
    "BenchmarkVersion", "TimelineAssessment", "assess_timeline",
    "select_version_for_date",
    "BASIS_PRICE", "BASIS_TOTAL", "BASIS_NET", "BASIS_FULL_PRICE",
    "BASIS_NET_PRICE", "BASIS_WEALTH", "BASIS_CASH_RATE", "BASIS_UNKNOWN",
    "COMPONENT_KINDS", "BasisAssessment", "assess_component_basis",
    "STATUS_BLOCKED", "STATUS_COMPUTABLE", "STATUS_PARTIAL",
    "BenchmarkEngineError", "ComponentSeries", "DailyBenchmarkResult",
    "compute_daily_benchmark", "compute_range",
]
