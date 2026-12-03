"""阶段3B-6.2.3.4.1.0.1 基准去重、语义变更识别与扫描件复核专项测试。"""
from __future__ import annotations

import hashlib
import json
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
PREV_MF = REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json"
INPUT_HEAD = "7f1564b167ec29409c5452af4d05a98607a50d68"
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


def _sig(text):
    return M.parse_clause(text)["semantic_signature"]


def _vers(doc, code):
    return [v for v in doc["canonical_benchmark_versions"]
            if v["fund_code"] == code]


# ---------------------------------------------------------------- 1-3 不产生假版本
def test_1_section_number_not_new_version():
    """1. 同一条款不同章节编号不能生成不同基准版本。"""
    a = "（五）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%"
    b = "（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%"
    c = "九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%"
    assert _sig(a) == _sig(b) == _sig(c)


def test_2_punctuation_not_new_version():
    """2. 同一条款不同标点不能生成不同基准版本。"""
    a = "沪深300指数收益率×95%+活期存款利率(税后)×5%。"
    b = "沪深300指数收益率×95%+活期存款利率(税后)×5%"
    assert _sig(a) == _sig(b)


def test_3_space_newline_not_new_version():
    """3. 同一条款不同空格和换行不能生成不同基准版本。"""
    a = "沪深 300 指数收益率×95%+活期存款利率(税后)×5%"
    b = "沪深300指数收益率×95%+活期存款利率 ( 税后 )×5%"
    assert _sig(a) == _sig(b)


# ---------------------------------------------------------------- 4-6 不得合并
def test_4_cash_rate_not_merged():
    """4. 不同现金利率定义不能自动合并。"""
    a = "沪深300指数收益率×95%+活期存款利率(税后)×5%"
    b = "沪深300指数收益率×95%+金融机构人民币活期存款基准利率(税后)×5%"
    c = "沪深300指数收益率×95%+同业存款利率×5%"
    assert len({_sig(a), _sig(b), _sig(c)}) == 3


def test_5_index_identity_not_merged():
    """5. 不同指数身份不能自动合并。"""
    a = "中证白酒指数收益率×95%+活期存款利率(税后)×5%"
    b = "中证内地消费主题指数收益率×95%+活期存款利率(税后)×5%"
    assert _sig(a) != _sig(b)


def test_6_return_type_not_merged():
    """6. 不同收益口径不能自动合并。"""
    a = "沪深300指数收益率×95%+活期存款利率×5%"
    b = "沪深300全收益指数收益率×95%+活期存款利率×5%"
    c = "沪深300净收益指数收益率×95%+活期存款利率×5%"
    assert len({_sig(a), _sig(b), _sig(c)}) == 3


# ---------------------------------------------------------------- 7-8 必须区分
def test_7_weight_change_new_version():
    """7. 70% 与 90% 权重必须生成不同基准版本。"""
    a = "沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%"
    b = "沪深300指数收益率×90%+中债综合全价指数收益率×5%+同业存款利率×5%"
    assert _sig(a) != _sig(b)


def test_8_bond_index_change_new_version():
    """8. 不同债券指数必须生成不同基准版本。"""
    a = "沪深300指数收益率×90%+中债综合全价指数收益率×5%+同业存款利率×5%"
    b = ("沪深300指数收益率×90%+中债-国债总全价（1-3年）指数收益率×5%"
         "+同业存款利率×5%")
    assert _sig(a) != _sig(b)


# ---------------------------------------------------------------- 9-10 观察不丢失
def test_9_observations_not_lost(doc):
    """9. 文件级观察记录不得因去重丢失。"""
    obs = doc["document_clause_observations"]
    assert len(obs) == doc["summary"]["observation_count"]
    assert len(obs) == doc["summary"]["document_count"]
    # 191 份文件全部有观察记录
    assert len(obs) == 191
    raws = [o["raw_file"] for o in obs]
    assert len(set(raws)) == 191


