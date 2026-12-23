"""阶段 3B-30：数据补录准备（只读清单/证据校验/回填演练）专项测试。"""
from __future__ import annotations

import hashlib
import importlib.util
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.backfill_prep import (  # noqa: E402
    BACKFILL_NOTE, build_backfill_gap_manifest, export_backfill_manifest,
    plan_backfill, render_backfill_manifest_markdown,
    render_backfill_template_csv, validate_backfill_manifest,
)

SCRIPT = ROOT / "scripts" / "prepare_fund_data_backfill.py"


def _create_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE fund_master (
            fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT, fund_name TEXT);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER,
            share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_fee_rules (
            fee_rule_id INTEGER PRIMARY KEY, share_class_id INTEGER,
            fee_type TEXT, tier_order INTEGER, rate REAL);
    """)
    conn.executemany(
        "INSERT INTO fund_master VALUES (?,?,?)",
        [(1, "000001", "测试基金A"), (2, "000002", "测试一年持有期基金"),
         (3, "000004", "测试债券基金")])
    conn.executemany(
        "INSERT INTO fund_share_classes VALUES (?,?,?,?)",
        [(501, 1, "000001", "测试基金A"),
         (502, 2, "000002", "测试一年持有期基金"),
         (503, 3, "000003", "测试滚动持有债券")])
    conn.executemany(
        "INSERT INTO fund_fee_rules (fee_rule_id, share_class_id, fee_type, "
        "tier_order, rate) VALUES (?,?,?,?,?)",
        [(1, 501, "management", 0, 0.015),
         (2, 501, "custody", 0, 0.0025)])
    conn.commit()
    conn.close()
    return path


def _valid_item(**overrides):
    item = {
        "share_code": "000001",
        "fee_type": "management",
        "rate": 0.012,
        "source_name": "测试官方公告",
        "source_url": "https://example.com/ann/1",
        "evidence_level": "A-",
        "effective_from": "2024-11-22",
        "zero_fee_evidence": "",
        "note": "测试",
    }
    item.update(overrides)
    return item


def test_gap_manifest_and_export_readonly(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    manifest = build_backfill_gap_manifest(db, generated_at="2026-12-23T10:00:00+08:00")
    assert manifest["phase"] == "3B-30"
    assert manifest["research_only"] is True and manifest["is_formal_advice"] is False
    assert manifest["notice"] == BACKFILL_NOTE
    s = manifest["summary"]
    assert s["fund_count"] == 3
    assert s["share_class_count"] == 3
    assert s["missing_fee_share_count"] == 3
    assert s["missing_by_fee_type"] == {
        "purchase": 3, "redemption": 3, "management": 2,
        "custody": 2, "sales_service": 3,
    }
    assert s["missing_fee_row_count"] == 13
    assert s["holding_period_hint_count"] == 2
    by_code = {i["share_code"]: i for i in manifest["missing_fee_items"]}
    assert by_code["000001"]["missing_fee_types"] == [
        "purchase", "redemption", "sales_service"]
    assert by_code["000002"]["missing_fee_types"] == [
        "purchase", "redemption", "management", "custody", "sales_service"]
    hints = {i["share_code"]: i["hint_keyword"] for i in manifest["holding_period_hint_items"]}
    assert hints == {"000002": "持有期", "000003": "滚动持有"}

    csv_text = render_backfill_template_csv(manifest)
    lines = csv_text.splitlines()
    assert lines[0].startswith("share_code,share_name,fund_name,fee_type,rate,")
    assert len(lines) == 1 + 13
    md = render_backfill_manifest_markdown(manifest)
    assert "场外基金数据补录准备清单" in md and "不写正式库" in md
    assert "000002" in md and "持有期" in md

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    paths = export_backfill_manifest(manifest, out_dir, prefix="test_backfill")
    assert all(p.exists() for p in paths.values())
    assert "missing_fee_items" in paths["json"].read_text(encoding="utf-8")
    try:
        export_backfill_manifest(manifest, out_dir, prefix="test_backfill")
        raise AssertionError("expected FileExistsError")
    except FileExistsError:
        pass
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_validate_manifest_strict():
    ok = validate_backfill_manifest({"items": [_valid_item()]})
    assert ok["valid"] is True and ok["error_count"] == 0
    assert ok["items"][0]["rate"] == 0.012

    zero_ok = validate_backfill_manifest({"items": [_valid_item(
        rate=0, zero_fee_evidence="招募书明确不收取")]})
    assert zero_ok["valid"] is True

    cases = [
        (_valid_item(rate=0, zero_fee_evidence=""), "rate=0"),
        (_valid_item(rate=1.5), "rate"),
        (_valid_item(rate=float("nan")), "rate"),
        (_valid_item(rate=True), "rate"),
        (_valid_item(rate=None), "rate"),
        (_valid_item(source_name=""), "source_name"),
        (_valid_item(source_url="ftp://x"), "source_url"),
        (_valid_item(evidence_level="Z"), "evidence_level"),
        (_valid_item(share_code="abc"), "share_code"),
        (_valid_item(effective_from="2024/11/22"), "effective_from"),
    ]
    for item, expected in cases:
        res = validate_backfill_manifest({"items": [item]})
        assert res["valid"] is False, item
        assert any(expected in e for e in res["errors"]), res["errors"]

    dup = validate_backfill_manifest({"items": [
        _valid_item(), _valid_item(rate=0.01)]})
    assert dup["valid"] is False
    assert any("重复键" in e for e in dup["errors"])
    assert validate_backfill_manifest("not-a-list")["valid"] is False


def test_plan_backfill_readonly_and_conflicts(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    plan = plan_backfill(db, {"items": [
        _valid_item(share_code="000001", fee_type="purchase", rate=0.015),
        _valid_item(share_code="000001", fee_type="management", rate=0.015),
        _valid_item(share_code="000002", fee_type="custody", rate=0.002),
    ]})
    assert plan["status"] == "ok"
    assert plan["summary"] == {"planned_insert": 2, "skip_existing": 1, "conflict": 0}
    actions = {(a["share_code"], a["fee_type"]): a for a in plan["actions"]}
    assert actions[("000001", "purchase")]["action"] == "insert"
    assert actions[("000001", "management")]["action"] == "skip_existing"
    assert actions[("000002", "custody")]["action"] == "insert"

    conflict = plan_backfill(db, {"items": [
        _valid_item(share_code="000001", fee_type="management", rate=0.02),
        _valid_item(share_code="999999", fee_type="management", rate=0.01),
    ]})
    assert conflict["status"] == "conflict"
    assert conflict["summary"] == {"planned_insert": 0, "skip_existing": 0, "conflict": 2}
    reasons = {a["reason"] for a in conflict["actions"]}
    assert reasons == {"existing_different_rate", "share_not_found"}

    invalid = plan_backfill(db, {"items": [_valid_item(rate=-1)]})
    assert invalid["status"] == "invalid" and invalid["valid"] is False
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert after == before


def test_cli_prepare_backfill_outputs(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    spec = importlib.util.spec_from_file_location("prepare_backfill_cli", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    assert mod.main(["--db", str(db), "--out-dir", str(out_dir),
                     "--prefix", "cli_backfill"]) == 0
    files = sorted(p.name for p in out_dir.iterdir())
    assert len(files) == 3
    assert any(n.endswith("_template.csv") for n in files)
    assert mod.main(["--db", str(db), "--out-dir", str(out_dir),
                     "--prefix", "cli_backfill"]) == 1
    assert mod.main(["--db", str(tmp_path / "missing.db"), "--out-dir",
                     str(out_dir), "--prefix", "missing"]) == 1
