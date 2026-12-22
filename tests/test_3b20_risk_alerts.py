"""阶段 3B-20：持仓偏离与风险预警引擎专项测试（纯内存 + 临时 SQLite）。"""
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
from app.fund_research_workbench.risk_alerts import (  # noqa: E402
    PHASE, RISK_ALERT_NOTE, RiskAlertConfig, evaluate_portfolio_risk_alerts,
    export_risk_alerts, load_portfolio_holdings_ro,
    render_risk_alert_markdown, validate_holdings,
)

SCRIPT = ROOT / "scripts" / "evaluate_portfolio_risk_alerts.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _holdings():
    return [
        {"fund_code": "000001", "fund_name": "基金A", "weight": 0.5},
        {"fund_code": "000051", "fund_name": "基金B", "weight": 0.3},
        {"fund_code": "000198", "fund_name": "基金C", "weight": 0.2},
    ]


def test_config_and_holdings_validation():
    cfg = RiskAlertConfig()
    assert cfg.max_single_fund_weight == pytest.approx(0.4)
    assert cfg.to_dict()["max_stale_days"] == 7
    for kwargs in (
        {"max_single_fund_weight": 0.0}, {"max_single_fund_weight": 1.5},
        {"max_top3_weight": -0.1}, {"max_cash_weight": 1.2},
        {"max_drawdown_warn": 0.0}, {"max_volatility_warn": -1.0},
        {"max_stale_days": -1}, {"max_stale_days": True},
        {"deviation_tolerance": 0.0}, {"deviation_tolerance": 1.2},
        {"max_single_fund_weight": float("nan")},
    ):
        with pytest.raises(WorkbenchDataError):
            RiskAlertConfig(**kwargs)
    normalized, cash = validate_holdings(_holdings())
    assert [x["fund_code"] for x in normalized] == ["000001", "000051", "000198"]
    assert sum(x["weight"] for x in normalized) == pytest.approx(1.0)
    assert cash == pytest.approx(0.0)
    normalized2, cash2 = validate_holdings([
        {"fund_code": "000001", "weight": 0.6}])
    assert cash2 == pytest.approx(0.4)
    # market_value 计算权重
    normalized3, cash3 = validate_holdings([
        {"fund_code": "000001", "market_value": 600.0},
        {"fund_code": "000051", "market_value": 400.0}])
    assert normalized3[0]["weight"] == pytest.approx(0.6)
    assert normalized3[1]["weight"] == pytest.approx(0.4)
    assert cash3 == pytest.approx(0.0)
    for bad in (
        [], "bad", [{"fund_code": "000001"}],
        [{"fund_code": "000001", "weight": 0.5},
         {"fund_code": "000001", "weight": 0.5}],
        [{"fund_code": "000001", "weight": 0.7},
         {"fund_code": "000051", "weight": 0.4}],
        [{"fund_code": "", "weight": 0.5}],
        [{"fund_code": "000001", "weight": -0.1}],
        [{"fund_code": "000001", "weight": 1.1}],
        [{"fund_code": "000001", "weight": float("nan")}],
        [{"fund_code": "000001", "weight": 0.0}],
        [{"fund_code": "000001", "market_value": -1.0}],
        [{"fund_code": "000001", "weight": True}],
        [{"fund_code": "000001", "market_value": True}],
        [{"fund_code": "000001", "weight": 0.5},
         {"fund_code": "000051", "market_value": 100.0}],
    ):
        with pytest.raises(WorkbenchDataError):
            validate_holdings(bad)


