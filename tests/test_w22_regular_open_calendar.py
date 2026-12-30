"""W22 定期开放基金开放/封闭期日历与封闭期赎回费口径专项测试。"""
from __future__ import annotations

import copy
import hashlib
import json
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
from app.fund.migration_w22 import ensure_w22_schema  # noqa: E402
from app.fund.regular_open_backfill import (  # noqa: E402
    apply_regular_open_backfill, plan_regular_open_backfill,
    validate_regular_open_manifest,
)
from app.fund_research_workbench.data_access_ro import database_path  # noqa: E402
from app.fund_backtest import (  # noqa: E402
    FeeTier, FundBacktestConfig, FundBacktestEngine, FundRuleError, FundRuleSpec,
    OpenClosedPeriod, OrderRequest, closed_period_full_held,
    normalize_open_closed_periods, resolve_redeem_fee,
)
from app.fund_backtest.adapter import (  # noqa: E402
    build_rule_from_db, load_fund_fee_tiers, load_open_closed_periods,
    run_fund_backtest_from_db,
)

DAYS = [f"2024-01-{d:02d}" for d in range(1, 21)]
NAVS = {d: round(2.0 + 0.01 * i, 6) for i, d in enumerate(DAYS)}
PERIODS = [
    {"period_kind": "closed", "start_date": "2024-01-01", "end_date": "2024-01-05"},
    {"period_kind": "open", "start_date": "2024-01-06", "end_date": "2024-01-10"},
    {"period_kind": "closed", "start_date": "2024-01-11", "end_date": "2024-01-15"},
    {"period_kind": "open", "start_date": "2024-01-16", "end_date": "2024-01-20"},
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rule(*, basis: str = "closed_period", periods=None, redeem=None,
          purchase_rate: float = 0.0) -> FundRuleSpec:
    if redeem is None:
        redeem = (
            FeeTier(tier_order=0, rate=0.015, closed_period_full=False, source="test"),
            FeeTier(tier_order=1, rate=0.0, closed_period_full=True, source="test"),
        )
    return FundRuleSpec(
        fund_code="000001", purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=purchase_rate),),
        redeem_fee_tiers=redeem,
        open_closed_periods=tuple(periods if periods is not None else PERIODS),
        redeem_fee_basis=basis,
    )


def _rule_from_fields(**kw) -> FundRuleSpec:
    base = dict(
        fund_code="000001", purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=0.0),),
        redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, closed_period_full=False),
            FeeTier(tier_order=1, rate=0.0, closed_period_full=True),
        ),
        redeem_fee_basis="closed_period",
        open_closed_periods=PERIODS,
    )
    base.update(kw)
    return FundRuleSpec(**base)


def _navs():
    return {"000001": dict(NAVS)}


# ================================================================ 1. 迁移
def test_w22_migration_creates_table_and_column_idempotent(tmp_path):
    db = tmp_path / "w22_schema.db"
    ensure_fund_schema(db)
    con = sqlite3.connect(db)
    try:
        names = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "fund_open_closed_periods" in names
        idx = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
        assert "idx_fund_ocp_share_kind" in idx and "idx_fund_ocp_dates" in idx
        cols = {r[1] for r in con.execute("PRAGMA table_info(fund_fee_rules)")}
        assert "closed_period_full" in cols
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()
    again = ensure_w22_schema(db)
    assert again["exists"] is True and again["created"] is False
    assert again["fund_fee_rules_added_columns"] == []

    # 旧库仅有 fund_fee_rules 无 closed_period_full：幂等补列一次
    old = tmp_path / "old.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE fund_fee_rules (fee_rule_id INTEGER PRIMARY KEY, rate REAL)")
    con.commit()
    con.close()
    first = ensure_w22_schema(old)
    assert first["created"] is True and first["fund_fee_rules_added_columns"] == ["closed_period_full"]
    second = ensure_w22_schema(old)
    assert second["fund_fee_rules_added_columns"] == []


