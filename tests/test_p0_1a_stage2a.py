from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from app.p0_1a.collectors import SerialRateLimiter
from app.p0_1a.config import (
    AUTHORIZED_STAGE1_CODES,
    AUTHORIZED_STAGE2A_CODES,
    ConfigError,
    DEFAULT_STAGE2A_CONFIG_PATH,
    load_rule_config,
    load_stage2a_config,
)
from app.p0_1a.pipeline import run_dry_run
from app.p0_1a.stage2a_analysis import (
    build_category_summary_with_requests,
    build_focus_bond_price_conflicts,
    build_focus_crossborder_missing,
    build_focus_szse_zero_anomalies,
    build_per_etf_metrics,
    build_request_timing_summary,
    build_stage1_comparison,
)

CST = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 31, 13, 30, 0, tzinfo=CST)
FIELDS = ["date", "code", "open", "high", "low", "close", "preclose", "volume", "amount", "adjustflag", "tradestatus"]


def test_stage2a_config_50_samples_and_rules_unchanged():
    s1 = load_rule_config()
    s2 = load_stage2a_config()
    assert s2.config_version == "p0_1a_stage2a_50_config_v1.0.0"
    assert s2.rule_version == "p0_1a_stage1_rules_v1"
    assert s2.scope["sample_policy"] == "stage2a_active_etf_50"
    assert len(s2.samples) == 50
    assert len(AUTHORIZED_STAGE2A_CODES) == 50
    codes = [s.code for s in s2.samples]
    assert len(set(codes)) == 50
    assert list(AUTHORIZED_STAGE1_CODES) == codes[:12]
    assert set(AUTHORIZED_STAGE1_CODES).issubset(codes)
    assert not {"159895", "510260", "510110"} & set(codes)
    assert s2.thresholds.as_dict() == s1.thresholds.as_dict()
    assert s2.threshold_notes == s1.threshold_notes
    assert s2.quality == s1.quality
    assert s2.request == s1.request
    assert s2.cutoff == s1.cutoff
    assert s2.sources == s1.sources
    assert s2.request.min_interval_seconds == 0.35
    assert s2.history_start_date == "2000-01-01"
    assert s2.sources["eastmoney_push2"]["enabled"] is False
    assert s2.sources["tushare"]["enabled"] is False
    assert s2.scope["collect_baostock_aux_adjusted"] is False
    cats = {}
    for s in s2.samples:
        cats[s.category] = cats.get(s.category, 0) + 1
    assert cats == {"A股宽基": 9, "行业主题": 20, "跨境/QDII": 8, "黄金": 4, "债券": 7, "商品": 2}
    raw_samples = s2.raw["scope"]["samples"]
    assert sum(1 for x in raw_samples if x.get("is_stage1_retained")) == 12
    for code in ("159980", "159985"):
        entry = next(x for x in raw_samples if x["code"] == code)
        assert entry["category"] == "商品"
        assert entry["exchange"] == "SZSE"
        assert "selection_source" in entry
    assert s2.raw["sample_selection"]["reit_support"]["dual_source_supported"] is False
    assert s2.raw["sample_selection"]["reit_support"]["included_in_50"] is False


