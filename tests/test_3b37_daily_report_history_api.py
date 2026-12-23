"""阶段 3B-37：每日研究日报历史只读 API 专项测试（临时目录/临时库）。"""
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
from app.fund_research_workbench.daily_report import (  # noqa: E402
    build_daily_research_report,
)
from app.fund_research_workbench.daily_report_history import (  # noqa: E402
    archive_daily_report,
)
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_db(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT, fund_name TEXT);
        CREATE TABLE fund_share_classes (share_class_id INTEGER PRIMARY KEY, fund_id INTEGER, share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_nav_daily (share_class_id INTEGER, nav_date TEXT, nav_kind TEXT, unit_nav REAL, acc_nav REAL, nav_status TEXT);
        CREATE TABLE fund_fee_rules (fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER, fee_type TEXT, rate REAL);
        CREATE TABLE fund_dividends (dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER, ex_date TEXT, cash_per_share REAL);
        CREATE TABLE fund_data_quality (quality_id INTEGER PRIMARY KEY, table_name TEXT, record_key TEXT, check_name TEXT, status TEXT, detail TEXT, severity TEXT, checked_at TEXT);
    """)
    conn.execute("INSERT INTO fund_master VALUES (1, '000001', '测试基金A')")
    conn.execute("INSERT INTO fund_share_classes VALUES (501, 1, '000001', '测试基金A')")
    conn.executemany(
        "INSERT INTO fund_nav_daily VALUES (?,?,?,?,?,?)",
        [(501, "2026-12-21", "net_value", 2.0, 2.0, "normal"),
         (501, "2026-12-22", "net_value", 2.1, 2.1, "normal")])
    conn.execute("INSERT INTO fund_fee_rules VALUES (1, 501, 'purchase', 0.015)")
    conn.execute("INSERT INTO fund_dividends VALUES (1, 501, '2026-12-10', 0.05)")
    conn.execute("INSERT INTO fund_data_quality VALUES (1, 'fund_nav_daily', '501', 'nav', 'ok', '', 'low', '2026-12-22')")
    conn.commit()
    conn.close()
    return path


def _create_forward(root: Path, *, date: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    obs = {
        "000001|2026-12-21|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-21",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-21T11:00:00+00:00",
        },
    }
    if date == "2026-12-22":
        obs["000001|2026-12-22|net_value"] = {
            "fund_code": "000001", "nav_date": "2026-12-22",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-22T11:00:00+00:00",
        }
    (root / "registry.json").write_text(
        json.dumps({"schema_version": 1, "observations": obs}), encoding="utf-8")
    return root


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


@pytest.fixture()
def history_env(tmp_path, monkeypatch):
    db = _create_db(tmp_path / "data" / "fund_agent.db")
    fwd21 = _create_forward(tmp_path / "fwd21", date="2026-12-21")
    fwd22 = _create_forward(tmp_path / "fwd22", date="2026-12-22")
    p21 = build_daily_research_report(
        db, report_date="2026-12-21", forward_root=fwd21,
        generated_at="2026-12-21T23:30:00+08:00")
    p22 = build_daily_research_report(
        db, report_date="2026-12-22", forward_root=fwd22,
        generated_at="2026-12-22T23:30:00+08:00")
    hist = tmp_path / "reports" / "daily_research"
    archive_daily_report(p21, hist)
    archive_daily_report(p22, hist)
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    return {"db": db, "history": hist, "tmp": tmp_path}


def test_history_list_and_detail_readonly(history_env):
    db = history_env["db"]
    before = _sha(db)
    client = TestClient(app)

    r = client.get("/api/fund-research/daily-report/history")
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["directory_exists"] is True
    assert payload["count"] == len(payload["reports"]) == 2
    assert [e["report_date"] for e in payload["reports"]] == ["2026-12-22", "2026-12-21"]
    for entry in payload["reports"]:
        assert entry["valid"] is True
        assert entry["has_markdown"] is True
        assert "/" not in entry["json_path"] and "\\" not in entry["json_path"]

    r2 = client.get("/api/fund-research/daily-report/history/2026-12-22")
    assert r2.status_code == 200
    p2 = r2.json()
    assert p2["report_date"] == "2026-12-22"
    assert p2["research_only"] is True and p2["is_formal_advice"] is False
    _assert_gates(p2)
    assert "markdown" not in p2
    assert p2["data_summary"]["nav_rows_count"] == 2

    r3 = client.get(
        "/api/fund-research/daily-report/history/2026-12-22",
        params={"include_markdown": True})
    assert r3.status_code == 200
    p3 = r3.json()
    assert "# 场外基金每日研究日报（2026-12-22）" in p3["markdown"]
    _assert_gates(p3)
    assert _sha(db) == before


def test_history_compare_and_error_mapping(history_env):
    db = history_env["db"]
    before = _sha(db)
    client = TestClient(app)

    r = client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-21", "date_b": "2026-12-22"})
    assert r.status_code == 200
    cmp = r.json()
    assert cmp["date_a"] == "2026-12-21" and cmp["date_b"] == "2026-12-22"
    assert cmp["research_only"] is True and cmp["is_formal_advice"] is False
    _assert_gates(cmp)
    assert cmp["forward_changes"]["forward_observations"]["delta"] == 1
    assert cmp["data_changes"]["nav_rows_count"]["delta"] == 0

    assert client.get("/api/fund-research/daily-report/history/bad").status_code == 400
    assert client.get("/api/fund-research/daily-report/history/2026-13-40").status_code == 400
    assert client.get("/api/fund-research/daily-report/history/2026-12-19").status_code == 404
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-22", "date_b": "2026-12-22"}).status_code == 400
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "bad", "date_b": "2026-12-22"}).status_code == 400
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-21", "date_b": "2026-12-19"}).status_code == 404
    assert _sha(db) == before


def test_history_missing_corrupt_and_non_directory(tmp_path, monkeypatch):
    client = TestClient(app)

    empty_db = tmp_path / "empty" / "data" / "fund_agent.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=empty_db))
    r = client.get("/api/fund-research/daily-report/history")
    assert r.status_code == 200
    assert r.json()["count"] == 0 and r.json()["directory_exists"] is False
    assert client.get("/api/fund-research/daily-report/history/2026-12-22").status_code == 404
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-21", "date_b": "2026-12-22"}).status_code == 404

    db = _create_db(tmp_path / "corrupt" / "data" / "fund_agent.db")
    hist = tmp_path / "corrupt" / "reports" / "daily_research"
    fwd21 = _create_forward(tmp_path / "corrupt" / "fwd21", date="2026-12-21")
    p21 = build_daily_research_report(
        db, report_date="2026-12-21", forward_root=fwd21,
        generated_at="2026-12-21T23:30:00+08:00")
    archive_daily_report(p21, hist)
    (hist / "daily_research_report_2026-12-20.json").write_text("{bad-json", encoding="utf-8")
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    r2 = client.get("/api/fund-research/daily-report/history")
    assert r2.status_code == 200
    by_date = {e["report_date"]: e for e in r2.json()["reports"]}
    assert by_date["2026-12-20"]["valid"] is False and by_date["2026-12-20"]["error"]
    assert client.get("/api/fund-research/daily-report/history/2026-12-20").status_code == 503
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-20", "date_b": "2026-12-21"}).status_code == 503

    bad_db = tmp_path / "bad" / "data" / "fund_agent.db"
    bad_hist = tmp_path / "bad" / "reports" / "daily_research"
    bad_hist.parent.mkdir(parents=True)
    bad_hist.write_text("not a directory", encoding="utf-8")
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=bad_db))
    assert client.get("/api/fund-research/daily-report/history").status_code == 503
    assert client.get("/api/fund-research/daily-report/history/2026-12-22").status_code == 503
    assert client.get(
        "/api/fund-research/daily-report/history/compare",
        params={"date_a": "2026-12-21", "date_b": "2026-12-22"}).status_code == 503
