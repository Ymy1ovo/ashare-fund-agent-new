"""阶段 3B-24：场外基金研究只读 API 专项测试（临时 SQLite，不写正式库）。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _create_db(tmp_path: Path) -> Path:
    db = tmp_path / "fund.db"
    ensure_fund_schema(db)
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
        (1, "000001", "测试基金A", "active", "test", "2026-12-22T00:00:00+00:00"))
    conn.execute(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (501, 1, "000001", "测试基金A", 1, "test", "2026-12-22T00:00:00+00:00"))
    conn.executemany(
        "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
        "unit_nav, nav_status, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
        [(501, "2026-12-21", "net_value", 2.0, "normal", "test", ""),
         (501, "2026-12-22", "net_value", 2.1, "normal", "test", "")])
    conn.executemany(
        "INSERT INTO fund_fee_rules (share_class_id, fee_type, tier_order, rate, "
        "source, evidence_level, ingested_at) VALUES (?,?,?,?,?,?,?)",
        [(501, "purchase", 0, 0.015, "test", "C", ""),
         (501, "redemption", 0, 0.005, "test", "C", ""),
         (501, "management", 0, 0.015, "test", "C", ""),
         (501, "custody", 0, 0.0025, "test", "C", "")])
    conn.commit()
    conn.close()
    return db


def _write_forward(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    obs = {
        "000001|2026-12-21|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-21",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-22T01:00:00+00:00",
        }
    }
    (root / "registry.json").write_text(
        json.dumps({"schema_version": 1, "observations": obs}), encoding="utf-8")


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def test_fund_research_api_readonly_and_flags(tmp_path, monkeypatch):
    db = _create_db(tmp_path)
    _write_forward(tmp_path / "forward_observation")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)

    r = client.get("/api/fund-research/gates")
    assert r.status_code == 200
    g = r.json()
    assert g["research_only"] is True and g["is_formal_advice"] is False
    _assert_gates(g)

    r = client.get("/api/fund-research/funds")
    assert r.status_code == 200
    data = r.json()
    assert data["research_only"] is True and data["is_formal_advice"] is False
    _assert_gates(data)
    assert data["count"] == 1
    assert data["funds"][0]["share_class_code"] == "000001"
    assert data["funds"][0]["holding_period_hint"] is False

    r = client.get("/api/fund-research/data-gap-audit")
    assert r.status_code == 200
    audit = r.json()
    assert audit["phase"] == "3B-23"
    assert audit["research_only"] is True and audit["is_formal_advice"] is False
    _assert_gates(audit)
    assert audit["summary"]["share_class_count"] == 1
    assert audit["gap_count"] == len(audit["gaps"])

    r = client.get("/api/fund-research/daily-report",
                   params={"report_date": "2026-12-22"})
    assert r.status_code == 200
    daily = r.json()
    assert daily["report_date"] == "2026-12-22"
    assert daily["research_only"] is True and daily["is_formal_advice"] is False
    _assert_gates(daily)
    assert daily["forward_summary"]["available"] is False
    assert daily["data_summary"]["nav_rows_count"] == 2

    r = client.get("/api/fund-research/daily-report",
                   params={"report_date": "2026-12-22", "include_forward": True})
    assert r.status_code == 200
    daily2 = r.json()
    assert daily2["research_only"] is True and daily2["is_formal_advice"] is False
    _assert_gates(daily2)
    assert daily2["forward_summary"]["available"] is True
    assert daily2["forward_summary"]["forward_observations"] == 1
    assert daily2["forward_summary"]["lag_days"] == 1

    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "bad-date"}).status_code == 400
    assert client.get("/api/fund-research/daily-report").status_code == 422

    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_fund_research_api_risk_alerts_and_validation(tmp_path, monkeypatch):
    db = _create_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    body = {
        "holdings": [{"fund_code": "000001", "weight": 0.6}],
        "metrics_by_fund": {"000001": {
            "max_drawdown": -0.25, "annualized_volatility": 0.35,
            "latest_nav_date": "2026-12-01"}},
        "target_weights": {"000001": 0.4},
        "as_of_date": "2026-12-22",
    }
    r = client.post("/api/fund-research/risk-alerts/evaluate", json=body)
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    rules = {a["rule_id"] for a in payload["alerts"]}
    assert {"single_fund_concentration", "weight_deviation",
            "drawdown_threshold", "volatility_threshold",
            "stale_nav_data"} <= rules
    # 空/部分指标：missing 显式
    r2 = client.post("/api/fund-research/risk-alerts/evaluate", json={
        "holdings": [{"fund_code": "000001", "weight": 0.5}],
        "metrics_by_fund": {"000001": {}},
        "as_of_date": "2026-12-22"})
    assert r2.status_code == 200
    p2 = r2.json()
    assert p2["research_only"] is True and p2["is_formal_advice"] is False
    _assert_gates(p2)
    assert p2["metrics_coverage"] == {"covered": [], "missing": ["000001"]}
    assert any(a["rule_id"] == "missing_risk_metrics" for a in p2["alerts"])
    # 校验：未知字段 422、非法配置/持仓 400
    assert client.post("/api/fund-research/risk-alerts/evaluate",
                       json={**body, "auto_trade": True}).status_code == 422
    assert client.post("/api/fund-research/risk-alerts/evaluate", json={
        "holdings": [{"fund_code": "000001", "weight": 0.5}],
        "config": {"unknown_key": 1}}).status_code == 400
    assert client.post("/api/fund-research/risk-alerts/evaluate", json={
        "holdings": [{"fund_code": "000001", "weight": 1.5}]}).status_code == 400
    assert client.post("/api/fund-research/risk-alerts/evaluate", json={
        "holdings": [], "as_of_date": "2026-12-22"}).status_code == 400
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_fund_research_api_missing_db_returns_503(tmp_path, monkeypatch):
    db = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    assert client.get("/api/fund-research/funds").status_code == 503
    assert client.get("/api/fund-research/data-gap-audit").status_code == 503
    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2026-12-22"}).status_code == 503
