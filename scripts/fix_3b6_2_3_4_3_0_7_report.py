"""阶段3B-6.2.3.4.3.0.7 最终交付文档一致性修复。

只重建 priority_recommendation.md，使其反映当前 JSON 的真实状态。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports" / "evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "ca5ab74f268e60c8aaddcf23a145226b03927f46"
PHASE = "3B-6.2.3.4.3.0.7"

TOP3 = [
    {"rank": 1, "gap_id": "G001", "fund_code": "001938",
     "title": "完整新旧基准公式缺失", "priority": "P0",
     "why": "001938 **没有取得完整基金合同或招募说明书**，"
            "已归档的 2 份文件一份是基准变更公告、"
            "另一份经核为增加 T 类基金份额的修订公告，"
            "均不含变更前后的完整基准公式，无法复现该基金完整基准。",
     "action": "在中欧基金官网产品页定位法律法规文件入口，"
               "实际下载**完整基金合同与招募说明书**（当前均未取得）。",
     "prohibition": "不得根据「中证500变更为中证800」推断完整公式或权重；"
                    "不得把 T 类份额修订公告当作完整基金合同。"},
    {"rank": 2, "gap_id": "G002", "fund_code": "050002",
     "title": "指数代码与收益口径未知", "priority": "P1",
     "why": "合同原文为 95% 沪深300指数 + 5% 银行同业存款利率，"
            "权重与成分结构已确认；"
            "但指数代码与价格/全收益口径仍未知。",
     "action": "研究指数编制机构官方资料，并与合同原文证据分层记录。",
     "prohibition": "不得擅自把价格指数或全收益指数认定为合同指定口径。"},
    {"rank": 3, "gap_id": "G004", "fund_code": "161005",
     "title": "历史基准变更生效日期未知", "priority": "P1",
     "why": "已有两个完整基准版本与官方变更公告，但该 34 份文件"
            "**全部来自巨潮资讯网（L2 官方披露渠道），不是富国基金管理人"
            "官网 L1**；**已归档公告未写明生效日期**，"
            "生效日期仍为 null。",
     "action": "检查富国基金**管理人官网**是否另有含生效日期的公告或"
               "合同修订文件；当前仅使用了巨潮 L2 渠道。",
     "prohibition": "不得使用公告发布日期代替生效日期；"
                    "不得把巨潮资讯网 L2 写成管理人官网 L1。"},
]

PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}


def build(gaps):
    s = {}
    for g in gaps:
        s[g["priority"]] = s.get(g["priority"], 0) + 1
    return {
        "dist": s,
        "solvable_true": sum(1 for g in gaps if g["officially_solvable"]),
        "path_verified": sum(1 for g in gaps if g.get("manual_path_verified")),
        "review_path": sum(1 for g in gaps
                           if g.get("manual_review_path_available")),
        "review_done": sum(1 for g in gaps
                           if g.get("manual_review_completed")),
        "p3": [g for g in gaps if g["priority"] == "P3"],
    }


def write_md(gaps):
    st = build(gaps)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    L = []
    A = L.append
    A("# 阶段%s 下一步优先级推荐" % PHASE)
    A("")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s" % now)
    A("")
    A("> 本版依据当前 `evidence_gap_register.json` 重新生成，")
    A("> 前三项顺序保持不变：001938 → 050002 → 161005。")
    A("> **未调整任何优先级。**")
    A("")
    A("---")
    A("")
    A("## 1. 优先级分布（由明细动态复算）")
    A("")
    A("| 优先级 | 定义 | 数量 |")
    A("| --- | --- | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| **%s** | %s | %d |"
          % (k, PRIORITY_DEF[k], st["dist"].get(k, 0)))
    A("")
    A("| 合计 | %d |" % len(gaps))
    A("| --- | ---: |")
    A("")
    A("---")
    A("")
    A("## 2. 下一阶段最优先解决的 3 个问题")
    A("")
    for t in TOP3:
        A("### 第%d优先：%s（%s，%s）" % (t["rank"], t["title"],
                                        t["fund_code"], t["priority"]))
        A("")
        A("- **缺口 ID**：`%s`" % t["gap_id"])
        A("- **为什么最优先**：%s" % t["why"])
        A("- **具体动作**：%s" % t["action"])
        A("- **禁止事项**：%s" % t["prohibition"])
        A("")
    A("---")
    A("")
    A("## 3. 可解决性现状")
    A("")
    A("| 统计项 | 值 |")
    A("| --- | ---: |")
    A("| `officially_solvable=true` | **%d** |" % st["solvable_true"])
    A("| `manual_path_verified=true` | **%d** |" % st["path_verified"])
    A("| `manual_review_path_available=true` | **%d** |" % st["review_path"])
    A("| `manual_review_completed=true` | **%d** |" % st["review_done"])
    A("")
    A("> `officially_solvable=true` 只表示「存在可执行的补齐路径」，")
    A("> **不等于缺口已解决**；`manual_path_verified=false` 表示")
    A("> 目标文件的官方获取路径尚未经过实际验证。")
    A("")
    A("---")
    A("")
    A("## 4. 519066 的位置")
    A("")
    A("`519066` 旧基准版本结束日期（`G003`）**仍登记为 P1**，")
    A("未标已解决、未降级，仅因成本收益比不列入前三项。")
    A("")
    A("> 该字段保持 `null`，**不得推断为 2026-07-26**。")
    A("")
    A("---")
    A("")
    A("## 5. P3 的准确含义")
    A("")
    A("**P3 表示「当前不值得优先投入」，不是「永远无法解决」。**")
    A("")
    A("当前 P3 共 **%d 条**，全部属于「尚未确认可执行路径」："
      % len(st["p3"]))
    A("仅确认了页面可访问或存在技术障碍（iframe 动态加载、接口未开放、")
    A("站点失败、占位页、404），**没有任何人工操作路径的验证记录**。")
    A("")
    A("| 缺口 | 基金 |")
    A("| --- | --- |")
    for g in st["p3"]:
        A("| `%s` | %s |" % (g["gap_id"], g["fund_code"]))
    A("")
    A("> 待人工实际验证入口可用后即可改判。")
    A("")
    A("---")
    A("")
    A("## 6. 扫描件人工复核状态")
    A("")
    A("`G006`：**15 份文件的人工复核仍全部 pending**，")
    A("`manual_review_completed=false`，一份都没有完成。")
    A("复核路径存在（`manual_review_path_available=true`），")
    A("但「可复核」不等于「已复核」。")
    A("")
    A("---")
    A("")
    A("## 7. 边界声明")
    A("")
    A("- 本阶段**只做交付文档一致性修复**，未重新抓取任何文件。")
    A("- **没有**把理论上可能取得写成已经验证可取得。")
    A("- **没有**把巨潮资讯网 L2 写成管理人官网 L1。")
    A("- **没有**把公告发布日期当作基准生效日期。")
    A("- **没有**对历史未知字段擅自补值。")
    A("- **没有**调整任何优先级。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return st


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    st = write_md(doc["gaps"])
    print("dist:", st["dist"])
    print("solvable=true:", st["solvable_true"],
          "| path_verified:", st["path_verified"],
          "| review_path:", st["review_path"],
          "| review_done:", st["review_done"])
    print("P3:", len(st["p3"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
