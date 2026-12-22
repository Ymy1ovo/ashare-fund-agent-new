"""阶段 3B-26：基金对比只读 API 专项测试（临时 SQLite，不写正式库）。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from datetime import date, timedelta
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


def _weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _create_db(tmp_path: Path) -> tuple[Path, list[str]]:
    db = tmp_path / "fund.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    dates = _weekdays(date(2025, 1, 2), 300)
    conn = sqlite3.connect(db)
    funds = [
        (1, "200001", "测试股票基金A", "股票型", "沪深300指数"),
        (2, "200002", "测试股票基金B", "股票型", "沪深300指数"),
        (3, "200003", "测试纯债基金C", "债券型-普通债券", "中债综合指数"),
    ]
    for fid, code, name, l1, benchmark in funds:
        conn.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "fund_full_name, fund_company, fund_type_l1, fund_type_l2, "
            "is_index_fund, benchmark, established_date, lifecycle_status, "
            "source, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fid, code, name, name + "全称", "测试基金公司", l1, l1, 0,
             benchmark, "2020-01-01", "active", "test",
             "2026-12-22T00:00:00+00:00"))
        conn.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, "
            "share_class_code, share_class_name, is_primary, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (fid, fid, code, name, 1, "test", "2026-12-22T00:00:00+00:00"))
        nav_rows = []
        level = 1.0 + 0.1 * fid
        for idx, d in enumerate(dates):
            level *= 1.0 + 0.0001 * fid + 0.0002 * ((idx % 5) - 2) * 0.01
            nav_rows.append((fid, d, "net_value", round(level, 4),
                             round(level * 1.05, 6), "normal", "test", ""))
        conn.executemany(
            "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
            "unit_nav, acc_nav, nav_status, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?)", nav_rows)
    conn.commit()
    conn.close()
    return db, dates


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def test_fund_compare_api_readonly_and_gates(tmp_path, monkeypatch):
    db, dates = _create_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)

    r = client.post("/api/fund-research/compare",
                    json={"codes": ["200001", "200002"]})
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["status"] == "ok"
    assert payload["ranking_generated"] is False
    assert payload["same_peer_group"] is True
    assert payload["cross_group_comparison_allowed"] is False
    assert len(payload["funds"]) == 2
    assert set(payload["curves"]) == {"200001", "200002"}
    assert payload["common_window"]["date_min"] == dates[0]
    assert payload["common_window"]["date_max"] == dates[-1]

    mid = dates[150]
    r2 = client.post("/api/fund-research/compare", json={
        "codes": ["200001", "200002"],
        "start_date": dates[10], "end_date": mid})
    assert r2.status_code == 200
    p2 = r2.json()
    assert p2["status"] == "ok"
    _assert_gates(p2)
    assert p2["funds"][0]["actual_start_date"] == dates[10]
    assert p2["funds"][0]["actual_end_date"] == mid

    # 非同类组：保留 blocked 状态与沙盒标识，不生成排名
    r3 = client.post("/api/fund-research/compare",
                     json={"codes": ["200001", "200003"]})
    assert r3.status_code == 200
    p3 = r3.json()
    assert p3["status"] == "not_comparable"
    assert p3["ranking_generated"] is False
    assert p3["research_only"] is True and p3["is_formal_advice"] is False
    _assert_gates(p3)

    # 请求校验：单只/重复/非法代码/非法日期/起止倒置 -> 400；未知字段 -> 422
    assert client.post("/api/fund-research/compare",
                       json={"codes": ["200001"]}).status_code == 400
    assert client.post("/api/fund-research/compare",
                       json={"codes": ["200001", "200001"]}).status_code == 400
    assert client.post("/api/fund-research/compare",
                       json={"codes": ["200001", "abc"]}).status_code == 400
    assert client.post("/api/fund-research/compare", json={
        "codes": ["200001", "200002"],
        "start_date": "bad-date"}).status_code == 400
    assert client.post("/api/fund-research/compare", json={
        "codes": ["200001", "200002"],
        "start_date": "2025-12-31", "end_date": "2025-01-02"}).status_code == 400
    assert client.post("/api/fund-research/compare", json={
        "codes": ["200001", "200002"],
        "auto_trade": True}).status_code == 422

    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_fund_compare_api_missing_db_returns_503(tmp_path, monkeypatch):
    db = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)
    assert client.post("/api/fund-research/compare",
                       json={"codes": ["200001", "200002"]}).status_code == 503
