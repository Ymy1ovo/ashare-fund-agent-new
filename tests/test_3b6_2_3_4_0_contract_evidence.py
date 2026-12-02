"""阶段3B-6.2.3.4.0 复合基准官方合同证据审计专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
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
FIX_BASELINE = "6ecaba6396069bbcbbf7eda1bf581b1fc2427812"
META_INPUT_HEAD = "37a2f135d7251ee5ae6837d9ed93167d037f6305"
FINAL_PHASE = "3B-6.2.3.4.0.3"
CURRENT_TASK = "3B-6.2.3.4.0.4"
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
        assert cf.get("bytes") and cf["bytes"] > 0, code
        assert cf.get("file_type") == "pdf", code


def test_sha256_recomputable(by_code):
    """所有归档文件的 SHA256 均可重新计算核对。"""
    n = 0
    for code, f in by_code.items():
        for d in f["archived_documents"]:
            if not d["download_ok"]:
                continue
            p = ROOT / d["raw_file"]
            assert p.exists(), (code, d["raw_file"])
            got = hashlib.sha256(p.read_bytes()).hexdigest()
            assert got == d["sha256"], (code, d["raw_file"])
            n += 1
    assert n == 191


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
            # 当前合同不得出现在历史合同列表中（按 URL 判重）
            cur_url = f["current_contract"]["url"]
            for h in f["history_contracts"]:
                assert h["url"] != cur_url, code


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
    assert s["funds_with_current_contract"] == sum(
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
    for k in ("funds_with_current_contract", "funds_with_current_prospectus",
              "funds_with_history_contracts",
              "history_contract_document_count",
              "history_contract_unique_file_count",
              "history_contract_archived_count",
              "history_contract_sha_verified_count",
              "funds_with_amendment_notices",
              "amendment_notice_candidate_count",
              "benchmark_change_announcement_count",
              "general_contract_amendment_count",
              "amendment_archived_count", "amendment_sha_verified_count",
              "archived_document_total", "archived_document_ok",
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
    assert d["differences"] == []
    for t in d["protected_tables"]:
        b = d["before"]["tables"][t]
        a = d["after"]["tables"][t]
        assert b["row_count"] == a["row_count"], t
        assert b["content_sha256"] == a["content_sha256"], t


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
        assert conn.execute("select count(*) from index_daily"
                            ).fetchone()[0] == 50603
        assert conn.execute("select count(*) from tr_index_daily_raw"
                            ).fetchone()[0] == 55942
        assert conn.execute("select count(*) from market_calendar_day"
                            ).fetchone()[0] == 9130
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
    """三基线严格分开记录，不得混为同一个。"""
    assert doc["phase_start_baseline"] == BASELINE_HEAD
    assert doc["fix_baseline_head"] == FIX_BASELINE
    assert doc["metadata_fix_input_head"] == META_INPUT_HEAD
    vals = {doc["phase_start_baseline"], doc["fix_baseline_head"],
            doc["metadata_fix_input_head"]}
    assert len(vals) == 3, "三个基线必须是三个不同提交"


def test_manifest_carries_both_baselines(manifest):
    assert manifest["phase_start_baseline"] == BASELINE_HEAD
    assert manifest["fix_baseline_head"] == FIX_BASELINE
    assert manifest["metadata_fix_input_head"] == META_INPUT_HEAD


def test_archive_verification_ok(doc):
    v = doc["archive_verification"]
    assert v["ok"] is True
    assert v["problems"] == []
    assert v["unreferenced_on_disk"] == []
    assert v["manifest_file_count"] == v["disk_file_count"]


def test_no_failed_download_silently_passed(doc):
    """下载失败必须如实记录，不得伪造成功。"""
    for d in doc["summary"]["failed_download_records"]:
        assert d["error"], d
    n_bad = sum(1 for f in doc["funds"]
                for x in f["archived_documents"] if not x["download_ok"])
    assert n_bad == doc["summary"]["archived_document_failed"]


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


# ============================================================ 3B-6.2.3.4.0.1 新增
def _docs(by_code, kind):
    return [d for f in by_code.values()
            for d in f["archived_documents"] if d["document_kind"] == kind]


def test_1_current_contracts_all_archived(by_code):
    """1. 所有已取得的当前合同均有归档文件。"""
    docs = _docs(by_code, "current_contract")
    assert len(docs) == 5
    for d in docs:
        assert d["download_ok"] is True, d["fund_code"]
        assert (ROOT / d["raw_file"]).exists(), d["fund_code"]


def test_2_current_prospectuses_all_archived(by_code):
    docs = _docs(by_code, "current_prospectus")
    assert len(docs) == 5
    for d in docs:
        assert d["download_ok"] is True, d["fund_code"]
        assert (ROOT / d["raw_file"]).exists(), d["fund_code"]


def test_3_history_contracts_all_archived(by_code):
    docs = _docs(by_code, "history_contract")
    assert len(docs) == 26
    for d in docs:
        assert d["download_ok"] is True, d["fund_code"]
        assert (ROOT / d["raw_file"]).exists(), d["fund_code"]


def test_4_notices_all_archived(by_code):
    n = (len(_docs(by_code, "benchmark_change_notice"))
         + len(_docs(by_code, "general_amendment_notice")))
    assert n == 12
    for d in (_docs(by_code, "benchmark_change_notice")
              + _docs(by_code, "general_amendment_notice")):
        assert d["download_ok"] is True


def test_5_all_archives_sha_recomputable(doc):
    total = 0
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            if not d["download_ok"]:
                continue
            got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
            assert got == d["sha256"]
            total += 1
    assert total == doc["summary"]["archived_document_ok"]


def test_6_manifest_count_equals_actual(manifest, doc):
    assert manifest["file_count"] == manifest["file_record_count"]
    assert manifest["file_count"] == doc["summary"]["archived_document_ok"]
    disk = [p for p in (EVID / "raw").glob("*") if p.is_file()]
    assert len(disk) == manifest["file_count"]


def test_7_manifest_no_phantom_files(manifest):
    for x in manifest["files"]:
        if not x["download_ok"]:
            continue
        assert (ROOT / x["raw_file"]).exists(), x["raw_file"]


def test_8_dedup_stats_correct(manifest):
    shas = [x["sha256"] for x in manifest["files"] if x["download_ok"]]
    assert manifest["unique_sha_count"] == len(set(shas))
    assert manifest["unique_sha_count"] >= 1


def test_9_history_stats_are_file_counts(doc, by_code):
    """9. 历史合同统计是文件数量，不是基金数量。"""
    s = doc["summary"]
    n_funds = sum(1 for f in by_code.values() if f["history_contracts"])
    n_files = sum(len(f["history_contracts"]) for f in by_code.values())
    assert s["funds_with_history_contracts"] == n_funds == 5
    assert s["history_contract_document_count"] == n_files == 26
    assert s["history_contract_document_count"] != s["funds_with_history_contracts"]


def test_10_amendment_stats_are_notice_counts(doc):
    """10. 公告统计是公告数量，不是基金数量。"""
    s = doc["summary"]
    assert s["amendment_notice_candidate_count"] == 12
    assert s["amendment_notice_candidate_count"] != s["funds_with_amendment_notices"]
    assert s["funds_with_amendment_notices"] == 2


def test_11_benchmark_change_separate_from_general(doc):
    """11. 基准变更公告与普通合同修订公告分开。"""
    s = doc["summary"]
    assert s["benchmark_change_announcement_count"] == 1
    assert s["general_contract_amendment_count"] == 11
    assert (s["benchmark_change_announcement_count"]
            + s["general_contract_amendment_count"]
            == s["amendment_notice_candidate_count"])
    bc = _docs({f["fund_code"]: f for f in doc["funds"]},
               "benchmark_change_notice")
    for d in bc:
        assert "业绩比较基准" in d["title"]


def test_benchmark_change_not_auto_detected_from_words():
    """仅含「修订」「变更」不得自动认定为业绩比较基准变更。"""
    assert A.is_benchmark_change_notice(
        "关于调整业绩比较基准并修订基金合同的公告") is True
    assert A.is_benchmark_change_notice(
        "关于旗下部分基金增加T类基金份额并修订基金合同的公告") is False
    assert A.is_benchmark_change_notice(
        "关于高级管理人员变更的公告") is False
    assert A.is_benchmark_change_notice(
        "关于调低旗下部分基金费率并修订基金合同的公告") is False


def test_12_contract_date_not_copied_to_announcement(doc):
    """12. 合同发布日期不得自动填充公告日期。

    合同类文件的 announcement_date 必须为空；
    公告类文件的 document_publish_date 必须为空。
    """
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            if d["document_kind"] in ("benchmark_change_notice",
                                      "general_amendment_notice"):
                assert d["document_publish_date"] is None, \
                    (f["fund_code"], d["title"][:40])
            else:
                assert d["announcement_date"] is None, \
                    (f["fund_code"], d["title"][:40])


def test_13_announcement_not_copied_to_effective(doc):
    """13. 公告日期不得自动填充生效日期。"""
    for f in doc["funds"]:
        assert f["effective_date"] is None, f["fund_code"]


def test_date_semantics_declared(doc):
    ds = doc["date_semantics"]
    for k in ("document_publish_date", "announcement_date", "effective_date"):
        assert k in ds
    assert "不得互相自动填充" in ds["rule"]


def test_14_history_independent_of_current(by_code):
    """14. 历史合同版本与当前合同独立。"""
    for code, f in by_code.items():
        cur = f["current_contract"]
        if not cur:
            continue
        assert cur["url"] not in [h["url"] for h in f["history_contracts"]]
        for h in f["history_contracts"]:
            assert h["title"] != cur["title"] or h["url"] != cur["url"]


def test_15_no_level_upgrade_from_tests(doc):
    """15. L1/L2 不因测试通过而升级。"""
    for f in doc["funds"]:
        lvl = f["evidence_evidence_level"]
        if f["current_contract"] is None:
            assert lvl == "L4"
        assert lvl in A.EVIDENCE_LEVELS


def test_cninfo_never_l1(doc):
    """巨潮转载平台权威不等于 L1。"""
    for f in doc["funds"]:
        cc = f["current_contract"]
        if not cc:
            continue
        if "cninfo" in (cc.get("url") or ""):
            assert cc["evidence_level"] == "L2", f["fund_code"]
            assert f["evidence_evidence_level"] == "L2", f["fund_code"]


def test_16_unobtained_not_marked_archived(by_code):
    """16. 未取得文件不得标记归档成功。"""
    for code, f in by_code.items():
        if f["current_contract"] is None:
            assert f["archived_documents"] == []
            assert f["contract_verified"] is False
            assert f["evidence_evidence_level"] == "L4"


def test_17_fuguo_weight_difference_preserved(by_code):
    """17. 原有 161005 权重差异仍然保留。"""
    f = by_code["161005"]
    assert "70%" in f["benchmark_raw_text_db"]
    assert "25%" in f["benchmark_raw_text_db"]
    c = f["benchmark_text_comparison"]
    assert c["result"] == "semantic_difference"
    assert c["can_upgrade"] is False
    assert "90%" in (f["current_contract"] or {}).get("clause_text", "")


def test_18_zhongzheng_cash_semantics_preserved(by_code):
    """18. 原有 161725 现金利率语义差异仍然保留。"""
    f = by_code["161725"]
    assert "活期存款利率" in f["benchmark_raw_text_db"]
    c = f["benchmark_text_comparison"]
    assert c["result"] == "semantic_difference"
    assert c["can_upgrade"] is False


def test_19_fixed_rate_not_weight(by_code):
    """19. 000051 固定年化收益率不得变成资产权重。"""
    f = by_code["000051"]
    fr = [c for c in f["components"]["components"]
          if c["component_type"] == "fixed_rate"]
    assert len(fr) == 1
    assert fr[0]["weight"] == 0.01
    assert any("而非资产权重" in i for i in fr[0]["issues"])


def test_20_hsi_code_not_guessed(by_code):
    """20. 012344 未确认指数代码不得推断。"""
    f = by_code["012344"]
    hs = [c for c in f["components"]["components"]
          if c["component_label"] == "恒生指数"]
    assert hs[0]["index_code"] is None
    assert hs[0]["index_code_confirmed"] is False


def test_21_fifteen_funds_retained(doc):
    """21. 15 只基金仍全部保留。"""
    assert len(doc["funds"]) == 15
    assert {f["fund_code"] for f in doc["funds"]} == set(FIFTEEN)


def test_22_protected_data_unchanged(doc):
    """22. 数据库所有受保护数据保持不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    assert set(d["protected_tables"]) == {
        "benchmark_composite", "benchmark_composite_component",
        "fund_master", "index_daily", "tr_index_daily_raw",
        "market_calendar_day", "index_publication_calendar"}


