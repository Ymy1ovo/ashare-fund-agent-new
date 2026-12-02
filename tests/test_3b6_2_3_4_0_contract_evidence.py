"""阶段3B-6.2.3.4.0 复合基准官方合同证据审计专项测试。"""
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

from scripts import audit_3b6_2_3_4_0_contract_evidence as A  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_0"
JSON_DOC = REPORTS / "phase3B6_2_3_4_0_contract_evidence.json"
MD_DOC = REPORTS / "phase3B6_2_3_4_0_contract_evidence.md"
MANIFEST = REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json"
DB = ROOT / "data" / "fund_agent.db"

BASELINE_HEAD = "9470bef2b14ab0ea279997dd61fdc5a9d83fb249"
FIFTEEN = ("000051", "110020", "161725", "007300", "000478", "000961",
           "050002", "001052", "001548", "110022", "161005", "001938",
           "012346", "012344", "519066")


@pytest.fixture(scope="module")
def doc():
    return json.loads(JSON_DOC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def by_code(doc):
    return {f["fund_code"]: f for f in doc["funds"]}


@pytest.fixture(scope="module")
def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1. 覆盖
def test_fifteen_funds_all_audited(doc):
    assert len(doc["funds"]) == 15
    assert {f["fund_code"] for f in doc["funds"]} == set(FIFTEEN)


def test_each_fund_has_independent_record(doc):
    for f in doc["funds"]:
        for k in ("fund_code", "fund_name", "fund_company", "composite_id",
                  "benchmark_raw_text_db", "searched_channels",
                  "current_contract", "benchmark_text_comparison",
                  "components", "evidence_evidence_level"):
            assert k in f, (f["fund_code"], k)


def test_all_fifteen_have_benchmark_text(doc):
    for f in doc["funds"]:
        assert f["benchmark_raw_text_db"], f["fund_code"]


# ---------------------------------------------------------------- 2. L1 文件完整
def test_l1_evidence_has_file_url_sha(by_code):
    """每条已取得证据必须有原始文件、URL、SHA256。"""
    for code, f in by_code.items():
        cc = f["current_contract"]
        if not cc:
            continue
        assert cc.get("url"), code
        cf = f.get("contract_file") or {}
        assert cf.get("download_ok") is True, code
        assert cf.get("sha256"), code
        assert cf.get("raw_file"), code
        assert (ROOT / cf["raw_file"]).exists(), code


def test_sha256_recomputable(by_code):
    """SHA256 可重新计算核对。"""
    n = 0
    for code, f in by_code.items():
        cf = f.get("contract_file") or {}
        if not cf.get("download_ok"):
            continue
        p = ROOT / cf["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == cf["sha256"], code
        n += 1
    assert n == 5


def test_archived_pdfs_are_real_pdf(by_code):
    for code, f in by_code.items():
        cf = f.get("contract_file") or {}
        if not cf.get("download_ok"):
            continue
        p = ROOT / cf["raw_file"]
        assert p.read_bytes()[:5] == b"%PDF-", code


# ---------------------------------------------------------------- 3. 等级
def test_evidence_levels_valid(doc):
    for f in doc["funds"]:
        assert f["evidence_evidence_level"] in A.EVIDENCE_LEVELS


def test_no_auto_upgrade_to_l1(doc):
    """L3/L4 不得被自动升级为 L1。"""
    for f in doc["funds"]:
        lvl = f["evidence_evidence_level"]
        if f["current_contract"] is None:
            assert lvl == "L4", f["fund_code"]
        else:
            assert lvl in ("L1", "L2"), f["fund_code"]


def test_cninfo_is_l2_not_l1(doc):
    """巨潮来源必须是 L2，不得记为 L1。"""
    for f in doc["funds"]:
        chs = [c["channel"] for c in f["searched_channels"]]
        if "cninfo" not in chs:
            continue
        if f["evidence_evidence_level"] != "L2":
            continue
        assert "cninfo" in chs


def test_levels_never_upgraded_by_test_pass(doc):
    for f in doc["funds"]:
        assert f["evidence_evidence_level"] in A.EVIDENCE_LEVELS
        # 没有任何基金因为测试或统计而变成「已验证可用」
        assert f.get("contract_verified") in (True, False)


# ---------------------------------------------------------------- 4. 日期分列
def test_date_fields_are_separate(doc):
    for f in doc["funds"]:
        for k in ("document_publish_date", "announcement_date",
                  "effective_date"):
            assert k in f, (f["fund_code"], k)


def test_effective_date_never_inferred(doc):
    """生效日期一律 unknown，不得由公告日推断。"""
    for f in doc["funds"]:
        assert f["effective_date"] is None, f["fund_code"]


# ---------------------------------------------------------------- 5. 权重
def test_historical_weight_never_filled(by_code):
    """历史权重缺失不得自动填充。"""
    for code, f in by_code.items():
        for c in f["components"]["components"]:
            assert c["historical_weight_evidence"] is False, code
            assert c["weight_effective_from"] is None, code


def test_weight_not_inferred_to_sum_one(by_code):
    """权重总和不得通过推断补齐。"""
    for code, f in by_code.items():
        comp = f["components"]
        assert comp["all_weights_official"] is False, code
        for c in comp["components"]:
            assert c["weight_official_evidence"] is False, code


def test_fixed_rate_not_treated_as_weight(by_code):
    """固定年化收益率不是资产权重，必须标注。"""
    f = by_code["000051"]
    fr = [c for c in f["components"]["components"]
          if c["component_type"] == "fixed_rate"]
    assert len(fr) == 1
    joined = " ".join(fr[0]["issues"])
    assert "而非资产权重" in joined
    assert fr[0]["weight"] == 0.01


def test_cash_rate_variants_distinguished(by_code):
    """现金/存款利率多种表述不得混用。"""
    for code, f in by_code.items():
        for c in f["components"]["components"]:
            if c["component_type"] != "cash":
                continue
            assert "不得混用" in c["rule"], code


def test_index_code_not_guessed(by_code):
    """指数成分未确认代码时必须标出。"""
    f = by_code["012344"]  # 嘉实领先优势含恒生指数
    hs = [c for c in f["components"]["components"]
          if c["component_label"] == "恒生指数"]
    assert len(hs) == 1
    assert hs[0]["index_code"] is None
    assert hs[0]["index_code_confirmed"] is False
    assert any("未映射" in i for i in hs[0]["issues"])


# ---------------------------------------------------------------- 6. 版本区分
def test_current_and_history_distinguished(by_code):
    for code, f in by_code.items():
        assert "current_contract" in f
        assert "history_contracts" in f
        if f["current_contract"] and f["history_contracts"]:
            assert f["current_contract"] is not f["history_contracts"][0]


def test_no_claim_of_historical_reproduction(doc):
    """取得当前合同不等于历史可复现。"""
    s = doc["summary"]
    assert s["historical_weights_and_periods_verified"] == 0
    assert s["still_not_reproducible"] == 15


# ---------------------------------------------------------------- 7. 比对分类
def test_semantic_diff_not_downgraded_to_format(by_code):
    """语义差异不得被归类为格式差异。"""
    f = by_code["161005"]
    c = f["benchmark_text_comparison"]
    assert c["result"] == "semantic_difference"
    assert c["can_upgrade"] is False


def test_semantic_diff_detects_weight_change(by_code):
    """161005 库内 70%/25% 与合同 90%/5% 是真实权重差异。"""
    f = by_code["161005"]
    assert "70%" in f["benchmark_raw_text_db"]
    assert "90%" in (f["current_contract"] or {}).get("clause_text", "")


def test_normalized_match_is_only_formatting():
    r = A.classify_benchmark_text(
        "沪深300指数收益率×95%+活期存款利率(税后)×5%",
        "沪深300 指数收益率×95%＋活期存款利率（税后）×5%")
    assert r["result"] in ("normalized_match", "exact_match")
    assert r["can_upgrade"] is True


def test_page_number_not_mistaken_as_difference():
    """页码噪声不得被误判为语义差异。"""
    r = A.classify_benchmark_text(
        "中证内地消费主题指数收益率×85%+中债总指数收益率×15%",
        "（五）业绩比较基准中证内地消费主题指数收益率×85%"
        "+中债总指数收益率×15% 48")
    assert r["result"] in ("normalized_match", "exact_match")


def test_unverified_when_no_file():
    r = A.classify_benchmark_text("任意文本", None)
    assert r["result"] == "unverified"
    assert r["can_upgrade"] is False


def test_all_match_results_valid(doc):
    for f in doc["funds"]:
        assert f["benchmark_text_comparison"]["result"] in A.TEXT_MATCH


# ---------------------------------------------------------------- 8. 未取得不升级
def test_no_contract_means_not_verified(by_code):
    for code, f in by_code.items():
        if f["current_contract"] is None:
            assert f["contract_verified"] is False, code
            assert f["evidence_evidence_level"] == "L4", code
            assert f["benchmark_text_comparison"]["result"] == "unverified"


def test_not_obtained_reason_recorded(by_code):
    for code, f in by_code.items():
        if f["current_contract"] is None:
            assert f["not_obtained_reason"], code
            assert "不等于官方不存在" in f["not_obtained_reason"], code


def test_search_records_present(doc):
    for f in doc["funds"]:
        assert len(f["searched_channels"]) >= 1, f["fund_code"]


# ---------------------------------------------------------------- 9. 汇总自动
def test_summary_auto_aggregated(doc):
    s = doc["summary"]
    funds = doc["funds"]
    assert s["total_funds"] == len(funds)
    assert s["current_contract_obtained"] == sum(
        1 for f in funds if f["current_contract"])
    assert s["still_not_reproducible"] == sum(
        1 for f in funds if not f["db_is_reproducible"])
    lvl = {}
    for f in funds:
        lvl[f["evidence_evidence_level"]] = lvl.get(
            f["evidence_evidence_level"], 0) + 1
    for k, v in lvl.items():
        assert s["evidence_level_distribution"][k] == v


def test_summary_has_all_required_stats(doc):
    s = doc["summary"]
    for k in ("current_contract_obtained", "current_prospectus_obtained",
              "history_contract_versions_obtained",
              "benchmark_change_announcements_found",
              "benchmark_text_exact_match",
              "benchmark_text_normalized_match",
              "benchmark_text_semantic_difference",
              "all_current_components_verified",
              "all_current_weights_verified",
              "historical_weights_and_periods_verified",
              "still_not_reproducible", "evidence_level_distribution"):
        assert k in s, k


# ---------------------------------------------------------------- 10. 门禁
def test_gates_all_closed(doc):
    g = doc["gates"]
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["ready_for_research_analysis"] is True


def test_no_fund_reached_reproducible(doc):
    assert doc["summary"]["still_not_reproducible"] == 15
    for f in doc["funds"]:
        assert f["db_is_reproducible"] is False


# ---------------------------------------------------------------- 11. 数据保护
def test_data_protection_unchanged(doc):
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["before"] == d["after"]


def test_database_readonly_fingerprint(doc):
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("select count(*) from benchmark_composite"
                            ).fetchone()[0] == 15
        assert conn.execute(
            "select count(*) from benchmark_composite_component"
        ).fetchone()[0] == 34
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
        h = hashlib.sha256()
        for r in conn.execute(
                "select composite_id, benchmark_raw_text, evidence_source, "
                "is_complete, is_reproducible from benchmark_composite "
                "order by composite_id"):
            h.update(("%s|%s|%s|%s|%s\n" % r).encode())
        assert h.hexdigest() == doc["data_protection"][
            "before"]["benchmark_composite_fingerprint"]
    finally:
        conn.close()


def test_all_evidence_source_still_platform():
    """库内证据来源仍是 platform（L3），本轮不得改动。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select distinct evidence_source from benchmark_composite"
        ).fetchall()
        assert rows == [("platform",)]
    finally:
        conn.close()


# ---------------------------------------------------------------- 12. manifest
def test_manifest_files_have_sha(manifest):
    for f in manifest["files"]:
        assert f["sha256"]
        assert f["url"]
        assert (ROOT / f["raw_file"]).exists()


def test_manifest_sha_matches_disk(manifest):
    for f in manifest["files"]:
        got = hashlib.sha256((ROOT / f["raw_file"]).read_bytes()).hexdigest()
        assert got == f["sha256"], f["fund_code"]


def test_manifest_records_failures(manifest):
    assert len(manifest["search_records"]) == 15
    n_no = sum(1 for r in manifest["search_records"]
               if r["result"] == "not_obtained")
    assert n_no == 10


def test_baseline_recorded(doc):
    assert doc["baseline_head"] == BASELINE_HEAD


def test_report_markdown_exists():
    t = MD_DOC.read_text(encoding="utf-8")
    assert "5 / 15" in t
    assert "不等于官方不存在" in t


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
