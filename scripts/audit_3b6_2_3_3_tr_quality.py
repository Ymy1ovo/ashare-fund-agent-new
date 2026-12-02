"""阶段3B-6.2.3.3 全收益指数历史行情质量与可计算性审计脚本。

只读原始证据与数据库，不发起网络请求，不写入业务表。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research import tr_history_quality as q  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_2_0"
OUT_JSON = REPORTS / "phase3B6_2_3_3_candidate_matrix.json"
OUT_MANIFEST = REPORTS / "phase3B6_2_3_3_evidence_manifest.json"
DB = ROOT / "data" / "fund_agent.db"

BASELINE_HEAD = "6e97e5ef43ac9aae96f4f25c140851bc323d3e67"

# 数据保护基线
EXPECTED = {
    "tr_index_daily_raw": 55942,
    "index_daily": 50603,
    "market_calendar_day": 9130,
    "index_publication_calendar": 0,
    "cal_source": 7,
}
EXPECTED_FINGERPRINT = (
    "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6"
)


def db_snapshot() -> dict:
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {t: conn.execute("select count(*) from %s" % t).fetchone()[0]
               for t in EXPECTED}
        out["SSE"] = conn.execute(
            "select count(*) from market_calendar_day where exchange='SSE'"
        ).fetchone()[0]
        out["SZSE"] = conn.execute(
            "select count(*) from market_calendar_day where exchange='SZSE'"
        ).fetchone()[0]
        out["H20184_20130628_close"] = conn.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0]
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        rows = conn.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(("%s|%s|%s|%s\n" % (r[0], r[1], r[2], r[3])).encode())
        out["index_daily_fingerprint"] = h.hexdigest()
        out["evidence_basis"] = dict(conn.execute(
            "select evidence_basis, count(*) from market_calendar_day "
            "group by 1").fetchall())
        return out
    finally:
        conn.close()


def verify_evidence(manifest: dict) -> dict:
    """56 份本轮响应 + 264 份深交所 + 34 份原有证据 SHA 核验。"""
    out = {"checked": 0, "bad": [], "groups": {}}

    bad = []
    for rec in manifest["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(rec["tag"] + ":missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(rec["tag"] + ":sha")
    out["groups"]["official_56"] = {"checked": len(manifest["requests"]),
                                    "bad": bad}
    out["checked"] += len(manifest["requests"])
    out["bad"].extend(bad)

    e1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((e1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    bad2 = [m for m, info in idx["months"].items()
            if hashlib.sha256((e1 / "szse_monthly" / ("%s.json" % m)
                               ).read_bytes()).hexdigest() != info["sha256"]]
    out["groups"]["szse_264"] = {"checked": len(idx["months"]), "bad": bad2}
    out["checked"] += len(idx["months"])
    out["bad"].extend(bad2)

    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    finally:
        conn.close()
    bad3 = []
    for rel, sha in rows:
        f = ROOT / rel
        if not f.exists():
            bad3.append(rel + ":missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != sha:
            bad3.append(rel + ":sha")
    out["groups"]["original_34"] = {"checked": len(rows), "bad": bad3}
    out["checked"] += len(rows)
    out["bad"].extend(bad3)

    out["all_ok"] = not out["bad"]
    return out


def build_evidence_manifest(manifest: dict) -> dict:
    """输出本轮证据清单与 SHA256（引用现有文件，不复制不重抓）。"""
    entries = []
    for rec in manifest["requests"]:
        f = ROOT / rec["raw_file"]
        entries.append({
            "tag": rec["tag"],
            "url": rec.get("url"),
            "request_time": rec.get("request_time"),
            "http_status": rec.get("http_status"),
            "raw_file": rec["raw_file"],
            "bytes": f.stat().st_size if f.exists() else None,
            "sha256": rec["sha256"],
            "sha256_reverified": (
                hashlib.sha256(f.read_bytes()).hexdigest() == rec["sha256"]
                if f.exists() else False),
        })
    return {
        "phase": "3B-6.2.3.3",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "baseline_head": BASELINE_HEAD,
        "evidence_dir": "reports/evidence/phase3B6_2_3_2_2_0",
        "no_refetch": True,
        "no_refetch_note": ("本轮为研究与审计任务，复用 3B-6.2.3.2.2.0 "
                            "已保存的 56 份官方原始响应，未发起任何网络请求"),
        "file_count": len(entries),
        "files": entries,
    }


def check_protection(snapshot: dict, evidence: dict) -> dict:
    diffs = {}
    for k, v in EXPECTED.items():
        if snapshot.get(k) != v:
            diffs[k] = {"expected": v, "actual": snapshot.get(k)}
    if snapshot.get("index_daily_fingerprint") != EXPECTED_FINGERPRINT:
        diffs["index_daily_fingerprint"] = {
            "expected": EXPECTED_FINGERPRINT,
            "actual": snapshot.get("index_daily_fingerprint")}
    if snapshot.get("H20184_20130628_close") != 0.0:
        diffs["H20184_20130628_close"] = {
            "expected": 0.0,
            "actual": snapshot.get("H20184_20130628_close")}
    if snapshot.get("integrity_check") != "ok":
        diffs["integrity_check"] = snapshot.get("integrity_check")
    if snapshot.get("foreign_key_check") != 0:
        diffs["foreign_key_check"] = snapshot.get("foreign_key_check")
    return {
        "snapshot": snapshot,
        "differences": diffs,
        "protected": not diffs and evidence.get("all_ok"),
        "evidence": evidence,
    }


def main() -> int:
    manifest = q.load_manifest()
    matrix = q.build_candidate_matrix(manifest)

    audited = q.audit_all(manifest)
    detail = {}
    for a in audited:
        code = a["tr_code"]
        detail[code] = {
            "source_authenticity": a["source_authenticity"],
            "structure_quality": a["structure_quality"],
            "ohlc_completeness": a["ohlc_completeness"],
            "gaps": a["gaps"],
            "gap_attribution": a["gap_attribution"],
            "anomalies": a["anomalies"],
            "known_anomalies": a["known_anomalies"],
            "return_basis": a["return_basis"],
            "return_calculation": a["return_calculation"],
            "point_in_time": a["point_in_time"],
            "quality_grade": a["quality_grade"],
            "backfilled_history": a["backfilled_history"],
            "anchor_isolation": a["anchor_isolation"],
            "permissions": a["permissions"],
            "cross_interval": q.cross_interval_consistency(code, manifest),
        }

    snapshot = db_snapshot()
    evidence = verify_evidence(manifest)
    protection = check_protection(snapshot, evidence)

    doc = {
        "phase": "3B-6.2.3.3",
        "task": "全收益指数历史行情质量与可计算性研究",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "baseline_head": BASELINE_HEAD,
        "previous_phase": "3B-6.2.3.2.2.0.3",
        "no_refetch": True,
        "candidates": matrix["candidates"],
        "semantics": matrix["semantics"],
        "summary": matrix["summary"],
        "detail": detail,
        "data_protection": protection,
        "evidence_manifest": "reports/phase3B6_2_3_3_evidence_manifest.json",
        "immutable_conclusions": {
            "actual_publication_status": "unknown（12 只全部）",
            "T4": 0,
            "T5": 0,
            "tradeDate_is_not_publish_time": True,
            "publishDate_cannot_derive_daily_state": True,
            "exchange_calendar_cannot_replace_index_calendar": True,
            "historical_record_exists_is_not_actual_publication": True,
            "historical_revision_mechanism_not_proven": True,
            "point_in_time_availability_not_proven": True,
            "start_padding_rows": 12,
            "suspected_placeholder_rows": 8,
            "H20184_20130628_close_kept": 0.0,
        },
        "_self_check": {
            "twelve_candidates_audited": len(matrix["candidates"]) == 12,
            "all_shas_verified": evidence["all_ok"],
            "no_duplicate_dates": all(
                not d["structure_quality"]["has_duplicate_dates"]
                for d in detail.values()),
            "no_nonfinite_values": all(
                not d["structure_quality"]["has_nonfinite_values"]
                for d in detail.values()),
            "all_allowed_returns_independently_verified": all(
                d["return_calculation"]["independent_verification"]["verified"]
                for d in detail.values()
                if d["return_calculation"]["allowed_real_calculation"]),
            "no_real_calc_on_blocked_grades": all(
                d["return_calculation"]["return_count"] == 0
                for d in detail.values()
                if not d["return_calculation"]["allowed_real_calculation"]),
            "no_formal_return_series": all(
                d["return_calculation"]["is_formal_return_series"] is False
                for d in detail.values()),
            "backfilled_history_excluded": all(
                d["return_calculation"]["exclude_backfilled"] is True
                for d in detail.values()),
            "anchor_isolation_all_clean": all(
                d["anchor_isolation"]["isolated"]
                for d in detail.values()),
            "all_publication_status_unknown": all(
                c["actual_publication_status"] == "unknown"
                for c in matrix["candidates"]),
            "all_point_in_time_unknown": all(
                d["point_in_time"]["point_in_time_status"] == "unknown"
                for d in detail.values()),
            "no_candidate_reached_Q4": all(
                c["quality_grade"] != "Q4" for c in matrix["candidates"]),
            "gates_unchanged": (
                matrix["summary"]["gates"]["ready_for_backtest"] is False
                and matrix["summary"]["gates"]["ready_for_formal_ranking"]
                is False
                and matrix["summary"]["gates"][
                    "ready_for_3b6_2_3_1_series_build"] is False),
            "data_protected": protection["protected"],
        },
    }

    OUT_JSON.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8", newline="\n")
    OUT_MANIFEST.write_text(
        json.dumps(build_evidence_manifest(manifest), ensure_ascii=False,
                   indent=1) + "\n",
        encoding="utf-8", newline="\n")

    print("=" * 60)
    print("阶段3B-6.2.3.3 审计完成")
    print("=" * 60)
    print(json.dumps(matrix["summary"], ensure_ascii=False, indent=1))
    print()
    print("数据保护:", "PASS" if protection["protected"] else "FAIL")
    if protection["differences"]:
        print("差异:", json.dumps(protection["differences"],
                                ensure_ascii=False))
    print("证据核验:", evidence["checked"], "份，异常",
          len(evidence["bad"]))
    print()
    print("自校验:")
    for k, v in doc["_self_check"].items():
        print("  %-38s %s" % (k, "OK" if v else "FAIL"))
    print()
    print("写入:", OUT_JSON.name, "|", OUT_MANIFEST.name)
    return 0 if all(doc["_self_check"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
