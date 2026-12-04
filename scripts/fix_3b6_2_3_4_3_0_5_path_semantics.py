"""阶段3B-6.2.3.4.3.0.5 官方获取路径与人工复核路径证据语义最终校正。

核实结论（不改历史产物，只在本阶段如实记录）：
- G001/001938 只有 2 份文件：基准变更公告 + T类份额修订公告，
  无完整基金合同/招募说明书。不得宣称完整法律文件入口已跑通。
- G004/161005 的 34 份文件全部来自巨潮资讯网 L2（publisher 一致），
  source_url 全空，无人工浏览器操作记录，系 API 自动抓取。
- G006 的 15 份是已归档 PDF，人工逐页查看属复核路径，
  与"官方文件获取路径"是两回事，必须拆字段。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
E420 = ROOT / "reports/evidence" / "phase3B6_2_3_4_2_0"
E410 = ROOT / "reports/evidence" / "phase3B6_2_3_4_1_0"

INPUT_HEAD = "8a4c3006493f332f77db70fb821fceb80304d758"
PHASE = "3B-6.2.3.4.3.0.5"

# 三个字段的最终定义（写入 JSON 与 Markdown）
FIELD_DEFS = {
    "manual_path_verified":
        "**官方文件获取路径是否经过实际验证**。"
        "true 必须有可追溯的真实获取记录，并明确来源渠道与目标文件类型。"
        "不得用「产品页可访问」「已有其他类型公告文件」「理论上可下载」作为依据。",
    "manual_review_path_available":
        "**已归档的官方原始文件是否具备符合证据要求的人工内容复核路径**。"
        "已归档 PDF 可逐页查看时可为 true。"
        "该字段只描述复核可行性，与获取路径无关。",
    "manual_review_completed":
        "**人工内容复核是否已经实际完成**。"
        "没有逐页复核记录时必须为 false。",
    "三者关系":
        "三个字段不能互相替代："
        "manual_path_verified 说的是「怎么拿到文件」；"
        "manual_review_path_available 说的是「拿到后能不能人工看」；"
        "manual_review_completed 说的是「人工看完了没有」。"
        "已归档文件可复核（review_path_available=true）"
        "不代表获取路径已验证（path_verified 可为 false），"
        "更不代表复核已完成（review_completed 必为 false）。",
}

# 逐条修正
GAP_FIX = {
    "G001": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "manual_path_verified": False,
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "target_file_type": "完整基金合同 / 招募说明书（变更前后完整基准公式）",
        "solvable_basis":
            "经核实，001938 当前只归档 2 份文件："
            "`001938_benchmark_change_notice_01.pdf`（基准变更公告）与"
            "`001938_current_contract_01.pdf`（**实为增加 T 类基金份额的"
            "修订公告，不是完整基金合同**）。"
            "**没有取得任何完整基金合同或招募说明书**，"
            "因此**不能宣称「完整法律文件入口已跑通」**。"
            "中欧官网产品页可访问、上述两份公告可下载，"
            "但目标文件类型（完整合同/招募书）的获取路径**未被验证**，"
            "故判 false。",
        "path_evidence":
            "已取得 2 份文件，来源 URL 均为"
            "https://www.zofund.com/fundDetail/001938/index.html，"
            "SHA256 已记录。**但两份都不是目标文件类型**："
            "一份是基准变更公告，另一份经核为 T 类份额修订公告。",
        "missing_evidence": [
            "完整基金合同的实际获取记录（当前无）",
            "招募说明书的实际获取记录（当前无）",
            "法律文件入口进入并可下载目标文件的验证记录",
        ],
        "demoted_reason":
            "上一轮把「取得 2 份公告」误当作「完整法律文件路径已验证」；"
            "实际未取得目标文件类型，且 `001938_current_contract_01.pdf` "
            "的真实分类是 T 类份额修订公告而非基金合同。",
    },
    "G004": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "manual_path_verified": False,
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "source_channel_actual": "巨潮资讯网（证监会指定信息披露网站），L2",
        "target_file_type": "含明确基准变更生效日期的官方公告或合同修订文件",
        "solvable_basis":
            "经核实，161005 的 34 份文件**全部来自巨潮资讯网**"
            "（publisher 全为「巨潮资讯网（证监会指定信息披露网站）」，"
            "evidence_level 全为 L2），**不是富国基金管理人官网 L1**。"
            "上一轮「富国基金官方渠道已跑通」的描述**有误**，已更正。"
            "巨潮资讯网是官方信息披露平台，但按证据分级属 L2，"
            "不得升级写成管理人官网 L1。"
            "已归档的变更公告**未写明生效日期**；"
            "能否继续通过官方路径找到含生效日期的文件，"
            "**目前没有已确认的可执行路径**（无人工检索记录，"
            "且已获取的公告本身不含该信息），故判 false。",
        "path_evidence":
            "34 份文件均通过巨潮资讯网取得，publisher 与 "
            "evidence_level 在 4.1.0 的 manifest 中逐条记录为 L2；"
            "manifest 中 source_url 字段为空，"
            "**没有任何人工浏览器操作记录**，系接口自动抓取。",
        "missing_evidence": [
            "含明确生效日期的官方文件（已归档公告未写）",
            "通过官方渠道继续检索生效日期的可执行路径验证",
            "若走管理人官网，需管理人官网 L1 的实际获取记录",
        ],
        "demoted_reason":
            "上一轮误将巨潮资讯网 L2 取得描述为「富国基金官方渠道」，"
            "且把「已有 34 份文件」当作「可继续找到生效日期」的依据；"
            "两者均不成立。",
    },
    "G006": {
        "officially_solvable": True,
        "solvable_basis_type": "archived_file_manual_review",
        "manual_path_verified": False,
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "target_file_type": "15 份已归档官方 PDF 的条款内容",
        "solvable_basis":
            "15 份文件均已归档为官方原始文件，"
            "人工逐页查看已归档 PDF 可以解决文本层与 OCR 无法提取的问题，"
            "这是符合证据要求的**复核路径**，故 officially_solvable=true。"
            "**但这是复核路径，不是文件获取路径**："
            "本缺口不涉及「如何取得文件」（文件已在手），"
            "因此 manual_path_verified=false 是正确的——"
            "没有任何浏览器获取路径被验证，也不需要。",
        "path_evidence":
            "无。本缺口不需要外部获取，15 份文件均已在本地归档。",
        "review_scope_note":
            "manual_review_path_available=true（可逐页复核）；"
            "manual_review_completed=**false**（15 份仍全部 pending，"
            "一份都没有完成）。",
        "missing_evidence": [
            "15 份文件的人工逐页复核记录（当前 0 份完成）",
        ],
    },
}

# 其余记录补齐字段
for _gid in ("G002", "G003", "G005", "G007", "G107", "G108", "G109",
             "G110", "G111", "G112", "G113"):
    GAP_FIX[_gid] = {
        "manual_path_verified": False,
        "manual_review_path_available": False,
        "manual_review_completed": False,
    }


PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}


def apply_fix(gaps):
    changed = []
    for g in gaps:
        gid = g["gap_id"]
        patch = GAP_FIX.get(gid)
        if not patch:
            continue
        if not g.get("previous_fields_4305"):
            g["previous_fields_4305"] = {
                k: g.get(k) for k in
                ("officially_solvable", "solvable_basis_type",
                 "manual_path_verified", "solvable_basis")
            }
        g.update(patch)
        g["path_semantics_fixed"] = True
        changed.append(gid)
    return changed


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["path_field_definitions"] = FIELD_DEFS
    doc["path_fix_note"] = (
        "阶段3B-6.2.3.4.3.0.5：核实真实证据后修正三处语义错误——"
        "①G001 只有 2 份文件且无完整合同/招募说明书，不得宣称完整法律文件"
        "入口已跑通；②G004 的 34 份全部来自巨潮资讯网 L2，"
        "不是管理人官网 L1；③G006 的人工逐页复核属复核路径，"
        "与文件获取路径必须拆字段。"
        "未编造任何人工浏览器操作记录，无法证明即标未验证。")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.5 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版核实真实证据后修正三处语义错误：G001 无完整合同/招募说明书、")
    A("> G004 实为巨潮资讯网 L2、G006 属复核路径而非获取路径。\n")
    A("---\n")
    A("## 1. 字段语义定义\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in doc["field_semantics"].items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("## 2. 三个路径/复核字段的定义与关系\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in FIELD_DEFS.items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 3. 状态总览\n")
    A("| ID | 基金 | 优先级 | 可解决 | 获取路径已验证 | 可人工复核 | 复核已完成 | 依据类型 |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s | %s | %s | `%s` |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             "是" if g["officially_solvable"] else "否",
             "是" if g.get("manual_path_verified") else "否",
             "是" if g.get("manual_review_path_available") else "否",
             "是" if g.get("manual_review_completed") else "**否**",
             g.get("solvable_basis_type") or "—"))
    A("")
    t = sum(1 for g in gaps if g["officially_solvable"])
    A("| 统计 | 值 |")
    A("| --- | ---: |")
    A("| 可解决（true） | **%d** |" % t)
    A("| 不可解决（false） | **%d** |" % (len(gaps) - t))
    A("| 获取路径已验证（true） | **%d** |"
      % sum(1 for g in gaps if g.get("manual_path_verified")))
    A("| 可人工复核（true） | **%d** |"
      % sum(1 for g in gaps if g.get("manual_review_path_available")))
    A("| 复核已完成（true） | **%d** |"
      % sum(1 for g in gaps if g.get("manual_review_completed")))
    A("| 缺口总数 | **%d** |" % len(gaps))
    A("")
    A("> **关键**：当前**没有任何一条**记录的 `manual_path_verified=true`，")
    A("> 也**没有任何一条**的 `manual_review_completed=true`。")
    A("> `manual_review_path_available=true` 的 3 条"
      "（G001/G004/G006）只表示文件已在本地、可人工查看。\n")
    A("---\n")
    A("## 4. 缺口明细\n")
    A("| ID | 基金 | 标题 | 优先级 | 可解决 |")
    A("| --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["title"],
             g["priority"], "是" if g["officially_solvable"] else "否"))
    A("")
    A("---\n")
    A("## 5. 逐项完整字段\n")
    for g in gaps:
        A("### %s %s（%s，%s）\n"
          % (g["gap_id"], g["title"], g["fund_code"] or "全批",
             g["priority"]))
        A("- **现状**：%s" % g["detail"])
        A("- **优先级依据**：%s" % g["priority_basis"])
        A("- **对复现的影响**：%s" % g["impact_on_reproduction"])
        A("- **官方来源情况**：%s" % g["official_source_available"])
        A("- **能否官方解决**：**%s**"
          % ("是" if g["officially_solvable"] else "否"))
        if g.get("target_file_type"):
            A("- **目标文件类型**：%s" % g["target_file_type"])
        if g.get("source_channel_actual"):
            A("- **实际来源渠道**：%s" % g["source_channel_actual"])
        if g.get("solvable_basis"):
            A("- **可解决性依据**：%s" % g["solvable_basis"])
        if g.get("path_evidence"):
            A("- **路径验证证据**：%s" % g["path_evidence"])
        A("- **获取路径已验证**：%s"
          % ("是" if g.get("manual_path_verified") else "否"))
        A("- **可人工复核**：%s"
          % ("是" if g.get("manual_review_path_available") else "否"))
        A("- **复核已完成**：**%s**"
          % ("是" if g.get("manual_review_completed") else "否"))
        if g.get("review_scope_note"):
            A("- **复核进度说明**：%s" % g["review_scope_note"])
        if g.get("missing_evidence"):
            A("- **缺失证据**：%s" % "；".join(g["missing_evidence"]))
        if g.get("demoted_reason"):
            A("- **改判原因**：%s" % g["demoted_reason"])
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


TOP3 = [
    {"rank": 1, "gap_id": "G001", "fund_code": "001938",
     "title": "完整新旧基准公式缺失", "priority": "P0",
     "why": "只归档了 2 份公告（基准变更公告 + T类份额修订公告），"
            "**没有完整基金合同或招募说明书**，无法取得完整基准公式，"
            "不能复现该基金完整基准。",
     "action": "在中欧基金官网产品页找到法律法规文件入口，"
               "实际下载**完整基金合同与招募说明书**（当前未取得）。",
     "prohibition": "不得根据「中证500变更为中证800」推断完整公式或权重；"
                    "不得把 T 类份额修订公告当作完整基金合同。"},
    {"rank": 2, "gap_id": "G002", "fund_code": "050002",
     "title": "指数代码与收益口径未知", "priority": "P1",
     "why": "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
            "权重与成分结构已确认；指数代码与价格/全收益口径仍未知。",
     "action": "研究指数编制机构官方资料，并与合同原文证据分层记录。",
     "prohibition": "不得擅自把价格指数或全收益指数认定为合同指定口径。"},
    {"rank": 3, "gap_id": "G004", "fund_code": "161005",
     "title": "历史基准变更生效日期未知", "priority": "P1",
     "why": "已有两个完整基准版本与官方变更公告（L2 巨潮资讯网），"
            "但**已归档公告未写生效日期**，且无已确认的继续检索路径。",
     "action": "检查富国基金**管理人官网**（当前仅使用巨潮 L2）"
               "是否有含生效日期的公告或合同修订文件。",
     "prohibition": "不得使用公告发布日期代替生效日期；"
                    "不得把巨潮资讯网 L2 写成管理人官网 L1。"},
]


def write_priority_md(gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.5 下一步优先级推荐\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 前三项顺序不变：001938 → 050002 → 161005。")
    A("> 本版核实真实证据后修正三处来源/路径语义错误，**未调整任何优先级**。\n")
    A("---\n")
    A("## 1. 优先级分布\n")
    A("| 优先级 | 数量 |")
    A("| --- | ---: |")
    dist = {}
    for g in gaps:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    for k in ("P0", "P1", "P2", "P3"):
        A("| **%s** | %d |" % (k, dist.get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 下一阶段最优先解决的 3 个问题\n")
    for t in TOP3:
        A("### 第%d优先：%s（%s，%s）\n"
          % (t["rank"], t["title"], t["fund_code"], t["priority"]))
        A("- **缺口 ID**：`%s`" % t["gap_id"])
        A("- **为什么最优先**：%s" % t["why"])
        A("- **具体动作**：%s" % t["action"])
        A("- **禁止事项**：%s" % t["prohibition"])
        A("")
    A("---\n")
    A("## 3. 本轮修正的三处语义错误\n")
    A("### 3.1 G001：没有完整合同/招募说明书\n")
    A("001938 实际只归档 2 份文件：\n")
    A("| 文件 | 真实分类 | SHA256（前16） |")
    A("| --- | --- | --- |")
    A("| `001938_benchmark_change_notice_01.pdf` | 基准变更公告 "
      "| `3b011461cd7e4e8c` |")
    A("| `001938_current_contract_01.pdf` | **增加 T 类基金份额修订公告** "
      "| `5ebc28c3e82f610f` |")
    A("")
    A("**没有一份是完整基金合同或招募说明书。**")
    A("上一轮把「取得 2 份公告」误当作「完整法律文件路径已验证」，已更正为")
    A("`officially_solvable=false`、`manual_path_verified=false`。\n")
    A("### 3.2 G004：34 份全部来自巨潮资讯网 L2\n")
    A("4.1.0 manifest 中 161005 的 34 份文件：\n")
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| publisher | 巨潮资讯网（证监会指定信息披露网站）—— **全部 34 份** |")
    A("| evidence_level | **L2** —— 全部 34 份 |")
    A("| source_url | 全部为空 |")
    A("| 人工浏览器操作记录 | **无** |")
    A("")
    A("**不是富国基金管理人官网 L1。** 上一轮描述有误，已更正为")
    A("「巨潮资讯网官方披露渠道（L2）」。"
      "巨潮是官方披露平台，但按证据分级不得升级为管理人官网。\n")
    A("### 3.3 G006：复核路径不是获取路径\n")
    A("15 份 PDF 已在本地归档，人工逐页查看属**复核路径**。\n")
    A("| 字段 | 值 | 理由 |")
    A("| --- | --- | --- |")
    A("| `officially_solvable` | **true** | 人工逐页复核可解决文本层/OCR 问题 |")
    A("| `manual_path_verified` | **false** | 本缺口不涉及外部获取，无浏览器路径被验证 |")
    A("| `manual_review_path_available` | **true** | 15 份 PDF 可逐页查看 |")
    A("| `manual_review_completed` | **false** | 15 份仍全部 pending |")
    A("")
    A("---\n")
    A("## 4. 519066 与 P3\n")
    A("`519066` 旧版本结束日期（`G003`）仍登记为 **P1**，"
      "未标已解决、未降级。\n")
    A("> 该字段保持 `null`，**不得推断为 2026-07-26**。\n")
    A("P3 仍为 **7 条**，全部为「尚未确认可执行路径」：\n")
    A("| 缺口 | 基金 |")
    A("| --- | --- |")
    for g in gaps:
        if g["priority"] == "P3":
            A("| `%s` | %s |" % (g["gap_id"], g["fund_code"]))
    A("")
    A("---\n")
    A("## 5. 边界声明\n")
    A("- 本阶段**只做语义校正**，未开始任何新一轮数据抓取。")
    A("- **没有**编造任何人工浏览器操作记录；无法证明即标未验证。")
    A("- **没有**把 T 类份额修订公告当作完整基金合同。")
    A("- **没有**把巨潮资讯网 L2 写成管理人官网 L1。")
    A("- **没有**把复核路径写成文件获取路径。")
    A("- **没有**把「已有文件」推导成「缺口可解决」。")
    A("- **没有**调整任何优先级。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    changed = apply_fix(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    write_priority_md(gaps)
    t = sum(1 for g in gaps if g["officially_solvable"])
    print("changed:", changed)
    print("solvable true:", t, "| false:", len(gaps) - t)
    print("path_verified true:",
          sum(1 for g in gaps if g.get("manual_path_verified")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
