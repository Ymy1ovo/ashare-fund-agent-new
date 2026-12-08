"""阶段3B-6.2.3.4.4.0.3 G001 入账与覆盖矩阵更新专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
SRC = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"
RAW = SRC / "raw"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "ba7281273b0f93cae9872922a588de97052b8587"
NEW = "中证800指数收益率*90%+中证综合债指数收益率*10%"
OLD = "中证500指数收益率*90%+中证综合债券指数收益率*10%"


@pytest.fixture(scope="module")
def gp():
    return json.loads((EVID / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads((EVID / "fund_coverage_matrix.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def src():
    return json.loads((SRC / "file_manifest.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def g1(gp):
    return [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]


@pytest.fixture(scope="module")
def f938(mx):
    return [x for x in mx["funds"] if x["fund_code"] == "001938"][0]


# ---------------------------------------------------------------- 1-3 G001 状态
def test_1_g001_exists_and_resolved(gp, g1):
    """1. G001 存在且状态为 resolved。"""
    assert len(gp["gaps"]) == 14, "原有 14 条缺口必须全部保留"
    assert g1["status"] == "resolved"
    assert g1["gap_id"] == "G001"
    assert g1["fund_code"] == "001938"


def test_2_g001_priority_p0_kept(g1):
    """2. G001 历史优先级 P0 必须保留。"""
    assert g1["priority"] == "P0"
    # 原始记录留痕
    assert g1.get("previous_fields_4403")
    assert g1["previous_fields_4403"]["status"] is None or \
        g1["previous_fields_4403"].get("status") != "resolved"


def test_3_resolution_evidence_links_five_files(g1):
    """3. G001 解决证据必须关联五份文件。"""
    re_ = g1["resolution_evidence"]
    assert re_["documents_count"] == 5
    files = {d["file"] for d in re_["documents"]}
    assert files == {
        "001938_contract_20261130.pdf",
        "001938_contract_20261030.pdf",
        "001938_prospectus_20261130.pdf",
        "001938_annual_report_2025.pdf",
        "001938_interim_report_2026.pdf",
    }
    for d in re_["documents"]:
        assert len(d["sha256"]) == 64
        assert d["doc_kind"]
        assert d["publish_date"]
        assert d["url"].startswith("https://www.zofund.com/")


def test_4_five_files_sha_match_manifest(g1, src):
    """4. 五份文件 SHA 与已验收 manifest 一致。"""
    by = {d["key"]: d for d in src["documents"]}
    for d in g1["resolution_evidence"]["documents"]:
        key = d["file"].replace("001938_", "").replace(".pdf", "")
        assert key in by, key
        rec = by[key]
        assert d["sha256"] == rec["sha256"], key
        p = ROOT / rec["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], key


# ---------------------------------------------------------------- 5-8 公式事实
def test_5_formulas_from_real_pdfs(g1):
    """5. 现行与历史公式必须与真实 PDF 原文一致。"""
    import pdfplumber

    def t(fn, pg):
        with pdfplumber.open(str(RAW / fn)) as pdf:
            return re.sub(r"\s+", "", pdf.pages[pg - 1].extract_text() or "")

    re_ = g1["resolution_evidence"]
    assert re_["current_formula"]["formula"] == NEW
    ct = t("001938_contract_20261130.pdf", 51)
    assert "中证800指数收益率*90%" in ct
    assert "中证综合债指数收益率*10%" in ct

    assert re_["previous_formula"]["formula"] == OLD
    for s in re_["previous_formula"]["sources"]:
        txt = t(s["file"], s["page"])
        assert "中证500指数收益率*90%" in txt, s["file"]
        assert "中证综合债券指数收益率*10%" in txt, s["file"]


def test_6_weights_90_10(g1):
    """6. 新公式权重必须为 90% / 10%。"""
    comps = g1["resolution_evidence"]["index_identity"]["components"]
    assert len(comps) == 2
    by = {c["name"]: c for c in comps}
    assert by["中证800指数"]["weight"] == "90%"
    assert by["中证综合债指数"]["weight"] == "10%"
    assert sum(int(c["weight"].rstrip("%")) for c in comps) == 100


def test_7_return_types_unknown(g1):
    """7. 两个指数收益口径必须为 unknown。"""
    comps = g1["resolution_evidence"]["index_identity"]["components"]
    for c in comps:
        assert c["return_type"] == "unknown", c["name"]
    assert any("收益口径" in x for x in g1["missing_evidence"])


def test_8_cash_rate_null(g1):
    """8. 现金基准必须为 null。"""
    # JSON 中无现金基准值 -> null 语义
    assert "cash_rate" not in g1["resolution_evidence"] or \
        g1["resolution_evidence"].get("cash_rate") is None
    # 4.4.0.4：现金项已确认不存在，不再作为待补证据
    assert not any("现金" in x for x in g1["missing_evidence"])


def test_9_old_formula_end_date_null(g1):
    """9. 旧公式结束日期必须为 null。"""
    assert any("旧基准公式的结束日期" in x for x in g1["missing_evidence"])
    # 不得出现任何具体结束日期
    blob = json.dumps(g1, ensure_ascii=False)
    assert "2026-11-29" not in blob, "不得推断 2026-11-29 为最后适用日"


def test_10_contract_1030_applicability_unknown(g1):
    """10. 10 月 30 日合同法律适用状态必须为 unknown。"""
    blob = json.dumps(g1, ensure_ascii=False)
    assert "2026-10-30" in blob
    assert any("法律适用状态" in x for x in g1["missing_evidence"])
    d = [x for x in g1["resolution_evidence"]["documents"]
         if x["file"] == "001938_contract_20261030.pdf"]
    assert d and d[0]["doc_kind"] == "contract_revision"


# ---------------------------------------------------------------- 11-12 人工字段
def test_11_manual_path_not_true(g1):
    """11. manual_path_verified 不得因程序下载变为 true。"""
    assert g1["manual_path_verified"] is False
    assert g1.get("manual_path_note")
    assert "程序" in g1["manual_path_note"]
    # 全库仍无 manual_path_verified=true
    gp = json.loads((EVID / "evidence_gap_register.json")
                    .read_text(encoding="utf-8"))
    assert all(not x.get("manual_path_verified") for x in gp["gaps"])


def test_12_review_flags_not_confused(g1):
    """12. manual_review_path_available 与 completed 不得混淆。"""
    assert g1["manual_review_path_available"] is True
    assert g1["manual_review_completed"] is False
    note = g1.get("review_scope_note") or ""
    assert "不等于人工复核完成" in note or "尚未完成人工逐页复核" in note


# ---------------------------------------------------------------- 13-14 矩阵
def test_13_matrix_matches_evidence(f938, g1, src):
    """13. 001938 矩阵字段与证据 JSON 一致。"""
    # 文件数：原 2 + 新 5
    assert f938["official_documents_count"] == 7
    assert f938["source_file_count"] == 7
    assert len(f938["source_file_ids"]) == 7
    # 5 份新文件必须在清单内
    for d in g1["resolution_evidence"]["documents"]:
        assert d["file"] in f938["source_file_ids"], d["file"]
    # 现行文件已取得
    assert f938["current_contract_available"] is True
    assert f938["current_prospectus_available"] is True
    # 公式与权重完整
    assert f938["benchmark_formula_complete"] is True
    assert f938["component_weights_complete"] is True
    # 指数身份已知，收益口径未知
    assert f938["benchmark_index_identity_known"] is True
    assert f938["benchmark_return_type_known"] is False
    # 4.4.0.4：现金项已确认不存在 -> true
    assert f938["cash_component_semantics_known"] is True
    # 生效日已知，历史结束日未知
    assert f938["effective_date_known"] is True
    assert f938["historical_end_date_known"] is False
    assert f938["evidence_status"] == "complete_official_formula"
    assert f938["element_change_only"] is False


def test_14_file_count_vs_version_count(f938):
    """14. 文件数与版本数不得混淆。"""
    # 未取得完整历史合同 -> 历史版本数 0
    assert f938["historical_versions_count"] == 0
    # 未执行规范化入库 -> canonical 版本数不增加
    assert f938["canonical_version_count"] == 0
    # 文件数 7 != 版本数 0
    assert f938["official_documents_count"] != f938["canonical_version_count"]
    # 定期报告不得计作完整历史合同
    assert f938["historical_prospectus_available"] is False


# ---------------------------------------------------------------- 15 统计
def test_15_active_p0_zero(gp):
    """15. G001 不再计入活动 P0 统计。"""
    s = gp["summary"]
    assert s["total_gaps"] == 14
    assert s["resolved_gaps"] == 1
    assert s["active_gaps"] == 13
    assert s["resolved_gap_ids"] == ["G001"]
    # 历史分布仍含 1 个 P0
    assert s["priority_distribution"]["P0"] == 1
    # 活动分布 P0 为 0
    assert s["active_priority_distribution"]["P0"] == 0
    assert s["active_p0_count"] == 0


def test_15b_stats_dynamic(gp, mx):
    """15b. 统计必须由明细动态计算，不得硬编码。"""
    gaps = gp["gaps"]
    s = gp["summary"]
    assert s["resolved_gaps"] == sum(
        1 for g in gaps if g.get("status") == "resolved")
    assert s["active_gaps"] == sum(
        1 for g in gaps if g.get("status") != "resolved")
    act = [g for g in gaps if g.get("status") != "resolved"]
    for k in ("P0", "P1", "P2", "P3"):
        assert s["active_priority_distribution"][k] == sum(
            1 for g in act if g["priority"] == k)
    # 矩阵统计与明细一致
    ms = mx["summary"]
    funds = mx["funds"]
    assert ms["total_official_documents"] == sum(
        f["official_documents_count"] for f in funds)
    assert ms["total_canonical_versions"] == sum(
        f["canonical_version_count"] for f in funds)
    assert ms["funds_complete_official_formula"] == sum(
        1 for f in funds
        if f["evidence_status"] == "complete_official_formula")
    # 4.5.0.1 起：合同代码统计不得用 benchmark_index_identity_known
    assert ms["funds_with_index_code_known"] == sum(
        1 for f in funds if f.get("contract_specifies_index_code") is True)
    assert ms["funds_with_index_identity_known"] == sum(
        1 for f in funds if f.get("benchmark_index_identity_known") is True)


def test_15c_001938_status_upgraded(mx):
    """001938 从 partial 升级为 complete，文档数 203->208。"""
    s = mx["summary"]
    assert s["total_official_documents"] == 208
    assert s["total_funds"] == 15
    assert s["funds_complete_official_formula"] == 8
    assert s["funds_partial_official_formula"] == 0
    # canonical 版本总数不变（未执行规范化入库）
    assert s["total_canonical_versions"] == 10


# ---------------------------------------------------------------- 16-17 保护
def test_16_other_funds_untouched(mx):
    """16. 其他 14 只基金的原始证据事实不变。"""
    funds = mx["funds"]
    assert len(funds) == 15
    # 除 001938 外，文件数必须与历史一致
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    for f in funds:
        if f["fund_code"] == "001938":
            continue
        if f["fund_code"] in expect:
            assert f["official_documents_count"] == expect[f["fund_code"]], \
                f["fund_code"]
        else:
            assert f["official_documents_count"] == 0, f["fund_code"]
    # 其他基金不得出现 4403 标记
    for f in funds:
        if f["fund_code"] != "001938":
            assert "previous_fields_4403" not in f, f["fund_code"]


def test_17_historical_files_versions_unchanged():
    """17. 原有 191 份历史文件与 7 个规范化版本不变。"""
    prev = json.loads(
        (ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]
    ext = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(ext["canonical_benchmark_versions"]) == 7
    assert len(ext["benchmark_change_events"]) == 1
    assert ext["benchmark_change_events"][0]["fund_code"] == "161005"
    # 12 份新增历史归档
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


# ---------------------------------------------------------------- 18-20 一致性
def test_18_gap_json_md_consistent(gp):
    """18. 缺口登记册 JSON/MD 一致。"""
    md = (EVID / "evidence_gap_register.md").read_text(encoding="utf-8")
    assert "3B-6.2.3.4." in md
    assert INPUT_HEAD in md
    for g in gp["gaps"]:
        assert g["gap_id"] in md, g["gap_id"]
        assert g.get("status") or "unresolved" in md
    s = gp["summary"]
    assert "**%d**" % s["total_gaps"] in md
    assert "**%d**" % s["active_gaps"] in md
    # G001 解决记录必须出现
    assert "G001 已解决记录" in md
    assert NEW in md
    assert OLD in md


def test_19_matrix_json_md_consistent(mx):
    """19. 覆盖矩阵 JSON/MD 一致。"""
    md = (EVID / "fund_coverage_matrix.md").read_text(encoding="utf-8")
    assert "3B-6.2.3.4." in md
    s = mx["summary"]
    assert "**%d**" % s["total_funds"] in md
    assert "**%d**" % s["total_official_documents"] in md
    for f in mx["funds"]:
        assert f["fund_code"] in md, f["fund_code"]
    # 001938 详细节
    assert "001938" in md
    f9 = [x for x in mx["funds"] if x["fund_code"] == "001938"][0]
    for x in f9["source_file_ids"]:
        assert x in md, x


def test_20_priority_matches_active(gp):
    """20. 优先级报告与活动缺口统计一致。"""
    t = (EVID / "priority_recommendation.md").read_text(encoding="utf-8")
    s = gp["summary"]
    assert "3B-6.2.3.4." in t
    assert INPUT_HEAD in t
    # 必须明确 G001 已解决且不再是活动缺口
    assert "已解决" in t and "G001" in t
    # 活动 P0 数量必须写 0
    assert "当前未解决 P0 = %d" % s["active_p0_count"] in t
    assert s["active_p0_count"] == 0
    # 不得再把 001938 列为第 1 顺位待办
    assert "第1顺位：完整新旧基准公式缺失" not in t
    # 未解决的 P1 缺口必须出现
    assert "G002" in t and "G004" in t and "G003" in t
    # 001938 未闭合事项必须写清
    assert "unknown" in t and "null" in t
    # 门禁说明
    assert "false" in t


# ---------------------------------------------------------------- 21-22 门禁
def test_21_no_database_write():
    """21. 数据库不写入（只读校验）。"""
    import sqlite3
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "select count(*) from fund_master").fetchone()[0] == 120
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_22_gates_closed():
    """22. 门禁继续关闭。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 23 反假