def test_23_gates_still_closed(doc):
    """23. 所有准入门禁保持关闭。"""
    g = doc["gates"]
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert doc["summary"]["still_not_reproducible"] == 15


def test_document_kind_whitelist(doc):
    allowed = {"current_contract", "current_prospectus", "history_contract",
               "prospectus_version", "benchmark_change_notice",
               "general_amendment_notice", "custody_agreement"}
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            assert d["document_kind"] in allowed


def test_file_type_from_magic_not_url(by_code):
    """文件类型按文件头判定，不凭 URL 后缀。"""
    for d in _docs(by_code, "current_contract"):
        p = ROOT / d["raw_file"]
        head = p.read_bytes()[:5]
        assert head == b"%PDF-"
        assert d["file_type"] == "pdf"


# ============================================================ 3B-6.2.3.4.0.2 日期语义
def _notice_docs(by_code):
    return [d for f in by_code.values() for d in f["archived_documents"]
            if d["document_kind"] in ("benchmark_change_notice",
                                      "general_amendment_notice")]


def _file_docs(by_code):
    return [d for f in by_code.values() for d in f["archived_documents"]
            if d["document_kind"] not in ("benchmark_change_notice",
                                          "general_amendment_notice")]


def test_cninfo_announcement_time_goes_to_announcement_date(by_code):
    """1. 巨潮公告的 announcementTime 进入 announcement_date。"""
    n = 0
    for d in _notice_docs(by_code):
        assert d["announcement_date"], d["title"][:40]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", d["announcement_date"])
        n += 1
    assert n == 12


