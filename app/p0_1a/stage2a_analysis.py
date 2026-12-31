"""Stage 2A analysis helpers for 50-ETF shadow validation.

Pure aggregation functions over Stage 1 pipeline summary/quarantine/request
records. They do not alter quality rules; they only produce category and focus
tables required by Stage 2A reporting.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

CATEGORY_ORDER = ("A股宽基", "行业主题", "跨境/QDII", "黄金", "债券", "商品")

DATE_REASONS = (
    "HISTORICAL_START_GAP",
    "SINGLE_SOURCE_DATE_MISSING_IN_SINA",
    "SINGLE_SOURCE_DATE_MISSING_IN_BAOSTOCK",
    "MISSING_TRADING_DAY_IN_BOTH_SOURCES",
)
VOL_REASONS = ("ZERO_VOLUME_ANOMALY", "VOLUME_CONFLICT")
AMT_REASONS = ("ZERO_AMOUNT_ANOMALY", "AMOUNT_CONFLICT")
SUSP_REASONS = (
    "SUSPENDED_STATUS_CONFLICT",
    "SUSPENDED_STATUS_UNVERIFIED",
    "SUSPENDED_NO_TRADE_ISOLATED",
    "ZERO_VOLUME_UNVERIFIED",
    "ZERO_VOLUME_BOTH_UNVERIFIED",
    "ZERO_AMOUNT_BOTH_UNVERIFIED",
)


def _pct(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator * 100.0, 4)


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _timing(rows: list[dict[str, Any]]) -> dict[str, Any]:
    elapsed = [float(r.get("elapsed_s") or 0.0) for r in rows]
    ok = sum(1 for r in rows if r.get("status") == "OK")
    return {
        "request_count": len(rows),
        "ok_count": ok,
        "success_rate_pct": _pct(ok, len(rows)),
        "avg_elapsed_s": _avg(elapsed),
        "max_elapsed_s": round(max(elapsed), 4) if elapsed else None,
        "total_elapsed_s": round(sum(elapsed), 4) if elapsed else None,
    }


def _main_rows(request_rows: list[dict[str, Any]], source: str, interface: str, code: str) -> list[dict[str, Any]]:
    return [
        r for r in request_rows
        if str(r.get("source")) == source
        and str(r.get("interface")) == interface
        and str(r.get("group")) == "main"
        and str(r.get("code")) == code
    ]


def build_per_etf_metrics(
    summary: dict[str, Any],
    request_rows: list[dict[str, Any]],
    stage1_retained_codes: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    retained = set(stage1_retained_codes) if stage1_retained_codes is not None else set(summary.get("stage1_retained_codes") or [])
    rows: list[dict[str, Any]] = []
    for p in summary.get("per_etf", []):
        code = str(p["code"])
        rc = p.get("quarantine_reason_counts", {})
        common = int(p.get("common_dates", 0))
        union = int(p.get("union_dates", 0))
        qualified = int(p.get("qualified_days", 0))
        quarantined = int(p.get("quarantined_scope_dates", 0))
        price_count = int(rc.get("PRICE_CONFLICT", 0))
        volume_count = sum(int(rc.get(r, 0)) for r in VOL_REASONS)
        amount_count = sum(int(rc.get(r, 0)) for r in AMT_REASONS)
        date_count = sum(int(rc.get(r, 0)) for r in DATE_REASONS)
        susp_count = sum(int(rc.get(r, 0)) for r in SUSP_REASONS)
        bs_rows = _main_rows(request_rows, "baostock", "query_history_k_data_plus", code)
        sina_rows = _main_rows(request_rows, "sina", "fund_etf_hist_sina", code)
        bs_timing = _timing(bs_rows)
        sina_timing = _timing(sina_rows)
        gap = p.get("historical_start_gap", {})
        gap_dates = gap.get("dates") or []
        rows.append(
            {
                "code": code,
                "exchange": p.get("exchange", ""),
                "name": p.get("name", ""),
                "category": p.get("category", ""),
                "is_stage1_retained": code in retained,
                "baostock_status": p.get("baostock_status"),
                "sina_status": p.get("sina_status"),
                "baostock_success": bool(p.get("baostock_status") == "OK" and int(p.get("baostock_parsed_rows", 0)) > 0),
                "sina_success": bool(p.get("sina_status") == "OK" and int(p.get("sina_parsed_rows", 0)) > 0),
                "baostock_raw_rows": int(p.get("baostock_raw_rows", 0)),
                "sina_raw_rows": int(p.get("sina_raw_rows", 0)),
                "baostock_parsed_rows": int(p.get("baostock_parsed_rows", 0)),
                "sina_parsed_rows": int(p.get("sina_parsed_rows", 0)),
                "baostock_first_date": p.get("baostock_first_date"),
                "baostock_last_date": p.get("baostock_last_date"),
                "sina_first_date": p.get("sina_first_date"),
                "sina_last_date": p.get("sina_last_date"),
                "union_dates": union,
                "common_dates": common,
                "only_baostock_dates": int(p.get("only_baostock_dates", 0)),
                "only_sina_dates": int(p.get("only_sina_dates", 0)),
                "common_coverage_over_union_pct": p.get("common_coverage_over_union_pct"),
                "common_coverage_over_longer_source_pct": p.get("common_coverage_over_longer_source_pct"),
                "qualified_days": qualified,
                "qualified_rate_of_common_pct": p.get("qualified_rate_of_common_pct"),
                "quarantined_scope_dates": quarantined,
                "quarantined_over_union_pct": _pct(quarantined, union),
                "quarantine_entries": int(p.get("quarantine_entries", 0)),
                "price_conflict_count": price_count,
                "price_conflict_rate_pct": _pct(price_count, common),
                "volume_anomaly_count": volume_count,
                "volume_anomaly_rate_pct": _pct(volume_count, common),
                "amount_anomaly_count": amount_count,
                "amount_anomaly_rate_pct": _pct(amount_count, common),
                "date_missing_count": date_count,
                "date_missing_rate_pct": _pct(date_count, union),
                "historical_start_gap_count": int(gap.get("count", 0)),
                "historical_start_gap_first_date": gap_dates[0] if gap_dates else "",
                "historical_start_gap_last_date": gap_dates[-1] if gap_dates else "",
                "single_source_missing_in_sina": int(p.get("single_source_missing_in_sina", {}).get("count", 0)),
                "single_source_missing_in_baostock": int(p.get("single_source_missing_in_baostock", {}).get("count", 0)),
                "missing_in_both_dates": int(p.get("missing_in_both_dates", {}).get("count", 0)),
                "missing_trading_days_sina": int(p.get("missing_trading_days_sina", {}).get("count", 0)),
                "missing_trading_days_baostock": int(p.get("missing_trading_days_baostock", {}).get("count", 0)),
                "suspension_anomaly_count": susp_count,
                "suspension_anomaly_rate_pct": _pct(susp_count, union),
                "suspended_status_conflict_count": int(rc.get("SUSPENDED_STATUS_CONFLICT", 0)),
                "suspended_no_trade_count": int(rc.get("SUSPENDED_NO_TRADE_ISOLATED", 0)),
                "zero_volume_unverified_count": int(rc.get("ZERO_VOLUME_UNVERIFIED", 0)),
                "cutoff_violation_count": int(p.get("cutoff_violation_count", 0)),
                "baostock_request_count": bs_timing["request_count"],
                "baostock_request_success_rate_pct": bs_timing["success_rate_pct"],
                "baostock_avg_elapsed_s": bs_timing["avg_elapsed_s"],
                "baostock_max_elapsed_s": bs_timing["max_elapsed_s"],
                "sina_request_count": sina_timing["request_count"],
                "sina_request_success_rate_pct": sina_timing["success_rate_pct"],
                "sina_avg_elapsed_s": sina_timing["avg_elapsed_s"],
                "sina_max_elapsed_s": sina_timing["max_elapsed_s"],
                "quarantine_reason_counts_json": json.dumps(rc, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            }
        )
    rows.sort(key=lambda r: (CATEGORY_ORDER.index(r["category"]) if r["category"] in CATEGORY_ORDER else 99, r["code"]))
    return rows


def build_category_summary(per_etf_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in per_etf_rows:
        grouped[str(row["category"])].append(row)
    categories = [c for c in CATEGORY_ORDER if c in grouped] + sorted(c for c in grouped if c not in CATEGORY_ORDER)
    result: list[dict[str, Any]] = []
    for category in categories:
        items = grouped[category]
        n = len(items)
        union = sum(int(r["union_dates"]) for r in items)
        common = sum(int(r["common_dates"]) for r in items)
        qualified = sum(int(r["qualified_days"]) for r in items)
        quarantined = sum(int(r["quarantined_scope_dates"]) for r in items)
        entries = sum(int(r["quarantine_entries"]) for r in items)
        bs_ok = sum(1 for r in items if r["baostock_success"])
        sina_ok = sum(1 for r in items if r["sina_success"])
        both_ok = sum(1 for r in items if r["baostock_success"] and r["sina_success"])
        price_count = sum(int(r["price_conflict_count"]) for r in items)
        volume_count = sum(int(r["volume_anomaly_count"]) for r in items)
        amount_count = sum(int(r["amount_anomaly_count"]) for r in items)
        date_count = sum(int(r["date_missing_count"]) for r in items)
        susp_count = sum(int(r["suspension_anomaly_count"]) for r in items)
        result.append(
            {
                "category": category,
                "etf_count": n,
                "codes": ",".join(str(r["code"]) for r in items),
                "baostock_success_count": bs_ok,
                "baostock_success_rate_pct": _pct(bs_ok, n),
                "sina_success_count": sina_ok,
                "sina_success_rate_pct": _pct(sina_ok, n),
                "both_source_success_count": both_ok,
                "both_source_success_rate_pct": _pct(both_ok, n),
                "union_dates": union,
                "common_dates": common,
                "common_coverage_over_union_pct": _pct(common, union),
                "qualified_days": qualified,
                "qualified_over_common_pct": _pct(qualified, common),
                "qualified_over_union_pct": _pct(qualified, union),
                "quarantined_scope_dates": quarantined,
                "quarantined_over_union_pct": _pct(quarantined, union),
                "quarantine_entries": entries,
                "price_conflict_count": price_count,
                "price_conflict_rate_pct": _pct(price_count, common),
                "volume_anomaly_count": volume_count,
                "volume_anomaly_rate_pct": _pct(volume_count, common),
                "amount_anomaly_count": amount_count,
                "amount_anomaly_rate_pct": _pct(amount_count, common),
                "date_missing_count": date_count,
                "date_missing_rate_pct": _pct(date_count, union),
                "historical_start_gap_count": sum(int(r["historical_start_gap_count"]) for r in items),
                "single_source_missing_in_sina": sum(int(r["single_source_missing_in_sina"]) for r in items),
                "single_source_missing_in_baostock": sum(int(r["single_source_missing_in_baostock"]) for r in items),
                "missing_in_both_dates": sum(int(r["missing_in_both_dates"]) for r in items),
                "missing_trading_days_sina": sum(int(r["missing_trading_days_sina"]) for r in items),
                "missing_trading_days_baostock": sum(int(r["missing_trading_days_baostock"]) for r in items),
                "suspension_anomaly_count": susp_count,
                "suspension_anomaly_rate_pct": _pct(susp_count, union),
                "suspended_status_conflict_count": sum(int(r["suspended_status_conflict_count"]) for r in items),
                "suspended_no_trade_count": sum(int(r["suspended_no_trade_count"]) for r in items),
                "zero_volume_unverified_count": sum(int(r["zero_volume_unverified_count"]) for r in items),
                "cutoff_violation_count": sum(int(r["cutoff_violation_count"]) for r in items),
                "baostock_request_count": None,
                "baostock_request_success_rate_pct": None,
                "baostock_avg_elapsed_s": None,
                "baostock_max_elapsed_s": None,
                "sina_request_count": None,
                "sina_request_success_rate_pct": None,
                "sina_avg_elapsed_s": None,
                "sina_max_elapsed_s": None,
            }
        )
    return result


def build_category_summary_with_requests(
    per_etf_rows: list[dict[str, Any]], request_rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    category_rows = build_category_summary(per_etf_rows)
    for row in category_rows:
        codes = set(str(row["codes"]).split(","))
        bs_rows = [
            r for r in request_rows
            if str(r.get("source")) == "baostock"
            and str(r.get("interface")) == "query_history_k_data_plus"
            and str(r.get("group")) == "main"
            and str(r.get("code")) in codes
        ]
        sina_rows = [
            r for r in request_rows
            if str(r.get("source")) == "sina"
            and str(r.get("interface")) == "fund_etf_hist_sina"
            and str(r.get("group")) == "main"
            and str(r.get("code")) in codes
        ]
        bs_t = _timing(bs_rows)
        sina_t = _timing(sina_rows)
        row.update(
            {
                "baostock_request_count": bs_t["request_count"],
                "baostock_request_success_rate_pct": bs_t["success_rate_pct"],
                "baostock_avg_elapsed_s": bs_t["avg_elapsed_s"],
                "baostock_max_elapsed_s": bs_t["max_elapsed_s"],
                "sina_request_count": sina_t["request_count"],
                "sina_request_success_rate_pct": sina_t["success_rate_pct"],
                "sina_avg_elapsed_s": sina_t["avg_elapsed_s"],
                "sina_max_elapsed_s": sina_t["max_elapsed_s"],
            }
        )
    # keep category order stable
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    category_rows.sort(key=lambda r: order.get(r["category"], 99))
    return category_rows


def build_request_timing_summary(request_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groupers: list[tuple[str, str, str, str | None, str | None, str | None]] = [
        ("baostock", "query_history_k_data_plus", "all", "baostock", "query_history_k_data_plus", None),
        ("baostock", "query_history_k_data_plus", "main", "baostock", "query_history_k_data_plus", "main"),
        ("baostock", "query_history_k_data_plus", "repeat_check", "baostock", "query_history_k_data_plus", "repeat_check"),
        ("sina", "fund_etf_hist_sina", "all", "sina", "fund_etf_hist_sina", None),
        ("sina", "fund_etf_hist_sina", "main", "sina", "fund_etf_hist_sina", "main"),
        ("sina", "fund_etf_hist_sina", "repeat_check", "sina", "fund_etf_hist_sina", "repeat_check"),
        ("baostock", "login", "session", "baostock", "login", None),
        ("baostock", "logout", "session", "baostock", "logout", None),
    ]
    result = []
    for source, interface, scope, f_source, f_interface, f_group in groupers:
        rows = [
            r for r in request_rows
            if str(r.get("source")) == f_source
            and str(r.get("interface")) == f_interface
            and (f_group is None or str(r.get("group")) == f_group)
        ]
        t = _timing(rows)
        result.append(
            {
                "source": source,
                "interface": interface,
                "scope": scope,
                "request_count": t["request_count"],
                "ok_count": t["ok_count"],
                "success_rate_pct": t["success_rate_pct"],
                "avg_elapsed_s": t["avg_elapsed_s"],
                "max_elapsed_s": t["max_elapsed_s"],
                "total_elapsed_s": t["total_elapsed_s"],
            }
        )
    return result


def build_focus_bond_price_conflicts(per_etf_rows: list[dict[str, Any]], quarantine_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bond_codes = {str(r["code"]) for r in per_etf_rows if r["category"] == "债券"}
    out = []
    for q in quarantine_rows:
        if str(q.get("code")) in bond_codes and q.get("reason_code") == "PRICE_CONFLICT":
            out.append(q)
    out.sort(key=lambda r: (str(r.get("code")), str(r.get("trade_date"))))
    return out


def build_focus_crossborder_missing(per_etf_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in per_etf_rows:
        if r["category"] != "跨境/QDII":
            continue
        out.append(
            {
                "code": r["code"],
                "name": r["name"],
                "baostock_first_date": r["baostock_first_date"],
                "sina_first_date": r["sina_first_date"],
                "common_dates": r["common_dates"],
                "union_dates": r["union_dates"],
                "common_coverage_over_union_pct": r["common_coverage_over_union_pct"],
                "historical_start_gap_count": r["historical_start_gap_count"],
                "historical_start_gap_first_date": r["historical_start_gap_first_date"],
                "historical_start_gap_last_date": r["historical_start_gap_last_date"],
                "single_source_missing_in_sina": r["single_source_missing_in_sina"],
                "missing_trading_days_sina": r["missing_trading_days_sina"],
                "missing_trading_days_baostock": r["missing_trading_days_baostock"],
                "missing_in_both_dates": r["missing_in_both_dates"],
            }
        )
    return out


def build_focus_szse_zero_anomalies(quarantine_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    allowed = {"ZERO_VOLUME_ANOMALY", "ZERO_AMOUNT_ANOMALY", "ZERO_VOLUME_UNVERIFIED", "ZERO_VOLUME_BOTH_UNVERIFIED", "ZERO_AMOUNT_BOTH_UNVERIFIED"}
    out = []
    for q in quarantine_rows:
        if str(q.get("exchange")).upper() == "SZSE" and q.get("reason_code") in allowed:
            out.append(q)
    out.sort(key=lambda r: (str(r.get("code")), str(r.get("trade_date")), str(r.get("reason_code"))))
    return out


def build_stage1_comparison(stage1_summary: dict[str, Any], stage2a_summary: dict[str, Any]) -> list[dict[str, Any]]:
    s1 = {str(p["code"]): p for p in stage1_summary.get("per_etf", [])}
    s2 = {str(p["code"]): p for p in stage2a_summary.get("per_etf", [])}
    out = []
    for code in [str(p["code"]) for p in stage1_summary.get("per_etf", [])]:
        a = s1[code]
        b = s2.get(code)
        if b is None:
            out.append({"code": code, "present_in_stage2a": False})
            continue
        fields = [
            "union_dates", "common_dates", "qualified_days", "quarantined_scope_dates",
            "baostock_raw_rows", "sina_raw_rows", "baostock_first_date", "sina_first_date",
        ]
        row: dict[str, Any] = {"code": code, "name": b.get("name"), "present_in_stage2a": True}
        all_equal = True
        for field in fields:
            av = a.get(field)
            bv = b.get(field)
            row[f"stage1_{field}"] = av
            row[f"stage2a_{field}"] = bv
            same = av == bv
            row[f"same_{field}"] = same
            all_equal = all_equal and same
        ar = a.get("quarantine_reason_counts", {})
        br = b.get("quarantine_reason_counts", {})
        row["stage1_reasons_json"] = json.dumps(ar, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        row["stage2a_reasons_json"] = json.dumps(br, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        row["same_reason_counts"] = ar == br
        row["identical_core_metrics"] = bool(all_equal and ar == br)
        out.append(row)
    return out


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        keys: list[str] = []
        for row in rows:
            for key in row:
                if key not in keys:
                    keys.append(key)
        fieldnames = keys
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            clean = {}
            for key in fieldnames:
                value = row.get(key)
                if value is None:
                    clean[key] = ""
                elif isinstance(value, bool):
                    clean[key] = "true" if value else "false"
                elif isinstance(value, (dict, list)):
                    clean[key] = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                else:
                    clean[key] = value
            writer.writerow(clean)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
