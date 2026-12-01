"""阶段3B-6.2.3.2.2.0.2 起点填充检测收口：重算审计 JSON 中的起点填充结论。

只读取已保存的原始响应（不重新抓取），把 7 字段严格判定结果写回既有审计 JSON。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit_3b6_2_3_2_2_0_publication as au  # noqa: E402

REPORTS = ROOT / "reports"
AUDITS = (
    REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.json",
    REPORTS / "phase3B6_2_3_2_2_0_1_publication_semantics_audit.json",
)

# 三组已人工验证的起点填充案例 + 一个真实交易日起点对照
VERIFIED_CASES = (
    ("fill_start_holiday", "20050101", "20050104"),
    ("fill_2024_newyear", "20240101", "20240102"),
    ("fill_weekend_sat", "20240302", "20240304"),
)
NEGATIVE_CASE = ("fill_2024_workday", "20240102")


def recheck_cases() -> dict:
    out = {"verified_cases": [], "negative_case": None}
    for tag, expect_date, expect_from in VERIFIED_CASES:
        rows = au.load_raw(tag)["data"]
        info = au.detect_start_padding(rows)
        out["verified_cases"].append({
            "tag": tag,
            "expected_padding_date": expect_date,
            "expected_copied_from": expect_from,
            "status": info["status"],
            "detected": info["detected"],
            "padding_date": info["padding_date"],
            "copied_from": info["copied_from"],
            "passed": (info["status"] == "confirmed_start_padding"
                       and info["padding_date"] == expect_date
                       and info["copied_from"] == expect_from),
        })
    tag, expect_first = NEGATIVE_CASE
    rows = au.load_raw(tag)["data"]
    info = au.detect_start_padding(rows)
    out["negative_case"] = {
        "tag": tag,
        "expected_first_date": expect_first,
        "status": info["status"],
        "detected": info["detected"],
        "passed": (info["status"] != "confirmed_start_padding"
                   and info["detected"] is False),
    }
    return out


def recheck_candidates() -> list[dict]:
    out = []
    for code in au.CANDIDATES:
        rows = au.load_raw(f"full_{code}")["data"]
        info = au.detect_start_padding(rows)
        stripped = au.strip_padding(rows, info)
        out.append({
            "tr_code": code,
            "status": info["status"],
            "detected": info["detected"],
            "padding_date": info["padding_date"],
            "copied_from": info["copied_from"],
            "equal_fields": info["equal_fields"],
            "null_matched_fields": info["null_matched_fields"],
            "different_fields": info["different_fields"],
            "missing_fields": info["missing_fields"],
            "unparseable_fields": info["unparseable_fields"],
            "raw_record_count": len(rows),
            "record_count_after_strip": len(stripped),
            "stripped_rows": len(rows) - len(stripped),
            "evidence": info["evidence"],
        })
    return out


def update_json(path: Path, block: dict) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_code = {c["tr_code"]: c for c in block["candidates"]}
    for c in doc["candidates"]:
        recheck = by_code.get(c["tr_code"])
        if recheck is None:
            continue
        c["start_padding"] = {
            "status": recheck["status"],
            "detected": recheck["detected"],
            "padding_date": recheck["padding_date"],
            "copied_from": recheck["copied_from"],
            "identical": not recheck["different_fields"],
            "fields_compared": list(au.KEY_PADDING_FIELDS),
            "equal_fields": recheck["equal_fields"],
            "null_matched_fields": recheck["null_matched_fields"],
            "different_fields": recheck["different_fields"],
            "missing_fields": recheck["missing_fields"],
            "unparseable_fields": recheck["unparseable_fields"],
            "evidence": recheck["evidence"],
        }
        c["start_padding_detected"] = recheck["detected"]
        ro = c.get("record_observation")
        if isinstance(ro, dict):
            ro["start_padding_rows"] = recheck["stripped_rows"]
            ro["start_padding_status"] = recheck["status"]
    doc["start_padding_recheck"] = block
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def main() -> int:
    block = {
        "phase": "3B-6.2.3.2.2.0.2",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "fields_compared": list(au.KEY_PADDING_FIELDS),
        "rule": ("首条与次条 7 个关键字段全部一致才判 confirmed_start_padding；"
                 "任一字段不同 → not_confirmed；"
                 "字段缺失/无法解析/全为 null → insufficient_fields"),
        "cases": recheck_cases(),
        "candidates": recheck_candidates(),
        "no_refetch": True,
    }
    block["summary"] = {
        "confirmed": sum(1 for c in block["candidates"]
                         if c["status"] == "confirmed_start_padding"),
        "not_confirmed": sum(1 for c in block["candidates"]
                             if c["status"] == "not_confirmed"),
        "insufficient_fields": sum(1 for c in block["candidates"]
                                   if c["status"] == "insufficient_fields"),
        "total_stripped_rows": sum(c["stripped_rows"]
                                   for c in block["candidates"]),
    }
    for path in AUDITS:
        if path.exists():
            update_json(path, block)
            print(f"updated {path.name}")
    print(json.dumps(block["summary"], ensure_ascii=False))
    print(json.dumps(block["cases"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