def test_10_each_version_has_all_supporting_docs(doc):
    """10. 每个规范化版本必须保留所有支持文件及 SHA。"""
    for v in doc["canonical_benchmark_versions"]:
        assert v["supporting_document_count"] == len(v["evidence_documents"])
        assert v["supporting_document_count"] >= 1
        for d in v["evidence_documents"]:
            assert d["sha256"], d["raw_file"]
            assert (ROOT / d["raw_file"]).exists(), d["raw_file"]
            got = hashlib.sha256(
                (ROOT / d["raw_file"]).read_bytes()).hexdigest()
            assert got == d["sha256"]


# ---------------------------------------------------------------- 11-13 误报修复
def test_11_110020_no_false_change(doc):
    """11. 110020 不能因章节编号误报基准变化。"""
    vs = _vers(doc, "110020")
    assert len(vs) == 1, [v["benchmark_raw_text"] for v in vs]
    assert vs[0]["supporting_document_count"] == 53
    f = [x for x in doc["funds"] if x["fund_code"] == "110020"][0]
    assert f["semantic_change_detected"] is False
    assert f["change_event_count"] == 0


def test_12_161725_no_false_change(doc):
    """12. 161725 不能因标点误报基准变化。"""
    vs = _vers(doc, "161725")
    assert len(vs) == 1
    f = [x for x in doc["funds"] if x["fund_code"] == "161725"][0]
    assert f["semantic_change_detected"] is False


def test_13_110022_no_false_change(doc):
    """13. 110022 不能因章节编号误报基准变化。"""
    vs = _vers(doc, "110022")
    assert len(vs) == 1
    f = [x for x in doc["funds"] if x["fund_code"] == "110022"][0]
    assert f["semantic_change_detected"] is False


# ---------------------------------------------------------------- 14-17 161005
def test_14_161005_two_versions(doc):
    """14. 161005 必须形成旧、新两个规范化版本。"""
    vs = _vers(doc, "161005")
    assert len(vs) == 2, [v["benchmark_raw_text"] for v in vs]
    texts = " ".join(M.normalize_clause(v["benchmark_raw_text"]) for v in vs)
    assert "70%" in texts and "25%" in texts      # 旧版
    assert "90%" in texts and "5%" in texts        # 新版
    old = [v for v in vs if any(c["weight"] == 0.7 for c in v["components"])]
    new = [v for v in vs if any(c["weight"] == 0.9 for c in v["components"])]
    assert len(old) == 1 and len(new) == 1
    assert old[0]["version_status"] == "historical"
    assert new[0]["version_status"] == "current"
    # 两版都有真实页码与 SHA 支持
    for v in (old[0], new[0]):
        assert v["evidence_documents"]
        assert all(d["clause_page"] for d in v["evidence_documents"])


def test_15_161005_change_event_independent(doc):
    """15. 161005 公告必须形成独立变更事件。"""
    ev = [e for e in doc["benchmark_change_events"]
          if e["fund_code"] == "161005"]
    assert len(ev) == 1
    e = ev[0]
    assert e["change_fact_verification"] == "change_fact_verified"
    facts = {f["from"]: f["to"] for f in e["weight_change_facts"]}
    assert facts.get(70.0) == 90.0
    assert facts.get(25.0) == 5.0
    assert e["element_change_detected"] is True


def test_16_change_notice_not_a_version(doc):
    """16. 161005 公告不能作为完整基准版本。"""
    ev_ids = {e["source_file"] for e in doc["benchmark_change_events"]}
    for v in doc["canonical_benchmark_versions"]:
        assert v["benchmark_raw_text"] != "proposed"
        for d in v["evidence_documents"]:
            assert d["document_kind"] != "benchmark_change_notice", \
                "变更公告不得作为基准版本"
    # 公告文件只出现在变更事件里
    assert ev_ids


def test_17_change_event_effective_date_unknown(doc):
    """17. 161005 公告的生效日期继续 unknown。"""
    for e in doc["benchmark_change_events"]:
        assert e["effective_date_from"] is None
        assert e["effective_date_to"] is None
    for v in _vers(doc, "161005"):
        assert v["effective_date_from"] is None
        assert v["effective_date_to"] is None


