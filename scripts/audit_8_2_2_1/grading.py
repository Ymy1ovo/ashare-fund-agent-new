# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.1 rating rules. Worst grade wins (larger Q number is worse).
# inputs must be explicit 10 keys; missing keys never pass as clean.
from typing import Dict, List, Tuple


def grade(inp: Dict) -> Tuple[str, List[str]]:
    reasons: List[str] = []
    level = 1
    # identity: missing or False -> Q5
    if inp.get("identity_ok") is not True:
        reasons.append("无官方身份信息")
        for extra in inp.get("extra_reasons", []) or []:
            if extra not in reasons:
                reasons.append(extra)
        return ("Q5", reasons)
    # source: missing -> non L1/L2
    lv = inp.get("source_level") if "source_level" in inp else None
    if lv not in ("L1", "L2"):
        level = max(level, 2)
        reasons.append("来源L3非官方直连")
    # independent cross: missing -> False
    if inp.get("has_independent_cross") is not True:
        level = max(level, 2)
        reasons.append("无独立交叉验证")
    # mapping: missing -> C (non-A non-B)
    ms = inp.get("mapping_status") if "mapping_status" in inp else None
    if ms not in ("A", "B"):
        level = max(level, 3)
        if ms is None:
            reasons.append("映射状态缺失按C处理")
        elif ms == "C":
            reasons.append("净口径C映射")
        else:
            reasons.append("非A非B映射按C处理")
    # coverage: missing -> unknown
    if "coverage" not in inp or inp.get("coverage") is None:
        cov = "unknown"
    else:
        cov = inp.get("coverage")
    # mapping_verified: missing -> 0
    if "mapping_verified" not in inp or inp.get("mapping_verified") is None:
        mv = 0
    else:
        mv = inp.get("mapping_verified")
    try:
        mv_int = int(mv)
    except Exception:
        mv_int = 0
    if cov == "unknown" and mv_int == 0:
        level = max(level, 4)
        reasons.append("coverage unknown")
        reasons.append("mapping_verified=0")
    elif cov == "unknown":
        level = max(level, 3)
        reasons.append("coverage unknown")
    # data defect: missing -> True
    if "has_data_defect" not in inp or inp.get("has_data_defect") is None:
        level = max(level, 3)
        dr = inp.get("defect_reason") if inp.get("defect_reason") else "数据缺陷"
        reasons.append("has_data_defect缺失视为有缺陷;" + str(dr))
    elif inp.get("has_data_defect") is True:
        level = max(level, 3)
        dr = inp.get("defect_reason") if inp.get("defect_reason") else "数据缺陷"
        reasons.append(str(dr))
    # revision: only True triggers
    if inp.get("has_revision") is True:
        level = max(level, 3)
        reasons.append("发现历史修订")
    # extra only display, never changes level
    for extra in inp.get("extra_reasons", []) or []:
        if extra not in reasons:
            reasons.append(extra)
    if not reasons:
        reasons.append("数据干净复算零超差")
    return ("Q" + str(level), reasons)
