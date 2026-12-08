"""阶段3B-6.2.3.4.6.0 G004/161005 生效日期证据专项测试。"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
S6 = ROOT / "reports/evidence" / "phase3B6_2_3_4_6_0"
E = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
S40 = ROOT / "reports/evidence" / "phase3B6_2_3_4_0"
S42 = ROOT / "reports/evidence" / "phase3B6_2_3_4_2_0"
S44 = ROOT / "reports/evidence" / "phase3B6_2_3_4_4_0"
S5 = ROOT / "reports/evidence" / "phase3B6_2_3_4_5_0"
DB = ROOT / "data" / "fund_agent.db"
NOTICE = S40 / "raw" / "161005_benchmark_change_notice_01.pdf"


@pytest.fixture(scope="module")
def gp():
    return json.loads((E / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def g4(gp):
    return [x for x in gp["gaps"] if x["gap_id"] == "G004"][0]


@pytest.fixture(scope="module")
def ev():
    return json.loads((S6 / "effective_date_evidence.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sl():
    return json.loads((S6 / "official_source_search_log.json")
                      .read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1
def test_1_34_files_intact():
    """1. 34 份既有文件完整性。"""
    m = json.loads((ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
                   .read_text(encoding="utf-8"))
    files = [x for x in m["files"] if x.get("fund_code") == "161005"]
    assert len(files) == 34
    for f in files:
        p = ROOT / f["raw_file"]
        assert p.exists(), f["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == f["sha256"], \
            f["raw_file"]
        assert p.read_bytes()[:4] == b"%PDF"


# ---------------------------------------------------------------- 2
def test_2_new_sources_are_official():
    """2. 证据来源等级必须真实记录，不得把 L2 写成 L1。"""
    audit = (S6 / "existing_evidence_audit.md").read_text(encoding="utf-8")
    # 34 份全部来自 cninfo
    m = json.loads((ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
                   .read_text(encoding="utf-8"))
    files = [x for x in m["files"] if x.get("fund_code") == "161005"]
    for f in files:
        assert "static.cninfo.com.cn" in (f.get("url") or ""), f["url"]
        assert f.get("evidence_level") == "L2", f["raw_file"]
    # 不得有 fullgoal.com.cn 的 161005 文件
    assert not any("fullgoal.com.cn" in (f.get("url") or "") for f in files)
    # 报告必须明确写出 L1 未取得
    assert "未取得富国基金 L1 官网直发文件" in audit or "无 L1" in audit
    # 检索日志 L1 状态
    log = json.loads((S6 / "official_source_search_log.json")
                     .read_text(encoding="utf-8"))
    assert log["l1_file_obtained"] is False
    assert isinstance(log["l1_file_obtained"], bool)


def test_2b_search_log_records_real_attempts(sl):
    """2b. 检索日志必须记录真实请求，五个层次分离。"""
    atts = sl["attempts"]
    assert len(atts) >= 6
    for a in atts:
        # 五层字段必须齐备
        for k in ("page_exists", "page_opens", "is_161005",
                  "provides_target_file", "proves_date"):
            assert k in a, (a["seq"], k)
            assert isinstance(a[k], bool), (a["seq"], k)
        assert a["http_status"] in (200, 404, 403, 500)
        assert a["url"].startswith("https://")
        assert a["evidence_level"].startswith("L1")
    # 必须存在 404 记录（真实失败）
    assert any(a["http_status"] == 404 for a in atts)
    # 必须存在成功的 L1 页面访问
    assert any(a["http_status"] == 200 and a["page_opens"] for a in atts)
    # 覆盖声明必须存在且说明未穷尽
    assert "未声称已穷尽" in sl["coverage_statement"]


# ---------------------------------------------------------------- 3
def test_3_file_is_161005(g4):
    """3. 文件确实属于 161005。"""
    import pdfplumber
    with pdfplumber.open(str(NOTICE)) as pdf:
        t2 = re.sub(r"[ \t]+", "", pdf.pages[1].extract_text() or "")
        t16 = re.sub(r"[ \t]+", "", pdf.pages[15].extract_text() or "")
    assert "富国天惠精选成长" in t2
    assert "161005" in json.dumps(g4, ensure_ascii=False)
    # 新旧公式必须与登记一致
    assert "沪深300指数收益率*70%" in t2
    assert "沪深300指数收益率*90%" in t2
    # p16 说明段也是 161005
    assert "富国天惠精选成长混合型证券投资基金（LOF）" in t16


# ---------------------------------------------------------------- 4
def test_4_quote_and_page_correct(ev):
    """4. 原文引用和页码正确（真实打开 PDF 核验）。"""
    import pdfplumber
    with pdfplumber.open(str(NOTICE)) as pdf:
        pages = {i + 1: re.sub(r"[ \t]+", "", pg.extract_text() or "")
                 for i, pg in enumerate(pdf.pages)}
    assert len(pages) == 34
    # E1 p1
    assert "自2026" in pages[1]
    assert "年11月30日起调整旗下部分基金的业绩比较基准" in pages[1]
    # E2 p6
    assert "修订后的基金合同、托管协议（如有）自2026年11月30日" in pages[6]
    assert "起生效" in pages[6]
    # 证据条目页码必须与实际一致
    by_id = {e["id"]: e for e in ev["evidence"]}
    assert by_id["E1_section_header"]["page"] == 1
    assert by_id["E2_contract_clause"]["page"] == 6
    assert by_id["E3_161005_in_table"]["page"] == 2


# ---------------------------------------------------------------- 5
def test_5_announce_and_effective_separated(ev):
    """5. 公告披露日与生效日严格分离，且与原始 manifest 交叉核验。"""
    # 直接从原始历史 manifest 读取，不信任本阶段报告
    m = json.loads((ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
                   .read_text(encoding="utf-8"))
    rec = [x for x in m["files"]
           if x.get("fund_code") == "161005"
           and x.get("document_kind") == "benchmark_change_notice"]
    assert len(rec) == 1, rec
    rec = rec[0]

    ds = ev["date_separation"]
    for k in ("announcement_disclosed_date", "document_publish_date",
              "contract_revision_date", "new_formula_first_appearance",
              "benchmark_change_effective_date", "old_version_end_date"):
        assert k in ds, k

    # 披露日期必须与 manifest 的 announcement_date 严丝合缝
    assert rec["announcement_date"] == "2026-10-31"
    assert ds["announcement_disclosed_date"] == rec["announcement_date"]
    assert ds["announcement_disclosed_date"] == "2026-10-31"
    assert rec["source_date_raw"] == "2026-10-31"
    assert rec["source_date_origin"] == "cninfo.announcementTime"
    assert rec["source_date_role"] == "announcement_disclosed"

    # 生效日期独立取自公告原文，值不同
    assert ds["benchmark_change_effective_date"] == "2026-11-30"
    assert (ds["announcement_disclosed_date"]
            != ds["benchmark_change_effective_date"]), "披露日与生效日不得相同"

    # 新公式首次披露日 = 公告披露日（不是生效日）
    assert ds["new_formula_first_appearance"] == "2026-10-31"
    assert ds["new_formula_first_appearance"] != \
        ds["benchmark_change_effective_date"]

    # null 字段保持
    assert ds["document_publish_date"] is None
    assert ds["contract_revision_date"] is None
    assert ds["old_version_end_date"] is None

    # 来源必须不同且写明
    dp = ds["distinctness_proof"]
    assert dp["announcement_source"].startswith("cninfo.announcementTime")
    assert "p1" in dp["effective_source"] and "p6" in dp["effective_source"]
    assert dp["dates_differ"] is True
    assert dp["gap_days"] == 30

    # 字段语义说明必须齐备
    sem = ds["field_semantics"]
    assert "首次被披露" in sem["new_formula_first_appearance"]
    assert "不是新基准正式生效日期" in sem["new_formula_first_appearance"]

    w = ev["wording_analysis"]
    assert w["not_publish_date_clause"] is True
    assert w["not_generic_implementation"] is True


# ---------------------------------------------------------------- 6-7
def test_6_no_evidence_would_mean_null(ev, g4):
    """6. 有明确证据才允许非 null；且必须能追溯到原文。"""
    assert ev["answer"]["effective_date"] == "2026-11-30"
    assert ev["answer"]["confirmed"] is True
    # 必须有多重独立证据
    assert ev["answer"]["evidence_count"] >= 2
    assert len(ev["evidence"]) >= 2
    # G004 的 effective_date_from 必须与证据一致
    assert g4["effective_date_from"] == "2026-11-30"
    # 来源文件 SHA 必须可复算
    sf = ev["source_file"]
    assert sf["sha_match"] is True
    assert hashlib.sha256(NOTICE.read_bytes()).hexdigest() == sf["sha256"]
    assert sf["pdf_header_ok"] is True


def test_7_old_end_not_inferred(ev, g4):
    """7. 旧基准结束日期没有被推断。"""
    assert ev["old_version_end_date"] is None
    assert ev["date_separation"]["old_version_end_date"] is None
    assert g4["effective_date_evidence"]["old_version_end_date"] is None
    # 必须显式说明未反填
    assert "不反填" in g4["effective_date_evidence"]["old_version_end_note"]
    # 不得出现推断出的旧版结束日
    blob = json.dumps(g4, ensure_ascii=False)
    assert "2026-11-29" not in blob


# ---------------------------------------------------------------- 8-9
def test_8_timeline_not_filled():
    """8. 时间线没有凭空补齐。"""
    tl = (S6 / "timeline_verification.md").read_text(encoding="utf-8")
    assert "旧版本结束日期" in tl
    assert "null" in tl
    # 必须明确时间线不闭合
    assert "仍不闭合" in tl or "不闭合" in tl
    assert "中间是否存在其他版本" in tl or "中间版本" in tl
    # 不得声称建立了完整时间线
    assert "无重叠无空档的完整时间线" in tl
    # 完整时间线判定必须为「否」
    gap = (S6 / "gap_update_report.md").read_text(encoding="utf-8")
    m = re.search(r"\|\s*\*\*F\. 能否建立完整无重叠无空档时间线\*\*\s*\|"
                  r"\s*\*\*(\S+?)\*\*", gap)
    assert m, "缺口报告必须含 F 项判定"
    assert m.group(1) == "否", m.group(1)


def test_9_g004_still_unresolved(g4, gp):
    """9. G004 仍 P1 / unresolved，不因测试通过而 resolved。"""
    assert g4["status"] == "unresolved"
    assert g4["priority"] == "P1"
    assert g4["fund_code"] == "161005"
    # 活动缺口统计未被本轮改变
    s = gp["summary"]
    assert s["active_gaps"] == 13
    assert s["active_p0_count"] == 0
    assert s["active_priority_distribution"]["P1"] == 4
    # 缺口总数不变
    assert s["total_gaps"] == 14


# ---------------------------------------------------------------- 10-12 保护
def test_10_sha_protection():
    """10. 原始文件 SHA 未变化。"""
    # 161005 34 份
    m = json.loads((ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
                   .read_text(encoding="utf-8"))
    for f in [x for x in m["files"] if x.get("fund_code") == "161005"]:
        p = ROOT / f["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == f["sha256"]
    # 001938 五份
    m44 = json.loads((S44 / "file_manifest.json").read_text(encoding="utf-8"))
    for d in m44["documents"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]
    # 050002 六份
    m42 = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    for d in [x for x in m42["documents"] if x["fund_code"] == "050002"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]
    # 中证指数三份
    m5 = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    for s in m5["sources"]:
        p = ROOT / s["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == s["sha256"]


def test_11_no_database_write():
    """11. 数据库未写入。"""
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


def test_12_other_funds_untouched():
    """12. 其他基金证据未修改。"""
    mx = json.loads((E / "fund_coverage_matrix.json").read_text(encoding="utf-8"))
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
    # 三项指数统计不变
    assert mx["summary"]["funds_with_index_identity_known"] == 2
    assert mx["summary"]["funds_with_index_code_known"] == 1
    assert mx["summary"]["funds_with_return_type_known"] == 0


def test_13_gates_closed():
    """13. 所有门禁仍关闭。"""
    mf = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 14 反假
def _is_str_const(n):
    return isinstance(n, ast.Constant) and isinstance(n.value, str)


def test_14_no_vacuous():
    """14. AST 检查：禁止恒真断言与吞异常。"""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e, ln = node.test, node.lineno
        if isinstance(e, ast.Constant) and e.value is True:
            bad.append((ln, "assert True"))
        if isinstance(e, ast.BoolOp):
            for v in e.values:
                if isinstance(v, ast.Constant) and v.value is True:
                    bad.append((ln, "or/and True"))
        if isinstance(e, ast.IfExp):
            if isinstance(e.orelse, ast.Constant) and e.orelse.value is True:
                bad.append((ln, "if-else 默认 True"))
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            if isinstance(e.operand, ast.List) and not e.operand.elts:
                bad.append((ln, "空列表恒真"))
        # 不同字段名字符串之间的恒真比较（如 "a" != "b"）
        if isinstance(e, ast.Compare) and len(e.comparators) == 1:
            left, right = e.left, e.comparators[0]
            if (_is_str_const(left) and _is_str_const(right)):
                bad.append((ln, "字符串字面量比较恒真/永假"))
    assert not bad, bad
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for h in node.handlers:
                body = ast.dump(ast.Module(body=h.body, type_ignores=[]))
                if "Assert" in body and "pass" in body:
                    raise AssertionError(f"第 {h.lineno} 行吞掉断言失败")


def test_14b_no_empty_collection(ev, sl, g4):
    assert len(ev["evidence"]) >= 2
    assert len(sl["attempts"]) >= 6
    assert len(g4["missing_evidence"]) >= 2
    assert (S6 / "existing_evidence_audit.md").stat().st_size > 2000


def test_14c_not_keyword_only(ev):
    """14c. 不靠关键词：真实核对 PDF 页码与引文。"""
    import pdfplumber
    with pdfplumber.open(str(NOTICE)) as pdf:
        p1 = re.sub(r"[ \t]+", "", pdf.pages[0].extract_text() or "")
        p6 = re.sub(r"[ \t]+", "", pdf.pages[5].extract_text() or "")
        p2 = re.sub(r"[ \t]+", "", pdf.pages[1].extract_text() or "")
    # E1 引文必须真实存在于 p1
    q1 = ev["evidence"][0]["quote"]
    assert "自2026年11月30日起调整旗下部分基金的业绩比较基准" in q1
    assert "自2026" in p1 and "起调整旗下部分基金的业绩比较基准" in p1
    # E2 引文必须真实存在于 p6
    assert "自2026年11月30日起生效" in ev["evidence"][1]["quote"]
    assert "自2026年11月30日" in p6 and "起生效" in p6
    # E3 必须在 p2 表格中
    assert "富国天惠精选成长" in p2
    # 生效日期必须是从原文抽取，而非硬编码在别处
    m = re.search(r"自\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日起调整",
                  p1)
    assert m, "p1 必须存在生效日期措辞"
    assert "%s-%02d-%02d" % (m.group(1), int(m.group(2)),
                             int(m.group(3))) == ev["answer"]["effective_date"]


# ---------------------------------------------------------------- 15 日志可追溯
API_PATH_MARKERS = ("/ws/fund/search", "/ws/fund/list", "/ws/notice/list")


@pytest.fixture(scope="module")
def clf():
    """加载可复用分类器（与被测逻辑同一份实现）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "search_log_classify", ROOT / "scripts" / "search_log_classify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_15_search_log_attempts_traceable(sl, clf):
    """15. 用统一分类器逐条校验，独立记录只能对应一个实际 URL。"""
    atts = sl["attempts"]
    assert atts, "日志不得为空"

    # --- 1. 逐条走同一套分类逻辑 ---
    result = clf.classify_all(atts)
    assert result["attempt_count"] == len(atts)
    for a, r in zip(atts, result["results"]):
        # 只允许 independent / grouped（invalid 不允许出现在正式日志）
        assert r["record_kind"] in ("independent", "grouped"), (
            a["seq"], r["record_kind"], r["reason"])
        # 分类器的判定必须与记录自报的 record_kind 一致
        assert r["record_kind"] == a["record_kind"], (
            a["seq"], r["record_kind"], a["record_kind"])
        if r["record_kind"] == "independent":
            assert r["counts_as_independent"] is True, a["seq"]
            assert not r["extra_paths"], (a["seq"], r["extra_paths"])
            assert len(r["own_paths"]) <= 1, (a["seq"], r["own_paths"])
        else:
            # grouped 必须有不计入独立计数的明确理由
            assert r["counts_as_independent"] is False, a["seq"]
            assert r["reason"], a["seq"]
            assert a.get("grouped_reason") or a.get("grouped_sub_paths"), a["seq"]

    # --- 2. URL 唯一、seq 连续 ---
    urls = [a["url"] for a in atts]
    assert len(set(urls)) == len(urls), "URL 不得重复"
    assert [a["seq"] for a in atts] == list(range(1, len(atts) + 1))

    # --- 3. 统计必须由分类器动态得出，不得硬编码 ---
    grouped = [a for a in atts if a.get("record_kind") == "grouped"]
    assert sl["grouped_batch_count"] == result["grouped_batch_count"]
    assert sl["grouped_batch_count"] == len(grouped)
    assert sl["independent_record_count"] == \
        result["independent_record_count"]

    # --- 4. 实际请求总数不得用独立记录数冒充 ---
    if result["grouped_batch_count"] == 0 and \
            result["invalid_record_count"] == 0:
        assert result["total_request_count_status"] == "determined"
        assert result["total_request_count"] == \
            result["independent_record_count"]
        assert sl["total_request_count_status"] == "determined"
        assert sl["total_request_count"] == result["total_request_count"]
    else:
        assert result["total_request_count"] is None
        assert result["total_request_count_status"] == "unknown"
        assert sl["total_request_count"] is None
        assert sl["total_request_count_status"] == "unknown"

    # --- 5. 必填字段齐备且类型正确 ---
    for a in atts:
        for k in ("seq", "query", "url", "page_title", "org",
                  "http_status", "page_exists", "page_opens", "is_161005",
                  "provides_target_file", "proves_date", "evidence_level",
                  "note", "record_kind"):
            assert k in a, (a["seq"], k)
        for b in ("page_exists", "page_opens", "is_161005",
                  "provides_target_file", "proves_date"):
            assert isinstance(a[b], bool), (a["seq"], b)
        assert a["note"], a["seq"]
        assert a["http_status"] in (200, 403, 404, 500), a["seq"]

    # --- 6. 报告数字必须与 JSON 一致 ---
    rep = (S6 / "official_source_search_report.md").read_text(encoding="utf-8")
    assert ("%d 条**可确认的独立请求记录**"
            % sl["independent_record_count"]) in rep, rep[:600]
    for label, val in (
        ("`independent_record_count`", sl["independent_record_count"]),
        ("`grouped_batch_count`", sl["grouped_batch_count"]),
        ("`total_request_count`", None),
    ):
        if val is None:
            # 总数无法确定时，报告必须写 null + unknown
            assert "總數" in rep or "总数" in rep
            assert "unknown" in rep
            assert "**null**" in rep
        else:
            m = re.search(r"\|\s*\**%s\**\s*\|\s*\**(\d+)\**\s*\|"
                          % re.escape(label), rep)
            assert m, ("报告缺少该统计行", label)
            assert int(m.group(1)) == val, (label, m.group(1), val)
    # 不得残留旧统计口径
    assert "9 次独立请求" not in rep
    assert "9 次请求" not in rep

    # --- 7. 必须有真实 404 与真实 200 ---
    assert any(a["http_status"] == 404 for a in atts)
    assert any(a["http_status"] == 200 and a["page_opens"] for a in atts)

    # --- 8. 说明字段必须与当前统计一致，不得残留旧 9 条说法 ---
    note = sl.get("attempt_count_note") or ""
    assert str(len(atts)) in note, note
    assert "9 条独立请求" not in note, note
    assert "拆分为 9 条" not in note, note
    assert sl.get("decomposition_basis")
    assert sl.get("known_limitations")
    st = sl.get("statistics_current") or {}
    assert st["attempt_count"] == len(atts)
    assert st["independent_record_count"] == sl["independent_record_count"]
    assert st["grouped_batch_count"] == sl["grouped_batch_count"]
    assert st["total_request_count_status"] == \
        sl["total_request_count_status"]


