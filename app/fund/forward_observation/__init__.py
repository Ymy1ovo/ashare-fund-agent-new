"""场外基金前瞻净值观察原型（3B-9.9）。

只读、低频、手动触发；证据隔离存放在 data/forward_observation/，
绝不写入正式数据库（data/fund_agent.db）与 fund_nav_daily。
"""
from __future__ import annotations

PROTOTYPE_VERSION = "0.1.0-3B-9.9"
# 0.2.0：净值日期改按 Asia/Shanghai 取整（3B-9.9.1）；0.1.0 为 UTC 取整旧口径
PARSER_VERSION = "0.2.0"
EVIDENCE_SCHEMA_VERSION = 1
