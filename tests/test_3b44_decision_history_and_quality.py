"""阶段 3B-44：研究判断历史留档、置信度分解、同类组可靠性与后续净值验证专项测试。"""
from __future__ import annotations

import copy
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
    build_batch_decision_summary,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    archive_decision_snapshot, compare_decision_snapshots,
    list_decision_snapshots, load_decision_snapshot, validate_snapshot_id,
)
from app.fund_research_workbench.decision_validation import (  # noqa: E402
    validate_snapshot_against_nav,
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
    db = tmp_path / "decision_history.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"历史判断测试基金{code}"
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
    _ingest(db, "022900", n=1200, name="历史判断主研究基金")
    _ingest(db, "022901", n=800, name="历史判断条件研究基金")
    _ingest(db, "022902", n=1, name="历史判断证据不足基金")
    _ingest(db, "022903", n=1200, name="历史判断未知基准债券",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    _ingest(db, "022904", n=1200, name="历史判断单成员基金",
            benchmark="创业板指收益率×95%")
    return db


def test_confidence_components_and_peer_reliability(group_db):
    doc = build_decision_brief("022900", group_db)
    assert doc["status"] == "found"
    dec = doc["decision"]
    cc = dec["confidence_components"]
    for key in (
        "overall_quality_level", "series_quality_level", "source_quality_level",
        "core_evidence_checks", "core_evidence_all_ok",
        "high_severity_flag_count", "medium_severity_flag_count",
        "computable_indicators", "not_computable_indicators",
        "not_applicable_indicators", "calibration_rule",
    ):
        assert key in cc, key
    checks = cc["core_evidence_checks"]
    assert set(checks) == {
        "ret_12m_ok", "max_drawdown_available", "annualized_volatility_ok",
    }
    assert cc["core_evidence_all_ok"] is all(checks.values())
    assert cc["overall_quality_level"] == doc["data_quality"]["overall_level"]
    assert cc["high_severity_flag_count"] == dec["flag_counts"]["high"]
    assert cc["medium_severity_flag_count"] == dec["flag_counts"]["medium"]
    assert cc["computable_indicators"] == doc["data_quality"]["computable_count"]
    assert cc["not_computable_indicators"] == doc["data_quality"]["not_computable_count"]
    assert cc["not_applicable_indicators"] == doc["data_quality"]["not_applicable_count"]
    assert "high" in cc["calibration_rule"]

    listing = list_peer_groups(group_db)
    valid_g = _find_group(listing, ["022900", "022901", "022902"])
    assert valid_g["valid_for_batch_decision"] is True
    assert valid_g["reliability_level"] in ("medium", "high")
    assert isinstance(valid_g["reliability_reasons"], list)
    group_doc = build_peer_group_decision(group_db, valid_g["peer_key"])
    assert group_doc["status"] == "ok"
    assert group_doc["group_meta"]["reliability_level"] == valid_g["reliability_level"]
    assert group_doc["group_meta"]["reliability_reasons"] == \
        valid_g["reliability_reasons"]

    unknown_g = _find_group(listing, ["022903"])
    assert unknown_g["reliability_level"] == "blocked"
    assert any("unknown" in r for r in unknown_g["reliability_reasons"])
    assert unknown_g["valid_for_batch_decision"] is False

    single_g = _find_group(listing, ["022904"])
    assert single_g["valid_for_batch_decision"] is False
    assert single_g["reliability_level"] == "low"
    assert any("成员仅 1 只" in r for r in single_g["reliability_reasons"])


def test_snapshot_archive_list_load_compare(group_db, tmp_path):
    hist = tmp_path / "snapshots"
    doc = build_decision_brief("022900", group_db)
    assert doc["status"] == "found"

    saved_a = archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    sid_a = saved_a["snapshot_id"]
    assert validate_snapshot_id(sid_a) == sid_a
    assert saved_a["path"].is_file()
    saved_b = archive_decision_snapshot(doc, hist, "single", "2021-04-13")
    sid_b = saved_b["snapshot_id"]
    with pytest.raises(FileExistsError):
        archive_decision_snapshot(doc, hist, "single", "2021-04-14")

    entries = list_decision_snapshots(hist)
    assert [e["snapshot_date"] for e in entries] == ["2021-04-14", "2021-04-13"]
    assert all(e["valid"] is True and e["error"] is None for e in entries)
    assert entries[0]["snapshot_type"] == "single"
    assert entries[0]["snapshot_key"] == "022900"
    assert entries[0]["summary"]["share_code"] == "022900"

    loaded = load_decision_snapshot(hist, sid_a)
    assert loaded["snapshot_id"] == sid_a
    assert loaded["decision_summary"]["phase"] == "3B-38"
    assert loaded["research_only"] is True and loaded["is_formal_advice"] is False
    _assert_gates(loaded)

    stable = compare_decision_snapshots(hist, sid_b, sid_a)
    assert stable["status"] == "ok"
    assert stable["summary"]["entity_count"] == 1
    assert stable["summary"]["overall_stability"] == "stable"
    assert stable["summary"]["posture_changed_count"] == 0
    assert stable["summary"]["confidence_changed_count"] == 0
    assert stable["summary"]["evidence_changed_count"] == 0
    assert stable["summary"]["explanation_required"] is False
    ent = stable["entities"][0]
    assert ent["stable"] is True and ent["explanation_required"] is False
    _assert_gates(stable)
    _scan_forbidden(stable)

    changed_doc = copy.deepcopy(doc)
    changed_doc["decision"]["posture"] = "conditional_research"
    changed_doc["decision"]["posture_label"] = "有条件研究（先核查限制）"
    changed_doc["decision"]["confidence"] = "low"
    changed_doc["decision"]["risk_flags"].append({
        "code": "test_new_flag", "severity": "medium",
        "message": "测试新增风险限制", "evidence": None,
    })
    changed_doc["decision"]["key_reasons"].append("新增测试理由")
    changed_doc["data_gaps"]["missing_core_indicators"] = ["ret_36m"]
    saved_c = archive_decision_snapshot(
        changed_doc, hist, "single", "2021-04-15")
    sid_c = saved_c["snapshot_id"]

    changed = compare_decision_snapshots(hist, sid_a, sid_c)
    assert changed["status"] == "ok"
    summary = changed["summary"]
    assert summary["overall_stability"] == "changed"
    assert summary["posture_changed_count"] == 1
    assert summary["confidence_changed_count"] == 1
    assert summary["evidence_changed_count"] == 1
    assert summary["explanation_required"] is True
    ent_c = changed["entities"][0]
    assert ent_c["posture_before"] == doc["decision"]["posture"]
    assert ent_c["posture_after"] == "conditional_research"
    assert ent_c["flags_added"][0]["code"] == "test_new_flag"
    assert ent_c["missing_added"] == ["ret_36m"]
    assert ent_c["reasons_changed"] is True
    assert ent_c["explanation_required"] is True
    _scan_forbidden(changed)

    assert compare_decision_snapshots(hist, sid_a, sid_a)["status"] == "invalid_request"

    batch_doc = build_batch_decision_summary(
        group_db, ["022900", "022901", "022902"])
    assert batch_doc["status"] == "ok"
    sb_a = archive_decision_snapshot(batch_doc, hist, "batch", "2021-04-14")
    sb_b = archive_decision_snapshot(batch_doc, hist, "batch", "2021-04-13")
    cb = compare_decision_snapshots(hist, sb_b["snapshot_id"], sb_a["snapshot_id"])
    assert cb["status"] == "ok"
    assert cb["summary"]["entity_count"] == 3
    assert cb["summary"]["overall_stability"] == "stable"

    listing = list_peer_groups(group_db)
    pk = _find_group(listing, ["022900", "022901", "022902"])["peer_key"]
    pg_doc = build_peer_group_decision(group_db, pk)
    assert pg_doc["status"] == "ok"
    spg = archive_decision_snapshot(pg_doc, hist, "peer_group", "2021-04-14")
    nc = compare_decision_snapshots(hist, sid_a, spg["snapshot_id"])
    assert nc["status"] == "not_comparable"
    assert "不可直接对比" in nc["reason"]

    empty = tmp_path / "no_such_dir"
    assert list_decision_snapshots(empty, allow_missing=True) == []
    with pytest.raises(WorkbenchDataError):
        list_decision_snapshots(empty)
    with pytest.raises(WorkbenchDataError):
        load_decision_snapshot(hist, "bad_id")
    with pytest.raises(WorkbenchDataError):
        load_decision_snapshot(
            hist, "decision_snapshot_2021-04-14_single_000000000000")
    with pytest.raises(WorkbenchDataError):
        validate_snapshot_id("decision_snapshot_bad")

    bad_doc = copy.deepcopy(doc)
    bad_doc["research_only"] = False
    with pytest.raises(WorkbenchDataError):
        archive_decision_snapshot(
            bad_doc, tmp_path / "bad_out", "single", "2021-04-14")
    with pytest.raises(WorkbenchDataError):
        archive_decision_snapshot(
            doc, tmp_path / "bad_out", "single", "2021-13-40")

    bad_dir = tmp_path / "bad_snapshots"
    bad_dir.mkdir()
    (bad_dir / "decision_snapshot_bad.json").write_text("{}", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        list_decision_snapshots(bad_dir)

    corrupt_dir = tmp_path / "corrupt_snapshots"
    corrupt_dir.mkdir()
    (corrupt_dir / f"{sid_a}.json").write_text("{not json", encoding="utf-8")
    corrupt_entries = list_decision_snapshots(corrupt_dir)
    assert len(corrupt_entries) == 1
    assert corrupt_entries[0]["valid"] is False
    assert corrupt_entries[0]["error"]
    with pytest.raises(WorkbenchDataError):
        load_decision_snapshot(corrupt_dir, sid_a)


def test_snapshot_nav_validation(group_db, tmp_path):
    hist = tmp_path / "snapshots_val"
    doc = build_decision_brief("022900", group_db)
    early = archive_decision_snapshot(doc, hist, "single", "2020-01-01")
    res = validate_snapshot_against_nav(
        early["snapshot"], group_db, min_observations=20)
    assert res["phase"] == "3B-44"
    assert res["status"] == "descriptive_available"
    assert res["research_only"] is True and res["is_formal_advice"] is False
    _assert_gates(res)
    _scan_forbidden(res)
    assert len(res["results"]) == 1
    item = res["results"][0]
    assert item["status"] == "descriptive_available"
    assert item["share_code"] == "022900"
    assert item["observations"] >= 20
    assert item["first_nav_date"] > "2020-01-01"
    assert item["latest_nav_date"] == "2021-04-14"
    assert item["post_snapshot_cumulative_change"] > 0
    assert item["post_snapshot_max_drawdown"] == 0.0
    assert item["descriptive_only"] is True
    assert item["cannot_prove_predictive_value"] is True

    late = archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    res_late = validate_snapshot_against_nav(
        late["snapshot"], group_db, min_observations=20)
    assert res_late["status"] == "insufficient_evidence"
    item2 = res_late["results"][0]
    assert item2["status"] == "insufficient_horizon"
    assert item2["observations"] == 0
    assert item2["descriptive_only"] is True
    assert item2["cannot_prove_predictive_value"] is True


def test_decision_snapshot_api_cli_and_readonly(group_db, tmp_path, monkeypatch):
    before = hashlib.sha256(group_db.read_bytes()).hexdigest()
    hist = tmp_path / "reports" / "decision_snapshots"
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=group_db,
                        report_dir=tmp_path / "reports"))
    client = TestClient(app)

    r0 = client.get("/api/fund-research/decision-snapshots")
    assert r0.status_code == 200
    p0 = r0.json()
    assert p0["directory_exists"] is False and p0["count"] == 0
    _assert_gates(p0)

    from scripts.archive_decision_snapshot import main as cli_main  # noqa: PLC0415

    assert cli_main(["--code", "022900", "--date", "2020-01-01",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 0
    assert cli_main(["--code", "022900", "--date", "2020-01-01",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 1
    assert cli_main(["--code", "022900", "--date", "2021-04-14",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 0
    assert cli_main(["--codes", "022900,022901,022902",
                     "--date", "2021-04-14",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 0
    pk = _find_group(list_peer_groups(group_db),
                     ["022900", "022901", "022902"])["peer_key"]
    assert cli_main(["--peer-key", pk, "--date", "2021-04-15",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 0
    count_before_bad = len(list(hist.glob("*.json")))
    assert cli_main(["--code", "999999", "--date", "2021-04-15",
                     "--db", str(group_db), "--out-dir", str(hist)]) == 1
    assert len(list(hist.glob("*.json"))) == count_before_bad == 4

    r_list = client.get("/api/fund-research/decision-snapshots")
    assert r_list.status_code == 200
    lp = r_list.json()
    assert lp["directory_exists"] is True
    assert lp["count"] == 4
    assert {s["snapshot_type"] for s in lp["snapshots"]} == {
        "single", "batch", "peer_group"}
    _assert_gates(lp)
    _scan_forbidden(lp)
    single_snaps = [s for s in lp["snapshots"]
                    if s["snapshot_type"] == "single"]
    assert len(single_snaps) == 2
    sid_early = next(s["snapshot_id"] for s in single_snaps
                     if s["snapshot_date"] == "2020-01-01")
    sid_late = next(s["snapshot_id"] for s in single_snaps
                    if s["snapshot_date"] == "2021-04-14")
    batch_snap = next(s for s in lp["snapshots"]
                      if s["snapshot_type"] == "batch")

    r_detail = client.get(f"/api/fund-research/decision-snapshots/{sid_early}")
    assert r_detail.status_code == 200
    dp = r_detail.json()
    assert dp["snapshot_id"] == sid_early
    assert dp["snapshot_type"] == "single"
    assert "nav_validation" not in dp
    _assert_gates(dp)

    r_val = client.get(
        f"/api/fund-research/decision-snapshots/{sid_early}",
        params={"include_validation": True})
    assert r_val.status_code == 200
    vp = r_val.json()
    assert vp["nav_validation"]["status"] == "descriptive_available"
    assert vp["nav_validation"]["results"][0]["observations"] >= 20
    _assert_gates(vp)
    _scan_forbidden(vp)

    r_cmp = client.get(
        "/api/fund-research/decision-snapshots/compare",
        params={"left_id": sid_early, "right_id": sid_late})
    assert r_cmp.status_code == 200
    cp = r_cmp.json()
    assert cp["status"] == "ok"
    assert cp["summary"]["overall_stability"] == "stable"
    _assert_gates(cp)

    assert client.get(
        "/api/fund-research/decision-snapshots/bad_id").status_code == 400
    missing_id = "decision_snapshot_2020-01-01_single_000000000000"
    assert client.get(
        f"/api/fund-research/decision-snapshots/{missing_id}").status_code == 404

    r_same = client.get(
        "/api/fund-research/decision-snapshots/compare",
        params={"left_id": sid_early, "right_id": sid_early})
    assert r_same.status_code == 400
    r_nc = client.get(
        "/api/fund-research/decision-snapshots/compare",
        params={"left_id": sid_early,
                "right_id": batch_snap["snapshot_id"]})
    assert r_nc.status_code == 400
    assert "不可直接对比" in r_nc.json()["detail"]
    r_inv = client.get(
        "/api/fund-research/decision-snapshots/compare",
        params={"left_id": "bad", "right_id": sid_early})
    assert r_inv.status_code == 400
    r_mis = client.get(
        "/api/fund-research/decision-snapshots/compare",
        params={"left_id": sid_early, "right_id": missing_id})
    assert r_mis.status_code == 404

    assert hashlib.sha256(group_db.read_bytes()).hexdigest() == before
