"""阶段 3B-45：历史判断快照产品化（稳定性汇总、手动批量归档、页面只读入口）专项测试。"""
from __future__ import annotations

import copy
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
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    archive_decision_snapshot, list_decision_snapshots,
)
from app.fund_research_workbench.decision_stability import (  # noqa: E402
    summarize_decision_stability,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision, list_peer_groups,
)
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")
PAGE13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path) -> Path:
    db = tmp_path / "decision_stability.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"快照产品测试基金{code}"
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


def _changed_doc(doc: dict, posture: str) -> dict:
    out = copy.deepcopy(doc)
    out["decision"]["posture"] = posture
    out["decision"]["posture_label"] = f"测试档位-{posture}"
    out["decision"]["confidence"] = "low"
    out["decision"]["risk_flags"].append({
        "code": "test_new_flag", "severity": "medium",
        "message": "测试新增风险限制", "evidence": None,
    })
    return out


@pytest.fixture()
def product_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "023000", n=1200, name="快照产品主基金")
    _ingest(db, "023001", n=800, name="快照产品条件基金")
    _ingest(db, "023002", n=1, name="快照产品证据基金")
    _ingest(db, "023003", n=1200, name="快照中证第一基金",
            benchmark="中证500指数收益率×95%")
    _ingest(db, "023004", n=1200, name="快照中证第二基金",
            benchmark="中证500指数收益率×95%")
    _ingest(db, "023005", n=1200, name="快照单成员基金",
            benchmark="创业板指收益率×95%")
    _ingest(db, "023006", n=1200, name="快照未知债券基金",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    return db


def test_stability_summary_and_attention(product_db, tmp_path):
    hist = tmp_path / "snapshots"
    doc_a = build_decision_brief("023000", product_db)
    assert doc_a["status"] == "found"
    pos_a = doc_a["decision"]["posture"]
    pos_b = "conditional_research" if pos_a != "conditional_research" else "research_ready"
    doc_b = _changed_doc(doc_a, pos_b)
    doc_c = copy.deepcopy(doc_b)
    doc_c["decision"]["posture"] = pos_a
    doc_c["decision"]["posture_label"] = doc_a["decision"]["posture_label"]

    archive_decision_snapshot(doc_a, hist, "single", "2021-04-12")
    archive_decision_snapshot(doc_a, hist, "single", "2021-04-13")
    archive_decision_snapshot(doc_b, hist, "single", "2021-04-14")
    archive_decision_snapshot(doc_c, hist, "single", "2021-04-15")

    listing = list_peer_groups(product_db)
    pk = _find_group(listing, ["023000", "023001", "023002"])["peer_key"]
    pg_doc = build_peer_group_decision(product_db, pk)
    assert pg_doc["status"] == "ok"
    archive_decision_snapshot(pg_doc, hist, "peer_group", "2021-04-14")

    result = summarize_decision_stability(hist)
    assert result["phase"] == "3B-45" and result["status"] == "ok"
    assert result["research_only"] is True and result["is_formal_advice"] is False
    assert result["ranking_generated"] is False
    assert result["directory_exists"] is True
    _assert_gates(result)
    _scan_forbidden(result)
    summary = result["summary"]
    assert summary["series_count"] == 2
    assert summary["snapshot_count"] == 5
    assert summary["invalid_snapshot_count"] == 0
    assert summary["insufficient_history_series_count"] == 1
    assert summary["stable_series_count"] == 0
    assert summary["changed_explained_series_count"] == 0
    assert summary["changed_unexplained_series_count"] == 1
    assert summary["posture_changed_count"] == 2
    assert summary["confidence_changed_count"] == 1
    assert summary["evidence_changed_count"] == 1
    assert summary["explanation_required_count"] == 2
    assert summary["unexplained_change_count"] == 1

    by_key = {s["series_key"]: s for s in result["series"]}
    single = by_key["single:023000"]
    assert single["point_count"] == 4
    assert single["first_date"] == "2021-04-12"
    assert single["last_date"] == "2021-04-15"
    assert single["transition_count"] == 3
    assert single["stable_transition_count"] == 1
    assert single["changed_transition_count"] == 2
    assert single["posture_changed_count"] == 2
    assert single["confidence_changed_count"] == 1
    assert single["evidence_changed_count"] == 1
    assert single["explanation_required_count"] == 2
    assert single["unexplained_change_count"] == 1
    assert single["needs_attention"] is True
    assert single["status"] == "changed_unexplained"
    t0, t1, t2 = single["transitions"]
    assert t0["overall_stability"] == "stable"
    assert t0["unexplained"] is False and t0["explanation_required"] is False
    assert t1["posture_or_confidence_changed"] is True
    assert t1["has_evidence_change"] is True
    assert t1["explanation_required"] is True and t1["unexplained"] is False
    assert any("test_new_flag" in (ce.get("flags_added") or [])
               for ce in t1["changed_entities"])
    assert t2["posture_changed_count"] == 1
    assert t2["confidence_changed_count"] == 0
    assert t2["evidence_changed_count"] == 0
    assert t2["posture_or_confidence_changed"] is True
    assert t2["has_evidence_change"] is False
    assert t2["explanation_required"] is True and t2["unexplained"] is True

    pg = by_key[f"peer_group:{pk}"]
    assert pg["point_count"] == 1
    assert pg["transition_count"] == 0
    assert pg["status"] == "insufficient_history"
    assert pg["needs_attention"] is False

    empty = summarize_decision_stability(tmp_path / "missing_dir")
    assert empty["directory_exists"] is False
    assert empty["summary"]["series_count"] == 0
    assert empty["summary"]["snapshot_count"] == 0
    assert empty["series"] == []
    _assert_gates(empty)

    corrupt = tmp_path / "corrupt_dir"
    corrupt.mkdir()
    (corrupt / "decision_snapshot_2021-04-12_single_000000000000.json").write_text(
        "{broken", encoding="utf-8")
    cres = summarize_decision_stability(corrupt)
    assert cres["summary"]["invalid_snapshot_count"] == 1
    assert cres["summary"]["snapshot_count"] == 0
    assert cres["invalid_snapshot_ids"] == [
        "decision_snapshot_2021-04-12_single_000000000000"]

    bad_dir = tmp_path / "bad_names"
    bad_dir.mkdir()
    (bad_dir / "decision_snapshot_bad.json").write_text("{}", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        summarize_decision_stability(bad_dir)


def test_batch_archive_cli_api_stability_and_readonly(
        product_db, tmp_path, monkeypatch):
    before = hashlib.sha256(product_db.read_bytes()).hexdigest()
    hist = tmp_path / "reports" / "decision_snapshots"
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=product_db,
                        report_dir=tmp_path / "reports"))
    client = TestClient(app)

    r0 = client.get("/api/fund-research/decision-snapshots/stability")
    assert r0.status_code == 200
    p0 = r0.json()
    assert p0["directory_exists"] is False
    assert p0["summary"]["series_count"] == 0
    _assert_gates(p0)

    from scripts.archive_daily_decision_snapshots import (  # noqa: PLC0415
        main as batch_main,
    )

    listing = list_peer_groups(product_db)
    pk1 = _find_group(listing, ["023000", "023001", "023002"])["peer_key"]
    pk2 = _find_group(listing, ["023003", "023004"])["peer_key"]
    args = ["--date", "2021-04-12", "--db", str(product_db),
            "--out-dir", str(hist)]
    assert batch_main([*args, "--code", "023000",
                       "--codes", "023000,023001,023002",
                       "--peer-key", pk1]) == 0
    assert len(list(hist.glob("*.json"))) == 3
    assert batch_main([*args, "--code", "023000",
                       "--codes", "023000,023001,023002",
                       "--peer-key", pk1]) == 0
    assert len(list(hist.glob("*.json"))) == 3
    assert batch_main([*args, "--peer-groups"]) == 0
    assert len(list(hist.glob("*.json"))) == 4
    assert batch_main([*args, "--code", "999999"]) == 1
    assert len(list(hist.glob("*.json"))) == 4
    assert batch_main(args) == 1
    assert len(list(hist.glob("*.json"))) == 4

    r_list = client.get("/api/fund-research/decision-snapshots")
    assert r_list.status_code == 200
    assert r_list.json()["count"] == 4
    _assert_gates(r_list.json())

    r_stab = client.get("/api/fund-research/decision-snapshots/stability")
    assert r_stab.status_code == 200
    sp = r_stab.json()
    assert sp["phase"] == "3B-45" and sp["status"] == "ok"
    assert sp["directory_exists"] is True
    assert sp["summary"]["series_count"] == 4
    assert sp["summary"]["snapshot_count"] == 4
    assert sp["summary"]["insufficient_history_series_count"] == 4
    assert sp["summary"]["unexplained_change_count"] == 0
    keys = {s["series_key"] for s in sp["series"]}
    assert f"peer_group:{pk1}" in keys and f"peer_group:{pk2}" in keys
    assert "single:023000" in keys
    _assert_gates(sp)
    _scan_forbidden(sp)

    bad = hist / "decision_snapshot_bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert client.get(
        "/api/fund-research/decision-snapshots/stability").status_code == 503
    bad.unlink()
    assert client.get("/api/fund-research/decision-snapshots").status_code == 200
    assert hashlib.sha256(product_db.read_bytes()).hexdigest() == before


def test_page13_snapshot_section_helpers(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("entry_page_3b45", PAGE13)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "历史研究判断快照（只读）", "显示历史判断快照列表（只读）",
        "查看所选历史判断快照", "对比所选历史判断快照",
        "include_validation", "archive_daily_decision_snapshots",
        "/api/fund-research/decision-snapshots/stability",
        "entry_snapshot",
    ):
        assert needed in text, needed
    _scan_forbidden(text)

    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=tmp_path / "data" / "fund.db",
                        report_dir=tmp_path / "reports"))
    assert module.default_snapshot_dir() == \
        tmp_path / "reports" / "decision_snapshots"
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=tmp_path / "data" / "fund.db"))
    assert module.default_snapshot_dir() == \
        tmp_path / "reports" / "decision_snapshots"
    assert module.snapshot_entry_label({
        "snapshot_date": "2026-12-24",
        "snapshot_type": "single",
        "snapshot_key": "001938",
        "snapshot_id": "decision_snapshot_2026-12-24_single_001ff1da459c",
    }) == ("2026-12-24 | single | 001938 | "
           "decision_snapshot_2026-12-24_single_001ff1da459c")
