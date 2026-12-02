"""阶段3B-6.2.3.4.1.0 基准条款提取与时间线重建专项测试。"""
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

import scripts.audit_3b6_2_3_4_1_0_benchmark_clause as M  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
JSON_DOC = EVID / "benchmark_clause_extraction.json"
TL_DOC = EVID / "benchmark_version_timeline.json"
MF_DOC = EVID / "benchmark_evidence_manifest.json"
MD_DOC = EVID / "benchmark_clause_extraction.md"
TL_MD = EVID / "benchmark_version_timeline.md"
PROT_MD = EVID / "data_protection_report.md"
PREV_JSON = REPORTS / "phase3B6_2_3_4_0_contract_evidence.json"
PREV_MF = REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json"
PREV_RAW = REPORTS / "evidence" / "phase3B6_2_3_4_0" / "raw"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "01b20db276086c7ffae2023da3b6ae3cb601c8db"
FIFTEEN = ("000051", "110020", "161725", "007300", "000478", "000961",
           "050002", "001052", "001548", "110022", "161005", "001938",
           "012346", "012344", "519066")


@pytest.fixture(scope="module")
def doc():
    return json.loads(JSON_DOC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tl():
    return json.loads(TL_DOC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mf():
    return json.loads(MF_DOC.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def by_code(doc):
    return {f["fund_code"]: f for f in doc["funds"]}


def _verified(doc):
    return [v for v in doc["versions"]
            if v["verification_status"] in ("verified", "partially_verified")]


# ---------------------------------------------------------------- 1-2 覆盖
def test_1_all_fifteen_present(doc):
    assert len(doc["funds"]) == 15
    assert {f["fund_code"] for f in doc["funds"]} == set(FIFTEEN)


def test_2_every_fund_has_audit_status(doc):
    allowed = {"audited", "no_archived_documents",
               "documents_present_but_no_clause"}
    for f in doc["funds"]:
        assert f["audit_status"] in allowed, f["fund_code"]
        if f["audit_status"] != "audited":
            assert f["audit_reason"], f["fund_code"]


# ---------------------------------------------------------------- 3-6 溯源
def test_3_verified_versions_have_source_file(doc):
    for v in _verified(doc):
        assert v["source_file"], v["benchmark_version_id"]
        assert (ROOT / v["source_file"]).exists(), v["source_file"]


def test_4_verified_versions_have_sha(doc):
    for v in _verified(doc):
        assert v["source_sha256"], v["benchmark_version_id"]
        got = hashlib.sha256((ROOT / v["source_file"]).read_bytes()).hexdigest()
        assert got == v["source_sha256"], v["benchmark_version_id"]


def test_5_verified_versions_have_page(doc):
    for v in _verified(doc):
        assert v["source_page"], v["benchmark_version_id"]
        assert isinstance(v["source_page"], int)


def test_6_quote_not_empty(doc):
    for v in doc["versions"]:
        assert v["benchmark_raw_text"], v["benchmark_version_id"]
        assert v["source_quote"], v["benchmark_version_id"]


# ---------------------------------------------------------------- 7-8 无证据为 null
def test_7_weight_null_when_no_evidence(doc):
    """无证据时权重必须为 null。"""
    # 固定收益率成分无资产权重
    fixed = [c for v in doc["versions"] for c in v["components"]
             if c["component_type"] == "fixed_rate"]
    for c in fixed:
        assert c["weight"] is None, c["component_name_raw"]
    # 无法归类的成分权重必须为 null
    unknown = [c for v in doc["versions"] for c in v["components"]
               if c["component_type"] == "unknown"]
    for c in unknown:
        assert c["weight"] is None, c["component_name_raw"]
    # 指数代码未在原文出现时必须为 null
    idx = [c for v in doc["versions"] for c in v["components"]
           if c["component_type"] in ("equity_index", "bond_index")]
    assert idx, "应存在指数成分"
    for c in idx:
        assert c["index_code"] is None, "条款原文未出现代码，不得推断"


def test_8_effective_date_null_when_no_evidence(doc):
    """无证据时生效日期必须为 null。"""
    n = sum(1 for v in doc["versions"]
            if v["effective_date_from"] is not None)
    assert n == doc["summary"]["versions_with_effective_date"]
    # 本轮全部版本均无明确生效日期
    assert n == 0
    for v in doc["versions"]:
        assert v["effective_date_from"] is None
        assert v["effective_date_to"] is None


# ---------------------------------------------------------------- 9-13 特例
def test_9_fixed_rate_not_weight():
    """固定年化收益率不得误识别为资产权重。"""
    r = M.parse_clause("沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）")
    assert r["formula_type"] == "fixed_rate_addition"
    fixed = [c for c in r["components"] if c["component_type"] == "fixed_rate"]
    assert len(fixed) == 1
    assert fixed[0]["weight"] is None
    assert fixed[0]["fixed_rate_annual"] == 1.0
    # 资产权重合计只有 0.95，不含固定收益率
    assert r["asset_weight_sum"] == 0.95


def test_10_cash_rate_variants_not_merged():
    """现金利率不同表述不得自动合并。"""
    r1 = M.parse_clause("中证白酒指数收益率×95%+活期存款利率(税后)×5%")
    r2 = M.parse_clause(
        "中证白酒指数收益率×95%+金融机构人民币活期存款基准利率(税后)×5%")
    c1 = [c for c in r1["components"] if c["component_type"] == "cash_rate"][0]
    c2 = [c for c in r2["components"] if c["component_type"] == "cash_rate"][0]
    assert c1["cash_rate_label"] != c2["cash_rate_label"]
    assert c1["cash_rate_label"] == "活期存款利率"
    assert c2["cash_rate_label"] == "金融机构人民币活期存款基准利率"


def test_11_price_and_total_return_not_mixed():
    """价格指数与全收益指数不得自动混同。"""
    a = M.parse_clause("沪深300指数收益率×95%+活期存款利率×5%")
    b = M.parse_clause("沪深300全收益指数收益率×95%+活期存款利率×5%")
    ca = [c for c in a["components"]
          if c["component_type"] == "equity_index"][0]
    cb = [c for c in b["components"]
          if c["component_type"] == "equity_index"][0]
    assert ca["return_type"] == "unknown"
    assert cb["return_type"] == "total_return"
    assert ca["return_type"] != cb["return_type"]


def test_12_current_weight_not_backfilled():
    """当前权重不得回填历史。"""
    new = M.parse_clause(
        "沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%"
        "+同业存款利率*5%")
    old = M.parse_clause(
        "沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%")
    w_new = [c["weight"] for c in new["components"]]
    w_old = [c["weight"] for c in old["components"]]
    assert w_new != w_old
    assert w_new[0] == 0.9 and w_old[0] == 0.7


def test_13_announcement_not_effective_date(doc):
    """公告日期不得自动作为生效日期。"""
    for v in doc["versions"]:
        if v["version_status"] == "proposed":
            assert v["announcement_date"] is not None
            assert v["effective_date_from"] is None


# ---------------------------------------------------------------- 14-16 重点基金
def test_14_161005_weight_difference_preserved(doc):
    """161005 权重差异必须保留（70/25 vs 90/5）。"""
    vs = [v for v in doc["versions"] if v["fund_code"] == "161005"]
    texts = {v["benchmark_normalized_text"] for v in vs}
    joined = " ".join(texts)
    assert "70%" in joined and "25%" in joined
    assert "90%" in joined and "5%" in joined
    cur = [v for v in vs if v["version_status"] == "current"]
    assert cur and cur[0]["component_count"] == 3
    w = [c["weight"] for c in cur[0]["components"]]
    assert 0.9 in w


def test_14b_161005_change_notice_extracted(doc):
    """161005 变更公告正文已定位到本基金段落。"""
    vs = [v for v in doc["versions"]
          if v["fund_code"] == "161005" and v["version_status"] == "proposed"]
    assert len(vs) == 1
    v = vs[0]
    assert v["source_page"] == 16
    assert "70%提高到 90%" in v["benchmark_raw_text"].replace(" ", "") or \
        "从70%提高到90%" in v["benchmark_raw_text"].replace(" ", "")
    assert v["verification_status"] == "verified"
    assert v["effective_date_from"] is None


def test_15_161725_cash_semantics_preserved(by_code):
    """161725 现金利率表述差异必须保留。"""
    f = by_code["161725"]
    texts = set()
    for e in f["extractions"]:
        if e.get("clause_text"):
            texts.add(e["clause_text"])
    cur = [t for t in texts if "金融机构人民币活期存款基准利率" in t]
    assert cur, "当前合同应为金融机构人民币活期存款基准利率"
    db = f["db_benchmark_text"]
    assert "活期存款利率" in db
    assert "金融机构人民币活期存款基准利率" not in db


def test_16_000051_fixed_rate_identified(by_code):
    """000051 固定年化 1% 必须单独识别（按条款文本验证）。"""
    r = M.parse_clause("沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）")
    fixed = [c for c in r["components"] if c["component_type"] == "fixed_rate"]
    assert len(fixed) == 1
    assert fixed[0]["weight"] is None
    assert fixed[0]["fixed_rate_annual"] == 1.0
    # 000051 本轮无归档文件，如实记录
    f = by_code["000051"]
    assert f["audit_status"] == "no_archived_documents"
    assert f["version_count"] == 0


# ---------------------------------------------------------------- 17-19 等级与推断
def test_17_levels_not_upgraded(doc):
    """L1/L2/L3/L4 等级不得被自动升级。"""
    for v in doc["versions"]:
        assert v["evidence_level"] in M.EVIDENCE_LEVELS
    st = doc["summary"]["evidence_level_distribution"]
    assert st["L1"] + st["L2"] + st["L3"] + st["L4"] == \
        doc["summary"]["total_versions"]


def test_18_no_date_inference_in_timeline(tl):
    """历史时间线不能出现无证据的日期推断。"""
    for t in tl["timelines"]:
        for v in t["versions"]:
            if v["effective_date_from"] is None:
                assert v["effective_date_to"] is None
        if t["versions_with_effective_date"] == 0:
            assert t["timeline_complete"] is False


def test_18b_timeline_never_complete_without_dates(tl):
    for t in tl["timelines"]:
        if t["timeline_complete"]:
            assert t["versions_with_effective_date"] >= 2


# ---------------------------------------------------------------- 20-22 保护
def test_19_191_raw_sha_unchanged():
    """原始 191 份文件 SHA 全部不变。"""
    prev = json.loads(PREV_MF.read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_20_previous_stage_files_unchanged(doc):
    """上一阶段 JSON、Manifest、报告全部不变。"""
    pb = doc["previous_stage_untouched"]
    assert pb["unchanged"] is True
    for k, v in pb["before"].items():
        if k.startswith("__") or v is None:
            continue
        p = REPORTS / k
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == v, k


def test_21_db_tables_unchanged(doc):
    """数据库保护表全部不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    for t in d["protected_tables"]:
        assert d["before"]["tables"][t]["row_count"] == \
            d["after"]["tables"][t]["row_count"], t
        assert d["before"]["tables"][t]["content_sha256"] == \
            d["after"]["tables"][t]["content_sha256"], t
    assert d["before"]["integrity_check"] == "ok"
    assert d["before"]["foreign_key_check"] == 0


def test_22_gates_unchanged(doc):
    """所有研究门禁保持原值。"""
    g = doc["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 输出完整性
def test_all_required_outputs_exist():
    for p in (JSON_DOC, TL_DOC, MD_DOC, TL_MD, MF_DOC, PROT_MD):
        assert p.exists(), p.name
        assert p.stat().st_size > 0, p.name


def test_manifest_counts_match(doc, mf):
    assert mf["document_count"] == doc["summary"]["total_documents_scanned"]
    assert mf["documents_with_clause"] == doc["summary"]["documents_with_clause"]


def test_input_head_recorded(doc, tl, mf):
    assert doc["input_head"] == INPUT_HEAD
    assert tl["input_head"] == INPUT_HEAD
    assert mf["input_head"] == INPUT_HEAD


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
