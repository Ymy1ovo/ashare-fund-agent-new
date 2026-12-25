"""阶段 3B-35：F10 申购/赎回费率阶梯解析、校验与回填专项测试。"""
from __future__ import annotations

import hashlib
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund_research_workbench.f10_tier_backfill import (  # noqa: E402
    apply_tier_backfill, collect_f10_tier_evidence, list_tier_gap_codes,
    parse_f10_jjfl_tiers, plan_tier_backfill, validate_tier_manifest,
)


def _sample_html():
    return """
    <html><body>
    <div><h4><label>申购费率（前端）</label></h4>
    <table class="w650 comm jjfl">
      <tr><th>适用金额</th><th>原费率 | 天天基金优惠费率</th></tr>
      <tr><td>小于100万元</td><td>1.50% | 0.15%</td></tr>
      <tr><td>大于等于100万元，小于500万元</td><td>1.20% | 0.12%</td></tr>
      <tr><td>大于等于1000万元</td><td>每笔1000元</td></tr>
    </table></div>
    <div><h4><label>赎回费率</label></h4>
    <table class="w650 comm jjfl">
      <tr><th>适用期限</th><th>赎回费率</th></tr>
      <tr><td>小于7天</td><td>1.50%</td></tr>
      <tr><td>大于等于7天，小于1年</td><td>0.50%</td></tr>
      <tr><td>大于等于1年</td><td>0.00%</td></tr>
    </table></div>
    </body></html>
    """


def test_parse_tiers_and_skip_fixed_fee():
    p = parse_f10_jjfl_tiers(_sample_html(), "000001")
    assert len(p["purchase"]) == 2
    assert p["purchase"][0] == {
        "share_code": "000001", "fee_type": "purchase", "tier_order": 0,
        "lower_bound": 0.0, "upper_bound": 1000000.0,
        "rate": 0.015, "rate_platform": 0.0015, "detail_text": "小于100万元",
    }
    assert p["purchase"][1]["lower_bound"] == 1000000.0
    assert p["purchase"][1]["upper_bound"] == 5000000.0
    assert p["purchase"][1]["rate"] == 0.012
    assert any(s["reason"].startswith("固定费用") for s in p["skipped"])
    assert len(p["redemption"]) == 3
    assert p["redemption"][0]["holding_days_min"] == 0
    assert p["redemption"][0]["holding_days_max"] == 7
    assert p["redemption"][0]["holding_days_max_inclusive"] == 0
    assert p["redemption"][1]["holding_days_min"] == 7
    assert p["redemption"][1]["holding_days_max"] == 365
    assert p["redemption"][2]["holding_days_min"] == 365
    assert p["redemption"][2]["holding_days_max"] is None
    assert p["redemption"][2]["rate"] == 0.0

    strict_html = _sample_html().replace(
        "<tr><td>大于等于1年</td><td>0.00%</td></tr>",
        "<tr><td>大于90天，小于等于180天</td><td>0.25%</td></tr>"
        "<tr><td>大于180天</td><td>0.00%</td></tr>")
    p2 = parse_f10_jjfl_tiers(strict_html, "000001")
    assert p2["redemption"][2]["holding_days_min"] == 91
    assert p2["redemption"][2]["holding_days_max"] == 180
    assert p2["redemption"][2]["holding_days_max_inclusive"] == 1
    assert p2["redemption"][3]["holding_days_min"] == 181
    assert p2["redemption"][3]["holding_days_max"] is None

    # 后端申购/后端赎回表不得混入前端阶梯
    backend_html = _sample_html().replace(
        "<tr><td>大于等于1年</td><td>0.00%</td></tr>",
        "<tr><td>大于等于1年</td><td>0.00%</td></tr></table>"
        "<h4><label>赎回费率（后端）</label></h4><table>"
        "<tr><th>适用期限</th><th>赎回费率</th></tr>"
        "<tr><td>小于7天</td><td>1.50%</td></tr>")
    p3 = parse_f10_jjfl_tiers(backend_html, "000001")
    assert len(p3["redemption"]) == 3


def test_collect_and_validate_tiers():
    def transport(url, timeout):
        return _sample_html().encode("utf-8"), 200

    ev = collect_f10_tier_evidence(["000001"], transport=transport)
    assert ev["phase"] == "3B-35"
    assert len(ev["items"]) == 5
    assert len(ev["errors"]) == 0
    zero_item = next(i for i in ev["items"] if i["fee_type"] == "redemption"
                     and i["tier_order"] == 2)
    assert zero_item["rate"] == 0.0 and zero_item["zero_fee_evidence"]
    v = validate_tier_manifest(ev)
    assert v["valid"] is True, v["errors"]

    bad = validate_tier_manifest({"items": [{
        **ev["items"][0], "tier_order": 0, "rate": 0.0, "zero_fee_evidence": ""}]})
    assert bad["valid"] is False
    dup = validate_tier_manifest({"items": [ev["items"][0], ev["items"][0]]})
    assert dup["valid"] is False and any("重复键" in e for e in dup["errors"])
    bad_bounds = validate_tier_manifest({"items": [{
        **ev["items"][0], "lower_bound": 5000000.0, "upper_bound": 1000000.0}]})
    assert bad_bounds["valid"] is False
    bad_red = validate_tier_manifest({"items": [{
        **ev["items"][2], "holding_days_min": 10, "holding_days_max": 5}]})
    assert bad_red["valid"] is False


