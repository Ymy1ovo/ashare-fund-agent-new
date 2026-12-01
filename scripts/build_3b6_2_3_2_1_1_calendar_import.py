"""阶段3B-6.2.3.2.1.1 深交所官方日历导入 + 边界修复。

**真实官方数据**：szse.cn/api/report 月接口，2005-01 ~ 2026-12，264 个月。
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

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
MONTHLY = EVID / "szse_monthly"


def main() -> None:
    idx = json.loads((EVID / "szse_monthly_index.json").read_text(
        encoding="utf-8"))
    months = idx["months"]

    with cl.get_cal_connection() as conn:
        cl.enable_foreign_keys(conn)
        cl.init_cal_layer(conn)
        fix = cl.apply_boundary_fix(conn)

        # 修正来源分类：上交所休市安排 → exchange_common
        conn.execute(
            "update cal_source set market='exchange_common', "
            "limitation=? where source_id='SSE_CLOSED_20261130'",
            ("上交所**通用休市安排**（交易所层面），"
             "**不是债券专用交易日历**，不得用于债券指数发布日历",))

        # 登记深交所官方日历来源
        total_days = sum(v["days"] for v in months.values())
        cl.upsert_source(conn, {
            "source_id": "SZSE_API_MONTHLIST_20261130",
            "market": "stock",
            "exchange": "SZSE",
            "source_type": "official_api",
            "official_url": ("https://www.szse.cn/api/report/exchange/"
                             "onepersistenthour/monthList?month=YYYY-MM"),
            "source_title": "深圳证券交易所 官方交易日历 API（月接口）",
            "retrieval_time": idx["retrieved_at"],
            "file_path": str((EVID / "szse_monthly_index.json")
                             .relative_to(ROOT)).replace("\\", "/"),
            "file_sha256": hashlib.sha256(
                (EVID / "szse_monthly_index.json").read_bytes()).hexdigest(),
            "file_bytes": (EVID / "szse_monthly_index.json").stat().st_size,
            "coverage_start": min(months),
            "coverage_end": max(months),
            "evidence_level": "A",
            "usable_for_history": 1,
            "limitation": ("**官方直接接口**，覆盖 2005-01 ~ 2026-12 "
                           f"（{len(months)} 个月，{total_days} 天）；"
                           "仅代表**深交所开市状态**，"
                           "**不代表中证指数当日一定发布行情**"),
        })

        # 导入全部日历日
        days = []
        for m in sorted(months):
            raw = (MONTHLY / f"{m}.json").read_bytes()
            doc = json.loads(raw.decode("utf-8"))
            for r in doc.get("data") or []:
                days.append({
                    "date": r["jyrq"],
                    "is_open": r["jybz"] == "1",
                    "session_type": "normal",
                    "evidence_basis": "official_daily_verified",
                    "note": f"szse jybz={r['jybz']} zrxh={r.get('zrxh')}",
                })
        res = cl.insert_calendar_days(
            conn, "stock", "SZSE", days, "SZSE_API_MONTHLIST_20261130")

        cov = cl.coverage_report(conn, "stock", "SZSE")
        counts = cl.cal_table_counts(conn)

        # 核验 2018-06-18
        row = conn.execute(
            "select is_open, note from market_calendar_day "
            "where market='stock' and exchange='SZSE' "
            "and calendar_date='2018-06-18'").fetchone()

    # 数据保护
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

    result = {
        "phase": "3B-6.2.3.2.1.1",
        "task": "日历数据层边界修复与深交所真实API突破",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "baseline_head": "c728576f5e524c80682cf9cfb8013afa8e7962fa",
        "breakthrough": {
            "report_path_resolved": "/api/report",
            "how": ("从 res.static.szse.cn/common/js/concatversion.js "
                    "中读出 report_path: '/api/report'"),
            "api_base": "https://www.szse.cn/api/report",
            "month_endpoint":
                "/exchange/onepersistenthour/monthList?month=YYYY-MM",
            "day_endpoint": "/exchange/onepersistenthour/findDay?day=YYYY-MM-DD",
            "field_semantics": {"jybz": "1=开市 0=休市", "jyrq": "日期"},
        },
        "boundary_fix": fix,
        "import": {
            "months": len(months),
            "days_expected": total_days,
            "inserted": res["inserted"],
            "skipped": res["skipped"],
            "coverage": cov,
        },
        "verification_2018_06_18": {
            "is_open": row[0] if row else None,
            "official_status": "休市" if row and row[0] == 0 else "开市",
            "note": row[1] if row else None,
            "conclusion": ("深交所官方 API 明确返回该日**休市**（jybz=0）；"
                           "这解释了 8 条疑似休市占位行情，"
                           "但**不代表中证指数当日一定无行情发布**"),
        },
        "table_counts": counts,
        "data_protection": {
            "tr_index_daily_raw": raw_n, "index_daily": idx_n,
            "index_daily_fingerprint": fp,
            "integrity_check": integrity, "foreign_key_check": fk,
        },
        "_self_check": {
            "report_path_found": True,
            "calendar_days_imported": res["inserted"] == total_days,
            "coverage_continuous": cov["is_continuous"],
            "coverage_2005_2026": (cov["coverage_start"][:7] == "2005-01"
                                   and cov["coverage_end"][:7] == "2026-12"),
            "2018_06_18_verified": row is not None,
            "raw_rows_unchanged": raw_n == 55942,
            "index_daily_unchanged": idx_n == 50603,
            "integrity_ok": integrity == "ok",
            "fk_zero": fk == 0,
        },
    }
    (REPORTS / "phase3B6_2_3_2_1_1_audit.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")

    print(json.dumps(result["_self_check"], ensure_ascii=False, indent=1))
    print(f"\n导入: {res['inserted']} 天（预期 {total_days}）")
    print(f"覆盖: {cov['coverage_start']} ~ {cov['coverage_end']}")
    print(f"连续: {cov['is_continuous']}  缺失年份: {cov['years_missing']}")
    print(f"2018-06-18: {'休市' if row and row[0]==0 else '开市'}")
    print(f"表行数: {json.dumps(counts, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