def test_evaluate_alerts_concentration_deviation_and_missing_metrics():
    cfg = RiskAlertConfig(max_single_fund_weight=0.4, max_top3_weight=0.9,
                          max_cash_weight=0.5, deviation_tolerance=0.05)
    payload = evaluate_portfolio_risk_alerts(
        _holdings(), config=cfg, as_of_date="2026-12-22",
        target_weights={"000001": 0.4, "000051": 0.4, "000198": 0.2},
        generated_at="2026-12-22T12:00:00+08:00")
    assert payload["phase"] == PHASE
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    assert payload["notice"] == RISK_ALERT_NOTE
    assert payload["as_of_date"] == "2026-12-22"
    assert payload["metrics_available"] is False
    rules = {a["rule_id"] for a in payload["alerts"]}
    assert "single_fund_concentration" in rules
    assert "top3_concentration" in rules
    assert "weight_deviation" in rules
    assert "missing_risk_metrics" in rules
    dev = {d["fund_code"]: d for d in payload["deviations"]}
    assert dev["000001"]["deviation"] == pytest.approx(0.1)
    assert dev["000001"]["within_tolerance"] is False
    assert dev["000051"]["deviation"] == pytest.approx(-0.1)
    assert payload["alert_counts"]["total"] == len(payload["alerts"])
    assert all(a["research_only"] is True and a["is_formal_advice"] is False
               for a in payload["alerts"])
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def test_evaluate_metrics_thresholds_stale_and_cash():
    cfg = RiskAlertConfig(max_single_fund_weight=0.6, max_top3_weight=1.0,
                          max_cash_weight=0.4, max_drawdown_warn=0.2,
                          max_volatility_warn=0.3, max_stale_days=7)
    holdings = [{"fund_code": "000001", "weight": 0.5}]
    metrics = {
        "000001": {"max_drawdown": -0.25, "annualized_volatility": 0.35,
                   "latest_nav_date": "2026-12-01"},
    }
    payload = evaluate_portfolio_risk_alerts(
        holdings, metrics_by_fund=metrics, config=cfg,
        as_of_date="2026-12-22")
    rules = {a["rule_id"] for a in payload["alerts"]}
    assert "drawdown_threshold" in rules
    assert "volatility_threshold" in rules
    assert "stale_nav_data" in rules
    assert "high_cash_weight" in rules
    assert payload["metrics_available"] is True
    assert payload["metrics_coverage"]["covered"] == ["000001"]
    assert payload["metrics_coverage"]["missing"] == []
    stale = [a for a in payload["alerts"] if a["rule_id"] == "stale_nav_data"][0]
    assert stale["details"]["stale_days"] == 21

    # 未持有但目标权重的基金也进入偏离
    p2 = evaluate_portfolio_risk_alerts(
        [{"fund_code": "000001", "weight": 1.0}],
        config=RiskAlertConfig(max_single_fund_weight=1.0, max_top3_weight=1.0),
        target_weights={"000001": 0.5, "000051": 0.5},
        as_of_date="2026-12-22")
    dev = {d["fund_code"]: d for d in p2["deviations"]}
    assert dev["000051"]["actual_weight"] == 0.0
    assert dev["000051"]["deviation"] == pytest.approx(-0.5)
    assert any(a["rule_id"] == "weight_deviation" and a["fund_code"] == "000051"
               for a in p2["alerts"])

    # 全部低于阈值且指标正常 -> 无告警
    p3 = evaluate_portfolio_risk_alerts(
        [{"fund_code": "000001", "weight": 0.3},
         {"fund_code": "000051", "weight": 0.3}],
        metrics_by_fund={
            "000001": {"max_drawdown": -0.05, "annualized_volatility": 0.1,
                       "latest_nav_date": "2026-12-20"},
            "000051": {"max_drawdown": 0.05, "annualized_volatility": 0.1,
                       "latest_nav_date": "2026-12-21"},
        },
        config=RiskAlertConfig(max_single_fund_weight=0.5, max_top3_weight=0.8,
                               max_cash_weight=0.5),
        as_of_date="2026-12-22")
    assert p3["alerts"] == []
    assert p3["alert_counts"]["total"] == 0

    # 空指标 / 部分指标：不得误报 covered，缺键显式 missing 且已有键仍评估
    p_empty = evaluate_portfolio_risk_alerts(
        [{"fund_code": "000001", "weight": 0.5}],
        metrics_by_fund={"000001": {}}, as_of_date="2026-12-22")
    assert p_empty["metrics_available"] is True
    assert p_empty["metrics_coverage"] == {"covered": [], "missing": ["000001"]}
    empty_alerts = [a for a in p_empty["alerts"]
                    if a["rule_id"] == "missing_risk_metrics"]
    assert len(empty_alerts) == 1
    assert empty_alerts[0]["details"]["missing_keys"] == [
        "annualized_volatility", "latest_nav_date", "max_drawdown"]

    p_partial = evaluate_portfolio_risk_alerts(
        [{"fund_code": "000001", "weight": 0.5}],
        metrics_by_fund={"000001": {
            "max_drawdown": -0.25, "latest_nav_date": "2026-12-01"}},
        config=RiskAlertConfig(max_single_fund_weight=0.6, max_top3_weight=1.0,
                               max_stale_days=7, max_drawdown_warn=0.2),
        as_of_date="2026-12-22")
    assert p_partial["metrics_coverage"] == {"covered": [], "missing": ["000001"]}
    rules_partial = {a["rule_id"] for a in p_partial["alerts"]}
    assert {"missing_risk_metrics", "drawdown_threshold", "stale_nav_data"} <= rules_partial
    miss = [a for a in p_partial["alerts"]
            if a["rule_id"] == "missing_risk_metrics"][0]
    assert miss["details"]["missing_keys"] == ["annualized_volatility"]


