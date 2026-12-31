"""Stage 2B analysis helpers for the 100-ETF shadow validation.

Pure functions over Stage 2A baseline + Stage 2B new-collection summaries and
quarantine rows. No quality rule or threshold is changed here; these helpers
only classify and aggregate known vs new anomalies and date-gap semantics.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any, Iterable

# Known Sina SZSE zero volume/amount supplier dates confirmed in Stage 2A triage.
STAGE2A_KNOWN_ZERO_DATES = (
    "2023-12-11", "2023-12-12", "2023-12-13", "2023-12-14",
    "2023-12-15", "2023-12-18", "2023-12-19", "2024-11-01",
)

ZERO_ANOMALY_REASONS = (
    "ZERO_VOLUME_ANOMALY", "ZERO_AMOUNT_ANOMALY", "ZERO_VOLUME_UNVERIFIED",
    "ZERO_VOLUME_BOTH_UNVERIFIED", "ZERO_AMOUNT_BOTH_UNVERIFIED",
)
PRICE_CONFLICT_REASON = "PRICE_CONFLICT"
SUSPENDED_STATUS_REASON = "SUSPENDED_STATUS_CONFLICT"
SUSPENDED_NO_TRADE_REASON = "SUSPENDED_NO_TRADE_ISOLATED"
HISTORICAL_START_GAP_REASON = "HISTORICAL_START_GAP"
MISSING_IN_SINA_REASON = "SINGLE_SOURCE_DATE_MISSING_IN_SINA"
MISSING_IN_BAOSTOCK_REASON = "SINGLE_SOURCE_DATE_MISSING_IN_BAOSTOCK"
MISSING_IN_BOTH_REASON = "MISSING_TRADING_DAY_IN_BOTH_SOURCES"


def _detail(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("detail_json")
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _sorted_counter(values: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(str(v) for v in values if v not in (None, "")).items()))


def split_zero_anomalies(
    quarantine_rows: Iterable[dict[str, Any]],
    known_dates: Iterable[str] = STAGE2A_KNOWN_ZERO_DATES,
) -> dict[str, Any]:
    """Split Sina/zero-volume anomaly rows into known SZSE supplier pattern vs new.

    Known pattern is deliberately narrow: exchange == SZSE and trade_date in
    the 8 Stage 2A confirmed dates. Everything else with a zero-volume/amount
    reason is classified as a new/anomaly candidate for inspection.
    """
    known_date_set = set(known_dates)
    grouped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    raw_entries = 0
    for row in quarantine_rows:
        reason = str(row.get("reason_code") or "")
        if reason not in ZERO_ANOMALY_REASONS:
            continue
        raw_entries += 1
        key = (
            str(row.get("code") or ""),
            str(row.get("exchange") or ""),
            str(row.get("name") or ""),
            str(row.get("trade_date") or ""),
        )
        item = grouped.setdefault(
            key,
            {
                "code": key[0],
                "exchange": key[1],
                "name": key[2],
                "trade_date": key[3],
                "reasons": [],
                "details": [],
            },
        )
        if reason not in item["reasons"]:
            item["reasons"].append(reason)
        item["details"].append({"reason_code": reason, "detail": _detail(row)})

    known_items: list[dict[str, Any]] = []
    new_items: list[dict[str, Any]] = []
    for item in sorted(grouped.values(), key=lambda x: (x["code"], x["trade_date"])):
        item["reasons"] = sorted(item["reasons"])
        if item["exchange"] == "SZSE" and item["trade_date"] in known_date_set:
            known_items.append(item)
        else:
            new_items.append(item)

    def _summary(items: list[dict[str, Any]]) -> dict[str, Any]:
        by_date = _sorted_counter(x["trade_date"] for x in items)
        by_code = _sorted_counter(x["code"] for x in items)
        by_exchange = _sorted_counter(x["exchange"] for x in items)
        return {
            "code_date_count": len(items),
            "reason_entry_count": sum(len(x["reasons"]) for x in items),
            "by_date": by_date,
            "by_code": by_code,
            "by_exchange": by_exchange,
            "dates_count": len(by_date),
            "codes_count": len(by_code),
            "items": items,
        }

    return {
        "known_dates": list(known_dates),
        "raw_reason_entry_count": raw_entries,
        "known_szse_supplier_pattern": _summary(known_items),
        "new_zero_anomalies": _summary(new_items),
    }


def summarize_suspension(quarantine_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(quarantine_rows)

    def _one(reason_code: str) -> dict[str, Any]:
        grouped: dict[tuple[str, str], dict[str, Any]] = {}
        total_entries = 0
        for row in rows:
            if str(row.get("reason_code") or "") != reason_code:
                continue
            total_entries += 1
            key = (str(row.get("code") or ""), str(row.get("trade_date") or ""))
            item = grouped.setdefault(
                key,
                {
                    "code": key[0],
                    "exchange": str(row.get("exchange") or ""),
                    "name": str(row.get("name") or ""),
                    "trade_date": key[1],
                    "rule_id": str(row.get("rule_id") or ""),
                    "details": [],
                },
            )
            item["details"].append(_detail(row))
        items = [grouped[k] for k in sorted(grouped)]
        return {
            "reason_code": reason_code,
            "entry_count": total_entries,
            "code_date_count": len(items),
            "by_code": _sorted_counter(x["code"] for x in items),
            "by_date": _sorted_counter(x["trade_date"] for x in items),
            "codes_count": len({x["code"] for x in items}),
            "items": items,
        }

    return {
        "suspended_status_conflict": _one(SUSPENDED_STATUS_REASON),
        "suspended_no_trade_isolated": _one(SUSPENDED_NO_TRADE_REASON),
    }


def summarize_price_conflicts(quarantine_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    total_entries = 0
    for row in quarantine_rows:
        if str(row.get("reason_code") or "") != PRICE_CONFLICT_REASON:
            continue
        total_entries += 1
        key = (str(row.get("code") or ""), str(row.get("trade_date") or ""))
        detail = _detail(row)
        fields = detail.get("fields") if isinstance(detail.get("fields"), dict) else {}
        item = grouped.setdefault(
            key,
            {
                "code": key[0],
                "exchange": str(row.get("exchange") or ""),
                "name": str(row.get("name") or ""),
                "trade_date": key[1],
                "rule_id": str(row.get("rule_id") or ""),
                "fields": [],
                "field_details": {},
                "thresholds": detail.get("thresholds") or {},
            },
        )
        for field_name, field_detail in fields.items():
            if field_name not in item["fields"]:
                item["fields"].append(field_name)
            item["field_details"][field_name] = field_detail
    items = []
    for key in sorted(grouped):
        item = grouped[key]
        item["fields"] = sorted(item["fields"])
        items.append(item)
    field_counts: Counter[str] = Counter()
    for item in items:
        for field_name in item["fields"]:
            field_counts[field_name] += 1
    return {
        "reason_code": PRICE_CONFLICT_REASON,
        "entry_count": total_entries,
        "code_date_count": len(items),
        "by_code": _sorted_counter(x["code"] for x in items),
        "by_date": _sorted_counter(x["trade_date"] for x in items),
        "by_field": dict(sorted(field_counts.items())),
        "codes_count": len({x["code"] for x in items}),
        "dates_count": len({x["trade_date"] for x in items}),
        "items": items,
    }


def summarize_date_gaps(
    quarantine_rows: Iterable[dict[str, Any]],
    per_etf_rows: Iterable[dict[str, Any]],
    ipo_dates: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Classify gaps into pre-listing, vendor coverage shortfall and window missing."""
    ipo_dates = {str(k): str(v) for k, v in (ipo_dates or {}).items() if v}
    rows = list(quarantine_rows)
    per_etf_list = list(per_etf_rows)

    pre_listing_items: list[dict[str, Any]] = []
    vendor_items: list[dict[str, Any]] = []
    sina_zero_missing_items: list[dict[str, Any]] = []
    sina_trading_missing_items: list[dict[str, Any]] = []
    bs_zero_missing_items: list[dict[str, Any]] = []
    bs_trading_missing_items: list[dict[str, Any]] = []
    missing_both_items: list[dict[str, Any]] = []
    counts = Counter()

    for row in rows:
        reason = str(row.get("reason_code") or "")
        if reason not in {
            HISTORICAL_START_GAP_REASON, MISSING_IN_SINA_REASON,
            MISSING_IN_BAOSTOCK_REASON, MISSING_IN_BOTH_REASON,
        }:
            continue
        counts[reason] += 1
        code = str(row.get("code") or "")
        trade_date = str(row.get("trade_date") or "")
        detail = _detail(row)
        base_item = {
            "code": code,
            "exchange": str(row.get("exchange") or ""),
            "name": str(row.get("name") or ""),
            "trade_date": trade_date,
            "reason_code": reason,
            "detail": detail,
        }
        if reason == HISTORICAL_START_GAP_REASON:
            ipo = ipo_dates.get(code, "")
            if ipo and trade_date < ipo:
                pre_listing_items.append(base_item)
            else:
                vendor_items.append(base_item)
        elif reason == MISSING_IN_SINA_REASON:
            detail_trade = detail.get("present_in") == "baostock" or detail.get("missing_in") == "sina"
            bar = detail.get("bar") if isinstance(detail.get("bar"), dict) else {}
            vol = str(bar.get("volume_shares") or "")
            if detail_trade and vol in {"0", "-0"}:
                sina_zero_missing_items.append(base_item)
            else:
                sina_trading_missing_items.append(base_item)
        elif reason == MISSING_IN_BAOSTOCK_REASON:
            bar = detail.get("bar") if isinstance(detail.get("bar"), dict) else {}
            vol = str(bar.get("volume_shares") or "")
            if vol in {"0", "-0"}:
                bs_zero_missing_items.append(base_item)
            else:
                bs_trading_missing_items.append(base_item)
        elif reason == MISSING_IN_BOTH_REASON:
            missing_both_items.append(base_item)

    def _summ(items: list[dict[str, Any]], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        out = {
            "count": len(items),
            "by_code": _sorted_counter(x["code"] for x in items),
            "codes_count": len({x["code"] for x in items}),
            "items": items,
        }
        if extra:
            out.update(extra)
        return out

    # Check source first dates against Baostock ipo_date (listing date proxy).
    bs_first_after_ipo: list[dict[str, str]] = []
    sina_first_after_ipo: list[dict[str, str]] = []
    bs_first_before_ipo: list[dict[str, str]] = []
    sina_first_before_ipo: list[dict[str, str]] = []
    samples_with_ipo = 0
    for p in per_etf_list:
        code = str(p.get("code") or "")
        ipo = ipo_dates.get(code, "")
        if not ipo:
            continue
        samples_with_ipo += 1
        for src, bucket_after, bucket_before in (
            ("baostock", bs_first_after_ipo, bs_first_before_ipo),
            ("sina", sina_first_after_ipo, sina_first_before_ipo),
        ):
            first = p.get(f"{src}_first_date")
            if first and str(first) > ipo:
                bucket_after.append({"code": code, "ipo_date": ipo, f"{src}_first_date": str(first)})
            if first and str(first) < ipo:
                bucket_before.append({"code": code, "ipo_date": ipo, f"{src}_first_date": str(first)})

    # Deduplicate vendor coverage count from per_etf historical_start_gap count
    # (all historical gap rows are already in vendor_items unless pre-listing).
    return {
        "pre_listing": _summ(pre_listing_items, {"note": "dates before proxy IPO date; expected 0; not counted as missing"}),
        "vendor_historical_coverage_shortfall": _summ(vendor_items),
        "window_intermediate_missing": {
            "rule_entry_counts": dict(sorted(counts.items())),
            "single_source_missing_in_sina": {
                "total": len(sina_zero_missing_items) + len(sina_trading_missing_items),
                "zero_volume_linked": _summ(sina_zero_missing_items),
                "nonzero_trading_missing": _summ(sina_trading_missing_items),
            },
            "single_source_missing_in_baostock": {
                "total": len(bs_zero_missing_items) + len(bs_trading_missing_items),
                "zero_volume_linked": _summ(bs_zero_missing_items),
                "nonzero_trading_missing": _summ(bs_trading_missing_items),
            },
            "missing_in_both": _summ(missing_both_items),
        },
        "first_date_vs_ipo": {
            "samples_with_ipo_date": samples_with_ipo,
            "baostock_first_after_ipo": bs_first_after_ipo,
            "sina_first_after_ipo": sina_first_after_ipo,
            "baostock_first_before_ipo": bs_first_before_ipo,
            "sina_first_before_ipo": sina_first_before_ipo,
            "pre_listing_record_detected": bool(bs_first_before_ipo or sina_first_before_ipo),
        },
    }


def aggregate_totals(per_etf_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    per_etf = list(per_etf_rows)
    n = len(per_etf)
    reason_totals: Counter[str] = Counter()
    reason_by_etf: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in per_etf:
        for reason, count in (p.get("quarantine_reason_counts") or {}).items():
            reason_totals[reason] += int(count)
            reason_by_etf[reason].append({"code": p.get("code"), "count": int(count)})
    bs_ok = sum(1 for p in per_etf if p.get("baostock_status") == "OK" and int(p.get("baostock_parsed_rows") or 0) > 0)
    sina_ok = sum(1 for p in per_etf if p.get("sina_status") == "OK" and int(p.get("sina_parsed_rows") or 0) > 0)
    total_common = sum(int(p.get("common_dates") or 0) for p in per_etf)
    total_union = sum(int(p.get("union_dates") or 0) for p in per_etf)

    def _pct(a: int, b: int) -> float | None:
        return round(a / b * 100.0, 4) if b else None

    return {
        "etf_count": n,
        "baostock_success_count": bs_ok,
        "sina_success_count": sina_ok,
        "baostock_success_rate_pct": _pct(bs_ok, n),
        "sina_success_rate_pct": _pct(sina_ok, n),
        "total_common_dates": total_common,
        "total_union_dates": total_union,
        "overall_common_coverage_over_union_pct": _pct(total_common, total_union),
        "total_qualified_days": sum(int(p.get("qualified_days") or 0) for p in per_etf),
        "total_quarantined_scope_dates": sum(int(p.get("quarantined_scope_dates") or 0) for p in per_etf),
        "total_quarantine_entries": sum(int(p.get("quarantine_entries") or 0) for p in per_etf),
        "total_cutoff_violation_dates": sum(int(p.get("cutoff_violation_count") or 0) for p in per_etf),
        "total_historical_start_gap_dates": sum(int((p.get("historical_start_gap") or {}).get("count") or 0) for p in per_etf),
        "total_missing_trading_days_baostock": sum(int((p.get("missing_trading_days_baostock") or {}).get("count") or 0) for p in per_etf),
        "total_missing_trading_days_sina": sum(int((p.get("missing_trading_days_sina") or {}).get("count") or 0) for p in per_etf),
        "total_missing_in_both_dates": sum(int((p.get("missing_in_both_dates") or {}).get("count") or 0) for p in per_etf),
        "reason_totals": dict(sorted(reason_totals.items())),
        "reason_by_etf": {k: sorted(v, key=lambda x: str(x["code"])) for k, v in sorted(reason_by_etf.items())},
        "forward_filled_rows": 0,
        "imputed_zero_rows": 0,
        "silent_source_selected_rows": 0,
    }


def build_baseline_preservation(
    stage2a_per_etf: Iterable[dict[str, Any]],
    combined_per_etf: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    base = {str(p["code"]): p for p in stage2a_per_etf}
    comb = {str(p["code"]): p for p in combined_per_etf}
    fields = [
        "union_dates", "common_dates", "qualified_days", "quarantined_scope_dates",
        "quarantine_entries", "baostock_raw_rows", "sina_raw_rows",
        "baostock_first_date", "sina_first_date",
    ]
    rows: list[dict[str, Any]] = []
    for code in sorted(base):
        a = base[code]
        b = comb.get(code)
        if b is None:
            rows.append({"code": code, "present_in_combined": False, "identical_core_metrics": False})
            continue
        row: dict[str, Any] = {"code": code, "name": b.get("name"), "present_in_combined": True}
        all_same = True
        for field in fields:
            same = a.get(field) == b.get(field)
            row[f"stage2a_{field}"] = a.get(field)
            row[f"combined_{field}"] = b.get(field)
            row[f"same_{field}"] = same
            all_same = all_same and same
        same_reasons = (a.get("quarantine_reason_counts") or {}) == (b.get("quarantine_reason_counts") or {})
        row["same_reason_counts"] = same_reasons
        row["identical_core_metrics"] = bool(all_same and same_reasons)
        rows.append(row)
    return rows

def summarize_request_log(request_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Derive the canonical request summary directly from request_log rows."""
    rows = list(request_rows)
    by_source = Counter(str(r.get("source") or "") for r in rows)
    by_group = Counter(str(r.get("group") or "") for r in rows)
    by_interface = Counter(f"{r.get('source')}:{r.get('interface')}" for r in rows)
    by_source_status: dict[str, dict[str, int]] = {}
    for source in sorted(by_source):
        by_source_status[source] = dict(sorted(
            Counter(str(r.get("status") or "") for r in rows if str(r.get("source") or "") == source).items()
        ))
    return {
        "total_requests": len(rows),
        "by_source": dict(sorted(by_source.items())),
        "by_source_status": by_source_status,
        "by_interface": dict(sorted(by_interface.items())),
        "by_group": dict(sorted(by_group.items())),
        "rate_limit_events": sum(1 for r in rows if str(r.get("status") or "") == "RATE_LIMITED"),
        "skipped_after_rate_limit": sum(1 for r in rows if str(r.get("status") or "") == "SKIPPED_RATE_LIMITED"),
        "retry_attempts": sum(max(0, int(float(r.get("attempt") or 0)) - 1) for r in rows),
        "eastmoney_push2_calls": sum(1 for r in rows if "eastmoney" in str(r.get("source") or "").lower()),
        "tushare_calls": sum(1 for r in rows if "tushare" in str(r.get("source") or "").lower()),
    }


def validate_request_consistency(
    request_rows: Iterable[dict[str, Any]],
    raw_manifest_rows: Iterable[dict[str, Any]],
    collection_summary: dict[str, Any],
    *,
    repeat_consistency: dict[str, Any] | None = None,
    analysis_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cross-check request log, raw manifest, collection summary and final summary.

    Direct source of truth is request_log rows; collection_summary must agree,
    raw_manifest must correspond 1:1 with main/repeat history requests (same
    source/code/group/raw_path/raw_sha256), and repeat_check must contain both
    sources for every repeated code with identical raw and content hashes.
    """
    requests = list(request_rows)
    raw_rows = list(raw_manifest_rows)
    errors: list[str] = []
    derived = summarize_request_log(requests)
    collection_req = collection_summary.get("request_summary") if isinstance(collection_summary, dict) else None
    collection_matches = collection_req == derived
    if not collection_matches:
        errors.append("request_log summary != collection_summary.request_summary")
    if sum(derived["by_group"].values()) != derived["total_requests"]:
        errors.append("by_group sum != total_requests")
    if sum(derived["by_source"].values()) != derived["total_requests"]:
        errors.append("by_source sum != total_requests")

    history_requests = [r for r in requests if str(r.get("group") or "") in {"main", "repeat_check"}]
    session_requests = [r for r in requests if str(r.get("group") or "") == "session"]
    if any(str(r.get("raw_path") or "") for r in session_requests):
        errors.append("session request unexpectedly has raw_path")
    if any(not str(r.get("raw_path") or "") for r in history_requests):
        errors.append("history request missing raw_path")
    request_key_map = {
        (str(r.get("source") or ""), str(r.get("code") or ""), str(r.get("group") or ""), str(r.get("raw_path") or "")): str(r.get("raw_sha256") or "")
        for r in history_requests
    }
    raw_key_map = {
        (str(r.get("source") or ""), str(r.get("code") or ""), str(r.get("group") or ""), str(r.get("raw_path") or "")): str(r.get("raw_sha256") or "")
        for r in raw_rows
    }
    raw_manifest_matches = len(history_requests) == len(raw_rows) and request_key_map == raw_key_map
    if len(history_requests) != len(raw_rows):
        errors.append(f"history request count {len(history_requests)} != raw manifest rows {len(raw_rows)}")
    if request_key_map != raw_key_map:
        errors.append("history request keys/hashes != raw_manifest keys/hashes")

    repeat_rows = [r for r in history_requests if str(r.get("group") or "") == "repeat_check"]
    repeat_codes = sorted({str(r.get("code") or "") for r in repeat_rows})
    repeat_pairs = {(str(r.get("code") or ""), str(r.get("source") or "")) for r in repeat_rows}
    repeat_both_sources = bool(repeat_codes) and all(
        (code, source) in repeat_pairs for code in repeat_codes for source in ("baostock", "sina")
    ) and len(repeat_rows) == len(repeat_codes) * 2
    if not repeat_both_sources:
        errors.append("repeat_check requests do not cover both sources for every repeated code")
    repeat_raw_count = sum(1 for r in raw_rows if str(r.get("group") or "") == "repeat_check")
    if repeat_raw_count != len(repeat_rows):
        errors.append("repeat raw manifest rows != repeat requests")

    repeat_hash_ok: bool | None = None
    if repeat_consistency is not None:
        rep_codes = [str(c) for c in (repeat_consistency.get("codes") or [])]
        repeat_hash_ok = True
        if sorted(rep_codes) != repeat_codes:
            repeat_hash_ok = False
            errors.append("repeat_consistency.codes != repeat_check request codes")
        if repeat_consistency.get("all_content_hash_consistent") is not True:
            repeat_hash_ok = False
            errors.append("repeat_consistency.all_content_hash_consistent is not true")
        for code in rep_codes:
            result = (repeat_consistency.get("results") or {}).get(code) or {}
            sources = result.get("sources") or {}
            for source in ("baostock", "sina"):
                item = sources.get(source) or {}
                if item.get("same_raw_sha256") is not True or item.get("same_content_sha256") is not True:
                    repeat_hash_ok = False
                    errors.append(f"repeat hash mismatch: {code}/{source}")

    analysis_checked = False
    analysis_matches: bool | None = None
    if analysis_summary is not None:
        analysis_checked = True
        analysis_matches = True
        if analysis_summary.get("request_summary") != derived:
            analysis_matches = False
            errors.append("analysis_summary.request_summary != derived request summary")
        new50_req = ((analysis_summary.get("new50_collection") or {}).get("request_summary"))
        if new50_req != derived:
            analysis_matches = False
            errors.append("analysis_summary.new50_collection.request_summary != derived request summary")
        baseline = analysis_summary.get("baseline_stage2a") or {}
        if "request_summary" in baseline:
            analysis_matches = False
            errors.append("baseline_stage2a.request_summary must be renamed baseline_request_summary to avoid 114/126 confusion")

    return {
        "all_consistent": not errors,
        "errors": errors,
        "derived_request_summary": derived,
        "request_log_rows": len(requests),
        "raw_manifest_rows": len(raw_rows),
        "collection_summary_total_requests": (collection_req or {}).get("total_requests") if isinstance(collection_req, dict) else None,
        "collection_summary_matches_request_log": collection_matches,
        "raw_manifest_matches_history_requests": raw_manifest_matches,
        "session_request_rows": len(session_requests),
        "history_request_rows": len(history_requests),
        "repeat_request_rows": len(repeat_rows),
        "repeat_raw_manifest_rows": repeat_raw_count,
        "repeat_codes_count": len(repeat_codes),
        "repeat_both_sources_complete": repeat_both_sources,
        "repeat_hash_consistency_ok": repeat_hash_ok,
        "analysis_summary_checked": analysis_checked,
        "analysis_summary_matches_request_log": analysis_matches,
    }