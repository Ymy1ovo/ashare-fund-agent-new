"""阶段3B-6.2.3.4.4.0.3 G001 证据正式入账与覆盖矩阵更新。

只入账已验收事实，不重新采集，不改数据库与历史原始文件。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
SRC = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"

INPUT_HEAD = "d6471aaf0bd0f81362f1eedd7be3c94d6013202e"
PHASE = "3B-6.2.3.4.4.0.3"

NEW_FORMULA = "中证800指数收益率*90%+中证综合债指数收益率*10%"
OLD_FORMULA = "中证500指数收益率*90%+中证综合债券指数收益率*10%"

# 五份已验收官方文件（只读引用，不修改）
SOURCE_DOCS = [
    {"file": "001938_contract_20261130.pdf",
     "doc_kind": "current_contract", "publish_date": "2026-11-30",
     "use": "现行完整公式 p51；指数代码与发布机构 p52"},
    {"file": "001938_contract_20261030.pdf",
     "doc_kind": "contract_revision", "publish_date": "2026-10-30",
     "use": "同一新公式的另一披露版本；11-30 前法律适用状态 unknown"},
    {"file": "001938_prospectus_20261130.pdf",
     "doc_kind": "current_prospectus", "publish_date": "2026-11-30",
     "use": "p54 公式与合同一致"},
    {"file": "001938_annual_report_2025.pdf",
     "doc_kind": "annual_report", "publish_date": "2026-03-31",
     "use": "旧公式 p8 原文"},
    {"file": "001938_interim_report_2026.pdf",
     "doc_kind": "interim_report", "publish_date": "2026-08-29",
     "use": "旧公式 p7 原文"},
]


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_verified_manifest():
    """读取已验收 manifest，核对 SHA 未变。"""
    man = json.loads((SRC / "file_manifest.json").read_text(encoding="utf-8"))
    by = {d["key"]: d for d in man["documents"]}
    out = []
    for s in SOURCE_DOCS:
        key = s["file"].replace("001938_", "").replace(".pdf", "")
        rec = by.get(key)
        assert rec is not None, key
        p = ROOT / rec["raw_file"]
        got = _sha(p)
        assert got == rec["sha256"], (key, "SHA 与已验收 manifest 不一致")
        out.append({**s, "sha256": got, "file_size": rec["file_size"],
                    "url": rec["url"]})
    return out


def resolution_evidence(docs):
    return {
        "phase": PHASE,
        "resolved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "source_channel": "中欧基金管理人官网 www.zofund.com",
        "evidence_level": "L1",
        "current_formula": {
            "formula": NEW_FORMULA,
            "file": "001938_contract_20261130.pdf",
            "page": 51,
            "sha256": next(d["sha256"] for d in docs
                           if d["file"] == "001938_contract_20261130.pdf"),
        },
        "index_identity": {
            "components": [
                {"name": "中证800指数", "weight": "90%",
                 "index_code": "000906",
                 "publisher": "中证指数有限公司",
                 "return_type": "unknown"},
                {"name": "中证综合债指数", "weight": "10%",
                 "index_code": "H11009",
                 "publisher": "中证指数有限公司",
                 "return_type": "unknown"},
            ],
            "file": "001938_contract_20261130.pdf", "page": 52,
        },
        "previous_formula": {
            "formula": OLD_FORMULA,
            "sources": [
                {"file": "001938_annual_report_2025.pdf", "page": 8},
                {"file": "001938_interim_report_2026.pdf", "page": 7},
            ],
        },
        "prospectus_consistency": {
            "file": "001938_prospectus_20261130.pdf", "page": 54,
            "consistent_with_contract": True,
        },
        "effective_date": {
            "value": "2026-11-30",
            "basis": "基准变更公告原文「自2026年11月30日起生效」",
        },
        "documents": [
            {"file": d["file"], "doc_kind": d["doc_kind"],
             "publish_date": d["publish_date"], "sha256": d["sha256"],
             "file_size": d["file_size"], "url": d["url"], "use": d["use"]}
            for d in docs
        ],
        "documents_count": len(docs),
    }


# G001 更新后的字段
def build_g001_patch(docs):
    return {
        "status": "resolved",
        "resolved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "resolution_phase": PHASE,
        "resolution_evidence": resolution_evidence(docs),

        # 可解决性：官方完整文件已实际取得
        "officially_solvable": True,
        "solvable_basis_type": "official_formula_obtained",
        "solvable_basis":
            "已从中欧基金官网 L1 取得现行完整基金合同（2026-11-30 修订，p51-p52）"
            "与现行招募说明书（2026年11月，p54），"
            "**完整基准公式已取得并逐字核验**："
            "中证800指数收益率×90% + 中证综合债指数收益率×10%；"
            "两个指数的代码（000906 / H11009）与发布机构（中证指数有限公司）"
            "亦取自合同 p52 原文。"
            "变更前公式由 2025 年年度报告 p8 与 2026 年中期报告 p7 原文支持："
            "中证500指数收益率×90% + 中证综合债券指数收益率×10%。",

        # 人工路径：程序下载，无人工逐级点击
        "manual_path_verified": False,
        "manual_path_note":
            "本轮为程序直接请求下载，无人工浏览器逐级点击记录，"
            "故 manual_path_verified 保持 false。",

        # 目标证据已取得 -> 可人工复核；但未人工复核完成
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "review_scope_note":
            "目标官方原始文件（现行合同、招募说明书、两份定期报告）均已取得，"
            "可人工逐页复核（manual_review_path_available=true）；"
            "但**尚未完成人工逐页复核**（manual_review_completed=false）。"
            "程序提取与测试通过不等于人工复核完成。",

        # 仅保留本缺口范围内确实尚未闭合的事项
        "missing_evidence": [
            "指数收益口径（价格/全收益/净收益）：合同与招募书原文均未说明",
            "现金利率基准：本公式不含现金项，原文无现金基准",
            "旧基准公式的结束日期：官方文件未明确，保持 null",
            "2026-10-30 合同在 2026-11-30 之前的法律适用状态：unknown",
            "历史完整合同版本：未取得变更前的完整历史合同（仅定期报告原文支持旧公式）",
        ],
        "resolved_scope":
            "已解决：现行与历史的完整基准公式内容及其指数代码、权重、发布机构。",
        "unresolved_scope":
            "未闭合：指数收益口径、现金项语义、旧公式结束日期、"
            "10-30 合同法律适用边界、历史完整合同版本。",
    }


def apply_g001(gaps, docs):
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    if "previous_fields_4403" not in g1:
        g1["previous_fields_4403"] = {
            k: g1.get(k) for k in
            ("officially_solvable", "solvable_basis_type",
             "manual_path_verified", "manual_review_path_available",
             "manual_review_completed", "missing_evidence", "status")
        }
    g1.update(build_g001_patch(docs))
    # 历史优先级保留：priority 字段不动
    assert g1["priority"] == "P0"
    return g1


# ---------------------------------------------------------------- 统计
def recompute_gap_summary(gaps):
    """全部缺口 / 已解决 / 活动缺口 三分统计，全部动态计算。"""
    total = len(gaps)
    resolved = [g for g in gaps if g.get("status") == "resolved"]
    active = [g for g in gaps if g.get("status") != "resolved"]

    def dist(lst):
        d = {}
        for g in lst:
            d[g["priority"]] = d.get(g["priority"], 0) + 1
        return {k: d.get(k, 0) for k in ("P0", "P1", "P2", "P3")}

    def basis_dist(lst):
        d = {}
        for g in lst:
            t = g.get("solvable_basis_type")
            d[t] = d.get(t, 0) + 1
        return d

    return {
        "total_gaps": total,
        "resolved_gaps": len(resolved),
        "active_gaps": len(active),
        "resolved_gap_ids": sorted(g["gap_id"] for g in resolved),
        "active_gap_ids": sorted(g["gap_id"] for g in active),
        "priority_distribution": dist(gaps),
        "resolved_priority_distribution": dist(resolved),
        "active_priority_distribution": dist(active),
        "active_p0_count": dist(active).get("P0", 0),
        "active_p1_count": dist(active).get("P1", 0),
        "active_p2_count": dist(active).get("P2", 0),
        "active_p3_count": dist(active).get("P3", 0),
        "solvable_true": sum(1 for g in gaps if g["officially_solvable"]),
        "solvable_false": sum(1 for g in gaps
                              if not g["officially_solvable"]),
        "manual_path_verified_true": sum(
            1 for g in gaps if g.get("manual_path_verified")),
        "manual_review_path_available_true": sum(
            1 for g in gaps if g.get("manual_review_path_available")),
        "manual_review_completed_true": sum(
            1 for g in gaps if g.get("manual_review_completed")),
        "basis_type_distribution": basis_dist(gaps),
        "active_basis_type_distribution": basis_dist(active),
        "consistency_note":
            "total_gaps 为全部历史登记缺口；resolved_gaps 为已解决；"
            "active_gaps 为当前未解决。"
            "active_priority_distribution 只在活动缺口内统计。"
            "所有数字均由 gaps 明细动态计算，未硬编码。",
    }


# ---------------------------------------------------------------- 矩阵
def build_001938_row(old, docs):
    """按已验收事实更新 001938 一行。文件数与版本数严格分开。"""
    row = dict(old)
    prev = {k: old.get(k) for k in (
        "official_documents_count", "current_contract_available",
        "current_prospectus_available", "benchmark_formula_complete",
        "component_weights_complete", "benchmark_index_identity_known",
        "benchmark_return_type_known", "cash_component_semantics_known",
        "historical_versions_count", "canonical_version_count",
        "historical_end_date_known", "evidence_status",
        "unresolved_items", "source_file_ids", "source_file_count",
        "document_kinds", "element_change_only")}

    # 原有 2 份（公告类）+ 新增 5 份已验收文件 = 7 份独立文件
    old_ids = list(old.get("source_file_ids") or [])
    new_ids = [d["file"] for d in docs]
    all_ids = old_ids + [x for x in new_ids if x not in old_ids]

    row["official_documents_count"] = len(all_ids)
    row["source_file_ids"] = all_ids
    row["source_file_count"] = len(all_ids)

    # document_kinds 必须按全部 7 份文件的真实类型重算，不能对旧计数再累加
    kinds = {}
    # 旧 2 份：基准变更公告 + T类份额修订公告
    kinds["benchmark_change_notice"] = kinds.get("benchmark_change_notice", 0) + 1
    kinds["general_amendment_notice"] = kinds.get("general_amendment_notice", 0) + 1
    # 5 份已验收文件按各自 doc_kind 计入
    for d in docs:
        kinds[d["doc_kind"]] = kinds.get(d["doc_kind"], 0) + 1
    assert sum(kinds.values()) == len(all_ids), (sum(kinds.values()), len(all_ids))
    row["document_kinds"] = kinds

    # 现行文件已取得
    row["current_contract_available"] = True
    row["current_prospectus_available"] = True
    # 变更前的完整历史合同未取得（定期报告不等同于历史合同）
    row["historical_prospectus_available"] = False

    # 公式与权重完整
    row["benchmark_clause_available"] = True
    row["benchmark_formula_complete"] = True
    row["component_weights_complete"] = True

    # 指数身份已知（含代码），但收益口径未知
    row["benchmark_index_identity_known"] = True
    row["benchmark_return_type_known"] = False
    # 现金项：本公式不含现金基准
    row["cash_component_semantics_known"] = False

    row["official_change_notice_available"] = True
    # 未取得完整历史合同版本，故历史版本数为 0
    row["historical_versions_count"] = 0
    # 未执行规范化入库，canonical 版本数不增加
    row["canonical_version_count"] = 0

    row["effective_date_known"] = True
    row["historical_end_date_known"] = False
    row["clause_page_verified"] = True

    row["evidence_level"] = "L1"
    row["evidence_status"] = "complete_official_formula"
    row["element_change_only"] = False

    row["unresolved_items"] = [
        "指数收益口径（价格/全收益/净收益）未知",
        "现金项语义未知（本公式不含现金基准）",
        "旧基准公式结束日期未知（null）",
        "2026-10-30 合同在 2026-11-30 前的法律适用状态 unknown",
        "未取得变更前的完整历史基金合同（仅定期报告原文支持旧公式）",
    ]
    row["clause_record_count"] = 1

    row["ledger_updated_phase"] = PHASE
    row["ledger_updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    row["previous_fields_4403"] = prev
    return row


def recompute_matrix_summary(funds):
    """15 只基金全部统计动态重算。"""
    def status_dist():
        d = {}
        for f in funds:
            s = f.get("evidence_status")
            d[s] = d.get(s, 0) + 1
        return d

    dist = status_dist()
    return {
        "statistic_objects": {
            "official_documents_count": "可归档官方文件数（含历史版本）",
            "canonical_version_count": "按语义签名归并的基准版本数",
            "official_documents_count_is_not_version_count":
                "文件数不等于版本数，禁止混用",
            "gap_count": "登记的证据缺口条目数（同一基金可有多项）",
        },
        "total_funds": len(funds),
        "funds_with_official_documents": sum(
            1 for f in funds if f["official_documents_count"] > 0),
        "funds_without_official_documents": sum(
            1 for f in funds if f["official_documents_count"] == 0),
        "funds_complete_official_formula": dist.get(
            "complete_official_formula", 0),
        "funds_partial_official_formula": dist.get(
            "partial_official_formula", 0),
        "funds_official_doc_no_clause": dist.get(
            "official_doc_no_clause", 0),
        "funds_manual_review_required": dist.get(
            "manual_review_required", 0),
        "funds_third_party_only": dist.get("third_party_only", 0),
        "funds_no_official_evidence": dist.get("no_official_evidence", 0),
        "evidence_status_distribution": dist,
        "total_official_documents": sum(
            f["official_documents_count"] for f in funds),
        "total_canonical_versions": sum(
            f["canonical_version_count"] for f in funds),
        "funds_with_effective_date": sum(
            1 for f in funds if f.get("effective_date_known")),
        "funds_with_historical_end_date": sum(
            1 for f in funds if f.get("historical_end_date_known")),
        "funds_with_index_code_known": sum(
            1 for f in funds if f.get("benchmark_index_identity_known")),
        "funds_with_return_type_known": sum(
            1 for f in funds if f.get("benchmark_return_type_known")),
        "funds_with_change_notice": sum(
            1 for f in funds if f.get("official_change_notice_available")),
        "funds_requiring_manual_image_review": sum(
            1 for f in funds if f.get("image_manual_review_required")),
        "files_requiring_manual_image_review": sum(
            f.get("image_manual_review_count", 0) for f in funds),
        "files_manual_image_review_pending": sum(
            f.get("image_manual_review_pending", 0) for f in funds),
        "total_unresolved_items": sum(
            len(f.get("unresolved_items") or []) for f in funds),
        "consistency_note":
            "所有统计由 matrix / gaps 明细动态计算，文件数与版本数严格分开",
    }


def merge_gap_stats(matrix, gap_summary):
    """把缺口统计并入矩阵 summary（保留单一事实源）。"""
    s = dict(matrix["summary"])
    s["gap_count"] = gap_summary["total_gaps"]
    s["resolved_gap_count"] = gap_summary["resolved_gaps"]
    s["active_gap_count"] = gap_summary["active_gaps"]
    s["gap_priority_distribution"] = gap_summary["priority_distribution"]
    s["active_gap_priority_distribution"] = \
        gap_summary["active_priority_distribution"]
    s["p0_count"] = gap_summary["priority_distribution"].get("P0", 0)
    s["p1_count"] = gap_summary["priority_distribution"].get("P1", 0)
    s["p2_count"] = gap_summary["priority_distribution"].get("P2", 0)
    s["p3_count"] = gap_summary["priority_distribution"].get("P3", 0)
    s["active_p0_count"] = gap_summary["active_p0_count"]
    s["active_p1_count"] = gap_summary["active_p1_count"]
    s["active_p2_count"] = gap_summary["active_p2_count"]
    s["active_p3_count"] = gap_summary["active_p3_count"]
    return s


def main():
    docs = load_verified_manifest()
    print("已核验 5 份文件 SHA 与已验收 manifest 一致")

    # ---- 缺口登记册 ----
    gp_path = EVID / "evidence_gap_register.json"
    gp = json.loads(gp_path.read_text(encoding="utf-8"))
    gaps = gp["gaps"]
    assert len(gaps) == 14, "原有 14 条缺口必须全部保留"
    g1 = apply_g001(gaps, docs)
    print("G001:", g1["status"], "| priority:", g1["priority"])

    gp["phase"] = PHASE
    gp["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    gp["input_head"] = INPUT_HEAD
    gp["ledger_note"] = (
        "阶段3B-6.2.3.4.4.0.3：G001（001938 完整基准公式）依据已验收的"
        "5 份中欧官网 L1 文件正式入账为 resolved。"
        "G001 历史优先级 P0 保留不删。"
        "统计区分 total_gaps / resolved_gaps / active_gaps，"
        "active_priority_distribution 仅统计未解决缺口。")
    gp["summary"] = recompute_gap_summary(gaps)
    gp["gap_count"] = len(gaps)
    gp_path.write_text(json.dumps(gp, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    s = gp["summary"]
    print("gaps total=%d resolved=%d active=%d | active P0=%d"
          % (s["total_gaps"], s["resolved_gaps"], s["active_gaps"],
             s["active_p0_count"]))

    # ---- 覆盖矩阵 ----
    mx_path = EVID / "fund_coverage_matrix.json"
    mx = json.loads(mx_path.read_text(encoding="utf-8"))
    funds = mx["funds"]
    assert len(funds) == 15
    idx = [i for i, f in enumerate(funds) if f["fund_code"] == "001938"][0]
    funds[idx] = build_001938_row(funds[idx], docs)
    mx["phase"] = PHASE
    mx["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    mx["input_head"] = INPUT_HEAD
    # 先按 15 只明细动态重算全部矩阵统计，再合并缺口统计
    fresh = recompute_matrix_summary(funds)
    mx["summary"] = merge_gap_stats({"summary": fresh}, s)
    mx_path.write_text(json.dumps(mx, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    print("001938 docs=%d canon=%d status=%s"
          % (funds[idx]["official_documents_count"],
             funds[idx]["canonical_version_count"],
             funds[idx]["evidence_status"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def write_gap_md(gp):
    gaps = gp["gaps"]
    s = gp["summary"]
    L = []
    A = L.append
    A("# 阶段%s 证据缺口登记册\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版依据已验收的 5 份中欧官网 L1 官方文件，")
    A("> 将 **G001（001938 完整基准公式）** 正式入账为 **resolved**。")
    A("> G001 历史优先级 P0 保留不删；统计区分全部缺口与当前未解决缺口。\n")
    A("---\n")
    A("## 1. 缺口统计（全部 / 已解决 / 当前未解决）\n")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    A("| 全部历史登记缺口 `total_gaps` | **%d** |" % s["total_gaps"])
    A("| 已解决 `resolved_gaps` | **%d**（%s） |"
      % (s["resolved_gaps"], "、".join(s["resolved_gap_ids"])))
    A("| 当前未解决 `active_gaps` | **%d** |" % s["active_gaps"])
    A("")
    A("**优先级分布**\n")
    A("| 优先级 | 全部缺口 | 已解决 | **当前未解决** |")
    A("| --- | ---: | ---: | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| %s | %d | %d | **%d** |"
          % (k, s["priority_distribution"].get(k, 0),
             s["resolved_priority_distribution"].get(k, 0),
             s["active_priority_distribution"].get(k, 0)))
    A("")
    A("> **当前未解决 P0 数量 = %d**（G001 已解决后归零）\n"
      % s["active_p0_count"])
    A("---\n")
    A("## 1b. 统计字段定义\n")
    A("| 字段 | 定义 |")
    A("| --- | --- |")
    for k, v in (gp.get("summary_field_definitions") or {}).items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 1c. 依据类型定义\n")
    A("| 枚举值 | 定义 | 使用条数 |")
    A("| --- | --- | ---: |")
    used = {}
    for g in gaps:
        t = g.get("solvable_basis_type")
        used[t] = used.get(t, 0) + 1
    for k, v in (gp.get("solvable_basis_types") or {}).items():
        A("| `%s` | %s | %d |" % (k, v, used.get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 状态总览\n")
    A("| ID | 基金 | 历史优先级 | 状态 | 可解决 | 获取路径已验证 | 目标证据可复核 | 复核已完成 |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s | %s | %s | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             g.get("status") or "unresolved",
             "是" if g["officially_solvable"] else "否",
             "是" if g.get("manual_path_verified") else "否",
             "是" if g.get("manual_review_path_available") else "否",
             "是" if g.get("manual_review_completed") else "否"))
    A("")
    A("---\n")
    A("## 3. G001 已解决记录\n")
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    re_ = g1["resolution_evidence"]
    A("- **状态**：`%s`" % g1["status"])
    A("- **解决阶段**：`%s`" % g1["resolution_phase"])
    A("- **解决时间**：%s" % g1["resolved_at"])
    A("- **历史优先级（保留）**：**%s**" % g1["priority"])
    A("- **证据来源**：%s，证据等级 **%s**"
      % (re_["source_channel"], re_["evidence_level"]))
    A("")
    A("**现行完整公式**（`001938_contract_20261130.pdf` p51）：\n")
    A("> %s\n" % re_["current_formula"]["formula"])
    A("**指数身份**（同文件 p52）：\n")
    A("| 组成 | 权重 | 指数代码 | 发布机构 | 收益口径 |")
    A("| --- | --- | --- | --- | --- |")
    for c in re_["index_identity"]["components"]:
        A("| %s | **%s** | `%s` | %s | **%s** |"
          % (c["name"], c["weight"], c["index_code"],
             c["publisher"], c["return_type"]))
    A("")
    A("**历史完整公式**（2025年年度报告 p8 / 2026年中期报告 p7）：\n")
    A("> %s\n" % re_["previous_formula"]["formula"])
    A("**关联官方文件（%d 份）**\n" % re_["documents_count"])
    A("| 文件 | 类型 | 发布日期 | SHA256（前16） |")
    A("| --- | --- | --- | --- |")
    for d in re_["documents"]:
        A("| `%s` | %s | %s | `%s` |"
          % (d["file"], d["doc_kind"], d["publish_date"],
             d["sha256"][:16]))
    A("")
    A("**已解决范围**：%s\n" % g1["resolved_scope"])
    A("**未闭合范围**：%s\n" % g1["unresolved_scope"])
    A("**仍缺失的证据**：\n")
    for m in g1["missing_evidence"]:
        A("- %s" % m)
    A("")
    A("---\n")
    A("## 4. 逐项完整字段\n")
    for g in gaps:
        A("### %s %s（%s，%s，%s）\n"
          % (g["gap_id"], g["title"], g["fund_code"] or "全批",
             g["priority"], g.get("status") or "unresolved"))
        A("- **现状**：%s" % g["detail"])
        A("- **对复现的影响**：%s" % g["impact_on_reproduction"])
        A("- **能否官方解决**：**%s**"
          % ("是" if g["officially_solvable"] else "否"))
        A("- **依据类型**：`%s`" % g.get("solvable_basis_type"))
        if g.get("solvable_basis"):
            A("- **可解决性依据**：%s" % g["solvable_basis"])
        A("- **获取路径已验证**：%s"
          % ("是" if g.get("manual_path_verified") else "否"))
        A("- **目标证据可复核**：%s"
          % ("是" if g.get("manual_review_path_available") else "否"))
        A("- **复核已完成**：%s"
          % ("是" if g.get("manual_review_completed") else "否"))
        if g.get("target_file_type"):
            A("- **目标文件类型**：%s" % g["target_file_type"])
        if g.get("source_channel_actual"):
            A("- **实际来源渠道**：%s" % g["source_channel_actual"])
        if g.get("path_evidence"):
            A("- **路径验证证据**：%s" % g["path_evidence"])
        if g.get("missing_evidence"):
            A("- **缺失证据**：%s" % "；".join(g["missing_evidence"]))
        if g.get("demoted_reason"):
            A("- **改判原因**：%s" % g["demoted_reason"])
        A("- **获取成本**：%s" % g.get("estimated_cost", "—"))
        A("- **偏差风险**：%s" % g.get("bias_risk", "—"))
        if g.get("review_scope_note"):
            A("- **复核范围说明**：%s" % g["review_scope_note"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_matrix_md(mx):
    funds = mx["funds"]
    s = mx["summary"]
    L = []
    A = L.append
    A("# 阶段%s 基金证据覆盖矩阵\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版将 **001938** 更新为完整官方公式；新增 5 份已验收官方文件。")
    A("> 文件数与版本数严格分开；未执行规范化入库，canonical 版本数不变。\n")
    A("---\n")
    A("## 1. 全局统计（由 15 只基金明细动态重算）\n")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    for k, label in (
        ("total_funds", "基金总数"),
        ("funds_with_official_documents", "有官方文件的基金数"),
        ("funds_without_official_documents", "无官方文件的基金数"),
        ("funds_complete_official_formula", "完整官方公式基金数"),
        ("funds_partial_official_formula", "部分公式基金数"),
        ("funds_no_official_evidence", "无官方证据基金数"),
        ("total_official_documents", "官方文件总数"),
        ("total_canonical_versions", "规范化版本总数"),
        ("funds_with_index_code_known", "指数代码已知基金数"),
        ("funds_with_return_type_known", "收益口径已知基金数"),
        ("funds_with_effective_date", "生效日期已知基金数"),
        ("funds_with_historical_end_date", "历史结束日期已知基金数"),
        ("active_gap_count", "当前未解决缺口数"),
        ("resolved_gap_count", "已解决缺口数"),
        ("active_p0_count", "当前未解决 P0 数"),
        ("total_unresolved_items", "未解决事项总数"),
    ):
        A("| %s | **%s** |" % (label, s.get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 15 只基金状态\n")
    A("| 基金 | 名称 | 文件数 | 规范化版本 | 公式完整 | 状态 |")
    A("| --- | --- | ---: | ---: | --- | --- |")
    for f in funds:
        A("| `%s` | %s | %d | %d | %s | %s |"
          % (f["fund_code"], f["fund_name"][:16],
             f["official_documents_count"], f["canonical_version_count"],
             "是" if f.get("benchmark_formula_complete") else "否",
             f.get("evidence_status")))
    A("")
    A("---\n")
    A("## 3. 001938 详细状态（本轮更新）\n")
    f = [x for x in funds if x["fund_code"] == "001938"][0]
    A("| 字段 | 值 |")
    A("| --- | --- |")
    for k in ("official_documents_count", "source_file_count",
              "current_contract_available", "current_prospectus_available",
              "historical_prospectus_available", "benchmark_formula_complete",
              "component_weights_complete", "benchmark_index_identity_known",
              "benchmark_return_type_known", "cash_component_semantics_known",
              "official_change_notice_available", "historical_versions_count",
              "canonical_version_count", "effective_date_known",
              "historical_end_date_known", "evidence_level",
              "evidence_status", "element_change_only"):
        v = f.get(k)
        vs = ("**是**" if v is True else "**否**" if v is False
              else str(v))
        A("| `%s` | %s |" % (k, vs))
    A("")
    A("**来源文件（%d 份）**\n" % len(f["source_file_ids"]))
    A("| 文件 |")
    A("| --- |")
    for x in f["source_file_ids"]:
        A("| `%s` |" % x)
    A("")
    A("**文档类型分布**：`%s`\n"
      % json.dumps(f["document_kinds"], ensure_ascii=False))
    A("**未解决事项**：\n")
    for u in f["unresolved_items"]:
        A("- %s" % u)
    A("")
    (EVID / "fund_coverage_matrix.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


TOP_ACTIVE = [
    {"rank": 1, "gap_id": "G002", "fund_code": "050002",
     "title": "指数代码与收益口径未知", "priority": "P1",
     "why": "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
            "权重与成分结构已确认；但指数代码与价格/全收益口径仍未知。",
     "action": "查证指数编制机构官方资料，与合同原文证据分层记录。",
     "prohibition": "不得擅自把价格指数或全收益指数认定为合同指定口径。"},
    {"rank": 2, "gap_id": "G004", "fund_code": "161005",
     "title": "历史基准变更生效日期未知", "priority": "P1",
     "why": "已有两个完整基准版本与官方变更公告，但该 34 份文件"
            "全部来自巨潮资讯网（L2 官方披露渠道），"
            "不是富国基金管理人官网 L1；已归档公告未写明生效日期，"
            "生效日期仍为 null。",
     "action": "检查富国基金管理人官网是否另有含生效日期的公告或合同修订文件。",
     "prohibition": "不得使用公告发布日期代替生效日期；"
                    "不得把巨潮资讯网 L2 写成管理人官网 L1。"},
    {"rank": 3, "gap_id": "G003", "fund_code": "519066",
     "title": "旧基准版本结束日期未知", "priority": "P1",
     "why": "旧基准版本的结束日期仍登记为 null，未取得官方明确的终止时点。",
     "action": "在管理人官网或指定披露平台检索旧版本终止的相关公告。",
     "prohibition": "不得把 2026-07-26 或其他日期推断为旧版本结束日期。"},
    {"rank": 4, "gap_id": "G007", "fund_code": None,
     "title": "多基金汇总缺口", "priority": "P2",
     "why": "汇总层面的基准复现缺口，尚未逐只确认全部存在官方解决路径。",
     "action": "按基金逐只确认后，再决定汇总层处理方式。",
     "prohibition": "不得因为部分基金已有公告就认定整体可解决。"},
]


def write_priority_md(gp, mx):
    gaps = gp["gaps"]
    s = gp["summary"]
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    f = [x for x in mx["funds"] if x["fund_code"] == "001938"][0]
    L = []
    A = L.append
    A("# 阶段%s 下一步优先级推荐\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> **G001（001938）已解决，不再是当前活动缺口。**")
    A("> 下一步优先事项从剩余 **%d** 条未解决缺口中重新评估。\n"
      % s["active_gaps"])
    A("---\n")
    A("## 1. 001938 已解决（原 P0）\n")
    A("| 项 | 内容 |")
    A("| --- | --- |")
    A("| 历史优先级 | **P0**（保留，不删除） |")
    A("| 当前状态 | **`resolved`** |")
    A("| 解决阶段 | `%s` |" % g1["resolution_phase"])
    A("| 现行完整公式 | %s |"
      % g1["resolution_evidence"]["current_formula"]["formula"])
    A("| 历史完整公式 | %s |"
      % g1["resolution_evidence"]["previous_formula"]["formula"])
    A("| 关联官方文件 | **%d 份**（中欧官网 L1） |"
      % g1["resolution_evidence"]["documents_count"])
    A("")
    A("**⚠ 仍未闭合的事项（G001 解决不等于 001938 全部闭合）**：\n")
    A("| 项 | 状态 |")
    A("| --- | --- |")
    A("| 指数收益口径 | **unknown** |")
    A("| 现金利率基准 | **null**（本公式不含现金项） |")
    A("| 旧基准公式结束日期 | **null**（不得推断） |")
    A("| 2026-10-30 合同在 11-30 前的法律适用状态 | **unknown** |")
    A("| 变更前完整历史基金合同 | **未取得**（仅定期报告原文支持旧公式） |")
    A("| 人工逐页复核 | **未完成**（`manual_review_completed=false`） |")
    A("")
    A("**因此 001938 的完整基准复现时间线仍未完全闭合。**\n")
    A("---\n")
    A("## 2. 当前未解决缺口优先级分布\n")
    A("| 优先级 | 全部缺口 | 已解决 | **当前未解决** |")
    A("| --- | ---: | ---: | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| %s | %d | %d | **%d** |"
          % (k, s["priority_distribution"].get(k, 0),
             s["resolved_priority_distribution"].get(k, 0),
             s["active_priority_distribution"].get(k, 0)))
    A("")
    A("> **当前未解决 P0 数量 = %d**\n" % s["active_p0_count"])
    A("---\n")
    A("## 3. 下一阶段优先事项（从活动缺口重排）\n")
    A("> 以下顺序只依据现有活动缺口的真实优先级与证据边界，")
    A("> **未为了填满名次而虚构新优先级**。\n")
    for t in TOP_ACTIVE:
        code = t["fund_code"] or "多基金汇总"
        A("### 第%d顺位：%s（%s，%s）\n"
          % (t["rank"], t["title"], code, t["priority"]))
        A("- **缺口 ID**：`%s`" % t["gap_id"])
        A("- **为什么优先**：%s" % t["why"])
        A("- **具体动作**：%s" % t["action"])
        A("- **禁止事项**：%s" % t["prohibition"])
        A("")
    A("---\n")
    A("## 4. 其他基金不受影响\n")
    A("| 缺口 | 基金 | 优先级 | 状态 |")
    A("| --- | --- | --- | --- |")
    for g in gaps:
        if g["gap_id"] == "G001":
            continue
        A("| `%s` | %s | %s | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             g.get("status") or "unresolved"))
    A("")
    A("> **其他基金的缺口不因 001938 解决而自动变化。**\n")
    A("---\n")
    A("## 5. 门禁\n")
    A("`ready_for_backtest` / `ready_for_formal_ranking` / "
      "`benchmark_fully_reproducible` **继续保持 false**。\n")
    A("原因：仍有指数收益口径未知、历史版本时间线未闭合、")
    A("其他基金复合基准权重等未解决问题。\n")
    A("---\n")
    A("## 6. 边界声明\n")
    A("- 本阶段**只做证据入账与统计一致性修复**，未重新采集任何文件。")
    A("- **没有**把程序下载说成人工浏览器路径已验证。")
    A("- **没有**把程序提取与测试通过说成人工逐页复核完成。")
    A("- **没有**把定期报告计作完整历史基金合同版本。")
    A("- **没有**在未执行规范化入库的情况下增加 canonical 版本数。")
    A("- **没有**修改其他 14 只基金的明细。")
    A("- **没有**开放任何门禁。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")
