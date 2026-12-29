"""每日正式数据流水线（daily_formal_pipeline）与批量刷新性能开关专项测试。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.daily_formal_pipeline as DP  # noqa: E402
from app.fund.ingest_user_funds import UserFundIngestor  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402


def _min_db(tmp_path: Path) -> Path:
    db = tmp_path / "pipeline.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def test_pipeline_skips_non_trading_day(tmp_path, monkeypatch):
    db = tmp_path / "cal.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE trade_calendar (trade_date TEXT)")
    c.executemany("INSERT INTO trade_calendar VALUES (?)",
                  [("2026-01-01",), ("2026-12-31",)])
    c.commit()
    c.close()
    monkeypatch.setattr(DP, "SUMMARY_DIR", tmp_path / "summary")
    monkeypatch.setattr(DP, "LOG_PATH", tmp_path / "logs" / "pipeline.log")
    rc = DP.main(["--date", "2026-12-26", "--db", str(db), "--no-git"])
    assert rc == 0
    out = json.loads((tmp_path / "summary" / "daily_pipeline_2026-12-26.json")
                     .read_text(encoding="utf-8"))
    assert out["status"] == "skipped_non_trading_day"
    assert out["trading_day"] is False


def test_pipeline_orchestration_and_failure(tmp_path, monkeypatch):
    db = tmp_path / "pipeline.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE fund_nav_daily (nav_date TEXT)")
    c.execute("INSERT INTO fund_nav_daily VALUES ('2026-12-24')")
    c.commit()
    c.close()
    monkeypatch.setattr(DP, "SUMMARY_DIR", tmp_path / "summary")
    monkeypatch.setattr(DP, "LOG_PATH", tmp_path / "logs" / "pipeline.log")
    monkeypatch.setattr(DP, "_trading_day_status", lambda *a: (True, "mock"))
    monkeypatch.setattr(DP, "_file_sha", lambda p: "sha-mock")
    monkeypatch.setattr(DP, "backup_database",
                        lambda *a, **k: tmp_path / "backup.db")
    monkeypatch.setattr(DP, "_prune_daily_backups", lambda *a: [])
    monkeypatch.setattr(DP, "_share_codes",
                        lambda *a, **k: ["000001", "000002"])
    monkeypatch.setattr(
        DP, "_refresh_formal_nav",
        lambda db_path, codes: {
            "requested": len(codes), "status_counts": {"refreshed": len(codes)},
            "rows_inserted_or_updated": 3, "results": []})
    monkeypatch.setattr(DP, "_run_forward",
                        lambda day, skip: {"skipped": True, "reason": "mock"})
    monkeypatch.setattr(
        DP, "_archive_snapshots",
        lambda *a, **k: {"results": [], "archived": 1, "skipped": 0, "errors": 0})
    monkeypatch.setattr(
        DP, "build_formal_readiness",
        lambda *a, **k: {
            "status": "blocked", "ready_for_formal_investment": False,
            "blocking_reason_count": 7,
            "checks": [{"key": "gates_open", "passed": False}],
            "summary": {"lag_days": 1}})
    rc = DP.main(["--date", "2026-12-25", "--db", str(db), "--no-git"])
    assert rc == 0
    out = json.loads((tmp_path / "summary" / "daily_pipeline_2026-12-25.json")
                     .read_text(encoding="utf-8"))
    assert out["status"] == "ok"
    assert out["refresh"]["requested"] == 2
    assert out["refresh"]["rows_inserted_or_updated"] == 3
    assert out["snapshots"]["archived"] == 1
    assert out["readiness"]["status"] == "blocked"
    assert out["db_after"]["latest_nav_date"] == "2026-12-24"
    assert "git" not in out

    missing = tmp_path / "missing.db"
    rc2 = DP.main(["--date", "2026-12-25", "--db", str(missing), "--no-git"])
    assert rc2 == 1
    out2 = json.loads((tmp_path / "summary" / "daily_pipeline_2026-12-25.json")
                      .read_text(encoding="utf-8"))
    assert out2["status"] == "failed"


def test_ingestor_skip_fingerprint_switch(tmp_path):
    db = _min_db(tmp_path)
    unit = [{"nav_date": "2026-12-24", "unit_nav": 1.2}]
    acc = [{"nav_date": "2026-12-24", "acc_nav": 1.5}]
    kw = {
        "fetch_basic": lambda c: {
            "name": "流水线测试基金", "full_name": "流水线测试基金全称",
            "company": "测试公司", "type": "股票型-普通",
            "benchmark": "沪深300指数收益率×95%", "established": "2020-01-01"},
        "fetch_nav": lambda c, k: unit if k == "unit" else acc,
        "fetch_dividend": lambda c: [],
    }
    r1 = UserFundIngestor(db, skip_fingerprint=True, **kw).ingest_one("026000")
    assert r1.status == "ingested"
    assert r1.fingerprint_before is None and r1.fingerprint_after is None
    r2 = UserFundIngestor(db, **kw).ingest_one("026000")
    assert r2.status in ("already_present", "refreshed")
    assert r2.fingerprint_before is not None and r2.fingerprint_after is not None


def test_resolve_previous_pipeline_day():
    from datetime import date
    assert DP.resolve_pipeline_day("2026-12-25", False) == "2026-12-25"
    assert DP.resolve_pipeline_day(None, False, date(2026, 12, 26)) == "2026-12-26"
    assert DP.resolve_pipeline_day(None, True, date(2026, 12, 26)) == "2026-12-25"
    assert DP.resolve_pipeline_day(None, True, date(2026, 3, 1)) == "2026-02-28"


def test_finite_or_none_sanitizes_nan_and_inf():
    from app.fund.ingest_user_funds._impl import _finite_or_none
    assert _finite_or_none(None) is None
    assert _finite_or_none(float("nan")) is None
    assert _finite_or_none(float("inf")) is None
    assert _finite_or_none("-inf") is None
    assert _finite_or_none("not-a-number") is None
    assert _finite_or_none("1.25") == 1.25
    assert _finite_or_none(2) == 2.0


def test_git_result_logged_not_rewritten_into_tracked_summary(tmp_path, monkeypatch):
    """W18：自动提交后不再回写 summary，避免工作区出现永久未提交修改。"""
    db = tmp_path / "pipeline.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE fund_nav_daily (nav_date TEXT)")
    c.execute("INSERT INTO fund_nav_daily VALUES ('2026-12-24')")
    c.commit()
    c.close()
    monkeypatch.setattr(DP, "SUMMARY_DIR", tmp_path / "summary")
    monkeypatch.setattr(DP, "LOG_PATH", tmp_path / "logs" / "pipeline.log")
    monkeypatch.setattr(DP, "_trading_day_status", lambda *a: (True, "mock"))
    monkeypatch.setattr(DP, "_file_sha", lambda p: "sha-mock")
    monkeypatch.setattr(DP, "backup_database",
                        lambda *a, **k: tmp_path / "backup.db")
    monkeypatch.setattr(DP, "_prune_daily_backups", lambda *a: [])
    monkeypatch.setattr(DP, "_share_codes",
                        lambda *a, **k: ["000001", "000002"])
    monkeypatch.setattr(
        DP, "_refresh_formal_nav",
        lambda db_path, codes: {
            "requested": len(codes), "status_counts": {"refreshed": len(codes)},
            "rows_inserted_or_updated": 1, "results": []})
    monkeypatch.setattr(DP, "_run_forward",
                        lambda day, skip: {"skipped": True, "reason": "mock"})
    monkeypatch.setattr(
        DP, "_archive_snapshots",
        lambda *a, **k: {"results": [], "archived": 0, "skipped": 0, "errors": 0})
    monkeypatch.setattr(
        DP, "build_formal_readiness",
        lambda *a, **k: {
            "status": "blocked", "ready_for_formal_investment": False,
            "blocking_reason_count": 1,
            "checks": [{"key": "gates_open", "passed": False}],
            "summary": {"lag_days": 1}})
    git_calls = []

    def fake_git(day):
        git_calls.append(day)
        # git 被调用时 summary 已写入且不含 git 字段（提交后不再回写）
        out = json.loads((tmp_path / "summary" / "daily_pipeline_2026-12-25.json")
                         .read_text(encoding="utf-8"))
        assert out["status"] == "ok"
        assert "git" not in out
        return {"committed": True, "pushes": {"origin": {"ok": True}}}

    monkeypatch.setattr(DP, "_git_autocommit_push", fake_git)
    rc = DP.main(["--date", "2026-12-25", "--db", str(db)])
    assert rc == 0
    assert git_calls == ["2026-12-25"]
    out = json.loads((tmp_path / "summary" / "daily_pipeline_2026-12-25.json")
                     .read_text(encoding="utf-8"))
    assert out["status"] == "ok"
    assert "git" not in out
    latest = json.loads((tmp_path / "summary" / "latest.json")
                        .read_text(encoding="utf-8"))
    assert "git" not in latest
    log_text = (tmp_path / "logs" / "pipeline.log").read_text(encoding="utf-8")
    assert "git: committed=True" in log_text
    assert "origin" in log_text