# ---------------------------------------------------------------- 18 验证语义
def test_18_change_fact_vs_timeline_separated(doc):
    """18. 变更事实验证和时间线验证不能混为一谈。"""
    for e in doc["benchmark_change_events"]:
        assert e["change_fact_verification"] == "change_fact_verified"
        assert e["timeline_verification"] == "timeline_partially_verified"
        # 事实已验证，但生效日期仍为空
        assert e["effective_date_from"] is None
    for v in doc["canonical_benchmark_versions"]:
        assert v["clause_verification"] in (
            "clause_verified", "clause_partially_verified",
            "clause_unverified")
        assert v["timeline_verification"] in (
            "timeline_verified", "timeline_partially_verified",
            "timeline_unverified")
        # 无生效日期者不得标 timeline_verified
        if v["effective_date_from"] is None:
            assert v["timeline_verification"] != "timeline_verified"


# ---------------------------------------------------------------- 19-22 特例
def test_19_000051_fixed_rate_not_weight():
    """19. 000051 固定年化 1% 仍不得当作资产权重。"""
    r = M.parse_clause(
        "沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）")
    assert r["formula_type"] == "fixed_rate_addition"
    fx = [c for c in r["components"] if c["component_type"] == "fixed_rate"]
    assert len(fx) == 1 and fx[0]["weight"] is None
    assert fx[0]["fixed_rate_annual"] == 1.0
    assert r["asset_weight_sum"] == 0.95


def test_20_image_review_recorded(doc, mf):
    """20. 扫描件复核状态必须真实记录。"""
    reviewed = [f for f in mf["files"] if f["image_review_status"]]
    assert reviewed, "应有图像复核记录"
    for f in reviewed:
        assert f["image_review_status"] in (
            "image_review_required", "image_review_found_clause",
            "image_review_ocr_unavailable", "image_review_failed")
        assert f["image_review_reason"]
        assert f["image_pages_rendered"] >= 0


def test_21_scan_files_not_auto_completed(mf):
    """21. 13 份 no_clause 和 2 份 sparse 不得自动标记已完成复核。"""
    targets = [f for f in mf["files"]
               if f["extraction_status"] in
               ("no_clause_in_text_layer", "text_layer_sparse")]
    assert len(targets) == 15
    for f in targets:
        assert f["has_clause"] is False
        assert f["image_review_status"] in (
            "image_review_required", "image_review_ocr_unavailable",
            "image_review_failed")
        # 不得声称已完成
        assert f["image_review_status"] != "image_review_completed"
        assert f["image_review_status"] != "image_review_found_clause"


def test_22_custody_agreements_skipped(doc, mf):
    """22. 9 份托管协议继续按文件类型独立处理。"""
    cust = [f for f in mf["files"]
            if f["document_kind"] == "custody_agreement"]
    assert len(cust) == 9
    for f in cust:
        assert f["extraction_status"] == "skipped_by_document_type"
        assert f["has_clause"] is False
        assert f["extraction_notes"]