# ================================================================ 2. 纯模型与引擎
def test_open_closed_period_and_rule_spec_validation():
    with pytest.raises(FundRuleError):
        OpenClosedPeriod("bad", "2024-01-01", "2024-01-02")
    with pytest.raises(FundRuleError):
        OpenClosedPeriod("open", "2024-01-03", "2024-01-02")
    with pytest.raises(FundRuleError):
        OpenClosedPeriod("open", "2024-01-01", "bad")
    # 重叠/空档/同类型相邻均拒绝
    with pytest.raises(FundRuleError):
        normalize_open_closed_periods([
            {"period_kind": "closed", "start_date": "2024-01-01", "end_date": "2024-01-05"},
            {"period_kind": "open", "start_date": "2024-01-05", "end_date": "2024-01-10"}])
    with pytest.raises(FundRuleError):
        normalize_open_closed_periods([
            {"period_kind": "closed", "start_date": "2024-01-01", "end_date": "2024-01-05"},
            {"period_kind": "open", "start_date": "2024-01-07", "end_date": "2024-01-10"}])
    with pytest.raises(FundRuleError):
        normalize_open_closed_periods([
            {"period_kind": "closed", "start_date": "2024-01-01", "end_date": "2024-01-05"},
            {"period_kind": "closed", "start_date": "2024-01-06", "end_date": "2024-01-10"}])
    ps = normalize_open_closed_periods(PERIODS)
    assert len(ps) == 4
    # closed_period_full 与 holding_days 互斥
    with pytest.raises(FundRuleError):
        FeeTier(tier_order=0, rate=0.01, closed_period_full=True, holding_days_min=0)
    with pytest.raises(FundRuleError):
        FeeTier(tier_order=0, rate=0.01, closed_period_full="yes")  # type: ignore[arg-type]

    r = _rule_from_fields()
    assert r.redeem_fee_basis == "closed_period" and len(r.open_closed_periods) == 4
    # holding_days 基准不得带 closed_period_full 档
    with pytest.raises(FundRuleError):
        _rule_from_fields(redeem_fee_basis="holding_days")
    # closed_period 基准必须带日历与完整两档
    with pytest.raises(FundRuleError):
        _rule_from_fields(open_closed_periods=())
    with pytest.raises(FundRuleError):
        _rule_from_fields(redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, closed_period_full=False),))
    with pytest.raises(FundRuleError):
        _rule_from_fields(redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, holding_days_min=0, holding_days_max=7),))
    with pytest.raises(FundRuleError):
        _rule_from_fields(redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, closed_period_full=False),
            FeeTier(tier_order=1, rate=0.01, closed_period_full=True),
            FeeTier(tier_order=2, rate=0.0, holding_days_min=365),
        ))
    # 纯函数：FIFO 跨完整封闭期判定
    assert closed_period_full_held(ps, "2024-01-07", "2024-01-10") is False
    assert closed_period_full_held(ps, "2024-01-10", "2024-01-16") is True
    assert closed_period_full_held(ps, "2024-01-07", "2024-01-17") is True
    # closed_period 基准必须传 bool；holding_days 基准拒绝该参数
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(30, 100.0, 2.0, r, full_closed_period=None)
    hd_rule = FundRuleSpec(
        fund_code="000001", purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(FeeTier(tier_order=0, rate=0.0),),
        redeem_fee_tiers=(FeeTier(tier_order=0, rate=0.0, holding_days_min=0,
                                  holding_days_max=None),))
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(30, 100.0, 2.0, hd_rule, full_closed_period=False)