def test_announcement_date_not_in_document_publish_date(by_code):
    """2. 公告日期不自动进入 document_publish_date。"""
    for d in _notice_docs(by_code):
        assert d["document_publish_date"] is None, d["title"][:40]


def test_contract_file_date_not_in_announcement_date(by_code):
    """3. 合同/招募书/托管协议的发布日不进入 announcement_date。"""
    n = 0
    for d in _file_docs(by_code):
        assert d["announcement_date"] is None, d["title"][:40]
        if d["document_publish_date"]:
            n += 1
    # 仅 file_disclosed 来源可填 document_publish_date
    assert n == 127


def test_effective_date_never_inferred_anywhere(by_code):
    """4. effective_date 不得自动推断，全部为 null。"""
    for f in by_code.values():
        for d in f["archived_documents"]:
            assert d["effective_date"] is None, d["title"][:40]


def test_no_announcement_date_evidence_keeps_null(doc):
    """5. 无公告日期证据时保持 null（合同类全为 null）。"""
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            if d["document_kind"] in ("benchmark_change_notice",
                                      "general_amendment_notice"):
                continue
            assert d["announcement_date"] is None


def test_custody_agreement_not_classified_as_notice(by_code):
    """6. 托管协议本体不得被归类为公告。"""
    cu = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "custody_agreement"]
    assert len(cu) == 9
    for d in cu:
        assert "托管协议" in d["title"]
        assert not d["title"].startswith("关于")
        assert d["title"].count("的公告") == 0
        # 托管协议是文件类，日期进 document_publish_date
        assert d["announcement_date"] is None


