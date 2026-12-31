from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import pytest

from app.p0_1a.config import (
    AUTHORIZED_STAGE1_CODES,
    AUTHORIZED_STAGE2A_CODES,
    AUTHORIZED_STAGE2B_CODES,
    AUTHORIZED_STAGE2B_NEW_CODES,
    ConfigError,
    DEFAULT_STAGE2B_CONFIG_PATH,
    load_rule_config,
    load_stage2a_config,
    load_stage2b_config,
)
from app.p0_1a.stage2b_analysis import (
    STAGE2A_KNOWN_ZERO_DATES,
    aggregate_totals,
    build_baseline_preservation,
    split_zero_anomalies,
    summarize_date_gaps,
    summarize_price_conflicts,
    summarize_request_log,
    summarize_suspension,
    validate_request_consistency,
)


def test_stage2b_config_100_retains_stage2a_and_rules_unchanged():
    s1 = load_rule_config()
    s2a = load_stage2a_config()
    s2b = load_stage2b_config()
    assert s2b.config_version == "p0_1a_stage2b_100_config_v1.0.0"
    assert s2b.rule_version == s1.rule_version == s2a.rule_version
    assert s2b.scope["sample_policy"] == "stage2b_active_etf_100"
    assert len(s2b.samples) == 100
    assert len(AUTHORIZED_STAGE2B_CODES) == 100
    assert len(AUTHORIZED_STAGE2B_NEW_CODES) == 50
    codes = [s.code for s in s2b.samples]
    assert len(set(codes)) == 100
    assert tuple(codes[:50]) == AUTHORIZED_STAGE2A_CODES
    assert tuple(codes) == AUTHORIZED_STAGE2B_CODES
    assert [s.code for s in s2b.samples[:50]] == [s.code for s in s2a.samples]
    assert set(AUTHORIZED_STAGE1_CODES).issubset(codes)
    assert set(AUTHORIZED_STAGE2A_CODES).isdisjoint(AUTHORIZED_STAGE2B_NEW_CODES)
    assert not {"159895", "510260", "510110"} & set(codes)
    assert not {"508000", "180101"} & set(codes)

    assert s2b.thresholds.as_dict() == s1.thresholds.as_dict() == s2a.thresholds.as_dict()
    assert s2b.threshold_notes == s1.threshold_notes == s2a.threshold_notes
    assert s2b.quality == s1.quality == s2a.quality
    assert s2b.request == s1.request == s2a.request
    assert s2b.cutoff == s1.cutoff == s2a.cutoff
    assert s2b.sources == s1.sources == s2a.sources
    assert s2b.history_start_date == "2000-01-01"
    assert s2b.request.min_interval_seconds == 0.35
    assert s2b.sources["eastmoney_push2"]["enabled"] is False
    assert s2b.sources["tushare"]["enabled"] is False
    assert s2b.scope["allow_full_market"] is False
    assert s2b.scope["collect_baostock_aux_adjusted"] is False

    raw_samples = s2b.raw["scope"]["samples"]
    assert len(raw_samples) == 100
    assert sum(1 for x in raw_samples if x.get("is_stage2a_retained")) == 50
    assert sum(1 for x in raw_samples if x.get("is_stage2b_new")) == 50
    assert sum(1 for x in raw_samples if x.get("is_stage1_retained")) == 12
    new_entries = [x for x in raw_samples if x.get("is_stage2b_new")]
    assert len(new_entries) == 50
    assert all(x.get("selection_reason") for x in new_entries)
    assert all(x.get("selection_source") for x in new_entries)
    assert all(not x.get("is_stage2a_retained") for x in new_entries)
    cats = {}
    for s in s2b.samples:
        cats[s.category] = cats.get(s.category, 0) + 1
    assert cats == {"A股宽基": 19, "行业主题": 38, "跨境/QDII": 18, "黄金": 7, "债券": 15, "商品": 3}
    sel = s2b.raw["sample_selection"]
    assert sel["total_samples"] == 100
    assert sel["stage2a_retained_count"] == 50
    assert sel["stage2b_new_count"] == 50
    assert sel["category_counts"] == cats
    assert sel["reit_support"]["dual_source_supported"] is False
    assert sel["reit_support"]["included_in_50"] is False
    assert s2b.stage == "P0-1A Stage 2B 100-ETF shadow validation"


