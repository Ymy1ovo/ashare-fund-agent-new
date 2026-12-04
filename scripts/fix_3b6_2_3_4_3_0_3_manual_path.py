"""阶段3B-6.2.3.4.3.0.3 人工官方获取路径证据不足的窄范围修正。

重新核验 G107/G110/G111/G112 的 officially_solvable：
true 必须有明确、可追溯的官方人工操作路径证据。
经全库扫描，四只均无实际人工操作记录，故一律改判 false。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "9c6afa5742790fd59432ddcc57608e9004dfa047"
PHASE = "3B-6.2.3.4.3.0.3"

# true 的四项必要条件（写入 JSON 供测试与复核）
TRUE_REQUIREMENTS = [
    "官方页面实际可访问",
    "人工操作能够看到并打开对应公告或法律文件入口",
    "对应入口确实可以进入文件或下载流程",
    "证据来自基金管理人官方渠道，而非第三方转载",
]

# 不足以判定 true 的事实（明确列出，防止再犯）
INSUFFICIENT_EVIDENCE = [
    "官网首页或产品页能访问",
    "页面展示了业绩比较基准",
    "页面使用 iframe",
    "自动化接口没有开放",
    "理论上用户可以手动操作",
]

# 本轮改判：四条均改为 false，依据类型改为 no_confirmed_path
DEMOTE = {
    "G107": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "已确认的事实仅为：华夏基金官网产品页可访问"
            "（https://www.chinaamc.com/fund/000051/index.shtml），"
            "公告内容在 iframe 内动态加载，无可编程下载接口。"
            "**尚无实际人工浏览器操作记录证明公告可在浏览器中打开并进入"
            "文件下载流程**。页面可访问不等于文件可下载，"
            "iframe 动态加载不等于公告必然可打开，故判 false。"
            "待人工实际验证入口可用后方可改判。",
        "missing_evidence": [
            "人工实际打开公告并进入文件下载流程的操作记录",
            "公告在浏览器中渲染后的可见性验证",
        ],
    },
    "G110": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "已确认的事实仅为：天弘基金产品页可访问"
            "（https://www.thfund.com.cn/fundinfo/000961），"
            "页面展示业绩比较基准，但法律文件接口未开放。"
            "**尚无实际记录证明产品页内的法律文件入口能够人工打开并下载**。"
            "产品页展示基准不等于法律文件入口可用，故判 false。"
            "待人工实际验证入口可用后方可改判。",
        "missing_evidence": [
            "产品页内法律文件入口的人工打开与下载验证",
            "文件入口的具体位置与可点击性记录",
        ],
    },
    "G111": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "已确认的事实仅为：与 000051 同属华夏基金、站点结构相同，"
            "未定位到可下载接口。"
            "**不得因同一管理人就直接沿用 000051 的结论**；"
            "本基金同样没有实际人工浏览器操作记录。"
            "故独立判定为 false，待单独人工验证入口后方可改判。",
        "missing_evidence": [
            "本基金独立的公告入口人工验证记录",
            "本基金公告在浏览器中可打开的操作证据",
        ],
    },
    "G112": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "已确认的事实仅为：与 000961 同属天弘基金、法律文件接口未开放。"
            "**不得因同一管理人就直接沿用 000961 的结论**；"
            "本基金同样没有实际记录证明产品页内法律文件入口可人工打开并下载。"
            "故独立判定为 false，待单独人工验证入口后方可改判。",
        "missing_evidence": [
            "本基金独立的页面内文件入口人工验证记录",
            "本基金法律文件的下载可行性证据",
        ],
    },
}

BASIS_TYPE_DEF = {
    "human_browser_path_confirmed":
        "已确认存在人工浏览器操作路径（页面可见、公告可打开），"
        "自动化接口不可用但人工可执行",
    "no_confirmed_path":
        "目前没有确认可执行的官方获取路径",
    "material_lacks_information":
        "现有官方材料本身不含所需信息",
    "archived_file_manual_review":
        "已归档官方原始文件，人工逐页查看即为合规复核路径",
    "aggregate_not_fully_confirmed":
        "多基金汇总缺口，尚未逐只确认全部存在官方解决路径",
}


# P3 现状分类（本轮按实际判定重排）
P3_CATEGORY = {
    "尚未确认可执行路径": ["G107", "G108", "G109", "G110",
                          "G111", "G112", "G113"],
}

TOP3 = [
    {"rank": 1, "gap_id": "G001", "fund_code": "001938",
     "title": "完整新旧基准公式缺失", "priority": "P0",
     "why": "当前只有局部要素变更证据，缺少完整基准公式，"
            "不能复现该基金完整基准。",
     "action": "继续寻找中欧基金官方基金合同与招募说明书，"
               "取得变更前后的完整公式与全部权重。",
     "prohibition": "不得根据「中证500变更为中证800」推断完整公式或权重。"},
    {"rank": 2, "gap_id": "G002", "fund_code": "050002",
     "title": "指数代码与收益口径未知", "priority": "P1",
     "why": "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
            "权重与成分结构已确认；指数代码与价格/全收益口径仍未知。",
     "action": "研究指数编制机构官方资料，并与合同原文证据分层记录。",
     "prohibition": "不得擅自把价格指数或全收益指数认定为合同指定口径。"},
    {"rank": 3, "gap_id": "G004", "fund_code": "161005",
     "title": "历史基准变更生效日期未知", "priority": "P1",
     "why": "已有两个不同的完整基准版本，已有官方变更公告与变更事实证据，"
            "目前只缺明确生效日期；补齐后即可闭合历史时间线。",
     "action": "检查富国基金官网公告区及合同修订文件，"
               "寻找明确写明生效日期的官方公告。",
     "prohibition": "不得使用公告发布日期代替生效日期。"},
]

PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}


def apply_demote(gaps):
    changed = []
    for g in gaps:
        gid = g["gap_id"]
        patch = DEMOTE.get(gid)
        if not patch:
            continue
        if not g.get("previous_solvable_4303"):
            g["previous_solvable_4303"] = {
                "officially_solvable": g.get("officially_solvable"),
                "solvable_basis_type": g.get("solvable_basis_type"),
                "solvable_basis": g.get("solvable_basis"),
            }
        g["officially_solvable"] = patch["officially_solvable"]
        g["solvable_basis_type"] = patch["solvable_basis_type"]
        g["solvable_basis_type_definition"] = BASIS_TYPE_DEF[
            patch["solvable_basis_type"]]
        g["solvable_basis"] = patch["solvable_basis"]
        g["missing_evidence"] = patch["missing_evidence"]
        g["manual_path_verified"] = False
        g["demoted_reason"] = (
            "原有 true 判定仅基于「页面/产品页可访问 + iframe 或接口受限」，"
            "不满足 true 的四项必要条件；无实际人工操作记录")
        changed.append(gid)
    return changed


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["solvable_basis_types"] = BASIS_TYPE_DEF
    doc["human_path_true_requirements"] = TRUE_REQUIREMENTS
    doc["insufficient_evidence_for_true"] = INSUFFICIENT_EVIDENCE
    doc["manual_path_fix_note"] = (
        "阶段3B-6.2.3.4.3.0.3：true 必须有人工操作路径证据。"
        "经全库扫描，G107/G110/G111/G112 均无实际人工浏览器操作记录，"
        "仅确认页面可访问与技术障碍，不足判定 true，一律改判 false。"
        "不存在编造的人工路径记录。")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.3 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版收紧了 `officially_solvable=true` 的证据门槛：")
    A("> 必须有人工操作路径的**实际可追溯证据**，不能凭页面可访问或")
    A("> iframe/接口受限推断。\n")
    A("---\n")
    A("## 1. 字段语义定义\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in doc["field_semantics"].items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("## 2. `officially_solvable=true` 的四项必要条件\n")
    for i, r in enumerate(TRUE_REQUIREMENTS, 1):
        A("%d. %s" % (i, r))
    A("")
    A("## 3. 不足以判定 true 的事实\n")
    for x in INSUFFICIENT_EVIDENCE:
        A("- %s" % x)
    A("")
    A("---\n")
    A("## 4. 可解决性一览\n")
    A("| ID | 基金 | 优先级 | 可解决 | 依据类型 | 人工路径已验证 |")
    A("| --- | --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | `%s` | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             "是" if g["officially_solvable"] else "否",
             g.get("solvable_basis_type") or "—",
             "是" if g.get("manual_path_verified") else "否"))
    A("")
    t = sum(1 for g in gaps if g["officially_solvable"])
    A("| 统计 | 值 |")
    A("| --- | ---: |")
    A("| 可解决（true） | **%d** |" % t)
    A("| 不可解决（false） | **%d** |" % (len(gaps) - t))
    A("| 缺口总数 | **%d** |" % len(gaps))
    A("")
    A("---\n")
    A("## 5. 缺口明细\n")
    A("| ID | 基金 | 标题 | 优先级 | 可解决 |")
    A("| --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["title"],
             g["priority"], "是" if g["officially_solvable"] else "否"))
    A("")
    A("---\n")
    A("## 6. 逐项完整字段\n")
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
        if g.get("solvable_basis"):
            A("- **可解决性依据**：%s" % g["solvable_basis"])
        if g.get("missing_evidence"):
            A("- **缺失证据**：%s" % "；".join(g["missing_evidence"]))
        if g.get("demoted_reason"):
            A("- **改判原因**：%s" % g["demoted_reason"])
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_priority_md(gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.3 下一步优先级推荐\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 前三项推荐顺序不变：001938 → 050002 → 161005。")
    A("> 本版收紧了「可解决」的证据门槛，**未调整任何优先级**。\n")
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
    A("## 3. 519066 的位置说明\n")
    A("`519066` 旧基准版本结束日期（`G003`）**仍然登记为 P1**，"
      "未被标为已解决，也未被降级。\n")
    A("理由：现有官方变更公告只写新基准自 2026-07-27 起生效，"
      "**没有写明旧版本结束日期**；进一步获取成本较高而预期收益仅是确认一个边界。\n")
    A("> 该字段保持 `null`，**不得推断为 2026-07-26**。\n")
    A("---\n")
    A("## 4. P3 的准确含义\n")
    A("**P3 表示「当前不值得优先投入」，不是「永远无法解决」。**\n")
    A("### 4.1 当前 P3 的实际判定\n")
    A("7 只基金**目前全部**属于同一类：\n")
    A("| 现状分类 | 含义 | 基金 |")
    A("| --- | --- | --- |")
    A("| **尚未确认可执行路径** | 仅确认了页面可访问或存在技术障碍"
      "（iframe 动态加载、接口未开放、站点失败、占位页、404），"
      "**没有任何人工操作路径的验证记录** | "
      "%s |" % "、".join("`%s`" % x for x in
                        P3_CATEGORY["尚未确认可执行路径"]))
    A("")
    A("### 4.2 四种必须区分的情形（理论上）\n")
    A("1. **当前没有确认可执行路径** —— 站点不可达、占位页、404，"
      "地址未定位。")
    A("2. **已确认存在人工路径但成本较高** —— 页面可见、公告可打开，"
      "仅无法自动化。（**本轮无一例达到此标准**）")
    A("3. **已有官方文件但需要人工复核** —— 文件已归档，"
      "问题在文本层或扫描件（`G006`，已判 true）。")
    A("4. **官方原文缺少所需字段，外部官方资料也不能代替原文** —— "
      "如 `G002` 的指数收益口径。")
    A("")
    A("### 4.3 为什么第 2 类本轮为空\n")
    A("把一只基金判为「已确认人工路径」，必须能指出：官方页面可访问、"
      "人工能看到并打开公告或法律文件入口、该入口能进入文件或下载流程。\n")
    A("本轮核验发现，G107/G110/G111/G112 的来源记录**只有**"
      "「页面可访问」与「iframe/接口受限」两类信息，"
      "**没有任何实际人工打开并进入下载流程的记录**。\n")
    A("按照证据标准，不能把「页面可访问」推断成「文件可下载」，"
      "也不能把「iframe 动态加载」推断成「公告必然可打开」，"
      "因此这四只一律判为 `false`，归入第 1 类。\n")
    A("> 这不等于永远无法取得；待人工实际验证入口可用后即可改判。\n")
    A("---\n")
    A("## 5. 本轮改判明细\n")
    A("| 缺口 | 基金 | 改判前 | 改判后 | 仅确认的事实 | 缺失证据 |")
    A("| --- | --- | --- | --- | --- | --- |")
    for gid in ("G107", "G110", "G111", "G112"):
        g = [x for x in gaps if x["gap_id"] == gid][0]
        prev = (g.get("previous_solvable_4303") or {}).get(
            "officially_solvable")
        A("| `%s` | %s | `%s` | **`%s`** | %s | %s |"
          % (gid, g["fund_code"], prev, g["officially_solvable"],
             g["official_source_available"][:34] + "…",
             "；".join(g.get("missing_evidence") or [])))
    A("")
    A("---\n")
    A("## 6. 边界声明\n")
    A("- 本阶段**只收紧可解决性判定**，未开始任何新一轮数据抓取。")
    A("- **没有**编造人工浏览器操作记录。")
    A("- **没有**把页面可访问推断成文件可下载。")
    A("- **没有**把 iframe 动态加载推断成公告必然可打开。")
    A("- **没有**把产品页展示基准推断成法律文件入口可用。")
    A("- **没有**把第三方资料升级为官方证据。")
    A("- **没有**修改 G001-G007、G108、G109、G113 的判定。")
    A("- **没有**调整任何优先级。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    changed = apply_demote(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    write_priority_md(gaps)
    t = sum(1 for g in gaps if g["officially_solvable"])
    print("changed:", changed)
    print("solvable=true:", t, "| false:", len(gaps) - t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