def _create_db(path: Path) -> Path:
    ensure_fund_schema(path)
    ensure_3b4_2_schema(path)
    ensure_3b4_4_schema(path)
    conn = sqlite3.connect(path)
    conn.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
        (1, "000001", "测试基金A", "unknown", "test", "2026-12-23T00:00:00+00:00"))
    conn.executemany(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        [(501, 1, "000001", "测试基金A", 1, "test", "2026-12-23T00:00:00+00:00"),
         (502, 1, "000002", "测试基金B", 0, "test", "2026-12-23T00:00:00+00:00")])
    conn.commit()
    conn.close()
    return path


def test_apply_tier_backfill_backup_and_idempotent(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    manifest = collect_f10_tier_evidence(
        ["000001"], transport=lambda u, t: (_sample_html().encode("utf-8"), 200))
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    dry = apply_tier_backfill(db, manifest, backup_dir=tmp_path / "backups", apply=False)
    assert dry["status"] == "ok" and dry["applied"] is False
    assert dry["summary"]["planned_insert"] == 5
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before

    res = apply_tier_backfill(db, manifest, backup_dir=tmp_path / "backups",
                              apply=True, backup_prefix="test_tier")
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_count"] == 5
    backup = Path(res["backup_path"])
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == before
    assert res["backup_integrity_check"] == "ok"
    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT fee_type, tier_order, lower_bound, upper_bound, holding_days_min, "
        "holding_days_max, rate, rate_original, rate_platform, is_annual, source, "
        "evidence_level FROM fund_fee_rules ORDER BY fee_type, tier_order").fetchall()
    conn.close()
    assert len(rows) == 5
    assert rows[0][0] == "purchase" and rows[0][1] == 0 and rows[0][2] == 0.0
    assert rows[0][3] == 1000000.0 and rows[0][6] == 0.015 and rows[0][7] == 0.015
    assert rows[0][8] == 0.0015 and rows[0][9] == 0
    assert rows[0][10] == "fundf10.eastmoney.com" and rows[0][11] == "C"
    assert rows[2][0] == "redemption" and rows[2][4] == 0 and rows[2][5] == 7
    assert rows[4][0] == "redemption" and rows[4][4] == 365 and rows[4][5] is None
    assert rows[4][6] == 0.0

    again = apply_tier_backfill(db, manifest, backup_dir=tmp_path / "backups",
                                apply=True)
    assert again["status"] == "ok" and again["applied"] is True
    assert again["inserted_count"] == 0
    assert again["summary"]["skip_existing"] == 5

    # 未知份额 -> conflict
    bad_manifest = {"items": [{**manifest["items"][0], "share_code": "999999"}]}
    conflict = plan_tier_backfill(db, bad_manifest)
    assert conflict["status"] == "conflict"
    assert conflict["summary"]["conflict"] == 1


def test_parse_explicit_zero_fee_flat_rows():
    html = """
    <html><body>
    <div><h4><label>申购费率</label></h4>
    <table><tr><th>适用金额</th><th>费率</th></tr>
      <tr><td>---</td><td>0.00%</td></tr>
    </table></div>
    <div><h4><label>赎回费率</label></h4>
    <table><tr><th>适用期限</th><th>赎回费率</th></tr>
      <tr><td>本基金不收取赎回费用。</td><td>0.00%</td></tr>
      <tr><td>强制赎回条款（特殊情形）</td><td>1.00%</td></tr>
    </table></div>
    </body></html>
    """
    p = parse_f10_jjfl_tiers(html, "000009")
    assert len(p["purchase"]) == 1
    row = p["purchase"][0]
    assert row["rate"] == 0.0 and row["lower_bound"] == 0.0
    assert row["upper_bound"] is None and "0.00%" in row["zero_fee_evidence"]
    assert len(p["redemption"]) == 1
    rrow = p["redemption"][0]
    assert rrow["rate"] == 0.0 and rrow["holding_days_min"] == 0
    assert rrow["holding_days_max"] is None
    assert "不收取赎回费用" in rrow["zero_fee_evidence"]
    assert any(s["fee_type"] == "redemption" and "强制赎回" in s["detail"]
               for s in p["skipped"])

    # 赎回费表 --- / 0.00% 同样视为显式零费
    p2 = parse_f10_jjfl_tiers(
        html.replace("本基金不收取赎回费用。", "---"), "010006")
    assert len(p2["redemption"]) == 1
    assert p2["redemption"][0]["rate"] == 0.0
    ev = collect_f10_tier_evidence(
        ["000009"], transport=lambda u, t: (html.encode("utf-8"), 200))
    assert len(ev["items"]) == 2 and not ev["errors"]
    v = validate_tier_manifest(ev)
    assert v["valid"] is True, v["errors"]


def test_list_tier_gap_codes_excludes_terminated(tmp_path):
    db = _create_db(tmp_path / "fund.db")
    codes = list_tier_gap_codes(db)
    assert codes == ["000001", "000002"]
