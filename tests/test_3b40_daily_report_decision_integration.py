"""阶段 3B-40：每日研究日报/入口页接入研究判断摘要专项测试。"""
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
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "daily_decision.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"测试日报基金{code}"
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
def report_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "022400", n=1200, name="同组可研究日报基金")
    _ingest(db, "022401", n=800, name="同组有条件日报基金")
    _ingest(db, "022402", n=1, name="同组证据不足日报基金")
    _ingest(db, "022403", n=1200, name="跨组日报对照基金",
            benchmark="中证500指数收益率×95%")
    return db


def test_daily_report_single_decision_and_default_unchanged(report_db):
    day = "2021-04-14"
    base = build_daily_research_report(report_db, report_date=day)
    assert base["decision_summary"] is None
    _assert_gates(base)
    md0 = render_daily_report_markdown(base)
    assert "## 研究判断摘要" not in md0

    single = build_daily_research_report(
        report_db, report_date=day, decision_codes="022400")
    ds = single["decision_summary"]
    assert ds["type"] == "single" and ds["status"] == "found"
    assert ds["result"]["decision"]["posture"] == "research_ready"
    _assert_gates(single)
    assert any("研究判断摘要" in n for n in single["key_notes"])
    md = render_daily_report_markdown(single)
    assert "## 研究判断摘要" in md
    assert "可进入常规研究" in md
    assert "同组可研究日报基金" in md
    _scan_forbidden(single)
    _scan_forbidden(md)
    second = build_daily_research_report(
        report_db, report_date=day,
        decision_codes=["022401"])
    assert second["decision_summary"]["status"] == "found"
    assert "有条件研究" in render_daily_report_markdown(second)


def test_daily_report_batch_and_decision_errors(report_db):
    day = "2021-04-14"
    batch = build_daily_research_report(
        report_db, report_date=day,
        decision_codes=["022400", "022401", "022402"])
    ds = batch["decision_summary"]
    assert ds["type"] == "batch" and ds["status"] == "ok"
    assert ds["result"]["posture_counts"] == {
        "research_ready": 1, "conditional_research": 1,
        "insufficient_evidence": 1,
    }
    md = render_daily_report_markdown(batch)
    assert "## 研究判断摘要" in md
    assert "同类组" in md
    assert "按输入代码顺序" in md
    assert "同组可研究日报基金" in md
    _scan_forbidden(md)

    cross = build_daily_research_report(
        report_db, report_date=day, decision_codes="022400,022403")
    assert cross["decision_summary"]["status"] == "not_comparable"
    assert "批量研究判断摘要不可用" in render_daily_report_markdown(cross)

    bad = build_daily_research_report(
        report_db, report_date=day, decision_codes="abc")
    assert bad["decision_summary"]["status"] == "invalid_code"
    assert "研究判断摘要不可用" in render_daily_report_markdown(bad)

    missing = build_daily_research_report(
        report_db, report_date=day, decision_codes="999999")
    assert missing["decision_summary"]["status"] == "not_found"


def test_daily_report_api_and_cli_decision_integration(tmp_path, report_db, monkeypatch):
    import py_compile  # noqa: PLC0415

    before = hashlib.sha256(report_db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=report_db))
    client = TestClient(app)
    r0 = client.get("/api/fund-research/daily-report",
                    params={"report_date": "2021-04-14"})
    assert r0.status_code == 200
    assert r0.json()["decision_summary"] is None
    _assert_gates(r0.json())

    r1 = client.get("/api/fund-research/daily-report",
                    params={"report_date": "2021-04-14",
                            "decision_codes": "022400"})
    assert r1.status_code == 200
    assert r1.json()["decision_summary"]["type"] == "single"
    assert r1.json()["decision_summary"]["status"] == "found"

    r2 = client.get("/api/fund-research/daily-report",
                    params={"report_date": "2021-04-14",
                            "decision_codes": "022400,022401,022402"})
    assert r2.status_code == 200
    assert r2.json()["decision_summary"]["type"] == "batch"
    assert r2.json()["decision_summary"]["status"] == "ok"

    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_codes": "022400,022403"}).status_code == 400
    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_codes": "abc"}).status_code == 400
    assert client.get("/api/fund-research/daily-report",
                      params={"report_date": "2021-04-14",
                              "decision_codes": "999999"}).status_code == 404
    assert hashlib.sha256(report_db.read_bytes()).hexdigest() == before

    page9 = ROOT / "dashboard" / "pages" / "9_每日研究日报.py"
    page13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
    py_compile.compile(str(page9), doraise=True)
    py_compile.compile(str(page13), doraise=True)
    t9 = page9.read_text(encoding="utf-8")
    t13 = page13.read_text(encoding="utf-8")
    for needed in ("研究判断代码", "decision_codes"):
        assert needed in t9, needed
    for needed in ("研究判断速览", "summarize_decision_input",
                   "build_batch_decision_summary"):
        assert needed in t13, needed
    _scan_forbidden(t9)
    _scan_forbidden(t13)

    from scripts.generate_daily_research_report import main as cli_main  # noqa: PLC0415

    out = tmp_path / "out"
    assert cli_main(["--date", "2021-04-14", "--db", str(report_db),
                     "--out-dir", str(out),
                     "--decision-codes", "022400,022401,022402"]) == 0
    md_path = out / "daily_research_report_2021-04-14.md"
    js_path = out / "daily_research_report_2021-04-14.json"
    assert md_path.is_file() and js_path.is_file()
    assert "## 研究判断摘要" in md_path.read_text(encoding="utf-8")
    payload = json.loads(js_path.read_text(encoding="utf-8"))
    assert payload["decision_summary"]["status"] == "ok"

    out_bad = tmp_path / "out_bad"
    assert cli_main(["--date", "2021-04-14", "--db", str(report_db),
                     "--out-dir", str(out_bad),
                     "--decision-codes", "022400,022403"]) == 1
    assert not (out_bad / "daily_research_report_2021-04-14.md").exists()


def test_entry_page_decision_summary_helper(report_db):
    page = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
    spec = importlib.util.spec_from_file_location("entry_page_3b40", page)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    empty = module.summarize_decision_input(report_db, "")
    assert empty["type"] == "empty" and empty["status"] == "empty"
    single = module.summarize_decision_input(report_db, "022400")
    assert single["type"] == "single" and single["status"] == "found"
    assert single["result"]["decision"]["posture"] == "research_ready"
    batch = module.summarize_decision_input(report_db, "022400 022401 022402")
    assert batch["type"] == "batch" and batch["status"] == "ok"
    assert batch["result"]["posture_counts"]["insufficient_evidence"] == 1
    cross = module.summarize_decision_input(report_db, "022400,022403")
    assert cross["type"] == "batch" and cross["status"] == "not_comparable"
