"""阶段 3B-29：只读 API 发现/健康检查与入口页缺键 N/A 专项测试。"""
from __future__ import annotations

import hashlib
import importlib.util
import py_compile
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PAGE13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def _load_page():
    spec = importlib.util.spec_from_file_location("entry_page_3b29", PAGE13)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_endpoints_discovery_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=tmp_path / "unused.db"))
    client = TestClient(app)
    r = client.get("/api/fund-research/endpoints")
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["api_prefix"] == "/api/fund-research"
    assert payload["count"] == len(payload["endpoints"]) == 23
    paths = {e["path"] for e in payload["endpoints"]}
    expected = {
        "/api/fund-research/gates",
        "/api/fund-research/funds",
        "/api/fund-research/funds/{code}",
        "/api/fund-research/funds/{code}/report",
        "/api/fund-research/funds/{code}/decision",
        "/api/fund-research/decisions/batch",
        "/api/fund-research/peer-groups",
        "/api/fund-research/peer-groups/decision",
        "/api/fund-research/compare",
        "/api/fund-research/data-gap-audit",
        "/api/fund-research/data-completeness-priorities",
        "/api/fund-research/formal-readiness",
        "/api/fund-research/daily-report",
        "/api/fund-research/daily-report/history",
        "/api/fund-research/daily-report/history/compare",
        "/api/fund-research/daily-report/history/{report_date}",
        "/api/fund-research/decision-snapshots",
        "/api/fund-research/decision-snapshots/compare",
        "/api/fund-research/decision-snapshots/stability",
        "/api/fund-research/decision-snapshots/{snapshot_id}",
        "/api/fund-research/risk-alerts/evaluate",
        "/api/fund-research/endpoints",
        "/api/fund-research/health",
    }
    assert paths == expected
    for item in payload["endpoints"]:
        assert item["read_only"] is True
        assert item["writes_database"] is False
        assert item["method"] in ("GET", "POST")


def test_health_readonly_ok_and_missing_db_503(tmp_path, monkeypatch):
    db = tmp_path / "fund.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    r = client.get("/api/fund-research/health")
    assert r.status_code == 200
    payload = r.json()
    assert payload["status"] == "ok"
    assert payload["read_only"] is True
    assert payload["database_file"] == "fund.db"
    assert payload["probe_ok"] is True
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before

    missing = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=missing))
    r2 = client.get("/api/fund-research/health")
    assert r2.status_code == 503
    assert "只读数据库健康检查失败" in r2.json()["detail"]
    assert not missing.exists()


def test_page13_summary_metrics_missing_keys_show_na():
    py_compile.compile(str(PAGE13), doraise=True)
    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "audit_summary_metrics", "format_summary_metric",
        "/api/fund-research/endpoints", "/api/fund-research/health",
        "不填 0", "N/A",
    ):
        assert needed in text, needed
    page = _load_page()
    assert page.format_summary_metric(None) == "N/A"
    assert page.format_summary_metric(0) == "0"
    assert page.format_summary_metric(1234, thousands=True) == "1,234"
    missing = page.audit_summary_metrics({"summary": {}, "gaps": []})
    assert [v for _, v in missing] == ["N/A", "N/A", "N/A", "N/A", "N/A"]
    filled = page.audit_summary_metrics({
        "summary": {
            "fund_master_count": 2,
            "share_class_count": 3,
            "nav_rows_count": 1234,
            "latest_nav_date": "2026-12-22",
        },
        "gap_count": 4,
    })
    assert filled == [
        ("基金本体数", "2"),
        ("份额数", "3"),
        ("净值记录", "1,234"),
        ("最新净值日", "2026-12-22"),
        ("缺口数", "4"),
    ]
