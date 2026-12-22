"""阶段 3B-19：每日研究日报历史归档、列表与对比专项测试（全部 tmp_path）。"""
from __future__ import annotations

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

from app.fund_research_workbench.daily_report import (  # noqa: E402
    build_daily_research_report, export_daily_report,
)
from app.fund_research_workbench.daily_report_history import (  # noqa: E402
    PHASE, archive_daily_report, compare_daily_reports, list_daily_reports,
    load_daily_report,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402

PAGE10 = ROOT / "dashboard" / "pages" / "10_历史研究日报.py"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def _create_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT, fund_name TEXT);
        CREATE TABLE fund_share_classes (share_class_id INTEGER PRIMARY KEY, fund_id INTEGER, share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_nav_daily (share_class_id INTEGER, nav_date TEXT, nav_kind TEXT, unit_nav REAL, acc_nav REAL, nav_status TEXT);
        CREATE TABLE fund_fee_rules (fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER, fee_type TEXT, rate REAL);
        CREATE TABLE fund_dividends (dividend_id INTEGER PRIMARY KEY, share_class_id INTEGER, ex_date TEXT, cash_per_share REAL);
        CREATE TABLE fund_data_quality (quality_id INTEGER PRIMARY KEY, table_name TEXT, record_key TEXT, check_name TEXT, status TEXT, detail TEXT, severity TEXT, checked_at TEXT);
    """)
    conn.execute("INSERT INTO fund_master VALUES (1, '000001', '测试基金A')")
    conn.execute("INSERT INTO fund_share_classes VALUES (501, 1, '000001', '测试基金A')")
    conn.executemany(
        "INSERT INTO fund_nav_daily VALUES (?,?,?,?,?,?)",
        [(501, "2026-12-21", "net_value", 2.0, 2.0, "normal"),
         (501, "2026-12-22", "net_value", 2.1, 2.1, "normal")])
    conn.execute("INSERT INTO fund_fee_rules VALUES (1, 501, 'purchase', 0.015)")
    conn.execute("INSERT INTO fund_dividends VALUES (1, 501, '2026-12-10', 0.05)")
    conn.execute("INSERT INTO fund_data_quality VALUES (1, 'fund_nav_daily', '501', 'nav', 'ok', '', 'low', '2026-12-22')")
    conn.commit()
    conn.close()
    return path


def _create_forward(root: Path, *, date: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    obs = {
        "000001|2026-12-21|net_value": {
            "fund_code": "000001", "nav_date": "2026-12-21",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-21T11:00:00+00:00",
        },
    }
    if date == "2026-12-22":
        obs["000001|2026-12-22|net_value"] = {
            "fund_code": "000001", "nav_date": "2026-12-22",
            "nav_type": "net_value", "observation_class": "FORWARD",
            "forward_observation_eligible": True,
            "first_observed_at_utc": "2026-12-22T11:00:00+00:00",
        }
    (root / "registry.json").write_text(
        json.dumps({"schema_version": 1, "observations": obs}), encoding="utf-8")
    return root


@pytest.fixture()
def history_env(tmp_path):
    db = _create_db(tmp_path / "db.db")
    fwd21 = _create_forward(tmp_path / "fwd21", date="2026-12-21")
    fwd22 = _create_forward(tmp_path / "fwd22", date="2026-12-22")
    p21 = build_daily_research_report(
        db, report_date="2026-12-21", forward_root=fwd21,
        generated_at="2026-12-21T23:30:00+08:00")
    p22 = build_daily_research_report(
        db, report_date="2026-12-22", forward_root=fwd22,
        generated_at="2026-12-22T23:30:00+08:00")
    hist = tmp_path / "history"
    archive_daily_report(p21, hist)
    archive_daily_report(p22, hist)
    return {"db": db, "history": hist, "p21": p21, "p22": p22, "tmp": tmp_path}


def test_archive_refuses_overwrite(history_env):
    assert PHASE == "3B-19"
    hist = history_env["history"]
    before = {p.name: p.read_bytes() for p in hist.iterdir()}
    with pytest.raises(FileExistsError):
        archive_daily_report(history_env["p22"], hist)
    after = {p.name: p.read_bytes() for p in hist.iterdir()}
    assert after == before
    # 直接复用 export 也拒绝覆盖
    with pytest.raises(FileExistsError):
        export_daily_report(history_env["p22"], hist)


def test_list_daily_reports_sorted_fields_and_missing(history_env):
    hist = history_env["history"]
    entries = list_daily_reports(hist)
    assert [e["report_date"] for e in entries] == ["2026-12-22", "2026-12-21"]
    e22, e21 = entries
    assert e22["valid"] is True and e21["valid"] is True
    assert e22["has_markdown"] is True and e22["json_path"].is_file()
    assert e22["research_only"] is True and e22["is_formal_advice"] is False
    assert e22["data_summary"]["nav_rows_count"] == 2
    assert e22["data_summary"]["nav_rows_on_report_date"] == 1
    assert e22["forward_summary"]["forward_observations"] == 2
    assert e22["forward_summary"]["new_observations_on_report_date"] == 1
    assert e22["forward_summary"]["lag_days"] == 0
    assert e21["forward_summary"]["forward_observations"] == 1
    assert e21["forward_summary"]["lag_days"] == 0
    # 目录不存在：默认 fail-closed；allow_missing=True 返回空列表
    missing = history_env["tmp"] / "no_history"
    with pytest.raises(WorkbenchDataError):
        list_daily_reports(missing)
    assert list_daily_reports(missing, allow_missing=True) == []
    # 非目录 fail-closed
    f = history_env["tmp"] / "not_dir"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        list_daily_reports(f)


def test_list_daily_reports_marks_invalid_and_rejects_bad_names(history_env):
    hist = history_env["history"]
    bad_json = hist / "daily_research_report_2026-12-20.json"
    bad_json.write_text("{bad-json", encoding="utf-8")
    entries = list_daily_reports(hist)
    by_date = {e["report_date"]: e for e in entries}
    assert by_date["2026-12-20"]["valid"] is False
    assert by_date["2026-12-20"]["error"]
    bad_json.unlink()
    # 非法前缀文件名 fail-closed
    weird = hist / "daily_research_report_bad-name.json"
    weird.write_text("{}", encoding="utf-8")
    with pytest.raises(WorkbenchDataError):
        list_daily_reports(hist)
    weird.unlink()
    # 只有 md 缺 json：标记 invalid 而非伪造
    md_only = hist / "daily_research_report_2026-12-19.md"
    md_only.write_text("# x", encoding="utf-8")
    entries = list_daily_reports(hist)
    by_date = {e["report_date"]: e for e in entries}
    assert by_date["2026-12-19"]["valid"] is False
    assert "JSON" in by_date["2026-12-19"]["error"]


def test_load_and_compare_daily_reports(history_env):
    hist = history_env["history"]
    payload = load_daily_report(hist, "2026-12-22")
    assert payload["report_date"] == "2026-12-22"
    assert payload["research_only"] is True
    with pytest.raises(WorkbenchDataError):
        load_daily_report(hist, "2026-12-19")
    with pytest.raises(WorkbenchDataError):
        load_daily_report(hist, "bad-date")
    cmp = compare_daily_reports(hist, "2026-12-21", "2026-12-22")
    assert cmp["date_a"] == "2026-12-21" and cmp["date_b"] == "2026-12-22"
    assert cmp["research_only"] is True and cmp["is_formal_advice"] is False
    dc = cmp["data_changes"]
    assert dc["nav_rows_count"]["a"] == 2 and dc["nav_rows_count"]["b"] == 2
    assert dc["nav_rows_count"]["delta"] == 0
    assert dc["nav_rows_on_report_date"]["delta"] == 0  # 两个报告日各有 1 条
    assert dc["latest_nav_date"] == {"a": "2026-12-22", "b": "2026-12-22"}
    fc = cmp["forward_changes"]
    assert fc["forward_observations"] == {"a": 1, "b": 2, "delta": 1}
    assert fc["new_observations_on_report_date"] == {"a": 1, "b": 1, "delta": 0}
    assert fc["latest_forward_nav_date"] == {"a": "2026-12-21", "b": "2026-12-22"}
    assert fc["response_files"] == {"a": 0, "b": 0, "delta": 0}
    with pytest.raises(WorkbenchDataError):
        compare_daily_reports(hist, "2026-12-22", "2026-12-22")
    with pytest.raises(WorkbenchDataError):
        compare_daily_reports(hist, "2026-12-21", "bad-date")
    with pytest.raises(WorkbenchDataError):
        compare_daily_reports(hist, "2026-12-21", "2026-12-19")


def test_page10_static_and_apptest_render():
    py_compile.compile(str(PAGE10), doraise=True)
    text = PAGE10.read_text(encoding="utf-8")
    for needed in ("历史研究日报", "研究沙盒", "不构成", "research_only",
                   "is_formal_advice", "list_daily_reports",
                   "compare_daily_reports", "load_daily_report",
                   "report_gate_dict"):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE10), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    assert "历史研究日报" in texts and "研究沙盒" in texts
    assert not at.error, [str(e.value) for e in at.error]