def test_pure_engine_window_gating_and_closed_period_fees():
    rule = _rule()
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1], initial_cash=10000.0)
    orders = [
        OrderRequest("buy-closed", "000001", "purchase", "2024-01-03", amount=1000.0),
        OrderRequest("buy-1", "000001", "purchase", "2024-01-07", amount=3000.0),
        OrderRequest("redeem-same-open", "000001", "redeem", "2024-01-10", shares=100.0),
        OrderRequest("redeem-closed", "000001", "redeem", "2024-01-12", shares=100.0),
    ]
    result = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders)
    assert result.final_reconcile["ok"] is True
    rej = {r["order_id"]: r for r in result.rejected_orders}
    assert set(rej) == {"buy-closed", "redeem-closed"}
    assert "封闭期" in rej["buy-closed"]["reason"]
    assert "封闭期" in rej["redeem-closed"]["reason"]
    # 交易日期不在已登记日历覆盖范围：fail-closed 拒绝
    rule_short = _rule_from_fields(open_closed_periods=PERIODS[:3])
    out = FundBacktestEngine(cfg, {"000001": rule_short}, DAYS, _navs()).run([
        OrderRequest("buy-outside-calendar", "000001", "purchase", "2024-01-17", amount=1000.0),
    ])
    assert len(out.rejected_orders) == 1
    assert "覆盖范围" in out.rejected_orders[0]["reason"]
    assert [c.order_id for c in result.confirmations] == ["buy-1", "redeem-same-open"]
    scan = result.confirmations[1].lot_consumptions[0]
    assert scan["closed_period_full"] is False
    assert scan["fee_rate"] == pytest.approx(0.015)
    assert result.total_fees_paid > 0

    # 跨完整封闭期后赎回：费率 0
    result2 = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run([
        OrderRequest("buy-1", "000001", "purchase", "2024-01-07", amount=3000.0),
        OrderRequest("redeem-cross", "000001", "redeem", "2024-01-17", shares=100.0),
    ])
    assert result2.final_reconcile["ok"] is True
    conf = [c for c in result2.confirmations if c.order_id == "redeem-cross"][0]
    cons = conf.lot_consumptions[0]
    assert cons["closed_period_full"] is True and cons["fee_rate"] == pytest.approx(0.0)
    assert result2.total_fees_paid == pytest.approx(0.0)

    # FIFO 混合：同一赎回含满封闭期（旧批次 0%）与不满封闭期（新批次 1.5%）
    orders3 = [
        OrderRequest("buy-old", "000001", "purchase", "2024-01-07", amount=1000.0),
        OrderRequest("buy-new", "000001", "purchase", "2024-01-16", amount=1000.0),
        OrderRequest("redeem-mix", "000001", "redeem", "2024-01-18", shares=500.0),
    ]
    result3 = FundBacktestEngine(cfg, {"000001": rule}, DAYS, _navs()).run(orders3)
    assert result3.final_reconcile["ok"] is True
    mix = [c for c in result3.confirmations if c.order_id == "redeem-mix"][0]
    assert len(mix.lot_consumptions) == 2
    old_c, new_c = mix.lot_consumptions
    assert old_c["closed_period_full"] is True and old_c["fee_rate"] == pytest.approx(0.0)
    assert new_c["closed_period_full"] is False and new_c["fee_rate"] == pytest.approx(0.015)
    assert mix.fee.fee_amount == pytest.approx(new_c["fee_amount"])


