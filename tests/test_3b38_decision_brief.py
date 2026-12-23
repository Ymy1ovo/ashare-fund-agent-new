"""阶段 3B-38：基金研究判断卡专项测试（临时库/临时目录，不写正式库）。"""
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
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    POSTURE_CONDITIONAL, POSTURE_INSUFFICIENT, POSTURE_RESEARCH_READY,
    build_decision_brief, decision_to_json, render_decision_brief_markdown,
)
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _days(start="2018-01-01", n=1200):
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


def _make_db(tmp_path: Path, code: str, *, n: int = 1200,
             money: bool = False, name: str | None = None) -> Path:
    db = tmp_path / f"{code}.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    nm = name or f"测试判断基金{code}"
    kw: dict = {
        "fetch_basic": lambda c: {
            "name": nm, "full_name": nm + "全称", "company": "测试基金公司",
            "type": "货币型" if money else "股票型-普通",
            "benchmark": "沪深300指数收益率×95%",
            "established": "2018-01-01",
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
    return db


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


def test_decision_brief_postures_independent_of_holdings(tmp_path):
    ready_db = _make_db(tmp_path, "022200", n=1200)
    cond_db = _make_db(tmp_path, "022201", n=800)
    insuff_db = _make_db(tmp_path, "022202", n=1)
    money_db = _make_db(tmp_path, "022203", n=1200, money=True)

    ready = build_decision_brief("022200", ready_db)
    assert ready["status"] == "found"
    assert ready["research_only"] is True and ready["is_formal_advice"] is False
    _assert_gates(ready)
    dec = ready["decision"]
    assert dec["posture"] == POSTURE_RESEARCH_READY
    assert dec["posture_label"] == "可进入常规研究"
    assert dec["confidence"] == "medium"  # 第三方来源限制置信度上限
    assert dec["flag_counts"]["high"] == 0 and dec["flag_counts"]["medium"] == 0
    assert dec["key_reasons"] and dec["what_would_change_judgment"]
    assert dec["boundary"]["is_forecast"] is False
    assert dec["boundary"]["is_investment_advice"] is False
    assert "holdings" not in ready
    assert "portfolio" not in json.dumps(ready, ensure_ascii=False)
    assert "ret_12m" in ready["core_metrics"]
    _scan_forbidden(ready)

    cond = build_decision_brief("022201", cond_db)
    assert cond["decision"]["posture"] == POSTURE_CONDITIONAL
    assert any(f["code"] == "series_quality_b" for f in cond["decision"]["risk_flags"])
    assert any("补齐" in x or "补充" in x
               for x in cond["decision"]["what_would_change_judgment"])

    insuff = build_decision_brief("022202", insuff_db)
    assert insuff["decision"]["posture"] == POSTURE_INSUFFICIENT
    assert insuff["decision"]["confidence"] == "low"
    assert any(f["code"] in ("ret_12m_unavailable", "max_drawdown_unavailable")
               for f in insuff["decision"]["risk_flags"])
    assert insuff["data_gaps"]["missing_core_indicators"]

    money = build_decision_brief("022203", money_db)
    assert money["basic_info"]["is_money_fund"] is True
    assert money["money_metrics"]["caliber"] == "money_market"
    assert money["decision"]["posture"] == POSTURE_RESEARCH_READY
    assert "ret_12m" not in money["core_metrics"]
    _scan_forbidden(money)


def test_decision_brief_markdown_and_not_found(tmp_path):
    db = _make_db(tmp_path, "022210", n=1200)
    doc = build_decision_brief("022210", db)
    md = render_decision_brief_markdown(doc)
    assert md.startswith("# 基金研究判断卡：")
    assert "可进入常规研究" in md
    assert "## 2. 风险与限制" in md
    assert "## 5. 什么条件下判断会改变" in md
    assert "## 6. 结论边界" in md
    assert "买入或卖出建议" in md  # 明确不可用于，不是操作指令
    _scan_forbidden(md)
    js = decision_to_json(doc)
    assert json.loads(js)["phase"] == "3B-38"

    bad = build_decision_brief("abc", db)
    assert bad["status"] == "invalid_code" and bad["decision"] is None
    missing = build_decision_brief("999999", db)
    assert missing["status"] == "not_found" and missing["decision"] is None
    md_missing = render_decision_brief_markdown(missing)
    assert "not_found" in md_missing


def test_decision_api_readonly_and_error_mapping(tmp_path, monkeypatch):
    db = _make_db(tmp_path, "022220", n=1200)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    monkeypatch.setattr(db_module, "settings", SimpleNamespace(database_path=db))
    client = TestClient(app)

    r = client.get("/api/fund-research/funds/022220/decision")
    assert r.status_code == 200
    payload = r.json()
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    _assert_gates(payload)
    assert payload["decision"]["posture"] == POSTURE_RESEARCH_READY
    assert "markdown" not in payload

    r2 = client.get("/api/fund-research/funds/022220/decision",
                    params={"include_markdown": True})
    assert r2.status_code == 200
    p2 = r2.json()
    assert "# 基金研究判断卡：" in p2["markdown"]
    _assert_gates(p2)

    assert client.get("/api/fund-research/funds/abc/decision").status_code == 400
    assert client.get("/api/fund-research/funds/999999/decision").status_code == 404
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    missing_db = tmp_path / "missing.db"
    monkeypatch.setattr(db_module, "settings",
                        SimpleNamespace(database_path=missing_db))
    rm = client.get("/api/fund-research/funds/022220/decision")
    assert rm.status_code == 503
    assert not missing_db.exists()


def test_decision_page_and_cli_export(tmp_path):
    import py_compile  # noqa: PLC0415

    page = ROOT / "dashboard" / "pages" / "7_基金筛选与对比.py"
    py_compile.compile(str(page), doraise=True)
    text = page.read_text(encoding="utf-8")
    for needed in ("研究判断卡", "build_decision_brief",
                   "render_decision_brief_markdown", "不依赖"):
        assert needed in text, needed
    _scan_forbidden(text)

    db = _make_db(tmp_path, "022230", n=1200)
    from scripts.generate_fund_decision_brief import main as cli_main  # noqa: PLC0415

    out = tmp_path / "out"
    assert cli_main(["022230", "--db", str(db), "--out-dir", str(out)]) == 0
    md_path = out / "decision_brief_022230.md"
    js_path = out / "decision_brief_022230.json"
    assert md_path.is_file() and js_path.is_file()
    assert md_path.read_text(encoding="utf-8").startswith("# 基金研究判断卡：")
    assert json.loads(js_path.read_text(encoding="utf-8"))["phase"] == "3B-38"
    before_md = md_path.read_bytes()
    before_js = js_path.read_bytes()
    assert cli_main(["022230", "--db", str(db), "--out-dir", str(out)]) == 1
    assert md_path.read_bytes() == before_md
    assert js_path.read_bytes() == before_js
    _scan_forbidden(md_path.read_text(encoding="utf-8"))
