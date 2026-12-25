"""阶段 3B-47：正式决策就绪度只读审计专项测试。"""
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
from app import gates as gate_module  # noqa: E402
from app.fund.ingest_user_funds import UserFundIngestor  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_research_workbench import formal_readiness as FR  # noqa: E402
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    archive_decision_snapshot,
)
from app.fund_research_workbench.formal_readiness import (  # noqa: E402
    build_formal_readiness, render_formal_readiness_markdown,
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
    db = tmp_path / "formal_readiness.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _ingest(db: Path, code: str, *, n: int = 1200, name: str | None = None,
            ftype: str = "股票型-普通",
            benchmark: str = "沪深300指数收益率×95%") -> None:
    nm = name or f"就绪度测试基金{code}"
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
def readiness_db(tmp_path):
    db = _make_db(tmp_path)
    _ingest(db, "025000", n=1200, name="就绪度主研究基金")
    _ingest(db, "025001", n=800, name="就绪度条件研究基金")
    _ingest(db, "025002", n=1, name="就绪度证据不足基金")
    _ingest(db, "025003", n=1200, name="就绪度单成员基金",
            benchmark="创业板指收益率×95%")
    _ingest(db, "025004", n=1200, name="就绪度未知债券基金",
            ftype="债券型-长期纯债", benchmark="中债综合全价指数")
    return db


def test_formal_readiness_blocked_with_real_rules(readiness_db, tmp_path):
    hist = tmp_path / "snapshots"
    doc = build_decision_brief("025000", readiness_db)
    archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    res = build_formal_readiness(
        readiness_db, hist, as_of_date="2026-12-25")
    assert res["phase"] == "3B-47"
    assert res["policy_version"] == "3B-47.v1"
    assert res["status"] == "blocked"
    assert res["ready_for_formal_investment"] is False
    assert res["research_only"] is True and res["is_formal_advice"] is False
    _assert_gates(res)
    _scan_forbidden(res)
    assert res["check_count"] == len(res["checks"]) == 7
    checks = {c["key"]: c for c in res["checks"]}
    assert set(checks) == {
        "gates_open", "nav_freshness", "validation_samples",
        "stability_samples", "peer_reliability", "data_completeness_p1",
        "data_quality_non_ok",
    }
    assert checks["gates_open"]["passed"] is False
    assert checks["nav_freshness"]["passed"] is False
    assert checks["nav_freshness"]["value"]["lag_days"] > 5
    assert checks["validation_samples"]["passed"] is False
    assert checks["validation_samples"]["value"]["validated_series_count"] == 0
    assert checks["stability_samples"]["passed"] is False
    assert checks["stability_samples"]["value"]["stable_ready_series_count"] == 0
    assert checks["peer_reliability"]["passed"] is False
    assert checks["peer_reliability"]["value"]["high_reliability_groups"] == 0
    assert checks["data_completeness_p1"]["passed"] is False
    assert checks["data_completeness_p1"]["value"]["p1_item_count"] >= 1
    assert checks["data_quality_non_ok"]["passed"] is True
    assert res["blocking_reason_count"] == len(res["blocking_reasons"]) >= 6
    joined = "\n".join(res["blocking_reasons"])
    for key in ("gates_open", "nav_freshness", "validation_samples",
                "stability_samples", "peer_reliability",
                "data_completeness_p1"):
        assert key in joined
    assert res["summary"]["latest_nav_date"] == "2021-04-14"
    assert res["summary"]["series_count"] == 1

    md = render_formal_readiness_markdown(res)
    assert "# 正式决策就绪度审计" in md
    assert "## 检查清单" in md and "## 阻塞原因" in md
    assert "blocked" in md
    _scan_forbidden(md)


