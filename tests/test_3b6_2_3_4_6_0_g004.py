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
def test_15_search_log_attempts_traceable(sl):
    """15. 检索日志必须逐条可追溯，条数与报告一致。"""
    atts = sl["attempts"]
    # 条数由数组长度动态决定，且与 attempt_count 一致
    assert sl["attempt_count"] == len(atts)
    # 每条一个独立 URL，不得用「等N个路径」合并
    urls = [a["url"] for a in atts]
    assert len(set(urls)) == len(urls), "URL 不得重复"
    for a in atts:
        assert "等" not in a["url"], a["url"]
        assert " " not in a["url"], a["url"]
        assert a["url"].startswith("https://"), a["url"]
    # seq 必须连续
    assert [a["seq"] for a in atts] == list(range(1, len(atts) + 1))
    # 必填字段齐备
    for a in atts:
        for k in ("seq", "query", "url", "page_title", "org",
                  "http_status", "page_exists", "page_opens", "is_161005",
                  "provides_target_file", "proves_date", "evidence_level",
                  "note"):
            assert k in a, (a["seq"], k)
        assert isinstance(a["page_exists"], bool)
        assert isinstance(a["page_opens"], bool)
        assert isinstance(a["proves_date"], bool)
        assert a["note"], a["seq"]
    # 报告中的条数必须与数组一致
    rep = (S6 / "official_source_search_report.md").read_text(encoding="utf-8")
    assert "%d 次请求" % len(atts) in rep, rep[:400]
    # 必须有真实 404 成功区分
    assert any(a["http_status"] == 404 for a in atts)
    assert any(a["http_status"] == 200 and a["page_opens"] for a in atts)
    # 已知限制必须声明，不得伪造
    assert sl.get("known_limitations")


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