# ================================================================ 3. 清单、回填、适配器
def _evidence_dir(tmp_path: Path) -> tuple[Path, dict]:
    ev = tmp_path / "ev"
    texts = ev / "texts"
    texts.mkdir(parents=True)
    text = (
        "=== PAGE 1 ===\n"
        "基金合同生效日为2024年1月1日。第一个开放期为2024年1月6日至2024年1月10日，"
        "仅开放场外申购赎回。\n\n"
        "=== PAGE 2 ===\n"
        "申购费率：M<100万1.50%，100万≤M<500万1.00%，M≥500万每笔1000元。"
        "赎回费率：持有不满一个封闭期1.50%，持有满一个封闭期0。"
        "第二个开放期为2024年1月16日至2024年1月20日。\n"
    )
    tp = texts / "sample.txt"
    tp.write_text(text, encoding="utf-8", newline="\n")
    tsha = hashlib.sha256(tp.read_bytes()).hexdigest()
    manifest = {
        "phase": "W22",
        "generated_at": "2026-12-30T10:00:00+08:00",
        "research_only": True,
        "is_formal_advice": False,
        "allowed_sources": {
            "csrc.eid.official_pdf": {
                "domains": ["eid.csrc.gov.cn"],
                "source_name": "中国证监会资本市场统一信息披露平台（CSRC EID）官方 PDF",
            }
        },
        "rules": [{
            "share_class_code": "000001",
            "fund_code": "000001",
            "source": "csrc.eid.official_pdf",
            "source_name": "中国证监会资本市场统一信息披露平台（CSRC EID）官方 PDF",
            "source_url": "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid=1",
            "evidence_level": "A",
            "announcement_id": "CSRC-EID-1",
            "documents": [{
                "label": "sample_doc",
                "title": "测试定期开放基金招募说明书/公告",
                "doc_date": "2024-01-01",
                "kind": "csrc_eid_prospectus_update",
                "source_url": "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid=1",
                "pdf_bytes": 12345,
                "page_count": 2,
                "pdf_sha256": "a" * 64,
                "text_file": "texts/sample.txt",
                "text_sha256": tsha,
                "quotes": [
                    {"page": 1, "quote_flat": "第一个开放期为2024年1月6日至2024年1月10日"},
                    {"page": 2, "quote_flat": "持有不满一个封闭期1.50%，持有满一个封闭期0"},
                ],
            }],
            "periods": [
                {"period_kind": "closed", "start_date": "2024-01-01", "end_date": "2024-01-05",
                 "announcement_id": "CSRC-EID-1", "announcement_date": "2024-01-01",
                 "clause_quote": "首个封闭期自合同生效日至首个开放期首日（不含）",
                 "derivation_note": "按合同定义由生效日 2024-01-01 与首开放期 2024-01-06 推出"},
                {"period_kind": "open", "start_date": "2024-01-06", "end_date": "2024-01-10",
                 "announcement_id": "CSRC-EID-1", "announcement_date": "2024-01-01",
                 "doc_label": "sample_doc",
                 "clause_quote": "第一个开放期为2024年1月6日至2024年1月10日"},
                {"period_kind": "closed", "start_date": "2024-01-11", "end_date": "2024-01-15",
                 "announcement_id": "CSRC-EID-1", "announcement_date": "2024-01-01",
                 "clause_quote": "相邻两个开放期之间为封闭期",
                 "derivation_note": "首开放期结束次日 2024-01-11 至第二开放期首日前一日 2024-01-15"},
                {"period_kind": "open", "start_date": "2024-01-16", "end_date": "2024-01-20",
                 "announcement_id": "CSRC-EID-1", "announcement_date": "2024-01-01",
                 "doc_label": "sample_doc",
                 "clause_quote": "第二个开放期为2024年1月16日至2024年1月20日"},
            ],
            "purchase_tiers": [
                {"tier_order": 0, "lower_bound": 0.0, "upper_bound": 1000000.0, "rate": 0.015},
                {"tier_order": 1, "lower_bound": 1000000.0, "upper_bound": 5000000.0, "rate": 0.01},
            ],
            "redemption_tiers": [
                {"tier_order": 0, "closed_period_full": False, "rate": 0.015},
                {"tier_order": 1, "closed_period_full": True, "rate": 0.0},
            ],
            "detail": {
                "basis": "prospectus_closed_period_redemption_schedule",
                "disclaimer": "本测试清单仅用于研究沙盒，不构成正式投资建议。",
                "effective_from": None,
                "effective_to": None,
                "fixed_fee_tiers": [
                    {"lower_bound": 5000000.0, "amount_yuan": 1000.0, "unit": "每笔"}
                ],
            },
        }],
    }
    return ev, manifest


def _make_w22_db(tmp_path: Path, name: str = "w22.db") -> Path:
    db = tmp_path / name
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    with sqlite3.connect(db) as con:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute(
            "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
            "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?)",
            (1, "000001", "测试定期开放基金", "terminated", "test", "2024-01-01T00:00:00"))
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, share_class_type, is_primary, min_purchase, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (501, 1, "000001", "测试定期开放基金", "plain", 1, 10.0, "test", "2024-01-01T00:00:00"))
        for d, nav in NAVS.items():
            con.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, unit_nav, "
                "nav_status, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                (501, d, "net_value", nav, "normal", "test", "2024-01-01T00:00:00"))
    return db


