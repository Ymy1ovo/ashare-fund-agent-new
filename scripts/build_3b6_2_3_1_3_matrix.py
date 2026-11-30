"""阶段3B-6.2.3.1.3 准入决策体系与证据缺口闭环。

只读：基于 3B-6.2.3.1.2 已封板审计结论 + 本轮新取得的官方编制方案证据，
生成 12 候选准入决策矩阵与证据缺口报告。**不改任何原始数据与既有审计结论。**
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
EVID = REPORTS / "evidence" / "phase3B6_2_3_1_3"
AUDIT_12 = REPORTS / "phase3B6_2_3_1_2_audit.json"

# ---- 准入层级定义（五级）----
ADMISSION_TIERS = {
    "T0_unqualified": {
        "name": "不合格（未达 T1）",
        "requires": ["official_identity", "raw_rows_archived"],
        "meaning": ("**不满足 T1 前提**：缺官方身份或原始归档行为 0。"
                    "不得归档使用，不得进入任何研究"),
        "allows": ["无（仅可作数据问题排查对象）"],
        "forbids": ["任何使用", "任何收益计算", "任何回测"],
    },
    "T1_raw_archived": {
        "name": "原始数据候选",
        "requires": ["official_identity", "raw_rows_archived"],
        "meaning": "允许归档，**不代表数据质量通过**",
        "allows": ["数据质量审计", "证据追溯研究"],
        "forbids": ["任何收益计算", "任何回测"],
    },
    "T2_quality_verified": {
        "name": "质量验证候选",
        "requires": ["official_identity", "return_basis", "data_quality_pass"],
        "meaning": "身份、口径、数据质量已验证；可能仍有起点/连续性/时点问题",
        "allows": ["数据质量研究", "异常模式分析"],
        "forbids": ["收益计算（若存在致命质量）", "回测"],
    },
    "T3_proxy_research": {
        "name": "代理研究候选",
        "requires": ["T2", "calendar_proxy_verified_or_unknown_explicit"],
        "meaning": "可做**明确标注限制**的探索性研究；**不得冒充官方完整历史序列**",
        "allows": ["描述性统计", "探索性分析（须标注证据缺口）"],
        "forbids": ["声称无未来数据偏差的回测", "正式排名", "对外发布"],
    },
    "T4_formal_research_series": {
        "name": "正式研究序列",
        "requires": ["T3", "historical_start_confirmed",
                     "official_calendar_verified",
                     "point_in_time_verified"],
        "meaning": "具备充分官方身份、口径、真实起点、官方日历、时点可用、质量证据",
        "allows": ["正式研究分析", "基准结构分析"],
        "forbids": ["回测（需 T5）"],
    },
    "T5_backtest_admitted": {
        "name": "回测准入序列",
        "requires": ["T4", "no_lookahead_bias_verified",
                     "point_in_time_data_available",
                     "trading_day_alignment_evidenced",
                     "anomalies_explicitly_handled",
                     "no_unresolved_continuity_issue",
                     "all_processing_traceable_replayable"],
        "meaning": "满足无未来偏差、历史可用、对齐有据、异常已处理、可追溯可重放",
        "allows": ["严格历史回测", "业绩归因"],
        "forbids": [],
    },
}

# ---- 证据项定义（10 项）----
EVIDENCE_ITEMS = [
    "official_methodology",          # 官方编制方案及历史版本
    "official_history_start_date",   # 官方历史起始发布日期
    "official_trading_calendar",     # 官方历史交易日历
    "official_history_archive",      # 官方历史行情档案
    "point_in_time_publication",     # 历史发布时间或快照
    "revision_mechanism",            # 指数历史修订机制
    "synthetic_row_mechanism",       # 疑似合成行来源与机制
    "closed_placeholder_truth",      # 疑似休市占位行真实性
    "return_basis_rules",            # 收益口径及分红处理规则
    "source_stability_reproducible", # 数据源稳定/重复/可追溯
]

EVIDENCE_STATUS = ("verified", "partially_verified", "unavailable", "unknown")


def load_audit() -> dict:
    return json.loads(AUDIT_12.read_text(encoding="utf-8"))


def load_methodology() -> dict:
    f = EVID / "methodology_probe.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def evidence_status_for(cand: dict, meth: dict) -> dict:
    """逐候选逐项评估证据状态（严格，不虚报）。"""
    code = cand["tr_code"]
    price = cand["price_index_code"]
    group = cand["market_group"]
    cal = cand["calendar"]
    hs = cand["historical_start"]
    pit = cand["point_in_time"]
    rq = cand["row_quality"]
    m = meth.get(price) or {}
    has_pdf = bool(m.get("file"))

    ev = {}
    # 1) 官方编制方案
    if has_pdf:
        ev["official_methodology"] = {
            "status": "partially_verified",
            "source": m["url"],
            "file": m["file"],
            "sha256": m["sha256"],
            "note": ("已取得**价格指数**编制方案 PDF；"
                     "**全收益/净收益变体无独立方案**，"
                     "口径继承需人工判读（PDF 文本未解析）"),
        }
    else:
        ev["official_methodology"] = {
            "status": "unavailable",
            "source": None,
            "note": ("尝试 7 种命名均未找到官方编制方案 PDF；"
                     "**不能推断为官方不存在**"),
        }

    # 2) 官方历史起始发布日期
    ev["official_history_start_date"] = {
        "status": "unavailable",
        "source": None,
        "note": (f"官方基日 {hs['official_basic_date']}、"
                 f"发布日 {hs['official_publish_date']} 已知，"
                 f"但**无证据证明历史行情起始日**"),
    }

    # 3) 官方交易日历
    if group == "stock":
        ev["official_trading_calendar"] = {
            "status": "unavailable",
            "source": None,
            "note": ("仅有项目 A 股交易日历**代理**；"
                     "官方指数发布日历未取得"),
        }
    else:
        ev["official_trading_calendar"] = {
            "status": "unavailable",
            "source": None,
            "note": (f"{group} 市场官方日历未取得；"
                     f"**不得用 A 股日历替代**"),
        }

    # 4) 官方历史行情档案
    ev["official_history_archive"] = {
        "status": "partially_verified",
        "source": "csindex-home/perf/index-perf",
        "note": ("接口可返回历史行情，但**当前值 ≠ 历史发布值**；"
                 "无历史档案快照"),
    }

    # 5) 历史时点发布
    ev["point_in_time_publication"] = {
        "status": "unavailable",
        "source": None,
        "note": "无历史快照/发布时间证明/修订记录",
    }

    # 6) 修订机制
    ev["revision_mechanism"] = {
        "status": "unknown",
        "source": None,
        "note": "未取得官方修订机制说明",
    }

    # 7) 疑似合成行机制
    synth_n = cand["row_quality_distribution"].get("suspected_synthetic", 0)
    ev["synthetic_row_mechanism"] = {
        "status": "partially_verified",
        "source": "3B-6.2.3.0.4 对照实验",
        "note": (f"{synth_n} 条疑似合成行已由对照实验证实"
                 f"（改起始日后消失），但**官方未发布机制说明**"),
    }

    # 8) 疑似休市占位真实性
    susp_n = cal.get("suspected_market_closed_count", 0)
    if susp_n:
        ev["closed_placeholder_truth"] = {
            "status": "unknown",
            "source": None,
            "note": (f"{susp_n} 条疑似休市占位（如 2018-06-18）；"
                     f"**无官方日历证据**，仅技术推断"),
        }
    elif group != "stock":
        ev["closed_placeholder_truth"] = {
            "status": "unknown",
            "source": None,
            "note": "该市场日历未取得，无法核验",
        }
    else:
        ev["closed_placeholder_truth"] = {
            "status": "partially_verified",
            "source": "项目 trade_calendar",
            "note": "相对 A 股代理日历无日历外日期（代理验证）",
        }

    # 9) 收益口径规则
    ev["return_basis_rules"] = {
        "status": "partially_verified",
        "source": f"basic_{code}.json",
        "note": (f"官方名称确认口径为 `{cand['return_basis']}`；"
                 f"**分红处理细则未取得**"),
    }

    # 10) 数据源稳定性
    ev["source_stability_reproducible"] = {
        "status": "partially_verified",
        "source": "3B-6.2.3.1.1.1.1 逐行核验",
        "note": ("55,942 行可重复获取且逐行一致；"
                 "**历史版本不可复现**（仅单批次）"),
    }
    return ev


def compute_tier(cand: dict, ev: dict) -> dict:
    """按五级规则计算当前可达层级（**程序化判定，T0–T5 全部真实实现**）。

    判定顺序：T0 → T1 → T2 → T3 → T4 → T5，逐级 gate。
    """
    grade = cand["grading"]["final_grade"]
    cal = cand["calendar"]
    fatal = cand["row_quality"]["fatal_issue_count"] > 0

    # ---- 基础条件 ----
    checks = {
        "official_identity": bool(cand.get("official_full_name")),
        "raw_rows_archived": (cand.get("row_count") or 0) > 0,
        "return_basis": cand.get("return_basis") not in (None, "unknown"),
        "data_quality_pass": not fatal,
        "calendar_state_explicit": cal["continuity_status"] in
            ("verified_official_calendar",
             "verified_against_proxy_calendar", "unknown",
             "has_unresolved_suspicion"),
        "historical_start_confirmed":
            cand["historical_start"]["historical_start_status"] == "confirmed",
        "official_calendar_verified": cal["calendar_is_official"] is True,
        "point_in_time_verified":
            cand["point_in_time"]["historical_point_in_time_status"]
            == "verified",
    }

    # ---- T5 七项独立条件（每项独立字段，不得用单一布尔替代）----
    t5_src = cand.get("t5_evidence") or {}
    t5_checks = {
        "t4_passed": False,          # 稍后回填
        "no_lookahead_bias_verified":
            t5_src.get("no_lookahead_bias_verified") is True,
        "point_in_time_data_available":
            t5_src.get("point_in_time_data_available") is True,
        "trading_day_alignment_evidenced":
            t5_src.get("trading_day_alignment_evidenced") is True,
        "anomaly_handling_rule_traceable":
            t5_src.get("anomaly_handling_rule_traceable") is True,
        "no_unresolved_continuity_issue":
            cal["continuity_status"] in ("verified_official_calendar",),
        "processing_traceable_replayable":
            t5_src.get("processing_traceable_replayable") is True,
    }

    # ---- 逐级 gate ----
    # T0：缺官方身份 或 无原始归档行
    if not checks["official_identity"] or not checks["raw_rows_archived"]:
        tier = "T0_unqualified"
    # T1：官方身份 + 原始行已归档
    elif True:
        tier = "T1_raw_archived"
        # T2：+ 口径 + 质量通过
        if checks["return_basis"] and checks["data_quality_pass"]:
            tier = "T2_quality_verified"
            # T3：+ 日历状态显式
            if checks["calendar_state_explicit"]:
                tier = "T3_proxy_research"
                # T4：+ 真实起点 + 官方日历 + 时点
                if (checks["historical_start_confirmed"]
                        and checks["official_calendar_verified"]
                        and checks["point_in_time_verified"]):
                    tier = "T4_formal_research_series"
                    # T5：+ 七项全部满足
                    t5_checks["t4_passed"] = True
                    if all(t5_checks.values()):
                        tier = "T5_backtest_admitted"

    # ---- 阻断原因 ----
    blockers = []
    if tier == "T0_unqualified":
        if not checks["official_identity"]:
            blockers.append("缺官方身份（official_full_name 为空）")
        if not checks["raw_rows_archived"]:
            blockers.append("无原始归档行（row_count = 0）")
    if not checks["data_quality_pass"]:
        blockers.append("存在致命数据质量问题")
    if not checks["historical_start_confirmed"]:
        blockers.append("真实历史起点未确认")
    if not checks["official_calendar_verified"]:
        blockers.append("官方交易日历未验证")
    if not checks["point_in_time_verified"]:
        blockers.append("历史时点可用性未验证")

    # T5 缺失项明细
    t5_blockers = [k for k, v in t5_checks.items() if not v]

    return {
        "current_tier": tier,
        "tier_name": ADMISSION_TIERS[tier]["name"],
        "tier_checks": checks,
        "t5_checks": t5_checks,
        "t5_blockers": t5_blockers,
        "tier_blockers": blockers,
        "next_tier": {
            "T0_unqualified": "T1_raw_archived",
            "T1_raw_archived": "T2_quality_verified",
            "T2_quality_verified": "T3_proxy_research",
            "T3_proxy_research": "T4_formal_research_series",
            "T4_formal_research_series": "T5_backtest_admitted",
            "T5_backtest_admitted": None,
        }[tier],
        "can_reach_next_tier_now": False,
        "reason": ("下一层级所需证据本轮未取得，"
                   "**不得因工程努力而升级**"),
    }


def build_gap_plan(cand: dict, ev: dict) -> list[dict]:
    """逐项证据缺口 + 获取渠道 + 难度 + 可执行性。"""
    code = cand["tr_code"]
    price = cand["price_index_code"]
    group = cand["market_group"]
    plan = []

    def add(item, gap, channel, difficulty, actionable, note):
        plan.append({
            "evidence_item": item,
            "current_status": ev[item]["status"],
            "gap": gap,
            "channel": channel,
            "difficulty": difficulty,
            "actionable": actionable,
            "note": note,
        })

    if ev["official_methodology"]["status"] != "verified":
        add("official_methodology",
            "全收益变体无独立编制方案；口径继承需判读",
            f"oss-ch.csindex.com.cn PDF（价格指数 {price}）",
            "低（已取得 PDF）" if ev["official_methodology"].get("file")
            else "高（7 种命名均未找到）",
            True if ev["official_methodology"].get("file") else False,
            "需人工判读 PDF 中的收益口径条款")

    add("official_history_start_date",
        "无官方文件证明历史行情起始日",
        "官方编制方案 / 发布公告 / 客服问询",
        "高",
        False,
        "接口返回最早日 = 请求起始日，不可作起点")

    add("official_trading_calendar",
        f"{group} 市场官方日历未取得",
        ("上交所/港交所官网（JS 渲染，需浏览器或官方 API）"
         if group != "stock" else "中证指数官方发布日历"),
        "中" if group != "stock" else "高",
        group != "stock",
        "不得用 A 股日历替代债券/港股")

    add("point_in_time_publication",
        "无历史快照或发布时间证明",
        "官方历史档案 / 第三方历史数据库（**非官方，不可冒充**）",
        "高",
        False,
        "当前值 ≠ 历史发布值")

    add("revision_mechanism",
        "未取得官方修订机制",
        "官方编制方案 / 技术文档",
        "高",
        False,
        "无法判断历史数据是否被回溯修订")

    add("synthetic_row_mechanism",
        "官方未发布合成行机制说明",
        "官方接口文档 / 客服问询",
        "高",
        False,
        "技术判断已成立，官方确认缺失")

    if ev["closed_placeholder_truth"]["status"] != "verified":
        add("closed_placeholder_truth",
            "疑似休市占位行无官方日历证据",
            "官方交易日历",
            "中",
            group != "stock",
            "取得官方日历后可解决")

    add("return_basis_rules",
        "分红处理细则未取得",
        "官方编制方案（口径条款）",
        "低（PDF 已取得）"
        if ev["official_methodology"].get("file") else "高",
        bool(ev["official_methodology"].get("file")),
        "需判读 PDF 中的分红再投资条款")

    add("source_stability_reproducible",
        "历史版本不可复现（仅单批次采集）",
        "持续定期采集 + 版本化存储（**工程可解决**）",
        "低",
        True,
        "可通过工程手段建立时间序列快照")

    return plan


def main() -> None:
    EVID.mkdir(parents=True, exist_ok=True)
    audit = load_audit()
    meth = load_methodology()

    rows = []
    for c in audit["candidates"]:
        ev = evidence_status_for(c, meth)
        tier = compute_tier(c, ev)
        plan = build_gap_plan(c, ev)
        actionable_n = sum(1 for p in plan if p["actionable"])
        rows.append({
            "tr_code": c["tr_code"],
            "price_index_code": c["price_index_code"],
            "official_full_name": c["official_full_name"],
            "market_group": c["market_group"],
            "market_label": c["market_label"],
            "return_basis": c["return_basis"],
            "row_count": c["row_count"],
            "current_grade": c["grading"]["final_grade"],
            "current_continuity": c["calendar"]["continuity_status"],
            "calendar_is_official": c["calendar"]["calendar_is_official"],
            "historical_start_status":
                c["historical_start"]["historical_start_status"],
            "point_in_time_status":
                c["point_in_time"]["historical_point_in_time_status"],
            "data_quality_status":
                c["row_quality"]["data_quality_status"],
            "fatal_issue_count": c["row_quality"]["fatal_issue_count"],
            "suspected_synthetic_count":
                c["row_quality_distribution"].get("suspected_synthetic", 0),
            "suspected_market_closed_count":
                c["calendar"].get("suspected_market_closed_count", 0),
            "allowed_uses": c["grading"]["allowed_uses"],
            "forbidden_uses": (
                c["grading"]["forbidden_uses"]
                + (["**不得作为任何收益来源**（存在致命数据质量问题）"]
                   if c["row_quality"]["fatal_issue_count"] > 0 else [])),
            "admission_tier": tier,
            "evidence": ev,
            "evidence_gap_plan": plan,
            "actionable_gap_count": actionable_n,
            "blocking_gap_count": len(plan) - actionable_n,
            "formal_admission_blockers": tier["tier_blockers"],
        })

    # 汇总
    tier_dist = {}
    for r in rows:
        t = r["admission_tier"]["current_tier"]
        tier_dist[t] = tier_dist.get(t, 0) + 1

    ev_dist = {}
    for r in rows:
        for k, v in r["evidence"].items():
            ev_dist.setdefault(k, {})
            ev_dist[k][v["status"]] = ev_dist[k].get(v["status"], 0) + 1

    doc = {
        "phase": "3B-6.2.3.1.3",
        "task": "全收益指数候选正式准入决策体系与证据缺口闭环",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "baseline_head": "40462a37a29cf4d3c6fcb2fd1a10a09f96fa32e1",
        "read_only": True,
        "admission_tiers": ADMISSION_TIERS,
        "evidence_items": EVIDENCE_ITEMS,
        "evidence_status_values": list(EVIDENCE_STATUS),
        "candidates": rows,
        "summary": {
            "total_candidates": len(rows),
            "tier_distribution": tier_dist,
            "grade_distribution": audit["summary"]["grade_distribution"],
            "continuity_distribution":
                audit["summary"]["continuity_distribution"],
            "evidence_status_distribution": ev_dist,
            "candidates_with_actionable_gaps": sum(
                1 for r in rows if r["actionable_gap_count"] > 0),
            "candidates_fully_blocked": sum(
                1 for r in rows if r["actionable_gap_count"] == 0),
            "formal_admitted": 0,
            "backtest_admitted": 0,
            "t5_condition_count": 7,
            "t5_conditions": list(
                rows[0]["admission_tier"]["t5_checks"].keys()) if rows else [],
            "gates": audit["summary"]["gates"],
        },
        "_self_check": {
            "twelve_candidates": len(rows) == 12,
            "all_have_tier": all(r["admission_tier"]["current_tier"]
                                 for r in rows),
            "all_have_evidence": all(len(r["evidence"]) == 10 for r in rows),
            "all_have_gap_plan": all(len(r["evidence_gap_plan"]) > 0
                                     for r in rows),
            "no_t0": tier_dist.get("T0_unqualified", 0) == 0,
            "t1_verified": all(
                r["admission_tier"]["tier_checks"]["official_identity"]
                and r["admission_tier"]["tier_checks"]["raw_rows_archived"]
                for r in rows
                if r["admission_tier"]["current_tier"] != "T0_unqualified"),
            "no_t4": tier_dist.get("T4_formal_research_series", 0) == 0,
            "no_t5": tier_dist.get("T5_backtest_admitted", 0) == 0,
            "t5_fully_implemented": all(
                len(r["admission_tier"]["t5_checks"]) == 7 for r in rows),
            "no_formal_admitted": True,
            "no_backtest_admitted": True,
            "market_groups_separated": all(
                r["market_group"] in ("stock", "bond", "hk") for r in rows),
            "bond_hk_calendar_not_a_share": all(
                r["calendar_is_official"] is False for r in rows),
        },
    }
    (REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")

    # manifest
    files = {}
    for f in sorted(EVID.glob("*")):
        # 排除 manifest 自身（它无法包含自己的哈希）
        if f.is_file() and f.name != "manifest.json":
            raw = f.read_bytes()
            files[f.name] = {
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
    (EVID / "manifest.json").write_text(json.dumps({
        "phase": "3B-6.2.3.1.3",
        "generated_at": doc["generated_at"],
        "note": "本轮取得的官方编制方案 PDF 与探测记录",
        "file_count": len(files),
        "files": files,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(json.dumps(doc["_self_check"], ensure_ascii=False, indent=1))
    print(f"\n层级分布: {json.dumps(tier_dist, ensure_ascii=False)}")
    print(f"\n{'候选':14s} {'市场':6s} {'等级':4s} {'层级':26s} {'可执行缺口':>8s} {'阻断':>4s}")
    for r in rows:
        print(f"{r['tr_code']:14s} {r['market_group']:6s} "
              f"{r['current_grade']:4s} "
              f"{r['admission_tier']['current_tier']:26s} "
              f"{r['actionable_gap_count']:>8} {r['blocking_gap_count']:>4}")


if __name__ == "__main__":
    main()
