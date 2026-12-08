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
        # 4.5.0.3：降级为有限结论，不再断言同样本同权重
        assert c["same_sample_and_weight"] is None
        assert c["same_sample_and_weight_level"] == "not_directly_stated"
        assert "未明文写" in c["same_sample_and_weight_evidence"]
        assert c.get("same_sample_and_weight_limited_conclusion")
    # 原文必须含"区别在于"
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        txt = re.sub(r"\s+", "", pdf.pages[6].extract_text() or "")
    assert "区别在于" in txt
    # 统一编制方案事实——真实断言，禁止 or True 绕过
    assert cmp_["methodology_obtained"] is True
    assert cmp_["independent_methodology_for_tr"] is False
    assert isinstance(cmp_["independent_methodology_for_tr"], bool)
    # 官方编制方案必须真实登记在 manifest 中
    sm = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    meth = sm.get("methodology_sources") or []
    ok_meth = [m for m in meth if m.get("download_status") == "ok"]
    assert ok_meth, "manifest 必须登记已取得的官方编制方案"
    for m in ok_meth:
        pth = ROOT / m["raw_file"]
        assert pth.exists(), m["raw_file"]
        assert hashlib.sha256(pth.read_bytes()).hexdigest() == m["sha256"]
        assert pth.read_bytes()[:4] == b"%PDF"
    # H00300/N00300 无独立方案的 404 检索记录必须有来源与状态
    search = sm.get("independent_methodology_search")
    assert search, "必须登记 TR 指数独立方案的检索记录"
    atts = search["attempts"]
    assert len(atts) == 2
    assert {a["index_code"] for a in atts} == {"H00300", "N00300"}
    for a in atts:
        assert a["http_status"] == 404, a["index_code"]
        assert a["result"] == "not_found"
        assert a["url"].startswith("https://oss-ch.csindex.com.cn/")
        assert a["source_level"].startswith("L1")
    assert search["independent_methodology_for_tr"] is False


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
    # 6 文件 × 3 指数 = 18 条，每条必须有 doc_available 且为 True
    total_records = 0
    for r in tmp["files"]:
        assert set(r["index_status"]) == {"000300", "H00300", "N00300"}
        for code, st in r["index_status"].items():
            assert "doc_available" in st, (r["file"], code)
            assert isinstance(st["doc_available"], bool), (r["file"], code)
            assert st["doc_available"] is True, (r["file"], code)
            assert st["available"] is True, (r["file"], code)
            total_records += 1
    assert total_records == 18, total_records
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
    """13. AST 全面检查：禁止任何恒真断言绕过方式。"""
    import ast
    src = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        ln = node.lineno
        # assert True
        if isinstance(e, ast.Constant) and e.value is True:
            bad.append((ln, "assert True"))
        # assert <expr> or True  /  and True
        if isinstance(e, ast.BoolOp):
            for v in e.values:
                if isinstance(v, ast.Constant) and v.value is True:
                    op = "or" if isinstance(e.op, ast.Or) else "and"
                    bad.append((ln, "assert ... %s True" % op))
        # 条件表达式在字段缺失时默认 true
        if isinstance(e, ast.IfExp):
            if isinstance(e.orelse, ast.Constant) and e.orelse.value is True:
                bad.append((ln, "if-else 默认 True"))
        # 空集合假通过：assert not []
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            if isinstance(e.operand, (ast.List, ast.Dict, ast.Set)):
                if not getattr(e.operand, "elts", getattr(e.operand, "keys", [])):
                    bad.append((ln, "空集合恒真"))
        if isinstance(e, ast.List) and not e.elts:
            bad.append((ln, "空列表恒真"))
    assert not bad, ("发现恒真断言", bad)

    # 禁止 try/except 吞掉断言失败
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for h in node.handlers:
                body_src = ast.dump(ast.Module(body=h.body, type_ignores=[]))
                if "Assert" in body_src and "pass" in body_src:
                    raise AssertionError(
                        f"第 {h.lineno} 行 except 吞掉断言失败")


def test_13b_no_empty_collection(cmp_, tmp, gp):
    assert len(cmp_["candidates"]) == 3
    assert len(tmp["files"]) == 6
    assert len(gp["gaps"]) == 14


def test_13c_no_keyword_only(cmp_):
    """13c. 不靠关键词：核验真实字段关系与 PDF 原文。"""
    # 三个候选证据等级按原文对应强度分级，不得一律写成 official_direct
    lv = {k: v["self_return_type_evidence_level"]
          for k, v in cmp_["candidates"].items()}
    assert lv["000300"] == "official_direct"
    assert lv["N00300"] == "official_direct"
    # H00300 的「税前」由公式段落对照推出，非并列句直接赋予
    assert lv["H00300"] == "official_direct_name"
    # 三者不得完全同级（否则说明没区分对应强度）
    assert len(set(lv.values())) >= 2, lv
    # 税处理等级必须逐指数可区分
    assert cmp_["candidates"]["N00300"]["tax_treatment_level"] == \
        "official_direct"
    assert cmp_["candidates"]["H00300"]["tax_treatment_level"] == \
        "derived_by_formula_contrast"
    # 引文必须真实出现在对应页
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        pages = {i + 1: re.sub(r"\s+", "", pg.extract_text() or "")
                 for i, pg in enumerate(pdf.pages)}
    # 引文必须与具体指数、页码真实对应（分指数核验关键片段）
    KEY_PHRASES = {
        "000300": ("凡有样本除息", "不予修正", "任其自然回落"),
        "H00300": ("全收益指数=T-1日全收益指数收盘点位", "开盘参考价"),
        "N00300": ("税后开盘参考价格", "适用税率为10%"),
    }
    for code, phrases in KEY_PHRASES.items():
        src = cmp_["candidates"][code]["self_return_type_source"]
        page_txt = pages[src["page"]]
        for ph in phrases:
            assert ph in page_txt, (code, src["page"], ph)
        # 引文本身的核心片段也必须出现在该页
        q = re.sub(r"\s+", "", src["quote"])
        core = q[:10]
        assert core in page_txt, (code, src["page"], core)
    # 编制方案确为 16 页
    assert len(pages) == 16