def _bad_config(tmp_path, raw):
    p = tmp_path / "bad_stage2b.json"
    p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return p


def test_stage2b_config_rejects_scope_and_policy_violations(tmp_path):
    raw = json.loads(Path(DEFAULT_STAGE2B_CONFIG_PATH).read_text(encoding="utf-8"))

    # 99 samples (drop one new sample)
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"].pop()
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # 101 samples (append delisted)
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"].append({"code": "159895", "exchange": "SZSE", "name": "退市样本", "category": "商品"})
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Replace one retained Stage 2A sample with a new sample (still 100, still active)
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"][20]["code"] = "510310"
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Replace a new sample with a delisted ETF (same length, changed order/new set)
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"][60] = {"code": "510260", "exchange": "SZSE", "name": "退市样本", "category": "商品"}
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Duplicate within new samples
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"][99]["code"] = bad["scope"]["samples"][50]["code"]
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Unknown sample policy
    bad = copy.deepcopy(raw)
    bad["scope"]["sample_policy"] = "full_market"
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Eastmoney enabled
    bad = copy.deepcopy(raw)
    bad["sources"]["eastmoney_push2"]["enabled"] = True
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Tushare enabled
    bad = copy.deepcopy(raw)
    bad["sources"]["tushare"]["enabled"] = True
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Threshold loosened to zero
    bad = copy.deepcopy(raw)
    bad["thresholds"]["price_abs_yuan"] = "0"
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))

    # Full-market scope flag
    bad = copy.deepcopy(raw)
    bad["scope"]["allow_full_market"] = True
    with pytest.raises(ConfigError):
        load_stage2b_config(_bad_config(tmp_path, bad))


def _q(code, exchange, name, date, rule, reason, detail=None):
    return {
        "code": code, "exchange": exchange, "name": name, "trade_date": date,
        "rule_id": rule, "reason_code": reason,
        "detail_json": json.dumps(detail or {}, ensure_ascii=False),
    }


def test_stage2b_zero_anomaly_split_known_vs_new():
    rows = [
        _q("159915", "SZSE", "创业板ETF", "2024-11-01", "VOL-01", "ZERO_VOLUME_ANOMALY", {"baostock": "100", "sina": "0"}),
        _q("159915", "SZSE", "创业板ETF", "2024-11-01", "AMT-01", "ZERO_AMOUNT_ANOMALY", {"baostock": "100", "sina": "0"}),
        _q("159915", "SZSE", "创业板ETF", "2024-11-01", "SUSP-01", "ZERO_VOLUME_UNVERIFIED", {"source": "sina"}),
        _q("159915", "SZSE", "创业板ETF", "2024-11-02", "VOL-01", "ZERO_VOLUME_ANOMALY", {"baostock": "100", "sina": "0"}),
        _q("510310", "SSE", "沪深300ETF", "2023-12-11", "VOL-01", "ZERO_VOLUME_ANOMALY", {"baostock": "100", "sina": "0"}),
    ]
    out = split_zero_anomalies(rows)
    assert STAGE2A_KNOWN_ZERO_DATES[0] == "2023-12-11"
    known = out["known_szse_supplier_pattern"]
    new = out["new_zero_anomalies"]
    assert known["code_date_count"] == 1
    assert known["by_code"] == {"159915": 1}
    assert known["by_date"] == {"2024-11-01": 1}
    assert known["items"][0]["reasons"] == ["ZERO_AMOUNT_ANOMALY", "ZERO_VOLUME_ANOMALY", "ZERO_VOLUME_UNVERIFIED"]
    assert new["code_date_count"] == 2
    assert new["by_code"] == {"159915": 1, "510310": 1}
    assert new["by_date"] == {"2023-12-11": 1, "2024-11-02": 1}
    assert out["raw_reason_entry_count"] == 5


