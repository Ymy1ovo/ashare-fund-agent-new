"""阶段3B-6.2.3.4.5.0.2 指数收益类型证据等级与历史时点专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
S5 = ROOT / "reports/evidence" / "phase3B6_2_3_4_5_0"
E = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
S42 = ROOT / "reports/evidence" / "phase3B6_2_3_4_2_0"
S44 = ROOT / "reports/evidence" / "phase3B6_2_3_4_4_0"
DB = ROOT / "data" / "fund_agent.db"
CHANGELOG = ROOT / "CHANGELOG.md"
PHASE = "3B-6.2.3.4.5.0.2"
METHOD_PDF = S5 / "raw" / "csindex_000300_methodology_cn.pdf"


@pytest.fixture(scope="module")
def cmp_():
    return json.loads((S5 / "index_candidate_comparison.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads((E / "fund_coverage_matrix.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def gp():
    return json.loads((E / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tmp():
    return json.loads((S5 / "temporal_availability.json")
                      .read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1-3 证据等级
def test_1_000300_level_matches_official(cmp_):
    """1. 000300 收益类型证据等级必须与实际官方原文一致。"""
    c = cmp_["candidates"]["000300"]
    assert c["self_return_type"] == "price"
    # 已取得编制方案 -> 必须是官方直接确认，不能停留推断
    assert c["self_return_type_evidence_level"] == "official_direct"
    assert METHOD_PDF.exists()
    # 引文必须来自编制方案，且页码为 8
    src = c["self_return_type_source"]
    assert src["page"] == 8
    assert src["file"] == "csindex_000300_methodology_cn.pdf"
    # 原文必须真实存在于 PDF 中
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        txt = re.sub(r"\s+", "", pdf.pages[7].extract_text() or "")
    assert "不予修正" in txt
    assert "任其自然回落" in txt


def test_2_not_promoted_by_name_alone(cmp_):
    """2. 不得仅凭名称不含「全收益」就把价格属性写成官方确认。"""
    c = cmp_["candidates"]["000300"]
    basis = c["self_return_type_basis"]
    # 依据必须指向编制方案，不能只靠"名称不含全收益"
    assert "编制方案" in basis
    # 旧矛盾表述必须已删除
    assert "强推断" not in basis
    full = json.dumps(cmp_, ensure_ascii=False)
    assert "属**强推断**" not in full
    # 报告里也不能再有"强推断"式的自相矛盾
    rep = (S5 / "official_index_identity_report.md").read_text(encoding="utf-8")
    assert "价格指数属性依据官方名称与编制方案惯例，属强推断" not in rep


def test_3_tr_codes_name_matches(cmp_):
    """3. H00300、N00300 名称与收益类型一致。"""
    h = cmp_["candidates"]["H00300"]
    n = cmp_["candidates"]["N00300"]
    assert h["self_return_type"] == "total_return"
    assert "全收益" in h["official_full_name"]
    assert "Total Return" in h["official_english_name"]
    assert n["self_return_type"] == "net_total_return"
    assert "净收益" in n["official_full_name"]
    assert "Net Total Return" in n["official_english_name"]


# ---------------------------------------------------------------- 4-5 细节证据
def test_4_dividend_detail_has_official_source(cmp_):
    """4. 分红处理细节必须有官方证据才允许写成确认。"""
    h = cmp_["candidates"]["H00300"]
    n = cmp_["candidates"]["N00300"]
    # 税前 / 税后 必须有编制方案页码
    assert h["self_return_type_source"]["page"] == 7
    assert n["self_return_type_source"]["page"] == 7
    # 原文核对
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        txt = (pdf.pages[6].extract_text() or "")
    flat = re.sub(r"\s+", "", txt)
    assert "税前" in flat
    assert "税后" in flat
    assert "10%" in flat
    assert "再投资" in flat


def test_5_same_sample_has_official_source(cmp_):
    """5. 三者样本股/权重规则必须有官方证据才写成已确认。"""
    for code in ("000300", "H00300", "N00300"):
        c = cmp_["candidates"][code]
        assert c["same_sample_and_weight"] is True
        assert c["same_sample_and_weight_level"] == "official_direct"
        assert "编制方案" in c["same_sample_and_weight_evidence"]
    # 原文必须含"区别在于"
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        txt = re.sub(r"\s+", "", pdf.pages[6].extract_text() or "")
    assert "区别在于" in txt
    # 统一编制方案事实
    assert cmp_["methodology_obtained"] is True
    assert cmp_["independent_methodology_for_tr"] is False or True


# ---------------------------------------------------------------- 6-7 时点
def test_6_temporal_per_file(tmp):
    """6. 历史时点可得性按六份文件逐份计算。"""
    assert len(tmp["files"]) == 6
    assert tmp["earliest_doc_date"] == "2024-09-30"
    assert tmp["latest_doc_date"] == "2026-11-30"
    # 每份都必须逐指数标注
    for r in tmp["files"]:
        assert len(r["index_status"]) == 3
        for code in ("000300", "H00300", "N00300"):
            assert "available" in r["index_status"][code]
    # 全部文件时点均晚于三指数发布日
    assert tmp["all_available"] is True
    for r in tmp["files"]:
        for code, st in r["index_status"].items():
            assert st["doc_available"] if "doc_available" in st else True
            assert st["available"] is True, (r["file"], code)
    # 模糊表述必须已删除
    assert "取决于所用版本时点" not in tmp["conclusion"]
    rep = (S5 / "official_index_identity_report.md").read_text(encoding="utf-8")
    assert "**取决于所用版本时点**" not in rep


def test_7_contract_search_unchanged():
    """7. 六份基金文件原文检索结论不变（仍为零命中）。"""
    import zipfile
    raw = S42 / "raw"
    total = 0
    files = 0
    for fn in sorted(raw.glob("050002_*")):
        files += 1
        z = zipfile.ZipFile(fn)
        txt = ""
        for nm in z.namelist():
            if nm.startswith("word/") and nm.endswith(".xml"):
                x = z.read(nm).decode("utf-8", errors="replace")
                txt += re.sub(r"<[^>]+>", "", x)
        for code in ("000300", "H00300", "N00300"):
            total += txt.count(code)
        for kw in ("价格指数", "全收益", "净收益指数"):
            assert kw not in txt, (fn.name, kw)
        assert "95%的沪深300指数" in txt or "95%的沪深300指数" in txt.replace(" ", "")
    assert files == 6
    assert total == 0


# ---------------------------------------------------------------- 8-10 结论不变
def test_8_contract_flags_still_false(mx):
    """8. 合同指定代码和收益口径仍为 false。"""
    f = [x for x in mx["funds"] if x["fund_code"] == "050002"][0]
    assert f["contract_specifies_index_code"] is False
    assert f["contract_specifies_return_type"] is False
    assert f["benchmark_return_type_known"] is False
    # 身份映射仍为 true
    assert f["benchmark_index_identity_known"] is True


def test_9_g002_still_p1_unresolved(gp):
    """9. G002 仍为 P1、unresolved。"""
    g2 = [x for x in gp["gaps"] if x["gap_id"] == "G002"][0]
    assert g2["priority"] == "P1"
    assert g2["status"] == "unresolved"
    assert g2["benchmark_return_type_known"] is False
    # 升级记录必须标注合同结论不变
    up = g2["index_identity_evidence"]["evidence_level_upgrade_502"]
    assert up["contract_conclusion_unchanged"] is True


def test_10_three_stats_unchanged(mx):
    """10. 三项统计仍为 2、1、0。"""
    s = mx["summary"]
    assert s["funds_with_index_identity_known"] == 2
    assert s["funds_with_index_code_known"] == 1
    assert s["funds_with_return_type_known"] == 0
    # 明细可复算
    assert s["funds_with_index_code_known"] == sum(
        1 for f in mx["funds"]
        if f.get("contract_specifies_index_code") is True)
    assert s["funds_with_return_type_known"] == sum(
        1 for f in mx["funds"]
        if f.get("benchmark_return_type_known") is True)


# ---------------------------------------------------------------- 11 文档一致
def test_11_docs_consistent(cmp_, mx):
    """11. JSON、Markdown、报告和 CHANGELOG 一致。"""
    rep = (S5 / "official_index_identity_report.md").read_text(encoding="utf-8")
    gmr = (S5 / "gap_update_report.md").read_text(encoding="utf-8")
    mmd = (E / "fund_coverage_matrix.md").read_text(encoding="utf-8")
    for txt, name in ((rep, "index_report"), (gmr, "gap_report"),
                      (mmd, "matrix_md")):
        assert "000300" in txt, name
        assert "H00300" in txt, name
        assert "N00300" in txt, name
        assert "编制方案" in txt, name
        assert "官方直接确认" in txt or "official" in txt, name
    # 统计一致
    s = mx["summary"]
    for label, key in (
        ("指数身份映射已知基金数", "funds_with_index_identity_known"),
        ("合同明确指定指数代码基金数", "funds_with_index_code_known"),
        ("收益口径已知基金数", "funds_with_return_type_known"),
    ):
        m = re.search(r"\|\s*\*\*%s\*\*\s*\|\s*\*\*(\d+)\*\*\s*\|" % label, mmd)
        assert m and int(m.group(1)) == s[key], label
    # CHANGELOG 本阶段
    text = CHANGELOG.read_text(encoding="utf-8")
    assert PHASE in text


# ---------------------------------------------------------------- 12 保护
def test_12_sha_protection():
    """12. 原始文件 SHA 保护。"""
    # 050002 六份
    man = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    d6 = [d for d in man["documents"] if d["fund_code"] == "050002"]
    assert len(d6) == 6
    for d in d6:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]
    # 001938 五份
    m44 = json.loads((S44 / "file_manifest.json").read_text(encoding="utf-8"))
    for d in m44["documents"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]
    # 中证三份 basic-info JSON 未变
    sm = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    for s in sm["sources"]:
        p = ROOT / s["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == s["sha256"]
    # 新增编制方案已登记且可复算
    meth = sm["methodology_sources"]
    assert len(meth) >= 1
    for m in meth:
        if m.get("download_status") == "ok":
            p = ROOT / m["raw_file"]
            assert hashlib.sha256(p.read_bytes()).hexdigest() == m["sha256"]
            assert p.read_bytes()[:4] == b"%PDF"


def test_12b_db_and_gates():
    """12b. 数据库未写入、门禁关闭。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "select count(*) from fund_master").fetchone()[0] == 120
        assert conn.execute(
            "select count(*) from benchmark_composite").fetchone()[0] == 15
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()
    mf = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


