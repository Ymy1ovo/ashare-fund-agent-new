"""阶段3B-6.2.3.4.5.0.1 指数身份统计口径拆分与文档一致性修复。

把「指数身份映射已知」与「基金合同明确指定指数代码」拆成两个独立统计，
避免把官方指数库映射误算成合同指定。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
S5 = ROOT / "reports/evidence/phase3B6_2_3_4_5_0"

PHASE = "3B-6.2.3.4.5.0.1"
INPUT_HEAD = "921df8f6db0fb0a4bb06243a1f9d20219bdf0d9c"

# 三个互不等价的统计口径定义
STAT_DEFS = {
    "funds_with_index_identity_known":
        "基金基准所指向的指数名称与官方指数身份映射关系已得到足够证据确认。"
        "计算依据：benchmark_index_identity_known == true。"
        "**不代表基金合同指定了该代码。**",
    "funds_with_index_code_known":
        "基金官方合同或其他合规的基金官方原文**明确指定**了具体指数代码。"
        "计算依据：contract_specifies_index_code == true。"
        "**不得仅因官方指数库能建立名称与代码映射就计入。**",
    "funds_with_return_type_known":
        "基金官方原文明确指定了基准的收益口径（价格/全收益/净收益）。"
        "计算依据：benchmark_return_type_known == true。"
        "**不得把指数自身收益类型已知等同于合同指定口径已知。**",
}

# 合同层面的真实证据（只依据已归档原文，不新增推断）
CONTRACT_CODE_EVIDENCE = {
    "001938": {
        "contract_specifies_index_code": True,
        "basis": "现行基金合同 p52 原文直接给出指数代码 000906 / H11009",
        "evidence_file": "001938_contract_20261130.pdf",
        "evidence_page": 52,
        "source_level": "L1（基金合同原文）",
    },
    "050002": {
        "contract_specifies_index_code": False,
        "basis": "6 份官方文件原文均未出现任何指数代码"
                 "（000300/H00300/N00300 检索计数均为 0）",
        "evidence_file": None,
        "evidence_page": None,
        "source_level": "L1（基金合同+招募说明书原文，沉默）",
    },
}


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def dump(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8", newline="\n")


def apply_contract_field(funds):
    """按真实原文证据补齐 contract_specifies_index_code。

    只对已有 L1 原文依据的基金设置该字段；
    其他基金若原本无此字段则保持无字段，不虚构 true/false。
    """
    changed = []
    for f in funds:
        code = f["fund_code"]
        ev = CONTRACT_CODE_EVIDENCE.get(code)
        if not ev:
            continue
        before = f.get("contract_specifies_index_code", "(无字段)")
        f["contract_specifies_index_code"] = ev["contract_specifies_index_code"]
        f["contract_specifies_index_code_basis"] = ev["basis"]
        f["contract_specifies_index_code_source"] = {
            "evidence_file": ev["evidence_file"],
            "evidence_page": ev["evidence_page"],
            "source_level": ev["source_level"],
            "phase": "3B-6.2.3.4.5.0.1",
        }
        changed.append((code, before, ev["contract_specifies_index_code"]))
    return changed


def recompute_summary(funds, gp_summary):
    """三项统计严格按各自依据计算，互不串用。"""
    identity = sum(
        1 for f in funds if f.get("benchmark_index_identity_known") is True)
    code_known = sum(
        1 for f in funds
        if f.get("contract_specifies_index_code") is True)
    ret = sum(
        1 for f in funds if f.get("benchmark_return_type_known") is True)
    d = {}
    for f in funds:
        e = f.get("evidence_status")
        d[e] = d.get(e, 0) + 1
    s = {
        "total_funds": len(funds),
        "funds_with_official_documents": sum(
            1 for f in funds if f["official_documents_count"] > 0),
        "funds_without_official_documents": sum(
            1 for f in funds if f["official_documents_count"] == 0),
        "funds_with_effective_date": sum(
            1 for f in funds if f.get("effective_date_known")),
        "funds_with_historical_end_date": sum(
            1 for f in funds if f.get("historical_end_date_known")),
        "funds_with_change_notice": sum(
            1 for f in funds if f.get("official_change_notice_available")),
        "funds_requiring_manual_image_review": sum(
            1 for f in funds if f.get("image_manual_review_required")),
        "files_requiring_manual_image_review": sum(
            f.get("image_manual_review_count", 0) for f in funds),
        "files_manual_image_review_pending": sum(
            f.get("image_manual_review_pending", 0) for f in funds),
        "total_official_documents": sum(
            f["official_documents_count"] for f in funds),
        "total_canonical_versions": sum(
            f["canonical_version_count"] for f in funds),
        "funds_with_index_identity_known": identity,
        "funds_with_index_code_known": code_known,
        "funds_with_return_type_known": ret,
        "evidence_status_distribution": d,
        "total_unresolved_items": sum(
            len(f.get("unresolved_items") or []) for f in funds),
        "cash_field_definition":
            "cash_component_semantics_known：现金项是否存在及其构成语义是否已确认。"
            "true 表示已确认（含确认为「不存在」）；"
            "cash_rate_benchmark 为具体现金基准值，不存在时为 null。",
        "index_statistics_definitions": STAT_DEFS,
        "index_statistics_note": (
            "三项统计互不等价，禁止合并："
            "身份映射已知可由指数编制机构官方库确认；"
            "合同指定代码必须有基金官方原文；"
            "合同指定收益口径必须有基金官方原文。"
            "金额上 funds_with_index_identity_known >= "
            "funds_with_index_code_known >= funds_with_return_type_known。"),
    }
    for k in ("complete_official_formula", "partial_official_formula",
              "no_official_evidence", "manual_review_required",
              "third_party_only", "official_doc_no_clause"):
        s["funds_" + k] = d.get(k, 0)
    # 缺口统计沿用
    for k in ("total_gaps", "resolved_gaps", "active_gaps",
              "priority_distribution", "active_priority_distribution",
              "active_p0_count", "active_p1_count", "active_p2_count",
              "active_p3_count"):
        s[k] = gp_summary[k]
    s["gap_count"] = gp_summary["total_gaps"]
    s["resolved_gap_count"] = gp_summary["resolved_gaps"]
    s["active_gap_count"] = gp_summary["active_gaps"]
    for k in ("P0", "P1", "P2", "P3"):
        s["%s_count" % k.lower()] = gp_summary["priority_distribution"].get(k, 0)
    return s


def update_matrix_md(mx):
    """重写矩阵 MD 的全局统计段，三项分列。"""
    p = EVID / "fund_coverage_matrix.md"
    t = p.read_text(encoding="utf-8")
    s = mx["summary"]

    block = """## 1. 全局统计