def test_stage2a_config_rejects_scope_and_policy_violations(tmp_path):
    raw = json.loads(Path(DEFAULT_STAGE2A_CONFIG_PATH).read_text(encoding="utf-8"))
    # 51 samples
    bad = copy.deepcopy(raw)
    bad["scope"]["samples"].append({"code": "159895", "exchange": "SZSE", "name": "退市样本", "category": "商品"})
    p = tmp_path / "bad51.json"
    p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_stage2a_config(p)
    # swap a retained sample with a delisted ETF (still 50)
    bad2 = copy.deepcopy(raw)
    bad2["scope"]["samples"][12] = {"code": "159895", "exchange": "SZSE", "name": "退市样本", "category": "商品"}
    p2 = tmp_path / "bad_replace.json"
    p2.write_text(json.dumps(bad2, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_stage2a_config(p2)
    # unknown policy
    bad3 = copy.deepcopy(raw)
    bad3["scope"]["sample_policy"] = "full_market"
    p3 = tmp_path / "bad_policy.json"
    p3.write_text(json.dumps(bad3, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_stage2a_config(p3)
    # eastmoney enabled
    bad4 = copy.deepcopy(raw)
    bad4["sources"]["eastmoney_push2"]["enabled"] = True
    p4 = tmp_path / "bad_em.json"
    p4.write_text(json.dumps(bad4, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_stage2a_config(p4)
    # thresholds must remain valid positive (not silently loosened to 0)
    bad5 = copy.deepcopy(raw)
    bad5["thresholds"]["price_abs_yuan"] = "0"
    p5 = tmp_path / "bad_th.json"
    p5.write_text(json.dumps(bad5, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_stage2a_config(p5)


# ---- minimal pipeline fakes for multiple repeat-check codes ----
class _FakeResult:
    def __init__(self, fields, rows):
        self.fields = fields
        self._rows = rows
        self.error_code = "0"
        self.error_msg = "success"
        self._idx = 0

    def next(self):
        if self._idx < len(self._rows):
            self._idx += 1
            return True
        return False

    def get_row_data(self):
        return self._rows[self._idx - 1]


class _FakeAPI:
    def __init__(self, by_code):
        self.by_code = by_code
        self.calls = []

    def login(self):
        return SimpleNamespace(error_code="0", error_msg="success")

    def logout(self):
        return SimpleNamespace(error_code="0", error_msg="success")

    def query_history_k_data_plus(self, **params):
        self.calls.append(params)
        item = self.by_code[params["code"]]
        return _FakeResult(FIELDS, item)


class _FakeClock:
    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += float(s)


def test_pipeline_multiple_repeat_check_codes(tmp_path):
    base = load_rule_config()
    config = replace(base, samples=base.samples[:2])
    rows_510300 = [
        ["2026-12-29", "sh.510300", "4.000", "4.100", "3.900", "4.000", "4.000", "1000000", "4050000", "3", "1"],
        ["2026-12-30", "sh.510300", "4.000", "4.100", "3.900", "4.000", "4.000", "1000000", "4050000", "3", "1"],
    ]
    rows_510500 = [
        ["2026-12-29", "sh.510500", "6.000", "6.100", "5.900", "6.000", "6.000", "1000000", "6050000", "3", "1"],
        ["2026-12-30", "sh.510500", "6.000", "6.100", "5.900", "6.000", "6.000", "1000000", "6050000", "3", "1"],
    ]
    api = _FakeAPI({"sh.510300": rows_510300, "sh.510500": rows_510500})
    clock = _FakeClock()
    limiter = SerialRateLimiter(0.35, clock=clock.monotonic, sleeper=clock.sleep)

    def sina_fetch(symbol):
        if symbol == "sh510300":
            close, amount = 4.0, 4050000
        else:
            close, amount = 6.0, 6050000
        return pd.DataFrame([
            {"date": "2026-12-29", "open": close, "high": close + 0.1, "low": close - 0.1, "close": close, "volume": 1000000, "amount": amount},
            {"date": "2026-12-30", "open": close, "high": close + 0.1, "low": close - 0.1, "close": close, "volume": 1000000, "amount": amount},
        ])

    summary = run_dry_run(
        config,
        tmp_path / "out",
        calendar_dates=["2026-12-29", "2026-12-30"],
        run_time=NOW,
        batch_id="stage2a_test",
        baostock_api=api,
        sina_fetch_fn=sina_fetch,
        limiter=limiter,
        now_fn=lambda: NOW,
        monotonic_fn=clock.monotonic,
        sleeper=clock.sleep,
        repeat_check_codes=["510300", "510500"],
    )
    rep = summary["repeat_consistency"]
    assert rep["codes"] == ["510300", "510500"]
    assert set(rep["results"]) == {"510300", "510500"}
    assert rep["all_content_hash_consistent"] is True
    assert all(v["content_hash_consistent_both_sources"] for v in rep["results"].values())
    assert summary["totals"]["total_qualified_days"] == 4
    # main 2 ETFs x 2 sources = 4 raw + repeat 2 x 2 = 4 raw => 8 raw objects
    assert summary["invariants"]["raw_files_sha256_verified_count"] == 8
    assert summary["request_summary"]["by_group"].get("repeat_check") == 4


def _per_etf(code, exchange, name, category, **overrides):
    base = {
        "code": code, "exchange": exchange, "name": name, "category": category,
        "baostock_status": "OK", "sina_status": "OK",
        "baostock_raw_rows": 100, "sina_raw_rows": 100, "baostock_parsed_rows": 100, "sina_parsed_rows": 100,
        "baostock_first_date": "2020-01-02", "baostock_last_date": "2026-12-30",
        "sina_first_date": "2020-01-02", "sina_last_date": "2026-12-30",
        "union_dates": 100, "common_dates": 95, "only_baostock_dates": 5, "only_sina_dates": 0,
        "common_coverage_over_union_pct": 95.0, "common_coverage_over_longer_source_pct": 95.0,
        "qualified_days": 90, "qualified_rate_of_common_pct": 94.7368,
        "quarantined_scope_dates": 10, "quarantine_entries": 12,
        "quarantine_reason_counts": {},
        "historical_start_gap": {"count": 0, "dates": []},
        "single_source_missing_in_sina": {"count": 0, "dates": []},
        "single_source_missing_in_baostock": {"count": 0, "dates": []},
        "missing_in_both_dates": {"count": 0, "dates": []},
        "missing_trading_days_sina": {"count": 0, "dates": []},
        "missing_trading_days_baostock": {"count": 0, "dates": []},
        "cutoff_violation_count": 0,
    }
    base.update(overrides)
    return base


def test_stage2a_category_and_focus_aggregations():
    per_etf = [
        _per_etf("511260", "SSE", "十年国债ETF", "债券", common_dates=95, union_dates=100, qualified_days=90, quarantined_scope_dates=10,
                 quarantine_reason_counts={"PRICE_CONFLICT": 5, "HISTORICAL_START_GAP": 5}),
        _per_etf("511010", "SSE", "国债ETF", "债券", common_dates=95, union_dates=100, qualified_days=95, quarantined_scope_dates=5,
                 quarantine_reason_counts={"PRICE_CONFLICT": 2, "HISTORICAL_START_GAP": 3}),
        _per_etf("159915", "SZSE", "创业板ETF", "A股宽基", common_dates=95, union_dates=100, qualified_days=87, quarantined_scope_dates=8,
                 quarantine_reason_counts={"ZERO_VOLUME_ANOMALY": 4, "ZERO_AMOUNT_ANOMALY": 4, "ZERO_VOLUME_UNVERIFIED": 4, "SINGLE_SOURCE_DATE_MISSING_IN_SINA": 1}),
        _per_etf("513050", "SSE", "中概互联网ETF", "跨境/QDII", common_dates=95, union_dates=100, qualified_days=80, quarantined_scope_dates=11,
                 quarantine_reason_counts={"SINGLE_SOURCE_DATE_MISSING_IN_SINA": 11}, historical_start_gap={"count": 0, "dates": []}, missing_trading_days_sina={"count": 11, "dates": []},
                 sina_first_date="2020-01-02"),
        _per_etf("159980", "SZSE", "有色ETF", "商品", common_dates=95, union_dates=100, qualified_days=95, quarantined_scope_dates=5,
                 quarantine_reason_counts={"HISTORICAL_START_GAP": 5}, historical_start_gap={"count": 5, "dates": ["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08"]},
                 sina_first_date="2020-01-09"),
    ]
    requests = [
        {"source": "baostock", "interface": "query_history_k_data_plus", "group": "main", "code": "511260", "status": "OK", "elapsed_s": "2.0"},
        {"source": "baostock", "interface": "query_history_k_data_plus", "group": "main", "code": "511010", "status": "OK", "elapsed_s": "4.0"},
        {"source": "baostock", "interface": "query_history_k_data_plus", "group": "main", "code": "159915", "status": "ERROR", "elapsed_s": "8.0"},
        {"source": "baostock", "interface": "query_history_k_data_plus", "group": "repeat_check", "code": "159915", "status": "OK", "elapsed_s": "1.0"},
        {"source": "baostock", "interface": "login", "group": "session", "code": "", "status": "OK", "elapsed_s": "0.1"},
        {"source": "sina", "interface": "fund_etf_hist_sina", "group": "main", "code": "511260", "status": "OK", "elapsed_s": "0.2"},
        {"source": "sina", "interface": "fund_etf_hist_sina", "group": "main", "code": "511010", "status": "OK", "elapsed_s": "0.4"},
        {"source": "sina", "interface": "fund_etf_hist_sina", "group": "main", "code": "159915", "status": "OK", "elapsed_s": "0.6"},
        {"source": "sina", "interface": "fund_etf_hist_sina", "group": "main", "code": "513050", "status": "OK", "elapsed_s": "0.2"},
        {"source": "sina", "interface": "fund_etf_hist_sina", "group": "main", "code": "159980", "status": "OK", "elapsed_s": "0.2"},
    ]
    summary = {"per_etf": per_etf}
    metrics = build_per_etf_metrics(summary, requests, ["159915"])
    by_code = {m["code"]: m for m in metrics}
    assert by_code["159915"]["is_stage1_retained"] is True
    assert by_code["159915"]["volume_anomaly_count"] == 4
    assert by_code["159915"]["amount_anomaly_count"] == 4
    assert by_code["159915"]["suspension_anomaly_count"] == 4  # ZERO_VOLUME_UNVERIFIED
    assert by_code["159915"]["baostock_request_success_rate_pct"] == 0.0
    assert by_code["159915"]["baostock_avg_elapsed_s"] == 8.0
    assert by_code["511260"]["price_conflict_count"] == 5
    assert by_code["511260"]["price_conflict_rate_pct"] == round(5 / 95 * 100, 4)
    assert by_code["513050"]["date_missing_count"] == 11
    assert by_code["513050"]["date_missing_rate_pct"] == 11.0

    cats = build_category_summary_with_requests(metrics, requests)
    cat_map = {c["category"]: c for c in cats}
    assert [c["category"] for c in cats] == ["A股宽基", "跨境/QDII", "债券", "商品"]
    bond = cat_map["债券"]
    assert bond["etf_count"] == 2
    assert bond["price_conflict_count"] == 7
    assert bond["price_conflict_rate_pct"] == round(7 / 190 * 100, 4)
    assert bond["baostock_request_count"] == 2
    assert bond["baostock_request_success_rate_pct"] == 100.0
    assert bond["baostock_avg_elapsed_s"] == 3.0
    assert bond["baostock_max_elapsed_s"] == 4.0
    assert bond["sina_avg_elapsed_s"] == 0.3
    assert bond["sina_max_elapsed_s"] == 0.4
    assert cat_map["A股宽基"]["baostock_request_success_rate_pct"] == 0.0
    assert cat_map["A股宽基"]["baostock_request_count"] == 1

    timing = build_request_timing_summary(requests)
    timing_map = {(t["source"], t["interface"], t["scope"]): t for t in timing}
    assert timing_map[("baostock", "query_history_k_data_plus", "all")]["request_count"] == 4
    assert timing_map[("baostock", "query_history_k_data_plus", "all")]["success_rate_pct"] == 75.0
    assert timing_map[("baostock", "query_history_k_data_plus", "all")]["avg_elapsed_s"] == 3.75
    assert timing_map[("baostock", "query_history_k_data_plus", "all")]["max_elapsed_s"] == 8.0
    assert timing_map[("sina", "fund_etf_hist_sina", "all")]["request_count"] == 5
    assert timing_map[("sina", "fund_etf_hist_sina", "all")]["success_rate_pct"] == 100.0

    quarantine = [
        {"code": "511260", "exchange": "SSE", "name": "十年国债ETF", "trade_date": "2020-01-02", "rule_id": "PRICE-01", "reason_code": "PRICE_CONFLICT", "detail_json": "{}"},
        {"code": "511010", "exchange": "SSE", "name": "国债ETF", "trade_date": "2020-01-03", "rule_id": "PRICE-01", "reason_code": "PRICE_CONFLICT", "detail_json": "{}"},
        {"code": "159915", "exchange": "SZSE", "name": "创业板ETF", "trade_date": "2024-11-01", "rule_id": "VOL-01", "reason_code": "ZERO_VOLUME_ANOMALY", "detail_json": "{}"},
        {"code": "159915", "exchange": "SZSE", "name": "创业板ETF", "trade_date": "2024-11-01", "rule_id": "AMT-01", "reason_code": "ZERO_AMOUNT_ANOMALY", "detail_json": "{}"},
        {"code": "510300", "exchange": "SSE", "name": "沪深300ETF", "trade_date": "2020-01-02", "rule_id": "PRICE-01", "reason_code": "PRICE_CONFLICT", "detail_json": "{}"},
    ]
    bond_focus = build_focus_bond_price_conflicts(metrics, quarantine)
    assert {r["code"] for r in bond_focus} == {"511260", "511010"}
    cross_focus = build_focus_crossborder_missing(metrics)
    assert len(cross_focus) == 1 and cross_focus[0]["code"] == "513050"
    szse_focus = build_focus_szse_zero_anomalies(quarantine)
    assert len(szse_focus) == 2 and all(r["exchange"] == "SZSE" for r in szse_focus)


def test_stage1_vs_stage2a_comparison():
    stage1 = {"per_etf": [
        _per_etf("510300", "SSE", "沪深300ETF", "A股宽基", union_dates=100, common_dates=100, qualified_days=97,
                 quarantined_scope_dates=3, quarantine_reason_counts={"PRICE_CONFLICT": 3},
                 baostock_raw_rows=100, sina_raw_rows=100, baostock_first_date="2020-01-02", sina_first_date="2020-01-02"),
        _per_etf("159915", "SZSE", "创业板ETF", "A股宽基", union_dates=100, common_dates=99, qualified_days=95,
                 quarantined_scope_dates=5, quarantine_reason_counts={"ZERO_VOLUME_ANOMALY": 4}),
    ]}
    stage2a = {"per_etf": [
        _per_etf("510300", "SSE", "沪深300ETF", "A股宽基", union_dates=100, common_dates=100, qualified_days=97,
                 quarantined_scope_dates=3, quarantine_reason_counts={"PRICE_CONFLICT": 3},
                 baostock_raw_rows=100, sina_raw_rows=100, baostock_first_date="2020-01-02", sina_first_date="2020-01-02"),
        _per_etf("159915", "SZSE", "创业板ETF", "A股宽基", union_dates=101, common_dates=99, qualified_days=95,
                 quarantined_scope_dates=6, quarantine_reason_counts={"ZERO_VOLUME_ANOMALY": 4}),
    ]}
    comp = build_stage1_comparison(stage1, stage2a)
    assert len(comp) == 2
    assert comp[0]["code"] == "510300" and comp[0]["identical_core_metrics"] is True
    assert comp[1]["code"] == "159915" and comp[1]["identical_core_metrics"] is False
    assert comp[1]["same_union_dates"] is False
