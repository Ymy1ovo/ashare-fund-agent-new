"""W3 跟踪标的证据回填脚本测试（临时库，不触正式库）。"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research.classification import normalize_benchmark  # noqa: E402
from scripts.backfill_tracking_index import (  # noqa: E402
    apply_tracking_index_backfill, plan_tracking_index_backfill,
)


def _item(code, value):
    return {
        "fund_code": code, "f10_tracking_index": value,
        "source_url": f"http://fundf10.eastmoney.com/jbgk_{code}.html",
        "page_sha256": "a" * 64, "fetched_at": "2026-12-25T06:50:00+00:00",
    }


def _db(tmp_path: Path) -> Path:
    db = tmp_path / "ti.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, "
              "fund_code_primary TEXT, tracking_index TEXT)")
    c.executemany("INSERT INTO fund_master VALUES (?,?,?)", [
        (1, "000051", None), (2, "013810", None), (3, "000478", "中证500指数"),
    ])
    c.commit()
    c.close()
    return db


def test_star50_alias_normalized_high():
    n = normalize_benchmark("上证科创板50成份指数")
    assert n["family"] == "科创50" and n["confidence"] == "high"


def test_tracking_index_plan_apply_and_conflict(tmp_path):
    db = _db(tmp_path)
    mp = tmp_path / "manifest.json"
    mp.write_text(json.dumps({"items": [
        _item("000051", "沪深300指数"), _item("013810", "上证科创板50成份指数"),
        _item("000478", "中证500指数")]}, ensure_ascii=False), encoding="utf-8")

    plan = plan_tracking_index_backfill(db, mp)
    assert plan["status"] == "ok" and not plan["errors"]
    assert plan["summary"] == {"planned_update": 2, "skip_existing": 1, "conflict": 0}
    assert plan["unknown_family_count"] == 0

    dry = apply_tracking_index_backfill(db, mp, backup_dir=tmp_path / "bk", apply=False)
    assert dry["applied"] is False and dry["updated_count"] == 0
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM fund_master WHERE tracking_index IS NOT NULL").fetchone()[0] == 1
    c.close()

    res = apply_tracking_index_backfill(db, mp, backup_dir=tmp_path / "bk",
                                        apply=True, backup_prefix="ti_test")
    assert res["applied"] is True and res["updated_count"] == 2
    assert Path(res["backup_path"]).is_file() and res["backup_integrity_check"] == "ok"
    assert res["after_summary"] == {"planned_update": 0, "skip_existing": 3, "conflict": 0}
    c = sqlite3.connect(db)
    got = dict(c.execute("SELECT fund_code_primary, tracking_index FROM fund_master").fetchall())
    c.close()
    assert got == {"000051": "沪深300指数", "013810": "上证科创板50成份指数",
                   "000478": "中证500指数"}
    again = apply_tracking_index_backfill(db, mp, backup_dir=tmp_path / "bk", apply=True)
    assert again["applied"] is True and again["updated_count"] == 0
    assert again["backup_path"] is None

    conflict_mp = tmp_path / "conflict.json"
    conflict_mp.write_text(json.dumps({"items": [_item("000478", "沪深300指数")]}),
                           encoding="utf-8")
    cp = plan_tracking_index_backfill(db, conflict_mp)
    assert cp["status"] == "conflict"
    assert cp["summary"]["conflict"] == 1

    unknown_mp = tmp_path / "unknown.json"
    unknown_mp.write_text(json.dumps({"items": [_item("000051", "未知自定义指数")]}),
                          encoding="utf-8")
    up = plan_tracking_index_backfill(db, unknown_mp)
    assert up["status"] == "invalid" and up["errors"]
