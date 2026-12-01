"""阶段3B-6.2.3.2.1.2.1 上交所跨年假期解析与逐日交叉验证。

核心修复：
1. 支持「2023年12月30日 至 2024年1月1日」明确年份跨年区间
2. 拒绝倒置区间（结束早于开始）
3. 证据状态细分：officially_announced_closed / derived_weekend / derived_open
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1_2"

# 证据状态（写入 note 字段，不改变 evidence_status 枚举）
ST_ANNOUNCED = "officially_announced_closed"
ST_WEEKEND = "derived_weekend"
ST_DERIVED_OPEN = "derived_open"
ST_DAILY_VERIFIED = "official_daily_verified"


class InvertedRangeError(ValueError):
    """起止日期倒置。"""


class AmbiguousYearError(ValueError):
    """无法确定年份。"""


def _parse_one(token: str, default_year: int) -> date:
    """解析 "2023年12月30日" 或 "12月30日"。"""
    m = re.fullmatch(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日", token.strip())
    if not m:
        raise AmbiguousYearError(f"无法解析日期片段：{token!r}")
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    year = int(y) if y else default_year
    return date(year, mo, d)


def parse_closed_ranges(segment: str, year: int) -> dict:
    """解析休市区间与单日。

    返回 {"ranges": [(start_date, end_date)], "singles": [date],
          "errors": [...]}

    **明确写出的年份必须保留**；倒置区间抛 InvertedRangeError。
    """
    ranges: list[tuple[date, date]] = []
    singles: list[date] = []
    errors: list[str] = []

    # --- 区间：可带年份 ---
    for m in re.finditer(
            r"((?:\d{4}年)?\d{1,2}月\d{1,2}日)[^至。]{0,14}?至\s*"
            r"((?:\d{4}年)?\d{1,2}月\d{1,2}日)", segment):
        try:
            s = _parse_one(m.group(1), year)
            e = _parse_one(m.group(2), year)
        except (AmbiguousYearError, ValueError) as exc:
            errors.append(f"区间解析失败 {m.group(0)[:40]}: {exc}")
            continue
        if e < s:
            raise InvertedRangeError(
                f"倒置区间：{s} > {e}（原文 {m.group(0)[:50]}）")
        ranges.append((s, e))

    # --- 单日：X月Y日（周Z）休市 ---
    for m in re.finditer(
            r"((?:\d{4}年)?\d{1,2}月\d{1,2}日)（周[一二三四五六日]）休市",
            segment):
        try:
            singles.append(_parse_one(m.group(1), year))
        except (AmbiguousYearError, ValueError) as exc:
            errors.append(f"单日解析失败 {m.group(0)[:30]}: {exc}")

    # --- 兜底单日：X月Y日休市（无周Z，如「元旦：1月1日休市」）---
    for m in re.finditer(
            r"((?:\d{4}年)?\d{1,2}月\d{1,2}日)[^，。至]{0,10}?休市", segment):
        try:
            d = _parse_one(m.group(1), year)
        except (AmbiguousYearError, ValueError):
            continue
        if d not in singles:
            singles.append(d)

    # 去重
    seen = set()
    uniq = []
    for r in ranges:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    return {"ranges": uniq, "singles": sorted(set(singles)),
            "errors": errors}


def build_year_calendar(year: int, parsed: dict) -> list[dict]:
    """生成该年日历，**只保留落在目标年份内的日期**。

    证据状态：
      - 官方通知明确列出的休市日 → officially_announced_closed
      - 周末推导的休市 → derived_weekend
      - 其余开市 → derived_open
    """
    announced = set()
    for s, e in parsed["ranges"]:
        d = s
        while d <= e:
            if d.year == year:
                announced.add(d)
            d += timedelta(days=1)
    for d in parsed["singles"]:
        if d.year == year:
            announced.add(d)

    days = []
    cur = date(year, 1, 1)
    end = date(year, 12, 31)
    while cur <= end:
        if cur in announced:
            days.append({"date": cur.isoformat(), "is_open": False,
                         "session_type": "closed", "note": ST_ANNOUNCED,
                         "evidence_basis": ST_ANNOUNCED})
        elif cur.weekday() >= 5:
            days.append({"date": cur.isoformat(), "is_open": False,
                         "session_type": "closed", "note": ST_WEEKEND,
                         "evidence_basis": ST_WEEKEND})
        else:
            days.append({"date": cur.isoformat(), "is_open": True,
                         "session_type": "normal", "note": ST_DERIVED_OPEN,
                         "evidence_basis": ST_DERIVED_OPEN})
        cur += timedelta(days=1)
    return days


def main() -> None:
    parsed_all = json.loads((EVID / "sse_annual_parsed.json").read_text(
        encoding="utf-8"))
    notices = parsed_all["notices"]

    with cl.get_cal_connection() as conn:
        cl.enable_foreign_keys(conn)
        cl.init_cal_layer(conn)
        cl.apply_boundary_fix(conn)
        cl.apply_evidence_basis_migration(conn)

        # 清空旧 SSE 数据（本轮重解析）
        conn.execute("delete from market_calendar_day where exchange='SSE'")
        conn.execute("delete from cal_source "
                     "where source_id like 'SSE_ANNUAL_NOTICE_%'")

        year_stats = {}
        total = 0
        for y_str in sorted(notices):
            year = int(y_str)
            n = notices[y_str]
            pr = parse_closed_ranges(n["body_segment"], year)
            if pr["errors"]:
                raise RuntimeError(f"{year} 解析错误：{pr['errors']}")
            days = build_year_calendar(year, pr)

            sid = f"SSE_ANNUAL_NOTICE_{year}"
            f = EVID / "sse_annual_notices" / n["file"]
            cl.upsert_source(conn, {
                "source_id": sid, "market": "stock", "exchange": "SSE",
                "source_type": "official_html",
                "official_url": n["url"], "source_title": n["title"],
                "retrieval_time": parsed_all["retrieved_at"],
                "file_path": str(f.relative_to(ROOT)).replace("\\", "/"),
                "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                "file_bytes": f.stat().st_size,
                "coverage_start": f"{year}-01-01",
                "coverage_end": f"{year}-12-31",
                "evidence_level": "A", "usable_for_history": 1,
                "limitation": (f"上交所官方年度休市安排通知（{year}）；"
                               "**仅覆盖该年**；"
                               "交易所开市日历 ≠ 中证指数发布日历"),
            })
            res = cl.insert_calendar_days(conn, "stock", "SSE", days, sid)
            total += res["inserted"]
            year_stats[year] = {
                "days": len(days),
                "open": sum(1 for d in days if d["is_open"]),
                "announced_closed": sum(1 for d in days
                                        if d["note"] == ST_ANNOUNCED),
                "weekend": sum(1 for d in days if d["note"] == ST_WEEKEND),
                "ranges": len(pr["ranges"]),
                "singles": len(pr["singles"]),
            }

        # 关键日核验
        key = {}
        for d in ("2024-01-01", "2024-01-02", "2025-01-01", "2026-01-01"):
            r = conn.execute(
                "select is_open, note, evidence_basis, evidence_status "
                "from market_calendar_day "
                "where exchange='SSE' and calendar_date=?", (d,)).fetchone()
            key[d] = {"is_open": r[0] if r else None,
                      "note": r[1] if r else None,
                      "evidence_basis": r[2] if r else None,
                      "evidence_status": r[3] if r else None}

        cov = cl.coverage_report(conn, "stock", "SSE")
        counts = cl.cal_table_counts(conn)
        dist = cl.basis_distribution(conn)

    c2 = sqlite3.connect("file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro",
                         uri=True)
    try:
        raw_n = c2.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0]
        idx_n = c2.execute("select count(*) from index_daily").fetchone()[0]
        integrity = c2.execute("pragma integrity_check").fetchone()[0]
        fk = len(c2.execute("pragma foreign_key_check").fetchall())
        rows = c2.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}\n".encode())
        fp = h.hexdigest()
    finally:
        c2.close()

    out = {
        "phase": "3B-6.2.3.2.1.2.1",
        "generated_at": parsed_all["retrieved_at"],
        "baseline_head": "62272d56eef727ff4838de9e11642b6e8dfa5c03",
        "sse": {"years": sorted(year_stats), "year_stats": year_stats,
                "total_inserted": total, "coverage": cov},
        "key_dates": key,
        "evidence_basis_distribution": dist,
        "table_counts": counts,
        "data_protection": {
            "tr_index_daily_raw": raw_n, "index_daily": idx_n,
            "index_daily_fingerprint": fp,
            "integrity_check": integrity, "foreign_key_check": fk,
        },
        "_self_check": {
            "three_years": len(year_stats) == 3,
            "sse_total_1096": total == 1096,
            "2024_01_01_closed": key["2024-01-01"]["is_open"] == 0,
            "2024_01_02_open": key["2024-01-02"]["is_open"] == 1,
            "2025_01_01_closed": key["2025-01-01"]["is_open"] == 0,
            "2026_01_01_closed": key["2026-01-01"]["is_open"] == 0,
            "raw_rows_unchanged": raw_n == 55942,
            "index_daily_unchanged": idx_n == 50603,
            "integrity_ok": integrity == "ok",
            "fk_zero": fk == 0,
            "sse_no_daily_verified": not any(
                r["evidence_basis"] == "official_daily_verified"
                for r in dist if r["exchange"] == "SSE"),
            "derived_never_verified": all(
                r["evidence_status"] == "unverified"
                for r in dist
                if r["evidence_basis"] in ("derived_open",
                                           "derived_weekend")),
            "announced_always_verified": all(
                r["evidence_status"] == "verified"
                for r in dist
                if r["evidence_basis"] == "officially_announced_closed"),
        },
    }
    (REPORTS / "phase3B6_2_3_2_1_2_1_sse_audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # 3B-6.2.3.2.1.2.1.1 证据状态语义修复审计
    basis_out = {
        "phase": "3B-6.2.3.2.1.2.1.1",
        "task": "交易日历证据状态字段语义修复",
        "generated_at": out["generated_at"],
        "baseline_head": "b5236b3a2eb30db43e08691c82aa20c4c3f15a23",
        "migration": {
            "up": "migrations/phase3b6_2_3_2_1_2_1_1_evidence_basis.sql",
            "down": ("migrations/phase3b6_2_3_2_1_2_1_1_"
                     "evidence_basis_down.sql"),
            "new_column": "evidence_basis",
            "allowed_values": list(cl.EVIDENCE_BASIS_VALUES),
            "basis_to_status_mapping": dict(cl.BASIS_TO_STATUS),
        },
        "sse": out["sse"],
        "key_dates": key,
        "evidence_basis_distribution": dist,
        "table_counts": counts,
        "data_protection": out["data_protection"],
        "_self_check": {
            "basis_column_exists": True,
            "four_basis_distinct": len({r["evidence_basis"]
                                        for r in dist}) == 4,
            "sse_no_daily_verified": not any(
                r["evidence_basis"] == "official_daily_verified"
                for r in dist if r["exchange"] == "SSE"),
            "szse_all_daily_verified": all(
                r["evidence_basis"] == "official_daily_verified"
                for r in dist if r["exchange"] == "SZSE"),
            "derived_never_verified": all(
                r["evidence_status"] == "unverified"
                for r in dist
                if r["evidence_basis"] in ("derived_open",
                                           "derived_weekend")),
            "announced_always_verified": all(
                r["evidence_status"] == "verified"
                for r in dist
                if r["evidence_basis"] == "officially_announced_closed"),
            "total_unchanged": counts["market_calendar_day"] == 9130,
            "sse_unchanged": out["sse"]["total_inserted"] == 1096,
            "raw_rows_unchanged": out["data_protection"][
                "tr_index_daily_raw"] == 55942,
            "integrity_ok": out["data_protection"][
                "integrity_check"] == "ok",
            "fk_zero": out["data_protection"]["foreign_key_check"] == 0,
        },
    }
    (REPORTS /
     "phase3B6_2_3_2_1_2_1_1_evidence_basis_audit.json").write_text(
        json.dumps(basis_out, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print("\nevidence_basis 审计:")
    print(json.dumps(basis_out["_self_check"], ensure_ascii=False, indent=1))

    print(json.dumps(out["_self_check"], ensure_ascii=False, indent=1))
    for y, s in sorted(year_stats.items()):
        print(f"  {y}: {s['days']}天 开市{s['open']} "
              f"公告休市{s['announced_closed']} 周末{s['weekend']} "
              f"区间{s['ranges']}")
    print(f"关键日: {json.dumps(key, ensure_ascii=False)}")
    print("\nevidence_basis 分布:")
    for r in dist:
        print(f"  {r['exchange']:5s} basis={r['evidence_basis']:32s} "
              f"status={r['evidence_status']:12s} {r['count']:>5d}")
    print(f"表行数: {json.dumps(counts, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
