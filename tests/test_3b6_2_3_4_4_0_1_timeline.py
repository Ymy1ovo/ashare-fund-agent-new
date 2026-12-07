"""阶段3B-6.2.3.4.4.0.1 版本时间线与历史公式证据链专项测试。

所有公式断言均从真实归档 PDF 提取原文核验。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"
RAW = EVID / "raw"

INPUT_HEAD = "55f7aa939478cc6038bcbc9288eeadcacdfea68c"
FUND = "001938"
FUND_NAME = "中欧时代先锋"

OLD = "中证500指数收益率*90%+中证综合债券指数收益率*10%"
NEW = "中证800指数收益率*90%+中证综合债指数收益率*10%"


@pytest.fixture(scope="module")
def man():
    return json.loads((EVID / "file_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fml():
    return json.loads(
        (EVID / "benchmark_formula_evidence.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vd():
    return json.loads((EVID / "verdict.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def diff():
    return json.loads(
        (EVID / "contract_diff_report.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def log():
    return json.loads(
        (EVID / "source_search_log.json").read_text(encoding="utf-8"))


def _text(fn, page):
    import pdfplumber
    with pdfplumber.open(str(RAW / fn)) as pdf:
        return re.sub(r"\s+", "", pdf.pages[page - 1].extract_text() or "")


def _npages(fn):
    import pdfplumber
    with pdfplumber.open(str(RAW / fn)) as pdf:
        return len(pdf.pages)


# ---------------------------------------------------------------- 1 旧公式原文
def test_1_old_formula_from_annual_pdf(fml):
    """1. 旧公式必须从真实归档年报 PDF 原文提取。"""
    fn = "001938_annual_report_2025.pdf"
    assert (RAW / fn).exists(), "年报原始PDF必须已归档"
    txt = _text(fn, 8)
    assert "业绩比较基准为" in txt
    assert "中证500指数收益率*90%" in txt
    assert "中证综合债券指数收益率*10%" in txt
    src = [s for s in fml["previous_formula_sources"]
           if s["file"] == fn][0]
    assert src["page"] == 8
    assert src["verified_from_pdf"] is True
    assert OLD == fml["previous_formula"]


def test_2_old_formula_from_interim_pdf(fml):
    """2. 旧公式必须从真实归档中报 PDF 原文提取。"""
    fn = "001938_interim_report_2026.pdf"
    assert (RAW / fn).exists()
    txt = _text(fn, 7)
    assert "中证500指数收益率*90%" in txt
    assert "中证综合债券指数收益率*10%" in txt
    src = [s for s in fml["previous_formula_sources"]
           if s["file"] == fn][0]
    assert src["page"] == 7
    assert src["verified_from_pdf"] is True


def test_3_periodic_reports_fund_identity():
    """3. 定期报告基金代码与名称必须匹配 001938。"""
    for fn in ("001938_annual_report_2025.pdf",
               "001938_interim_report_2026.pdf"):
        joined = "".join(_text(fn, p) for p in (1, 2, 3))
        assert FUND_NAME in joined, fn
        # 报告中应出现基金代码或全称
        assert ("001938" in joined or "中欧时代先锋股票型发起式" in joined), fn


# ---------------------------------------------------------------- 4 SHA
def test_4_sha_matches_manifest(man):
    """4. 原始文件 SHA 与 manifest 一致，且为真实 PDF。"""
    assert len(man["documents"]) == 5
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        assert p.exists(), d["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], d["key"]
        assert p.stat().st_size == d["file_size"], d["key"]
        assert p.read_bytes()[:4] == b"%PDF", d["key"]
        assert d["http_status"] == 200, d["key"]
        assert d["tls_verified"] is True, d["key"]
        assert d["url"].startswith("https://www.zofund.com/"), d["key"]
        assert re.match(r"\d{4}-\d{2}-\d{2}T", d["retrieval_timestamp"])


# ---------------------------------------------------------------- 5-7 10-30 合同
def test_5_contract_20261030_has_new_formula():
    """5. 2026-10-30 合同 p51 确实已是新公式。"""
    txt = _text("001938_contract_20261030.pdf", 51)
    assert "中证800指数收益率*90%" in txt
    assert "中证综合债指数收益率*10%" in txt
    assert "中证500指数收益率" not in txt


def test_6_contract_20261030_not_old_formula_contract(fml):
    """6. 不得把 10-30 合同错误归类为旧公式合同。"""
    ident = fml["contract_20261030_identity"]
    assert ident["contains_new_formula"] is True
    assert ident["classified_as_old_formula_contract"] is False
    assert ident["doc_kind"] == "contract_revision"
    assert ident["legal_applicability_before_20261130"] == "unknown"
    # manifest 中也不得标成 old/current_contract
    man = json.loads((EVID / "file_manifest.json")
                     .read_text(encoding="utf-8"))
    c30 = [d for d in man["documents"]
           if d["key"] == "contract_20261030"][0]
    assert c30["doc_kind"] == "contract_revision"
    # 时间线中 10-30 的 formula 必须是 NEW
    tl = [t for t in fml["version_timeline"]
          if t["doc"] == "001938_contract_20261030.pdf"][0]
    assert tl["formula"] == "NEW"
    assert tl["applicable_from"] is None


def test_7_old_formula_end_date_null(fml):
    """7. 旧公式结束日期必须保留 null，不得推断。"""
    ds = fml["date_semantics"]
    assert ds["old_formula_end_date"] is None
    assert "2026-11-29" not in str(ds.get("old_formula_end_date"))
    ident = fml["contract_20261030_identity"]
    assert any("不得推断旧公式的结束日期" in x for x in ident["must_not_do"])
    assert any("2026-11-29" in x for x in ident["must_not_do"])


# ---------------------------------------------------------------- 8 时间线
def test_8_version_timeline_consistent(fml):
    """8. 新旧公式的来源、页码、版本时间线一致。"""
    tl = fml["version_timeline"]
    assert len(tl) == 4
    olds = [t for t in tl if t["formula"] == "OLD"]
    news = [t for t in tl if t["formula"] == "NEW"]
    assert len(olds) == 2 and len(news) == 2
    # 旧公式文件都早于新公式文件
    for o in olds:
        assert o["publish_date"] < "2026-11-30"
    # 只有现行合同有明确适用起始日
    cur = [t for t in news if t["doc"] == "001938_contract_20261130.pdf"][0]
    assert cur["applicable_from"] == "2026-11-30"
    # 另一份新公式文件必须 unknown
    rev = [t for t in news if t["doc"] == "001938_contract_20261030.pdf"][0]
    assert rev["applicable_from"] is None
    # 来源文件都存在且 SHA 可追溯
    for s in [fml["current_formula_source"]] + fml["previous_formula_sources"]:
        assert (RAW / s["file"]).exists(), s["file"]
        got = hashlib.sha256((RAW / s["file"]).read_bytes()).hexdigest()
        assert got == s["sha256"], s["file"]


def test_9_effective_date_from_notice(fml):
    """9. 生效日期必须来自公告原文。"""
    assert fml["effective_date"] == "2026-11-30"
    assert "2026年11月30日起生效" in fml["effective_date_basis"]
    # 不得把公告发布日期当生效日
    assert fml["date_semantics"]["2026-10-30"].startswith("文件披露日")


# ---------------------------------------------------------------- 10 招募书一致
def test_10_prospectus_formula_consistent(fml):
    """10. 招募说明书 p54 公式必须与现行合同一致（真实PDF原文）。"""
    txt = _text("001938_prospectus_20261130.pdf", 54)
    assert "中证800指数收益率*90%" in txt
    assert "中证综合债指数收益率*10%" in txt
    pf = fml["prospectus_formula"]
    assert pf["page"] == 54
    assert pf["consistent_with_contract"] is True
    assert pf["text"] == fml["current_formula"] == NEW


# ---------------------------------------------------------------- 11 检索日志
def test_11_log_matches_actual_process(log):
    """11. 检索日志必须与实际采集过程一致。"""
    st = log["stages"]
    assert len(st) == 3
    a, b, c = st[0], st[1], st[2]
    # 阶段A：前期枚举，本轮未执行
    assert a["executed_in_this_round"] is False
    assert a["found_pdf_links"] == 16
    # 阶段B：本轮直接下载
    assert b["executed_in_this_round"] is True
    assert "直接下载" in b["name"]
    assert len(b["downloaded"]) == 5
    # 阶段C：PDF 解析
    assert c["executed_in_this_round"] is True
    # 不得声称本轮脚本完成枚举
    assert "未重新执行枚举" in a["note"] or "不声称" in a["note"]
    assert "important_disclaimer" in log


def test_12_tls_verification_enabled(man, log):
    """12. TLS 证书验证必须开启（verify=False 已移除）。"""
    assert man["tls_verification_enabled"] is True
    assert man["verify_false_removed"] is True
    assert log["tls"]["verification_enabled"] is True
    assert log["tls"]["verify_false_removed"] is True
    # 采集脚本中不得出现 verify=False
    src = (ROOT / "scripts/collect_3b6_2_3_4_4_0_001938.py").read_text(
        encoding="utf-8")
    assert "verify=False" not in src, "脚本中仍有 verify=False"


# ---------------------------------------------------------------- 13 全文差异
def test_13_contract_diff_report_matches_test(diff, fml):
    """13. 两版合同全文差异报告必须与测试相符（非单页推断）。"""
    assert diff["executed"] is True
    assert diff["pages_old"] == 80
    assert diff["pages_new"] == 82
    # 实测差异页数
    pages = diff["differing_pages"]
    assert len(pages) == diff["total_differing_pages"] == 11
    assert pages == [1, 2, 24, 75, 76, 77, 78, 79, 80, 81, 82]
    # 公式页一致
    assert diff["formula_page_identical"] is True
    # 只有部分差异页含 T 类关键词
    assert diff["pages_with_tclass_change"] == [2, 75, 76]
    # 不得声称差异集中在 T 类
    assert diff["difference_nature_confirmed"] is False
    assert "集中" not in diff["conclusion"].replace("不声称差异「集中在 T 类份额」", "")


def test_13b_diff_pages_recomputed_live(diff):
    """13b. 现场重算差异页，必须与报告一致（防止报告造假）。"""
    import pdfplumber

    def _pages(fn):
        with pdfplumber.open(str(RAW / fn)) as pdf:
            return [re.sub(r"\s+", "", p.extract_text() or "")
                    for p in pdf.pages]

    a = _pages("001938_contract_20261030.pdf")
    b = _pages("001938_contract_20261130.pdf")
    live = [i + 1 for i in range(max(len(a), len(b)))
            if (a[i] if i < len(a) else "") != (b[i] if i < len(b) else "")]
    assert live == diff["differing_pages"], live
    # 重新核验公式页
    assert a[50] == b[50]
    assert "中证800指数收益率*90%" in a[50]


# ---------------------------------------------------------------- 保护
def test_14_no_other_fund_modified():
    """14. 不得修改其他基金证据及既有历史产物。"""
    prev = json.loads(
        (ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]
    ext = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(ext["canonical_benchmark_versions"]) == 7
    assert len(ext["benchmark_change_events"]) == 1
    assert ext["benchmark_change_events"][0]["fund_code"] == "161005"


def test_15_gates_closed():
    """15. 门禁继续关闭。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


