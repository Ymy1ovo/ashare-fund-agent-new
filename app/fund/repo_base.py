"""场外基金仓储公共部分：连接、时间戳、幂等冲突规则。"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.database.db import get_connection

try:  # 首选具名时区；缺 tzdata 时回退到等价固定偏移（中国无夏令时）
    from zoneinfo import ZoneInfo
    SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
except Exception:  # noqa: BLE001
    SHANGHAI_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")


def now_iso() -> str:
    """新写入时间统一为带明确 UTC 时区的 ISO 8601（不再产生本地 naive 时间）。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_timestamp_utc(value: str) -> datetime:
    """兼容解析历史 naive 时间与新 UTC-aware 时间，返回 aware UTC datetime。

    历史 naive 值由旧代码 ``datetime.now()`` 在本机（Asia/Shanghai）生成；
    这里仅在读取/排序/比较时附加上海时区解释，不把 naive 认定为 UTC，
    也不改写库中已存的原字符串。
    """
    if value is None:
        raise ValueError("timestamp 为空")
    text = str(value).strip()
    if not text:
        raise ValueError("timestamp 为空")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=SHANGHAI_TZ)
    return dt.astimezone(timezone.utc)


def timestamp_sort_key(value: str) -> datetime:
    """混合格式时间排序键（历史 naive 与新 UTC-aware 可直接比较）。"""
    return parse_timestamp_utc(value)


def get_conn(db_path: Path | None = None):
    """复用项目连接上下文（自动 commit/rollback）。"""
    return get_connection(db_path)


@contextmanager
def use_conn(db_path: Path | None = None, conn: sqlite3.Connection | None = None):
    """连接选择器：外部传入 conn 时**直接复用**且不 commit/rollback（由调用方掌控事务），
    否则退回 get_conn() 独立事务。

    用于「多仓储写入必须处于同一事务」的场景（如 3B-5.3.1 受控接入）。
    """
    if conn is not None:
        yield conn            # 事务边界由调用方掌握
        return
    with get_connection(db_path) as own:
        yield own


def _row_to_dict(row) -> dict:
    return dict(row) if row is not None else None


# 来源置信度：数字越大越可信。批量写入时，
# 已存在记录的 source_confidence 高于新记录则不覆盖。
SOURCE_CONFIDENCE = {
    "official_contract": 100,
    "official_announcement": 90,
    "akshare.fund_open_fund_info_em": 70,
    "akshare.fund_individual_basic_info_xq": 60,
    "akshare.fund_name_em": 50,
    "akshare.fund_purchase_em": 50,
    "manual": 40,
    "unknown": 0,
}


def source_confidence(source: str) -> int:
    return SOURCE_CONFIDENCE.get(source, 10)


def should_overwrite(existing_source: str, incoming_source: str) -> bool:
    """新来源是否允许覆盖已有记录。

    规则：置信度更高才覆盖；相同来源允许更新（同一源的新鲜抓取）。
    """
    if existing_source == incoming_source:
        return True
    return source_confidence(incoming_source) >= source_confidence(existing_source)
