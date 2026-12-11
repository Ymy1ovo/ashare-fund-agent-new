"""数据源注册表（3B-9.9）。

来源分级（绝不混淆）：
- official   ：基金管理人官方渠道。本原型未接入任何官方签名接口，
               嘉实等需签名的官方查询一律标记为 SOURCE_BLOCKED。
- third_party：公开、无需鉴权的第三方只读接口（与项目现有 akshare
               依赖消费的同一公开端点，GET、无签名、无 Cookie）。
- unknown    ：无法确认来源。

本原型仅使用 third_party；official 保持 BLOCKED 并记录原因。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceSpec:
    name: str
    kind: str  # official | third_party | unknown
    evidence_level: str
    nav_types: tuple[str, ...]  # net_value | money_yield
    blocked_reason: str = ""


EASTMONEY_PINGZHONG = SourceSpec(
    name="eastmoney_pingzhongdata",
    kind="third_party",
    evidence_level="L4_third_party_structured",
    nav_types=("net_value",),
)

EASTMONEY_MONEY_LSJZ = SourceSpec(
    name="eastmoney_money_lsjz",
    kind="third_party",
    evidence_level="L4_third_party_structured",
    nav_types=("money_yield",),
)

HARVEST_OFFICIAL_SIGNED = SourceSpec(
    name="harvest_official_fundnav",
    kind="official",
    evidence_level="L1_potential_unverified",
    nav_types=("net_value",),
    blocked_reason=(
        "官方历史净值查询需 Thinkive 签名会话（funcNo=741012），"
        "本原型不逆向签名、不绕过鉴权，故标记 SOURCE_BLOCKED"
    ),
)

# 5 只样本基金 → 数据源映射（A/C 取主份额思想沿用：按基金本体采样）
SAMPLE_FUNDS: tuple[dict, ...] = (
    {"fund_code": "050002", "fund_name": "博时裕富沪深300指数", "category": "普通指数基金", "nav_type": "net_value", "source": EASTMONEY_PINGZHONG},
    {"fund_code": "000051", "fund_name": "华夏沪深300ETF联接", "category": "ETF联接基金", "nav_type": "net_value", "source": EASTMONEY_PINGZHONG},
    {"fund_code": "000001", "fund_name": "华夏成长混合", "category": "主动权益基金", "nav_type": "net_value", "source": EASTMONEY_PINGZHONG},
    {"fund_code": "000005", "fund_name": "嘉实增强信用债券", "category": "债券基金", "nav_type": "net_value", "source": EASTMONEY_PINGZHONG},
    {"fund_code": "000198", "fund_name": "天弘余额宝货币", "category": "货币基金", "nav_type": "money_yield", "source": EASTMONEY_MONEY_LSJZ},
)

SOURCE_STATUS_BLOCKED = "SOURCE_BLOCKED"
SOURCE_STATUS_UNSUPPORTED = "UNSUPPORTED"