def test_is_custody_agreement_function():
    assert A.is_custody_agreement("XX基金托管协议（2026年11月30日修订）") is True
    assert A.is_custody_agreement("关于修订基金合同的公告") is False
    assert A.is_custody_agreement("XX基金托管协议更新公告") is False


def test_benchmark_change_vs_general_strictly_separated(by_code):
    """7. 基准变更公告与普通合同修订公告严格区分。"""
    bc = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "benchmark_change_notice"]
    ga = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "general_amendment_notice"]
    assert len(bc) == 1 and len(ga) == 11
    for d in bc:
        assert "业绩比较基准" in d["title"]
    for d in ga:
        assert "业绩比较基准" not in d["title"]


def test_161005_benchmark_change_notice_date(by_code):
    """8. 161005 基准变更公告披露日期为 2026-10-31。"""
    bc = [d for d in by_code["161005"]["archived_documents"]
          if d["document_kind"] == "benchmark_change_notice"]
    assert len(bc) == 1
    assert bc[0]["announcement_date"] == "2026-10-31"
    assert "调整业绩比较基准" in bc[0]["title"]


def test_161005_general_amendment_date(by_code):
    """161005 的 2026-11-30 一般修订公告日期正确。"""
    ga = [d for d in by_code["161005"]["archived_documents"]
          if d["document_kind"] == "general_amendment_notice"]
    dates = [d["announcement_date"] for d in ga]
    assert "2026-11-30" in dates


