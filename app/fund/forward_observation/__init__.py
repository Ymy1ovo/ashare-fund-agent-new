"""场外基金前瞻净值观察原型（3B-9.9）。

只读、低频、手动触发；证据隔离存放在 data/forward_observation/，
绝不写入正式数据库（data/fund_agent.db）与 fund_nav_daily。
"""
from __future__ import annotations

PROTOTYPE_VERSION = "0.1.0-3B-9.9"
PARSER_VERSION = "0.1.0"
EVIDENCE_SCHEMA_VERSION = 1
