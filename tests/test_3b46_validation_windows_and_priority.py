"""阶段 3B-46：多窗口后续净值观察与数据完整性优先级专项测试。"""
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
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.data_completeness_priority import (  # noqa: E402
    build_data_completeness_priorities,
    render_completeness_priorities_markdown,
)
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    archive_decision_snapshot,
)
from app.fund_research_workbench.decision_validation import (  # noqa: E402
    validate_snapshot_against_nav, validate_snapshot_multi_window,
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
    db = tmp_path / "completeness.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"完整性测试基金{code}"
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


@pytest.fixture()
def base_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "024000", n=1200, name="完整性主研究基金")
    _ingest(db, "024001", n=800, name="完整性条件研究基金")
    _ingest(db, "024002", n=1, name="完整性证据不足基金")
    _ingest(db, "024003", n=1200, name="完整性单成员基金",
            benchmark="创业板指收益率×95%")
    _ingest(db, "024004", n=1200, name="完整性未知债券基金",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    return db


def test_multi_window_validation_thresholds(base_db, tmp_path):
    hist = tmp_path / "snapshots"
    doc = build_decision_brief("024000", base_db)
    assert doc["status"] == "found"

    early = archive_decision_snapshot(doc, hist, "single", "2020-01-01")
    res = validate_snapshot_multi_window(early["snapshot"], base_db)
    assert res["phase"] == "3B-46" and res["status"] == "descriptive_available"
    assert res["windows"] == [20, 60, 120]
    assert res["research_only"] is True and res["is_formal_advice"] is False
    _assert_gates(res)
    _scan_forbidden(res)
    assert len(res["window_summary"]) == 3
    assert all(x["overall_status"] == "descriptive_available"
               for x in res["window_summary"])
    assert all(x["descriptive_available_entities"] == 1
               for x in res["window_summary"])
    item = res["results"][0]
    assert item["share_code"] == "024000"
    assert item["status"] == "descriptive_available"
    assert item["total_post_snapshot_observations"] >= 120
    assert len(item["windows"]) == 3
    for w, expected in zip(item["windows"], (20, 60, 120)):
        assert w["window"] == expected
        assert w["status"] == "descriptive_available"
        assert w["observations"] == expected
        assert w["window_cumulative_change"] > 0
        assert w["window_max_drawdown"] == 0.0
        assert w["descriptive_only"] is True
        assert w["cannot_prove_predictive_value"] is True
    assert item["windows"][0]["first_nav_date"] == "2020-01-02"
    assert item["windows"][0]["window_end_nav_date"] < \
        item["windows"][2]["window_end_nav_date"]

    # 兼容原有单窗口接口
    single = validate_snapshot_against_nav(early["snapshot"], base_db)
    assert single["status"] == "descriptive_available"
    assert single["results"][0]["observations"] >= 120

    partial = archive_decision_snapshot(doc, hist, "single", "2021-01-01")
    res_p = validate_snapshot_multi_window(partial["snapshot"], base_db)
    assert res_p["status"] == "partial_descriptive"
    ws = {x["window"]: x for x in res_p["window_summary"]}
    assert ws[20]["overall_status"] == "descriptive_available"
    assert ws[60]["overall_status"] == "descriptive_available"
    assert ws[120]["overall_status"] == "insufficient_evidence"
    pitem = res_p["results"][0]
    assert pitem["status"] == "partial_descriptive"
    wmap = {x["window"]: x for x in pitem["windows"]}
    assert wmap[20]["status"] == "descriptive_available"
    assert wmap[60]["status"] == "descriptive_available"
    assert wmap[120]["status"] == "insufficient_horizon"
    assert "120" in wmap[120]["reason"]
    assert wmap[120]["window_cumulative_change"] is None

    late = archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    res_l = validate_snapshot_multi_window(late["snapshot"], base_db)
    assert res_l["status"] == "insufficient_evidence"
    litem = res_l["results"][0]
    assert litem["status"] == "insufficient_horizon"
    assert litem["total_post_snapshot_observations"] == 0
    assert all(w["status"] == "insufficient_horizon"
               for w in litem["windows"])
    assert all(x["overall_status"] == "insufficient_evidence"
               for x in res_l["window_summary"])

    for bad_windows in ((0,), (-1, 20), [], "abc", (True,)):
        with pytest.raises(WorkbenchDataError):
            validate_snapshot_multi_window(
                late["snapshot"], base_db, windows=bad_windows)
    custom = validate_snapshot_multi_window(
        late["snapshot"], base_db, windows=(5, 5, 10))
    assert custom["windows"] == [5, 10]


def test_completeness_priorities_module_and_cli(base_db, tmp_path):
    before = hashlib.sha256(base_db.read_bytes()).hexdigest()
    hist = tmp_path / "reports" / "decision_snapshots"
    payload = build_data_completeness_priorities(
        base_db, history_dir=hist, as_of_date="2026-12-25")
    assert payload["phase"] == "3B-46" and payload["status"] == "ok"
    assert payload["research_only"] is True
    assert payload["is_formal_advice"] is False
    assert payload["as_of_date"] == "2026-12-25"
    _assert_gates(payload)
    _scan_forbidden(payload)
    items = payload["items"]
    assert payload["item_count"] == len(items)
    assert sum(payload["priority_counts"].values()) == len(items)
    order = {"P1": 1, "P2": 2, "P3": 3}
    priorities = [order[x["priority"]] for x in items]
    assert priorities == sorted(priorities)
    by_id = {x["item_id"]: x for x in items}
    assert by_id["peer:reliability_blocked_low"]["priority"] == "P1"
    assert by_id["peer:reliability_blocked_low"]["count"] >= 1
    assert by_id["fee:purchase_redeem_coverage"]["priority"] == "P1"
    assert by_id["audit:holding_period_structured_data"]["priority"] == "P1"
    assert by_id["data:nav_freshness"]["priority"] == "P1"
    assert by_id["data:nav_freshness"]["count"] > 0
    assert by_id["peer:no_high_reliability_group"]["priority"] == "P2"
    assert by_id["history:no_snapshots"]["priority"] == "P3"
    assert payload["peer_reliability_summary"]["group_count"] >= 3
    assert payload["snapshot_stability_summary"]["series_count"] == 0

    md = render_completeness_priorities_markdown(payload)
    assert "# 数据完整性与验证样本优先级" in md
    assert "## P1" in md and "## P2" in md
    _scan_forbidden(md)

    doc = build_decision_brief("024000", base_db)
    archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    payload2 = build_data_completeness_priorities(
        base_db, history_dir=hist, as_of_date="2026-12-25")
    by2 = {x["item_id"]: x for x in payload2["items"]}
    assert "history:insufficient_series" in by2
    assert by2["history:insufficient_series"]["priority"] == "P2"
    assert by2["history:insufficient_series"]["count"] == 1

    from scripts.audit_completeness_priorities import main as cli_main  # noqa: PLC0415

    assert cli_main(["--db", str(base_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--format", "json"]) == 0
    out = tmp_path / "priority_out"
    assert cli_main(["--db", str(base_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--out-dir", str(out)]) == 0
    assert (out / "completeness_priorities.md").is_file()
    js = json.loads((out / "completeness_priorities.json").read_text(encoding="utf-8"))
    assert js["phase"] == "3B-46"
    assert cli_main(["--db", str(base_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--out-dir", str(out)]) == 1
    with pytest.raises(WorkbenchDataError):
        build_data_completeness_priorities(
            base_db, history_dir=hist, as_of_date="bad-date")
    assert hashlib.sha256(base_db.read_bytes()).hexdigest() == before


def test_completeness_api_multi_window_api_and_page(base_db, tmp_path, monkeypatch):
    before = hashlib.sha256(base_db.read_bytes()).hexdigest()
    report_dir = tmp_path / "reports"
    hist = report_dir / "decision_snapshots"
    doc = build_decision_brief("024000", base_db)
    saved = archive_decision_snapshot(doc, hist, "single", "2020-01-01")
    sid = saved["snapshot_id"]
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=base_db, report_dir=report_dir))
    client = TestClient(app)

    r_ep = client.get("/api/fund-research/endpoints")
    assert r_ep.status_code == 200
    assert r_ep.json()["count"] == 22

    r_prio = client.get("/api/fund-research/data-completeness-priorities")
    assert r_prio.status_code == 200
    pp = r_prio.json()
    assert pp["phase"] == "3B-46" and pp["status"] == "ok"
    assert pp["research_only"] is True and pp["is_formal_advice"] is False
    assert pp["item_count"] == len(pp["items"]) >= 1
    _assert_gates(pp)
    _scan_forbidden(pp)

    r_val = client.get(
        f"/api/fund-research/decision-snapshots/{sid}",
        params={"include_validation": True})
    assert r_val.status_code == 200
    vp = r_val.json()
    assert vp["nav_validation"]["status"] == "descriptive_available"
    mw = vp["nav_validation_windows"]
    assert mw["phase"] == "3B-46"
    assert mw["status"] == "descriptive_available"
    assert mw["windows"] == [20, 60, 120]
    assert len(mw["window_summary"]) == 3
    assert mw["results"][0]["status"] == "descriptive_available"
    _assert_gates(vp)

    missing = tmp_path / "missing.db"
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=missing, report_dir=report_dir))
    assert client.get(
        "/api/fund-research/data-completeness-priorities").status_code == 503
    assert not missing.exists()
    assert hashlib.sha256(base_db.read_bytes()).hexdigest() == before

    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "数据完整性与验证样本优先级（只读）", "读取数据完整性优先级",
        "entry_completeness_btn",
        "/api/fund-research/data-completeness-priorities",
        "多窗口观察", "阶段 3B-46",
    ):
        assert needed in text, needed
    _scan_forbidden(text)