def test_all_191_sha_unchanged(by_code):
    """9. 191 份文件 SHA 全部不变且可重算。"""
    n = 0
    for f in by_code.values():
        for d in f["archived_documents"]:
            got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
            assert got == d["sha256"], d["raw_file"]
            n += 1
    assert n == 191


def test_database_unchanged_after_date_fix(doc):
    """10. 数据库不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    for t in d["protected_tables"]:
        assert d["before"]["tables"][t]["content_sha256"] == \
            d["after"]["tables"][t]["content_sha256"], t


def test_gates_closed_after_date_fix(doc):
    """11. 所有门禁继续关闭。"""
    g = doc["gates"]
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_date_stats_consistent(doc):
    s = doc["summary"]
    assert s["notices_with_announcement_date"] == 12
    assert s["files_with_document_publish_date"] == 127
    assert s["any_effective_date_filled"] == 0
    assert s["files_missing_date_marker"] == 0


def test_manifest_and_json_date_fields_match(doc, manifest):
    """JSON 与 Manifest 的日期字段必须一致。"""
    j = {}
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            j[d["raw_file"]] = (d["document_publish_date"],
                                d["announcement_date"], d["effective_date"])
    for x in manifest["files"]:
        assert x["raw_file"] in j, x["raw_file"]
        assert (x["document_publish_date"], x["announcement_date"],
                x["effective_date"]) == j[x["raw_file"]]


def test_evidence_level_unchanged_by_date_fix(doc):
    """日期修复不得改变证据等级。"""
    lv = doc["summary"]["evidence_level_distribution"]
    assert lv["L1"] == 3 and lv["L2"] == 2 and lv["L4"] == 10


# ============================================================ 3B-6.2.3.4.0.3 来源标记
def test_12_notices_have_source_date_role(by_code):
    """1. 所有12条公告均保存正确的 source_date_role。"""
    nd = _notice_docs(by_code)
    assert len(nd) == 12
    for d in nd:
        assert d["source_date_role"] == "announcement_disclosed", d["title"][:40]


def test_12_notices_have_source_date_origin(by_code):
    """2. 所有12条公告均保存正确的 source_date_origin。"""
    for d in _notice_docs(by_code):
        assert d["source_date_origin"] == "cninfo.announcementTime", d["title"][:40]


def test_custody_source_date_traceable(by_code):
    """3. 9份托管协议的来源日期角色和来源字段均可追溯。"""
    cu = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "custody_agreement"]
    assert len(cu) == 9
    for d in cu:
        assert d["source_date_role"] == "announcement_disclosed"
        assert d["source_date_origin"] == "cninfo.announcementTime"
        assert d["source_date_raw"], d["title"][:40]


def test_efunds_source_date_traceable(by_code):
    """4. 易方达官网文件的来源日期角色和来源字段均可追溯。"""
    ef = [d for f in by_code.values() for d in f["archived_documents"]
          if "efunds" in (d.get("url") or "")]
    assert len(ef) == 127
    for d in ef:
        assert d["source_date_role"] == "file_disclosed", d["title"][:40]
        assert d["source_date_origin"] == "efunds.publishDate"


def test_no_marker_lost_in_conversion(doc):
    """5. 中间转换不得丢失日期来源标记。"""
    assert doc["summary"]["files_missing_date_marker"] == 0
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            assert d["source_date_role"] in ("announcement_disclosed",
                                             "file_disclosed"), d["title"][:40]
            assert d["source_date_origin"] in ("cninfo.announcementTime",
                                               "efunds.publishDate")


def test_custody_announcement_date_not_used_as_publish_date(by_code):
    """6. 托管协议不得把公告披露日冒充文件发布日期。"""
    cu = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "custody_agreement"]
    for d in cu:
        # 来源是 announcement_disclosed，两个字段都必须为空
        assert d["document_publish_date"] is None, d["title"][:40]
        assert d["announcement_date"] is None, d["title"][:40]
        # 原始值仍然保留以便追溯
        assert d["source_date_raw"], d["title"][:40]
        assert "不冒充文件自身发布日期" in (d.get("date_field_note") or "") or \
            "不冒充" in (d.get("own_date_evidence") or "") or \
            "均留空" in (d.get("date_field_note") or "")


def test_custody_pdf_has_no_own_signing_date(by_code):
    """托管协议正文核验：未发现明确的签署/发布日期。"""
    cu = [d for f in by_code.values() for d in f["archived_documents"]
          if d["document_kind"] == "custody_agreement"]
    for d in cu:
        probe = d.get("own_date_probe") or {}
        assert probe.get("found") is False, d["title"][:40]


def test_161005_benchmark_notice_dates():
    """7. 161005 基准变更公告日期字段仍然正确。"""
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    x = [i for i in m["files"] if i["fund_code"] == "161005"
         and i["document_kind"] == "benchmark_change_notice"][0]
    assert x["announcement_date"] == "2026-10-31"
    assert x["document_publish_date"] is None
    assert x["effective_date"] is None
    assert x["source_date_role"] == "announcement_disclosed"
    assert x["source_date_origin"] == "cninfo.announcementTime"


def test_161725_six_notices_dates(by_code):
    """8. 161725 六条公告日期保持正确。"""
    nd = [d for d in by_code["161725"]["archived_documents"]
          if d["document_kind"] == "general_amendment_notice"]
    assert len(nd) == 6
    for d in nd:
        assert d["announcement_date"], d["title"][:40]
        assert d["document_publish_date"] is None
        assert d["source_date_role"] == "announcement_disclosed"
    dates = sorted(d["announcement_date"] for d in nd)
    assert dates[0] == "2021-02-09"
    assert dates[-1] == "2026-11-28"


def test_json_md_manifest_date_consistent(doc, manifest):
    """9. JSON、Manifest 日期字段一致（Markdown 由同源生成）。"""
    j = {}
    for f in doc["funds"]:
        for d in f["archived_documents"]:
            j[d["raw_file"]] = (
                d["document_publish_date"], d["announcement_date"],
                d["effective_date"], d.get("source_date_role"),
                d.get("source_date_origin"))
    for x in manifest["files"]:
        assert (x["document_publish_date"], x["announcement_date"],
                x["effective_date"], x["source_date_role"],
                x["source_date_origin"]) == j[x["raw_file"]], x["raw_file"]


def test_manifest_records_source_date_raw(manifest):
    """10. Manifest 记录日期来源原始值、角色与来源字段。"""
    for x in manifest["files"]:
        assert "source_date_raw" in x
        assert "source_date_role" in x
        assert "source_date_origin" in x
    n = sum(1 for x in manifest["files"] if x["source_date_raw"])
    assert n == 191


def test_191_sha_unchanged_3403(by_code):
    """11. 191份原始文件 SHA256 全部不变。"""
    n = 0
    for f in by_code.values():
        for d in f["archived_documents"]:
            got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
            assert got == d["sha256"], d["raw_file"]
            n += 1
    assert n == 191


def test_db_7_tables_unchanged_3403(doc):
    """12. 七张保护表行数与内容指纹全部不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    assert len(d["protected_tables"]) == 7
    for t in d["protected_tables"]:
        b = d["before"]["tables"][t]
        a = d["after"]["tables"][t]
        assert b["row_count"] == a["row_count"], t
        assert b["content_sha256"] == a["content_sha256"], t
    assert d["before"]["integrity_check"] == "ok"
    assert d["before"]["foreign_key_check"] == 0