# ---------------------------------------------------------------- 23-26 保护
def test_23_191_raw_sha_unchanged():
    """23. 191 份原始文件 SHA 全部不变。"""
    prev = json.loads(PREV_MF.read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_24_previous_stage_untouched(doc):
    """24. 上一阶段封板文件 SHA 全部不变。"""
    pb = doc["previous_stage_untouched"]
    assert pb["unchanged"] is True
    for k, v in pb["before"].items():
        if k.startswith("__") or v is None:
            continue
        got = hashlib.sha256((REPORTS / k).read_bytes()).hexdigest()
        assert got == v, k


def test_25_db_tables_unchanged(doc):
    """25. 七张数据库保护表行数及内容指纹全部不变。"""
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


def test_26_gates_closed(doc):
    """26. 所有研究门禁继续关闭。"""
    g = doc["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 结构与输出
def test_structure_has_three_layers(doc):
    assert "document_clause_observations" in doc
    assert "canonical_benchmark_versions" in doc
    assert "benchmark_change_events" in doc


def test_counts_not_conflated(doc):
    """文档数不得直接写成基准版本数。"""
    s = doc["summary"]
    assert s["observation_count"] == 191
    assert s["canonical_version_count"] == 7
    assert s["canonical_version_count"] != s["observation_count"]
    for k in ("observation_count", "documents_with_clause",
              "canonical_version_count", "change_event_count"):
        assert k in s["statistic_objects"], k


def test_fifteen_all_present(doc):
    assert len(doc["funds"]) == 15
    assert {f["fund_code"] for f in doc["funds"]} == set(FIFTEEN)


def test_per_fund_stats_complete(doc):
    keys = ("observation_count", "canonical_version_count",
            "distinct_signature_count", "verified_change_event_count",
            "versions_with_effective_date", "timeline_complete")
    for f in doc["funds"]:
        for k in keys:
            assert k in f, (f["fund_code"], k)


def test_outputs_exist():
    for p in (JSON_DOC, TL_DOC, MD_DOC, TL_MD, MF_DOC, PROT_MD):
        assert p.exists(), p.name
        assert p.stat().st_size > 0, p.name


def test_effective_dates_all_null(doc):
    assert doc["summary"]["versions_with_effective_date"] == 0
    for v in doc["canonical_benchmark_versions"]:
        assert v["effective_date_from"] is None


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


# ============================================================ 3B-6.2.3.4.1.0.2
IMG_DIR = EVID / "page_images"


def test_27_image_review_counts_consistent(mf):
    """1. Manifest 的 image_review_counts 与实际 files 统计一致。"""
    real = {}
    for f in mf["files"]:
        st = f.get("image_review_status")
        if st:
            real[st] = real.get(st, 0) + 1
    counts = mf["image_review_counts"]
    for k in ("image_review_found_clause", "image_review_required",
              "image_review_ocr_unavailable", "image_review_failed"):
        assert counts.get(k, 0) == real.get(k, 0), k
    assert sum(real.values()) == 15
    assert mf["image_review_summary"]["triggered"] == 15
    assert mf["image_review_summary"]["not_triggered"] == 176


def test_28_fifteen_status_distribution(mf):
    """2. 15 份待复核文件的状态分布正确。"""
    triggered = [f for f in mf["files"] if f.get("image_review_status")]
    assert len(triggered) == 15
    st = {}
    for f in triggered:
        st[f["image_review_status"]] = st.get(f["image_review_status"], 0) + 1
    assert st == {"image_review_required": 6,
                  "image_review_ocr_unavailable": 9}


def test_29_ocr_unavailable_has_real_png(mf):
    """3. 9 份 image_review_ocr_unavailable 都有至少一张真实 PNG。"""
    targets = [f for f in mf["files"]
               if f["image_review_status"] == "image_review_ocr_unavailable"]
    assert len(targets) == 9
    for f in targets:
        pages = f["image_pages"]
        assert len(pages) >= 1, f["raw_file"]
        for pg in pages:
            p = ROOT / pg["image_path"]
            assert p.exists(), pg["image_path"]
            assert p.suffix == ".png"
            assert p.stat().st_size > 0


def test_30_required_status_recorded(mf):
    """4. 6 份 image_review_required 状态真实记录。"""
    targets = [f for f in mf["files"]
               if f["image_review_status"] == "image_review_required"]
    assert len(targets) == 6
    for f in targets:
        assert f["image_pages"] == []
        assert f["image_pages_rendered"] == 0
        assert f["image_review_reason"]
        assert "人工" in f["image_review_reason"] or \
            "复核" in f["image_review_reason"]


def test_31_zero_page_no_fake_path(mf):
    """5. 零渲染页文件不得伪造 image_path。"""
    for f in mf["files"]:
        if f["image_pages_rendered"] == 0:
            assert f["image_pages"] == []
            for pg in f["image_pages"]:
                raise AssertionError("零渲染页不得有 image_path: %s"
                                     % f["raw_file"])


def test_32_every_image_path_exists(mf):
    """6. 每个 image_path 实际存在。"""
    n = 0
    for f in mf["files"]:
        for pg in f.get("image_pages") or []:
            assert (ROOT / pg["image_path"]).is_file(), pg["image_path"]
            n += 1
    assert n == 24


def test_33_image_sha_matches_disk(mf):
    """7. 每个 image_sha256 与磁盘文件真实 SHA 一致。"""
    n = 0
    for f in mf["files"]:
        for pg in f.get("image_pages") or []:
            got = hashlib.sha256(
                (ROOT / pg["image_path"]).read_bytes()).hexdigest()
            assert got == pg["image_sha256"], pg["image_path"]
            assert len(pg["image_sha256"]) == 64
            n += 1
    assert n == 24


def test_34_pages_count_matches_array(mf):
    """8. image_pages_rendered 与 image_pages 长度一致。"""
    for f in mf["files"]:
        assert f["image_pages_rendered"] == len(f["image_pages"]), \
            f["raw_file"]


def test_35_not_triggered_no_fake_path(mf):
    """9. 176 份未触发图像复核的文件不得产生虚假图像路径。"""
    nt = [f for f in mf["files"] if not f.get("image_review_status")]
    assert len(nt) == 176
    for f in nt:
        assert f.get("image_pages") == []
        assert f.get("image_pages_rendered", 0) == 0


def test_36_none_marked_completed(mf):
    """10. 不得把任何文件标记为人工复核完成。"""
    finished = {"image_review_completed", "image_review_done",
                "image_review_verified", "verified_by_human"}
    for f in mf["files"]:
        st = f.get("image_review_status")
        assert st not in finished, f["raw_file"]
        if st:
            assert "完成" not in (f.get("image_review_reason") or "")


def test_36b_png_set_matches_manifest(mf):
    """磁盘 PNG 集合必须与 Manifest 引用集合完全一致（无残留、无虚构）。"""
    used = {pg["image_path"] for f in mf["files"]
            for pg in (f.get("image_pages") or [])}
    disk = {str(p.relative_to(ROOT)).replace("\\", "/")
            for p in IMG_DIR.glob("*.png")}
    assert used == disk, {"多余": disk - used, "缺失": used - disk}
    assert len(used) == 24


def test_37_raw_sha_unchanged():
    """11. 原始 191 份文件 SHA 不变。"""
    prev = json.loads(PREV_MF.read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_38_db_tables_unchanged(doc):
    """12. 数据库七张保护表不变。"""
    d = doc["data_protection"]
    assert d["unchanged"] is True
    assert d["differences"] == []
    for t in d["protected_tables"]:
        assert d["before"]["tables"][t]["row_count"] == \
            d["after"]["tables"][t]["row_count"], t
        assert d["before"]["tables"][t]["content_sha256"] == \
            d["after"]["tables"][t]["content_sha256"], t


def test_39_versions_and_event_unchanged(doc):
    """13. 七个规范化版本和一个变更事件不变。"""
    vs = doc["canonical_benchmark_versions"]
    ev = doc["benchmark_change_events"]
    assert len(vs) == 7
    assert len(ev) == 1
    assert len(doc["document_clause_observations"]) == 191
    # 161005 仍是两个版本 + 一个事件
    v5 = [v for v in vs if v["fund_code"] == "161005"]
    assert len(v5) == 2
    assert ev[0]["fund_code"] == "161005"
    assert ev[0]["change_fact_verification"] == "change_fact_verified"
    assert ev[0]["effective_date_from"] is None
    # 权重未被改动
    old = [v for v in v5 if any(c["weight"] == 0.7 for c in v["components"])]
    new = [v for v in v5 if any(c["weight"] == 0.9 for c in v["components"])]
    assert len(old) == 1 and len(new) == 1


def test_40_gates_closed(doc):
    """14. 所有门禁继续关闭。"""
    g = doc["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["benchmark_fully_reproducible"] is False
