"""阶段 3B-36：只读连接模式与基金实用报告只读 API 专项测试。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.database.db import get_connection, readonly_db_mode  # noqa: E402
from app.fund.ingest_user_funds import UserFundIngestor  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _days(start="2018-01-01", n=800):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_report_db(tmp_path: Path) -> Path:
    db = tmp_path / "report.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    ds = _days(n=800)
    unit = [{"nav_date": d, "unit_nav": 1.0 + i * 0.0005}
            for i, d in enumerate(ds)]
    acc = [{"nav_date": d, "acc_nav": 1.0 + i * 0.0006}
           for i, d in enumerate(ds)]
    ing = UserFundIngestor(
        db,
        fetch_basic=lambda c: {
            "name": "测试报告基金", "full_name": "测试报告基金全称",
            "company": "测试基金公司", "type": "股票型-普通",
            "benchmark": "沪深300指数收益率×95%", "established": "2018-01-01"},
        fetch_nav=lambda c, k: unit if k == "unit" else acc,
        fetch_dividend=lambda c: [])
    res = ing.ingest_one("022001")
    assert res.status == "ingested"
    return db


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def test_readonly_db_mode_denies_writes_and_missing_file(tmp_path):
    db = tmp_path / "ro.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    conn.execute("INSERT INTO t (v) VALUES ('a')")
    conn.commit()
    conn.close()
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    with readonly_db_mode():
        with get_connection(db) as c:
            assert c.execute("PRAGMA query_only").fetchone()[0] == 1
            assert c.execute("SELECT count(*) FROM t").fetchone()[0] == 1
            with pytest.raises(sqlite3.OperationalError):
                c.execute("INSERT INTO t (v) VALUES ('b')")
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    with get_connection(db) as c:
        assert c.execute("PRAGMA query_only").fetchone()[0] == 0
        c.execute("INSERT INTO t (v) VALUES ('b')")
        c.commit()
    missing = tmp_path / "missing.db"
    with readonly_db_mode():
        with pytest.raises(sqlite3.OperationalError):
            with get_connection(missing) as _c:
                pass
    assert not missing.exists()


def test_fund_report_api_readonly_and_markdown(tmp_path, monkeypatch):
    db = _make_report_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)

    r = client.get("/api/fund-research/funds/022001/report")
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["status"] == "found"
    assert payload["query"] == "022001"
    assert "1_basic_info" in payload and "12_limitations" in payload
    assert "gate" in payload and "markdown" not in payload

    r2 = client.get("/api/fund-research/funds/022001/report",
                    params={"include_markdown": True})
    assert r2.status_code == 200
    p2 = r2.json()
    assert "markdown" in p2 and "# 研究报告" in p2["markdown"]
    _assert_gates(p2)

    assert client.get("/api/fund-research/funds/abc/report").status_code == 400
    assert client.get("/api/fund-research/funds/999999/report").status_code == 404
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_fund_report_api_missing_db_returns_503(tmp_path, monkeypatch):
    missing = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=missing))
    client = TestClient(app)
    r = client.get("/api/fund-research/funds/022001/report")
    assert r.status_code == 503
    assert "数据库文件不存在" in r.json()["detail"]
    assert not missing.exists()
