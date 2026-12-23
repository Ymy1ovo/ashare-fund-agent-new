"""阶段 3B-39：同组多基金批量研究判断摘要专项测试（临时库/目录）。"""
from __future__ import annotations

import hashlib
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
from app.fund_research_workbench.batch_decision import (  # noqa: E402
    MAX_BATCH_CODES, batch_decision_to_json, build_batch_decision_summary,
    render_batch_decision_markdown,
)
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "batch.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200,
            money: bool = False, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"测试批量基金{code}"
    kw: dict = {
        "fetch_basic": lambda c: {
            "name": nm, "full_name": nm + "全称", "company": "测试基金公司",
            "type": "货币型" if money else ftype,
            "benchmark": benchmark, "established": "2018-01-01",
        },
        "fetch_dividend": lambda c: [],
    }
    if money:
        kw["fetch_money"] = lambda c: [
            {"nav_date": d, "per_10k_yield": 0.6, "seven_day_annual": 2.2}
            for d in _days(n=n)
        ]
    else:
        ds = _days(n=n)
        unit = [{"nav_date": d, "unit_nav": 1.0 + i * 0.0005}
                for i, d in enumerate(ds)]
        acc = [{"nav_date": d, "acc_nav": 1.0 + i * 0.0006}
               for i, d in enumerate(ds)]
        kw["fetch_nav"] = lambda c, k: unit if k == "unit" else acc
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
def batch_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "022300", n=1200, name="同组可研究基金")
    _ingest(db, "022301", n=800, name="同组有条件基金")
    _ingest(db, "022302", n=1, name="同组证据不足基金")
    _ingest(db, "022303", n=1200, name="跨组对照基金",
            ftype="股票型-普通", benchmark="中证500指数收益率×95%")
    _ingest(db, "022304", n=1200, money=True, name="货币对照组")
    return db


def test_batch_summary_same_peer_group_and_no_ranking(batch_db):
    doc = build_batch_decision_summary(
        batch_db, ["022300", "022301", "022302"])
    assert doc["status"] == "ok"
    assert doc["phase"] == "3B-39"
    assert doc["research_only"] is True and doc["is_formal_advice"] is False
    _assert_gates(doc)
    assert doc["same_peer_group"] is True
    assert doc["ranking_generated"] is False
    assert doc["count"] == 3
    assert doc["peer_key"]
    assert doc["posture_counts"] == {
        "research_ready": 1, "conditional_research": 1,
        "insufficient_evidence": 1,
    }
    assert [f["requested_code"] for f in doc["funds"]] == [
        "022300", "022301", "022302"]
    assert [x["requested_code"] for x in
            doc["posture_groups"]["research_ready"]] == ["022300"]
    assert [x["requested_code"] for x in
            doc["posture_groups"]["conditional_research"]] == ["022301"]
    assert [x["requested_code"] for x in
            doc["posture_groups"]["insufficient_evidence"]] == ["022302"]
    assert doc["group_summary"]["next_checks"]
    assert doc["group_summary"]["missing_core_counts"]
    assert "holdings" not in doc
    assert "portfolio" not in json.dumps(doc, ensure_ascii=False)
    _scan_forbidden(doc)

    md = render_batch_decision_markdown(doc)
    assert md.startswith("# 批量研究判断摘要")
    assert "判断分布" in md
    assert "批量判断明细" in md
    assert "组内共性限制与下一步核查" in md
    assert "不生成正式排名" in md
    _scan_forbidden(md)
    js = json.loads(batch_decision_to_json(doc))
    assert js["phase"] == "3B-39"


def test_batch_summary_rejections(batch_db):
    cross = build_batch_decision_summary(batch_db, ["022300", "022303"])
    assert cross["status"] == "not_comparable"
    assert cross["same_peer_group"] is False
    assert len(cross["funds"]) == 2
    assert cross["ranking_generated"] is False

    money_mix = build_batch_decision_summary(batch_db, ["022300", "022304"])
    assert money_mix["status"] == "not_comparable"

    bad = build_batch_decision_summary(batch_db, ["022300", "abc"])
    assert bad["status"] == "invalid_code"
    dup = build_batch_decision_summary(batch_db, ["022300", "022300"])
    assert dup["status"] == "invalid_request"
    single = build_batch_decision_summary(batch_db, ["022300"])
    assert single["status"] == "invalid_request"
    too_many = build_batch_decision_summary(
        batch_db, [f"{i:06d}" for i in range(MAX_BATCH_CODES + 1)])
    assert too_many["status"] == "invalid_request"
    missing = build_batch_decision_summary(batch_db, ["022300", "999999"])
    assert missing["status"] == "not_found"

    md = render_batch_decision_markdown(cross)
    assert "not_comparable" in md and "不可跨组" in md
    _scan_forbidden(md)


def test_batch_api_and_cli_readonly(tmp_path, batch_db, monkeypatch):
    import py_compile  # noqa: PLC0415

    page = ROOT / "dashboard" / "pages" / "7_基金筛选与对比.py"
    py_compile.compile(str(page), doraise=True)
    text = page.read_text(encoding="utf-8")
    for needed in ("批量研究判断摘要", "build_batch_decision_summary",
                   "render_batch_decision_markdown"):
        assert needed in text, needed
    _scan_forbidden(text)

    before = hashlib.sha256(batch_db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=batch_db))
    client = TestClient(app)
    body = {"codes": ["022300", "022301", "022302"]}
    r = client.post("/api/fund-research/decisions/batch", json=body)
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["status"] == "ok"
    assert payload["posture_counts"]["research_ready"] == 1
    assert "markdown" not in payload

    r2 = client.post("/api/fund-research/decisions/batch",
                     json={**body, "include_markdown": True})
    assert r2.status_code == 200
    assert "# 批量研究判断摘要" in r2.json()["markdown"]
    _assert_gates(r2.json())

    assert client.post("/api/fund-research/decisions/batch",
                       json={"codes": ["022300", "022303"]}).status_code == 400
    assert client.post("/api/fund-research/decisions/batch",
                       json={"codes": ["022300", "abc"]}).status_code == 400
    assert client.post("/api/fund-research/decisions/batch",
                       json={"codes": ["022300", "999999"]}).status_code == 404
    assert hashlib.sha256(batch_db.read_bytes()).hexdigest() == before

    from scripts.generate_batch_decision_brief import main as cli_main  # noqa: PLC0415

    out = tmp_path / "out"
    assert cli_main(["022300", "022301", "022302",
                     "--db", str(batch_db), "--out-dir", str(out)]) == 0
    md_path = out / "batch_decision_brief.md"
    js_path = out / "batch_decision_brief.json"
    assert md_path.is_file() and js_path.is_file()
    assert md_path.read_text(encoding="utf-8").startswith("# 批量研究判断摘要")
    before_md = md_path.read_bytes()
    before_js = js_path.read_bytes()
    assert cli_main(["022300", "022301", "022302",
                     "--db", str(batch_db), "--out-dir", str(out)]) == 1
    assert md_path.read_bytes() == before_md
    assert js_path.read_bytes() == before_js
    _scan_forbidden(md_path.read_text(encoding="utf-8"))

    missing_db = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=missing_db))
    rm = client.post("/api/fund-research/decisions/batch", json=body)
    assert rm.status_code == 503
    assert not missing_db.exists()