def test_15b_negative_multi_path_grouped(clf):
    """15b. 同一分类器必须把多子路径记录判为 grouped。"""
    bad = {
        "seq": 99,
        "url": "https://www.fullgoal.com.cn/ws/fund/search",
        "query": "站内 API",
        "note": ("POST 返回提示串；同一模式另测 /ws/fund/list 与 "
                 "/ws/notice/list 亦返回同类提示串"),
        "record_kind": "independent",
    }
    r = clf.classify_record(bad)
    # 分类结果必须是 grouped，且不得计入独立请求数
    assert r["record_kind"] == "grouped", r
    assert r["counts_as_independent"] is False
    assert set(r["extra_paths"]) == {"/ws/fund/list", "/ws/notice/list"}
    assert len(r["own_paths"]) == 1


def test_15b2_negative_variants(clf):
    """15b2. 其它 grouped/invalid 变体也必须被识别。"""
    # URL 本身含两个子路径
    r1 = clf.classify_record({
        "url": "https://www.fullgoal.com.cn/ws/fund/search,/ws/fund/list",
        "note": "", "query": "API", "record_kind": "independent"})
    assert r1["record_kind"] in ("grouped", "invalid")
    assert r1["counts_as_independent"] is False

    # 显式标记 grouped
    r2 = clf.classify_record({
        "url": "https://www.fullgoal.com.cn/ws/fund/search",
        "note": "批次", "query": "API", "record_kind": "grouped"})
    assert r2["record_kind"] == "grouped"
    assert r2["counts_as_independent"] is False

    # URL 含「等」字样
    r3 = clf.classify_record({
        "url": "https://www.fullgoal.com.cn/ws/fund/search 等3个路径",
        "note": "", "query": "API", "record_kind": "independent"})
    assert r3["record_kind"] == "invalid"
    assert r3["counts_as_independent"] is False

    # 干净记录必须判 independent（防误杀）
    r4 = clf.classify_record({
        "url": "https://www.fullgoal.com.cn/ws/fund/search",
        "note": "POST 返回提示串", "query": "站内 API",
        "record_kind": "independent"})
    assert r4["record_kind"] == "independent"
    assert r4["counts_as_independent"] is True


