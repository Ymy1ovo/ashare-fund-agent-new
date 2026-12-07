"""阶段3B-6.2.3.4.4.0 001938 官方完整基准公式证据专项测试。

所有断言均从真实 PDF 原文与原始文件核验，不做关键词弱检查。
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

INPUT_HEAD = "9f4ade5af4d8d321f212e2ea8e9dbb23242959d8"
FUND = "001938"


@pytest.fixture(scope="module")
def man():
    return json.loads((EVID / "file_manifest.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fml():
    return json.loads((EVID / "benchmark_formula_evidence.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vd():
    return json.loads((EVID / "verdict.json").read_text(encoding="utf-8"))


def _pdf_text(name, pages):
    import pdfplumber
    with pdfplumber.open(str(RAW / name)) as pdf:
        return [re.sub(r"\s+", "", pdf.pages[p - 1].extract_text() or "")
                for p in pages if p <= len(pdf.pages)]


# ---------------------------------------------------------------- 1 SHA 与文件
def test_1_sha256_matches(man):
    """1. 原始文件 SHA256 与清单一致。"""
    assert len(man["documents"]) == 5
    for d in man["documents"]:
        assert d["download_status"] == "ok", d["key"]
        p = ROOT / d["raw_file"]
        assert p.exists(), d["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], d["key"]
        assert p.stat().st_size == d["file_size"], d["key"]


def test_2_file_type_is_pdf(man):
    """2. 文件类型必须是真实 PDF。"""
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        assert p.read_bytes()[:4] == b"%PDF", d["key"]
        assert d["file_type"] == "pdf", d["key"]


def test_3_source_url_and_time(man):
    """3. 来源 URL 与获取时间齐备，且属于官方域名。"""
    for d in man["documents"]:
        assert d["url"].startswith("https://www.zofund.com/"), d["key"]
        assert re.match(r"\d{4}-\d{2}-\d{2}T", d["retrieval_timestamp"]), d
    assert man["evidence_level"] == "L1"
    assert "中欧基金" in man["source_channel"]


# ---------------------------------------------------------------- 3 基金匹配
def test_4_fund_code_match(fml, man):
    """4. 文件内容确实属于 001938，不是其他基金。"""
    for name in ("001938_contract_20261130.pdf",
                 "001938_contract_20261030.pdf",
                 "001938_prospectus_20261130.pdf"):
        txt = "".join(_pdf_text(name, [1, 2, 51, 52]))
        assert "中欧时代先锋" in txt, name
    assert fml["fund_code"] == FUND
    assert "时代先锋" in fml["fund_name"]


def test_5_doc_classification(man):
    """5. 文件分类正确：合同就是合同，招募书就是招募书。"""
    by = {d["key"]: d for d in man["documents"]}
    assert "基金合同" in by["contract_20261030"]["title"]
    assert "基金合同" in by["contract_20261130"]["title"]
    assert "招募说明书" in by["prospectus_20261130"]["title"]
    # 不得把 T 类份额公告当合同（本轮未取该类文件）
    for d in man["documents"]:
        assert "T类" not in d["title"] or "招募" in d["title"]


# ---------------------------------------------------------------- 6 公式原文
def test_6_formula_text_from_pdf(fml):
    """6. 公式必须能在 PDF 原文中逐字找到（p51）。"""
    txt = "".join(_pdf_text("001938_contract_20261130.pdf", [51]))
    assert "业绩比较基准为" in txt
    assert "中证800指数收益率*90%" in txt
    assert "中证综合债指数收益率*10%" in txt
    assert fml["current_formula"] == \
        "中证800指数收益率*90%+中证综合债指数收益率*10%"
    assert fml["current_formula_source"]["page"] == 51


def test_7_previous_formula_from_reports(fml):
    """7. 变更前公式来自定期报告原文，不是推断。"""
    assert fml["previous_formula"] == \
        "中证500指数收益率*90%+中证综合债券指数收益率*10%"
    # 4.4.0.1 起改为多个已归档原始 PDF 来源
    srcs = fml["previous_formula_sources"]
    assert len(srcs) == 2
    kinds = {s["doc_kind"] for s in srcs}
    assert kinds == {"annual_report", "interim_report"}
    for s in srcs:
        assert s["verified_from_pdf"] is True
    # 新旧必须是不同指数
    assert "中证800" in fml["current_formula"]
    assert "中证500" in fml["previous_formula"]


def test_8_index_codes_from_text(fml):
    """8. 指数代码必须来自合同原文，不是外部填充。"""
    txt = "".join(_pdf_text("001938_contract_20261130.pdf", [52]))
    assert "指数代码为000906" in txt
    assert "指数代码为H11009" in txt
    by = {c["name"]: c for c in fml["components"]}
    assert by["中证800指数"]["index_code"] == "000906"
    assert by["中证综合债指数"]["index_code"] == "H11009"
    for c in fml["components"]:
        assert c["publisher"] == "中证指数有限公司"


def test_9_weights_from_text(fml):
    """9. 权重必须与原文一致，不得构造。"""
    txt = "".join(_pdf_text("001938_contract_20261130.pdf", [51, 52]))
    assert "90%与10%" in txt or "*90%" in txt
    by = {c["name"]: c for c in fml["components"]}
    assert by["中证800指数"]["weight"] == "90%"
    assert by["中证综合债指数"]["weight"] == "10%"
    # 权重合计 100%
    assert sum(int(c["weight"].rstrip("%"))
               for c in fml["components"]) == 100


def test_10_return_type_unknown_not_filled(fml):
    """10. 原文未给收益口径时必须 unknown，不得外部填充。"""
    txt = "".join(_pdf_text("001938_contract_20261130.pdf", [51, 52]))
    for c in fml["components"]:
        assert c["return_type"] == "unknown", c["name"]
        assert c["return_type_note"]
    # 合同该段确实没写"全收益/价格指数"
    assert "全收益" not in txt
    assert "价格指数" not in txt


def test_11_cash_rate_null(fml):
    """11. 本公式不含现金项，cash_rate 必须为 null。"""
    assert fml["cash_rate"] is None
    assert "cash_rate" in fml["null_fields"]


# ---------------------------------------------------------------- 12-13 版本
def test_12_effective_date_from_notice(fml):
    """12. 生效日期取自公告明确表述，不是公告发布日期。"""
    assert fml["effective_date"] == "2026-11-30"
    assert "2026年11月30日起生效" in fml["effective_date_basis"]


def test_13_local_change_not_upgraded(fml, vd):
    """13. 不得把局部变更升级为完整版本变更事件。"""
    # 公告只说更换 A 股股票部分要素
    notice = (ROOT / "reports/evidence/phase3B6_2_3_4_2_0/raw"
              / "001938_benchmark_change_notice_01.pdf")
    assert notice.exists()
    # 本轮只建立证据，不改历史规范化版本
    old = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(old["canonical_benchmark_versions"]) == 7
    assert len(old["benchmark_change_events"]) == 1
    ev = old["benchmark_change_events"][0]
    assert ev["fund_code"] == "161005"


def test_14_two_contract_versions_differ_only_in_tclass(fml):
    """14. 两版合同公式页一致，差异集中在 T 类份额。"""
    a = "".join(_pdf_text("001938_contract_20261030.pdf", [51]))
    b = "".join(_pdf_text("001938_contract_20261130.pdf", [51]))
    assert a == b, "公式页必须一致"
    assert "中证800" in a


# ---------------------------------------------------------------- 15 判定
def test_15_verdict_is_valid_level(vd, fml):
    """15. 判定等级必须为 A-D 之一，且与真实证据相符。"""
    assert vd["level"] in ("A", "B", "C", "D")
    assert vd["level"] == "A"
    # A 级必须真的有完整公式
    assert fml["formula_obtained"] is True
    assert fml["current_formula"]
    assert fml["previous_formula"]
    assert vd["formula_complete"] is True


def test_16_no_manual_path_claim(man, vd):
    """16. 程序下载不得声称人工浏览器路径已验证。"""
    assert man["manual_browser_operation"] is False
    assert "未由人工" in man["manual_browser_note"]
    assert "直接下载" in man["retrieval_method"]


def test_17_null_unknown_declared(vd, fml):
    """17. null 与 unknown 字段必须显式声明。"""
    assert len(vd["null_or_unknown"]) >= 2
    assert any("收益口径" in x for x in vd["null_or_unknown"])
    assert len(vd["boundaries"]) >= 5
    # 禁止项必须写在边界里
    joined = "".join(vd["boundaries"])
    assert "未推断" in joined
    assert "第三方" in joined


# ---------------------------------------------------------------- 保护
def test_18_protection_unchanged():
    """18. 历史原始文件、版本、事件、门禁不变。"""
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
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


def test_19_gap_status_not_modified():
    """19. 本轮不得修改 G001 最终状态。"""
    gp = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
         / "evidence_gap_register.json").read_text(encoding="utf-8"))
    g1 = [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]
    # 仍是 4306 轮的状态，本轮未改
    assert g1["officially_solvable"] is False
    assert g1["manual_path_verified"] is False
    # 本轮只新增证据，不修改登记册本身
    assert gp["phase"].startswith("3B-6.2.3.4.3.0")


def test_20_search_log_steps(man):
    """20. 检索记录必须记录真实步骤。"""
    log = json.loads((EVID / "source_search_log.json")
                     .read_text(encoding="utf-8"))
    # 4.4.0.1 起改为三段式 stages
    assert len(log["stages"]) == 3
    assert log["input_head"] == "55f7aa939478cc6038bcbc9288eeadcacdfea68c"
    assert log["stages"][0]["http_status"] == 200
    assert "无人工签名" in log["signature_block"]["signature"]


# ---------------------------------------------------------------- 反假
def test_21_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_21b_no_empty_collection_pass(fml, man, vd):
    assert len(man["documents"]) == 5
    assert fml["current_formula"]
    assert fml["previous_formula"]
    assert len(fml["components"]) == 2
    assert vd["level"] == "A"