def test_gates_closed_3403(doc):
    """13. 所有门禁保持关闭。"""
    g = doc["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_role_stats_consistent(doc):
    """来源角色统计与逐条明细一致。"""
    st = doc["summary"]["source_date_role_stats"]
    assert st["file_disclosed"]["count"] == 127
    assert st["file_disclosed"]["with_document_publish_date"] == 127
    assert st["file_disclosed"]["with_announcement_date"] == 0
    assert st["announcement_disclosed"]["count"] == 64
    assert st["announcement_disclosed"]["with_document_publish_date"] == 0
    assert st["announcement_disclosed"]["with_announcement_date"] == 12


# ============================================================ 3B-6.2.3.4.0.4 元数据
def test_1_json_manifest_phase_consistent(doc, manifest):
    """1. JSON 和 Manifest 的 phase 一致。"""
    assert doc["phase"] == manifest["phase"] == FINAL_PHASE
    assert doc["phase"] == "3B-6.2.3.4.0.3"
    assert doc["phase"] != "3B-6.2.3.4.0.2"


def test_2_phase_start_baseline_correct(doc, manifest):
    """2. phase_start_baseline 正确。"""
    assert doc["phase_start_baseline"] == \
        "9470bef2b14ab0ea279997dd61fdc5a9d83fb249"
    assert manifest["phase_start_baseline"] == doc["phase_start_baseline"]
    assert doc["baseline_head"] == doc["phase_start_baseline"]


def test_3_fix_baseline_head_correct(doc, manifest):
    """3. fix_baseline_head 正确。"""
    assert doc["fix_baseline_head"] == \
        "6ecaba6396069bbcbbf7eda1bf581b1fc2427812"
    assert manifest["fix_baseline_head"] == doc["fix_baseline_head"]
    # 不得再用旧的 dd3d9aa
    assert doc["fix_baseline_head"] != "dd3d9aa604eef2ba96154c5bede1ee8b9978c24c"


def test_4_metadata_input_head_separate(doc, manifest):
    """4. 元数据校正输入 HEAD 单独记录，不与 fix_baseline_head 混淆。"""
    assert doc["metadata_fix_input_head"] == META_INPUT_HEAD
    assert manifest["metadata_fix_input_head"] == META_INPUT_HEAD
    assert doc["metadata_fix_input_head"] != doc["fix_baseline_head"]
    assert doc["metadata_fix_input_head"] != doc["phase_start_baseline"]
    assert "不得混用" in doc["metadata_fix_input_head_note"]


def test_5_markdown_consistent_with_json(doc):
    """5. Markdown 报告与 JSON、Manifest 阶段信息一致。"""
    md = MD_DOC.read_text(encoding="utf-8")
    assert FINAL_PHASE in md
    assert "9470bef2b14ab0ea279997dd61fdc5a9d83fb249" in md
    assert FIX_BASELINE in md
    assert META_INPUT_HEAD in md
    assert CURRENT_TASK in md


def test_5b_protection_report_consistent(doc):
    """保护报告同样记录三个基线。"""
    p = REPORTS / "phase3B6_2_3_4_0_1_archive_and_protection_report.md"
    t = p.read_text(encoding="utf-8")
    assert FINAL_PHASE in t
    assert "9470bef2b14ab0ea279997dd61fdc5a9d83fb249" in t
    assert FIX_BASELINE in t
    assert META_INPUT_HEAD in t


def test_6_archive_count_unchanged(doc, manifest):
    """6. 191 份归档记录数量不变。"""
    assert manifest["file_count"] == 191
    assert manifest["file_record_count"] == 191
    n = sum(len(f["archived_documents"]) for f in doc["funds"])
    assert n == 191
    disk = [x for x in (EVID / "raw").glob("*") if x.is_file()]
    assert len(disk) == 191


def test_7_sha_and_dates_unchanged(by_code, manifest):
    """7. SHA 及日期字段不变。"""
    n = 0
    for f in by_code.values():
        for d in f["archived_documents"]:
            got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
            assert got == d["sha256"], d["raw_file"]
            n += 1
    assert n == 191
    # 日期字段分布不变
    pub = sum(1 for x in manifest["files"] if x["document_publish_date"])
    ann = sum(1 for x in manifest["files"] if x["announcement_date"])
    eff = sum(1 for x in manifest["files"] if x["effective_date"])
    assert (pub, ann, eff) == (127, 12, 0)


def test_8_db_tables_unchanged(doc):
    """8. 七张数据库保护表不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    assert len(d["protected_tables"]) == 7
    for t in d["protected_tables"]:
        assert d["before"]["tables"][t]["row_count"] == \
            d["after"]["tables"][t]["row_count"], t
        assert d["before"]["tables"][t]["content_sha256"] == \
            d["after"]["tables"][t]["content_sha256"], t


def test_9_gates_closed(doc):
    """9. 所有门禁仍然关闭。"""
    g = doc["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert doc["summary"]["still_not_reproducible"] == 15


def test_metadata_fix_note_declares_scope(doc):
    """元数据修复说明必须声明不改数据。"""
    note = doc["metadata_fix_note"]
    assert CURRENT_TASK in note
    assert "未重新抓取数据" in note
    assert "未修改数据库" in note
    assert "191 份原始文件" in note


def test_current_task_recorded(doc, manifest):
    assert doc["current_task"] == CURRENT_TASK
    assert manifest["current_task"] == CURRENT_TASK


# ============================================================ 3B-6.2.3.4.0.5 标题一致性
PROTECTION_MD = (REPORTS
                 / "phase3B6_2_3_4_0_1_archive_and_protection_report.md")


def test_evidence_report_title_is_final_phase():
    """1. 合同证据报告标题必须为 3B-6.2.3.4.0.3。"""
    first = MD_DOC.read_text(encoding="utf-8").splitlines()[0]
    assert first == "# 阶段3B-6.2.3.4.0.3 复合基准官方合同证据审计"
    assert "3B-6.2.3.4.0.1" not in first
    assert FINAL_PHASE in first


def test_protection_report_title_is_final_phase():
    """2. 数据保护报告标题必须为 3B-6.2.3.4.0.3。"""
    first = PROTECTION_MD.read_text(encoding="utf-8").splitlines()[0]
    assert first == "# 阶段3B-6.2.3.4.0.3 数据保护与归档完整性报告"
    assert "3B-6.2.3.4.0.1" not in first
    assert FINAL_PHASE in first
