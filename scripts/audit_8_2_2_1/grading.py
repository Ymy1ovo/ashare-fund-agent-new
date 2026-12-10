# -*- coding: utf-8 -*-
"""Phase 3B-8.2.2.1 rating rules. Worst grade wins (larger Q number is worse)."""
from typing import Dict, List, Tuple


def grade(inp: Dict) -> Tuple[str, List[str]]:
    reasons: List[str] = []
    level = 1
    if not inp.get("identity_ok", False):
        return ("Q5", ["\u65e0\u5b98\u65b9\u8eab\u4efd\u4fe1\u606f"])
    if inp.get("source_level") not in ("L1", "L2"):
        level = max(level, 2)
        reasons.append("\u6765\u6e90L3\u975e\u5b98\u65b9\u76f4\u8fde")
    if not inp.get("has_independent_cross", False):
        level = max(level, 2)
        reasons.append("\u65e0\u72ec\u7acb\u4ea4\u53c9\u9a8c\u8bc1")
    if inp.get("mapping_status") == "C":
        level = max(level, 3)
        reasons.append("\u51c0\u53e3\u5f84C\u6620\u5c04")
    cov = inp.get("coverage", "unknown")
    mv = inp.get("mapping_verified", 0)
    if cov == "unknown" and mv == 0:
        level = max(level, 4)
        reasons.append("coverage unknown")
        reasons.append("mapping_verified=0")
    elif cov == "unknown":
        level = max(level, 3)
        reasons.append("coverage unknown")
    if inp.get("has_data_defect", False):
        level = max(level, 3)
        reasons.append(inp.get("defect_reason", "\u6570\u636e\u7f3a\u9677"))
    if inp.get("has_revision", False):
        level = max(level, 3)
        reasons.append("\u53d1\u73b0\u5386\u53f2\u4fee\u8ba2")
    for extra in inp.get("extra_reasons", []):
        if extra not in reasons:
            reasons.append(extra)
    if not reasons:
        reasons.append("\u6570\u636e\u5e72\u51c0\u590d\u7b97\u96f6\u8d85\u5dee")
    return ("Q" + str(level), reasons)