| 统计项 | 值 |
| --- | ---: |
| 基金总数 | **%d** |
| 有官方文件基金数 | **%d** |
| 完整官方公式基金数 | **%d** |
| 部分公式基金数 | **%d** |
| 无官方证据基金数 | **%d** |
| 官方文件总数 | **%d** |
| 规范化版本总数 | **%d** |
| **指数身份映射已知基金数** | **%d** |
| **合同明确指定指数代码基金数** | **%d** |
| **收益口径已知基金数** | **%d** |
| 当前未解决缺口数 | **%d** |
| 已解决缺口数 | **%d** |
| 当前未解决 P0 数 | **%d** |
| 未解决事项总数 | **%d** |

### 1b. 三项指数统计的口径定义（互不等价）

| 统计项 | 定义 | 计算依据 |
| --- | --- | --- |
| **指数身份映射已知** | 基准所指指数名称与官方指数身份映射已获足够证据确认 | `benchmark_index_identity_known == true` |
| **合同明确指定指数代码** | 基金官方合同或其他合规官方原文**明确写出**具体指数代码 | `contract_specifies_index_code == true` |
| **收益口径已知** | 基金官方原文明确指定价格/全收益/净收益口径 | `benchmark_return_type_known == true` |

> **禁止合并。** 官方指数库能建立名称↔代码映射，**不等于**基金合同指定了该代码。
> 指数自身收益类型已知，**不等于**基金合同指定了收益口径。

