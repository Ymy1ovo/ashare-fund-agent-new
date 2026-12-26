"""正式库指纹的追加式不变量断言（供历史阶段“未改库”测试在每日授权增量下复用）。

背景：2026-12-25 起授权每日 09:00 流水线增量刷新净值，`fund_nav_daily` 行数与内容指纹
每个交易日自然变化；历史测试的精确指纹/行数快照因此会每日失效。改为：
- 结构不变（算法/核心表/摘要长度）；
- `fund_master=120`、`fund_share_classes=149` 与既有口径一致；
- `fund_nav_daily` 只增不减（>= 2026-12-26 基线 312,998），防止历史净值被删改；
- 其余核心表行数仍按历史测试逐个精确断言。
"""
from __future__ import annotations

from typing import Any, Mapping

MIN_NAV_ROWS = 312998
CORE_FUND_TABLES = (
    "fund_master", "fund_share_classes", "fund_nav_daily", "fund_dividends",
    "fund_manager_history", "fund_aum_history", "fund_fee_rules",
    "fund_subscription_status", "fund_lifecycle_events", "fund_data_quality",
)


def assert_fingerprint_append_only(fp: Mapping[str, Any]) -> None:
    assert isinstance(fp, Mapping)
    assert fp.get("algorithm") == "sha256(stable_serialized_rows)"
    assert isinstance(fp.get("sha256"), str) and len(fp["sha256"]) == 64
    rc = fp.get("row_counts") or {}
    dig = fp.get("table_digests") or {}
    assert rc.get("fund_master") == 120
    assert rc.get("fund_share_classes") == 149
    assert int(rc.get("fund_nav_daily") or 0) >= MIN_NAV_ROWS
    for key in CORE_FUND_TABLES:
        assert key in rc and key in dig, f"指纹缺少核心表 {key}"
        assert int(dig[key].get("rows") or 0) == int(rc[key])
        assert isinstance(dig[key].get("sha256"), str) and len(dig[key]["sha256"]) == 64
