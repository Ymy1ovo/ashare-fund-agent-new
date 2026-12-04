"""阶段3B-6.2.3.4.3.0.2 官方证据可解决性与获取成本语义校正。

只改 officially_solvable 的语义定义、对应记录与优先级措辞，
不重抓文件，不改覆盖矩阵、历史证据与数据库。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "8161bb3f0b5317d54d6c48e44c61938046e6488a"
PHASE = "3B-6.2.3.4.3.0.2"

# 新定义：是否存在"实际可执行且符合官方证据要求"的补齐路径
SOLVABLE_DEF = (
    "根据目前已经确认的来源路径和证据，是否存在一条实际可执行、"
    "符合官方证据要求的补齐路径。"
    "true = 已确认存在可执行的官方获取或人工复核路径，"
    "即使成本高、需浏览器人工操作也判 true；"
    "false = 目前没有确认可执行的官方获取路径，"
    "或现有官方材料本身不含所需信息，不得仅凭理论可能性判 true。"
    "获取成本高不等于不可解决；自动化接口不可用不等于人工路径不可用；"
    "第三方转载不得作为官方可解决依据；"
    "标 true 不代表该缺口已解决或证据已升级。"
)

# 判定依据枚举（写入每条记录，便于复核）
BASIS_TYPE = {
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

# 逐条修正：只改 officially_solvable / 依据 / 成本措辞
SOLVABLE_FIX = {
    # 维持 true（上轮已判，来源明确）
    "G001": {
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "中欧基金官网产品页与公告页当前可访问，公告与法律文件页可正常"
            "打开；自动化下载接口未取得，但人工进入法律文件页下载合同与"
            "招募说明书是已确认的可执行路径。",
    },
    "G002": {
        "officially_solvable": False,
        "solvable_basis_type": "material_lacks_information",
        "solvable_basis":
            "合同原文只有「沪深300指数」，既无指数代码也无价格/全收益口径。"
            "指数编制机构资料可佐证口径，但属于合同之外的资料，"
            "无法补齐合同原文本身缺失的字段，故无符合合同证据要求的路径。",
    },
    "G003": {
        "officially_solvable": False,
        "solvable_basis_type": "material_lacks_information",
        "solvable_basis":
            "现有官方变更公告未写旧版本结束日期。目前未发现任何官方文件"
            "包含该信息，理论上可能不存在这样的文件，"
            "因此不存在已确认的可执行获取路径。",
    },
    "G004": {
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "富国基金官网公告区可访问，且该基金变更事实已有官方公告证实；"
            "需人工进一步检查公告区与合同修订文件是否另有写明生效日期的"
            "文件。属于已确认的可执行检索路径。",
    },
    "G005": {
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "需要央行或管理人关于两种现金利率表述关系的权威定义文件，"
            "目前未确认存在这样的官方文件，无法确认可执行获取路径。",
    },
    # 本轮核心修正：G006 人工查看已归档官方扫描件 = 合规复核路径
    "G006": {
        "officially_solvable": True,
        "solvable_basis_type": "archived_file_manual_review",
        "solvable_basis":
            "15 份文件均已归档为官方原始文件，人工逐页查看已归档 PDF "
            "本身就是符合证据要求的复核路径，不依赖任何外部获取。"
            "自动化文本提取不可用（环境无 OCR）不等于人工路径不可用。"
            "**注意：人工复核尚未完成，15 份仍全部为待复核状态。**",
    },
    "G007": {
        "officially_solvable": False,
        "solvable_basis_type": "aggregate_not_fully_confirmed",
        "solvable_basis":
            "这是多基金汇总缺口，尚未逐只确认所有缺口都存在官方解决路径。"
            "false 仅表示当前尚未确认足以解决**整个汇总缺口**的官方路径，"
            "**不代表**所有基金都绝对不存在相关公告；"
            "已确认可能有官方公告的基金应列入待检索说明。",
    },
    # 7 只未取得文件：逐只按已记录路径判断，禁止机械翻转
    "G107": {   # 000051 华夏：iframe，已记录人工路径
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "华夏基金官网产品与公告页面可正常访问，公告在 iframe 内动态"
            "加载导致无可编程下载接口；但公告在浏览器中可见可打开，"
            "人工逐个打开并下载是已确认的可执行路径，成本高。",
    },
    "G108": {   # 007300 国联安：站点连接失败
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "国联安基金站点连接失败，本次未确认站点的任何可用访问路径，"
            "也无已记录的人工下载路径。理论上站点可能恢复，"
            "但不得把未验证的可能性写成已确认路径。",
    },
    "G109": {   # 000478 建信：占位页 + 404
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "建信基金首页仅为占位页，按基金代码构造的产品页均返回 404，"
            "尚未定位到真实可用的产品页或公告页地址，"
            "因此没有已确认的可执行获取路径。",
    },
    "G110": {   # 000961 天弘：页面可见，接口未开放
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "天弘基金产品页可正常访问并展示业绩比较基准，"
            "法律文件接口未开放导致无法自动化下载；"
            "但页面内可人工打开法律文件并下载，属已确认的可执行路径。",
    },
    "G111": {   # 001052 华夏：同 G107
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "与 000051 同站同结构，官网公告页可访问，iframe 内公告在浏览器中"
            "可见可打开；人工逐个下载为已确认的可执行路径，成本高。",
    },
    "G112": {   # 001548 天弘：同 G110
        "officially_solvable": True,
        "solvable_basis_type": "human_browser_path_confirmed",
        "solvable_basis":
            "天弘基金产品页可访问并展示业绩比较基准，法律文件接口未开放；"
            "页面内人工打开法律文件并下载属已确认的可执行路径。",
    },
    "G113": {   # 012344 嘉实：需内部 ID，全 404
        "officially_solvable": False,
        "solvable_basis_type": "no_confirmed_path",
        "solvable_basis":
            "嘉实基金产品页需内部 ID，按基金代码构造的 URL 全部返回 404，"
            "尚未定位到真实产品链接或文件下载地址，"
            "因此没有已确认的可执行获取路径。",
    },
}

# 成本措辞：true 的记录必须承认成本高，不得写成轻松可得
COST_NOTE = {
    "G001": "需人工进入中欧官网法律文件页逐个下载，无法自动化，成本较高",
    "G004": "需人工检索富国官网公告区并比对合同修订文件，成本中等偏高",
    "G006": "需人工逐页查看 15 份已归档 PDF，无法自动化，成本高",
    "G107": "需人工在浏览器中逐个打开公告并下载，无法自动化，成本极高",
    "G110": "需人工在页面内打开法律文件并下载，无法自动化，成本较高",
    "G111": "需人工在浏览器中逐个打开公告并下载，无法自动化，成本极高",
    "G112": "需人工在页面内打开法律文件并下载，无法自动化，成本较高",
}


PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}

# P3 现状分类：区分"没有路径"与"有路径但成本高"
P3_CATEGORY = {
    "已确认存在人工路径，成本极高": ["G107", "G111"],
    "已确认存在人工路径，成本较高": ["G110", "G112"],
    "尚未确认可执行路径": ["G108", "G109", "G113"],
}


def apply_fix(gaps):
    fixed = []
    for g in gaps:
        gid = g["gap_id"]
        patch = SOLVABLE_FIX.get(gid)
        if not patch:
            continue
        # 幂等：首次修复时记录原值
        if not g.get("previous_solvable"):
            g["previous_solvable"] = {
                "officially_solvable": g.get("officially_solvable"),
                "solvable_definition_previous":
                    "在只用官方来源且不降低证据标准的前提下，是否有可能补齐",
            }
        g["officially_solvable"] = patch["officially_solvable"]
        g["solvable_basis_type"] = patch["solvable_basis_type"]
        g["solvable_basis_type_definition"] = BASIS_TYPE[
            patch["solvable_basis_type"]]
        g["solvable_basis"] = patch["solvable_basis"]
        if gid in COST_NOTE:
            g["estimated_cost"] = COST_NOTE[gid]
        g["solvable_semantics_fixed"] = True
        fixed.append(gid)
    return fixed


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["field_semantics"]["officially_solvable"] = SOLVABLE_DEF
    doc["solvable_basis_types"] = BASIS_TYPE
    doc["solvable_fix_note"] = (
        "阶段3B-6.2.3.4.3.0.2：officially_solvable 重新定义为"
        "「是否存在实际可执行、符合官方证据要求的补齐路径」；"
        "获取成本高不等于不可解决，自动化接口不可用不等于人工路径不可用；"
        "标 true 不代表缺口已解决")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.2 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版校正 `officially_solvable` 语义：改为判断「是否存在"
      "实际可执行的官方补齐路径」，不再等同于「理论上可能」。\n")
    A("---\n")
    A("## 1. 字段语义定义\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in doc["field_semantics"].items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("### `officially_solvable` 判定规则\n")
    A("| 取值 | 含义 |")
    A("| --- | --- |")
    A("| **true** | 已确认存在可执行的官方获取或人工复核路径，"
      "**即使成本高、需浏览器人工操作** |")
    A("| **false** | 目前没有确认可执行的官方获取路径，"
      "或现有官方材料本身不含所需信息 |")
    A("")
    A("**必须区分的情形：**\n")
    for k, v in BASIS_TYPE.items():
        A("- `%s`：%s" % (k, v))
    A("")
    A("> 获取成本高 **不等于** 不可解决；自动化接口不可用 **不等于** "
      "人工路径不可用；")
    A("> 第三方转载 **不得** 作为官方可解决依据；"
      "标 true **不代表** 缺口已解决或证据已升级。\n")
    A("---\n")
    A("## 2. 可解决性一览\n")
    A("| ID | 基金 | 优先级 | 可解决 | 依据类型 |")
    A("| --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | `%s` |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             "是" if g["officially_solvable"] else "否",
             g.get("solvable_basis_type") or "—"))
    A("")
    A("| 统计 | 值 |")
    A("| --- | ---: |")
    t = sum(1 for g in gaps if g["officially_solvable"])
    A("| 可解决（true） | **%d** |" % t)
    A("| 不可解决（false） | **%d** |" % (len(gaps) - t))
    A("| 缺口总数 | **%d** |" % len(gaps))
    A("")
    A("---\n")
    A("## 3. 缺口明细\n")
    A("| ID | 基金 | 标题 | 优先级 | 可解决 |")
    A("| --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["title"],
             g["priority"], "是" if g["officially_solvable"] else "否"))
    A("")
    A("---\n")
    A("## 4. 逐项完整字段\n")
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
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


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


def write_priority_md(gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.2 下一步优先级推荐\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 前三项推荐顺序不变：001938 → 050002 → 161005。")
    A("> 本版只校正可解决性措辞，**未调整任何优先级**。\n")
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
    A("暂不列入前三项的理由：现有官方变更公告只写新基准自 2026-07-27 起生效，")
    A("**没有写明旧版本结束日期**；进一步获取证据的成本较高，"
      "而预期收益仅是确认一个边界，性价比不及其余三项。\n")
    A("> 该字段保持 `null`，**不得推断为 2026-07-26**。\n")
    A("---\n")
    A("## 4. P3 的准确含义\n")
    A("**P3 表示「当前不值得优先投入」，不是「永远无法解决」。**")
    A("这 7 只基金的实际状态并不相同，必须分开看：\n")
    A("| 现状分类 | 含义 | 基金 |")
    A("| --- | --- | --- |")
    cat_map = {
        "已确认存在人工路径，成本极高":
            "官网可访问、公告在 iframe 内可见可打开，"
            "但只能人工逐个下载；路径已确认，成本极高",
        "已确认存在人工路径，成本较高":
            "产品页可访问并展示基准，法律文件接口未开放，"
            "页面内可人工下载；路径已确认，成本较高",
        "尚未确认可执行路径":
            "站点连接失败、页面为占位页或需内部 ID 而全部 404，"
            "尚未定位到真实可用地址",
    }
    for k, items in P3_CATEGORY.items():
        A("| **%s** | %s | %s |"
          % (k, cat_map[k], "、".join("`%s`" % x for x in items)))
    A("")
    A("**四种必须区分的情形：**\n")
    A("1. **当前没有确认可执行路径** —— 站点不可达、占位页、404，"
      "地址尚未定位。")
    A("2. **已确认存在人工路径但成本较高** —— 页面可见、公告可打开，"
      "只是无法自动化。")
    A("3. **已有官方文件但需要人工复核** —— 文件已归档，"
      "问题在文本层或扫描件，需人工看图（`G006`）。")
    A("4. **官方原文缺少所需字段，外部官方资料也不能代替原文** —— "
      "如 `G002` 的指数收益口径。")
    A("")
    A("> 只有第 1 类才是「尚未确认路径」；第 2、3 类路径已确认，"
      "只是成本高或需人工，**不因此降为不可解决**。\n")
    A("---\n")
    A("## 5. 可解决性字段不再是「绝对不可能」的同义词\n")
    A("`officially_solvable` 本轮统一为：是否存在**实际可执行、"
      "符合官方证据要求**的补齐路径。\n")
    A("- 获取成本高 → **仍可为 true**（如 G107、G110、G111、G112）")
    A("- 自动化接口不可用 → **不影响 true**（人工浏览器路径可用即可）")
    A("- 现有官方材料不含所需信息 → **为 false**（如 G002、G003）")
    A("- 未确认任何可用地址 → **为 false**（如 G108、G109、G113）")
    A("")
    A("---\n")
    A("## 6. 边界声明\n")
    A("- 本阶段**只做可解决性语义校正**，未开始任何新一轮数据抓取。")
    A("- **没有**把第三方资料升级为官方证据。")
    A("- **没有**把文件发布日期当作基准生效日期。")
    A("- **没有**把局部变更要素当作完整基准版本。")
    A("- **没有**把待人工复核写成已完成（G006 的 15 份文件仍全部待复核）。")
    A("- **没有**因可解决性字段变化而调整任何优先级。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    fixed = apply_fix(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    write_priority_md(gaps)
    t = sum(1 for g in gaps if g["officially_solvable"])
    print("fixed:", len(fixed))
    print("solvable=true:", t, "| false:", len(gaps) - t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