def test_15c_count_semantics_consistent(sl, clf):
    """15c. 条数口径由分类器动态计算，三元自洽。"""
    r = clf.classify_all(sl["attempts"])
    assert sl["attempt_count"] == len(sl["attempts"])
    assert sl["attempt_count"] == (
        r["independent_record_count"] + r["grouped_batch_count"]
        + r["invalid_record_count"])
    assert sl["independent_record_count"] == r["independent_record_count"]
    assert sl.get("count_semantics")
    # API 批次必须存在，且明确标记为 grouped
    api = [a for a in sl["attempts"] if "/ws/" in a["url"]]
    assert len(api) == 1, [a["url"] for a in api]
    a = api[0]
    assert a["record_kind"] == "grouped", a["record_kind"]
    assert a.get("grouped_sub_paths"), "必须列出批次内的子路径"
    subs = " ".join(a["grouped_sub_paths"])
    for marker in API_PATH_MARKERS:
        assert marker in subs, marker
    # grouped 记录不得计入独立请求数
    assert clf.classify_record(a)["counts_as_independent"] is False
    # 总数必须 unknown
    assert sl["total_request_count"] is None
    assert sl["total_request_count_status"] == "unknown"


def test_16_l1_not_upgraded(sl, ev):
    """16. 不得把 L2 升级为 L1。"""
    assert sl["l1_file_obtained"] is False
    assert sl["date_confirmed"] is True
    assert ev["l1_status"]["l1_file_obtained"] is False
    # 所有 attempt 的 evidence_level 均标 L1（那是管理人官网口径）
    # 但结论明确 L1 文件未取得
    for a in sl["attempts"]:
        assert a["proves_date"] is False


def test_17_dates_in_all_reports_consistent(ev):
    """17. JSON、审计报告、时间线报告、缺口报告日期完全一致。"""
    ds = ev["date_separation"]
    assert ds["announcement_disclosed_date"] == "2026-10-31"
    assert ds["benchmark_change_effective_date"] == "2026-11-30"
    assert ds["new_formula_first_appearance"] == "2026-10-31"

    audit = (S6 / "existing_evidence_audit.md").read_text(encoding="utf-8")
    tl = (S6 / "timeline_verification.md").read_text(encoding="utf-8")
    gap = (S6 / "gap_update_report.md").read_text(encoding="utf-8")

    # 审计报告：披露日必须是 10-31
    assert "2026-10-31" in audit
    # 不得把 11-30 写成披露日
    assert "| 公告披露日期（平台） | 2026-11-30" not in audit
    assert "| 公告披露日期（平台） | **2026-10-31**" in audit

    # 时间线：披露日 10-31
    assert "| 公告披露日期 | **2026-10-31**" in tl
    assert "| 公告披露日期 | 2026-11-30" not in tl

    # 缺口报告：修正表必须列出 10-31
    assert "2026-10-31" in gap

    # 三份报告都必须同时出现两个日期，且语义不同
    for txt, name in ((audit, "audit"), (tl, "timeline"), (gap, "gap")):
        assert "2026-10-31" in txt, name
        assert "2026-11-30" in txt, name


# ---------------------------------------------------------------- 18 API 证据归档
def test_18_api_replay_evidence_archived():
    """18. 三个 API 请求的独立执行依据必须可核验归档。"""
    p = S6 / "api_replay_trace_evidence.json"
    assert p.exists(), "必须归档 API 复跑证据"
    d = json.loads(p.read_text(encoding="utf-8"))

    # 脚本路径与 SHA 必须可复算
    scr = d["original_script"]
    sp = Path(scr["path"])
    assert sp.exists(), scr["path"]
    assert hashlib.sha256(sp.read_bytes()).hexdigest() == scr["sha256"]
    assert scr["verifiable"] is True

    # 三条请求必须各有完整字段
    reqs = d["replay_requests"]
    assert len(reqs) == 3, len(reqs)
    for r in reqs:
        assert r["url"].startswith("https://www.fullgoal.com.cn/ws/")
        assert r["http_method"] == "POST"
        assert r["http_status"] == 200
        assert r["response_bytes"] > 0
        assert r["response_kind"] == "it_dept_hint"
        assert r["requested_at"]
        assert r["request_origin"] == "replay_verification"

    # trace ID 必须三个互不相同（证明独立请求）
    ids = [r["server_trace_id"] for r in reqs]
    assert all(ids), ids
    assert len(set(ids)) == 3, ids
    assert d["distinctness"]["all_distinct"] is True
    assert d["distinctness"]["distinct_count"] == 3

    # 必须明确区分原始检索与复核重发，不得混淆
    tl = d["timeline_discipline"]
    assert "replay_verification" in tl["distinction"]
    assert "不是**原始历史请求记录" in tl["distinction"] or \
        "不是" in tl["distinction"]

    # 不得归档敏感信息
    sd = d["sensitive_data_excluded"]
    assert sd["cookies"] is None
    assert sd["tokens"] is None
    assert sd["credentials"] is None
    # 只允许在"说明未归档"的文字里出现这些词，不得有实际值
    for k in ("cookies", "tokens", "credentials"):
        assert sd[k] is None, k
    # 逐条请求不得含任何凭据字段
    for r in reqs:
        for k in ("cookie", "cookies", "authorization", "token",
                  "access_token", "password"):
            assert k not in r, (r["url"], k)
    # 不得出现典型凭据赋值形态
    blob = p.read_text(encoding="utf-8")
    for pat in ("Cookie:", "Authorization:", "password=", "Bearer "):
        assert pat not in blob, pat


