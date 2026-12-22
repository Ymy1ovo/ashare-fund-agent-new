"""阶段 3B-18：每日基金研究日报生成专项测试（临时 SQLite + 临时前瞻目录）。"""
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
from app.fund_research_workbench.daily_report import (  # noqa: E402
    DAILY_REPORT_NOTE, build_daily_research_report, export_daily_report,
    load_data_summary, load_forward_summary, render_daily_report_markdown,
)

PAGE9 = ROOT / "dashboard" / "pages" / "9_每日研究日报.py"
SCRIPT = ROOT / "scripts" / "generate_daily_research_report.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _create_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_master (
            fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT, fund_name TEXT);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER,
            share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER, nav_date TEXT, nav_kind TEXT,
            unit_nav REAL, acc_nav REAL, nav_status TEXT);
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            fee_type TEXT, rate REAL);
        CREATE TABLE fund_dividends (
            dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            ex_date TEXT, cash_per_share REAL);
        CREATE TABLE fund_data_quality (
            quality_id INTEGER PRIMARY KEY, table_name TEXT, record_key TEXT,
            check_name TEXT, status TEXT, detail TEXT, severity TEXT,
            checked_at TEXT);
    """)
    conn.executemany("INSERT INTO fund_master VALUES (?,?,?)",
                     [(1, "000001", "测试基金A"), (2, "000051", "测试基金B")])
    conn.executemany("INSERT INTO fund_share_classes VALUES (?,?,?,?)",
                     [(501, 1, "000001", "测试基金A"), (502, 2, "000051", "测试基金B")])
    conn.executemany(
        "INSERT INTO fund_nav_daily VALUES (?,?,?,?,?,?)",
        [(501, "2026-12-18", "net_value", 2.0, 2.0, "normal"),
         (501, "2026-12-21", "net_value", 2.1, 2.1, "normal"),
         (501, "2026-12-22", "net_value", 2.2, 2.2, "normal"),
         (502, "2026-12-22", "net_value", 3.0, 3.0, "normal")])
    conn.executemany(
        "INSERT INTO fund_fee_rules VALUES (?,?,?,?)",
        [(1, 501, "purchase", 0.015), (2, 501, "management", 0.015),
         (3, 502, "custody", 0.0025)])
    conn.execute(
        "INSERT INTO fund_dividends VALUES (1, 501, '2026-12-10', 0.05)")
    conn.executemany(
        "INSERT INTO fund_data_quality VALUES (?,?,?,?,?,?,?,?)",
        [(1, "fund_nav_daily", "501|2026-12-21", "nav_positive", "ok", "", "low", "2026-12-21"),
         (2, "fund_fee_rules", "502|purchase", "fee_missing", "warning", "missing", "mid", "2026-12-22")])
    conn.commit()
    conn.close()
    return path


def _create_forward(root: Path, *, malformed: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    observations = {
        "000001|2026-12-18|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-18",
            "nav_type": "net_value", "observation_class": "HISTORICAL_BASELINE",
            "forward_observation_eligible": False,
            "first_observed_at_utc": "2026-12-20T11:00:00+00:00",
        },
        "000001|2026-12-21|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-21",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-21T11:00:00+00:00",
        },
        "000051|2026-12-21|net_value": {
            "fund_code": "000051", "nav_date": "2026-12-21",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-22T01:00:00+00:00",
        },
        "000001|2026-12-23|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-23",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-22T02:00:00+00:00",
        },
    }
    if malformed:
        observations["bad"] = {"fund_code": "000001", "nav_date": "bad-date"}
    reg = {"schema_version": 1, "observations": observations}
    (root / "registry.json").write_text(
        json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    resp = root / "responses" / "2026-12-22" / "000051"
    resp.mkdir(parents=True, exist_ok=True)
    (resp / "a.meta.json").write_text("{}", encoding="utf-8")
    (resp / "a.bin").write_bytes(b"abc")
    return root


@pytest.fixture()
def daily_env(tmp_path):
    db = _create_db(tmp_path / "daily.db")
    fwd = _create_forward(tmp_path / "forward")
    return {"db": db, "forward": fwd, "tmp": tmp_path}


# ================================================================ 1. 数据摘要
def test_load_data_summary_counts_and_readonly(daily_env):
    before = hashlib.sha256(Path(daily_env["db"]).read_bytes()).hexdigest()
    summary = load_data_summary(daily_env["db"], report_date="2026-12-22")
    assert summary["fund_master_count"] == 2
    assert summary["share_class_count"] == 2
    assert summary["nav_rows_count"] == 4
    assert summary["latest_nav_date"] == "2026-12-22"
    assert summary["nav_rows_on_report_date"] == 2
    assert summary["share_classes_with_nav_on_latest_date"] == 2
    assert summary["fee_rule_total"] == 3
    assert summary["fee_rule_counts"] == {
        "purchase": 1, "management": 1, "custody": 1}
    assert summary["dividend_count"] == 1
    assert summary["latest_dividend_ex_date"] == "2026-12-10"
    assert summary["quality_available"] is True
    assert summary["quality_status_counts"] == {"ok": 1, "warning": 1}
    assert summary["quality_non_ok_count"] == 1
    after = hashlib.sha256(Path(daily_env["db"]).read_bytes()).hexdigest()
    assert after == before


def test_load_data_summary_fail_closed(tmp_path):
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    with pytest.raises(WorkbenchDataError):
        load_data_summary(empty, report_date="2026-12-22")
    with pytest.raises(WorkbenchDataError):
        load_data_summary(tmp_path / "missing.db", report_date="2026-12-22")
    db = _create_db(tmp_path / "db.db")
    with pytest.raises(WorkbenchDataError):
        load_data_summary(db, report_date="bad-date")
    # 可选 fund_data_quality 表缺失时 available=False，不伪造 0
    conn = sqlite3.connect(db)
    conn.execute("DROP TABLE fund_data_quality")
    conn.commit()
    conn.close()
    summary = load_data_summary(db, report_date="2026-12-22")
    assert summary["quality_available"] is False
    assert summary["quality_status_counts"] is None
    assert summary["quality_non_ok_count"] is None


# ================================================================ 2. 前瞻摘要
def test_load_forward_summary_counts_lag_and_new(daily_env):
    summary = load_forward_summary(daily_env["forward"], report_date="2026-12-22")
    assert summary["available"] is True
    assert summary["schema_version"] == 1
    assert summary["total_observations"] == 4
    assert summary["observation_classes"] == {"HISTORICAL_BASELINE": 1, "FORWARD": 3}
    assert summary["forward_observations"] == 3
    assert summary["forward_eligible_observations"] == 3
    assert summary["forward_funds"] == ["000001", "000051"]
    # 截至报告日：最新前瞻净值 2026-12-21，滞后 1 天；12-23 属未来观察
    assert summary["latest_observation_nav_date"] == "2026-12-21"
    assert summary["latest_forward_nav_date"] == "2026-12-21"
    assert summary["lag_days"] == 1
    assert summary["future_nav_observations"] == 1
    assert summary["new_observations_on_report_date"] == 2
    assert summary["new_forward_on_report_date"] == 2
    assert [x["fund_code"] for x in summary["new_observations"]] == ["000001", "000051"]
    assert summary["response_files"] == 2
    assert summary["response_dates"] == ["2026-12-22"]


def test_load_forward_summary_fail_closed(tmp_path):
    with pytest.raises(WorkbenchDataError):
        load_forward_summary(tmp_path / "missing", report_date="2026-12-22")
    bad = _create_forward(tmp_path / "bad_fwd", malformed=True)
    with pytest.raises(WorkbenchDataError):
        load_forward_summary(bad, report_date="2026-12-22")
    root = tmp_path / "empty_fwd"
    root.mkdir()
    (root / "registry.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        load_forward_summary(root, report_date="2026-12-22")
    good = _create_forward(tmp_path / "good_fwd")
    with pytest.raises(WorkbenchDataError):
        load_forward_summary(good, report_date="bad")


# ================================================================ 3. 日报构建与渲染
def test_build_report_payload_markdown_and_validation(daily_env):
    payload = build_daily_research_report(
        daily_env["db"], report_date="2026-12-22",
        forward_root=daily_env["forward"],
        generated_at="2026-12-22T23:30:00+08:00")
    assert payload["phase"] == "3B-18"
    assert payload["report_date"] == "2026-12-22"
    assert payload["research_only"] is True and payload["is_formal_advice"] is False
    assert payload["notice"] == DAILY_REPORT_NOTE
    assert payload["gates"]["ready_for_backtest"] is False
    assert payload["gates"]["ready_for_formal_ranking"] is False
    assert payload["gates"]["benchmark_fully_reproducible"] is False
    assert payload["data_summary"]["nav_rows_count"] == 4
    assert payload["forward_summary"]["new_forward_on_report_date"] == 2
    assert payload["key_notes"]
    md = render_daily_report_markdown(payload)
    assert "# 场外基金每日研究日报（2026-12-22）" in md
    assert DAILY_REPORT_NOTE in md
    assert "research_only: True" in md and "is_formal_advice: False" in md
    assert "ready_for_backtest" in md and "关闭 (False)" in md
    assert "2026-12-22T23:30:00+08:00" in md
    assert "| 净值条数 | 4 |" in md
    assert "| 前瞻观察数 | 3 |" in md
    assert "| 报告日新增观察 | 2 |" in md
    assert "| 滞后天数 | 1 |" in md
    assert "000051" in md
    for word in FORBIDDEN:
        assert word not in md, word
    json.dumps(payload, ensure_ascii=False, allow_nan=False)

    # 前瞻目录缺失：默认不伪造 0，标记 unavailable；require_forward=True 抛错
    payload2 = build_daily_research_report(
        daily_env["db"], report_date="2026-12-22",
        forward_root=daily_env["tmp"] / "no_forward",
        require_forward=False)
    assert payload2["forward_summary"]["available"] is False
    assert payload2["forward_summary"]["reason"]
    md2 = render_daily_report_markdown(payload2)
    assert "前瞻观察不可用" in md2
    with pytest.raises(WorkbenchDataError):
        build_daily_research_report(
            daily_env["db"], report_date="2026-12-22",
            forward_root=daily_env["tmp"] / "no_forward",
            require_forward=True)
    with pytest.raises(WorkbenchDataError):
        build_daily_research_report(daily_env["db"], report_date="bad-date")


def test_render_daily_report_rejects_bad_payload(daily_env):
    payload = build_daily_research_report(
        daily_env["db"], report_date="2026-12-22",
        forward_root=daily_env["forward"])
    bad = dict(payload, research_only=False)
    with pytest.raises(WorkbenchDataError):
        render_daily_report_markdown(bad)
    bad2 = dict(payload, gates={"ready_for_backtest": False})
    with pytest.raises(WorkbenchDataError):
        render_daily_report_markdown(bad2)
    with pytest.raises(WorkbenchDataError):
        render_daily_report_markdown("not-payload")


# ================================================================ 4. 导出与脚本/页面
def test_export_daily_report_and_refuse_overwrite(daily_env):
    payload = build_daily_research_report(
        daily_env["db"], report_date="2026-12-22",
        forward_root=daily_env["forward"],
        generated_at="2026-12-22T23:30:00+08:00")
    out = daily_env["tmp"] / "out"
    paths = export_daily_report(payload, out)
    assert set(paths) == {"markdown", "json"}
    assert paths["markdown"].name == "daily_research_report_2026-12-22.md"
    assert paths["json"].name == "daily_research_report_2026-12-22.json"
    assert paths["markdown"].read_text(encoding="utf-8") == render_daily_report_markdown(payload)
    loaded = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert loaded["report_date"] == "2026-12-22"
    assert loaded["research_only"] is True
    with pytest.raises(FileExistsError):
        export_daily_report(payload, out)
    with pytest.raises(WorkbenchDataError):
        export_daily_report(payload, out, prefix="../evil")
    with pytest.raises(WorkbenchDataError):
        export_daily_report(payload, "   ")
    file_out = daily_env["tmp"] / "not_dir"
    file_out.write_text("x", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        export_daily_report(payload, file_out)


def test_script_main_with_temp_args(daily_env):
    py_compile.compile(str(SCRIPT), doraise=True)
    spec = importlib.util.spec_from_file_location("daily_report_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    out = daily_env["tmp"] / "script_out"
    code = module.main([
        "--date", "2026-12-22", "--db", str(daily_env["db"]),
        "--forward-root", str(daily_env["forward"]), "--out-dir", str(out),
    ])
    assert code == 0
    assert (out / "daily_research_report_2026-12-22.md").is_file()
    assert (out / "daily_research_report_2026-12-22.json").is_file()
    bad_code = module.main([
        "--date", "2026-12-22", "--db", str(daily_env["tmp"] / "missing.db"),
        "--forward-root", str(daily_env["forward"]),
        "--out-dir", str(daily_env["tmp"] / "bad_out"),
    ])
    assert bad_code == 1


def test_page9_static_and_apptest_render():
    py_compile.compile(str(PAGE9), doraise=True)
    text = PAGE9.read_text(encoding="utf-8")
    for needed in ("每日研究日报", "研究沙盒", "不构成", "research_only",
                   "is_formal_advice", "build_daily_research_report",
                   "render_daily_report_markdown", "report_gate_dict"):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE9), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    assert "每日研究日报" in texts and "研究沙盒" in texts
    assert not at.error, [str(e.value) for e in at.error]
