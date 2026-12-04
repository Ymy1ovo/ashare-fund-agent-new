"""阶段3B-6.2.3.4.3.0.6 缺口依据定义、人工复核范围与日志元数据一致性修复。

只修本阶段报告定义与元数据，不改已核实的证据事实。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "08116f2e9bd93048e411d2c7cf1b3df5bc2e8314"
PHASE = "3B-6.2.3.4.3.0.6"

# 枚举定义：由枚举值唯一决定，写法与判定语义严格一致
BASIS_TYPE_DEFS = {
    "no_confirmed_path":
        "**当前没有确认的可执行官方获取路径**。"
        "「未确认」不等于「永远不存在」，只表示目前没有已验证的入口。",
    "material_lacks_information":
        "**现有官方材料本身缺少目标信息**，"
        "不能用外部资料或推断补齐。",
    "archived_file_manual_review":
        "**已归档文件可通过人工内容复核解决，不涉及外部文件获取**。"
        "该类型说明文件已在本地，问题在文本层或扫描件，"
        "人工逐页查看即可提取。",
    "aggregate_not_fully_confirmed":
        "**汇总缺口尚未逐只确认解决路径**。"
        "该类型覆盖多只基金的合计缺口，"
        "不能因为其中部分基金可能有官方公告就判为整体可解决。",
    "human_browser_path_confirmed":
        "已确认存在人工浏览器操作路径（页面可见、公告可打开），"
        "自动化接口不可用但人工可执行。"
        "**本阶段无任何记录使用该类型。**",
}

# 三字段的目标范围定义
FIELD_DEFS = {
    "manual_path_verified":
        "**目标文件**的官方获取路径是否经过实际验证。"
        "true 必须有真实、可追溯的文件获取记录，"
        "且**目标文件类型与当前缺口一致**。"
        "不得用「相关公告已取得」代替「目标文件已取得」。",
    "manual_review_path_available":
        "**当前缺口所需的目标证据是否已经取得**，"
        "并且具备符合要求的人工内容复核路径。"
        "目标证据未取得时为 false，即使已归档其他相关文件。",
    "manual_review_completed":
        "**当前缺口所需的目标证据，其人工内容复核是否实际完成**。"
        "没有逐页复核记录时必须为 false。",
    "三者关系":
        "三者都以**当前缺口的目标证据**为对象，不能互相替代："
        "manual_path_verified 问「目标文件怎么拿到」；"
        "manual_review_path_available 问「目标证据到手了吗、能不能人工看」；"
        "manual_review_completed 问「人工看完了没有」。",
    "禁止混同":
        "不得把「相关公告」当成「完整合同」；"
        "不得把「其他文件的获取记录」当成「目标文件获取记录」；"
        "不得把「已归档文件可打开」当成「缺口已复核」；"
        "不得把「可以人工复核」当成「人工复核已完成」。",
}

# 本轮字段修正
GAP_FIX = {
    # G001：目标为完整合同/招募说明书，均未取得 -> 无可复核目标
    "G001": {
        "manual_review_path_available": False,
        "manual_review_completed": False,
        "manual_path_verified": False,
        "officially_solvable": False,
        "review_scope_note":
            "当前缺口的目标证据是**变更前后的完整基准公式**，"
            "须来自完整基金合同或招募说明书，而这两类文件**均未取得**；"
            "已归档的 2 份公告不含完整公式。"
            "因此目标证据未取得，`manual_review_path_available=false`："
            "没有可复核的目标对象。"
            "已取得公告的可查看性不能等同于完整公式的复核路径。",
    },
    # G004：34 份已归档，人工检查是否含生效日期属可执行复核
    "G004": {
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "review_scope_note":
            "目标证据是**含明确生效日期的官方文件**，"
            "34 份官方文件（巨潮资讯网 L2）已在本地归档，"
            "人工逐份检查其中是否含生效日期，属可执行复核路径"
            "（`manual_review_path_available=true`）；"
            "但**尚未逐份复核完成**（`manual_review_completed=false`）。",
    },
    # G006：15 份已归档，人工逐页复核
    "G006": {
        "manual_review_path_available": True,
        "manual_review_completed": False,
        "manual_path_verified": False,
        "review_scope_note":
            "目标证据是 15 份已归档官方 PDF 的条款内容，"
            "文件均已在本地，人工逐页复核路径存在"
            "（`manual_review_path_available=true`）；"
            "但 **15 份仍全部 pending，`manual_review_completed=false`**。",
    },
}

# 汇总统计字段的明确定义
SUMMARY_FIELD_DEFS = {
    "funds_requiring_manual_image_review":
        "**需要人工图像复核的基金只数**（按基金代码去重计数）",
    "files_requiring_manual_image_review":
        "**需要人工图像复核的文件份数**（按文件计数，同一基金可有多份）",
    "files_manual_image_review_pending":
        "**仍未完成复核的文件份数**（应为文件数，不是基金数）",
    "funds_manual_review_required":
        "**证据状态被判定为 manual_review_required 的基金只数**；"
        "当前为 0，因为需看图的 3 只基金其主状态均为 complete_official_formula，"
        "人工复核只是附加标记",
}


PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和时间评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}
PRIORITY_DEF["P1"] = "影响历史时间线和收益评价"


def apply_fix(gaps):
    changed = []
    for g in gaps:
        t = g.get("solvable_basis_type")
        # 1) 枚举定义必须由枚举值决定
        if t in BASIS_TYPE_DEFS:
            g["solvable_basis_type_definition"] = BASIS_TYPE_DEFS[t]
        # 2) 逐条字段修正
        patch = GAP_FIX.get(g["gap_id"])
        if patch:
            if not g.get("previous_fields_4306"):
                g["previous_fields_4306"] = {
                    k: g.get(k) for k in patch
                }
            g.update(patch)
            g["review_scope_fixed"] = True
            changed.append(g["gap_id"])
    return changed


def validate_definitions(gaps):
    """校验每条 type 与 definition 严格对应，返回不一致列表。"""
    bad = []
    for g in gaps:
        t = g.get("solvable_basis_type")
        d = g.get("solvable_basis_type_definition")
        if t not in BASIS_TYPE_DEFS:
            bad.append((g["gap_id"], t, "未知枚举"))
            continue
        if d != BASIS_TYPE_DEFS[t]:
            bad.append((g["gap_id"], t, "定义与枚举不符"))
    return bad


def recompute_summary(gaps):
    """从明细动态计算所有汇总字段。"""
    dist_prio = {}
    for g in gaps:
        dist_prio[g["priority"]] = dist_prio.get(g["priority"], 0) + 1
    return {
        "total_gaps": len(gaps),
        "solvable_true": sum(1 for g in gaps if g["officially_solvable"]),
        "solvable_false": sum(1 for g in gaps
                               if not g["officially_solvable"]),
        "manual_path_verified_true": sum(
            1 for g in gaps if g.get("manual_path_verified")),
        "manual_review_path_available_true": sum(
            1 for g in gaps if g.get("manual_review_path_available")),
        "manual_review_completed_true": sum(
            1 for g in gaps if g.get("manual_review_completed")),
        "priority_distribution": dist_prio,
        "p0_count": dist_prio.get("P0", 0),
        "p1_count": dist_prio.get("P1", 0),
        "p2_count": dist_prio.get("P2", 0),
        "p3_count": dist_prio.get("P3", 0),
        "basis_type_distribution": _dist(gaps, "solvable_basis_type"),
        "consistency_note":
            "所有统计由 gaps 明细动态计算；基金数与文件数严格分开统计",
    }


def _dist(gaps, key):
    out = {}
    for g in gaps:
        v = g.get(key)
        out[v] = out.get(v, 0) + 1
    return out


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["solvable_basis_types"] = BASIS_TYPE_DEFS
    doc["path_field_definitions"] = FIELD_DEFS
    doc["summary_field_definitions"] = SUMMARY_FIELD_DEFS
    doc["definitions_fix_note"] = (
        "阶段3B-6.2.3.4.3.0.6：每条 solvable_basis_type_definition 均由"
        "枚举值唯一决定，不再沿用旧文案；"
        "三字段明确以「当前缺口的目标证据」为对象；"
        "G001 因目标证据未取得而 manual_review_path_available=false。")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    doc["summary"] = recompute_summary(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    s = doc["summary"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.6 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版修正枚举定义与人工复核字段的目标范围，")
    A("> 并明确所有统计字段的定义。\n")
    A("---\n")
    A("## 0. 字段语义全表\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in doc["field_semantics"].items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 1. solvable_basis_type 枚举定义\n")
    A("每条记录的 `solvable_basis_type_definition` **由枚举值唯一决定**。\n")
    A("| 枚举值 | 定义 | 当前使用条数 |")
    A("| --- | --- | ---: |")
    for k, v in BASIS_TYPE_DEFS.items():
        n = s["basis_type_distribution"].get(k, 0)
        A("| `%s` | %s | %d |" % (k, v, n))
    A("")
    A("---\n")
    A("## 2. 三个字段的目标范围\n")
    A("**三者均以「当前缺口的目标证据」为对象。**\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in FIELD_DEFS.items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 3. 统计字段定义\n")
    A("| 字段 | 定义 |")
    A("| --- | --- |")
    for k, v in SUMMARY_FIELD_DEFS.items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    A("| 缺口总数 | **%d** |" % s["total_gaps"])
    A("| solvable=true | **%d** |" % s["solvable_true"])
    A("| solvable=false | **%d** |" % s["solvable_false"])
    A("| manual_path_verified=true | **%d** |"
      % s["manual_path_verified_true"])
    A("| manual_review_path_available=true | **%d** |"
      % s["manual_review_path_available_true"])
    A("| manual_review_completed=true | **%d** |"
      % s["manual_review_completed_true"])
    A("| P0 / P1 / P2 / P3 | %d / %d / %d / %d |"
      % (s["p0_count"], s["p1_count"], s["p2_count"], s["p3_count"]))
    A("")
    A("---\n")
    A("## 4. 状态总览\n")
    A("| ID | 基金 | 优先级 | 可解决 | 获取路径已验证 | 目标证据可复核 | 复核已完成 | 依据类型 |")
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
        A("- **依据类型**：`%s`" % g.get("solvable_basis_type"))
        A("- **依据类型定义**：%s"
          % g.get("solvable_basis_type_definition"))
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
        A("- **目标证据可复核**：%s"
          % ("是" if g.get("manual_review_path_available") else "否"))
        A("- **复核已完成**：**%s**"
          % ("是" if g.get("manual_review_completed") else "否"))
        if g.get("review_scope_note"):
            A("- **复核范围说明**：%s" % g["review_scope_note"])
        if g.get("missing_evidence"):
            A("- **缺失证据**：%s" % "；".join(g["missing_evidence"]))
        if g.get("demoted_reason"):
            A("- **改判原因**：%s" % g["demoted_reason"])
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    changed = apply_fix(gaps)
    bad = validate_definitions(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    s = doc["summary"]
    print("fields changed:", changed)
    print("definition mismatches:", bad if bad else "无")
    print("solvable=true:", s["solvable_true"],
          "| path_verified=true:", s["manual_path_verified_true"],
          "| review_path=true:", s["manual_review_path_available_true"],
          "| review_done=true:", s["manual_review_completed_true"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
