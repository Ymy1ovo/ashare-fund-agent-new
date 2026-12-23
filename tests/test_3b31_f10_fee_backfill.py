"""阶段 3B-31：F10 年度费率采集、校验、备份与事务回填专项测试。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_research_workbench.backfill_prep import validate_backfill_manifest  # noqa: E402
from app.fund_research_workbench.f10_fee_backfill import (  # noqa: E402
    F10_DISCLAIMER, F10_EVIDENCE_LEVEL, apply_backfill,
    collect_f10_fee_evidence, parse_f10_jjfl_page,
)

APPLY_SCRIPT = ROOT / "scripts" / "apply_fee_backfill.py"


def _sample_html(mgmt="1.20", cust="0.20", sales="---"):
    def cell(label, val):
        text = f"{val}%（每年）" if val != "---" else "---"
        return f'<td class="th">{label}</td><td class="w135">{text}</td>'
    return (
        "<html><body><table><tr>"
        + cell("管理费率", mgmt) + cell("托管费率", cust) + cell("销售服务费率", sales)
        + "</tr></table></body></html>"
    )


def _create_db(path: Path) -> Path:
    ensure_fund_schema(path)
    ensure_3b4_2_schema(path)
    ensure_3b4_4_schema(path)
    conn = sqlite3.connect(path)
    conn.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
        (1, "000001", "测试基金A", "active", "test", "2026-12-23T00:00:00+00:00"))
    conn.executemany(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, "test", "2026-12-23T00:00:00+00:00"),
         (502, 1, "000002", "测试基金A C", 0, "test", "2026-12-23T00:00:00+00:00")])
    conn.commit()
    conn.close()
    return path


def test_parse_f10_page_and_collect_with_fake_transport():
    parsed = parse_f10_jjfl_page(_sample_html(), "000001")
    assert parsed["management"] == 0.012
    assert parsed["custody"] == 0.002
    assert parsed["sales_service"] is None
    parsed2 = parse_f10_jjfl_page(_sample_html("0.60", "0.10", "0.40"), "000002")
    assert parsed2["sales_service"] == 0.004
    parsed3 = parse_f10_jjfl_page(_sample_html("0.00", "0.00", "0.00"), "000002")
    assert parsed3["management"] == 0.0

    pages = {
        "http://fundf10.eastmoney.com/jjfl_000001.html": _sample_html().encode("utf-8"),
        "http://fundf10.eastmoney.com/jjfl_000002.html": _sample_html("0.60", "0.10", "0.40").encode("utf-8"),
    }

    def transport(url, timeout):
        return pages[url], 200

    ev = collect_f10_fee_evidence(["000002", "000001"], transport=transport)
    assert ev["phase"] == "3B-31"
    assert ev["evidence_level"] == F10_EVIDENCE_LEVEL == "C"
    assert ev["disclaimer"] == F10_DISCLAIMER
    assert len(ev["errors"]) == 0
    by_key = {(i["share_code"], i["fee_type"]): i for i in ev["items"]}
    assert set(by_key) == {
        ("000001", "management"), ("000001", "custody"),
        ("000002", "management"), ("000002", "custody"), ("000002", "sales_service"),
    }
    assert by_key[("000001", "management")]["rate"] == 0.012
    assert by_key[("000001", "management")]["source_url"] == "http://fundf10.eastmoney.com/jjfl_000001.html"
    assert by_key[("000002", "sales_service")]["rate"] == 0.004
    assert by_key[("000001", "management")]["page_sha256"]
    v = validate_backfill_manifest(ev)
    assert v["valid"] is True, v["errors"]

    bad = collect_f10_fee_evidence(["000001"], transport=lambda u, t: (_sample_html("bad", "0.1", "---").encode(), 200))
    assert len(bad["items"]) == 1  # custody only; invalid management skipped? parser returns None for bad
    err = collect_f10_fee_evidence(["000001"], transport=lambda u, t: (b"", 500))
    assert err["errors"] and err["items"] == []


def test_apply_backfill_dry_run_backup_and_idempotent(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    manifest = {"items": [
        {"share_code": "000001", "fee_type": "management", "rate": 0.012,
         "source_name": "天天基金F10费率页", "source_url": "http://fundf10.eastmoney.com/jjfl_000001.html",
         "evidence_level": "C", "effective_from": None, "zero_fee_evidence": "",
         "note": "test", "fetched_at": "2026-12-23T03:00:00+00:00",
         "page_sha256": "a" * 64},
        {"share_code": "000002", "fee_type": "custody", "rate": 0.002,
         "source_name": "天天基金F10费率页", "source_url": "http://fundf10.eastmoney.com/jjfl_000002.html",
         "evidence_level": "C", "effective_from": None, "zero_fee_evidence": "",
         "note": "test", "fetched_at": "2026-12-23T03:00:00+00:00",
         "page_sha256": "b" * 64},
    ]}
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    backup_dir = tmp_path / "backups"
    dry = apply_backfill(db, manifest, backup_dir=backup_dir, apply=False)
    assert dry["status"] == "ok" and dry["applied"] is False
    assert dry["summary"] == {"planned_insert": 2, "skip_existing": 0, "conflict": 0}
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    assert not backup_dir.exists() or not list(backup_dir.iterdir())

    res = apply_backfill(db, manifest, backup_dir=backup_dir, apply=True,
                         backup_prefix="test_backup")
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 2
    backup = Path(res["backup_path"])
    assert backup.exists()
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    assert res["db_after"]["integrity_check"] == "ok"
    assert res["db_after"]["sha256"] != before
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT share_class_id, fee_type, rate, rate_original, is_annual, "
        "source, evidence_level, source_name, source_url, fetched_at, detail "
        "FROM fund_fee_rules ORDER BY fee_type").fetchall()
    conn.close()
    assert len(rows) == 2
    assert rows[0][0] == 502 and rows[0][1] == "custody" and rows[0][2] == 0.002
    assert rows[0][3] == 0.002 and rows[0][4] == 1
    assert rows[0][5] == "fundf10.eastmoney.com" and rows[0][6] == "C"
    assert rows[0][7] == "天天基金F10费率页"
    detail = json.loads(rows[0][10])
    assert detail["disclaimer"] == F10_DISCLAIMER
    assert detail["page_sha256"] == "b" * 64

    again = apply_backfill(db, manifest, backup_dir=backup_dir, apply=True)
    assert again["status"] == "ok" and again["applied"] is True
    assert again["inserted_count"] == 0
    assert again["summary"]["skip_existing"] == 2
    assert again["backup_path"] is None

    conflict = apply_backfill(db, {"items": [{
        **manifest["items"][0], "rate": 0.02}]},
        backup_dir=backup_dir, apply=True)
    assert conflict["status"] == "conflict" and conflict["applied"] is False


def test_apply_script_cli(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"items": [{
        "share_code": "000001", "fee_type": "management", "rate": 0.012,
        "source_name": "天天基金F10费率页", "source_url": "http://fundf10.eastmoney.com/jjfl_000001.html",
        "evidence_level": "C", "effective_from": None, "zero_fee_evidence": "",
        "note": "test"}]}, ensure_ascii=False), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("apply_fee_backfill_cli", APPLY_SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    backup_dir = tmp_path / "backups"
    assert mod.main(["--db", str(db), "--manifest", str(manifest_path),
                     "--backup-dir", str(backup_dir)]) == 0
    assert not backup_dir.exists() or not list(backup_dir.iterdir())
    out = tmp_path / "apply_result.json"
    assert mod.main(["--db", str(db), "--manifest", str(manifest_path),
                     "--backup-dir", str(backup_dir), "--apply",
                     "--out", str(out)]) == 0
    assert out.exists()
    assert json.loads(out.read_text(encoding="utf-8"))["applied"] is True
    assert list(backup_dir.glob("*.db"))
    assert mod.main(["--db", str(db), "--manifest", str(manifest_path),
                     "--backup-dir", str(backup_dir), "--apply",
                     "--out", str(out)]) == 1
