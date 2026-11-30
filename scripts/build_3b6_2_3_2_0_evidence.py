"""阶段3B-6.2.3.2.0 官方证据源核验与候选逐项证据补齐。

只读研究：基于已取得的官方 PDF（本轮**首次真正解析文本**）+ 既有审计结论。
不改任何原始数据与既有审计结论。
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

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_0"
AUDIT_13 = REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json"

# 证据等级定义
EVIDENCE_LEVELS = {
    "A": "官方直接证据，能明确支持该具体候选的结论",
    "B": "官方通用规则或相关官方文件，有参考价值但不能完整证明具体候选",
    "C": "第三方资料、间接证据或有限抽样",
    "D": "尚无可靠证据",
}

# 已解析 PDF 的实测元数据（本轮 pdfplumber 真实提取）
PDF_FACTS = {
    "000300": {"pages": 16, "chars": 8299, "version": "2023年9月",
               "has_total_return_rule": True,
               "evidence": ("4.6 节明确定义全收益/净收益公式："
                            "全收益用**税前**开盘参考价修正，"
                            "净收益用**税后**开盘参考价（税率 10%）；"
                            "两者点位**不自然回落**，价格指数任其回落")},
    "000905": {"pages": 3, "chars": 1312, "version": "2022年5月 V1.2",
               "has_total_return_rule": False,
               "evidence": "价格指数选样规则简表，**不含全收益计算公式**"},
    "000906": {"pages": 3, "chars": 1312, "version": "2022年5月 V1.2",
               "has_total_return_rule": False,
               "evidence": "与 000905 同一份文件（SHA 相同）"},
    "000016": {"pages": 2, "chars": 842, "version": "2020年12月 V1.1",
               "has_total_return_rule": False,
               "evidence": "价格指数简表，不含全收益规则"},
    "000922": {"pages": 3, "chars": 1084, "version": "2022年10月 V1.2",
               "has_total_return_rule": False,
               "evidence": "含分红/股息字样但为选样规则，不含全收益公式"},
    "000942": {"pages": 3, "chars": 1142, "version": "2022年5月 V1.3",
               "has_total_return_rule": False,
               "evidence": "价格指数简表，不含全收益规则"},
    "H30184": {"pages": 2, "chars": 832, "version": "2024年11月 V1.2",
               "has_total_return_rule": False,
               "evidence": "价格指数简表，不含全收益规则"},
}


def load_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def file_sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def evidence_for(cand: dict) -> dict:
    """逐候选证据评估（严格区分 A/B/C/D）。"""
    code = cand["tr_code"]
    price = cand["price_index_code"]
    group = cand["market_group"]
    facts = PDF_FACTS.get(price)

    ev = {}

    # ---- 1. 官方编制方案 ----
    if facts:
        if facts["has_total_return_rule"]:
            ev["official_methodology"] = {
                "level": "B",
                "reason": ("已取得并**解析**官方编制方案，"
                           "含全收益/净收益明确公式；"
                           "但方案针对**价格指数**（000300），"
                           "全收益变体为「辅指数」，"
                           "**无独立编制方案**"),
                "file": f"reports/evidence/phase3B6_2_3_1_3/methodology_{price}.pdf",
                "text_file": f"reports/evidence/phase3B6_2_3_2_0/methodology_{price}.txt",
                "pages": facts["pages"],
                "version": facts["version"],
                "key_clause": facts["evidence"],
                "read": True,
                "applicable_to_this_candidate": "partial",
            }
        else:
            ev["official_methodology"] = {
                "level": "B",
                "reason": ("已取得并**解析**官方价格指数编制方案，"
                           "但**不含全收益/净收益计算公式**；"
                           "全收益变体无独立方案"),
                "file": f"reports/evidence/phase3B6_2_3_1_3/methodology_{price}.pdf",
                "text_file": f"reports/evidence/phase3B6_2_3_2_0/methodology_{price}.txt",
                "pages": facts["pages"],
                "version": facts["version"],
                "key_clause": facts["evidence"],
                "read": True,
                "applicable_to_this_candidate": "sample_rules_only",
            }
    else:
        ev["official_methodology"] = {
            "level": "D",
            "reason": (f"尝试 7 种命名未找到 {price} 官方编制方案；"
                       f"**不能推断为官方不存在**"),
            "read": False,
            "applicable_to_this_candidate": "none",
        }

    # ---- 2. 收益口径与分红处理 ----
    if group == "stock":
        if code == "H00300":
            ev["return_basis_rule"] = {
                "level": "A",
                "reason": ("000300 编制方案 4.6 节**直接给出**"
                           "沪深300全收益指数公式："
                           "税前现金红利再投资、点位不自然回落。"
                           "H00300 即该指数的全收益变体"),
                "source": "methodology_000300.txt 第 116-145 行",
                "read": True,
                "applicable_to_this_candidate": "yes",
            }
        elif facts and facts["has_total_return_rule"]:
            ev["return_basis_rule"] = {
                "level": "B",
                "reason": "同系列通用规则可参考，但无本指数专属条款",
                "read": True,
                "applicable_to_this_candidate": "partial",
            }
        else:
            ev["return_basis_rule"] = {
                "level": "C",
                "reason": ("官方名称确认口径类型（全收益/净收益），"
                           "但**分红再投资细则未取得**；"
                           "仅可参考 000300 通用公式（技术推断）"),
                "read": False,
                "applicable_to_this_candidate": "inferred",
            }
    elif group == "bond":
        ev["return_basis_rule"] = {
            "level": "D",
            "reason": ("未取得中债/上证国债指数编制说明；"
                       "**净价 / 全价 / 财富指数区别未获官方确认**；"
                       "不得用通用说明推断具体算法"),
            "read": False,
            "applicable_to_this_candidate": "none",
        }
    else:  # hk
        ev["return_basis_rule"] = {
            "level": "D",
            "reason": ("未取得中证港股通综合全收益指数编制方案；"
                       "港股分红处理、汇率处理均未确认"),
            "read": False,
            "applicable_to_this_candidate": "none",
        }

    # ---- 3. 真实历史起点 ----
    ev["historical_start"] = {
        "level": "D",
        "reason": ("基日/发布日已知（官方方案可证），"
                   "但**官方历史行情起始日**无证据；"
                   "API 最早返回日 = 请求起始日，不可作起点"),
        "read": False,
        "applicable_to_this_candidate": "none",
    }

    # ---- 4. 官方交易日历 ----
    if group == "stock":
        ev["official_calendar"] = {
            "level": "D",
            "reason": "仅有项目 A 股日历**代理**；官方指数发布日历未取得",
            "read": False,
            "applicable_to_this_candidate": "none",
        }
    else:
        ev["official_calendar"] = {
            "level": "D",
            "reason": f"{group} 市场官方日历未取得；**不得用 A 股日历替代**",
            "read": False,
            "applicable_to_this_candidate": "none",
        }

    # ---- 5. 历史时点可用性 ----
    ev["point_in_time"] = {
        "level": "D",
        "reason": ("无官方历史快照、无发布时间证明、无修订记录；"
                   "**当前可下载 ≠ 历史时点可用**"),
        "read": False,
        "applicable_to_this_candidate": "none",
    }

    # ---- 6. 修订机制 ----
    ev["revision_mechanism"] = {
        "level": "D",
        "reason": "未取得官方修订机制说明",
        "read": False,
        "applicable_to_this_candidate": "none",
    }

    # ---- 7. 合成行机制 ----
    ev["synthetic_row_mechanism"] = {
        "level": "C",
        "reason": ("对照实验已证实请求起始日合成行为（技术证据），"
                   "**官方未发布机制说明**"),
        "read": False,
        "applicable_to_this_candidate": "technical",
    }

    # ---- 8. 休市占位 ----
    susp = cand["suspected_market_closed_count"]
    ev["closed_placeholder"] = {
        "level": "D",
        "reason": (f"{susp} 条疑似休市占位，**无官方日历证据**"
                   if susp else "无该日记录，但市场日历仍 unknown"),
        "read": False,
        "applicable_to_this_candidate": "none",
    }

    return ev


def count_levels(ev: dict) -> dict:
    out = {}
    for v in ev.values():
        out[v["level"]] = out.get(v["level"], 0) + 1
    return dict(sorted(out.items()))


def main() -> None:
    EVID.mkdir(parents=True, exist_ok=True)
    m13 = load_json(AUDIT_13)

    rows = []
    for c in m13["candidates"]:
        ev = evidence_for(c)
        rows.append({
            "tr_code": c["tr_code"],
            "price_index_code": c["price_index_code"],
            "official_full_name": c["official_full_name"],
            "market_group": c["market_group"],
            "market_label": c["market_label"],
            "return_basis": c["return_basis"],
            "row_count": c["row_count"],
            "current_grade": c["current_grade"],
            "current_continuity": c["current_continuity"],
            "suspected_synthetic_count": c["suspected_synthetic_count"],
            "suspected_market_closed_count":
                c["suspected_market_closed_count"],
            "previous_tier": c["admission_tier"]["current_tier"],
            "evidence": ev,
            "evidence_level_counts": count_levels(ev),
            "has_level_a": any(v["level"] == "A" for v in ev.values()),
            "pdf_read": any(v.get("read") for v in ev.values()),
        })

    # 汇总
    level_dist = {}
    for r in rows:
        for v in r["evidence"].values():
            level_dist.setdefault(v["level"], 0)
            level_dist[v["level"]] += 1

    by_item = {}
    for r in rows:
        for k, v in r["evidence"].items():
            by_item.setdefault(k, {})
            by_item[k][v["level"]] = by_item[k].get(v["level"], 0) + 1

    doc = {
        "phase": "3B-6.2.3.2.0",
        "task": "官方证据源核验与全收益指数候选逐项证据补齐",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "baseline_head": "358956254fbec8d604119bd70bf9f4a56f36fea3",
        "read_only": True,
        "no_redownload_of_quotes": True,
        "evidence_levels": EVIDENCE_LEVELS,
        "pdf_parsing": {
            "tool": "pdfplumber",
            "newly_available": True,
            "note": ("本轮首次成功安装并解析 PDF；"
                     "此前所有阶段仅能提取元数据，**文本内容未核验**"),
            "files_parsed": len(PDF_FACTS),
        },
        "candidates": rows,
        "summary": {
            "total_candidates": len(rows),
            "evidence_level_distribution": level_dist,
            "by_item": by_item,
            "candidates_with_level_a": sum(
                1 for r in rows if r["has_level_a"]),
            "candidates_pdf_read": sum(1 for r in rows if r["pdf_read"]),
            "previous_tier_distribution": m13["summary"]["tier_distribution"],
            "grade_distribution": m13["summary"]["grade_distribution"],
            "continuity_distribution":
                m13["summary"]["continuity_distribution"],
            "gates": m13["summary"]["gates"],
        },
        "_self_check": {
            "twelve_candidates": len(rows) == 12,
            "all_have_8_evidence_items": all(
                len(r["evidence"]) == 8 for r in rows),
            "all_levels_valid": all(
                v["level"] in EVIDENCE_LEVELS
                for r in rows for v in r["evidence"].values()),
            "no_level_a_without_direct_evidence": all(
                r["has_level_a"] is False
                for r in rows if r["tr_code"] != "H00300"),
            "h00300_has_level_a": next(
                r for r in rows
                if r["tr_code"] == "H00300")["has_level_a"] is True,
            "tier_unchanged": all(
                r["previous_tier"] == next(
                    x["admission_tier"]["current_tier"]
                    for x in m13["candidates"]
                    if x["tr_code"] == r["tr_code"])
                for r in rows),
            "no_t4": not any(
                r["previous_tier"] == "T4_formal_research_series"
                for r in rows),
            "no_t5": not any(
                r["previous_tier"] == "T5_backtest_admitted"
                for r in rows),
            "gates_closed": (
                m13["summary"]["gates"]["ready_for_backtest"] is False
                and m13["summary"]["gates"]["ready_for_formal_ranking"]
                is False),
        },
    }
    (REPORTS / "phase3B6_2_3_2_0_candidate_evidence_matrix.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")

    print(json.dumps(doc["_self_check"], ensure_ascii=False, indent=1))
    print(f"\n证据等级分布: {json.dumps(level_dist, ensure_ascii=False)}")
    print(f"\n{'候选':14s} {'市场':6s} {'A':>2s} {'B':>2s} {'C':>2s} {'D':>2s}  {'层级':26s}")
    for r in rows:
        lc = r["evidence_level_counts"]
        print(f"{r['tr_code']:14s} {r['market_group']:6s} "
              f"{lc.get('A',0):>2} {lc.get('B',0):>2} "
              f"{lc.get('C',0):>2} {lc.get('D',0):>2}  "
              f"{r['previous_tier']:26s}")


if __name__ == "__main__":
    main()