def test_evaluate_invalid_inputs_fail_closed():
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(_holdings(), as_of_date="bad-date")
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), metrics_by_fund={"000001": {"max_drawdown": float("nan")}})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), metrics_by_fund={"000001": {"annualized_volatility": -0.1}})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), metrics_by_fund={"000001": {"latest_nav_date": "bad"}})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), metrics_by_fund={"000001": "bad-metrics"})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), metrics_by_fund={"000001": {"unknown_key": 1}})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), target_weights={"000001": 1.2})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(
            _holdings(), target_weights={"000001": 0.7, "000051": 0.7})
    with pytest.raises(WorkbenchDataError):
        evaluate_portfolio_risk_alerts(_holdings(), config="bad")


def test_load_portfolio_holdings_ro(tmp_path):
    db = tmp_path / "pf.db"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE portfolio (portfolio_id INTEGER PRIMARY KEY, portfolio_name TEXT);
        CREATE TABLE portfolio_holding (
            holding_id INTEGER PRIMARY KEY, portfolio_id INTEGER,
            fund_code TEXT, fund_name TEXT, market_value REAL, recorded_at TEXT);
    """)
    conn.execute("INSERT INTO portfolio VALUES (1, '测试组合')")
    conn.executemany(
        "INSERT INTO portfolio_holding VALUES (?,?,?,?,?,?)",
        [(1, 1, "000001", "基金A", 600.0, "2026-12-22"),
         (2, 1, "000051", "基金B", 400.0, "2026-12-22")])
    conn.commit()
    conn.close()
    before = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    holdings = load_portfolio_holdings_ro(db, 1)
    assert [h["fund_code"] for h in holdings] == ["000001", "000051"]
    assert holdings[0]["weight"] == pytest.approx(0.6)
    assert holdings[1]["weight"] == pytest.approx(0.4)
    after = hashlib.sha256(Path(db).read_bytes()).hexdigest()
    assert after == before
    with pytest.raises(WorkbenchDataError):
        load_portfolio_holdings_ro(db, 999)
    with pytest.raises(WorkbenchDataError):
        load_portfolio_holdings_ro(tmp_path / "missing.db", 1)


def test_render_and_export_risk_alerts(tmp_path):
    payload = evaluate_portfolio_risk_alerts(
        _holdings(), as_of_date="2026-12-22",
        generated_at="2026-12-22T12:00:00+08:00")
    md = render_risk_alert_markdown(payload)
    assert "# 持仓偏离与风险预警（研究沙盒）" in md
    assert RISK_ALERT_NOTE in md
    assert "research_only: True" in md and "is_formal_advice: False" in md
    assert "single_fund_concentration" in md
    assert "000001" in md
    for word in FORBIDDEN:
        assert word not in md, word
    bad = dict(payload, research_only=False)
    with pytest.raises(WorkbenchDataError):
        render_risk_alert_markdown(bad)
    with pytest.raises(WorkbenchDataError):
        render_risk_alert_markdown("not-payload")
    out = tmp_path / "alerts_out"
    paths = export_risk_alerts(payload, out, prefix="pf_alerts")
    assert set(paths) == {"markdown", "json"}
    assert paths["markdown"].name == "pf_alerts.md"
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["phase"] == PHASE
    with pytest.raises(FileExistsError):
        export_risk_alerts(payload, out, prefix="pf_alerts")
    with pytest.raises(WorkbenchDataError):
        export_risk_alerts(payload, out, prefix="../evil")
    with pytest.raises(WorkbenchDataError):
        export_risk_alerts(payload, "   ")


def test_cli_script_with_temp_inputs(tmp_path):
    py_compile.compile(str(SCRIPT), doraise=True)
    spec = importlib.util.spec_from_file_location("risk_alert_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    holdings_file = tmp_path / "holdings.json"
    holdings_file.write_text(json.dumps(_holdings()), encoding="utf-8")
    metrics_file = tmp_path / "metrics.json"
    metrics_file.write_text(json.dumps({
        "000001": {"max_drawdown": -0.1, "annualized_volatility": 0.1,
                   "latest_nav_date": "2026-12-22"}}), encoding="utf-8")
    out = tmp_path / "cli_out"
    code = module.main([
        "--holdings-json", str(holdings_file),
        "--metrics-json", str(metrics_file),
        "--as-of-date", "2026-12-22", "--out-dir", str(out),
        "--prefix", "cli_alerts",
    ])
    assert code == 0
    assert (out / "cli_alerts.md").is_file() and (out / "cli_alerts.json").is_file()
    bad = module.main([
        "--holdings-json", str(tmp_path / "missing.json"),
        "--as-of-date", "2026-12-22", "--out-dir", str(tmp_path / "bad_out"),
    ])
    assert bad == 1
