"""阶段 3B-25：场外基金详情只读 API 专项测试（临时 SQLite，不写正式库）。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _create_db(tmp_path: Path) -> Path:
    db = tmp_path / "fund.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
        "is_index_fund, benchmark, established_date, lifecycle_status, "
        "source, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (1, "000001", "测试基金A", "测试基金A全称", "测试基金公司",
         "股票型", "股票型", 0, "沪深300指数收益率", "2020-01-01",
         "active", "test", "2026-12-22T00:00:00+00:00"))
    conn.execute(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (501, 1, "000001", "测试基金A", 1, "test", "2026-12-22T00:00:00+00:00"))
    conn.executemany(
        "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
        "unit_nav, acc_nav, nav_status, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(501, "2026-12-21", "net_value", 2.0, 2.0, "normal", "test", ""),
         (501, "2026-12-22", "net_value", 2.1, 2.1, "normal", "test", "")])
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


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def test_fund_detail_api_readonly_and_gates(tmp_path, monkeypatch):
    db = _create_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)

    r = client.get("/api/fund-research/funds/000001")
    assert r.status_code == 200
    detail = r.json()
    assert detail["research_only"] is True and detail["is_formal_advice"] is False
    _assert_gates(detail)
    assert detail["status"] == "found"
    assert detail["basic_info"]["fund_code"] == "000001"
    assert detail["basic_info"]["fund_name"] == "测试基金A"
    assert detail["selected_share_code"] == "000001"
    assert detail["representative_share_code"] == "000001"
    assert detail["shares"][0]["share_code"] == "000001"
    assert detail["shares"][0]["is_selected"] is True

    r2 = client.get("/api/fund-research/funds/000001",
                    params={"share_code": "000001"})
    assert r2.status_code == 200
    assert r2.json()["selected_share_code"] == "000001"

    assert client.get("/api/fund-research/funds/abc").status_code == 400
    assert client.get("/api/fund-research/funds/999999").status_code == 404
    assert client.get("/api/fund-research/funds/000001",
                      params={"share_code": "12"}).status_code == 400
    assert client.get("/api/fund-research/funds/000001",
                      params={"share_code": "999999"}).status_code == 400

    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_fund_detail_api_missing_db_returns_503(tmp_path, monkeypatch):
    db = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    assert client.get("/api/fund-research/funds/000001").status_code == 503