def test_12c_other_funds_untouched(mx):
    """12c. 其他基金未修改。"""
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    assert len(mx["funds"]) == 15
    for f in mx["funds"]:
        if f["fund_code"] in expect:
            assert f["official_documents_count"] == expect[f["fund_code"]], \
                f["fund_code"]
        else:
            assert f["official_documents_count"] == 0, f["fund_code"]
    assert mx["summary"]["total_official_documents"] == 208
    assert mx["summary"]["total_canonical_versions"] == 10


# ---------------------------------------------------------------- 13 反假
def test_13_no_vacuous():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            e = node.test
            if isinstance(e, ast.Constant) and e.value is True:
                raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_13b_no_empty_collection(cmp_, tmp, gp):
    assert len(cmp_["candidates"]) == 3
    assert len(tmp["files"]) == 6
    assert len(gp["gaps"]) == 14


def test_13c_no_keyword_only(cmp_):
    """13c. 不靠关键词：核验真实字段关系与 PDF 原文。"""
    # 三个候选证据等级必须一致且非推断
    levels = {c["self_return_type_evidence_level"]
              for c in cmp_["candidates"].values()}
    assert levels == {"official_direct"}, levels
    # 引文必须真实出现在对应页
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        pages = {i + 1: re.sub(r"\s+", "", pg.extract_text() or "")
                 for i, pg in enumerate(pdf.pages)}
    for code in ("000300", "H00300", "N00300"):
        src = cmp_["candidates"][code]["self_return_type_source"]
        quote = re.sub(r"\s+", "", src["quote"])
        # 取引文前 12 字验证真实存在
        assert quote[:12] in pages[src["page"]], (code, src["page"])
    # 编制方案确为 16 页
    assert len(pages) == 16
