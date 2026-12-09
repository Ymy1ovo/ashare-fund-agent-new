"""权重证据与收益口径证据的有效性判定。

**非空字符串不等于有效证据。**
库内 ``weight_evidence`` 大量写着「来自库内 benchmark 文字中的百分比」，
那只是**解析来源说明**，不是官方合同证据，必须判为无效。

有效证据须同时满足：
1. 有明确的**证据等级**（official_contract / official_prospectus /
   official_announcement 等），``platform`` / ``derived`` / ``text_parse``
   一律不算；
2. 有可追溯的**来源标识**（文件名 / 页码 / URL / 文档编号之一）；
3. 权重**适用区间**明确——``effective_from`` 必须已知。
"""
from __future__ import annotations

import re

# 认可的官方证据等级
OFFICIAL_EVIDENCE_LEVELS = (
    "official_contract",
    "official_prospectus",
    "official_announcement",
    "official_fund_document",
    "contract_verified",
    "prospectus_verified",
)

# 明确不算证据的等级/来源
NON_EVIDENCE_LEVELS = (
    "platform",
    "derived",
    "text_parse",
    "auto_extracted",
    "inferred",
    "unknown",
)

# 看起来像「说明解析方式」而非「引用证据」的措辞
_PARSE_NOTE_PATTERNS = (
    r"来自库内",
    r"文字中",
    r"解析",
    r"百分比",
    r"自动提取",
    r"推断",
    r"估算",
    r"placeholder",
    r"todo",
    r"待补",
)

# 可追溯来源标识：文件名 / 页码 / URL / 文档编号
_TRACEABLE_PATTERNS = (
    r"\.pdf\b",
    r"\.docx?\b",
    r"https?://",
    r"第\s*\d+\s*页",
    r"\bp\.?\s*\d+",
    r"\bpage\s*\d+",
    r"[A-Z]{2,}\d{3,}",          # 文档编号
)


def _looks_like_parse_note(text: str) -> bool:
    return any(re.search(p, text, re.I) for p in _PARSE_NOTE_PATTERNS)


def _has_traceable_source(text: str) -> bool:
    return any(re.search(p, text, re.I) for p in _TRACEABLE_PATTERNS)


def validate_weight_evidence(evidence_text, *, evidence_level=None,
                             effective_from=None,
                             effective_to=None,
                             require_effective_from=True) -> dict:
    """校验权重证据是否有效。

    返回::

        {"valid": bool, "problems": [...], "normalized_level": str|None}
    """
    problems = []

    text = (evidence_text or "").strip()
    if not text:
        problems.append("权重缺少证据来源")
    else:
        if _looks_like_parse_note(text):
            problems.append(
                "权重证据仅为解析来源说明（%r），不是官方合同/招募说明书/"
                "公告证据" % text[:40])
        elif not _has_traceable_source(text):
            problems.append(
                "权重证据无法追溯到具体文档或页码（%r）" % text[:40])

    lvl = (evidence_level or "").strip().lower()
    if not lvl:
        problems.append("权重证据缺少证据等级")
    elif lvl in NON_EVIDENCE_LEVELS:
        problems.append("权重证据等级 %r 不属于官方证据" % lvl)
    elif lvl not in OFFICIAL_EVIDENCE_LEVELS:
        problems.append("权重证据等级 %r 未被认可" % lvl)

    if require_effective_from and not (effective_from or "").strip():
        problems.append(
            "权重适用起始日期未知：无法确定该权重适用于哪些日期")

    if effective_from and effective_to and effective_from > effective_to:
        problems.append("权重适用区间起止倒置（%s > %s）"
                        % (effective_from, effective_to))

    return {
        "valid": not problems,
        "problems": problems,
        "normalized_level": lvl or None,
    }


def validate_basis_evidence(evidence_text, evidence_level=None) -> dict:
    """校验收益口径证据是否有效（口径比权重更严格：必须有官方出处）。"""
    problems = []
    text = (evidence_text or "").strip()
    if not text:
        problems.append("收益口径缺少证据来源")
    elif _looks_like_parse_note(text):
        problems.append("收益口径证据仅为解析说明，不是官方文件")
    elif not _has_traceable_source(text):
        problems.append("收益口径证据无法追溯到具体文档或页码")

    lvl = (evidence_level or "").strip().lower()
    if not lvl:
        problems.append("收益口径缺少证据等级")
    elif lvl in NON_EVIDENCE_LEVELS:
        problems.append("收益口径证据等级 %r 不属于官方证据" % lvl)
    elif lvl not in OFFICIAL_EVIDENCE_LEVELS:
        problems.append("收益口径证据等级 %r 未被认可" % lvl)

    return {"valid": not problems, "problems": problems,
            "normalized_level": lvl or None}


def weight_applies_on(effective_from, effective_to, day: str) -> bool:
    """权重是否适用于某日。``effective_from`` 未知时一律返回 False。"""
    if not effective_from:
        return False
    if day < effective_from:
        return False
    if effective_to and day > effective_to:
        return False
    return True
