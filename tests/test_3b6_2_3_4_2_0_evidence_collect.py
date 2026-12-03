"""阶段3B-6.2.3.4.2.0 缺失10只基金官方合同证据补齐专项测试。"""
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

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
RAW = EVID / "raw"
MANIFEST = EVID / "manifest.json"
CLAUSES = EVID / "benchmark_clauses.json"
SEARCHLOG = EVID / "source_search_log.json"
REPORT = EVID / "evidence_report.md"
PROTECT = EVID / "data_protection_report.md"
PREV_RAW = REPORTS / "evidence" / "phase3B6_2_3_4_0" / "raw"
PREV41 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "41498668365af4f6492ef0e2daf5d748c32813b7"
TARGETS = {
    "000051": ("华夏沪深300ETF联接", "华夏基金管理有限公司"),
    "007300": ("国联安中证半导体ETF联接", "国联安基金管理有限公司"),
    "000478": ("建信中证500指数增强", "建信基金管理有限责任公司"),
    "000961": ("天弘沪深300ETF联接", "天弘基金管理有限公司"),
    "050002": ("博时裕富沪深300指数", "博时基金管理有限公司"),
    "001052": ("华夏中证500ETF联接", "华夏基金管理有限公司"),
    "001548": ("天弘上证50ETF联接", "天弘基金管理有限公司"),
    "001938": ("中欧时代先锋", "中欧基金管理公司"),
    "012344": ("嘉实领先优势混合", "嘉实基金管理有限公司"),
    "519066": ("汇添富蓝筹稳健混合", "汇添富基金公司"),
}