def test_formal_readiness_ready_path_and_fail_closed(tmp_path, monkeypatch):
    db = _make_db(tmp_path)
    hist = tmp_path / "no_such_history"
    prio = {
        "as_of_date": "2026-12-25",
        "audit_summary": {"latest_nav_date": "2026-12-25"},
        "peer_reliability_summary": {
            "group_count": 5,
            "reliability_counts": {"blocked": 0, "low": 0,
                                   "medium": 0, "high": 5},
        },
        "priority_counts": {"P1": 0, "P2": 0, "P3": 0},
        "items": [],
        "next_priority_ids": [],
    }
    stability = {
        "series": [{
            "series_key": "single:025000",
            "snapshot_ids": ["sid-1", "sid-2"],
            "point_count": 2,
            "status": "stable",
        }]
    }
    mw_ok = {
        "status": "descriptive_available",
        "results": [{
            "status": "descriptive_available",
            "windows": [{"window": 20, "status": "descriptive_available"}],
        }],
    }
    monkeypatch.setattr(FR, "build_data_completeness_priorities",
                        lambda *a, **k: prio)
    monkeypatch.setattr(FR, "summarize_decision_stability",
                        lambda *a, **k: stability)
    monkeypatch.setattr(FR, "load_decision_snapshot",
                        lambda *a, **k: {"snapshot_id": "sid-2"})
    monkeypatch.setattr(FR, "validate_snapshot_multi_window",
                        lambda *a, **k: mw_ok)
    all_true = lambda: {k: True for k in gate_module.GATE_KEYS}
    with gate_module.gate_provider_override(all_true):
        res = build_formal_readiness(db, hist, as_of_date="2026-12-25")
        assert res["status"] == "ready"
        assert res["ready_for_formal_investment"] is True
        assert res["blocking_reason_count"] == 0
        assert all(c["passed"] is True for c in res["checks"])
        assert res["gates"]["source"] == "injected_provider"
        assert res["summary"]["validated_series_count"] == 1
        assert res["summary"]["high_reliability_groups"] == 5
    assert gate_module.report_gate_dict()["ready_for_backtest"] is False

    def boom(*a, **k):
        raise WorkbenchDataError("validation exploded")
    monkeypatch.setattr(FR, "validate_snapshot_multi_window", boom)
    with gate_module.gate_provider_override(all_true):
        res_fail = build_formal_readiness(db, hist, as_of_date="2026-12-25")
        assert res_fail["status"] == "blocked"
        assert res_fail["ready_for_formal_investment"] is False
        vc = next(c for c in res_fail["checks"]
                  if c["key"] == "validation_samples")
        assert vc["passed"] is False
        assert vc["value"]["details"][0]["status"] == "error"
        assert any("validation_samples" in r for r in res_fail["blocking_reasons"])


def test_formal_readiness_api_cli_page(readiness_db, tmp_path, monkeypatch):
    before = hashlib.sha256(readiness_db.read_bytes()).hexdigest()
    report_dir = tmp_path / "reports"
    hist = report_dir / "decision_snapshots"
    doc = build_decision_brief("025000", readiness_db)
    archive_decision_snapshot(doc, hist, "single", "2021-04-14")
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=readiness_db, report_dir=report_dir))
    client = TestClient(app)

    r_ep = client.get("/api/fund-research/endpoints")
    assert r_ep.status_code == 200
    assert r_ep.json()["count"] == 23

    r = client.get("/api/fund-research/formal-readiness")
    assert r.status_code == 200
    payload = r.json()
    assert payload["phase"] == "3B-47"
    assert payload["status"] == "blocked"
    assert payload["ready_for_formal_investment"] is False
    assert payload["check_count"] == 7
    assert payload["research_only"] is True
    assert payload["is_formal_advice"] is False
    _assert_gates(payload)
    _scan_forbidden(payload)

    from scripts.audit_formal_readiness import main as cli_main  # noqa: PLC0415

    assert cli_main(["--db", str(readiness_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--format", "json"]) == 0
    out = tmp_path / "readiness_out"
    assert cli_main(["--db", str(readiness_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--out-dir", str(out)]) == 0
    assert (out / "formal_readiness.md").is_file()
    js = json.loads((out / "formal_readiness.json").read_text(encoding="utf-8"))
    assert js["phase"] == "3B-47" and js["status"] == "blocked"
    assert cli_main(["--db", str(readiness_db), "--snapshot-dir", str(hist),
                     "--as-of", "2026-12-25", "--out-dir", str(out)]) == 1
    assert cli_main(["--db", str(readiness_db), "--snapshot-dir", str(hist),
                     "--as-of", "bad-date"]) == 1

    missing = tmp_path / "missing.db"
    monkeypatch.setattr(
        db_module, "settings",
        SimpleNamespace(database_path=missing, report_dir=report_dir))
    assert client.get("/api/fund-research/formal-readiness").status_code == 503
    assert not missing.exists()
    assert hashlib.sha256(readiness_db.read_bytes()).hexdigest() == before

    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "正式决策就绪度（只读）", "读取正式决策就绪度",
        "entry_formal_readiness_btn", "/api/fund-research/formal-readiness",
        "阶段 3B-47",
    ):
        assert needed in text, needed
    _scan_forbidden(text)
