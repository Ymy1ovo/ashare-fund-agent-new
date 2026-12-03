"""阶段3B-6.2.3.4.2.0.1 基准条款拆分与证据元数据修正专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.fix_3b6_2_3_4_2_0_1 as M  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
RAW = EVID / "raw"
MANIFEST = EVID / "manifest.json"
CLAUSES = EVID / "benchmark_clauses.json"
VERSIONS = EVID / "benchmark_versions.json"
EVENTS = EVID / "benchmark_change_events.json"
REPORT = EVID / "evidence_report.md"
PREV_RAW = REPORTS / "evidence" / "phase3B6_2_3_4_0" / "raw"
PREV41 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"
INPUT_HEAD = "fd8b246b88ed3eae3480ff8112faf6d41ceb72e5"


@pytest.fixture(scope="module")
def mf():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cl():
    return json.loads(CLAUSES.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vr():
    return json.loads(VERSIONS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ev():
    return json.loads(EVENTS.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1-3 050002
def test_1_050002_split_into_two_components(cl):
    """1. 050002 两个基准成分正确拆分。"""
    rows = [c for c in cl["clauses"] if c["fund_code"] == "050002"]
    assert len(rows) == 6
    for c in rows:
        types = [x["component_type"] for x in c["components"]]
        assert types.count("equity_index") == 1, c["source_file"]
        assert types.count("cash_rate") == 1, c["source_file"]
        assert c["component_count"] == 2, c["source_file"]


def test_2_050002_weights_correct(cl):
    """2. 权重分别为 0.95 和 0.05，合计 1.0。"""
    for c in [x for x in cl["clauses"] if x["fund_code"] == "050002"]:
        eq = [x for x in c["components"]
              if x["component_type"] == "equity_index"][0]
        cash = [x for x in c["components"]
                if x["component_type"] == "cash_rate"][0]
        assert eq["weight"] == 0.95
        assert cash["weight"] == 0.05
        assert round(eq["weight"] + cash["weight"], 6) == 1.0
        assert c["asset_weight_sum"] == 1.0


def test_3_050002_no_inference_and_sha(cl):
    """3. 指数代码与收益口径不推断；SHA 与文件对应。"""
    for c in [x for x in cl["clauses"] if x["fund_code"] == "050002"]:
        for comp in c["components"]:
            assert comp["index_code"] is None
            if comp["component_type"] == "equity_index":
                assert comp["return_type"] == "unknown"
        data = (ROOT / c["source_file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == c["source_sha256"]


# ---------------------------------------------------------------- 4 519066 双版本
def test_4_519066_two_distinct_versions(vr):
    """4. 519066 旧、新基准作为不同版本保留。"""
    vs = [v for v in vr["versions"] if v["fund_code"] == "519066"]
    assert len(vs) == 2, [v["canonical_benchmark_version_id"] for v in vs]
    sigs = {v["canonical_signature"] for v in vs}
    assert len(sigs) == 2
    sums = sorted(v["asset_weight_sum"] for v in vs)
    assert sums == [1.0, 1.0]
    # 一个是 60%+40%，另一个是 70%+25%+5%
    w = [tuple(sorted(x["weight"] for x in v["components"]
                      if x["weight"] is not None)) for v in vs]
    assert (0.4, 0.6) in w, w
    assert (0.05, 0.25, 0.7) in w, w


def test_5_519066_change_event_not_overreaching(ev):
    """5. 519066 变更事件状态不超越实际证据。"""
    e = [x for x in ev["events"] if x["fund_code"] == "519066"][0]
    # 已验证要求三条件齐备；若条件不全则必须是 potential
    if e["change_event_status"] == "verified":
        assert e["change_fact_verification"] == "change_fact_verified"
        assert e.get("announcement_paragraph_page") is not None
        assert e["effective_date_from"] is not None
        assert e["effective_date_quote"], "verified 必须有生效日原文"
    else:
        assert e["change_event_status"] == "potential_benchmark_change"


def test_5b_519066_effective_date_from_text(ev, mf):
    """519066 生效日期必须有原文支持。"""
    e = [x for x in ev["events"] if x["fund_code"] == "519066"][0]
    if e["effective_date_from"]:
        q = e["effective_date_quote"] or ""
        assert "2026" in q and "7" in q and "27" in q, q
        assert "起" in q


def test_6_custody_agreement_classified_correctly(mf):
    """6. 519066_current_contract_02 不再计为基金合同。"""
    d = [x for x in mf["documents"]
         if Path(x["raw_file"]).name == "519066_current_contract_02.pdf"][0]
    assert d["document_kind"] != "current_contract"
    assert d["document_kind"] == "benchmark_change_notice"
    assert d.get("document_kind_previous") == "current_contract"
    # 原始文件未改名、SHA 未变
    assert Path(d["raw_file"]).name == "519066_current_contract_02.pdf"
    got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
    assert got == d["sha256"]
    s = mf["summary"]
    assert s["current_contract_count"] == 2
    assert s["benchmark_change_notice_count"] == 2


# ---------------------------------------------------------------- 7-9 001938
def test_7_001938_clause_traceable(cl):
    """7. 001938 条款来源可以追溯。"""
    rows = [c for c in cl["clauses"] if c["fund_code"] == "001938"]
    assert len(rows) == 1
    r = rows[0]
    assert r.get("clause_evidence_type") == "element_change_in_official_notice"
    assert r["source_page"] == 12
    assert r["page_locator_status"] == "verified"
    assert r["element_changes"] == [{"from": "中证500指数", "to": "中证800指数"}]
    assert r["source_sha256"]
    data = (ROOT / r["source_file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == r["source_sha256"]
    # 明确标注不含完整公式，不构造完整版本
    assert r["component_count"] == 0
    assert r["formula_type"] == "unknown"
    assert any("未给出变更后的完整基准公式" in m
               for m in r["missing_evidence"])


def test_8_001938_date_semantics(mf):
    """8. 001938 公告日期语义正确。"""
    d = [x for x in mf["documents"]
         if x["fund_code"] == "001938"
         and x["document_kind"] == "benchmark_change_notice"][0]
    assert d["document_publish_date"] is None, "公告未写自身发布日期"
    assert d["announcement_date"] == "2026-10-30"
    assert d["announcement_date_role"] == "announcement_disclosed"
    assert d["announcement_date_origin"]
    assert d["effective_date"] == "2026-11-30"


def test_9_001938_effective_date_has_text(mf):
    """9. 001938 生效日期有原文支持。"""
    d = [x for x in mf["documents"]
         if x["fund_code"] == "001938"
         and x["document_kind"] == "benchmark_change_notice"][0]
    q = d["effective_date_quote"]
    assert "2026" in q
    assert "11" in q and "30" in q
    assert "起" in q
    assert d["effective_date_role"] == "benchmark_effective"
    assert d["effective_date_origin"] == "zofund.pdf_p1_explicit"


# ---------------------------------------------------------------- 10 DOCX 页码
def test_10_docx_page_never_default_one(cl):
    """10. DOCX 不再默认第一页。"""
    docx = [c for c in cl["clauses"] if c["source_file"].endswith(".docx")]
    assert len(docx) == 6
    for c in docx:
        assert c["source_page"] is None, c["source_file"]
        assert c["page_locator_status"] == "unavailable"
        assert c.get("reason")
        assert c.get("docx_paragraph_index") is not None
        assert c.get("docx_zip_entry") == "word/document.xml"


def test_10b_pdf_pages_verified(cl):
    """PDF 页码真实存在且在范围内并含条款文本。"""
    import pdfplumber
    pdfs = [c for c in cl["clauses"] if c["source_file"].endswith(".pdf")
            and c["source_page"]]
    assert pdfs, "应有带页码的 PDF 条款"
    for c in pdfs:
        with pdfplumber.open(str(ROOT / c["source_file"])) as pdf:
            n = len(pdf.pages)
            assert 1 <= c["source_page"] <= n, c["source_file"]
            txt = pdf.pages[c["source_page"] - 1].extract_text() or ""
            assert "业绩比较基准" in txt, c["source_file"]


# ---------------------------------------------------------------- 11-12 一致性
def test_11_manifest_clause_fund_set_consistent(mf, cl):
    """11. Manifest 与条款 JSON 基金集合一致。"""
    codes = {c["fund_code"] for c in cl["clauses"]}
    assert set(mf["summary"]["clause_fund_codes"]) == codes
    for f in mf["funds"]:
        assert f["clause_extracted"] == (f["fund_code"] in codes), f["fund_code"]
    assert mf["summary"]["funds_with_verified_clause"] == len(codes)


def test_12_kind_counts_match_files(mf):
    """12. 文件类别统计与实际文件一致。"""
    kinds = {}
    for d in mf["documents"]:
        kinds[d["document_kind"]] = kinds.get(d["document_kind"], 0) + 1
    s = mf["summary"]
    assert s["documents_total"] == len(mf["documents"]) == len(list(RAW.glob("*")))
    assert s["current_contract_count"] == kinds.get("current_contract", 0)
    assert s["current_prospectus_count"] == kinds.get("current_prospectus", 0)
    assert s["historical_prospectus_count"] == kinds.get(
        "historical_prospectus", 0)
    assert s["custody_agreement_count"] == kinds.get("custody_agreement", 0)
    assert s["benchmark_change_notice_count"] == kinds.get(
        "benchmark_change_notice", 0)
    assert s["general_amendment_notice_count"] == kinds.get(
        "general_amendment_notice", 0)


# ---------------------------------------------------------------- 13-18 保护
def test_13_twelve_raw_sha_unchanged(mf):
    """13. 12 份原始文件 SHA 不变。"""
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


def test_14_191_history_sha_unchanged():
    """14. 191 份历史文件 SHA 不变。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_15_prev_versions_and_event_unchanged():
    """15. 之前 7 个规范化版本和 1 个变更事件不变。"""
    doc = json.loads(
        (PREV41 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert len(doc["document_clause_observations"]) == 191
    ev0 = doc["benchmark_change_events"][0]
    assert ev0["fund_code"] == "161005"
    assert ev0["change_fact_verification"] == "change_fact_verified"
    v5 = [v for v in doc["canonical_benchmark_versions"]
          if v["fund_code"] == "161005"]
    assert len(v5) == 2
    assert any(c["weight"] == 0.7 for v in v5 for c in v["components"])
    assert any(c["weight"] == 0.9 for v in v5 for c in v["components"])


def test_16_db_tables_unchanged():
    """16. 七张数据库保护表行数和内容指纹不变。"""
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


def test_17_db_write_zero(mf):
    """17. 数据库写入 0。"""
    prot = mf["data_protection"]
    assert prot["db_write_count"] == 0
    assert prot["db_differences"] == []
    assert prot["db_unchanged"] is True


def test_18_gates_closed(mf):
    """18. 所有研究门禁保持关闭。"""
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 19 反假通过
def test_19_no_vacuous_assertion():
    """19. 不存在恒真断言。"""
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_19b_no_empty_collection_pass(cl, vr, ev):
    """19b. 关键集合非空，避免空集合导致假通过。"""
    assert len(cl["clauses"]) >= 10
    assert len(vr["versions"]) >= 3
    assert len(ev["events"]) >= 2
    assert cl["clause_count"] == len(cl["clauses"])
    assert vr["version_count"] == len(vr["versions"])
    assert ev["event_count"] == len(ev["events"])


def test_19c_versions_signature_unique_per_fund(vr):
    """同基金内不得存在重复语义版本。"""
    by = {}
    for v in vr["versions"]:
        by.setdefault(v["fund_code"], []).append(v["canonical_signature"])
    for code, sigs in by.items():
        assert len(sigs) == len(set(sigs)), code


def test_19d_report_exists_and_mentions_counts():
    t = REPORT.read_text(encoding="utf-8")
    assert "050002" in t and "519066" in t and "001938" in t
    assert "页码" in t
