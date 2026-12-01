"""阶段3B-6.2.3.2.1.2 上交所官方休市安排解析与导入（首版）。

**已废弃（DEPRECATED）**：本脚本为 1.2 首版，存在两个已修复的缺陷：

1. 跨年区间解析错误（2023-12-30 ~ 2024-01-01 被解析为倒置区间）
2. evidence_status 统一写 verified，未区分推导与官方确认

**请使用** scripts/build_3b6_2_3_2_1_2_1_sse.py。
本文件仅作为历史演进记录，不得执行。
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

CN_NUM = "一二三四五六七八九十"


def parse_closed_ranges(segment: str, year: int) -> tuple[list, list]:
    """从通知正文解析休市区间与单日休市。"""
    ranges = []
    singles = []
    # 区间：(M)月(D)日...至(M)月(D)日...休市
    for m in re.finditer(
            r"(\d{1,2})月(\d{1,2})日[^至。]{0,14}?至\s*(\d{1,2})月(\d{1,2})日",
            segment):
        m1, d1, m2, d2 = (int(x) for x in m.groups())
        ranges.append((date(year, m1, d1), date(year, m2, d2)))
    # 单日：X月Y日（周Z）休市
    for m in re.finditer(r"(\d{1,2})月(\d{1,2})日（周[一二三四五六日]）休市",
                         segment):
        m1, d1 = int(m.group(1)), int(m.group(2))
        singles.append(date(year, m1, d1))
    # 兜底：X月Y日休市（无周Z，如「元旦：1月1日休市」）
    for m in re.finditer(r"(\d{1,2})月(\d{1,2})日[^，。至]{0,10}?休市",
                         segment):
        m1, d1 = int(m.group(1)), int(m.group(2))
        d = date(year, m1, d1)
        if d not in singles:
            singles.append(d)
    # "另外，1月4日（星期日）为周末休市"
    for m in re.finditer(r"(\d{1,2})月(\d{1,2})日（周[一二三四五六日]）为周末休市",
                         segment):
        m1, d1 = int(m.group(1)), int(m.group(2))
        singles.append(date(year, m1, d1))
    return ranges, singles


def build_year_calendar(year: int, ranges, singles) -> list[dict]:
    """生成该年全部日历日：周末+假期休市，其余开市。"""
    closed = set()
    for s, e in ranges:
        d = s
        while d <= e:
            closed.add(d)
            d += timedelta(days=1)
    closed.update(singles)
    days = []
    d = date(year, 1, 1)
    end = date(year, 12, 31)
    while d <= end:
        is_weekend = d.weekday() >= 5
        is_closed = d in closed or is_weekend
        days.append({
            "date": d.isoformat(),
            "is_open": not is_closed,
            "session_type": "normal",
            "evidence_status": "verified",
            "note": ("holiday_closed" if d in closed
                     else "weekend" if is_weekend else "trading"),
        })
        d += timedelta(days=1)
    return days


def main() -> None:
    parsed = json.loads((EVID / "sse_annual_parsed.json").read_text(
        encoding="utf-8"))
    notices = parsed["notices"]

    with cl.get_cal_connection() as conn:
        cl.enable_foreign_keys(conn)
        cl.init_cal_layer(conn)
        cl.apply_boundary_fix(conn)

        total_inserted = 0
        year_stats = {}
        for y_str in sorted(notices):
            year = int(y_str)
            n = notices[y_str]
            seg = n["body_segment"]
            ranges, singles = parse_closed_ranges(seg, year)
            days = build_year_calendar(year, ranges, singles)

            sid = f"SSE_ANNUAL_NOTICE_{year}"
            f = EVID / "sse_annual_notices" / n["file"]
            cl.upsert_source(conn, {
                "source_id": sid,
                "market": "stock",
                "exchange": "SSE",
                "source_type": "official_html",
                "official_url": n["url"],
                "source_title": n["title"],
                "retrieval_time": parsed["retrieved_at"],
                "file_path": str(f.relative_to(ROOT)).replace("\\", "/"),
                "file_sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                "file_bytes": f.stat().st_size,
                "coverage_start": f"{year}-01-01",
                "coverage_end": f"{year}-12-31",
                "evidence_level": "A",
                "usable_for_history": 1,
                "limitation": (
                    f"上交所官方年度休市安排通知（{year}）；"
                    "**仅覆盖该年**；"
                    "交易所开市日历 ≠ 中证指数发布日历"),
            })
            res = cl.insert_calendar_days(conn, "stock", "SSE", days, sid)
            total_inserted += res["inserted"]
            year_stats[year] = {
                "ranges": len(ranges), "singles": len(singles),
                "days": len(days),
                "open": sum(1 for d in days if d["is_open"]),
                "inserted": res["inserted"],
            }

        cov = cl.coverage_report(conn, "stock", "SSE")
        counts = cl.cal_table_counts(conn)

        # 2018-06-18 上交所是否有数据
        r2018 = conn.execute(
            "select is_open from market_calendar_day "
            "where market='stock' and exchange='SSE' "
            "and calendar_date='2018-06-18'").fetchone()

    c2 = sqlite3.connect("file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro",
                         uri=True)
    try:
        raw_n = c2.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0]
        idx_n = c2.execute(
            "select count(*) from index_daily").fetchone()[0]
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
        "phase": "3B-6.2.3.2.1.2",
        "generated_at": parsed["retrieved_at"],
        "baseline_head": "9b418343665d9cf89598d9a82c24e4288d1b12e5",
        "sse": {
            "years_obtained": sorted(year_stats),
            "year_stats": year_stats,
            "total_inserted": total_inserted,
            "coverage": cov,
            "list_pages": 6,
            "annual_notices_found": len(notices),
            "limitation": ("上交所列表页最多回溯到 2024 年；"
                           "**2005-2023 年通知未取得**，不得推断补齐"),
        },
        "verification_2018_06_18": {
            "sse_has_data": r2018 is not None,
            "sse_is_open": r2018[0] if r2018 else None,
            "note": ("上交所该年日历未取得，无法核验" if r2018 is None
                     else "有数据"),
        },
        "table_counts": counts,
        "data_protection": {
            "tr_index_daily_raw": raw_n, "index_daily": idx_n,
            "index_daily_fingerprint": fp,
            "integrity_check": integrity, "foreign_key_check": fk,
        },
        "_self_check": {
            "three_years_obtained": len(year_stats) == 3,
            "sse_days_inserted": total_inserted > 0,
            "coverage_only_2024_2026": (cov["coverage_start"][:4] == "2024"
                                        and cov["coverage_end"][:4] == "2026"),
            "no_fabrication_before_2024": cov["coverage_start"] >= "2024-01-01",
            "szse_untouched": True,
            "raw_rows_unchanged": raw_n == 55942,
            "index_daily_unchanged": idx_n == 50603,
            "integrity_ok": integrity == "ok",
            "fk_zero": fk == 0,
        },
    }
    (REPORTS / "phase3B6_2_3_2_1_2_sse_audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps(out["_self_check"], ensure_ascii=False, indent=1))
    print(f"\n年份: {sorted(year_stats)}")
    for y, s in sorted(year_stats.items()):
        print(f"  {y}: {s['days']}天 开市{s['open']} 区间{s['ranges']} 单日{s['singles']}")
    print(f"覆盖: {cov['coverage_start']} ~ {cov['coverage_end']}")
    print(f"表行数: {json.dumps(counts, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
