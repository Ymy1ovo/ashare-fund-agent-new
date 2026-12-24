"""阶段 3B-41：同类组发现与整组研究判断专项测试。"""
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
from app.fund_research_workbench.batch_decision import (  # noqa: E402
    render_batch_decision_markdown,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision, list_peer_groups,
)
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "peer_group.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"测试同类组基金{code}"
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


def _find_group(listing, codes):
    wanted = set(codes)
    for g in listing["groups"]:
        got = {m["fund_code"] for m in g["members"]}
        if got == wanted:
            return g
    raise AssertionError(f"group not found for {codes}")


@pytest.fixture()
def group_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "022500", n=1200, name="同组研究主基金")
    _ingest(db, "022501", n=800, name="同组条件主基金")
    _ingest(db, "022502", n=1, name="同组证据主基金")
    _ingest(db, "022503", n=1200, name="另一组第一基金",
            benchmark="中证500指数收益率×95%")
    _ingest(db, "022504", n=1200, name="另一组第二基金",
            benchmark="中证500指数收益率×95%")
    _ingest(db, "022505", n=1200, name="债券未知组",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    _ingest(db, "022506", n=1200, name="单成员组",
            benchmark="创业板指收益率×95%")
    for i in range(11):
        _ingest(db, f"0226{i:02d}", n=1, name=f"超上限组{i}",
                benchmark="上证50指数收益率×95%")
    return db


def test_list_peer_groups_and_group_decision(group_db):
    listing = list_peer_groups(group_db)
    assert listing["phase"] == "3B-41" and listing["status"] == "ok"
    assert listing["research_only"] is True and listing["is_formal_advice"] is False
    _assert_gates(listing)
    assert listing["ranking_generated"] is False
    assert listing["group_count"] == len(listing["groups"])
    assert [g["peer_key"] for g in listing["groups"]] == sorted(
        g["peer_key"] for g in listing["groups"])
    assert "holdings" not in listing
    assert "portfolio" not in json.dumps(listing, ensure_ascii=False)
    g = _find_group(listing, ["022500", "022501", "022502"])
    assert g["member_count"] == 3 and g["share_count"] == 3
    assert g["valid_for_batch_decision"] is True
    assert len(g["members"]) == 3

    doc = build_peer_group_decision(group_db, g["peer_key"])
    assert doc["phase"] == "3B-41" and doc["status"] == "ok"
    assert doc["peer_key"] == g["peer_key"]
    assert doc["count"] == 3
    assert doc["posture_counts"] == {
        "research_ready": 1, "conditional_research": 1,
        "insufficient_evidence": 1,
    }
    assert [f["requested_code"] for f in doc["funds"]] == [
        "022500", "022501", "022502"]
    assert doc["query"]["codes"] == ["022500", "022501", "022502"]
    assert doc["group_meta"]["member_count"] == 3
    assert doc["ranking_generated"] is False
    assert "holdings" not in doc
    assert "portfolio" not in json.dumps(doc, ensure_ascii=False)
    _assert_gates(doc)
    _scan_forbidden(doc)
    md = render_batch_decision_markdown(doc)
    assert "同类组" in md and "022500" in md
    _scan_forbidden(md)


def test_peer_group_decision_rejections(group_db):
    listing = list_peer_groups(group_db)
    unknown_group = _find_group(listing, ["022505"])
    assert unknown_group["valid_peer_key"] is False
    assert unknown_group["valid_for_batch_decision"] is False
    r = build_peer_group_decision(group_db, unknown_group["peer_key"])
    assert r["status"] == "not_comparable"

    single = _find_group(listing, ["022506"])
    assert single["valid_for_batch_decision"] is False
    rs = build_peer_group_decision(group_db, single["peer_key"])
    assert rs["status"] == "invalid_request"

    too_many = _find_group(listing, [f"0226{i:02d}" for i in range(11)])
    assert too_many["member_count"] == 11
    assert too_many["valid_for_batch_decision"] is False
    rm = build_peer_group_decision(group_db, too_many["peer_key"])
    assert rm["status"] == "invalid_request"

    missing = build_peer_group_decision(group_db, "active_equity|不存在的组")
    assert missing["status"] == "not_found"
    empty = build_peer_group_decision(group_db, "  ")
    assert empty["status"] == "invalid_request"


def test_peer_group_api_cli_and_page(tmp_path, group_db, monkeypatch):
    before = hashlib.sha256(group_db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=group_db))
    client = TestClient(app)

    r_list = client.get("/api/fund-research/peer-groups")
    assert r_list.status_code == 200
    listing = r_list.json()
    assert listing["research_only"] is True and listing["is_formal_advice"] is False
    _assert_gates(listing)
    pk = _find_group(listing, ["022500", "022501", "022502"])["peer_key"]

    r = client.post("/api/fund-research/peer-groups/decision",
                    json={"peer_key": pk})
    assert r.status_code == 200
    p = r.json()
    assert p["status"] == "ok" and p["peer_key"] == pk
    assert p["posture_counts"]["insufficient_evidence"] == 1
    _assert_gates(p)
    assert "markdown" not in p
    r2 = client.post("/api/fund-research/peer-groups/decision",
                     json={"peer_key": pk, "include_markdown": True})
    assert r2.status_code == 200
    assert "同类组" in r2.json()["markdown"]

    assert client.post("/api/fund-research/peer-groups/decision",
                       json={"peer_key": "active_equity|不存在"}).status_code == 404
    unknown_pk = _find_group(listing, ["022505"])["peer_key"]
    assert client.post("/api/fund-research/peer-groups/decision",
                       json={"peer_key": unknown_pk}).status_code == 400
    single_pk = _find_group(listing, ["022506"])["peer_key"]
    assert client.post("/api/fund-research/peer-groups/decision",
                       json={"peer_key": single_pk}).status_code == 400
    assert hashlib.sha256(group_db.read_bytes()).hexdigest() == before

    from scripts.generate_peer_group_decision import main as cli_main  # noqa: PLC0415

    assert cli_main(["--list", "--db", str(group_db), "--format", "json"]) == 0
    out = tmp_path / "out"
    assert cli_main([pk, "--db", str(group_db), "--out-dir", str(out)]) == 0
    files = sorted(out.iterdir())
    assert len(files) == 2
    md_path = next(p for p in files if p.suffix == ".md")
    js_path = next(p for p in files if p.suffix == ".json")
    assert md_path.read_text(encoding="utf-8").startswith("# 批量研究判断摘要")
    assert json.loads(js_path.read_text(encoding="utf-8"))["phase"] == "3B-41"
    before_md = md_path.read_bytes()
    assert cli_main([pk, "--db", str(group_db), "--out-dir", str(out)]) == 1
    assert md_path.read_bytes() == before_md

    page7 = ROOT / "dashboard" / "pages" / "7_基金筛选与对比.py"
    spec = importlib.util.spec_from_file_location("page7_3b41", page7)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    opts = module.peer_group_options([
        {"peer_key": "active_equity|沪深300", "fund_code": "022500"},
        {"peer_key": "active_equity|沪深300", "fund_code": "022501"},
        {"peer_key": "bond_pure|unknown", "fund_code": "022505"},
        {"peer_key": "active_equity|unique", "fund_code": "022506"},
    ])
    assert opts == [("active_equity|沪深300", 2)]
    text = page7.read_text(encoding="utf-8")
    assert "按同类组生成判断摘要" in text
    _scan_forbidden(text)
