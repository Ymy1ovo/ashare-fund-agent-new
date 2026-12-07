"""阶段3B-6.2.3.4.4.0.4 G001 历史字段清理与优先级、矩阵一致性修复。

只修字段语义与历史快照，不重新采集，不改数据库。
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
SRC = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"

GIT = r"D:\software\Git\Git\cmd\git.exe"
BASE_HEAD = "d6471aaf0bd0f81362f1eedd7be3c94d6013202e"
INPUT_HEAD = "63f6d21e2afb0055e39f3422f64c70af38d3d11a"
PHASE = "3B-6.2.3.4.4.0.4"

NEW_FORMULA = "中证800指数收益率*90%+中证综合债指数收益率*10%"
OLD_FORMULA = "中证500指数收益率*90%+中证综合债券指数收益率*10%"


def git_show_json(rel_path):
    """读取指定基线 HEAD 的真实文件内容。"""
    r = subprocess.run([GIT, "show", "%s:%s" % (BASE_HEAD, rel_path)],
                       cwd=str(ROOT), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("读取基线失败: %s" % rel_path)
    return json.loads(r.stdout.decode("utf-8"))


# ---------------------------------------------------------------- G001 字段
G001_CURRENT = {
    "detail":
        "本缺口为 001938 变更前后的完整基准公式缺失。"
        "现已从官方渠道取得现行完整基金合同与招募说明书，"
        "变更前公式由 2025 年年度报告与 2026 年中期报告原文支持，"
        "缺口内容已补齐。",

    "official_source_available":
        "中欧基金管理人官网（www.zofund.com）已取得 5 份官方文件："
        "现行基金合同（2026-11-30 修订）、2026-10-30 修订稿、"
        "现行招募说明书（2026年11月）、2025 年年度报告、2026 年中期报告。"
        "加上此前归档的 2 份公告类文件，001938 合计 7 份官方文件。",

    "path_evidence":
        "已取得 5 份本阶段官方文件（契约 p51 公式、p52 指数代码，"
        "招募书 p54 一致，年报 p8 与中报 p7 旧公式），"
        "连同此前归档的基准变更公告与 T 类份额修订公告共 7 份，"
        "来源均为 www.zofund.com，SHA256 已记录。"
        "**现行与历史公式均有原文支持，目标文件已取得。**"
        "获取方式为程序直接下载，无人工浏览器逐级点击记录。",

    "target_file_type":
        "完整基金合同 / 招募说明书（变更前后完整基准公式）——**已取得**",

    "review_scope_note":
        "五份官方原始文件均已取得，可人工逐页复核"
        "（manual_review_path_available=true）；"
        "但**尚未完成人工逐页复核**（manual_review_completed=false）。"
        "程序提取与测试通过不等于人工复核完成。",

    # 现金项：公式已确认不含现金成分
    "cash_component_semantics":
        "本公式不含现金项，现金基准不适用（cash_rate_benchmark=null）",
}

# 旧描述归档到此字段（历史留痕，不删）
G001_PREVIOUS_EVIDENCE = {
    "phase_before": "3B-6.2.3.4.4.0.2",
    "note": "以下为 3B-6.2.3.4.4.0.3 入账前的旧字段值，仅作历史审计留痕，"
            "不代表当前状态。",
    "detail":
        "官方公告仅记载 A股股票部分基准要素由中证500更换为中证800，"
        "未给出变更前后的完整基准公式与全部权重。",
    "official_source_available":
        "中欧基金官网产品页与公告页当前可访问，理论上存在完整基金合同与"
        "招募说明书；但需要人工逐个进入法律文件页并下载，"
        "本环境未取得自动化下载接口。",
    "path_evidence":
        "已取得 2 份文件，来源 URL 均为 "
        "https://www.zofund.com/fundDetail/001938/index.html，SHA256 已记录。"
        "**但两份都不是目标文件类型**：一份是基准变更公告，"
        "另一份经核为增加 T 类基金份额的修订公告。",
    "target_file_type":
        "完整基金合同 / 招募说明书（变更前后完整基准公式）",
    "demoted_reason":
        "上一轮把「取得 2 份公告」误当作「完整法律文件路径已验证」；"
        "实际未取得目标文件类型，且 `001938_current_contract_01.pdf` "
        "的真实分类是 T 类份额修订公告而非基金合同。",
    "missing_evidence": [
        "完整基金合同的实际获取记录（当时无）",
        "招募说明书的实际获取记录（当时无）",
        "法律文件入口进入并可下载目标文件的验证记录",
    ],
}

# 当前真正未解决的事项（现金项已确认不存在，不再列为待补证据）
G001_MISSING = [
    "指数收益口径（价格/全收益/净收益）：合同与招募书原文均未说明",
    "旧基准公式的结束日期：官方文件未明确，保持 null",
    "2026-10-30 合同在 2026-11-30 之前的法律适用状态：unknown",
    "历史完整合同版本：未取得变更前的完整历史合同（仅定期报告原文支持旧公式）",
    "人工逐页复核：尚未完成",
]


def fix_g001(gaps):
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    # 若已在 4403 保存过旧值，迁移到 previous_evidence_state
    if "previous_evidence_state" not in g1:
        prev = g1.get("previous_fields_4403") or {}
        g1["previous_evidence_state"] = dict(G001_PREVIOUS_EVIDENCE)
    g1.update(G001_CURRENT)
    g1["missing_evidence"] = list(G001_MISSING)
    g1["resolved_scope"] = (
        "已解决：现行与历史的完整基准公式内容、两个指数代码、"
        "各组成权重、发布机构。")
    g1["unresolved_scope"] = (
        "未闭合：指数收益口径 unknown、旧公式结束日期 null、"
        "2026-10-30 合同 11-30 前法律适用状态 unknown、"
        "变更前完整历史基金合同未取得、人工逐页复核未完成。"
        "**现金项已确认不存在，现金基准不适用（null）。**")
    # demoted_reason 属历史留痕，当前字段不再保留
    g1.pop("demoted_reason", None)
    # 字段标识
    g1["fields_cleaned_phase"] = PHASE
    g1["fields_cleaned_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    assert g1["status"] == "resolved"
    assert g1["priority"] == "P0"
    return g1


def fix_g007_priority(gaps):
    """G007 优先级必须与 JSON 一致（当前为 P1），不改原始优先级。"""
    g7 = [g for g in gaps if g["gap_id"] == "G007"][0]
    return g7["priority"]


# ---------------------------------------------------------------- 矩阵快照
def true_baseline_row():
    """从基线 HEAD 真实读取 001938 的更新前快照。"""
    mx = git_show_json(
        "reports/evidence/phase3B6_2_3_4_3_0/fund_coverage_matrix.json")
    f = [x for x in mx["funds"] if x["fund_code"] == "001938"][0]
    keys = ("official_documents_count", "current_contract_available",
            "current_prospectus_available", "historical_prospectus_available",
            "benchmark_formula_complete", "component_weights_complete",
            "benchmark_index_identity_known", "benchmark_return_type_known",
            "cash_component_semantics_known", "historical_versions_count",
            "canonical_version_count", "historical_end_date_known",
            "evidence_status", "source_file_count", "document_kinds",
            "element_change_only", "source_file_ids", "unresolved_items")
    return {k: f.get(k) for k in keys}


def fix_matrix_row(funds, baseline):
    f = [x for x in funds if x["fund_code"] == "001938"][0]
    # 错误快照另存审计字段，不覆盖正确基线
    if f.get("previous_fields_4403") != baseline:
        f["previous_fields_4403_wrong_4403"] = f.get("previous_fields_4403")
        f["previous_fields_4403"] = dict(baseline)
    # 现金项：公式已确认不含现金项 -> 语义known
    f["cash_component_semantics_known"] = True
    f["cash_rate_benchmark"] = None
    f["cash_semantics_note"] = (
        "本公式不含现金项，现金基准不适用（null）；"
        "不是『现金利率未知』。")
    f["unresolved_items"] = [
        "指数收益口径（价格/全收益/净收益）未知",
        "旧基准公式结束日期未知（null）",
        "2026-10-30 合同在 2026-11-30 前的法律适用状态 unknown",
        "未取得变更前的完整历史基金合同（仅定期报告原文支持旧公式）",
    ]
    f["ledger_cleaned_phase"] = PHASE
    return f


def recompute_gap_summary(gaps):
    total = len(gaps)
    resolved = [g for g in gaps if g.get("status") == "resolved"]
    active = [g for g in gaps if g.get("status") != "resolved"]

    def dist(lst):
        d = {}
        for g in lst:
            d[g["priority"]] = d.get(g["priority"], 0) + 1
        return {k: d.get(k, 0) for k in ("P0", "P1", "P2", "P3")}

    def bd(lst):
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
        "basis_type_distribution": bd(gaps),
        "active_basis_type_distribution": bd(active),
        "consistency_note":
            "priority_distribution 为全部历史登记缺口的分布（含已解决的 G001/P0）；"
            "active_priority_distribution 仅统计当前未解决缺口。"
            "所有数字均由 gaps 明细动态计算。",
    }


def recompute_matrix_summary(funds):
    d = {}
    for f in funds:
        s = f.get("evidence_status")
        d[s] = d.get(s, 0) + 1
    return {
        "total_funds": len(funds),
        "funds_with_official_documents": sum(
            1 for f in funds if f["official_documents_count"] > 0),
        "funds_without_official_documents": sum(
            1 for f in funds if f["official_documents_count"] == 0),
        "funds_complete_official_formula": d.get(
            "complete_official_formula", 0),
        "funds_partial_official_formula": d.get(
            "partial_official_formula", 0),
        "funds_official_doc_no_clause": d.get("official_doc_no_clause", 0),
        "funds_manual_review_required": d.get("manual_review_required", 0),
        "funds_third_party_only": d.get("third_party_only", 0),
        "funds_no_official_evidence": d.get("no_official_evidence", 0),
        "evidence_status_distribution": d,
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


def write_gap_md(gp):
    gaps = gp["gaps"]
    s = gp["summary"]
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    L = []
    A = L.append
    A("# 阶段%s 证据缺口登记册\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版清理 G001 残留的旧结论字段，统一 G007 优先级为 P1，")
    A("> 明确现金项语义，并修正矩阵基线快照。\n")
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
    A("| 优先级 | 全部缺口（历史） | 已解决 | **当前未解决** |")
    A("| --- | ---: | ---: | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| %s | %d | %d | **%d** |"
          % (k, s["priority_distribution"].get(k, 0),
             s["resolved_priority_distribution"].get(k, 0),
             s["active_priority_distribution"].get(k, 0)))
    A("")
    A("> **当前未解决 P0 数量 = %d**" % s["active_p0_count"])
    A("> 历史 `priority_distribution` 含已解决的 G001（P0），")
    A("> 报告同时区分两者，不混用。\n")
    A("---\n")
    A("## 1b. 字段语义与判定条件\n")
    A("### officially_solvable 定义\n")
    A("**是否实际可执行**：存在符合官方证据要求的获取路径；")
    A("成本高**不等于**无法解决；第三方转载**不代表**官方取得。\n")
    A("### 判定为 true 的四项必要条件\n")
    A("`manual_path_verified` / `manual_review_path_available` / "
      "`manual_review_completed` 三者共同构成路径与复核的判定条件：\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    A("| `manual_path_verified` | 目标文件的官方获取路径是否经过实际验证 |")
    A("| `manual_review_path_available` | 目标证据是否已取得且可人工复核 |")
    A("| `manual_review_completed` | 人工内容复核是否实际完成 |")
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
    A("## 3. G001 已解决记录（字段已清理）\n")
    A("- **状态**：`%s`" % g1["status"])
    A("- **历史优先级（保留）**：**%s**" % g1["priority"])
    A("- **解决阶段**：`%s`" % g1["resolution_phase"])
    A("")
    A("**现状**：%s\n" % g1["detail"])
    A("**可解决性依据**：%s\n" % g1.get("solvable_basis", ""))
    A("**官方来源**：%s\n" % g1["official_source_available"])
    A("**路径证据**：%s\n" % g1["path_evidence"])
    A("**目标文件类型**：%s\n" % g1["target_file_type"])
    A("**复核进度**：%s\n" % g1["review_scope_note"])
    A("**已解决范围**：%s\n" % g1["resolved_scope"])
    A("**未闭合范围**：%s\n" % g1["unresolved_scope"])
    A("**仍缺失证据**：\n")
    for m in g1["missing_evidence"]:
        A("- %s" % m)
    A("")
    A("### 3b. 历史留痕（不代表当前状态）\n")
    pe = g1["previous_evidence_state"]
    A("> %s\n" % pe["note"])
    A("| 字段 | 旧值 |")
    A("| --- | --- |")
    for k in ("detail", "official_source_available", "path_evidence",
              "target_file_type", "demoted_reason"):
        A("| `%s` | %s |" % (k, str(pe.get(k, ""))[:160]))
    A("")
    A("---\n")
    A("## 3c. G001 公式原文\n")
    A("**现行公式**：%s\n" % NEW_FORMULA)
    A("来源：`001938_contract_20261130.pdf` p51，")
    A("指数代码见 p52（000906 / H11009）。\n")
    A("**历史公式**：%s\n" % OLD_FORMULA)
    A("来源：`001938_annual_report_2025.pdf` p8、")
    A("`001938_interim_report_2026.pdf` p7。\n")
    A("---\n")
    A("## 4. 现金项语义说明\n")
    A("001938 现行公式为 **%s**，**不含现金成分**。\n" % NEW_FORMULA)
    A("| 项 | 值 | 说明 |")
    A("| --- | --- | --- |")
    A("| `cash_component_semantics_known` | **true** | 现金项是否存在已确认（确认为不存在） |")
    A("| `cash_rate_benchmark` | **null** | 现金基准不适用 |")
    A("| 语义 | 现金项不存在 | **不是**「现金利率未知」 |")
    A("")
    A("---\n")
    A("## 5. 依据类型定义\n")
    A("| 枚举值 | 定义 | 使用条数 |")
    A("| --- | --- | ---: |")
    for k, v in (gp.get("solvable_basis_types") or {}).items():
        A("| `%s` | %s | %d |"
          % (k, v, s["basis_type_distribution"].get(k, 0)))
    A("")
    A("---\n")
    A("## 5b. 统计字段定义\n")
    A("| 字段 | 定义 |")
    A("| --- | --- |")
    for k, v in (gp.get("summary_field_definitions") or {}).items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 6. 逐项完整字段\n")
    for g in gaps:
        A("### %s %s（%s，%s，%s）\n"
          % (g["gap_id"], g["title"], g["fund_code"] or "全批",
             g["priority"], g.get("status") or "unresolved"))
        A("- **现状**：%s" % g["detail"])
        A("- **对复现的影响**：%s" % g["impact_on_reproduction"])
        A("- **官方来源情况**：%s" % g["official_source_available"])
        A("- **能否官方解决**：**%s**"
          % ("是" if g["officially_solvable"] else "否"))
        A("- **依据类型**：`%s`" % g.get("solvable_basis_type"))
        if g.get("solvable_basis"):
            A("- **可解决性依据**：%s" % g["solvable_basis"])
        if g.get("review_scope_note"):
            A("- **复核范围说明**：%s" % g["review_scope_note"])
        if g.get("demoted_reason"):
            A("- **改判原因**：%s" % g["demoted_reason"])
        if g.get("target_file_type"):
            A("- **目标文件类型**：%s" % g["target_file_type"])
        if g.get("path_evidence"):
            A("- **路径验证证据**：%s" % g["path_evidence"])
        A("- **获取路径已验证**：%s"
          % ("是" if g.get("manual_path_verified") else "否"))
        A("- **目标证据可复核**：%s"
          % ("是" if g.get("manual_review_path_available") else "否"))
        A("- **复核已完成**：%s"
          % ("是" if g.get("manual_review_completed") else "否"))
        if g.get("missing_evidence"):
            A("- **缺失证据**：%s" % "；".join(g["missing_evidence"]))
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_matrix_md(mx):
    funds = mx["funds"]
    s = mx["summary"]
    f = [x for x in funds if x["fund_code"] == "001938"][0]
    L = []
    A = L.append
    A("# 阶段%s 基金证据覆盖矩阵\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版修正 001938 的 `previous_fields_4403` 为真实基线快照，")
    A("> 并统一现金项语义。\n")
    A("---\n")
    A("## 1. 全局统计\n")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    for k, label in (
        ("total_funds", "基金总数"),
        ("funds_with_official_documents", "有官方文件基金数"),
        ("funds_complete_official_formula", "完整官方公式基金数"),
        ("funds_partial_official_formula", "部分公式基金数"),
        ("funds_no_official_evidence", "无官方证据基金数"),
        ("total_official_documents", "官方文件总数"),
        ("total_canonical_versions", "规范化版本总数"),
        ("funds_with_index_code_known", "指数代码已知基金数"),
        ("funds_with_return_type_known", "收益口径已知基金数"),
        ("active_gap_count", "当前未解决缺口数"),
        ("resolved_gap_count", "已解决缺口数"),
        ("active_p0_count", "当前未解决 P0 数"),
        ("total_unresolved_items", "未解决事项总数"),
    ):
        A("| %s | **%s** |" % (label, s.get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 001938 更新前后对比（逐字段）\n")
    prev = f["previous_fields_4403"]
    A("| 字段 | 基线（%s） | 当前 |" % BASE_HEAD[:8])
    A("| --- | --- | --- |")
    for k in prev:
        pv = prev.get(k)
        cv = f.get(k)
        def fmt(v):
            if isinstance(v, (list, dict)):
                return str(v)[:60]
            if v is None:
                return "**null**"
            if isinstance(v, bool):
                return "**%s**" % ("true" if v else "false")
            return str(v)
        A("| `%s` | %s | %s |" % (k, fmt(pv), fmt(cv)))
    A("")
    A("---\n")
    A("## 3. 现金项语义\n")
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| `cash_component_semantics_known` | **true**（已确认不含现金项） |")
    A("| `cash_rate_benchmark` | **null**（不适用） |")
    A("")
    A("**说明**：%s\n" % f.get("cash_semantics_note", ""))
    A("---\n")
    A("## 3b. 001938 来源文件清单（%d 份）\n" % len(f["source_file_ids"]))
    A("| 文件 |")
    A("| --- |")
    for x in f["source_file_ids"]:
        A("| `%s` |" % x)
    A("")
    A("---\n")
    A("## 4. 15 只基金状态\n")
    A("| 基金 | 名称 | 文件数 | 规范化版本 | 公式完整 | 状态 |")
    A("| --- | --- | ---: | ---: | --- | --- |")
    for x in funds:
        A("| `%s` | %s | %d | %d | %s | %s |"
          % (x["fund_code"], x["fund_name"][:16],
             x["official_documents_count"], x["canonical_version_count"],
             "是" if x.get("benchmark_formula_complete") else "否",
             x.get("evidence_status")))
    A("")
    (EVID / "fund_coverage_matrix.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_priority_md(gp, mx):
    gaps = gp["gaps"]
    s = gp["summary"]
    g1 = [g for g in gaps if g["gap_id"] == "G001"][0]
    # 顺位直接从 JSON 读优先级，不硬编码
    by_id = {g["gap_id"]: g for g in gaps}
    order = ["G002", "G004", "G003", "G007"]
    TITLES = {
        "G002": ("050002", "指数代码与收益口径未知",
                 "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
                 "权重与成分结构已确认；但指数代码与价格/全收益口径仍未知。",
                 "查证指数编制机构官方资料，与合同原文证据分层记录。",
                 "不得擅自把价格指数或全收益指数认定为合同指定口径。"),
        "G004": ("161005", "历史基准变更生效日期未知",
                 "已有两个完整基准版本与官方变更公告，但 34 份文件全部来自"
                 "巨潮资讯网（L2 官方披露渠道），不是富国基金管理人官网 L1；"
                 "已归档公告未写明生效日期，生效日期仍为 null。",
                 "检查管理人官网是否另有含生效日期的公告或合同修订文件。",
                 "不得用公告发布日期代替生效日期；"
                 "不得把巨潮资讯网 L2 写成管理人官网 L1。"),
        "G003": ("519066", "旧基准版本结束日期未知",
                 "旧基准版本的结束日期仍为 null，未取得官方明确的终止时点。",
                 "在管理人官网或指定披露平台检索旧版本终止的相关公告。",
                 "不得把 2026-07-26 或其他日期推断为旧版本结束日期。"),
        "G007": ("多基金汇总", "多基金汇总缺口",
                 "汇总层面的基准复现缺口，尚未逐只确认全部存在官方解决路径。",
                 "按基金逐只确认后，再决定汇总层处理方式。",
                 "不得因为部分基金已有公告就认定整体可解决。"),
    }
    L = []
    A = L.append
    A("# 阶段%s 下一步优先级推荐\n" % PHASE)
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> **G001（001938）已解决，不再是当前活动缺口。**")
    A("> 下一阶段顺位从剩余 **%d** 条未解决缺口中评估。\n"
      % s["active_gaps"])
    A("> **顺位只表示工作建议顺序，不代表优先级等级变化。**\n")
    A("---\n")
    A("## 1. 当前未解决缺口优先级分布\n")
    A("| 优先级 | 全部缺口（历史） | 已解决 | **当前未解决** |")
    A("| --- | ---: | ---: | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| %s | %d | %d | **%d** |"
          % (k, s["priority_distribution"].get(k, 0),
             s["resolved_priority_distribution"].get(k, 0),
             s["active_priority_distribution"].get(k, 0)))
    A("")
    A("> **当前未解决 P0 = %d**" % s["active_p0_count"])
    A("> 历史分布中的 P0 为已解决的 G001，仅作历史记录。\n")
    A("---\n")
    A("## 2. 下一阶段顺位（优先级取自 JSON）\n")
    A("| 顺位 | 缺口 | 基金 | **优先级** |")
    A("| --- | --- | --- | --- |")
    for i, gid in enumerate(order, 1):
        g = by_id[gid]
        code, _, _, _, _ = TITLES[gid]
        A("| %d | `%s` | %s | **%s** |" % (i, gid, code, g["priority"]))
    A("")
    A("> 四项优先级均为 **P1**，与登记册一致；")
    A("> **顺位不代表 P1 下降到 P2**。\n")
    for i, gid in enumerate(order, 1):
        g = by_id[gid]
        code, title, why, action, forbid = TITLES[gid]
        A("### 第%d顺位：%s（%s，%s）\n" % (i, title, code, g["priority"]))
        A("- **缺口 ID**：`%s`" % gid)
        A("- **为什么优先**：%s" % why)
        A("- **具体动作**：%s" % action)
        A("- **禁止事项**：%s" % forbid)
        A("")
    A("---\n")
    A("## 3. 001938 已解决与未闭合\n")
    A("| 项 | 状态 |")
    A("| --- | --- |")
    A("| 现行完整公式 | **已取得**（合同 p51） |")
    A("| 历史完整公式 | **已取得**（年报 p8 / 中报 p7） |")
    A("| 关联官方文件 | **7 份**（5 份本阶段 + 2 份此前公告） |")
    A("| 指数收益口径 | **unknown** |")
    A("| 现金项 | **已确认不存在**，现金基准 null（不适用） |")
    A("| 旧基准公式结束日期 | **null**（不得推断） |")
    A("| 2026-10-30 合同 11-30 前法律适用状态 | **unknown** |")
    A("| 变更前完整历史基金合同 | **未取得** |")
    A("| 人工逐页复核 | **未完成** |")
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
    A("---\n")
    A("## 5. 门禁\n")
    A("`ready_for_backtest` / `ready_for_formal_ranking` / "
      "`benchmark_fully_reproducible` **继续保持 false**。\n")
    A("原因：指数收益口径未知、历史版本时间线未闭合、")
    A("其他基金复合基准权重等仍未解决。\n")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    # ---- 缺口登记册 ----
    gp_path = EVID / "evidence_gap_register.json"
    gp = json.loads(gp_path.read_text(encoding="utf-8"))
    gaps = gp["gaps"]
    assert len(gaps) == 14
    g1 = fix_g001(gaps)
    p7 = fix_g007_priority(gaps)
    print("G001 status:", g1["status"], "| G007 priority:", p7)
    gp["phase"] = PHASE
    gp["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    gp["input_head"] = INPUT_HEAD
    gp["cleanup_note"] = (
        "阶段3B-6.2.3.4.4.0.4：清理 G001 残留的旧结论字段（detail/"
        "official_source_available/path_evidence/target_file_type/"
        "demoted_reason），旧值迁入 previous_evidence_state 留痕；"
        "统一 G007 优先级为 P1；现金项语义确认为「不存在，基准不适用」。")
    gp["cash_semantics_note"] = (
        "001938 现行公式不含现金成分："
        "cash_component_semantics_known=true（是否存在已确认），"
        "cash_rate_benchmark=null（不适用）。"
        "这与「现金利率未知」语义不同。")
    gp["summary"] = recompute_gap_summary(gaps)
    gp["gap_count"] = len(gaps)
    gp_path.write_text(json.dumps(gp, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    print("gaps: total=%d resolved=%d active=%d activeP0=%d"
          % (gp["summary"]["total_gaps"], gp["summary"]["resolved_gaps"],
             gp["summary"]["active_gaps"], gp["summary"]["active_p0_count"]))

    # ---- 矩阵 ----
    mx_path = EVID / "fund_coverage_matrix.json"
    mx = json.loads(mx_path.read_text(encoding="utf-8"))
    baseline = true_baseline_row()
    print("基线快照: docs=%s status=%s"
          % (baseline["official_documents_count"],
             baseline["evidence_status"]))
    row = fix_matrix_row(mx["funds"], baseline)
    mx["phase"] = PHASE
    mx["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    mx["input_head"] = INPUT_HEAD
    fresh = recompute_matrix_summary(mx["funds"])
    fresh.update({k: gp["summary"][k] for k in (
        "total_gaps", "resolved_gaps", "active_gaps",
        "priority_distribution", "active_priority_distribution",
        "active_p0_count", "active_p1_count", "active_p2_count",
        "active_p3_count")})
    fresh["gap_count"] = gp["summary"]["total_gaps"]
    fresh["resolved_gap_count"] = gp["summary"]["resolved_gaps"]
    fresh["active_gap_count"] = gp["summary"]["active_gaps"]
    fresh["p0_count"] = gp["summary"]["priority_distribution"]["P0"]
    fresh["p1_count"] = gp["summary"]["priority_distribution"]["P1"]
    fresh["p2_count"] = gp["summary"]["priority_distribution"]["P2"]
    fresh["p3_count"] = gp["summary"]["priority_distribution"]["P3"]
    fresh["statistic_objects"] = mx["summary"].get("statistic_objects", {})
    fresh["cash_field_definition"] = (
        "cash_component_semantics_known：现金项是否存在及其构成语义是否已确认。"
        "true 表示已确认（含确认为「不存在」）；"
        "cash_rate_benchmark 为具体现金基准值，不存在时为 null。")
    mx["summary"] = fresh
    mx_path.write_text(json.dumps(mx, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    print("001938: docs=%d cash_known=%s status=%s"
          % (row["official_documents_count"],
             row["cash_component_semantics_known"], row["evidence_status"]))

    write_gap_md(gp)
    write_matrix_md(mx)
    write_priority_md(gp, mx)
    print("docs written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
