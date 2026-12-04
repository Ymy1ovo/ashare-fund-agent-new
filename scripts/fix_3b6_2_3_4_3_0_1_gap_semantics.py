"""阶段3B-6.2.3.4.3.0.1 证据缺口字段语义与优先级一致性修复。

只修缺口登记表字段语义与优先级推荐文档，不重跑审计、不抓取、不改历史证据。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "0b79f9f96e2eb44052e072670d4cf0c6f0988a9f"
PHASE = "3B-6.2.3.4.3.0.1"

# 字段语义定义（写入 JSON，供测试与读者核对）
FIELD_SEMANTICS = {
    "impact_on_reproduction":
        "该缺口对基准复现、历史时间线、收益评价或研究结论造成的实际影响",
    "official_source_available":
        "能否找到官方来源、具体来源是什么、该来源能证明什么、是否需要人工获取",
    "officially_solvable":
        "在只用官方来源且不降低证据标准的前提下，是否有可能补齐",
    "estimated_cost": "补齐所需的具体动作与成本量级",
    "priority_basis": "为何定在该优先级，须说明后果而非描述来源",
    "bias_risk": "补齐过程或历史时点可得性带来的偏差风险",
}

# 逐条重写：impact 讲后果，source 讲渠道与可证明性
GAP_FIX = {
    "G001": {
        "impact_on_reproduction":
            "缺少完整基准公式，无法计算该基金完整基准收益序列，"
            "该基金的基准复现与超额收益评价完全无法开展。",
        "official_source_available":
            "中欧基金官网产品页与公告页当前可访问，理论上存在完整基金合同"
            "与招募说明书；但需要人工逐个进入法律文件页并下载，"
            "本环境未取得自动化下载接口。",
        "officially_solvable": True,
        "estimated_cost":
            "需人工检索中欧官网法律文件页，定位并下载完整合同与招募说明书 PDF",
        "priority_basis":
            "基准公式是复现基准收益的必要输入；缺少完整公式则该基金基准"
            "无法计算，直接影响核心复现。",
        "bias_risk":
            "该基金成立于 2016 年后，历史文件可得性较好，幸存者偏差风险低",
    },
    "G002": {
        "impact_on_reproduction":
            "指数代码与价格/全收益口径未知，无法确定基准收益的计算方式，"
            "可能造成基准收益及超额收益评价的系统性偏差。",
        "official_source_available":
            "合同原文只有「沪深300指数」，没有指数代码，也没有标明价格或"
            "全收益口径；指数编制机构的官方编制方案可佐证口径，"
            "但属于合同之外的资料，不能冒充合同原文。",
        "officially_solvable": False,
        "estimated_cost":
            "可从指数编制机构官方文件取得口径说明，但无法凭此把合同原文"
            "缺失的口径补成合同条款；需分层记录两类证据",
        "priority_basis":
            "沪深300 指数代码市场通用（000300），但收益口径（价格/全收益）"
            "会显著影响长期收益差；缺少口径则基准收益可能有系统性偏差。",
        "bias_risk":
            "指数口径存在历史调整可能，需注意时点可得性",
    },
    "G003": {
        "impact_on_reproduction":
            "旧基准版本结束日期未知，历史版本边界不能完全确认，"
            "变更前后区间的样本归属在边界处不确定。",
        "official_source_available":
            "现有官方变更公告只写新基准自 2026-07-27 起生效，"
            "未写旧版本结束日期；暂未发现能够证明该结束日期的官方文件。",
        "officially_solvable": False,
        "estimated_cost":
            "需继续检索是否另有官方文件写明旧基准终止日；成本高且预期收益有限，"
            "即使补齐也只是把边界从推测变为确认",
        "priority_basis":
            "历史时间线需要明确的分段边界才能正确归属收益计算区间；"
            "结束日期缺失会导致边界附近样本归属不确定。",
        "bias_risk":
            "已按规则保持 null，未推断为 2026-07-26；无额外偏差风险",
    },
    "G004": {
        "impact_on_reproduction":
            "变更生效日期未知，无法确定新旧两个基准版本的准确适用区间，"
            "历史时间线无法闭合。",
        "official_source_available":
            "该基金已有完整双版本基准与官方变更公告，变更事实已证实；"
            "但公告未写生效日期。需继续检查富国基金官网公告区及合同修订"
            "文件，寻找明确写明生效日期的官方文件。",
        "officially_solvable": True,
        "estimated_cost":
            "需检索富国基金官网公告区，确认是否有含明确生效日期的公告或"
            "合同修订说明",
        "priority_basis":
            "该基金是唯一有完整双版本 + 公告证实的基金，只差生效日期；"
            "补齐后即可建立完整时间线，价值最高。",
        "bias_risk":
            "不得使用公告发布日期替代生效日期；除此以外无额外偏差风险",
    },
    "G005": {
        "impact_on_reproduction":
            "现金利率定义不明确，影响 5% 现金部分的精确收益计算，"
            "不影响基准公式结构。",
        "official_source_available":
            "数据库文本为「活期存款利率(税后)」，合同原文为"
            "「金融机构人民币活期存款基准利率（税后）」；两者是否等价需要"
            "央行或基金管理人的权威资料证明。",
        "officially_solvable": False,
        "estimated_cost":
            "需取得央行或管理人关于两种现金利率表述关系的权威定义文件，"
            "成本高且该文件未必存在",
        "priority_basis":
            "两者在多数年份收益接近，但基准利率市场化后可能出现差异；"
            "不影响基准公式结构，只影响 5% 部分的精确值。",
        "bias_risk": "无",
    },
    "G006": {
        "impact_on_reproduction":
            "扫描件未能提取文本条款，影响历史文件条款与版本变化的完整性判断；"
            "不影响当前基准公式复现。",
        "official_source_available":
            "这些文件已经归档，均为管理人官网或巨潮资讯网的官方原始文件，"
            "来源本身没有问题；问题在于文件为扫描件、文本层无法定位条款，"
            "环境无 OCR 组件，需要人工逐页看图确认。",
        "officially_solvable": False,
        "estimated_cost":
            "需人工逐页核对 15 份文件，无法自动化；成本高",
        "priority_basis":
            "这些文件是历史招募说明书与一般修订公告，不含当前基准公式；"
            "不影响当前基准复现，但影响历史版本完整性判断。",
        "bias_risk": "无",
    },
    "G007": {
        "impact_on_reproduction":
            "多只基金缺少基准生效日期与历史版本支持，无法建立这些基金的"
            "历史时间线，收益评价缺少时点依据。",
        "official_source_available":
            "部分管理人官网可能提供含生效日期的公告，但多数基金合同正文"
            "本身就不写生效日期；需逐只检查官网公告区，"
            "是否可取得不确定。",
        "officially_solvable": False,
        "estimated_cost":
            "需逐只检索管理人官网公告区，成本高；且多数合同正文不写生效日，"
            "存在检索后仍无结果的可能",
        "priority_basis":
            "生效日期是历史时间线的必要锚点；缺失则无法确定版本适用区间。",
        "bias_risk":
            "早期基金的历史公告可能已下线，存在幸存者偏差",
    },
}


# 7 只未取得官方文件基金：保留原有渠道检索结果与失败原因
FAILED_SOURCE = {
    "000051": "华夏基金官网公告内容在 iframe 内动态加载，未找到可编程下载"
              "接口；文件客观存在，需人工在浏览器中逐个打开公告下载",
    "001052": "华夏基金官网公告内容在 iframe 内动态加载，未找到可编程下载"
              "接口；文件客观存在，需人工在浏览器中逐个打开公告下载",
    "007300": "国联安基金站点连接失败，无法访问；需人工确认站点可用性后下载",
    "000478": "建信基金首页仅为占位页，产品页返回 404；需人工确认现有产品页"
              "路径后下载",
    "000961": "天弘基金产品页显示业绩比较基准，但法律文件接口未开放；"
              "文件客观存在，需人工在页面内下载",
    "001548": "天弘基金产品页显示业绩比较基准，但法律文件接口未开放；"
              "文件客观存在，需人工在页面内下载",
    "012344": "嘉实基金产品页需要内部 ID，按基金代码构造的 URL 均返回 404；"
              "需人工在产品页内定位真实链接",
}

# 依据 gap_id 映射（G107..G113 依次对应下面顺序）
FAILED_ORDER = ["000051", "007300", "000478", "000961",
                "001052", "001548", "012344"]

for _i, _code in enumerate(FAILED_ORDER):
    GAP_FIX["G%d" % (107 + _i)] = {
        "impact_on_reproduction":
            "未取得任何官方文件，该基金基准无法复现，"
            "也无法纳入统一基准比较。",
        "official_source_available": FAILED_SOURCE[_code],
        "officially_solvable": False,
        "estimated_cost":
            "需人工在浏览器中逐站打开公告页并下载，成本极高；"
            "本环境无法自动完成",
        "priority_basis":
            "管理人官网为动态渲染或未开放可编程接口，"
            "在不使用第三方转载的前提下无法自动化获取；"
            "强行推进只会降低证据标准。",
        "bias_risk":
            "场外基金官方文件长期可追溯，幸存者偏差风险低；"
            "检索失败不等于官方不存在",
    }


# ---------------------------------------------------------------- 应用修复
def apply_gap_fix(gaps):
    """按 gap_id 逐条替换语义字段，不改优先级与缺口事实。"""
    fixed, missing = [], []
    for g in gaps:
        gid = g["gap_id"]
        if gid not in GAP_FIX:
            missing.append(gid)
            continue
        patch = GAP_FIX[gid]
        # 幂等：首次修复时记录原始值，重复运行不覆盖
        if not g.get("previous_values"):
            g["previous_values"] = {k: g.get(k) for k in patch}
        for k, v in patch.items():
            g[k] = v
        g["field_semantics_fixed"] = True
        g["field_fix_note"] = (
            "修复前 impact_on_reproduction 与 official_source_available 内容颠倒；"
            "本轮按字段真实语义重新撰写，非机械交换字符串")
        fixed.append(gid)
    return fixed, missing


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["field_semantics"] = FIELD_SEMANTICS
    doc["field_fix_note"] = (
        "阶段3B-6.2.3.4.3.0.1 修复：impact_on_reproduction 与 "
        "official_source_available 两条记录内容颠倒，已按真实语义重写")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.1 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版修复字段语义颠倒：`impact_on_reproduction` 只写后果，")
    A("> `official_source_available` 只写来源渠道与可证明性。\n")
    A("---\n")
    A("## 1. 字段语义定义\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in FIELD_SEMANTICS.items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 2. 优先级分布\n")
    A("| 优先级 | 定义 | 数量 |")
    A("| --- | --- | ---: |")
    dist = {}
    for g in gaps:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    for k, v in PRIORITY_DEF.items():
        A("| **%s** | %s | **%d** |" % (k, v, dist.get(k, 0)))
    A("")
    A("| 缺口总数 | %d |" % len(gaps))
    A("| --- | ---: |")
    A("")
    A("---\n")
    A("## 3. 缺口明细\n")
    A("| ID | 基金 | 标题 | 优先级 | 官方可解决 |")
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
        A("- **能否官方解决**：%s"
          % ("是" if g["officially_solvable"] else "否"))
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}


# ---------------------------------------------------------------- 优先级文档
TOP3 = [
    {
        "rank": 1,
        "gap_id": "G001",
        "fund_code": "001938",
        "title": "完整新旧基准公式缺失",
        "priority": "P0",
        "why": "当前只有局部要素变更证据，缺少完整基准公式，"
               "不能复现该基金完整基准。",
        "action": "继续寻找中欧基金官方基金合同与招募说明书，"
                  "取得变更前后的完整公式与全部权重。",
        "prohibition": "不得根据「中证500变更为中证800」推断完整公式或权重。",
    },
    {
        "rank": 2,
        "gap_id": "G002",
        "fund_code": "050002",
        "title": "指数代码与收益口径未知",
        "priority": "P1",
        "why": "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
               "权重与成分结构已确认；指数代码与价格/全收益口径仍未知。",
        "action": "研究指数编制机构官方资料，并与合同原文证据分层记录。",
        "prohibition": "不得擅自把价格指数或全收益指数认定为合同指定口径。",
    },
    {
        "rank": 3,
        "gap_id": "G004",
        "fund_code": "161005",
        "title": "历史基准变更生效日期未知",
        "priority": "P1",
        "why": "已有两个不同的完整基准版本，已有官方变更公告与变更事实证据，"
               "目前只缺明确生效日期；补齐后即可闭合历史时间线。",
        "action": "检查富国基金官网公告区及合同修订文件，"
                  "寻找明确写明生效日期的官方公告。",
        "prohibition": "不得使用公告发布日期代替生效日期。",
    },
]


def write_priority_md(gaps, doc):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.1 下一步优先级推荐\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版统一了与阶段结论的推荐顺序：前三项为 001938、050002、161005。")
    A("> 519066 旧版本结束日期仍登记为 P1，但暂不列入前三项。\n")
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
    A("## 4. 不建议继续投入的方向\n")
    A("| 缺口 | 原因 |")
    A("| --- | --- |")
    for g in gaps:
        if g["priority"] == "P3":
            A("| `%s` %s | %s |"
              % (g["gap_id"], g["title"], g["priority_basis"][:70]))
    A("")
    A("> 这些方向并非无价值，而是在**不使用第三方转载、不降低证据标准**")
    A("> 的前提下，当前无法通过合理成本解决。\n")
    A("---\n")
    A("## 5. 边界声明\n")
    A("- 本阶段**只做报告语义修复**，未开始任何新一轮数据抓取。")
    A("- **没有**把第三方资料升级为官方证据。")
    A("- **没有**把文件发布日期当作基准生效日期。")
    A("- **没有**把局部变更要素当作完整基准版本。")
    A("- **没有**在没有新证据的情况下把 unknown 改成已解决。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    fixed, missing = apply_gap_fix(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    write_priority_md(gaps, doc)
    print("fixed:", len(fixed), "| missing:", missing)
    print("gap_count:", len(gaps))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
