"""阶段3B-6.2.3.4.2.0.2 局部变更验证分级与版本生效日期关联专项测试。"""
from __future__ import annotations

import hashlib
import json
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
VERSIONS = EVID / "benchmark_versions.json"
EVENTS = EVID / "benchmark_change_events.json"
REPORT = EVID / "evidence_report.md"
PREV41 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"
INPUT_HEAD = "41498668365af4f6492ef0e2daf5d748c32813b7"


@pytest.fixture(scope="module")
def mf():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def vr():
    return json.loads(VERSIONS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ev():
    return json.loads(EVENTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cl():
    return json.loads(CLAUSES.read_text(encoding="utf-8"))


def _e1(ev):
    return [x for x in ev["events"] if x["fund_code"] == "001938"][0]


def _e5(ev):
    return [x for x in ev["events"] if x["fund_code"] == "519066"][0]


def _v(vr, code, status=None):
    return [v for v in vr["versions"]
            if v["fund_code"] == code
            and (status is None or v["version_status"] == status)]


# ---------------------------------------------------------------- 001938
def test_1_001938_not_full_verified(ev, vr):
    """1. 001938 不能在缺少完整双版本时标记为完整 verified。"""
    e = _e1(ev)
    vs = _v(vr, "001938")
    sigs = {v["canonical_signature"] for v in vs}
    assert len(sigs) < 2, "本题前提：不应存在两个完整版本"
    assert e["change_event_status"] != "verified"
    assert e["change_event_status"] == "partial_change_verified"
    assert e["change_scope"] == "partial_element_change"
    assert e["conditions"]["two_distinct_versions"] is False
    # 不得混入完整 verified 统计
    assert e not in [x for x in ev["events"]
                     if x["change_event_status"] == "verified"]


def test_2_001938_partial_fact_retained(ev):
    """2. 001938 局部要素变化事实仍然保留。"""
    e = _e1(ev)
    assert e["change_fact_verification"] == "change_fact_verified"
    assert e["element_changes"] == [{"from": "中证500指数", "to": "中证800指数"}]
    assert e["announcement_paragraph_page"] == 12
    assert e["announcement_paragraph_quote"]
    assert e["source_sha256"]
    data = (ROOT / e["source_file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == e["source_sha256"]


def test_3_001938_effective_date_kept(ev):
    """3. 001938 生效日期仍为 2026-11-30。"""
    e = _e1(ev)
    assert e["effective_date_from"] == "2026-11-30"
    assert e["effective_date_quote"]
    assert "2026" in e["effective_date_quote"]
    assert e["announcement_date"] == "2026-10-30"


def test_4_001938_no_fabricated_versions(ev, vr):
    """4. 001938 不产生虚构的完整基准版本。"""
    assert _v(vr, "001938") == []
    e = _e1(ev)
    assert e["verified_version_count"] == 0
    assert e["distinct_signature_count"] == 0
    assert e.get("not_a_full_version_note")


def test_4b_001938_timeline_scope_explicit(ev):
    """001938 时间线验证必须明确只覆盖局部事件。"""
    e = _e1(ev)
    assert e["timeline_verification"] == "timeline_partially_verified"
    assert e.get("timeline_scope_note")
    assert "不代表" in e["timeline_scope_note"]


# ---------------------------------------------------------------- 519066 版本日期
def test_5_519066_new_version_effective_from(vr):
    """5. 519066 新版本 effective_date_from 为 2026-07-27。"""
    vs = _v(vr, "519066", "current")
    assert len(vs) == 1
    assert vs[0]["effective_date_from"] == "2026-07-27"


def test_6_519066_effective_date_evidence_chain(vr, ev):
    """6. 519066 新版本生效日期有公告原文和文件 SHA 支持。"""
    v = _v(vr, "519066", "current")[0]
    evd = v["effective_date_evidence"]
    assert evd["event_id"] == "519066_ce01"
    assert evd["source_sha256"], "必须有文件 SHA"
    assert evd["source_page"] == 1
    assert evd["quote"], "必须有原文"
    assert "2026" in evd["quote"] and "7" in evd["quote"]
    # SHA 必须与真实文件一致
    got = hashlib.sha256((ROOT / evd["source_file"]).read_bytes()).hexdigest()
    assert got == evd["source_sha256"]
    # 与事件本身一致
    e = _e5(ev)
    assert e["effective_date_from"] == v["effective_date_from"]
    assert e["source_sha256"] == evd["source_sha256"]


def test_7_519066_old_version_to_is_null(vr):
    """7. 519066 旧版本 effective_date_to 没有证据时保持 null。"""
    old = _v(vr, "519066", "historical")[0]
    assert old["effective_date_to"] is None
    assert old["date_verification"] == "end_date_unavailable"
    assert old.get("end_date_note")
    # 只校验字段值本身，说明文字里出现被禁止的日期是允许的
    assert old["effective_date_to"] is None
    assert old.get("effective_date_to_inferred") is None


def test_8_519066_two_versions_independent(vr):
    """8. 519066 两个版本仍然独立存在，语义签名不变。"""
    vs = _v(vr, "519066")
    assert len(vs) == 2
    sigs = {v["canonical_signature"] for v in vs}
    assert len(sigs) == 2
    w = [tuple(sorted(c["weight"] for c in v["components"]
                      if c["weight"] is not None)) for v in vs]
    assert (0.4, 0.6) in w
    assert (0.05, 0.25, 0.7) in w


def test_9_event_version_link_correct(vr, ev):
    """9. 事件与版本关联正确。"""
    e = _e5(ev)
    vs = _v(vr, "519066")
    assert e["verified_version_count"] == 2
    assert e["distinct_signature_count"] == 2
    for v in vs:
        assert v["linked_change_event_id"] == e["change_event_id"]
    # 新版本日期验证通过，旧版本标明结束日不可得
    assert _v(vr, "519066", "current")[0]["date_verification"] == "verified"
    assert _v(vr, "519066", "historical")[0]["date_verification"] == \
        "end_date_unavailable"


# ---------------------------------------------------------------- 一致性
def test_10_stats_consistent(mf, vr, ev, cl):
    """10. Manifest、JSON、报告统计完全一致。"""
    s = mf["summary"]
    events = ev["events"]
    versions = vr["versions"]
    full = [e for e in events if e["change_event_status"] == "verified"]
    partial = [e for e in events
               if e["change_event_status"] == "partial_change_verified"]
    assert s["change_event_count"] == len(events)
    assert s["change_events_verified"] == len(full)
    assert s["change_events_partial"] == len(partial)
    assert s["canonical_version_count"] == len(versions)
    assert s["versions_with_effective_date_from"] == \
        sum(1 for v in versions if v.get("effective_date_from"))
    assert s["versions_with_effective_date_to"] == \
        sum(1 for v in versions if v.get("effective_date_to"))
    assert s["clause_extracted_docs"] == len(cl["clauses"])
    assert s["change_events_with_effective_date"] == \
        sum(1 for e in events if e.get("effective_date_from"))
    assert s["funds_with_verified_clause"] == \
        len({c["fund_code"] for c in cl["clauses"]})
    # 局部变更不得计入完整统计
    assert s["change_events_verified"] + s["change_events_partial"] == \
        s["change_event_count"]
    # 报告同步
    t = REPORT.read_text(encoding="utf-8")
    assert "partial_change_verified" in t
    assert "2026-07-27" in t
    assert "end_date_unavailable" in t or "保持 null" in t


def test_10b_manifest_versions_events_mirror(mf, vr, ev):
    """Manifest 内嵌版本/事件必须与独立 JSON 完全一致。"""
    assert mf["canonical_versions"] == vr["versions"]
    assert mf["change_events"] == ev["events"]


# ---------------------------------------------------------------- 保护
def test_11_twelve_raw_unchanged(mf):
    """11. 12 份原始文件 SHA 不变。"""
    assert len(mf["documents"]) == 12
    assert len(list(RAW.glob("*"))) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


def test_12_191_history_unchanged():
    """12. 191 份历史原始文件 SHA 不变。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_13_prev41_and_161005_unchanged():
    """13. 4.1.0 封板版本和 161005 历史变更事件不变。"""
    doc = json.loads(
        (PREV41 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert len(doc["document_clause_observations"]) == 191
    e0 = doc["benchmark_change_events"][0]
    assert e0["fund_code"] == "161005"
    assert e0["change_fact_verification"] == "change_fact_verified"
    assert e0["effective_date_from"] is None
    v5 = [v for v in doc["canonical_benchmark_versions"]
          if v["fund_code"] == "161005"]
    assert len(v5) == 2
    assert any(c["weight"] == 0.7 for v in v5 for c in v["components"])
    assert any(c["weight"] == 0.9 for v in v5 for c in v["components"])


def test_14_db_tables_unchanged(mf):
    """14. 数据库七张保护表行数及内容指纹不变。"""
    import sqlite3
    expect = {"benchmark_composite": 15,
              "benchmark_composite_component": 34,
              "fund_master": 120,
              "index_daily": 50603,
              "tr_index_daily_raw": 55942,
              "market_calendar_day": 9130,
              "index_publication_calendar": 0}
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        for t, n in expect.items():
            got = conn.execute("select count(*) from %s" % t).fetchone()[0]
            assert got == n, t
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()
    prot = mf["data_protection"]
    assert prot["db_unchanged"] is True
    assert prot["db_differences"] == []


def test_15_db_write_zero(mf):
    """15. 数据库写入 0。"""
    assert mf["data_protection"]["db_write_count"] == 0
    assert mf["data_protection"]["phase_raw_unchanged"] is True
    assert mf["data_protection"]["prev_raw_unchanged"] is True
    assert mf["data_protection"]["prev41_unchanged"] is True


def test_16_gates_closed(mf):
    """16. 回测、正式排名和完整基准复现门禁仍然关闭。"""
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert g["ready_for_research_analysis"] is True


# ---------------------------------------------------------------- 反假通过
def test_17_no_vacuous_assertion():
    """17. 不存在恒真断言。"""
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_17b_no_empty_collection_pass(ev, vr, cl):
    """17b. 关键集合非空，避免空集合导致假通过。"""
    assert len(ev["events"]) >= 2
    assert len(vr["versions"]) >= 3
    assert len(cl["clauses"]) >= 10
    assert ev["event_count"] == len(ev["events"])
    assert vr["version_count"] == len(vr["versions"])


def test_17c_status_enum_applied(ev):
    """17c. 事件状态必须取自枚举，不得自造状态。"""
    enum = ev["status_enum"]
    for e in ev["events"]:
        assert e["change_event_status"] in enum, e["change_event_id"]
        assert e["status_definition"]


def test_17d_no_hardcoded_stats(mf, vr, ev, cl):
    """17d. 统计不得硬编码：逐项与明细复算比对。"""
    s = mf["summary"]
    recomputed = {
        "documents_total": len(mf["documents"]),
        "clause_extracted_docs": len(cl["clauses"]),
        "canonical_version_count": len(vr["versions"]),
        "change_event_count": len(ev["events"]),
        "versions_with_effective_date_from": sum(
            1 for v in vr["versions"] if v.get("effective_date_from")),
        "funds_with_verified_clause": len(
            {c["fund_code"] for c in cl["clauses"]}),
    }
    for k, val in recomputed.items():
        assert s[k] == val, k
    # 类别统计也必须与文件明细一致
    kinds = {}
    for d in mf["documents"]:
        kinds[d["document_kind"]] = kinds.get(d["document_kind"], 0) + 1
    assert s["documents_by_kind"] == kinds