def test_stage2b_suspension_price_and_date_gap_summaries():
    rows = [
        _q("159936", "SZSE", "可选消费ETF", "2015-12-31", "SUSP-01", "SUSPENDED_STATUS_CONFLICT", {"tradestatus": "1", "volume_shares": "0"}),
        _q("159936", "SZSE", "可选消费ETF", "2015-12-31", "DATE-01", "SINGLE_SOURCE_DATE_MISSING_IN_SINA", {"present_in": "baostock", "missing_in": "sina", "bar": {"volume_shares": "0"}}),
        _q("512010", "SSE", "医药ETF", "2021-06-25", "SUSP-01", "SUSPENDED_NO_TRADE_ISOLATED", {"tradestatus": "0", "volume_shares": "0"}),
        _q("511260", "SSE", "十年国债ETF", "2018-01-25", "PRICE-01", "PRICE_CONFLICT", {"fields": {"close": {"baostock": "97.816", "sina": "97.502"}}}),
        _q("513050", "SSE", "中概ETF", "2017-07-03", "DATE-01", "SINGLE_SOURCE_DATE_MISSING_IN_SINA", {"present_in": "baostock", "missing_in": "sina", "bar": {"volume_shares": "18027400"}}),
        _q("512010", "SSE", "医药ETF", "2013-10-28", "DATE-01", "HISTORICAL_START_GAP", {"present_in": "baostock", "missing_in": "sina", "bar": {"volume_shares": "68364517"}}),
        _q("512010", "SSE", "医药ETF", "2013-10-25", "DATE-01", "HISTORICAL_START_GAP", {"present_in": "baostock", "missing_in": "sina", "bar": {"volume_shares": "100"}}),
        _q("510300", "SSE", "沪深300ETF", "2026-12-29", "DATE-01", "MISSING_TRADING_DAY_IN_BOTH_SOURCES", {}),
    ]
    susp = summarize_suspension(rows)
    assert susp["suspended_status_conflict"]["code_date_count"] == 1
    assert susp["suspended_status_conflict"]["by_code"] == {"159936": 1}
    assert susp["suspended_no_trade_isolated"]["code_date_count"] == 1
    assert susp["suspended_no_trade_isolated"]["by_code"] == {"512010": 1}

    price = summarize_price_conflicts(rows)
    assert price["code_date_count"] == 1
    assert price["by_code"] == {"511260": 1}
    assert price["by_date"] == {"2018-01-25": 1}
    assert price["by_field"] == {"close": 1}
    assert price["items"][0]["fields"] == ["close"]

    per_etf = [
        {"code": "512010", "baostock_first_date": "2013-10-28", "sina_first_date": "2015-08-04"},
        {"code": "513050", "baostock_first_date": "2017-01-18", "sina_first_date": "2017-01-18"},
    ]
    gaps = summarize_date_gaps(rows, per_etf, {"512010": "2013-10-28", "513050": "2017-01-18"})
    assert gaps["pre_listing"]["count"] == 1
    assert gaps["vendor_historical_coverage_shortfall"]["count"] == 1
    assert gaps["vendor_historical_coverage_shortfall"]["by_code"] == {"512010": 1}
    win = gaps["window_intermediate_missing"]
    assert win["single_source_missing_in_sina"]["total"] == 2
    assert win["single_source_missing_in_sina"]["zero_volume_linked"]["count"] == 1
    assert win["single_source_missing_in_sina"]["zero_volume_linked"]["by_code"] == {"159936": 1}
    assert win["single_source_missing_in_sina"]["nonzero_trading_missing"]["count"] == 1
    assert win["single_source_missing_in_sina"]["nonzero_trading_missing"]["by_code"] == {"513050": 1}
    assert win["missing_in_both"]["count"] == 1
    assert gaps["first_date_vs_ipo"]["sina_first_after_ipo"] == [
        {"code": "512010", "ipo_date": "2013-10-28", "sina_first_date": "2015-08-04"}
    ]


