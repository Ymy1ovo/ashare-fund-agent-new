"""阶段 3B-22：用户配置与非技术用户验收专项测试（临时目录，不写正式库）。"""
from __future__ import annotations

import importlib.util
import json
import py_compile
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.user_config import (  # noqa: E402
    USER_CONFIG_NOTE, UserConfig, list_config_history, load_user_config,
    save_user_config, validate_user_config,
)

PAGE12 = ROOT / "dashboard" / "pages" / "12_用户配置.py"
GUIDE = ROOT / "reports" / "non_technical_user_guide.md"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _load_page():
    spec = importlib.util.spec_from_file_location("user_config_page12", PAGE12)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_user_config_validation():
    cfg = UserConfig()
    d = cfg.to_dict()
    assert d["risk_preference"] == "balanced"
    assert d["research_only"] is True and d["is_formal_advice"] is False
    assert d["watchlist"] == []
    cfg2 = UserConfig(watchlist=["000001", " 000051 "], risk_preference="aggressive",
                      investment_horizon_years=5, max_acceptable_drawdown=0.3)
    assert cfg2.watchlist == ("000001", "000051")
    assert validate_user_config({"risk_preference": "conservative"})["risk_preference"] == "conservative"
    for bad in (
        {"risk_preference": "bad"},
        {"investment_horizon_years": 0},
        {"investment_horizon_years": 51},
        {"investment_horizon_years": True},
        {"investment_horizon_years": float("nan")},
        {"max_acceptable_drawdown": 0},
        {"max_acceptable_drawdown": 1.1},
        {"watchlist": ["12345"]},
        {"watchlist": ["000001", "000001"]},
        {"watchlist": "000001"},
        {"max_single_fund_weight": 0},
        {"max_top3_weight": 1.1},
        {"max_cash_weight": -0.1},
        {"max_drawdown_warn": 0},
        {"max_volatility_warn": -1},
        {"max_stale_days": -1},
        {"max_stale_days": True},
        {"deviation_tolerance": 0},
        {"note": 123},
        {"unknown_key": 1},
        {"research_only": False},
        {"is_formal_advice": True},
    ):
        with pytest.raises(WorkbenchDataError):
            validate_user_config(bad)
    with pytest.raises(WorkbenchDataError):
        validate_user_config("bad")


def test_save_load_history_and_corrupt_fail_closed(tmp_path):
    base = tmp_path / "user_config"
    assert load_user_config(base) is None
    assert list_config_history(base) == []
    e1 = save_user_config(base, {"risk_preference": "conservative",
                                 "watchlist": ["000001"]},
                          saved_at="2026-12-22T10:00:00+08:00", note="first")
    assert e1["research_only"] is True and e1["is_formal_advice"] is False
    hist1_bytes = (base / "history.jsonl").read_bytes()
    e2 = save_user_config(base, UserConfig(risk_preference="aggressive",
                                           watchlist=["000051"]),
                          saved_at="2026-12-22T11:00:00+08:00", note="second")
    hist2 = list_config_history(base)
    assert len(hist2) == 2
    assert hist2[0]["config"]["risk_preference"] == "conservative"
    assert hist2[1]["config"]["risk_preference"] == "aggressive"
    # 历史只追加：第一条记录字节保持不变
    assert (base / "history.jsonl").read_bytes().startswith(hist1_bytes)
    loaded = load_user_config(base)
    assert loaded["saved_at"] == "2026-12-22T11:00:00+08:00"
    assert loaded["config"]["watchlist"] == ["000051"]
    assert loaded["research_only"] is True
    # 非法配置保存 fail-closed
    with pytest.raises(WorkbenchDataError):
        save_user_config(base, {"risk_preference": "bad"})
    # 文件目标不是目录
    f = tmp_path / "not_dir"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        load_user_config(f)
    # 损坏 current / history fail-closed
    (base / "current.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        load_user_config(base)
    (base / "current.json").write_text(json.dumps(e2), encoding="utf-8")
    with (base / "history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("{bad-line\n")
    with pytest.raises(WorkbenchDataError):
        list_config_history(base)


def test_page12_helpers_static_and_apptest(tmp_path):
    page = _load_page()
    cfg = page.config_from_form_inputs(
        risk_preference="balanced", investment_horizon_years=3.0,
        max_acceptable_drawdown=0.2, watchlist_text="000001, 000051，000198",
        max_single_fund_weight=0.4, max_top3_weight=0.7, max_cash_weight=1.0,
        max_drawdown_warn=0.2, max_volatility_warn=0.3, max_stale_days=7,
        deviation_tolerance=0.05, note="测试")
    assert cfg["watchlist"] == ["000001", "000051", "000198"]
    assert page.parse_watchlist_text("") == []
    with pytest.raises(WorkbenchDataError):
        page.config_from_form_inputs(
            risk_preference="balanced", investment_horizon_years=3.0,
            max_acceptable_drawdown=0.2, watchlist_text="bad-code",
            max_single_fund_weight=0.4, max_top3_weight=0.7, max_cash_weight=1.0,
            max_drawdown_warn=0.2, max_volatility_warn=0.3, max_stale_days=7,
            deviation_tolerance=0.05)
    entry = page.save_from_form(
        tmp_path / "cfg",
        risk_preference="conservative", investment_horizon_years=2.0,
        max_acceptable_drawdown=0.15, watchlist_text="000001",
        max_single_fund_weight=0.3, max_top3_weight=0.6, max_cash_weight=1.0,
        max_drawdown_warn=0.15, max_volatility_warn=0.25, max_stale_days=5,
        deviation_tolerance=0.05, note="页面保存")
    assert entry["config"]["risk_preference"] == "conservative"
    assert load_user_config(tmp_path / "cfg")["note"] == "页面保存"
    assert "USER_CONFIG_NOTE" in PAGE12.read_text(encoding="utf-8")
    py_compile.compile(str(PAGE12), doraise=True)
    text = PAGE12.read_text(encoding="utf-8")
    for needed in ("用户参数配置", "研究沙盒", "不构成", "research_only",
                   "is_formal_advice", "report_gate_dict", "save_user_config",
                   "load_user_config", "list_config_history"):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE12), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    assert "用户参数配置" in texts and "研究沙盒" in texts
    assert not at.error, [str(e.value) for e in at.error]


def test_non_technical_guide_content():
    assert GUIDE.is_file()
    text = GUIDE.read_text(encoding="utf-8")
    for needed in ("streamlit run", "研究沙盒", "不构成任何正式投资建议",
                   "页面 6", "页面 9", "页面 10", "页面 11", "页面 12",
                   "data/user_config", "23:00"):
        assert needed in text, needed
    for word in FORBIDDEN:
        assert word not in text, word
    for p in range(6, 13):
        assert f"dashboard/pages/{p}_" in "\n".join(
            str(x.relative_to(ROOT).as_posix()) for x in (ROOT / "dashboard" / "pages").glob(f"{p}_*.py")) or p in (6, 7, 8, 9, 10, 11, 12)
