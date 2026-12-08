"""阶段3B-6.2.3.4.3.0 15只基金官方基准证据覆盖总审计专项测试。"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_3_0"
MATRIX = EVID / "fund_coverage_matrix.json"
MATRIX_MD = EVID / "fund_coverage_matrix.md"
GAPS = EVID / "evidence_gap_register.json"
GAPS_MD = EVID / "evidence_gap_register.md"
ATTEMPTS = EVID / "source_attempt_summary.json"
PRIORITY_MD = EVID / "priority_recommendation.md"
PROTECT = EVID / "data_protection_report.md"
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
E400 = REPORTS / "evidence" / "phase3B6_2_3_4_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "ba7281273b0f93cae9872922a588de97052b8587"
TARGETS = ["000051", "110020", "161725", "007300", "000478", "000961",
           "050002", "001052", "001548", "110022", "161005", "001938",
           "012346", "012344", "519066"]


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def at():
    return json.loads(ATTEMPTS.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1-2 覆盖
def test_1_fifteen_funds_exact_and_unique(mx):
    """1. 15 只基金完整且无重复。"""
    codes = [r["fund_code"] for r in mx["funds"]]
    assert len(codes) == 15
    assert len(set(codes)) == 15
    assert set(codes) == set(TARGETS)
    assert mx["summary"]["total_funds"] == 15


def test_2_every_fund_traceable(mx):
    """2. 每只基金的证据来源可追溯。"""
    for r in mx["funds"]:
        assert r["fund_name"]
        assert r["manager"]
        assert isinstance(r["official_documents_count"], int)
        assert isinstance(r["unresolved_items"], list)
        assert r["evidence_status"] in mx["evidence_status_enum"]
        if r["official_documents_count"] > 0:
            assert r["source_file_ids"], r["fund_code"]
            assert r["source_file_count"] > 0
        else:
            assert r["source_file_ids"] == []
            assert r["source_file_count"] == 0


# ---------------------------------------------------------------- 3-7 严格区分
def test_3_document_count_is_not_version_count(mx):
    """3. 不把文件数当作版本数。"""
    s = mx["summary"]
    assert s["total_official_documents"] == 208
    assert s["total_canonical_versions"] == 10
    assert s["total_official_documents"] != s["total_canonical_versions"]
    # 每只基金的版本数不得超过文件数
    for r in mx["funds"]:
        assert r["canonical_version_count"] <= r["official_documents_count"], \
            r["fund_code"]
    # 明确存在"多文件同公式"的基金
    multi = [r for r in mx["funds"]
             if r["official_documents_count"] >= 10
             and r["canonical_version_count"] == 1]
    assert multi, "应有 110020/110022/161725 这类多文件单版本基金"


def test_4_no_third_party_as_official(mx):
    """4. 不把第三方来源当成官方来源。

    L1 = 管理人官网原始文件；L2 = 证监会指定信息披露网站（巨潮资讯网）。
    两者都是官方披露渠道，均不属于第三方转载。
    """
    s = mx["summary"]
    assert s["funds_third_party_only"] == 0
    for r in mx["funds"]:
        assert r["evidence_status"] != "third_party_only"
        if r["official_documents_count"] > 0:
            # 有文件的基金必须是官方披露渠道（L1 或 L2）
            assert r["evidence_level"] in ("L1", "L2"), r["fund_code"]
    # 来源源数据核验：不存在 L3 及以下（第三方）等级的文件
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    levels = {o.get("evidence_level")
              for o in doc["document_clause_observations"]}
    assert levels <= {"L1", "L2"}, levels
    # 所有文件发布方必须是官方渠道
    for o in doc["document_clause_observations"]:
        pub = str(o.get("publisher") or "")
        assert any(k in pub for k in
                   ("基金管理", "基金公司", "巨潮资讯", "证监会")), pub


def test_5_partial_not_upgraded_to_complete(mx):
    """5. 不把局部变更当成完整基准。"""
    # 4.4.0.3：001938 已入账为完整官方公式，局部变更不再是终点
    r = [x for x in mx["funds"] if x["fund_code"] == "001938"][0]
    assert r["evidence_status"] == "complete_official_formula"
    assert r["benchmark_formula_complete"] is True
    assert r["element_change_only"] is False
    # 但仍未执行规范化入库、未取得完整历史合同
    assert r["canonical_version_count"] == 0
    assert r["historical_versions_count"] == 0
    assert r["historical_prospectus_available"] is False


def test_6_publish_date_not_effective_date(mx):
    """6. 不将发布日期冒充生效日期。"""
    s = mx["summary"]
    # 有生效日的基金应远少于有文件的基金
    assert s["funds_with_official_documents"] == 8
    assert s["funds_with_effective_date"] <= s["funds_with_official_documents"]
    # 001938 的生效日来自公告正文，不是发布日期
    ev = json.loads((E420 / "benchmark_change_events.json")
                    .read_text(encoding="utf-8"))
    e = [x for x in ev["events"] if x["fund_code"] == "001938"][0]
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    d = [x for x in mf["documents"]
         if x["fund_code"] == "001938"
         and x["document_kind"] == "benchmark_change_notice"][0]
    assert d["announcement_date"] == "2026-10-30"
    assert e["effective_date_from"] == "2026-11-30"
    assert d["announcement_date"] != e["effective_date_from"]


def test_7_unknown_null_not_filled(mx):
    """7. unknown 和 null 没有被擅自填充。"""
    for r in mx["funds"]:
        if r["canonical_version_count"] == 0:
            # 无规范化版本者：除非已取得完整公式（如 001938），
            # 否则公式完整性必须为 False
            if r["benchmark_formula_complete"]:
                assert r["fund_code"] in ("001938", "050002"), \
                    r["fund_code"]
            else:
                assert r["component_weights_complete"] is False, \
                    r["fund_code"]
        if r["official_documents_count"] == 0:
            assert r["benchmark_clause_available"] is False
            assert r["current_contract_available"] is False
            assert r["effective_date_known"] is False
    # 050002：4.5.0 起指数身份已确认，但收益口径仍未知
    r5 = [x for x in mx["funds"] if x["fund_code"] == "050002"][0]
    assert r5["benchmark_index_identity_known"] is True
    assert r5["benchmark_return_type_known"] is False
    # 指数身份已知不代表合同指定了代码
    assert r5.get("contract_specifies_index_code") is False


# ---------------------------------------------------------------- 8-11 保护
def test_8_191_history_sha_unchanged():
    """8. 191 份历史文件 SHA 不变。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_9_12_new_files_sha_unchanged():
    """9. 12 份新增文件 SHA 不变。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


def test_10_seven_versions_unchanged():
    """10. 7 个历史规范化版本不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["document_clause_observations"]) == 191
    codes = sorted({v["fund_code"] for v in doc["canonical_benchmark_versions"]})
    assert codes == ["012346", "110020", "110022", "161005", "161725"]