def test_manifest_validation_and_tamper_rejection(tmp_path):
    ev, manifest = _evidence_dir(tmp_path)
    v = validate_regular_open_manifest(manifest, base_dir=ev)
    assert v["valid"] is True, v["errors"]
    assert len(v["items"]) == 1 and len(v["items"][0]["periods"]) == 4
    assert len(v["items"][0]["fee_rows"]) == 4

    def bad_case(mutate):
        bad = copy.deepcopy(manifest)
        mutate(bad)
        return validate_regular_open_manifest(bad, base_dir=ev)["valid"]
    assert bad_case(lambda m: m.update(phase="W19")) is False
    assert bad_case(lambda m: m.update(research_only=False)) is False
    assert bad_case(lambda m: m["rules"][0].update(source_url="https://evil.com/x.pdf")) is False
    assert bad_case(lambda m: m["rules"][0]["documents"][0].update(pdf_sha256="not-a-sha")) is False
    assert bad_case(lambda m: m["rules"][0]["documents"][0]["quotes"][0].update(page=9)) is False
    assert bad_case(lambda m: m["rules"][0]["documents"][0]["quotes"][0].update(
        quote_flat="不存在的条款")) is False
    assert bad_case(lambda m: m["rules"][0]["documents"][0].update(text_sha256="0" * 64)) is False
    assert bad_case(lambda m: m["rules"][0]["periods"][1].update(start_date="2024-01-04")) is False
    assert bad_case(lambda m: m["rules"][0]["periods"][1].update(clause_quote="")) is False
    assert bad_case(lambda m: m["rules"][0]["periods"][1].pop("doc_label")) is False
    assert bad_case(lambda m: m["rules"][0]["redemption_tiers"][1].update(
        closed_period_full=False)) is False
    assert bad_case(lambda m: m["rules"][0]["purchase_tiers"].pop()) is False  # 末档 finite 缺固定档
    assert bad_case(lambda m: m["rules"][0]["detail"].update(effective_from="2024-01-01")) is False
    assert bad_case(lambda m: m["rules"][0]["detail"].update(disclaimer="x")) is False
    assert bad_case(lambda m: m["rules"].append(copy.deepcopy(m["rules"][0]))) is False