""" % (
        s["total_funds"], s["funds_with_official_documents"],
        s["funds_complete_official_formula"],
        s["funds_partial_official_formula"],
        s["funds_no_official_evidence"],
        s["total_official_documents"], s["total_canonical_versions"],
        s["funds_with_index_identity_known"],
        s["funds_with_index_code_known"],
        s["funds_with_return_type_known"],
        s["active_gap_count"], s["resolved_gap_count"],
        s["active_p0_count"], s["total_unresolved_items"],
    )

    import re
    # 替换旧的全局统计段（到下一个 --- 或 ## 为止）
    pat = re.compile(r"## 1\. 全局统计\n.*?(?=\n---\n|\n## 2\.)", re.S)
    if pat.search(t):
        t = pat.sub(block, t, count=1)
    else:
        t = block + "\n---\n" + t
    p.write_text(t, encoding="utf-8", newline="\n")
    print("matrix md updated (3 stats separated)")


def update_priority_md():
    """G002 描述改写 + 下一项工作实际任务调整为 G004。"""
    p = EVID / "priority_recommendation.md"
    t = p.read_text(encoding="utf-8")
    t = t.replace(
        "**输入 HEAD**：`9f6322097ceb02c6ab57c4edee66a25948de9de2`",
        "**输入 HEAD**：`%s`" % INPUT_HEAD)

    G002_DESC = (
        "沪深300系列指数身份映射已由官方资料确认，"
        "但050002基金合同未指定具体指数代码，也未指定价格、全收益或净收益口径。"
        "**不能将指数身份映射推定为基金合同指定。**")

    # 替换 G002 在顺位说明里的描述
    if G002_DESC not in t:
        t = t.replace("## 3. 001938 已解决与未闭合",
                      "## 2b. G002 描述（阶段3B-6.2.3.4.5.0.1 更新）\n\n"
                      "- **缺口 ID**：`G002`\n"
                      "- **基金**：050002\n"
                      "- **优先级**：**P1（不变）**\n"
                      "- **状态**：**unresolved（不变）**\n\n"
                      + G002_DESC + "\n\n"
                      "---\n\n## 3. 001938 已解决与未闭合", 1)

    # 下一项实际可执行任务 -> G004
    ADJ = ("""
## 2c. 下一项实际可执行的证据获取任务

**G004 / 161005**：继续核查富国管理人官方渠道是否存在
**明确基准生效日期**的公告或合同修订文件。

> 这只是**工作顺序调整**，**不改变 G002、G004 的 P1 等级**。
> G002 身份映射已确认但合同未指定，实际可执行动作受限；
> G004 存在明确可执行的检索动作，故排在前面。
""")
    if "## 2c. 下一项实际可执行的证据获取任务" not in t:
        t = t.replace("---\n\n## 3. 001938 已解决与未闭合",
                      ADJ + "\n---\n\n## 3. 001938 已解决与未闭合", 1)
    p.write_text(t, encoding="utf-8", newline="\n")
    print("priority md updated")


def main():
    mx_path = EVID / "fund_coverage_matrix.json"
    gp_path = EVID / "evidence_gap_register.json"
    mx = load(mx_path)
    gp = load(gp_path)

    # 记录更新前
    prev = mx["summary"].get("funds_with_index_code_known")
    print("更新前 funds_with_index_code_known =", prev)

    changed = apply_contract_field(mx["funds"])
    for code, b, a in changed:
        print("  %s contract_specifies_index_code: %s -> %s" % (code, b, a))

    mx["summary"] = recompute_summary(mx["funds"], gp["summary"])
    mx["phase"] = PHASE
    mx["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    mx["input_head"] = INPUT_HEAD
    mx["stats_split_note"] = (
        "阶段3B-6.2.3.4.5.0.1：把「指数身份映射已知」与"
        "「基金合同明确指定指数代码」拆成两个独立统计。"
        "此前 funds_with_index_code_known 误用 "
        "benchmark_index_identity_known 计算，"
        "把 050002 计入合同代码已知，属统计语义错误。")

    s = mx["summary"]
    print("更新后: identity=%d code=%d return=%d"
          % (s["funds_with_index_identity_known"],
             s["funds_with_index_code_known"],
             s["funds_with_return_type_known"]))

    # 单调性校验
    assert (s["funds_with_index_identity_known"]
            >= s["funds_with_index_code_known"]
            >= s["funds_with_return_type_known"]), "统计单调性被破坏"

    dump(mx_path, mx)

    # G002 说明同步
    g2 = [g for g in gp["gaps"] if g["gap_id"] == "G002"][0]
    g2["stats_split_note"] = (
        "身份映射已知（benchmark_index_identity_known=true）；"
        "合同未指定代码（contract_specifies_index_code=false）；"
        "合同未指定收益口径（benchmark_return_type_known=false）。"
        "G002 仍 unresolved、P1。")
    gp["phase"] = PHASE
    gp["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    gp["input_head"] = INPUT_HEAD
    dump(gp_path, gp)

    update_matrix_md(mx)
    update_priority_md()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
