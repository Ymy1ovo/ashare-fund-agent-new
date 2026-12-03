"""阶段3B-6.2.3.4.2.0.2 局部变更验证分级与版本生效日期关联修复。

只改本阶段证据产物与测试，不重抓原始文件，不改数据库与既有封板产物。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
RAW = EVID / "raw"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "41498668365af4f6492ef0e2daf5d748c32813b7"
PHASE = "3B-6.2.3.4.2.0.2"

PROTECTED_TABLES = (
    "benchmark_composite", "benchmark_composite_component", "fund_master",
    "index_daily", "tr_index_daily_raw", "market_calendar_day",
    "index_publication_calendar",
)

# 事件状态枚举（语义清晰，互斥）
EVENT_STATUS = {
    "verified": "完整基准变更：双版本齐备 + 公告明确记载 + 明确生效日期",
    "partial_change_verified":
        "局部要素变更：公告证实变化事实与生效日期，但未取得变更前后完整基准",
    "potential_benchmark_change":
        "疑似变更：有版本差异或公告线索，但未被官方明确证实",
    "unverified": "证据不足",
}


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load(name):
    return json.loads((EVID / name).read_text(encoding="utf-8"))


def dump(name, obj):
    (EVID / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 数据保护
def _fp(conn, table):
    cols = [r[1] for r in conn.execute("pragma table_info(%s)" % table)]
    order = ", ".join(cols)
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("select %s from %s order by %s"
                            % (order, table, order)):
        h.update(("%s\n" % "|".join("" if v is None else str(v)
                                   for v in row)).encode())
        n += 1
    return {"row_count": n, "content_sha256": h.hexdigest()}


def db_snapshot():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {"tables": {}}
        for t in PROTECTED_TABLES:
            out["tables"][t] = _fp(conn, t)
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        return out
    finally:
        conn.close()


def guard_protected():
    out = {"phase_raw": {}, "prev_raw_count": None,
           "prev_raw_aggregate_sha256": None, "prev41": {}}
    for f in sorted(RAW.glob("*")):
        if f.is_file():
            out["phase_raw"][f.name] = sha256_file(f)
    prev = ROOT / "reports/evidence/phase3B6_2_3_4_0/raw"
    files = sorted(x for x in prev.glob("*") if x.is_file())
    out["prev_raw_count"] = len(files)
    h = hashlib.sha256()
    for f in files:
        h.update(("%s|%s\n" % (f.name, sha256_file(f))).encode())
    out["prev_raw_aggregate_sha256"] = h.hexdigest()
    p41 = ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
    for name in ("benchmark_clause_extraction.json",
                 "benchmark_version_timeline.json",
                 "benchmark_evidence_manifest.json"):
        p = p41 / name
        out["prev41"][name] = sha256_file(p) if p.exists() else None
    return out


# ---------------------------------------------------------------- 事件分级
def classify_event(ev, versions):
    """按证据完整度重定事件状态。

    完整 verified 必须同时满足：
      ① 同基金存在 >=2 个语义不同的规范化版本
      ② 公告明确记载变更事实
      ③ 公告写出明确生效日期
    缺①者只能算局部要素变更（partial_change_verified）。
    """
    code = ev["fund_code"]
    vs = [v for v in versions if v["fund_code"] == code]
    sigs = {v["canonical_signature"] for v in vs}
    has_two = len(sigs) >= 2
    has_fact = ev.get("change_fact_verification") == "change_fact_verified"
    has_eff = ev.get("effective_date_from") is not None

    ev["verified_version_count"] = len(vs)
    ev["distinct_signature_count"] = len(sigs)
    ev["conditions"] = {
        "two_distinct_versions": has_two,
        "official_change_fact": has_fact,
        "explicit_effective_date": has_eff,
    }
    if has_two and has_fact and has_eff:
        status = "verified"
        scope = "full_benchmark_change"
    elif has_fact and has_eff:
        status = "partial_change_verified"
        scope = "partial_element_change"
    elif has_fact:
        status = "potential_benchmark_change"
        scope = "partial_element_change"
    else:
        status = "unverified"
        scope = "unknown"
    ev["change_event_status"] = status
    ev["change_scope"] = scope
    ev["status_definition"] = EVENT_STATUS[status]
    if status == "partial_change_verified":
        ev["timeline_verification"] = "timeline_partially_verified"
        ev["timeline_scope_note"] = (
            "timeline_partially_verified 仅表示该局部要素变更事件的生效日期"
            "已由公告证实，**不代表**该基金完整基准版本时间线已建立")
        ev["not_a_full_version_note"] = (
            "本事件只证明基准要素发生更换及生效日期，公告未给出变更前后"
            "完整基准公式与全部权重，因此不构造完整版本，不计入"
            "完整基准版本变更统计")
    elif status == "verified":
        ev["timeline_verification"] = "timeline_verified"
        ev.pop("timeline_scope_note", None)
    return ev


# ---------------------------------------------------------------- 版本日期关联
VERSION_DATE_LINKS = {
    # 新版本：公告明确写出生效日期
    ("519066", "current"): {
        "effective_date_from": "2026-07-27",
        "effective_date_source_event": "519066_ce01",
        "effective_date_origin": "99fund.pdf_p1_explicit",
        "effective_date_quote":
            "决定自 2026年7月27日起调整旗下部分基金的业绩比较基准",
        "effective_date_page": 1,
        "effective_date_role": "benchmark_effective",
    },
}


def link_version_dates(versions, events):
    """把已证实的生效日期关联到对应规范化版本，并建立事件关联。"""
    ev_by = {e["change_event_id"]: e for e in events}
    for v in versions:
        key = (v["fund_code"], v["version_status"])
        if key in VERSION_DATE_LINKS:
            info = dict(VERSION_DATE_LINKS[key])
            ev = ev_by.get(info["effective_date_source_event"])
            if ev and ev["effective_date_from"] == info["effective_date_from"]:
                v.update(info)
                v["linked_change_event_id"] = ev["change_event_id"]
                v["effective_date_evidence"] = {
                    "event_id": ev["change_event_id"],
                    "source_file": ev["source_file"],
                    "source_sha256": ev["source_sha256"],
                    "source_page": info["effective_date_page"],
                    "quote": info["effective_date_quote"],
                    "origin": info["effective_date_origin"],
                }
                v["date_verification"] = "verified"
            else:
                v["date_verification"] = "event_mismatch"
        elif v["fund_code"] == "519066" and v["version_status"] == "historical":
            # 旧版本的结束日期没有原文支持，保持 null
            v["effective_date_to"] = None
            v["linked_change_event_id"] = "519066_ce01"
            v["date_verification"] = "end_date_unavailable"
            v["end_date_note"] = (
                "公告只写出新基准自 2026-07-27 起生效，**未写出旧基准的"
                "结束日期**；不得推断为 2026-07-26，故 effective_date_to "
                "保持 null")
        else:
            v.setdefault("date_verification", "no_evidence")
    return versions


# ---------------------------------------------------------------- 统计
def summarize(mf, clauses, versions, events):
    """所有统计由明细动态计算，禁止硬编码。"""
    kinds = {}
    for d in mf["documents"]:
        kinds[d["document_kind"]] = kinds.get(d["document_kind"], 0) + 1

    clause_codes = {c["fund_code"] for c in clauses}
    by_status = {}
    for e in events:
        by_status[e["change_event_status"]] = \
            by_status.get(e["change_event_status"], 0) + 1

    full_events = [e for e in events
                   if e["change_event_status"] == "verified"]
    partial_events = [e for e in events
                      if e["change_event_status"] == "partial_change_verified"]

    vers_with_eff = [v for v in versions if v.get("effective_date_from")]
    vers_with_to = [v for v in versions if v.get("effective_date_to")]

    return {
        "statistic_objects": {
            "change_events_verified":
                "完整基准变更事件：双版本+公告事实+明确生效日三条件齐备",
            "change_events_partial":
                "局部要素变更事件：事实与生效日已被公告证实，但无完整前后版本",
            "canonical_versions": "按语义签名归并的完整基准版本",
            "versions_with_effective_date_from":
                "已关联明确生效开始日期的版本",
            "versions_with_effective_date_to":
                "已关联明确生效结束日期的版本（无原文则不计）",
        },
        "total_funds": len(mf["funds"]),
        "funds_with_any_document": sum(
            1 for f in mf["funds"] if f["document_count"] > 0),
        "funds_without_document": sum(
            1 for f in mf["funds"] if f["document_count"] == 0),
        "funds_with_verified_clause": len(clause_codes),
        "funds_with_page_only_clause": sum(
            1 for f in mf["funds"] if f["audit_status"] == "official_page_only"),
        "funds_with_unverified_clause": sum(
            1 for f in mf["funds"] if f["document_count"] > 0
            and f["fund_code"] not in clause_codes),
        "documents_total": len(mf["documents"]),
        "current_contract_count": kinds.get("current_contract", 0),
        "current_prospectus_count": kinds.get("current_prospectus", 0),
        "historical_prospectus_count": kinds.get("historical_prospectus", 0),
        "custody_agreement_count": kinds.get("custody_agreement", 0),
        "benchmark_change_notice_count": kinds.get(
            "benchmark_change_notice", 0),
        "general_amendment_notice_count": kinds.get(
            "general_amendment_notice", 0),
        "clause_extracted_docs": len(clauses),
        "effective_date_known_docs": sum(
            1 for d in mf["documents"] if d.get("effective_date")),
        "canonical_version_count": len(versions),
        "funds_with_multiple_versions": len(
            {v["fund_code"] for v in versions
             if sum(1 for x in versions
                    if x["fund_code"] == v["fund_code"]) > 1}),
        "change_event_count": len(events),
        "change_events_verified": len(full_events),
        "change_events_partial": len(partial_events),
        "change_event_status_distribution": by_status,
        "verified_partial_element_changes": sum(
            1 for e in partial_events
            if e.get("element_changes")),
        "versions_with_effective_date_from": len(vers_with_eff),
        "versions_with_effective_date_to": len(vers_with_to),
        "change_events_with_effective_date": sum(
            1 for e in events if e.get("effective_date_from")),
        "timeline_verified_event_count": sum(
            1 for e in events if e.get("timeline_verification")
            == "timeline_verified"),
        "timeline_partial_event_count": sum(
            1 for e in events if e.get("timeline_verification")
            == "timeline_partially_verified"),
        "documents_by_kind": kinds,
        "official_evidence_coverage_rate": round(
            len(clause_codes) / len(mf["funds"]), 4),
        "page_verified_clause_count": sum(
            1 for c in clauses if c.get("page_locator_status") == "verified"),
        "page_unverified_clause_count": sum(
            1 for c in clauses if c.get("source_page") is None),
        "clause_fund_codes": sorted(clause_codes),
        "consistency_note": (
            "局部要素变更事件（partial_change_verified）不计入"
            "change_events_verified；所有统计由明细动态复算"),
    }


def gate_status():
    return {
        "ready_for_research_analysis": True,
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "ready_for_3b6_2_3_1_series_build": False,
        "benchmark_fully_reproducible": False,
        "note": "本轮只做验收修复，不开放任何门禁",
    }


# ---------------------------------------------------------------- 报告
def write_report(mf, clauses, versions, events, summary):
    s = summary
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.2.0.2 局部变更验证分级与版本生效日期关联报告\n")
    A("**输入 HEAD**：`%s`" % mf["input_head"])
    A("**生成时间**：%s" % mf["generated_at"])
    A("> 本阶段为验收修复：区分「局部要素变更」与「完整基准变更」，")
    A("> 并把已证实的生效日期关联到规范化版本。未重抓原始文件。\n")
    A("---\n")
    A("## 1. 变更事件验证分级（本轮核心修正）\n")
    A("**完整 `verified` 必须同时满足三个条件：**\n")
    A("1. 同基金存在 ≥2 个语义不同的规范化版本")
    A("2. 官方公告明确记载变更事实")
    A("3. 公告写出明确生效日期\n")
    A("缺第 1 条者，即使事实与生效日期都已证实，也只能是")
    A("`partial_change_verified`（局部要素变更）。\n")
    A("| 事件 | 基金 | 状态 | 变更范围 | 双版本 | 事实 | 生效日 |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for e in events:
        c = e["conditions"]
        A("| `%s` | `%s` | **`%s`** | `%s` | %s | %s | %s |" % (
            e["change_event_id"], e["fund_code"], e["change_event_status"],
            e["change_scope"],
            "✅" if c["two_distinct_versions"] else "❌",
            "✅" if c["official_change_fact"] else "❌",
            "✅" if c["explicit_effective_date"] else "❌"))
    A("")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    A("| 变更事件总数 | **%d** |" % s["change_event_count"])
    A("| **完整 verified 事件** | **%d** |" % s["change_events_verified"])
    A("| **局部 change_verified 事件** | **%d** |" % s["change_events_partial"])
    A("| 已验证局部要素变更 | %d |" % s["verified_partial_element_changes"])
    A("| 有明确生效日期的事件 | %d |"
      % s["change_events_with_effective_date"])
    A("")
    A("---\n")
    A("## 2. 001938 事件状态修复\n")
    e1 = [e for e in events if e["fund_code"] == "001938"][0]
    A("| 项 | 修复前 | 修复后 |")
    A("| --- | --- | --- |")
    A("| `change_event_status` | `verified`（越级） | **`%s`** |"
      % e1["change_event_status"])
    A("| `change_scope` | 无 | **`%s`** |" % e1["change_scope"])
    A("| `verified_version_count` | 0 | **%d**（如实反映无完整版本） |"
      % e1["verified_version_count"])
    A("| `timeline_verification` | `timeline_verified`（含义不清） | "
      "**`%s`** |" % e1["timeline_verification"])
    A("| 变更事实 | `change_fact_verified` | **保留** `%s` |"
      % e1["change_fact_verification"])
    A("| 生效日期 | 2026-11-30 | **保留** %s |" % e1["effective_date_from"])
    A("| 公告页码 | 12 | **保留** %s |"
      % e1.get("announcement_paragraph_page"))
    A("| 文件 SHA | 已记录 | **保留** `%s` |" % e1["source_sha256"][:16])
    A("")
    A("**局部要素变更事实**：")
    for ch in (e1.get("element_changes") or []):
        A("- %s → %s" % (ch["from"], ch["to"]))
    A("")
    A("> %s\n" % e1.get("not_a_full_version_note", ""))
    A("> %s\n" % e1.get("timeline_scope_note", ""))
    A("---\n")
    A("## 3. 519066 版本生效日期关联\n")
    A("| 项 | 修复前 | 修复后 |")
    A("| --- | --- | --- |")
    A("| 新版本 `effective_date_from` | null | **2026-07-27** |")
    A("| 旧版本 `effective_date_to` | null | **null（保持）** |")
    A("")
    A("| 版本 | 状态 | eff_from | eff_to | 关联事件 | 日期验证 |")
    A("| --- | --- | --- | --- | --- | --- |")
    for v in versions:
        A("| `%s` | `%s` | %s | %s | %s | `%s` |" % (
            v["canonical_benchmark_version_id"], v["version_status"],
            v.get("effective_date_from") or "null",
            v.get("effective_date_to") or "null",
            v.get("linked_change_event_id") or "—",
            v.get("date_verification")))
    A("")
    v_new = [v for v in versions
             if v["fund_code"] == "519066"
             and v.get("effective_date_from")][0]
    A("**新版本生效日期的证据链**：\n")
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| 事件 ID | `%s` |" % v_new["effective_date_evidence"]["event_id"])
    A("| 来源文件 | `%s` |"
      % Path(v_new["effective_date_evidence"]["source_file"]).name)
    A("| 文件 SHA256 | `%s` |"
      % v_new["effective_date_evidence"]["source_sha256"])
    A("| 页码 | %s |" % v_new["effective_date_evidence"]["source_page"])
    A("| 原文 | %s |" % v_new["effective_date_evidence"]["quote"])
    A("")
    v_old = [v for v in versions
             if v["fund_code"] == "519066"
             and v["version_status"] == "historical"][0]
    A("**旧版本结束日期为何保持 null**：\n")
    A("> %s\n" % v_old.get("end_date_note", ""))
    A("---\n")
    A("## 4. 事件与版本关联\n")
    A("| 事件 | 关联版本数 | 关联版本 ID | 语义签名数 |")
    A("| --- | ---: | --- | ---: |")
    for e in events:
        vs = [v for v in versions
              if v["fund_code"] == e["fund_code"]]
        A("| `%s` | %d | %s | %d |" % (
            e["change_event_id"], len(vs),
            "、".join("`%s`" % v["canonical_benchmark_version_id"]
                     for v in vs) or "—",
            e["distinct_signature_count"]))
    A("")
    A("---\n")
    A("## 5. 统计总览（明细动态复算）\n")
    A("| 项目 | 值 |")
    A("| --- | ---: |")
    for k in ("total_funds", "funds_with_any_document", "funds_without_document",
              "funds_with_verified_clause", "documents_total",
              "current_contract_count", "current_prospectus_count",
              "historical_prospectus_count", "custody_agreement_count",
              "benchmark_change_notice_count", "general_amendment_notice_count",
              "clause_extracted_docs", "canonical_version_count",
              "change_event_count", "change_events_verified",
              "change_events_partial", "versions_with_effective_date_from",
              "versions_with_effective_date_to",
              "change_events_with_effective_date",
              "timeline_verified_event_count", "timeline_partial_event_count",
              "page_verified_clause_count", "page_unverified_clause_count"):
        A("| `%s` | **%s** |" % (k, s[k]))
    A("| 官方证据覆盖率 | **%d%%** |"
      % round(s["official_evidence_coverage_rate"] * 100))
    A("")
    A("---\n")
    A("## 6. 门禁\n")
    A("| 门禁 | 值 |")
    A("| --- | --- |")
    for k, val in mf["gates"].items():
        if k == "note":
            continue
        A("| `%s` | **%s** |" % (k, str(val).lower()))
    A("")
    (EVID / "evidence_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    before_prot = guard_protected()
    before_db = db_snapshot()

    mf = load("manifest.json")
    cl = load("benchmark_clauses.json")
    vr = load("benchmark_versions.json")
    ev = load("benchmark_change_events.json")

    # 1) 事件分级重判
    events = [classify_event(dict(e), vr["versions"]) for e in ev["events"]]

    # 2) 版本生效日期关联
    versions = link_version_dates([dict(v) for v in vr["versions"]], events)

    # 3) 统计
    summary = summarize(mf, cl["clauses"], versions, events)

    after_db = db_snapshot()
    after_prot = guard_protected()
    diffs = [t for t in PROTECTED_TABLES
             if before_db["tables"][t] != after_db["tables"][t]]
    prot = {
        "db_unchanged": not diffs and before_db["integrity_check"] == "ok",
        "db_differences": diffs,
        "db_write_count": 0,
        "phase_raw_unchanged":
            before_prot["phase_raw"] == after_prot["phase_raw"],
        "phase_raw_count": len(after_prot["phase_raw"]),
        "prev_raw_count": after_prot["prev_raw_count"],
        "prev_raw_unchanged": (before_prot["prev_raw_aggregate_sha256"]
                               == after_prot["prev_raw_aggregate_sha256"]),
        "prev41_unchanged": before_prot["prev41"] == after_prot["prev41"],
    }

    now_s = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    mf["phase"] = PHASE
    mf["generated_at"] = now_s
    mf["input_head"] = INPUT_HEAD
    mf["summary"] = summary
    mf["canonical_versions"] = versions
    mf["change_events"] = events
    mf["event_status_enum"] = EVENT_STATUS
    mf["gates"] = gate_status()
    mf["data_protection"] = prot
    mf["fix_note"] = (
        "阶段3B-6.2.3.4.2.0.2 修复：001938 局部要素变更降级为 "
        "partial_change_verified；519066 新版本关联生效日期 2026-07-27；"
        "旧版本结束日期保持 null")
    dump("manifest.json", mf)

    vr["phase"] = PHASE
    vr["generated_at"] = now_s
    vr["input_head"] = INPUT_HEAD
    vr["versions"] = versions
    vr["version_count"] = len(versions)
    vr["date_link_note"] = (
        "版本生效日期必须引用官方公告事件；无原文明示的结束日期保持 null")
    dump("benchmark_versions.json", vr)

    ev["phase"] = PHASE
    ev["generated_at"] = now_s
    ev["input_head"] = INPUT_HEAD
    ev["events"] = events
    ev["event_count"] = len(events)
    ev["status_enum"] = EVENT_STATUS
    dump("benchmark_change_events.json", ev)

    write_report(mf, cl["clauses"], versions, events, summary)

    print(json.dumps(
        {k: summary[k] for k in
         ("change_event_count", "change_events_verified",
          "change_events_partial", "versions_with_effective_date_from",
          "versions_with_effective_date_to", "canonical_version_count")},
        ensure_ascii=False, indent=1))
    print("db unchanged:", prot["db_unchanged"],
          "| phase raw unchanged:", prot["phase_raw_unchanged"],
          "| prev raw unchanged:", prot["prev_raw_unchanged"],
          "| prev41 unchanged:", prot["prev41_unchanged"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