def _per_etf(code, **over):
    base = {
        "code": code, "exchange": "SSE", "name": "ETF", "category": "A股宽基",
        "baostock_status": "OK", "sina_status": "OK",
        "baostock_parsed_rows": 10, "sina_parsed_rows": 10,
        "union_dates": 10, "common_dates": 9, "qualified_days": 8,
        "quarantined_scope_dates": 2, "quarantine_entries": 3,
        "cutoff_violation_count": 0,
        "historical_start_gap": {"count": 1, "dates": ["2020-01-02"]},
        "missing_trading_days_baostock": {"count": 0, "dates": []},
        "missing_trading_days_sina": {"count": 1, "dates": []},
        "missing_in_both_dates": {"count": 0, "dates": []},
        "quarantine_reason_counts": {"PRICE_CONFLICT": 1, "HISTORICAL_START_GAP": 1},
        "baostock_raw_rows": 10, "sina_raw_rows": 9,
        "baostock_first_date": "2020-01-02", "sina_first_date": "2020-01-03",
    }
    base.update(over)
    return base


def test_stage2b_aggregate_and_baseline_preservation():
    a = _per_etf("510300")
    b = _per_etf("510310", union_dates=20, common_dates=18, qualified_days=17, quarantined_scope_dates=3)
    agg = aggregate_totals([a, b])
    assert agg["etf_count"] == 2
    assert agg["baostock_success_count"] == 2
    assert agg["total_union_dates"] == 30
    assert agg["total_common_dates"] == 27
    assert agg["total_qualified_days"] == 25
    assert agg["total_quarantined_scope_dates"] == 5
    assert agg["reason_totals"] == {"HISTORICAL_START_GAP": 2, "PRICE_CONFLICT": 2}
    assert agg["forward_filled_rows"] == 0 and agg["imputed_zero_rows"] == 0

    rows = build_baseline_preservation([a], [a, b])
    assert len(rows) == 1 and rows[0]["code"] == "510300"
    assert rows[0]["identical_core_metrics"] is True
    changed = dict(a, qualified_days=7)
    rows2 = build_baseline_preservation([a], [changed, b])
    assert rows2[0]["identical_core_metrics"] is False

def test_stage2b_request_summary_consistency_helpers():
    requests = [
        {"source": "baostock", "interface": "login", "code": "", "group": "session", "status": "OK", "attempt": "1", "raw_path": "", "raw_sha256": ""},
        {"source": "baostock", "interface": "query_history_k_data_plus", "code": "510310", "group": "main", "status": "OK", "attempt": "1", "raw_path": "raw/main/bs.json", "raw_sha256": "a" * 64},
        {"source": "sina", "interface": "fund_etf_hist_sina", "code": "510310", "group": "main", "status": "OK", "attempt": "1", "raw_path": "raw/main/sina.json", "raw_sha256": "b" * 64},
        {"source": "baostock", "interface": "query_history_k_data_plus", "code": "510310", "group": "repeat_check", "status": "OK", "attempt": "1", "raw_path": "raw/repeat/bs.json", "raw_sha256": "c" * 64},
        {"source": "sina", "interface": "fund_etf_hist_sina", "code": "510310", "group": "repeat_check", "status": "OK", "attempt": "1", "raw_path": "raw/repeat/sina.json", "raw_sha256": "d" * 64},
        {"source": "baostock", "interface": "logout", "code": "", "group": "session", "status": "OK", "attempt": "1", "raw_path": "", "raw_sha256": ""},
    ]
    raw_manifest = [
        {"source": "baostock", "code": "510310", "group": "main", "raw_path": "raw/main/bs.json", "raw_sha256": "a" * 64},
        {"source": "sina", "code": "510310", "group": "main", "raw_path": "raw/main/sina.json", "raw_sha256": "b" * 64},
        {"source": "baostock", "code": "510310", "group": "repeat_check", "raw_path": "raw/repeat/bs.json", "raw_sha256": "c" * 64},
        {"source": "sina", "code": "510310", "group": "repeat_check", "raw_path": "raw/repeat/sina.json", "raw_sha256": "d" * 64},
    ]
    derived = summarize_request_log(requests)
    assert derived["total_requests"] == 6
    assert derived["by_source"] == {"baostock": 4, "sina": 2}
    assert derived["by_group"] == {"main": 2, "repeat_check": 2, "session": 2}
    collection_summary = {"request_summary": derived}
    repeat_payload = {
        "codes": ["510310"], "all_content_hash_consistent": True,
        "results": {"510310": {"sources": {
            "baostock": {"same_raw_sha256": True, "same_content_sha256": True},
            "sina": {"same_raw_sha256": True, "same_content_sha256": True},
        }}},
    }
    ok = validate_request_consistency(requests, raw_manifest, collection_summary, repeat_consistency=repeat_payload)
    assert ok["all_consistent"] is True
    assert ok["request_log_rows"] == 6 and ok["raw_manifest_rows"] == 4
    assert ok["repeat_request_rows"] == 2 and ok["repeat_codes_count"] == 1
    # Missing repeat request/raw row must be detected (prevents 12-repeat undercount)
    bad_requests = [r for r in requests if not (r["source"] == "sina" and r["group"] == "repeat_check")]
    bad = validate_request_consistency(bad_requests, raw_manifest, {"request_summary": summarize_request_log(bad_requests)}, repeat_consistency=repeat_payload)
    assert bad["all_consistent"] is False
    # Analysis summary must have canonical top-level request_summary and must not reuse request_summary under baseline
    analysis_ok = {"request_summary": derived, "new50_collection": {"request_summary": derived}, "baseline_stage2a": {"baseline_request_summary": {"total_requests": 114}}}
    assert validate_request_consistency(requests, raw_manifest, collection_summary, repeat_consistency=repeat_payload, analysis_summary=analysis_ok)["all_consistent"] is True
    analysis_bad = {"request_summary": derived, "new50_collection": {"request_summary": derived}, "baseline_stage2a": {"request_summary": {"total_requests": 114}}}
    bad2 = validate_request_consistency(requests, raw_manifest, collection_summary, repeat_consistency=repeat_payload, analysis_summary=analysis_bad)
    assert bad2["all_consistent"] is False and "baseline_stage2a.request_summary" in " ".join(bad2["errors"])