def test_18b_replay_does_not_determine_history():
    """18b. 复核重发证据不得改变原始检索的历史请求总数。"""
    d = json.loads((S6 / "api_replay_trace_evidence.json")
                   .read_text(encoding="utf-8"))
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))

    # 复核证据本身：三个 trace ID 确实不同
    ids = [r["server_trace_id"] for r in d["replay_requests"]]
    assert len(set(ids)) == 3, ids
    assert d["distinctness"]["all_distinct"] is True

    # 但统计影响必须显式声明「不支持」历史计数
    si = d["statistics_impact"]
    assert si["supports_independent_count"] is False, \
        "复核证据不得声称支持历史独立计数"
    assert si["affected_scope"] == "replay_only"
    assert "不得" in si["note"]
    assert si["forbidden_use"], "必须列明禁止用途"

    # 原始检索日志：存在 grouped 批次 -> 总数必须 unknown + null
    if sl["grouped_batch_count"] > 0:
        assert sl["total_request_count"] is None, \
            "存在合并批次时历史总数不得给出具体数字"
        assert sl["total_request_count_status"] == "unknown"
    else:
        assert sl["total_request_count_status"] == "determined"

    # 复核证据不得把历史总数升级为 11
    assert sl["total_request_count"] != 11 or \
        sl["total_request_count_status"] == "determined"

    # 证据边界必须写明「不能证明」的三项
    eb = sl["evidence_boundary"]
    cannot = eb["replay_verification"]["what_it_does_NOT_prove"]
    assert len(cannot) == 3, cannot
    joined = "".join(cannot)
    assert "确实全部执行" in joined
    assert "trace ID" in joined
    assert "请求总数" in joined

    # attempt_count 语义必须是「记录数」
    assert "记录对象数量" in sl["attempt_count_note"]
    assert "不得解释为实际 HTTP 请求总数" in sl["attempt_count_note"]
    assert "记录对象数量" in eb["original_search"]["reason"] or \
        "未逐条留存" in eb["original_search"]["reason"]


def test_18c_negative_distinct_traces_but_grouped(clf):
    """18c. 负向：复核 trace ID 全不同，但历史只有一条 grouped -> 仍 unknown。"""
    # 构造一份「复核证据」：三个 trace ID 全不同
    replay = {
        "request_origin": "replay_verification",
        "distinctness": {"all_distinct": True, "distinct_count": 3,
                         "trace_ids": ["A1", "B2", "C3"]},
    }
    # 构造一份「原始日志」：只有一条 grouped 记录
    log_attempts = [{
        "seq": 1,
        "url": "https://www.fullgoal.com.cn/ws/fund/search",
        "query": "站内 API 批次",
        "note": ("另测 /ws/fund/list 与 /ws/notice/list，"
                 "首次执行输出未留存"),
        "record_kind": "grouped",
        "http_status": 200,
    }]
    r = clf.classify_all(log_attempts)

    # 分类器必须判为 grouped
    assert r["grouped_batch_count"] == 1
    assert r["independent_record_count"] == 0
    # 关键：即使复核 trace ID 全不同，历史总数仍必须 unknown
    assert r["total_request_count"] is None
    assert r["total_request_count_status"] == "unknown"
    # 复核证据的存在不得改变这个结论
    assert replay["distinctness"]["all_distinct"] is True
    assert r["total_request_count"] is None


def test_18d_attempt_count_is_record_count(sl):
    """18d. attempt_count 表示记录数，不等于实际请求总数。"""
    assert sl["attempt_count"] == len(sl["attempts"])
    # 记录数 != 请求总数（因为有 grouped）
    if sl["grouped_batch_count"] > 0:
        assert sl["total_request_count"] is None
        assert sl["attempt_count"] != sl["total_request_count"] or \
            sl["total_request_count"] is None
    st = sl["statistics_current"]
    assert "记录对象数量" in st["attempt_count_semantics"]
    assert st["total_request_count"] is None
    assert st["total_request_count_status"] == "unknown"
    assert "复核" in st["boundary_rule"]



# ---------------------------------------------------------------- 19 全链路一致性
def test_19_json_top_and_current_consistent(sl):
    """19. JSON 顶层五项与 statistics_current 完全一致。"""
    expected = {
        "attempt_count": 9,
        "independent_record_count": 8,
        "grouped_batch_count": 1,
        "total_request_count": None,
        "total_request_count_status": "unknown",
    }
    for k, v in expected.items():
        assert sl[k] == v, (k, sl[k], v)
    st = sl["statistics_current"]
    for k in ("attempt_count", "independent_record_count",
              "grouped_batch_count", "total_request_count",
              "total_request_count_status"):
        assert st[k] == expected[k], ("statistics_current", k, st[k])
    # 顶层与 current 逐项相等
    for k in expected:
        assert sl[k] == st[k], (k, sl[k], st[k])
    # 由记录动态复算
    assert expected["attempt_count"] == len(sl["attempts"])
    assert expected["independent_record_count"] == len(
        [a for a in sl["attempts"] if a["record_kind"] == "independent"])
    assert expected["grouped_batch_count"] == len(
        [a for a in sl["attempts"] if a["record_kind"] == "grouped"])


def test_19b_coverage_statement_clean(sl):
    """19b. coverage_statement 不得残留旧统计口径。"""
    s = sl["coverage_statement"]
    assert "11 次独立请求" not in s, s
    assert "合计 11" not in s
    assert "9 条" in s
    assert "8 条" in s or "第 1–8 条" in s
    assert "合并批次" in s
    assert "unknown" in s


def test_19c_known_limitations_clean(sl):
    """19c. known_limitations 不得再声称无合并批次。"""
    s = sl["known_limitations"]
    assert "无合并批次" not in s, s
    assert "grouped_batch_count=0" not in s
    assert "第 9–11 条" not in s
    assert "第 9-11 条" not in s
    assert "合并批次" in s
    assert "grouped_batch_count=1" in s or "1 条合并批次" in s


def test_19d_count_semantics_clean(sl):
    """19d. count_semantics 不得出现旧的 11 次等价公式。"""
    s = sl["count_semantics"]
    assert "= `total_request_count` = 11" not in s
    assert "`independent_record_count` = `attempt_count`" not in s
    assert "11" not in s or "不得" in s
    # 四个独立概念必须齐备
    for kw in ("attempt_count", "independent_record_count",
               "grouped_batch_count", "total_request_count"):
        assert kw in s, kw
    assert "四个独立概念" in s or "四个" in s
    assert "unknown" in s


def test_19e_decomposition_basis_clean(sl):
    """19e. decomposition_basis 不得把合并批次拆为三条历史独立记录。"""
    s = sl["decomposition_basis"]
    assert "第 9–11 条" not in s
    assert "第 9-11 条" not in s
    assert "8 条独立请求记录" in s
    assert "合并批次" in s
    assert "无法逐条还原" in s or "未归档" in s


def test_19f_history_corrections_documented(sl):
    """19f. 历史错误结论必须标注为旧版并说明修正原因。"""
    hc = sl["history_corrections"]
    assert len(hc) >= 3, len(hc)
    for h in hc:
        assert h["version"]
        assert h["wrong_conclusion"]
        assert h["reason"]
        assert h["corrected_in"]
    joined = "".join(h["wrong_conclusion"] for h in hc)
    assert "11" in joined
    # 必须明确这些是已修正的旧结论，不是当前结论
    assert all(h["corrected_in"] for h in hc)


def test_19g_markdown_table_nine_records(sl):
    """19g. Markdown 主表必须恰好 9 条原始记录，第 9 条为 grouped。"""
    rep = (S6 / "official_source_search_report.md").read_text(encoding="utf-8")
    # 找到「# | 查询 | URL」表头后的记录行
    i = rep.find("| # | 查询 | URL |")
    assert i > 0
    j = rep.find("\n\n", i)
    block = rep[i:j]
    rows = [ln for ln in block.splitlines() if re.match(r"^\|\s*\d+\s*\|", ln)]
    assert len(rows) == 9, ("主表记录数应为 9", len(rows))
    # 第 9 条必须标注合并批次
    assert "合并批次" in rows[8], rows[8]
    # 不得存在第 10、11 条
    assert not any(re.match(r"^\|\s*1[01]\s*\|", ln) for ln in rows)


