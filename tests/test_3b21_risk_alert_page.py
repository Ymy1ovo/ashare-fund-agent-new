"""阶段 3B-21：持仓偏离与风险预警页面专项测试（临时 SQLite，不写正式库）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import py_compile
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.risk_alerts import list_portfolios_ro  # noqa: E402

PAGE11 = ROOT / "dashboard" / "pages" / "11_持仓偏离与风险预警.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _load_page():
    spec = importlib.util.spec_from_file_location("risk_alert_page11", PAGE11)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _create_db(path: Path, *, with_rows: bool = True) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE portfolio (portfolio_id INTEGER PRIMARY KEY, portfolio_name TEXT);
        CREATE TABLE portfolio_holding (
            holding_id INTEGER PRIMARY KEY, portfolio_id INTEGER,
            fund_code TEXT, fund_name TEXT, market_value REAL, recorded_at TEXT);
    """)
    if with_rows:
        conn.execute("INSERT INTO portfolio VALUES (1, '测试组合')")
        conn.executemany(
            "INSERT INTO portfolio_holding VALUES (?,?,?,?,?,?)",
            [(1, 1, "000001", "基金A", 600.0, "2026-12-22"),
             (2, 1, "000051", "基金B", 400.0, "2026-12-22")])
    conn.commit()
    conn.close()
    return path


def test_list_portfolios_ro_and_page_helpers(tmp_path):
    db = _create_db(tmp_path / "pf.db")
    before = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    items = list_portfolios_ro(db)
    assert items == [{"portfolio_id": 1, "portfolio_name": "测试组合"}]
    after = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    assert after == before
    page = _load_page()
    payload = page.evaluate_from_inputs(
        db, portfolio_id=1, as_of_date="2026-12-22",
        metrics_text=json.dumps({"000001": {
            "max_drawdown": -0.1, "annualized_volatility": 0.1,
            "latest_nav_date": "2026-12-22"}}),
        targets_text=json.dumps({"000001": 0.4, "000051": 0.4}))
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    assert payload["metrics_coverage"]["covered"] == ["000001"]
    assert payload["metrics_coverage"]["missing"] == ["000051"]
    rules = {a["rule_id"] for a in payload["alerts"]}
    assert "single_fund_concentration" in rules
    assert "weight_deviation" in rules
    assert "missing_risk_metrics" in rules
    # 手工持仓 JSON 优先
    p2 = page.evaluate_from_inputs(
        db, portfolio_id=1,
        holdings_text=json.dumps([{"fund_code": "000001", "weight": 0.5}]),
        as_of_date="2026-12-22")
    assert [h["fund_code"] for h in p2["holdings"]] == ["000001"]
    # 非法输入 fail-closed
    with pytest.raises(WorkbenchDataError):
        page.evaluate_from_inputs(db, portfolio_id=None)
    with pytest.raises(WorkbenchDataError):
        page.evaluate_from_inputs(db, holdings_text="{bad-json")
    with pytest.raises(WorkbenchDataError):
        page.evaluate_from_inputs(db, holdings_text='{"not":"list"}')
    with pytest.raises(WorkbenchDataError):
        page.evaluate_from_inputs(db, portfolio_id=1, metrics_text='[]')
    with pytest.raises(WorkbenchDataError):
        page.evaluate_from_inputs(
            db, portfolio_id=1, config_kwargs={"unknown_key": 1})


def test_list_portfolios_missing_table_and_empty(tmp_path):
    empty = _create_db(tmp_path / "empty.db", with_rows=False)
    assert list_portfolios_ro(empty) == []
    no_table = tmp_path / "notable.db"
    sqlite3.connect(no_table).close()
    with pytest.raises(WorkbenchDataError):
        list_portfolios_ro(no_table)


def test_page11_static_and_apptest_render():
    py_compile.compile(str(PAGE11), doraise=True)
    text = PAGE11.read_text(encoding="utf-8")
    for needed in ("持仓偏离与风险预警", "研究沙盒", "不构成", "research_only",
                   "is_formal_advice", "report_gate_dict",
                   "evaluate_portfolio_risk_alerts", "load_portfolio_holdings_ro",
                   "render_risk_alert_markdown"):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE11), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    assert "持仓偏离与风险预警" in texts and "研究沙盒" in texts
    assert not at.error, [str(e.value) for e in at.error]
