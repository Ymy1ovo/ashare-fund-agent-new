"""阶段 3B-43：第一阶段收口（日报归档闭环 + 入口页同类组联动 + 端到端）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.database.db as db_module  # noqa: E402
from app.fund.ingest_user_funds import UserFundIngestor  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_research_workbench.daily_report import (  # noqa: E402
    build_daily_research_report, export_daily_report,
)
from app.fund_research_workbench.peer_group_decision import list_peer_groups  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "first_stage.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"收口测试基金{code}"
    ds = _days(n=n)
    unit = [{"nav_date": d, "unit_nav": 1.0 + i * 0.0005}
            for i, d in enumerate(ds)]
    acc = [{"nav_date": d, "acc_nav": 1.0 + i * 0.0006}
           for i, d in enumerate(ds)]
    kw = {
        "fetch_basic": lambda c: {
            "name": nm, "full_name": nm + "全称", "company": "测试基金公司",
            "type": "股票型-普通", "benchmark": benchmark,
            "established": "2018-01-01",
        },
        "fetch_nav": lambda c, k: unit if k == "unit" else acc,
        "fetch_dividend": lambda c: [],
    }
    res = UserFundIngestor(db, **kw).ingest_one(code)
    assert res.status == "ingested"


def _assert_gates(payload):
    gates = payload["gates"]
    assert gates["ready_for_backtest"] is False
    assert gates["ready_for_formal_ranking"] is False
    assert gates["benchmark_fully_reproducible"] is False
    assert gates["source"] == "static_closed"
    assert gates["gate_version"] == "3B-9.23.v1"


def _scan_forbidden(obj):
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    for w in FORBIDDEN:
        assert w not in text, w


@pytest.fixture()
def stage_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "022800", n=1200, name="收口同组研究基金")
    _ingest(db, "022801", n=800, name="收口同组条件基金")
    _ingest(db, "022802", n=1, name="收口同组证据基金")
    _ingest(db, "022803", n=1200, name="收口单成员基金",
            benchmark="创业板指收益率×95%")
    return db


def test_first_stage_end_to_end_chain(tmp_path, stage_db, monkeypatch):
    before = hashlib.sha256(stage_db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=stage_db,
                                        report_dir=tmp_path / "reports"))
    client = TestClient(app)

    listing = client.get("/api/fund-research/peer-groups")
    assert listing.status_code == 200
    lp = listing.json()
    _assert_gates(lp)
    g = next(g for g in lp["groups"]
             if {m["fund_code"] for m in g["members"]} == {"022800", "022801", "022802"})
    pk = g["peer_key"]

    grp = client.post("/api/fund-research/peer-groups/decision",
                      json={"peer_key": pk, "include_markdown": True})
    assert grp.status_code == 200 and grp.json()["status"] == "ok"
    assert grp.json()["posture_counts"] == {
        "research_ready": 1, "conditional_research": 1,
        "insufficient_evidence": 1,
    }
    _assert_gates(grp.json())

    single = client.get("/api/fund-research/funds/022800/decision")
    assert single.status_code == 200
    assert single.json()["decision"]["posture"] == "research_ready"
    _assert_gates(single.json())

    batch = client.post("/api/fund-research/decisions/batch",
                        json={"codes": ["022800", "022801", "022802"]})
    assert batch.status_code == 200
    assert batch.json()["posture_counts"]["insufficient_evidence"] == 1

    day14 = "2021-04-14"
    r_live = client.get("/api/fund-research/daily-report",
                        params={"report_date": day14, "decision_peer_key": pk})
    assert r_live.status_code == 200
    assert r_live.json()["decision_summary"]["type"] == "peer_group"
    assert r_live.json()["decision_summary"]["status"] == "ok"

    # 归档两日真实日报（临时库/临时历史目录），再走历史列表/查看/对比
    p13 = build_daily_research_report(
        stage_db, report_date="2021-04-13", decision_codes="022800")
    p14 = build_daily_research_report(
        stage_db, report_date=day14, decision_peer_key=pk)
    hist = tmp_path / "reports" / "daily_research"
    export_daily_report(p13, hist)
    export_daily_report(p14, hist)

    h_list = client.get("/api/fund-research/daily-report/history")
    assert h_list.status_code == 200
    assert h_list.json()["count"] == 2
    _assert_gates(h_list.json())
    h_one = client.get("/api/fund-research/daily-report/history/2021-04-14")
    assert h_one.status_code == 200
    assert h_one.json()["decision_summary"]["type"] == "peer_group"
    assert "## 研究判断摘要" in client.get(
        "/api/fund-research/daily-report/history/2021-04-14",
        params={"include_markdown": True}).json()["markdown"]
    h_cmp = client.get("/api/fund-research/daily-report/history/compare",
                       params={"date_a": "2021-04-13", "date_b": "2021-04-14"})
    assert h_cmp.status_code == 200
    assert "data_changes" in h_cmp.json()
    _assert_gates(h_cmp.json())
    assert hashlib.sha256(stage_db.read_bytes()).hexdigest() == before


def test_entry_page_peer_group_list_and_pages_static(stage_db):
    import py_compile  # noqa: PLC0415

    page9 = ROOT / "dashboard" / "pages" / "9_每日研究日报.py"
    page13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
    py_compile.compile(str(page9), doraise=True)
    py_compile.compile(str(page13), doraise=True)
    t9 = page9.read_text(encoding="utf-8")
    t13 = page13.read_text(encoding="utf-8")
    for needed in ("export_daily_report", "default_history_dir",
                   "dr_archive_history", "同时归档到历史日报目录"):
        assert needed in t9, needed
    for needed in ("list_peer_groups", "peer_group_choices",
                   "显示可整组判断的同类组列表",
                   "原每日 23:00 前瞻观察定时任务已删除"):
        assert needed in t13, needed
    _scan_forbidden(t9)
    _scan_forbidden(t13)

    spec = importlib.util.spec_from_file_location("entry_page_3b43", page13)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    listing = list_peer_groups(stage_db)
    choices = module.peer_group_choices(listing)
    assert len(choices) == 1
    pk, n = choices[0]
    assert n == 3
    summary = module.summarize_decision_input(stage_db, pk)
    assert summary["type"] == "peer_group" and summary["status"] == "ok"