def test_backfill_dryrun_apply_backup_idempotent_conflict_and_adapter(tmp_path):
    ev, manifest = _evidence_dir(tmp_path)
    db = _make_w22_db(tmp_path)
    before = _sha(db)

    plan = plan_regular_open_backfill(db, manifest, evidence_base_dir=ev)
    assert plan["status"] == "ok" and plan["summary"] == {
        "planned_insert_periods": 4, "planned_insert_fee_rows": 4,
        "skip_existing_periods": 0, "skip_existing_fee_rows": 0, "conflict": 0}
    dry = apply_regular_open_backfill(
        db, manifest, evidence_base_dir=ev, backup_dir=tmp_path / "backups", apply=False)
    assert dry["applied"] is False and dry["inserted_periods"] == 0
    assert _sha(db) == before

    res = apply_regular_open_backfill(
        db, manifest, evidence_base_dir=ev, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w22_test")
    assert res["status"] == "ok" and res["applied"] is True
    assert res["inserted_periods"] == 4 and res["inserted_fee_rows"] == 4
    assert res["backup_sha256"] == before
    assert Path(res["backup_path"]).is_file() and _sha(Path(res["backup_path"])) == before
    assert res["db_before"]["integrity_check"] == "ok" and res["db_before"]["fk_violations"] == 0
    assert res["db_after"]["integrity_check"] == "ok" and res["db_after"]["fk_violations"] == 0
    assert res["after_summary"]["planned_insert_periods"] == 0
    assert res["after_summary"]["skip_existing_periods"] == 4
    assert res["after_summary"]["planned_insert_fee_rows"] == 0
    assert res["after_summary"]["skip_existing_fee_rows"] == 4

    mid = _sha(db)
    res2 = apply_regular_open_backfill(
        db, manifest, evidence_base_dir=ev, backup_dir=tmp_path / "backups",
        apply=True, backup_prefix="fund_agent.backup_w22_test")
    assert res2["inserted_periods"] == 0 and res2["inserted_fee_rows"] == 0
    assert res2["backup_path"] is None and _sha(db) == mid

    # 适配器只读读取并与引擎端到端串联
    rule = build_rule_from_db(db, "000001")
    assert rule.redeem_fee_basis == "closed_period"
    assert len(rule.open_closed_periods) == 4
    assert [t.closed_period_full for t in rule.redeem_fee_tiers] == [False, True]
    assert len(load_open_closed_periods(db, "000001")) == 4
    purchase, redeem = load_fund_fee_tiers(db, "000001")
    assert len(purchase) == 2 and len(redeem) == 2
    assert _sha(db) == mid
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1], initial_cash=5000.0)
    orders = [
        OrderRequest("buy-open", "000001", "purchase", "2024-01-07", amount=1000.0),
        OrderRequest("buy-closed", "000001", "purchase", "2024-01-03", amount=1000.0),
        OrderRequest("redeem-cross", "000001", "redeem", "2024-01-17", shares=10.0),
    ]
    result, summary = run_fund_backtest_from_db(db, cfg, "000001", orders)
    assert summary.all_reconcile_ok is True
    assert summary.redeem_count == 1 and summary.rejected_count == 1
    assert summary.redeem_fees_paid == pytest.approx(0.0)
    assert "封闭期" in result.rejected_orders[0]["reason"]
    assert _sha(db) == mid

    # 冲突 fail-closed 不覆盖
    with sqlite3.connect(db) as con:
        con.execute("UPDATE fund_open_closed_periods SET end_date='2024-01-04' "
                    "WHERE period_kind='closed' AND start_date='2024-01-01'")
    csha = _sha(db)
    cplan = plan_regular_open_backfill(db, manifest, evidence_base_dir=ev)
    assert cplan["status"] == "conflict" and cplan["summary"]["conflict"] >= 1
    cres = apply_regular_open_backfill(
        db, manifest, evidence_base_dir=ev, backup_dir=tmp_path / "backups", apply=True)
    assert cres["status"] == "conflict" and cres["applied"] is False and _sha(db) == csha


def test_backfill_missing_share_and_fund_mismatch_conflict(tmp_path):
    ev, manifest = _evidence_dir(tmp_path)
    db = _make_w22_db(tmp_path)
    bad = copy.deepcopy(manifest)
    bad["rules"][0]["share_class_code"] = "999999"
    assert plan_regular_open_backfill(db, bad, evidence_base_dir=ev)["status"] == "conflict"
    bad2 = copy.deepcopy(manifest)
    bad2["rules"][0]["fund_code"] = "000002"
    plan = plan_regular_open_backfill(db, bad2, evidence_base_dir=ev)
    assert plan["status"] == "conflict"
    assert any(a.get("reason") == "fund_code_mismatch" for a in plan["actions"])


# ================================================================ 4. 正式库只读守卫
def test_live_db_w22_schema_ready_and_501055_still_gap():
    live = Path(database_path())
    before = _sha(live)
    con = sqlite3.connect("file:" + live.as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        names = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "fund_open_closed_periods" in names
        cols = {r[1] for r in con.execute("PRAGMA table_info(fund_fee_rules)")}
        assert "closed_period_full" in cols
        assert con.execute("SELECT COUNT(*) FROM fund_open_closed_periods").fetchone()[0] == 0
        rows = con.execute(
            "SELECT r.fee_type FROM fund_fee_rules r "
            "JOIN fund_share_classes sc ON sc.share_class_id=r.share_class_id "
            "WHERE sc.share_class_code='501055' AND r.fee_type IN ('purchase','redemption')"
        ).fetchall()
        assert rows == []
        # 501055 既有管理/托管/销售服务费不受影响
        types = [r[0] for r in con.execute(
            "SELECT r.fee_type FROM fund_fee_rules r "
            "JOIN fund_share_classes sc ON sc.share_class_id=r.share_class_id "
            "WHERE sc.share_class_code='501055' ORDER BY r.fee_type")]
        assert types == ["custody", "management", "sales_service"]
    finally:
        con.close()
    assert _sha(live) == before
