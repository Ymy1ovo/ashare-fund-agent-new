"""W4 F10 经理任职区间解析与补录专项测试（临时库，不触正式库）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.f10_manager_backfill import (  # noqa: E402
    apply_manager_backfill, collect_f10_manager_evidence,
    parse_f10_manager_history, validate_manager_manifest,
)


def _html():
    return """
    <html><body>
    <div><label>基金经理变动一览</label>
    <table><tr><th>起始期</th><th>截止期</th><th>基金经理</th><th>任职期间</th><th>任职回报</th></tr>
      <tr><td>2024-11-25</td><td>至今</td><td>赵宗庭</td><td>2年又30天</td><td>6.74%</td></tr>
      <tr><td>2017-04-17</td><td>2024-11-24</td><td>张弘弢 赵宗庭</td><td>7年又223天</td><td>27.65%</td></tr>
      <tr><td>2017-03-24</td><td>2017-04-16</td><td>张弘弢</td><td>23天</td><td>0.81%</td></tr>
    </table></div>
    </body></html>
    """


def _db(tmp_path: Path) -> Path:
    db = tmp_path / "m.db"
    c = sqlite3.connect(db)
    c.executescript("""
    CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT);
    CREATE TABLE fund_manager_history (manager_id INTEGER PRIMARY KEY AUTOINCREMENT,
      fund_id INTEGER NOT NULL, manager_name TEXT NOT NULL, company TEXT,
      start_date TEXT, end_date TEXT, tenure_days INTEGER, source TEXT NOT NULL,
      ingested_at TEXT NOT NULL, announcement_id TEXT, announcement_url TEXT,
      evidence_level TEXT, change_type TEXT, detail TEXT);
    CREATE UNIQUE INDEX uq_fund_mgr_natural ON fund_manager_history(
      fund_id, manager_name, COALESCE(start_date, '__unknown__'));
    """)
    c.execute("INSERT INTO fund_master VALUES (14,'000051')")
    c.execute("INSERT INTO fund_manager_history (fund_id,manager_name,start_date,"
              "source,ingested_at,evidence_level) VALUES "
              "(14,'赵宗庭','2017-04-17','eastmoney.announcement.official_text','2026-11-20','A-')")
    c.commit()
    c.close()
    return db


def test_parse_merges_contiguous_manager_periods():
    p = parse_f10_manager_history(_html(), "000051")
    by = {t["manager_name"]: t for t in p["tenures"]}
    assert set(by) == {"赵宗庭", "张弘弢"}
    # 赵宗庭两段相邻区间合并为 2017-04-17 起至今
    assert by["赵宗庭"]["start_date"] == "2017-04-17"
    assert by["赵宗庭"]["end_date"] is None
    assert by["赵宗庭"]["period_count"] == 2
    # 张弘弢两段相邻区间合并
    assert by["张弘弢"]["start_date"] == "2017-03-24"
    assert by["张弘弢"]["end_date"] == "2024-11-24"
    assert by["张弘弢"]["period_count"] == 2
    assert not p["skipped"]


def test_collect_plan_apply_backup_idempotent(tmp_path):
    def transport(url, timeout):
        return _html().encode("utf-8"), 200

    ev = collect_f10_manager_evidence(["000051"], transport=transport)
    assert len(ev["items"]) == 2 and not ev["errors"]
    v = validate_manager_manifest(ev)
    assert v["valid"] is True, v["errors"]

    db = _db(tmp_path)
    dry = apply_manager_backfill(db, ev, backup_dir=tmp_path / "bk", apply=False)
    assert dry["status"] == "ok" and dry["applied"] is False
    # 赵宗庭 2017-04-17 已有 A- 记录 -> 跳过；张弘弢 -> 新增
    assert dry["summary"] == {"planned_insert": 1, "skip_existing": 1, "conflict": 0}
    dry_mp = tmp_path / "manifest.json"
    dry_mp.write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
    assert json.loads(dry_mp.read_text(encoding="utf-8"))["phase"] == "W4"

    res = apply_manager_backfill(db, ev, backup_dir=tmp_path / "bk",
                                 apply=True, backup_prefix="mtest")
    assert res["applied"] is True and res["inserted_count"] == 1
    assert res["backup_integrity_check"] == "ok"
    assert Path(res["backup_path"]).is_file()
    assert res["after_summary"] == {"planned_insert": 0, "skip_existing": 2, "conflict": 0}
    c = sqlite3.connect(db)
    rows = c.execute("SELECT manager_name,start_date,end_date,source,evidence_level "
                     "FROM fund_manager_history ORDER BY start_date").fetchall()
    c.close()
    assert rows == [
        ("张弘弢", "2017-03-24", "2024-11-24", "fundf10.eastmoney.com/jjjl", "C"),
        ("赵宗庭", "2017-04-17", None, "eastmoney.announcement.official_text", "A-"),
    ]
    again = apply_manager_backfill(db, ev, backup_dir=tmp_path / "bk", apply=True)
    assert again["inserted_count"] == 0 and again["backup_path"] is None

    bad = validate_manager_manifest({"items": [{
        "fund_code": "000051", "manager_name": "张三", "start_date": "2017/04/17",
        "end_date": None, "source_url": "http://x", "page_sha256": "a",
        "evidence_level": "C", "fetched_at": "2026-12-25"}]})
    assert bad["valid"] is False