def test_stage2b_committed_evidence_request_consistency():
    evidence = Path(__file__).resolve().parents[1] / "reports" / "evidence" / "p0_1a_stage2b_100_shadow"
    with (evidence / "request_log_new50.csv").open(encoding="utf-8", newline="") as handle:
        request_rows = list(csv.DictReader(handle))
    with (evidence / "raw_manifest_new50.csv").open(encoding="utf-8", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))
    collection = json.loads((evidence / "new50_collection_dry_run_summary.json").read_text(encoding="utf-8"))
    analysis = json.loads((evidence / "stage2b_analysis_summary.json").read_text(encoding="utf-8"))
    repeat_payload = json.loads((evidence / "repeat_consistency_new50.json").read_text(encoding="utf-8"))
    run_manifest = json.loads((evidence / "stage2b_run_manifest.json").read_text(encoding="utf-8"))

    assert len(request_rows) == 126
    assert len(raw_rows) == 124
    assert collection["request_summary"]["total_requests"] == 126
    assert analysis["request_summary"]["total_requests"] == 126
    assert analysis["request_summary"]["by_source"] == {"baostock": 64, "sina": 62}
    assert analysis["request_summary"]["by_group"] == {"main": 100, "repeat_check": 24, "session": 2}
    assert analysis["new50_collection"]["request_summary"] == analysis["request_summary"]
    assert "request_summary" not in analysis["baseline_stage2a"]
    assert analysis["baseline_stage2a"]["baseline_request_summary"]["total_requests"] == 114

    result = validate_request_consistency(
        request_rows, raw_rows, collection,
        repeat_consistency=repeat_payload, analysis_summary=analysis,
    )
    assert result["all_consistent"] is True, result["errors"]
    assert result["request_log_rows"] == 126
    assert result["raw_manifest_rows"] == 124
    assert result["repeat_request_rows"] == 24
    assert result["repeat_raw_manifest_rows"] == 24
    assert result["repeat_codes_count"] == 12
    assert result["repeat_both_sources_complete"] is True
    assert result["repeat_hash_consistency_ok"] is True
    assert result["analysis_summary_matches_request_log"] is True

    import hashlib
    def sha(name: str) -> str:
        return hashlib.sha256((evidence / name).read_bytes()).hexdigest()
    for name in ("stage2b_analysis_summary.json", "request_log_new50.csv", "raw_manifest_new50.csv"):
        assert run_manifest["files"][name]["sha256"] == sha(name)
    assert run_manifest["new50_collection_files"]["dry_run_summary.json"]["sha256"] == sha("new50_collection_dry_run_summary.json")