"""W5 2027 交易日历证据补录脚本测试（临时库，不触正式库）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.backfill_trade_calendar import (  # noqa: E402
    apply_calendar_backfill, derive_trading_days, plan_calendar_backfill,
)

EVID = (ROOT / "reports" / "evidence" / "w5_trade_calendar_2027_2026-12-26"
        / "trade_calendar_2027_evidence.json")


def test_derive_2027_trading_days_from_official_closures():
    manifest = json.loads(EVID.read_text(encoding="utf-8"))
    days = derive_trading_days(2027, manifest["closure_ranges"])
    assert len(days) == 243 == manifest["expected_trading_days"]
    assert days[0] == "2027-01-04" and days[-1] == "2027-12-31"
    s = set(days)
    for closed in ("2027-01-01", "2027-02-05", "2027-02-12", "2027-04-05",
                   "2027-05-03", "2027-06-09", "2027-09-15", "2027-10-01",
                   "2027-10-07"):
        assert closed not in s
    for opened in ("2027-01-04", "2027-02-15", "2027-04-06", "2027-05-06",
                   "2027-06-10", "2027-09-16", "2027-10-08", "2027-12-31"):
        assert opened in s
    # 周六周日即使调休也不开市
    assert "2027-02-06" not in s and "2027-10-09" not in s


def test_calendar_plan_apply_backup_idempotent(tmp_path):
    db = tmp_path / "cal.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE trade_calendar (trade_date TEXT PRIMARY KEY)")
    c.executemany("INSERT INTO trade_calendar VALUES (?)",
                  [("2026-12-31",), ("2027-01-01",)])  # 预先放一个错误休市日，不能被删除
    c.commit()
    c.close()

    plan = plan_calendar_backfill(db, EVID)
    assert plan["status"] == "ok" and not plan["errors"]
    assert plan["summary"]["planned_insert"] == 243
    assert plan["summary"]["skip_existing"] == 0

    dry = apply_calendar_backfill(db, EVID, backup_dir=tmp_path / "bk", apply=False)
    assert dry["applied"] is False and dry["inserted_count"] == 0
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0] == 2
    c.close()

    res = apply_calendar_backfill(db, EVID, backup_dir=tmp_path / "bk",
                                  apply=True, backup_prefix="cal_test")
    assert res["applied"] is True and res["inserted_count"] == 243
    assert res["backup_integrity_check"] == "ok"
    assert Path(res["backup_path"]).is_file()
    assert res["after_summary"]["planned_insert"] == 0
    assert res["after_summary"]["skip_existing"] == 243
    c = sqlite3.connect(db)
    rows = {r[0] for r in c.execute("SELECT trade_date FROM trade_calendar")}
    # 既有行保持不改不删；2027-01-01 是既有异常行，保留；其余按证据补齐
    assert "2026-12-31" in rows and "2027-01-01" in rows
    assert "2027-01-04" in rows and "2027-02-15" in rows and "2027-12-31" in rows
    c.close()
    again = apply_calendar_backfill(db, EVID, backup_dir=tmp_path / "bk", apply=True)
    assert again["applied"] is True and again["inserted_count"] == 0
    assert again["backup_path"] is None

    bad = json.loads(EVID.read_text(encoding="utf-8"))
    bad["expected_trading_days"] = 999
    bad_p = tmp_path / "bad.json"
    bad_p.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    assert plan_calendar_backfill(db, bad_p)["status"] == "invalid"