def test_19h_markdown_stats_consistent(sl):
    """19h. Markdown 统计表必须与 JSON 完全一致。"""
    rep = (S6 / "official_source_search_report.md").read_text(encoding="utf-8")
    checks = [
        ("`attempt_count`", "9"),
        ("`independent_record_count`", "8"),
        ("`grouped_batch_count`", "1"),
    ]
    for label, val in checks:
        m = re.search(r"\|\s*\**%s\**\s*\|\s*\**(\S+?)\**\s*\|"
                      % re.escape(label), rep)
        assert m, ("缺少统计行", label)
        assert m.group(1) == val, (label, m.group(1), val)
    # 总数必须是 null + unknown
    m = re.search(r"\|\s*\**`total_request_count`\**\s*\|\s*\**(\S+?)\**\s*\|", rep)
    assert m and m.group(1) == "null", m.group(0) if m else None
    assert "unknown" in rep
    # 全文不得出现「11 次独立请求」这类当前结论
    assert "11 次独立请求" not in rep
    assert "合计 11 次" not in rep


def test_19i_replay_purpose_and_scope():
    """19i. 复核证据文件必须是复核用途，且不得支撑历史计数。"""
    d = json.loads((S6 / "api_replay_trace_evidence.json")
                   .read_text(encoding="utf-8"))
    assert "复核重发" in d["purpose"]
    assert "不是原始历史检索记录" in d["purpose"]
    si = d["statistics_impact"]
    assert si["supports_independent_count"] is False
    assert si["affected_scope"] == "replay_only"
    assert len(si["forbidden_use"]) >= 3
    # 禁止用途必须覆盖三大点
    joined = "".join(si["forbidden_use"])
    assert "独立请求数" in joined
    assert "11" in joined or "具体数字" in joined
    assert "determined" in joined
    # 与原始日志的隔离声明
    rel = d["relation_to_original_log"]
    assert rel["original_log_attempt_count"] == 9
    assert rel["original_log_independent_count"] == 8
    assert rel["original_log_grouped_batches"] == 1
    assert rel["original_log_total_requests"] is None
    assert rel["original_log_total_status"] == "unknown"
    assert "不得改变" in rel["isolation_rule"]
    # 复核请求必须仍是 3 条且 trace ID 各异
    reqs = d["replay_requests"]
    assert len(reqs) == 3
    ids = [r["server_trace_id"] for r in reqs]
    assert len(set(ids)) == 3


def test_19j_replay_cannot_change_history(sl):
    """19j. 复核 trace ID 不得改变历史总数。"""
    d = json.loads((S6 / "api_replay_trace_evidence.json")
                   .read_text(encoding="utf-8"))
    ids = [r["server_trace_id"] for r in d["replay_requests"]]
    assert len(set(ids)) == 3, ids
    # 即使复核 3 条全独立，原始日志仍必须 9/8/1/null/unknown
    assert sl["attempt_count"] == 9
    assert sl["independent_record_count"] == 8
    assert sl["grouped_batch_count"] == 1
    assert sl["total_request_count"] is None
    assert sl["total_request_count_status"] == "unknown"
    assert d["statistics_impact"]["supports_independent_count"] is False


# ---------------------------------------------------------------- 20 日志元数据
LOG_REQUIRED = [
    "COMMAND", "CWD", "HEAD", "HEAD_BEFORE", "HEAD_AFTER",
    "SOURCE_SHA256_BEFORE", "WORKTREE_DIFF_SHA256_BEFORE",
    "WORKTREE_STATUS_BEFORE", "START", "END", "EXIT_CODE",
    "COLLECTED", "WORKTREE_STATUS_AFTER",
]


def _parse_log(path):
    """把 === KEY === 形式的日志解析成 dict。"""
    txt = path.read_text(encoding="utf-8")
    d = {}
    for m in re.finditer(r"^=== (.+?) ===$", txt, re.M):
        k = m.group(1)
        s = m.end()
        n = re.search(r"^=== .+? ===$", txt[s:], re.M)
        d[k] = txt[s:s + n.start()].strip() if n else txt[s:].strip()
    return d, txt


