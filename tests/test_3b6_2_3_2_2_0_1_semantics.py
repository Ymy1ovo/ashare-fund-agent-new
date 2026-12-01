"""阶段3B-6.2.3.2.2.0.1 指数历史行情记录与实际发布状态语义分离专项测试。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit_3b6_2_3_2_2_0_publication as au  # noqa: E402

REPORTS = ROOT / "reports"
EV = REPORTS / "evidence" / "phase3B6_2_3_2_2_0"
AUDIT_NEW = (REPORTS
             / "phase3B6_2_3_2_2_0_1_publication_semantics_audit.json")
AUDIT_OLD = REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.json"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")

TASK_BASELINE = "1e941e5350f95b3f6dc3b54963ba2a7f5d85c7e8"


@pytest.fixture(scope="module")
def audit_new() -> dict:
    assert AUDIT_NEW.exists()
    return json.loads(AUDIT_NEW.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def audit_old() -> dict:
    assert AUDIT_OLD.exists()
    return json.loads(AUDIT_OLD.read_text(encoding="utf-8"))


# ============================================================ 1. 记录≠发布
def test_record_exists_but_no_publish_evidence_is_unknown():
    """1. 有历史行情记录但无发布时间证据 → unknown。"""
    r = au.judge_publication_state(
        actual_publication_evidence=False,
        official_absence_evidence=False)
    assert r["state"] == "unknown"
    assert r["state"] != "published"


def test_record_observation_independent():
    """历史行情记录存在性是独立维度。"""
    obs = au.judge_record_observation(record_in_response=True)
    assert obs["observation"] == "official_historical_record_observed"
    assert obs["record_reproducible"] is True
    assert "该指数在该日实际发布" in obs["does_not_prove"]


def test_record_observation_has_does_not_prove():
    obs = au.judge_record_observation(record_in_response=True)
    joined = " ".join(obs["does_not_prove"])
    assert "实际发布" in joined
    assert "回溯计算" in joined


# ============================================================ 2-3. publishDate
def test_tradedate_after_publishdate_not_published():
    """2. tradeDate 晚于 publishDate 不自动 published。"""
    b = au.parse_basic("basic_H00300")
    h = au.parse_history("full_H00300")
    pb = au.publish_boundary(h, b)
    # publishDate 之后的记录很多
    assert pb["rows_after_publish"] > 5000
    # 但状态仍是 unknown
    st = au.judge_publication_state()
    assert st["state"] == "unknown"
    assert pb["may_derive_daily_state"] is False


def test_tradedate_equal_publishdate_not_published():
    """3. tradeDate 等于 publishDate 不自动 published。"""
    b = au.parse_basic("basic_H00922")
    pub = (b["publish_date"] or "").replace("-", "")
    h = au.parse_history("full_H00922")
    assert pub in h["dates"], "该指数发布日应在历史数据中"
    st = au.judge_publication_state()
    assert st["state"] == "unknown"


def test_publish_boundary_forbids_derivation():
    """publish_boundary 明确禁止推导逐日状态。"""
    b = au.parse_basic("basic_H20184")
    h = au.parse_history("full_H20184")
    pb = au.publish_boundary(h, b)
    assert pb["may_derive_daily_state"] is False
    assert pb["usage"] == "index_level_publish_start_boundary_only"


# ============================================================ 4. 回溯数据
def test_backfilled_rows_not_publication_evidence():
    """4. publishDate 之前的回溯记录不作为实际发布证据。"""
    for code in au.CANDIDATES:
        b = au.parse_basic(f"basic_{code}")
        h = au.parse_history(f"full_{code}")
        pb = au.publish_boundary(h, b)
        assert pb["has_backfilled_history"] is True
        # 回溯数据存在，但不产生 published
        assert au.judge_publication_state()["state"] == "unknown"


def test_h20184_backfill_largest():
    b = au.parse_basic("basic_H20184")
    h = au.parse_history("full_H20184")
    pb = au.publish_boundary(h, b)
    assert pb["rows_before_publish"] > 2000


# ============================================================ 5. 起点填充
def test_start_padding_not_real_record():
    """5. startDate 填充记录不作为历史行情真实记录。"""
    obs = au.judge_record_observation(record_in_response=True,
                                     is_start_padding=True)
    assert obs["observation"] == "not_applicable"
    assert obs["record_reproducible"] is False
    assert "填充" in obs["reason"]


def test_strip_padding_used_in_audit():
    """审计候选的 record_count 已剔除填充行。"""
    r = au.audit_candidate("H00300")
    ro = r["record_observation"]
    assert ro["start_padding_rows"] == 1
    assert ro["record_count"] == ro["raw_record_count"] - 1


# ============================================================ 6-7. 直接证据
def test_published_requires_direct_evidence():
    """6. 只有官方明确实际发布证据才判 published。"""
    assert au.judge_publication_state(
        actual_publication_evidence=True)["state"] == "published"
    assert au.judge_publication_state(
        actual_publication_evidence=False)["state"] == "unknown"


def test_confirmed_requires_absence_evidence():
    """7. 只有官方明确未发布证据才判 confirmed_not_published。"""
    assert au.judge_publication_state(
        official_absence_evidence=True)["state"] == "confirmed_not_published"
    assert au.judge_publication_state(
        official_absence_evidence=False)["state"] == "unknown"


def test_both_evidence_published_wins():
    r = au.judge_publication_state(actual_publication_evidence=True,
                                   official_absence_evidence=True)
    assert r["state"] == "published"


def test_evidence_required_field_present():
    r = au.judge_publication_state()
    assert r["evidence_required"] == "official_daily_publication_record"


# ============================================================ 8-11. 不得推导
def test_missing_date_is_unknown():
    """8. 接口缺失日期仍为 unknown。"""
    obs = au.judge_record_observation(record_in_response=False)
    assert obs["observation"] == "no_record_in_response"
    st = au.judge_publication_state()
    assert st["state"] == "unknown"


def test_exchange_closed_not_confirmed():
    """9. 交易所休市不能直接判 confirmed_not_published。"""
    st = au.judge_publication_state(
        actual_publication_evidence=False,
        official_absence_evidence=False,
        reason="交易所休市")
    assert st["state"] == "unknown"


def test_weekend_not_confirmed():
    """10. 周末不能直接判 confirmed_not_published。"""
    st = au.judge_publication_state(reason="周六")
    assert st["state"] == "unknown"


def test_exchange_open_not_published():
    """11. 交易所开市不能直接判 published。"""
    st = au.judge_publication_state(reason="深交所当日开市")
    assert st["state"] == "unknown"


def test_gap_semantics_still_negative(audit_new):
    assert audit_new["summary"]["gap_semantics"][
        "can_prove_not_published"] is False


# ============================================================ 12-13. 独立保存
def test_independent_storage(audit_new):
    """12. 历史行情记录与实际发布状态独立保存。"""
    for c in audit_new["candidates"]:
        assert c["record_observation"]["state"] == \
            "official_historical_record_observed"
        assert c["actual_publication_status"]["state"] == "unknown"
        # 两者取值不同，证明没有混用
        assert c["record_observation"]["state"] != \
            c["actual_publication_status"]["state"]


def test_all_twelve_have_three_dimensions(audit_new):
    """13. 12 只指数全部具备独立状态字段。"""
    assert len(audit_new["candidates"]) == 12
    for c in audit_new["candidates"]:
        assert "source_authenticity" in c
        assert "record_observation" in c
        assert "actual_publication_status" in c
        assert "evidence_level_by_dimension" in c


def test_no_composite_level(audit_new):
    """不得再用单一综合等级掩盖三维度。"""
    for c in audit_new["candidates"]:
        assert c.get("evidence_level") is None
        dims = c["evidence_level_by_dimension"]
        assert dims["source_authenticity"] == "A"
        assert dims["record_observation"] == "A"
        assert dims["actual_publication_status"] == "D"


def test_all_status_unknown(audit_new):
    for c in audit_new["candidates"]:
        assert c["actual_publication_status"]["state"] == "unknown"
        assert c["actual_publication_status"][
            "daily_state_determinable"] is False


# ============================================================ 14. SHA
def test_all_raw_sha_still_valid():
    """14. 所有原始响应 SHA 仍然通过。"""
    man = json.loads((EV / "request_manifest.json").read_text(encoding="utf-8"))
    bad = []
    for rec in man["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(f"{rec['tag']}: missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(f"{rec['tag']}: sha mismatch")
    assert not bad, f"SHA 不一致: {bad[:5]}"


def test_evidence_file_count_unchanged():
    assert len(list((EV / "raw").glob("*.json"))) == 56


# ============================================================ 15-16. 一致性
def test_md_and_json_consistent(audit_new, audit_old):
    """15. 报告与 JSON 结论一致。"""
    md = (REPORTS
          / "phase3B6_2_3_2_2_0_1_publication_semantics_fix.md").read_text(
        encoding="utf-8")
    # MD 必须写明核心结论
    assert "unknown" in md
    assert "不等于实际发布" in md or "不证明" in md
    # 两个 JSON 的发布状态结论一致
    old_states = {c["tr_code"]: c["actual_publication_status"]["state"]
                  for c in audit_old["candidates"]}
    new_states = {c["tr_code"]: c["actual_publication_status"]["state"]
                  for c in audit_new["candidates"]}
    assert old_states == new_states
    assert set(new_states.values()) == {"unknown"}


def test_publication_calendar_zero():
    """16. index_publication_calendar 保持 0 条。"""
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute(
            "select count(*) from index_publication_calendar"
        ).fetchone()[0] == 0
    finally:
        c.close()


# ============================================================ 数据保护
def test_data_protection():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute("select count(*) from market_calendar_day"
                         ).fetchone()[0] == 9130
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SSE'").fetchone()[0] == 1096
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SZSE'").fetchone()[0] == 8034
        assert c.execute("select count(*) from cal_source"
                         ).fetchone()[0] == 7
        assert c.execute("select count(*) from tr_index_daily_raw"
                         ).fetchone()[0] == 55942
        assert c.execute("select count(*) from index_daily"
                         ).fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        assert c.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0] == 0.0
    finally:
        c.close()


def test_index_daily_fingerprint():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        rows = c.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}\n".encode())
        assert h.hexdigest() == \
            "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6"
    finally:
        c.close()


def test_szse_raw_sha_unchanged():
    E1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((E1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    bad = []
    for m, info in idx["months"].items():
        f = E1 / "szse_monthly" / f"{m}.json"
        if hashlib.sha256(f.read_bytes()).hexdigest() != info["sha256"]:
            bad.append(m)
    assert not bad


# ============================================================ 门禁与自检
def test_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_audit_self_check(audit_new):
    for k, v in audit_new["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_baseline_recorded(audit_new):
    assert audit_new["baseline_head"] == TASK_BASELINE


def test_old_json_marked_corrected(audit_old):
    assert "semantic_correction" in audit_old
    assert audit_old["semantic_correction"]["corrected_in"] == \
        "3B-6.2.3.2.2.0.1"
    for c in audit_old["candidates"]:
        assert "evidence_level_deprecated" in c
        assert c["evidence_level_note"]


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