def test_23_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_23b_no_empty_collection_pass(gp, mx, g1):
    assert len(gp["gaps"]) == 14
    assert len(mx["funds"]) == 15
    assert g1["resolution_evidence"]["documents_count"] == 5
    assert len(g1["missing_evidence"]) >= 3
    md = (EVID / "priority_recommendation.md").read_text(encoding="utf-8")
    assert len(md) > 1000


def test_23c_no_keyword_only(gp, mx, f938):
    """23c. 不靠关键词：核验真实字段关系与真实文件。"""
    # G001 resolved 必须有真实文件支撑
    g1 = [g for g in gp["gaps"] if g["gap_id"] == "G001"][0]
    for d in g1["resolution_evidence"]["documents"]:
        key = d["file"].replace("001938_", "").replace(".pdf", "")
        rec = [x for x in json.loads(
            (SRC / "file_manifest.json").read_text(encoding="utf-8"))["documents"]
            if x["key"] == key][0]
        p = ROOT / rec["raw_file"]
        assert p.exists(), rec["raw_file"]
        assert p.read_bytes()[:4] == b"%PDF"
    # 矩阵文件数与 source_file_ids 长度一致
    assert f938["official_documents_count"] == len(f938["source_file_ids"])
    # document_kinds 之和等于文件数
    assert sum(f938["document_kinds"].values()) == \
        f938["official_documents_count"]
    # 活动缺口中不含 G001
    assert "G001" not in gp["summary"]["active_gap_ids"]
    assert "G001" in gp["summary"]["resolved_gap_ids"]