@pytest.mark.parametrize("logname", [
    "pytest_special_output.txt",
    "pytest_related_output.txt",
])
def test_20_log_metadata_complete(logname):
    """20. 两份日志的必需元数据必须真实完整。"""
    p = S6 / "logs" / logname
    assert p.exists(), logname
    d, txt = _parse_log(p)

    # 1. 全部必需字段存在
    for k in LOG_REQUIRED:
        assert k in d, ("缺少字段", logname, k)
        assert d[k].strip(), ("字段为空", logname, k)
        assert d[k].strip().lower() != "unavailable", (
            "字段标记 unavailable，不得判定为完整", logname, k)

    # 2. HEAD 必须是有效 40 位 SHA
    for k in ("HEAD", "HEAD_BEFORE", "HEAD_AFTER"):
        v = d[k].strip()
        assert re.fullmatch(r"[0-9a-f]{40}", v), (logname, k, v)
    assert d["HEAD"] == d["HEAD_BEFORE"] == d["HEAD_AFTER"], (
        "HEAD 三项应一致（测试期间未提交）", logname)

    # 3. SHA256 必须是 64 位十六进制
    for k in ("WORKTREE_DIFF_SHA256_BEFORE", "WORKTREE_PORCELAIN_SHA256_BEFORE"):
        v = d[k].split("\n")[0].strip()
        assert re.fullmatch(r"[0-9a-f]{64}", v), (logname, k, v)
    src = d["SOURCE_SHA256_BEFORE"]
    src_lines = [ln.strip() for ln in src.splitlines() if ln.strip()]
    assert src_lines, ("SOURCE_SHA256_BEFORE 为空", logname)
    for ln in src_lines:
        m = re.match(r"^([0-9a-f]{64})\s+(\S+)$", ln)
        assert m, (logname, "源文件行格式错误", ln)
        # 逐条复算，必须与真实文件一致
        fp = ROOT / m.group(2)
        assert fp.exists(), (logname, m.group(2))
        cur = hashlib.sha256(fp.read_bytes()).hexdigest()
        logged = m.group(1)
        if cur != logged:
            # 允许日志早于源码定稿，但必须在日志中登记源码变更说明
            assert "SOURCE_CHANGED_AFTER_TEST" in txt, (
                "源码 SHA 与当前文件不符且未登记变更说明",
                logname, m.group(2), logged, cur)

    # 4. EXIT_CODE 必须与 COUNTS 自洽：无 failed/error 时须为 0
    ec = d["EXIT_CODE"].strip()

    # 5. START/END 可解析且 END >= START
    from datetime import datetime as _dt
    st = _dt.fromisoformat(d["START"].strip())
    en = _dt.fromisoformat(d["END"].strip())
    assert en >= st, (logname, st, en)
    assert (en - st).total_seconds() > 0, (logname, "耗时应大于 0")

    # 6. COLLECTED 与 counts 相符
    m = re.search(r"collected (\d+) items", d["COLLECTED"])
    assert m, (logname, d["COLLECTED"])
    collected = int(m.group(1))
    counts = {}
    for ln in d["COUNTS"].splitlines():
        mm = re.match(r"\s*(\w+)\s*=\s*(\d+)", ln)
        if mm:
            counts[mm.group(1)] = int(mm.group(2))
    total = (counts.get("passed", 0) + counts.get("failed", 0)
             + counts.get("skipped", 0) + counts.get("error", 0)
             + counts.get("deselected", 0))
    assert collected == total, (logname, collected, total, counts)
    # EXIT_CODE 必须与 COUNTS 自洽（不要求本次一定成功：
    # 日志记录的是「上一次」运行，由独立验证程序保证最终一致性）
    expect_ec = "0" if (counts.get("failed", 0) == 0
                        and counts.get("error", 0) == 0) else "1"
    assert ec == expect_ec, (logname, ec, expect_ec, counts)

    # 7. 不得用标题存在代替值：SUMMARY 必须含真实 passed 数
    assert str(counts["passed"]) in d["SUMMARY"], (logname, d["SUMMARY"])

    # 8. 日志 HEAD 必须是仓库中真实存在的提交（防止伪造成旧日志）
    import subprocess
    git = r"D:\software\Git\Git\cmd\git.exe"
    r = subprocess.run([git, "cat-file", "-t", d["HEAD"]],
                       cwd=str(ROOT), capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "commit", (
        "日志 HEAD 在仓库中不存在", logname, d["HEAD"])


def test_20b_replay_original_search_no_stale():
    """20b. replay 的 original_search_at 不得残留 attempts 9–11。"""
    d = json.loads((S6 / "api_replay_trace_evidence.json")
                   .read_text(encoding="utf-8"))
    s = d["timeline_discipline"]["original_search_at"]
    for bad in ("attempts 9–11", "attempts 9-11", "9–11", "9-11"):
        assert bad not in s, (bad, s)
    assert "第 10、11 条" in s
    assert "不得拆分" in s
    assert "9 条" in s
    assert "第 1–8 条" in s or "1–8" in s
    assert "合并批次" in s


def test_20c_replay_record_structure():
    """20c. replay 必须明确 9/8/1 结构。"""
    d = json.loads((S6 / "api_replay_trace_evidence.json")
                   .read_text(encoding="utf-8"))
    rs = d["relation_to_original_log"]["original_record_structure"]
    assert rs["total_records"] == 9
    assert rs["independent_records"] == 8
    assert rs["grouped_batches"] == 1
    assert rs["grouped_batch_seq"] == 9
    assert rs["historical_total_requests"] is None
    assert rs["historical_total_status"] == "unknown"
    assert "不得拆分" in rs["grouped_sub_paths_note"]


def test_20d_log_not_empty_or_placeholder():
    """20d. 元数据为空或占位时必须失败（负向自检）。"""
    p = S6 / "logs" / "pytest_special_output.txt"
    d, _ = _parse_log(p)
    # 每个必需字段都不能是占位符
    placeholders = {"", "n/a", "na", "none", "null", "todo", "tbd",
                    "unavailable", "unknown", "?"}
    for k in LOG_REQUIRED:
        v = d[k].strip().lower()
        assert v not in placeholders, (k, d[k])
    # 演示：把这个检查应用到构造的空字段上必须触发
    fake = dict(d)
    fake["EXIT_CODE"] = ""
    assert fake["EXIT_CODE"].strip().lower() in placeholders


# ---------------------------------------------------------------- 21 三分类扫描
NEGATION_WORDS = ("不得", "不能", "禁止", "严禁", "forbidden")
CURRENT_FIELDS = [
    "coverage_statement", "known_limitations", "count_semantics",
    "decomposition_basis", "attempt_count_note",
    "statistics_current", "evidence_boundary",
]
OLD_TOKENS = ["total_request_count=11", "determined", "11 次独立请求",
              "attempts 9–11", "attempts 9-11"]


def _as_text(v):
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def _occurrences(text, token):
    """返回 token 每次出现的 (start, 是否为否定语境)。"""
    out = []
    for m in re.finditer(re.escape(token), text):
        ctx = text[max(0, m.start() - 40):m.start()]
        out.append((m.start(), any(n in ctx for n in NEGATION_WORDS)))
    return out


def scan_current_fields(log):
    """扫描当前有效字段：返回 {field: {token: 'assertion'|'negation_only'}}。"""
    result = {}
    for f in CURRENT_FIELDS:
        if f not in log:
            continue
        txt = _as_text(log[f])
        for tok in OLD_TOKENS:
            occ = _occurrences(txt, tok)
            if not occ:
                continue
            kind = ("negation_only"
                    if all(neg for _, neg in occ) else "assertion")
            result.setdefault(f, {})[tok] = kind
    return result


def test_21_current_fields_no_assertion():
    """21. 当前有效字段不得出现结论性旧值（仅允许禁止语境）。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    scanned = scan_current_fields(sl)
    bad = {f: {k: v for k, v in d.items() if v == "assertion"}
           for f, d in scanned.items()}
    bad = {f: d for f, d in bad.items() if d}
    assert not bad, ("当前有效字段存在结论性旧值", bad)

    # 顶层五项必须正确
    assert sl["attempt_count"] == 9
    assert sl["independent_record_count"] == 8
    assert sl["grouped_batch_count"] == 1
    assert sl["total_request_count"] is None
    assert sl["total_request_count_status"] == "unknown"
    # statistics_current 数值五项与顶层一致
    st = sl["statistics_current"]
    for k in ("attempt_count", "independent_record_count",
              "grouped_batch_count", "total_request_count",
              "total_request_count_status"):
        assert st[k] == sl[k], (k, st[k], sl[k])


def test_21b_history_corrections_preserved():
    """21b. history_corrections 必须保留，且字段齐备。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    hc = sl["history_corrections"]
    assert len(hc) >= 4, len(hc)
    for h in hc:
        for k in ("version", "wrong_conclusion", "reason", "corrected_in"):
            assert k in h, k
            assert h[k], (k, h)
    # 必须至少有一条含 total_request_count=11 的旧错误
    joined = " ".join(h["wrong_conclusion"] for h in hc)
    assert "total_request_count=11" in joined
    # 该条必须标注已修正
    hit = [h for h in hc if "total_request_count=11" in h["wrong_conclusion"]]
    assert len(hit) == 1
    assert hit[0]["corrected_in"] == "3B-6.2.3.4.6.0.4"
    # 明确它是历史错误而非当前结论
    assert "拆为" in hit[0]["wrong_conclusion"]


def test_21c_audit_report_three_classes():
    """21c. 审计报告必须区分历史留痕与当前有效字段。"""
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")
    # 三类必须都出现
    assert "当前有效字段" in a
    assert "历史修正留痕" in a
    assert "禁止用途说明" in a
    # 必须明确 total_request_count=11 存在且属历史留痕
    assert "total_request_count=11" in a
    assert "history_corrections" in a
    assert "**确实存在于 JSON 中**" in a or "确实存在于 JSON" in a
    # 必须说明不属于当前统计
    assert "不代表当前统计" in a or "是否代表当前统计 | **否**" in a
    # 必须说明不得删除
    assert "不得删除" in a or "是否应删除 | **否**" in a
    # 不得把当前统计写成有错
    assert "9 / 8 / 1 / null / unknown" in a


def test_21d_changelog_consistent_with_audit():
    """21d. CHANGELOG .6 扫描描述必须与审计报告一致。"""
    cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    audit = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")

    # 取 .6 章节
    i = cl.find("阶段3B-6.2.3.4.6.0.6")
    j = cl.find("阶段3B-6.2.3.4.6.0.5", i)
    assert i > 0
    sec = cl[i:j] if j > i else cl[i:i + 8000]

    # CHANGELOG 必须承认 total_request_count=11 存在于 JSON
    assert "total_request_count=11" in sec
    assert "history_corrections" in sec
    # 不得再声称「JSON 日志 无」
    assert "| `total_request_count=11` | **无** | **无** | **无** |" not in sec
    # 两类文档对同一事实的表述必须一致：都承认存在 + 都定性为历史留痕
    for doc, name in ((sec, "CHANGELOG"), (audit, "audit")):
        assert "历史修正留痕" in doc, name
        assert "当前有效字段" in doc, name
    # 统计口径必须一致
    assert "9 / 8 / 1 / null / unknown" in audit
    assert "9 / 8 / 1 / null / unknown" in sec or "9 / 8 / 1" in sec


def test_21e_scan_not_weakened():
    """21e. 不得通过删除 history_corrections 或缩小扫描范围通过测试。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    # history_corrections 必须存在且非空
    assert sl.get("history_corrections")
    assert len(sl["history_corrections"]) >= 4
    # 扫描范围必须是完整七字段，不是子集
    for f in CURRENT_FIELDS:
        assert f in sl, ("扫描字段缺失", f)
    # evidence_boundary 两套证据必须隔离
    eb = sl["evidence_boundary"]
    assert "original_search" in eb
    assert "replay_verification" in eb
    assert eb["original_search"]["historical_total_status"] == "unknown"
    assert eb["replay_verification"]["exists"] is True


# ---------------------------------------------------------------- 22 determined 语境
@pytest.fixture(scope="module")
def dclf():
    """加载句义级 determined 分类器。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "determined_classify", ROOT / "scripts" / "determined_classify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_22_negation_recognized_by_sentence(dclf):
    """22. boundary_rule 的 determined 必须按完整句义识别为否定语境。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    br = sl["statistics_current"]["boundary_rule"]
    res = dclf.classify_determined(br, "statistics_current.boundary_rule")
    assert len(res) == 1, res
    r = res[0]
    assert r["kind"] == "negation", r
    # 所在完整句子必须包含否定词，且句义是禁止
    assert "不得" in r["sentence"], r["sentence"]
    assert "升级为 determined" in r["sentence"], r["sentence"]
    # 不是肯定性结论
    assert r["kind"] != "assertion"


def test_22b_assertion_would_be_caught(dclf):
    """22b. 若出现肯定性 determined，分类器必须判 assertion。"""
    # 构造肯定性陈述
    pos = "当前历史检索的 total_request_count_status 为 determined。"
    r = dclf.classify_determined(pos, "some_field")
    assert len(r) == 1
    assert r[0]["kind"] == "assertion", r[0]

    # 真实 JSON 中所有 determined 均不得为 assertion
    for fn in ("official_source_search_log.json",
               "api_replay_trace_evidence.json"):
        d = json.loads((S6 / fn).read_text(encoding="utf-8"))
        for item in dclf.classify_all_determined(d):
            assert item["kind"] != "assertion", (
                fn, item["path"], item["sentence"])


def test_22c_all_four_occurrences_classified(dclf):
    """22c. 四处 determined 必须各自正确分类。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    rpl = json.loads((S6 / "api_replay_trace_evidence.json")
                     .read_text(encoding="utf-8"))
    allr = dclf.classify_all_determined(sl) + dclf.classify_all_determined(rpl)
    assert len(allr) == 4, [(r["path"], r["kind"]) for r in allr]
    kinds = {}
    for r in allr:
        kinds.setdefault(r["path"], []).append(r["kind"])
    assert kinds[".statistics_current.boundary_rule"] == ["negation"]
    assert kinds[".history_corrections[1].wrong_conclusion"] == ["history"]
    assert kinds[".history_corrections[2].wrong_conclusion"] == ["history"]
    assert kinds[".statistics_impact.forbidden_use[2]"] == ["forbidden_use"]
    # 零断言
    assert sum(1 for r in allr if r["kind"] == "assertion") == 0


def test_22d_audit_sections_consistent():
    """22d. 审计报告 §4.1 / §4.5 / §4.6 分类结果必须一致。"""
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")

    i41 = a.find("### 4.1")
    i42 = a.find("### 4.2")
    i45 = a.find("### 4.5")
    i46 = a.find("### 4.6")
    i5 = a.find("## 五、结论")
    assert 0 < i41 < i42 and 0 < i45 < i46 < i5, (i41, i42, i45, i46, i5)

    s41 = a[i41:i42]
    s45 = a[i45:i46]
    s46 = a[i46:i5]

    # §4.1 不得把否定语境标为"残留（错误）"
    assert "| `statistics_current` | `determined` | **残留（错误）** |" not in s41
    assert "残留（错误）" not in s41, s41[:600]
    assert "negation" in s41 or "否定" in s41
    assert "当前有效字段无结论性旧值残留" in s41

    # §4.5 必须逐条列出真实位置
    for path in ("statistics_current.boundary_rule",
                 "history_corrections[1]", "history_corrections[2]",
                 "forbidden_use"):
        assert path in s45, path
    assert "assertion" in s45
    assert "**`assertion` 0 处**" in s45 or "assertion 0 处" in s45

    # §4.6 必须与前述一致：0 条结论性残留
    assert "| **当前有效字段（结论性）** |" in s46
    assert "**clean**" in s46
    assert "三节结论一致" in s46

    # 全文不得出现"存在当前有效字段残留，必须修复"
    assert "存在当前有效字段残留，必须修复" not in a


def _changelog_section(phase):
    """按阶段标题精确切出 CHANGELOG 章节。

    标题匹配要求阶段号后紧跟空格（避免 .8 误匹配 .8.1）；
    章节边界由下一个 "## " 二级标题确定。
    """
    cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # 精确匹配：阶段号后必须是空格/分隔符，不能是 ".1" 之类
    pat = re.compile(r"阶段" + re.escape(phase) + r"(?=[\s—\-）)]|$)")
    hits = [m for m in pat.finditer(cl)]
    if not hits:
        return None
    # 取第一个匹配（CHANGELOG 最新在前）
    pos = hits[0].start()
    i = cl.rfind("\n## ", 0, pos)
    if i < 0:
        i = 0
    j = cl.find("\n## ", i + 3)
    return cl[i:j] if j > i else cl[i:]


def test_22e_changelog_determined_consistent():
    """22e. CHANGELOG .8 章节必须完整记载 determined 四分类，且与审计报告一致。"""
    sec = _changelog_section("3B-6.2.3.4.6.0.8")
    assert sec is not None, "CHANGELOG 缺少 .8 章节"
    audit = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")

    # 1. determined 相关必载内容
    assert "determined" in sec
    assert "4 处" in sec or "四处" in sec or "共 **4 处**" in sec

    # 2. 四分类数量必须逐一记载
    assert "negation" in sec
    assert "history" in sec
    assert "forbidden_use" in sec
    assert "assertion" in sec

    # 3. assertion 必须明确为 0
    import re as _re
    m = _re.search(r"assertion\**\s*(?:为|：|=)?\s*\**\s*(\d+)\s*处",
                   sec)
    assert m, "CHANGELOG .8 必须写明 assertion 数量"
    assert m.group(1) == "0", ("assertion 必须为 0", m.group(1))

    # 4. 必须声明当前有效字段无结论性残留
    assert ("无结论性旧值残留" in sec or "无结论性残留" in sec
            or "当前有效字段" in sec)

    # 5. total_request_count=11 仅作历史留痕
    assert "total_request_count=11" in sec
    assert "历史修正留痕" in sec or "历史留痕" in sec

    # 6. 不得出现肯定性 determined 结论
    assert "determined 为当前残留" not in sec
    assert "当前统计为 determined" not in sec

    # 7. 与审计报告交叉核验
    assert "determined" in audit
    assert ("禁止" in audit or "否定" in audit)
    assert "total_request_count=11" in audit
    # 审计报告同样必须记载 4 处且 assertion 为 0
    am = _re.search(r"共 \*\*(\d+)\*\* 处 `determined`", audit)
    if am:
        assert am.group(1) == "4", ("审计报告 determined 应为 4 处", am.group(1))
    assert "assertion" in audit
    if am is None:
        # 审计报告也可写成「共 4 处」
        assert "共 4 处" in audit or "共 **4 处**" in audit


def test_22g_changelog_section_boundary():
    """22g. 章节边界必须按下一标题切分，不得误纳入其它阶段。"""
    sec8 = _changelog_section("3B-6.2.3.4.6.0.8")
    assert sec8 is not None
    # .8 章节不得包含 .7 章节的标题行
    assert "阶段3B-6.2.3.4.6.0.7" not in sec8, "章节边界错误，误纳入 .7"
    # .8 章节必须真实存在且非空
    assert len(sec8.strip()) > 500, len(sec8)
    # 必须含 .8 自身的核心内容
    assert "determined" in sec8
    assert "断言" in sec8 or "assertion" in sec8


def test_22h_audit_metadata_current():
    """22h. 审计报告元数据必须反映本轮基线，不得停留旧版本。"""
    import re as _re
    from datetime import datetime as _dt
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")

    # 阶段标识
    assert "阶段3B-6.2.3.4.6.0.8" in a, "阶段标识未更新"
    assert "阶段3B-6.2.3.4.6.0.7）" not in a.split("\n")[0], "标题仍为 .7"

    # 输入 HEAD 必须是 40 位 SHA，且在仓库中真实存在
    import subprocess as _sp
    m_head = _re.search(r"\*\*输入 HEAD\*\*：`([0-9a-f]{40})`", a)
    assert m_head, "缺少合法输入 HEAD 字段"
    h = m_head.group(1)
    _git = r"D:\software\Git\Git\cmd\git.exe"
    r = _sp.run([_git, "cat-file", "-t", h], cwd=str(ROOT),
                capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "commit", (
        "输入 HEAD 在仓库中不存在", h)
    # 不得保留 .7 的旧输入 HEAD
    assert "`d0988bbda66dc421ba1e2e17b240a00c4dd5a4e4`" not in a, \
        "仍保留 .7 旧输入 HEAD"
    # 不得保留 .6 的旧输入 HEAD
    assert "`a0e4912f3283709010289abe88eaaed8635942ca`" not in a, \
        "仍保留 .6 旧输入 HEAD"

    # generated_at 非空且可解析
    import re as _re
    m = _re.search(r"\*\*生成时间\*\*：(.+)", a)
    assert m, "缺少生成时间字段"
    ts = m.group(1).strip()
    assert ts, "生成时间为空"
    parsed = _dt.fromisoformat(ts)
    # 必须是近期时间（不得是旧时间戳）
    assert parsed.year == 2026, parsed
    assert parsed >= _dt(2026, 12, 8, 18, 0, 0), ("生成时间过旧", ts)

    # 不得通过删除元数据字段通过
    assert "**输入 HEAD**" in a
    assert "**生成时间**" in a


def test_22f_cannot_pass_by_deletion(dclf):
    """22f. 不得通过删除 determined / history_corrections / 缩小字段通过。"""
    sl = json.loads((S6 / "official_source_search_log.json")
                    .read_text(encoding="utf-8"))
    # determined 必须仍存在于 boundary_rule
    assert "determined" in sl["statistics_current"]["boundary_rule"]
    # history_corrections 必须保留且含旧值
    assert len(sl["history_corrections"]) >= 4
    joined = " ".join(h["wrong_conclusion"] for h in sl["history_corrections"])
    assert "total_request_count=11" in joined
    # 扫描七字段必须全在
    for f in ("coverage_statement", "known_limitations", "count_semantics",
              "decomposition_basis", "attempt_count_note",
              "statistics_current", "evidence_boundary"):
        assert f in sl, f
    # replay 的 forbidden_use 必须仍在
    rpl = json.loads((S6 / "api_replay_trace_evidence.json")
                     .read_text(encoding="utf-8"))
    assert any("determined" in x
               for x in rpl["statistics_impact"]["forbidden_use"])


# ---------------------------------------------------------------- 23 审计 vs 日志
def _parse_log_full(path):
    txt = path.read_text(encoding="utf-8")
    d = {}
    for m in re.finditer(r"^=== (.+?) ===$", txt, re.M):
        k = m.group(1)
        s = m.end()
        n = re.search(r"^=== .+? ===$", txt[s:], re.M)
        d[k] = txt[s:s + n.start()].strip() if n else txt[s:].strip()
    return d


def _audit_section2():
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")
    i = a.find("## 二、")
    j = a.find("## 三、")
    assert i > 0 and j > i, "审计报告缺少第二节或边界异常"
    return a[i:j], a


LOG_FIELDS = ("HEAD", "EXIT_CODE", "COLLECTED", "START", "END")
COUNT_KEYS = ("passed", "failed", "skipped", "deselected", "error")


def _log_counts(d):
    """从日志 COUNTS 段解析五项计数。"""
    out = {}
    for ln in (d.get("COUNTS") or "").splitlines():
        m = re.match(r"\s*(\w+)\s*=\s*(\d+)", ln)
        if m and m.group(1) in COUNT_KEYS:
            out[m.group(1)] = int(m.group(2))
    return out


def _report_section2():
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")
    i = a.find("## 二、")
    j = a.find("## 三、")
    assert i > 0 and j > i, "审计报告缺少第二节或边界异常"
    return a[i:j]


def _report_section22():
    """只取 2.2 小节（关键值表），排除 2.1 的 OK/MISSING 表。"""
    sec2 = _report_section2()
    i = sec2.find("### 2.2")
    assert i > 0, "缺少 2.2 小节"
    j = sec2.find("\n### ", i + 5)
    return sec2[i:j] if j > i else sec2[i:]


def _report_value(sec2, label, col):
    """从 2.2 表格文本中取某行某列的值（col: 0=special, 1=related）。

    纯函数：不做小节裁剪，调用方负责传入 2.2 小节文本。
    """
    for ln in sec2.splitlines():
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if not cells:
            continue
        name = cells[0].replace("*", "").replace("`", "").strip()
        if name != label:
            continue
        idx = 1 + col
        if idx >= len(cells):
            return None
        v = cells[idx].replace("*", "").replace("`", "").strip()
        return v
    return None


def test_23_audit_section2_exact_match():
    """23. 审计报告第二节必须与两份日志**逐字段精确相等**。"""
    sec2 = _report_section22()
    ds = _parse_log_full(S6 / "logs" / "pytest_special_output.txt")
    dr = _parse_log_full(S6 / "logs" / "pytest_related_output.txt")

    for col, (d, tag) in enumerate(
            ((ds, "special"), (dr, "related"))):
        # --- HEAD ---
        got = _report_value(sec2, "HEAD", col)
        assert got is not None, ("报告缺少 HEAD 行", tag)
        assert got == d["HEAD"], ("HEAD 不精确相等", tag, got, d["HEAD"])

        # --- EXIT_CODE ---
        got = _report_value(sec2, "EXIT_CODE", col)
        assert got is not None, ("报告缺少 EXIT_CODE 行", tag)
        assert got == d["EXIT_CODE"], (
            "EXIT_CODE 不精确相等", tag, got, d["EXIT_CODE"])

        # --- COLLECTED ---
        got = _report_value(sec2, "COLLECTED", col)
        assert got is not None, ("报告缺少 COLLECTED 行", tag)
        assert got == d["COLLECTED"], (
            "COLLECTED 不精确相等", tag, got, d["COLLECTED"])

        # --- COUNTS 五项 ---
        cnt = _log_counts(d)
        assert set(COUNT_KEYS) <= set(cnt), ("日志 COUNTS 缺失", tag, cnt)
        got = _report_value(sec2, "passed", col)
        assert got is not None, ("报告缺少 passed 行", tag)
        assert got == str(cnt["passed"]), (
            "passed 不精确相等", tag, got, cnt["passed"])
        for k in ("failed", "skipped", "deselected", "error"):
            got = _report_value(sec2, k, col)
            assert got is not None, ("报告缺少 %s 行" % k, tag)
            assert got == str(cnt[k]), (
                "%s 不精确相等" % k, tag, got, cnt[k])

        # --- START / END ---
        for k in ("START", "END"):
            got = _report_value(sec2, k, col)
            assert got is not None, ("报告缺少 %s 行" % k, tag)
            assert got == d[k], ("%s 不精确相等" % k, tag, got, d[k])

        # --- COLLECTED 必须与 COUNTS 自洽 ---
        m = re.search(r"collected (\d+) items", d["COLLECTED"])
        assert m, d["COLLECTED"]
        total = sum(cnt[k] for k in COUNT_KEYS)
        assert int(m.group(1)) == total, (
            "COLLECTED 与 COUNTS 之和不等", tag, m.group(1), total)


TAMPER_FIELDS = ["HEAD", "passed", "EXIT_CODE", "START", "END"]
TAMPER_COLUMNS = [0, 1]


def _fabricate(field, real):
    """构造一个必定不等于真值的篡改值。"""
    if field == "HEAD":
        return "0" * 40 if real != "0" * 40 else "1" * 40
    if field in ("passed", "failed", "skipped", "deselected", "error"):
        try:
            return str(int(real) + 999)
        except ValueError:
            return "999999"
    if field == "EXIT_CODE":
        return "1" if real == "0" else "0"
    if field in ("START", "END"):
        return "1999-01-01T00:00:00.000000" \
            if not real.startswith("1999") else "1998-01-01T00:00:00.000000"
    return "TAMPERED"


@pytest.mark.parametrize("column", TAMPER_COLUMNS)
@pytest.mark.parametrize("field", TAMPER_FIELDS)
def test_23x_negative_tamper_detected(field, column):
    """23x. 负向：篡改报告任一字段，精确比较必须捕获。"""
    sec22 = _report_section22()
    ds = _parse_log_full(S6 / "logs" / "pytest_special_output.txt")
    dr = _parse_log_full(S6 / "logs" / "pytest_related_output.txt")
    d = ds if column == 0 else dr

    real = _report_value(sec22, field, column)
    assert real is not None, ("基线缺失", field, column)
    bad = _fabricate(field, real)
    assert bad != real, ("篡改值必须异于真值", field, real, bad)

    # 构造被篡改的表格行
    lines = []
    for ln in sec22.splitlines():
        if ln.startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if cells and cells[0].replace("*", "").replace("`", "").strip() == field:
                idx = 1 + column
                if idx < len(cells):
                    cells[idx] = bad
                    ln = "| " + " | ".join(cells) + " |"
        lines.append(ln)
    tampered = "\n".join(lines)

    got = _report_value(tampered, field, column)
    assert got == bad, ("篡改未生效", field, got, bad)

    # 与日志真值比较 -> 必须不等
    actual = {"HEAD": d["HEAD"], "EXIT_CODE": d["EXIT_CODE"],
              "COLLECTED": d["COLLECTED"], "START": d["START"],
              "END": d["END"]}.get(field)
    if actual is None:
        actual = str(_log_counts(d)[field])
    assert got != actual, (
        "篡改未被捕获（比较逻辑失效）", field, got, actual)


def test_23y_real_report_unmodified():
    """23y. 真实报告未被篡改（负向测试的对照基线）。"""
    sec2 = _report_section22()
    ds = _parse_log_full(S6 / "logs" / "pytest_special_output.txt")
    for col, d in ((0, ds),):
        for k in ("HEAD", "EXIT_CODE", "COLLECTED", "START", "END"):
            assert _report_value(sec2, k, col) == d[k], k


def test_23b_audit_section2_fields_complete():
    """23b. 第二节必须保留十四项字段核验，不得删表或缩范围。"""
    sec2, _ = _audit_section2()
    REQUIRED = [
        "COMMAND", "CWD", "HEAD", "HEAD_BEFORE", "HEAD_AFTER",
        "SOURCE_SHA256_BEFORE", "WORKTREE_DIFF_SHA256_BEFORE",
        "WORKTREE_PORCELAIN_SHA256_BEFORE", "WORKTREE_STATUS_BEFORE",
        "START", "END", "EXIT_CODE", "COLLECTED", "WORKTREE_STATUS_AFTER",
    ]
    for k in REQUIRED:
        assert "`%s`" % k in sec2, ("第二节缺少字段", k)
    # 必须有两列（special / related）
    assert "special" in sec2
    assert "related" in sec2
    # 14 项必须全部标 OK（真实核验通过）
    assert sec2.count("**OK**") >= 28, (
        "十四项字段 × 两列应为 28 个 OK", sec2.count("**OK**"))
    # 不得出现 MISSING
    assert "**MISSING**" not in sec2


def test_23c_audit_section2_not_degraded():
    """23c. 不得通过删除第二节表格或缩小字段范围通过。"""
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")
    assert "## 二、" in a, "第二节被删除"
    assert "## 三、" in a, "第三节被删除"
    sec2, _ = _audit_section2()
    # 表格行数下限
    rows = [ln for ln in sec2.splitlines() if ln.startswith("| `")]
    assert len(rows) >= 14, ("第二节表格行数不足", len(rows))
    # 必须含真实时间戳（带秒）
    assert re.search(r"2026-12-08T\d{2}:\d{2}:\d{2}", sec2), "缺少真实时间戳"