# ---------------------------------------------------------------- 14 收益规则精确对应
def test_14_tax_rule_per_index_precise(cmp_):
    """14. 三种指数收益处理规则必须逐指数精确对应，不得靠同页共现。"""
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        p7 = re.sub(r"\s+", "", pdf.pages[6].extract_text() or "")
        p8 = re.sub(r"\s+", "", pdf.pages[7].extract_text() or "")

    # 000300：p8 中独立单列，与另两者分开陈述
    # PDF 提取可能插入不可见分隔符，分段核验关键短语
    for ph in ("除息", "凡有样本除息", "沪深300指数不予修正", "任其自然回落"):
        assert ph in p8, ph
    assert "沪深300全收益指数、沪深300净收益指数在样本除息日前" in p8
    c0 = cmp_["candidates"]["000300"]
    assert c0["self_return_type_source"]["page"] == 8
    assert c0["correspondence_strength"].startswith("**独立单列**")

    # N00300：p7 净收益段落逐字写「税后」「适用税率为10%」
    assert "税后开盘参考价格" in p7
    assert "适用税率为10%" in p7
    cn = cmp_["candidates"]["N00300"]
    assert cn["tax_treatment_level"] == "official_direct"
    assert cn["tax_treatment"] == "after_tax_10pct"

    # H00300：全收益公式段不得含「税后」——证明税前是推导而非直给
    qh = cn["self_return_type_source"]["quote"]
    # 全收益段与净收益段在原文中是分开的两段
    assert "沪深300全收益指数：" in p7
    assert "沪深300净收益指数：" in p7
    ch = cmp_["candidates"]["H00300"]
    assert ch["tax_treatment_level"] == "derived_by_formula_contrast"
    assert ch["tax_treatment"] == "pre_tax"
    # 全收益段本身不含"税后"
    seg_start = p7.find("沪深300全收益指数：")
    seg_end = p7.find("沪深300净收益指数：")
    assert seg_start > 0 and seg_end > seg_start
    total_seg = p7[seg_start:seg_end]
    assert "税后" not in total_seg, "全收益段不应出现『税后』"
    assert "适用税率" not in total_seg


def test_15_cannot_use_cooccurrence_as_proof(cmp_):
    """15. 不得仅以同页同时出现「税前」「税后」作为 H00300 是税前的证据。"""
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        p7 = re.sub(r"\s+", "", pdf.pages[6].extract_text() or "")
    # 首句确实是并列句（同时含税前、税后），不能直接赋予对应关系
    first = p7[:60]
    assert "税前" in first and "税后" in first
    # 必须显式记录这是并列句，并说明对应关系来自公式段落对照
    ch = cmp_["candidates"]["H00300"]
    assert "并列句" in ch["correspondence_strength"]
    assert ch["tax_treatment_level"] != "official_direct"


def test_16_same_sample_limited_conclusion(cmp_):
    """16. 同样本同权重结论必须降级为有限的官方支持结论。"""
    import pdfplumber
    with pdfplumber.open(str(METHOD_PDF)) as pdf:
        full = "\n".join(re.sub(r"\s+", "", pg.extract_text() or "")
                         for pg in pdf.pages)
    # 原文确实没有明文写"相同样本""相同权重"
    for phrase in ("三者使用相同样本", "相同权重计算方法"):
        assert phrase not in full, phrase
    for code in ("000300", "H00300", "N00300"):
        c = cmp_["candidates"][code]
        # 不得断言为已确认
        assert c["same_sample_and_weight"] is None, code
        assert c["same_sample_and_weight_level"] == "not_directly_stated"
        # 必须给出有限结论
        lim = c["same_sample_and_weight_limited_conclusion"]
        assert "在分红派息处理上" in lim
        assert "不等于" in lim or "不构成" in lim


def test_17_independent_methodology_search_recorded(cmp_):
    """17. H00300/N00300 无独立方案的检索记录必须完整。"""
    sm = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    search = sm["independent_methodology_search"]
    assert search["independent_methodology_for_tr"] is False
    assert isinstance(search["independent_methodology_for_tr"], bool)
    atts = search["attempts"]
    assert len(atts) == 2
    codes = {a["index_code"] for a in atts}
    assert codes == {"H00300", "N00300"}
    for a in atts:
        assert a["http_status"] == 404
        assert a["result"] == "not_found"
        assert a["url"].startswith("https://oss-ch.csindex.com.cn/")
        assert a["source_level"].startswith("L1")
        assert a["checked_at"]
    # 与 comparison 中的标记一致
    assert cmp_["independent_methodology_for_tr"] is False
    assert cmp_["methodology_obtained"] is True
