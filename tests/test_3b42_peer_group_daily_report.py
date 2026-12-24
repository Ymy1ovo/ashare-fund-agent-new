"""阶段 3B-42：同类组整组研究判断接入每日研究日报与入口页速览。"""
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
    build_daily_research_report, render_daily_report_markdown,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.peer_group_decision import list_peer_groups  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "daily_peer_group.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"测试日报同类基金{code}"
    ds = _days(n=n)
    unit = [{"nav_date": d, "unit_nav": 1.0 + i * 0.0005}
            for i, d in enumerate(ds)]
    acc = [{"nav_date": d, "acc_nav": 1.0 + i * 0.0006}
           for i, d in enumerate(ds)]
    kw = {
        "fetch_basic": lambda c: {
            "name": nm, "full_name": nm + "全称", "company": "测试基金公司",
            "type": ftype, "benchmark": benchmark,
            "established": "2018-01-01",
        },
        "fetch_nav": lambda c, k: unit if k == "unit" else acc,
        "fetch_dividend": lambda c: [],
    }
    res = UserFundIngestor(db, **kw).ingest_one(code)
    assert res.status == "ingested"


def _find_group(listing, codes):
    wanted = set(codes)
    for g in listing["groups"]:
        if {m["fund_code"] for m in g["members"]} == wanted:
            return g
    raise AssertionError(f"group not found for {codes}")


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
def report_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "022700", n=1200, name="同组日报研究基金")
    _ingest(db, "022701", n=800, name="同组日报条件基金")
    _ingest(db, "022702", n=1, name="同组日报证据基金")
    _ingest(db, "022703", n=1200, name="单成员日报基金",
            benchmark="创业板指收益率×95%")
    _ingest(db, "022704", n=1200, name="债券未知日报基金",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    return db


def test_daily_report_peer_group_decision(report_db):
    listing = list_peer_groups(report_db)
    g = _find_group(listing, ["022700", "022701", "022702"])
    pk = g["peer_key"]
    day = "2021-04-14"
    doc = build_daily_research_report(
        report_db, report_date=day, decision_peer_key=pk)
    ds = doc["decision_summary"]
    assert ds["type"] == "peer_group" and ds["status"] == "ok"
    assert ds["result"]["phase"] == "3B-41"
    assert ds["result"]["peer_key"] == pk
    assert ds["result"]["posture_counts"] == {
        "research_ready": 1, "conditional_research": 1,
        "insufficient_evidence": 1,
    }
    _assert_gates(doc)
    assert any("同类组整组研究判断" in n for n in doc["key_notes"])
    md = render_daily_report_markdown(doc)
    assert "## 研究判断摘要" in md
    assert pk in md
    assert "fund_code 升序" in md
    _scan_forbidden(doc)
    _scan_forbidden(md)

    with pytest.raises(WorkbenchDataError):
        build_daily_research_report(
            report_db, report_date=day, decision_codes="022700",
            decision_peer_key=pk)

    single = _find_group(listing, ["022703"])
    r_single = build_daily_research_report(
        report_db, report_date=day, decision_peer_key=single["peer_key"])
    assert r_single["decision_summary"]["status"] == "invalid_request"
    assert "整组研究判断摘要不可用" in render_daily_report_markdown(r_single)

    unknown = _find_group(listing, ["022704"])
    r_unknown = build_daily_research_report(
        report_db, report_date=day, decision_peer_key=unknown["peer_key"])
    assert r_unknown["decision_summary"]["status"] == "not_comparable"

    missing = build_daily_research_report(
        report_db, report_date=day, decision_peer_key="active_equity|不存在")
    assert missing["decision_summary"]["status"] == "not_found"


def test_daily_report_api_and_cli_peer_group(tmp_path, report_db, monkeypatch):
    before = hashlib.sha256(report_db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=report_db))
    client = TestClient(app)
    listing = client.get("/api/fund-research/peer-groups").json()
    pk = _find_group(listing, ["022700", "022701", "022702"])["peer_key"]

    r = client.get("/api/fund-research/daily-report",
                   params={"report_date": "2021-04-14",
                           "decision_peer_key": pk})
    assert r.status_code == 200
    p = r.json()
    assert p["decision_summary"]["type"] == "peer_group"
    assert p["decision_summary"]["status"] == "ok"
    _assert_gates(p)

    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_codes": "022700",
                              "decision_peer_key": pk}).status_code == 400
    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_peer_key": "active_equity|不存在"}).status_code == 404
    single_pk = _find_group(listing, ["022703"])["peer_key"]
    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_peer_key": single_pk}).status_code == 400
    assert hashlib.sha256(report_db.read_bytes()).hexdigest() == before

    from scripts.generate_daily_research_report import main as cli_main  # noqa: PLC0415

    out = tmp_path / "out"
    assert cli_main(["--date", "2021-04-14", "--db", str(report_db),
                     "--out-dir", str(out),
                     "--decision-peer-key", pk]) == 0
    md_path = out / "daily_research_report_2021-04-14.md"
    js_path = out / "daily_research_report_2021-04-14.json"
    assert md_path.is_file() and js_path.is_file()
    assert "## 研究判断摘要" in md_path.read_text(encoding="utf-8")
    payload = json.loads(js_path.read_text(encoding="utf-8"))
    assert payload["decision_summary"]["type"] == "peer_group"

    out_bad = tmp_path / "out_bad"
    assert cli_main(["--date", "2021-04-14", "--db", str(report_db),
                     "--out-dir", str(out_bad),
                     "--decision-codes", "022700",
                     "--decision-peer-key", pk]) == 1
    assert not (out_bad / "daily_research_report_2021-04-14.md").exists()


def test_entry_page_peer_group_quick_view(report_db):
    page9 = ROOT / "dashboard" / "pages" / "9_每日研究日报.py"
    page13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
    t9 = page9.read_text(encoding="utf-8")
    t13 = page13.read_text(encoding="utf-8")
    assert "decision_peer_key" in t9
    assert "peer_key" in t13 and "build_peer_group_decision" in t13
    _scan_forbidden(t9)
    _scan_forbidden(t13)

    spec = importlib.util.spec_from_file_location("entry_page_3b42", page13)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    listing = list_peer_groups(report_db)
    pk = _find_group(listing, ["022700", "022701", "022702"])["peer_key"]
    res = module.summarize_decision_input(report_db, pk)
    assert res["type"] == "peer_group" and res["status"] == "ok"
    assert res["result"]["posture_counts"]["insufficient_evidence"] == 1
    single_pk = _find_group(listing, ["022703"])["peer_key"]
    res2 = module.summarize_decision_input(report_db, single_pk)
    assert res2["type"] == "peer_group"
    assert res2["status"] == "invalid_request"