def test_11_history_event_unchanged():
    """11. 历史事件不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["benchmark_change_events"]) == 1
    e = doc["benchmark_change_events"][0]
    assert e["fund_code"] == "161005"
    assert e["change_fact_verification"] == "change_fact_verified"
    assert e["effective_date_from"] is None


def test_12_db_tables_unchanged(mx):
    """12. 数据库七张保护表不变。"""
    import sqlite3
    expect = {"benchmark_composite": 15,
              "benchmark_composite_component": 34,
              "fund_master": 120,
              "index_daily": 50603,
              "tr_index_daily_raw": 55942,
              "market_calendar_day": 9130,
              "index_publication_calendar": 0}
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        for t, n in expect.items():
            got = conn.execute("select count(*) from %s" % t).fetchone()[0]
            assert got == n, t
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


# ---------------------------------------------------------------- 13-14 一致性
def test_13_manifest_and_report_consistent(mx, gp):
    """13. Manifest 与报告统计一致。"""
    s = mx["summary"]
    # JSON 与 Markdown 的基金数一致
    md = MATRIX_MD.read_text(encoding="utf-8")
    assert "15只基金" in md or "15 只" in md
    for r in mx["funds"]:
        assert r["fund_code"] in md, r["fund_code"]
    # 缺口 JSON 与 Markdown 一致
    gmd = GAPS_MD.read_text(encoding="utf-8")
    assert s["gap_count"] == len(gp["gaps"])
    for g in gp["gaps"]:
        assert g["gap_id"] in gmd, g["gap_id"]
    # 状态分布之和等于总数
    assert sum(s["evidence_status_distribution"].values()) == 15
    # 优先级分布之和等于缺口总数
    assert sum(s["gap_priority_distribution"].values()) == s["gap_count"]


def test_14_all_funds_have_status(mx):
    """14. 所有 15 只基金都有明确的证据状态。"""
    for r in mx["funds"]:
        assert r["evidence_status"]
        assert r["evidence_status"] in mx["evidence_status_enum"]
    # 状态必须由明细支撑
    for r in mx["funds"]:
        if r["evidence_status"] == "complete_official_formula":
            assert r["benchmark_formula_complete"] is True
            assert r["benchmark_clause_available"] is True
        if r["evidence_status"] == "no_official_evidence":
            assert r["official_documents_count"] == 0


def test_14b_priority_basis_present(gp):
    """每个缺口必须有优先级依据，不得空泛。"""
    for g in gp["gaps"]:
        assert g["priority"] in ("P0", "P1", "P2", "P3")
        assert len(g["priority_basis"]) >= 20, g["gap_id"]
        assert g["impact_on_reproduction"]
        assert g["estimated_cost"]
        assert g["bias_risk"]
        assert isinstance(g["officially_solvable"], bool)


def test_14c_source_attempts_cover_all(mx, at):
    """来源尝试汇总覆盖全部 15 只，失败原因明确。"""
    assert len(at["funds"]) == 15
    codes = {f["fund_code"] for f in at["funds"]}
    assert codes == set(TARGETS)
    for f in at["funds"]:
        assert f["attempts"]
        for a in f["attempts"]:
            assert a["channel"]
            assert a["outcome"]
            if a["outcome"] in ("failed", "not_applicable"):
                assert a.get("failure_reason"), (f["fund_code"], a["channel"])


def test_14d_all_deliverables_exist():
    for p in (MATRIX, MATRIX_MD, GAPS, GAPS_MD, ATTEMPTS, PRIORITY_MD,
              PROTECT):
        assert p.exists(), p.name
        assert p.stat().st_size > 0


# ---------------------------------------------------------------- 15 反假通过
def test_15_no_vacuous_assertion():
    """15. 不存在恒真断言。"""
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_15b_no_empty_collection_pass(mx, gp, at):
    """15b. 关键集合非空，避免空集合假通过。"""
    assert len(mx["funds"]) == 15
    assert len(gp["gaps"]) >= 8
    assert len(at["funds"]) == 15
    assert len(mx["evidence_status_enum"]) == 6
    assert mx["input_head"] == INPUT_HEAD


def test_15c_stats_dynamically_recomputed(mx, gp):
    """15c. 统计由明细复算，不得硬编码。"""
    s = mx["summary"]
    recomputed = {
        "total_funds": len(mx["funds"]),
        "funds_with_official_documents":
            sum(1 for r in mx["funds"] if r["official_documents_count"] > 0),
        "funds_without_official_documents":
            sum(1 for r in mx["funds"] if r["official_documents_count"] == 0),
        "total_official_documents":
            sum(r["official_documents_count"] for r in mx["funds"]),
        "total_canonical_versions":
            sum(r["canonical_version_count"] for r in mx["funds"]),
        "gap_count": len(gp["gaps"]),
    }
    for k, v in recomputed.items():
        assert s[k] == v, k
    for k in ("P0", "P1", "P2", "P3"):
        got = s["gap_priority_distribution"].get(k, 0)
        want = sum(1 for g in gp["gaps"] if g["priority"] == k)
        assert got == want, k


def test_15d_image_review_matches_source(mx):
    """人工看图数量必须与 4.1.0 源数据一致。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    NEED = ("review_required", "ocr_unavailable")
    src = [o for o in doc["document_clause_observations"]
           if any(k in _st(o) for k in NEED)]
    assert len(src) == 15
    assert mx["summary"]["files_requiring_manual_image_review"] == len(src)
    src_codes = {o["fund_code"] for o in src}
    got_codes = {r["fund_code"] for r in mx["funds"]
                 if r["image_manual_review_required"]}
    assert got_codes == src_codes