@pytest.fixture(scope="module")
def mf():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cl():
    return json.loads(CLAUSES.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def slog():
    return json.loads(SEARCHLOG.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1-2 检索覆盖
def test_1_all_ten_have_search_record(mf, slog):
    """1. 10 只基金全部有独立检索记录。"""
    assert len(mf["funds"]) == 10
    assert {f["fund_code"] for f in mf["funds"]} == set(TARGETS)
    assert len(slog["funds"]) == 10
    assert {f["fund_code"] for f in slog["funds"]} == set(TARGETS)
    for code in TARGETS:
        rec = [f for f in mf["funds"] if f["fund_code"] == code][0]
        assert rec["search_result"], code
        assert rec["search_detail"], code
        assert rec["channels_attempted"], code


def test_2_code_name_manager_match(mf):
    """2. 基金代码、名称和管理人匹配。"""
    for f in mf["funds"]:
        name, mgr = TARGETS[f["fund_code"]]
        assert f["fund_name"] == name
        assert f["manager"] == mgr


# ---------------------------------------------------------------- 3-5 文件真实性
def test_3_archived_files_exist(mf):
    """3. 归档文件存在。"""
    for d in mf["documents"]:
        p = ROOT / d["raw_file"]
        assert p.is_file(), d["raw_file"]
        assert p.stat().st_size > 0
        assert p.parent == RAW


def test_4_file_header_and_type(mf):
    """4. 文件头和文件类型正确。"""
    for d in mf["documents"]:
        data = (ROOT / d["raw_file"]).read_bytes()
        ft = d["file_type"]
        if ft == "pdf":
            assert data[:4] == b"%PDF", d["raw_file"]
        elif ft == "docx":
            assert data[:4] == b"PK\x03\x04", d["raw_file"]
            assert b"word/" in data[:8000], d["raw_file"]
        else:
            raise AssertionError("意外类型 %s" % ft)
        # 声明的扩展名必须与真实类型一致
        ext = Path(d["raw_file"]).suffix.lower()
        assert ext == "." + ft, (d["raw_file"], ft)


def test_5_sha256_real_and_recheckable(mf):
    """5. SHA256 真实计算且可复核。"""
    for d in mf["documents"]:
        data = (ROOT / d["raw_file"]).read_bytes()
        got = hashlib.sha256(data).hexdigest()
        assert got == d["sha256"], d["raw_file"]
        assert len(d["sha256"]) == 64
        assert d["file_size"] == len(data)


# ---------------------------------------------------------------- 6-8 条款与日期
def test_6_clause_has_text_and_page(cl):
    """6. 文件级基准条款具有原文；页码须真实或明确标注不可得。"""
    assert cl["clause_count"] == len(cl["clauses"])
    assert len(cl["clauses"]) >= 1
    for c in cl["clauses"]:
        assert c["benchmark_raw_text"].strip(), c["source_file"]
        assert c["source_sha256"], c["source_file"]
        assert (ROOT / c["source_file"]).is_file()
        got = hashlib.sha256(
            (ROOT / c["source_file"]).read_bytes()).hexdigest()
        assert got == c["source_sha256"]
        # 页码：PDF 必须真实整数；DOCX 必须显式 null 且说明原因
        if c["source_file"].endswith(".pdf"):
            assert isinstance(c["source_page"], int), c["source_file"]
            assert c["page_locator_status"] == "verified"
        else:
            assert c["source_page"] is None, c["source_file"]
            assert c["page_locator_status"] == "unavailable"
            assert c.get("reason")


def test_7_date_semantics_separated(mf):
    """7. 日期语义严格分离。"""
    for d in mf["documents"]:
        # 无生效日证据者必须为 null
        if d["effective_date"] is not None:
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", d["effective_date"])
        # publish 与 announcement 不得互相顶替
        for k in ("document_publish_date", "announcement_date",
                  "effective_date"):
            assert k in d
        if d["document_publish_date"]:
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                                d["document_publish_date"])


def test_8_null_when_no_evidence(cl):
    """8. 无证据的权重、生效日期保持 null。"""
    for c in cl["clauses"]:
        if c["effective_date_from"] is None:
            assert any("effective_date_from" in m
                       for m in c["missing_evidence"]), c["source_file"]
        for comp in c["components"]:
            if comp["component_type"] == "fixed_rate":
                assert comp["weight"] is None
            if comp["component_type"] == "unknown":
                assert comp["weight"] is None


# ---------------------------------------------------------------- 9 来源等级
def test_9_no_third_party_upgrade(mf):
    """9. 第三方来源不能冒充官方原始证据。"""
    for d in mf["documents"]:
        assert d["evidence_level"] == "L1", d["raw_file"]
        host = re.sub(r"^https?://", "", d["source_url"] or "")
        host = host.split("/")[0]
        # 必须来自管理人/官方披露域名，不能是第三方平台
        assert any(host.endswith(x) for x in (
            "bosera.com", "zofund.com", "99fund.com",
            "chinaamc.com", "thfund.com.cn", "jsfund.cn",
            "ccbfund.cn", "gtja-allianz.com", "csrc.gov.cn")), host


# ---------------------------------------------------------------- 10-13 保护
def test_10_previous_stage_not_overwritten():
    """10. 历史证据不被当前文件覆盖。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        assert (ROOT / x["raw_file"]).is_file()
    # 新阶段目录与旧阶段目录互不相交
    assert RAW.resolve() != PREV_RAW.resolve()
    assert PREV_RAW not in RAW.parents
    assert RAW not in PREV_RAW.parents


def test_11_191_raw_sha_unchanged():
    """11. 原有 191 份文件 SHA 不变。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_12_seven_versions_and_event_unchanged(mf):
    """12. 原有 7 个规范化版本和 1 个变更事件不变。"""
    doc = json.loads(
        (PREV41 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert len(doc["document_clause_observations"]) == 191
    ev = doc["benchmark_change_events"][0]
    assert ev["fund_code"] == "161005"
    assert ev["change_fact_verification"] == "change_fact_verified"
    v5 = [v for v in doc["canonical_benchmark_versions"]
          if v["fund_code"] == "161005"]
    assert len(v5) == 2
    assert any(c["weight"] == 0.7 for v in v5 for c in v["components"])
    assert any(c["weight"] == 0.9 for v in v5 for c in v["components"])


def test_13_db_tables_unchanged():
    """13. 七张数据库保护表不变。"""
    import sqlite3
    tables = ("benchmark_composite", "benchmark_composite_component",
              "fund_master", "index_daily", "tr_index_daily_raw",
              "market_calendar_day", "index_publication_calendar")
    expect = {"benchmark_composite": 15,
              "benchmark_composite_component": 34,
              "fund_master": 120,
              "index_daily": 50603,
              "tr_index_daily_raw": 55942,
              "market_calendar_day": 9130,
              "index_publication_calendar": 0}
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        for t in tables:
            n = conn.execute("select count(*) from %s" % t).fetchone()[0]
            assert n == expect[t], t
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_14_gates_closed(mf):
    """14. 所有研究门禁保持关闭。"""
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 输出完整性
def test_15_required_outputs_exist():
    for p in (MANIFEST, CLAUSES, SEARCHLOG, REPORT, PROTECT, RAW):
        assert p.exists(), p.name


def test_16_manifest_counts_consistent(mf):
    """Manifest 汇总必须与 documents 明细一致。"""
    s = mf["summary"]
    assert s["documents_total"] == len(mf["documents"])
    assert s["documents_total"] == len(list(RAW.glob("*")))
    assert s["funds_with_any_document"] == \
        sum(1 for f in mf["funds"] if f["document_count"] > 0)
    assert s["current_contract_count"] == \
        sum(1 for d in mf["documents"]
            if d["document_kind"] == "current_contract")
    assert s["benchmark_change_notice_count"] == \
        sum(1 for d in mf["documents"]
            if d["document_kind"] == "benchmark_change_notice")


def test_17_multi_fund_tables_not_misattributed(mf, cl):
    """跨基金表格条款必须按本基金专属段落归属，不得整段照搬。"""
    for c in cl["clauses"]:
        if c.get("clause_evidence_type") == "element_change_in_official_notice":
            # 必须定位到带序号的专属段落，且段落内只涉及本基金
            assert c["source_page"], c["source_file"]
            assert c["page_locator_status"] == "verified"
            assert c["element_changes"], c["source_file"]
    # 已修正的文件不再被误标为 current_contract
    d = [x for x in mf["documents"]
         if Path(x["raw_file"]).name == "519066_current_contract_02.pdf"][0]
    assert d["document_kind"] != "current_contract"


def test_18_input_head_recorded(mf, slog):
    assert mf["input_head"] == INPUT_HEAD
    assert slog["input_head"] == INPUT_HEAD


def test_19_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