def test_16_gap_register_untouched():
    """16. G001 登记册本轮不修改。"""
    gp = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
         / "evidence_gap_register.json").read_text(encoding="utf-8"))
    # 4.4.0.3 已入账为 resolved：可解决性更新，人工路径仍为 false
    g1 = [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]
    assert g1["status"] == "resolved"
    assert g1["officially_solvable"] is True
    assert g1["manual_path_verified"] is False


# ---------------------------------------------------------------- 反假
def test_17_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_17b_no_empty_collection_pass(man, fml, vd):
    assert len(man["documents"]) == 5
    assert len(fml["version_timeline"]) == 4
    assert fml["current_formula"] == NEW
    assert fml["previous_formula"] == OLD
    assert vd["level"] == "A"
    assert len(vd["corrections_in_this_round"]) == 5


def test_17c_no_keyword_only(fml):
    """17c. 不得只做关键词检查：核验字段间的真实关系。"""
    # 新版合同适用日必须等于公告生效日
    assert fml["current_formula_source"]["publish_date"] == "2026-11-30"
    assert fml["effective_date"] == "2026-11-30"
    # 旧公式两个来源都必须是定期报告且都早于生效日
    for s in fml["previous_formula_sources"]:
        assert s["doc_kind"] in ("annual_report", "interim_report")
        assert s["publish_date"] < fml["effective_date"]
        assert s["sha256"] and len(s["sha256"]) == 64
    # 权重合计
    assert sum(int(c["weight"].rstrip("%")) for c in fml["components"]) == 100
    # 收益口径仍未填
    for c in fml["components"]:
        assert c["return_type"] == "unknown"
    assert fml["cash_rate"] is None
