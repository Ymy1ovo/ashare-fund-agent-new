"""阶段3B-6.2.3.2.1 官方交易日历数据源发现与数据层建设。

只读行情、只写 cal_* 表。**未取得的日期保持 unknown，不补全。**
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import calendar_layer as cl  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_1"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    EVID.mkdir(parents=True, exist_ok=True)
    disc = json.loads((EVID / "calendar_source_discovery.json")
                      .read_text(encoding="utf-8"))

    with cl.get_cal_connection() as conn:
        cl.enable_foreign_keys(conn)
        cl.init_cal_layer(conn)

        # 本轮登记的真实来源（**均为不可用于历史核验**）
        sources = []

        # 1) 深交所交易日历页（发现 API 但未取得数据）
        szse_dom = EVID / "szse_calendar_dom.html"
        if szse_dom.exists():
            sources.append({
                "source_id": "SZSE_CAL_PAGE_20261130",
                "market": "stock", "exchange": "SZSE",
                "source_type": "official_html",
                "official_url": "https://www.szse.cn/aboutus/calendar/",
                "source_title": "深圳证券交易所 交易日历页",
                "retrieval_time": disc["generated_at"],
                "file_path": str(szse_dom.relative_to(ROOT)).replace("\\", "/"),
                "file_sha256": sha(szse_dom),
                "file_bytes": szse_dom.stat().st_size,
                "coverage_start": None, "coverage_end": None,
                "evidence_level": "B",
                "usable_for_history": 0,
                "limitation": ("页面存在且发现真实 API 路径 "
                               "`{report_path}/exchange/onepersistenthour/"
                               "monthList?month=YYYY-MM`（覆盖 2005-2026），"
                               "但 **report_path 前缀未能确定**，"
                               "**未取得任何日历数据**"),
            })

        # 2) 上交所休市安排页（部分内容）
        sse_dom = EVID / "sse_closed_dom.html"
        if sse_dom.exists():
            sources.append({
                "source_id": "SSE_CLOSED_20261130",
                "market": "bond", "exchange": "SSE",
                "source_type": "official_html",
                "official_url": ("https://www.sse.com.cn/disclosure/"
                                 "dealinstruc/closed/"),
                "source_title": "上海证券交易所 休市安排",
                "retrieval_time": disc["generated_at"],
                "file_path": str(sse_dom.relative_to(ROOT)).replace("\\", "/"),
                "file_sha256": sha(sse_dom),
                "file_bytes": sse_dom.stat().st_size,
                "coverage_start": None, "coverage_end": None,
                "evidence_level": "B",
                "usable_for_history": 0,
                "limitation": ("提取到 7 行休市安排，但**仅覆盖单一年度**"
                               "（推断 2015 年），页面生成时间 2023-06-05；"
                               "**不是债券市场专用日历**，"
                               "**无法覆盖 2004-2026**"),
            })

        # 3) 上交所「日历」页实为股东大会日历
        sse_cal = EVID / "sse_calendar_page_dom.html"
        if sse_cal.exists():
            sources.append({
                "source_id": "SSE_CAL_PAGE_20261130",
                "market": "stock", "exchange": "SSE",
                "source_type": "official_html",
                "official_url": ("https://www.sse.com.cn/disclosure/"
                                 "dealinstruc/calendar/"),
                "source_title": "上海证券交易所 日历页（实为股东大会日历）",
                "retrieval_time": disc["generated_at"],
                "file_path": str(sse_cal.relative_to(ROOT)).replace("\\", "/"),
                "file_sha256": sha(sse_cal),
                "file_bytes": sse_cal.stat().st_size,
                "coverage_start": None, "coverage_end": None,
                "evidence_level": "D",
                "usable_for_history": 0,
                "limitation": ("该页为**股东大会日历**"
                               "（证券代码/网络投票起始日/股东会开会日），"
                               "**与交易日历无关**"),
            })

        for s in sources:
            cl.upsert_source(conn, s)

        # 本轮**未取得任何日历数据** → 不写入任何 market_calendar_day
        counts = cl.cal_table_counts(conn)
        cov_stock = cl.coverage_report(conn, "stock", "SZSE")
        cov_bond = cl.coverage_report(conn, "bond", "SSE")
        cov_hk = cl.coverage_report(conn, "hk", "HKEX")
        iso = cl.assert_cal_isolated(conn)

        idx_fp = None
        raw_n = idx_n = 0
        integrity = fk = None
        import sqlite3
        c2 = sqlite3.connect(
            "file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro", uri=True)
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
            idx_fp = h.hexdigest()
        finally:
            c2.close()

    result = {
        "phase": "3B-6.2.3.2.1",
        "task": "官方交易日历数据源发现与历史日历建设",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "baseline_head": "7f38481d86843fab436acfcdf667a64a8c663029",
        "read_only_on_quotes": True,
        "data_layer": {
            "tables": list(cl.CAL_TABLES),
            "migration": "migrations/phase3b6_2_3_2_1_calendar.sql",
            "rollback": "migrations/phase3b6_2_3_2_1_calendar_down.sql",
            "separation_note": ("market_calendar_day（交易所开市）与 "
                                "index_publication_calendar（指数发布）"
                                "**严格分离**"),
        },
        "sources_registered": sources,
        "calendar_data_obtained": {
            "stock_sse": 0, "stock_szse": 0, "bond_sse": 0, "hk_hkex": 0,
            "total_days": 0,
            "reason": ("本轮发现深交所真实 API 路径但 report_path 未确定；"
                       "上交所仅有单年度休市安排；"
                       "中证与港交所均未取得；"
                       "**未取得任何可用于 2004-2026 历史核验的日历数据**"),
        },
        "coverage": {
            "stock_szse": cov_stock, "bond_sse": cov_bond, "hk_hkex": cov_hk,
        },
        "isolation": iso,
        "table_counts": counts,
        "data_protection": {
            "tr_index_daily_raw": raw_n,
            "index_daily": idx_n,
            "index_daily_fingerprint": idx_fp,
            "integrity_check": integrity,
            "foreign_key_check": fk,
        },
        "_self_check": {
            "three_tables_created": len(iso["cal_tables"]) == 3,
            "isolated_from_quotes": iso["isolated"],
            "sources_registered": len(sources) == 3,
            "no_calendar_days_fabricated": counts["market_calendar_day"] == 0,
            "no_publication_fabricated":
                counts["index_publication_calendar"] == 0,
            "raw_rows_unchanged": raw_n == 55942,
            "index_daily_unchanged": idx_n == 50603,
            "integrity_ok": integrity == "ok",
            "fk_zero": fk == 0,
        },
    }
    (REPORTS / "phase3B6_2_3_2_1_audit.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")

    print(json.dumps(result["_self_check"], ensure_ascii=False, indent=1))
    print(f"\n表行数: {json.dumps(counts, ensure_ascii=False)}")
    print(f"来源登记: {len(sources)}")
    print(f"日历数据: 0 天（未取得）")
    print(f"隔离: {iso['isolated']}")
    print(f"原始数据: raw={raw_n} index={idx_n} integrity={integrity} fk={fk}")


if __name__ == "__main__":
    main()
