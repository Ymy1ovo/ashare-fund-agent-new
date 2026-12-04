"""阶段3B-6.2.3.4.3.0.4 执行日志元数据与可解决性字段一致性修复。

本轮两件事：
1. 为三份日志补齐可核实的执行元数据（重新真实执行，不伪造旧时间）。
2. 拆清 manual_path_verified 与 manual_review_completed 两个字段的语义。
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"

INPUT_HEAD = "a46561527933fcdce3f4cc827f5de1a1d1faee80"
PHASE = "3B-6.2.3.4.3.0.4"

# 两个字段的严格定义（写入 JSON 与 Markdown）
PATH_FIELD_DEFS = {
    "manual_path_verified":
        "**官方浏览器获取路径是否已被实际验证跑通**。"
        "判 true 的证据是：曾经通过该官方路径真实取得过文件"
        "（有归档文件与成功获取记录为证）。"
        "该字段**只描述获取路径**，与文件内容是否已人工复核无关。",
    "manual_review_completed":
        "**已归档文件的人工内容复核是否已完成**。"
        "判 true 表示人工已经逐页看过并确认了条款内容；"
        "判 false 表示文件虽已归档，但内容复核尚未完成。"
        "该字段**只描述复核进度**，与获取路径是否可用无关。",
    "关系说明":
        "两者相互独立：路径已跑通（manual_path_verified=true）"
        "不代表内容已复核（manual_review_completed 可为 false）；"
        "反之亦然。此前只有一个 manual_path_verified 字段，"
        "容易让读者误以为 true 代表复核已完成，本轮拆分。",
}

# 逐条补齐两个字段
FIELD_FIX = {
    "G001": {
        "manual_path_verified": True,
        "manual_review_completed": False,
        "path_evidence":
            "已通过中欧基金官网真实取得 2 份官方文件"
            "（001938_benchmark_change_notice_01.pdf、"
            "001938_current_contract_01.pdf），"
            "portal: https://www.zofund.com/fundDetail/001938/index.html。"
            "**该路径已实际跑通**，但取得的是变更公告与 T 类份额公告，"
            "**不含变更前后的完整基准公式**，故仍需继续获取完整合同/招募说明书。",
        "review_scope_note":
            "manual_review_completed=false：已归档的 2 份文件尚未完成"
            "针对「完整基准公式」的人工内容复核确认。",
        "solvable_basis":
            "中欧基金官网（https://www.zofund.com/fundDetail/001938/index.html）"
            "的公告与法律文件入口**已实际跑通**：本阶段已通过该官网路径真实"
            "取得 2 份官方文件。同一路径下继续获取完整基金合同与招募说明书"
            "是已确认可执行的路径，故判 true。"
            "但已取得的 2 份文件不含变更前后完整基准公式，"
            "该缺口尚未解决，仍需继续获取。",
    },
    "G004": {
        "manual_path_verified": True,
        "manual_review_completed": False,
        "path_evidence":
            "已通过富国基金官方渠道真实取得 34 份官方文件"
            "（含基金合同、招募说明书与变更公告）。"
            "**该路径已实际跑通**，但已归档公告未写出变更生效日期。",
        "review_scope_note":
            "manual_review_completed=false：已归档 34 份文件中"
            "是否另含写明生效日期的文件，尚未完成人工逐份复核确认。",
        "solvable_basis":
            "富国基金官方渠道**已实际跑通**：本阶段已通过该渠道真实取得"
            "34 份官方文件，其中包含本基金变更公告。"
            "同一官方渠道下继续检索是否另有写明生效日期的公告或合同修订"
            "文件，是已确认可执行的路径，故判 true。"
            "但**已取得并已通读的变更公告本身未写生效日期**，"
            "继续检索不保证一定存在含生效日期的文件；"
            "不得用公告发布日期代替生效日期。",
    },
    "G006": {
        "manual_path_verified": True,
        "manual_review_completed": False,
        "path_evidence":
            "15 份文件均已归档为官方原始文件，人工逐页查看已归档 PDF "
            "本身即合规复核路径，不依赖任何外部获取。",
        "review_scope_note":
            "manual_review_completed=**false**：15 份文件的人工内容复核"
            "**仍全部为 pending**，一份都没有完成。",
        "solvable_basis":
            "15 份文件均已归档为官方原始文件，人工逐页查看已归档 PDF "
            "本身就是符合证据要求的复核路径，不依赖任何外部获取，故判 true。"
            "自动化文本提取不可用（环境无 OCR）不等于人工路径不可用。"
            "**注意：复核路径可执行 ≠ 复核已完成，15 份仍全部为待复核状态"
            "（manual_review_completed=false）。**",
    },
}


# 其余记录的两个字段也要明确，避免只有三条有值
def fill_others(gaps):
    """为所有非三条例记录补齐两个字段，保持语义一致。"""
    for g in gaps:
        if g["gap_id"] in FIELD_FIX:
            continue
        # 未确认路径的记录：路径未验证，复核自然也未完成
        if g.get("manual_path_verified") is None:
            g["manual_path_verified"] = False
        if g.get("manual_review_completed") is None:
            g["manual_review_completed"] = False


def apply_fix(gaps):
    changed = []
    for g in gaps:
        gid = g["gap_id"]
        patch = FIELD_FIX.get(gid)
        if not patch:
            continue
        if not g.get("previous_fields_4304"):
            g["previous_fields_4304"] = {
                "officially_solvable": g.get("officially_solvable"),
                "manual_path_verified": g.get("manual_path_verified"),
                "solvable_basis": g.get("solvable_basis"),
            }
        g.update(patch)
        g["field_semantics_split"] = True
        changed.append(gid)
    fill_others(gaps)
    return changed


def write_gap_json(doc, gaps):
    doc["phase"] = PHASE
    doc["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    doc["input_head"] = INPUT_HEAD
    doc["manual_field_definitions"] = PATH_FIELD_DEFS
    doc["field_split_note"] = (
        "阶段3B-6.2.3.4.3.0.4：把原先含义含混的单一字段拆为两个——"
        "manual_path_verified（官方获取路径是否实际跑通）与 "
        "manual_review_completed（已归档文件人工内容复核是否完成）。"
        "两者相互独立，获取路径已跑通不代表复核已完成。")
    doc["gaps"] = gaps
    doc["gap_count"] = len(gaps)
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def write_gap_md(doc, gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.4 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本版拆分两个此前含义含混的字段：")
    A("> `manual_path_verified` 只描述**获取路径**，")
    A("> `manual_review_completed` 只描述**内容复核进度**，两者相互独立。\n")
    A("---\n")
    A("## 1. 字段语义定义\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in doc["field_semantics"].items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("## 2. 两个人工相关字段的定义与关系\n")
    A("| 字段 | 语义 |")
    A("| --- | --- |")
    for k, v in PATH_FIELD_DEFS.items():
        A("| `%s` | %s |" % (k, v))
    A("")
    A("---\n")
    A("## 3. 可解决性与人工字段一览\n")
    A("| ID | 基金 | 优先级 | 可解决 | 路径已验证 | 复核已完成 | 依据类型 |")
    A("| --- | --- | --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s | %s | `%s` |"
          % (g["gap_id"], g["fund_code"] or "全批", g["priority"],
             "是" if g["officially_solvable"] else "否",
             "是" if g.get("manual_path_verified") else "否",
             "是" if g.get("manual_review_completed") else "**否**",
             g.get("solvable_basis_type") or "—"))
    A("")
    A("> **注意**：`manual_path_verified` 为「是」只表示官方获取路径跑通过，")
    A("> **不代表**文件内容已人工复核。当前**没有任何一条**记录")
    A("> 的 `manual_review_completed` 为 true。\n")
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
        if g.get("solvable_basis"):
            A("- **可解决性依据**：%s" % g["solvable_basis"])
        if g.get("path_evidence"):
            A("- **路径验证证据**：%s" % g["path_evidence"])
        A("- **获取路径已验证**：%s"
          % ("是" if g.get("manual_path_verified") else "否"))
        A("- **内容复核已完成**：**%s**"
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
     "why": "当前只有局部要素变更证据，缺少完整基准公式，"
            "不能复现该基金完整基准。",
     "action": "中欧官网路径已跑通（已取得 2 份文件），"
               "继续在同一路径下获取完整基金合同与招募说明书。",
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
     "action": "富国官方渠道已跑通（已取得 34 份文件），"
               "继续检索是否另有写明生效日期的公告或合同修订文件。",
     "prohibition": "不得使用公告发布日期代替生效日期。"},
]

PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}


def write_priority_md(gaps):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0.4 下一步优先级推荐\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 前三项顺序不变：001938 → 050002 → 161005。")
    A("> 本版只补齐字段语义与日志元数据，**未调整任何优先级**。\n")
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
    A("## 3. 两条 true 的记录，路径已跑通但缺口未解决\n")
    A("`G001` 与 `G004` 判为 `officially_solvable=true`，依据是"
      "**官方获取路径已经实际跑通**，而非「官网可访问」这类推断：\n")
    A("| 缺口 | 已有获取记录 | 路径证据 | 缺口状态 |")
    A("| --- | --- | --- | --- |")
    for gid in ("G001", "G004"):
        g = [x for x in gaps if x["gap_id"] == gid][0]
        A("| `%s` | %s | %s | **未解决** |"
          % (gid, g["fund_code"],
             (g.get("path_evidence") or "")[:60] + "…"))
    A("")
    A("**关键区分**：")
    A("- `manual_path_verified=true` 表示**获取路径跑通过**；")
    A("- 但 `manual_review_completed=false`，"
      "且**缺口本身仍未解决**（`G001` 仍缺完整公式，"
      "`G004` 仍缺生效日期）。")
    A("- `officially_solvable=true` 只表示"
      "「存在可执行的补齐路径」，**不等于缺口已解决**。\n")
    A("---\n")
    A("## 4. 519066 与 G006 的位置\n")
    A("`519066` 旧版本结束日期（`G003`）仍登记为 **P1**，"
      "未标已解决、未降级，仅因成本收益比不列入前三项。\n")
    A("> 该字段保持 `null`，**不得推断为 2026-07-26**。\n")
    A("`G006`（扫描件复核）判 `true` 的依据是「人工查看已归档文件属于"
      "合规复核路径」，但 **15 份文件仍全部待复核**，"
      "`manual_review_completed=false`。\n")
    A("---\n")
    A("## 5. P3 的准确含义\n")
    A("**P3 表示「当前不值得优先投入」，不是「永远无法解决」。**\n")
    A("7 只基金目前全部属于「尚未确认可执行路径」：仅确认了页面可访问或"
      "存在技术障碍（iframe 动态加载、接口未开放、站点失败、占位页、404），"
      "**没有任何人工操作路径的验证记录**。\n")
    A("| 缺口 | 基金 |")
    A("| --- | --- |")
    for g in gaps:
        if g["priority"] == "P3":
            A("| `%s` | %s |" % (g["gap_id"], g["fund_code"]))
    A("")
    A("> 待人工实际验证入口可用后即可改判。\n")
    A("---\n")
    A("## 6. 边界声明\n")
    A("- 本阶段**只补齐字段语义与日志元数据**，未开始任何新一轮数据抓取。")
    A("- **没有**把官网首页可访问当作下载路径证据。")
    A("- **没有**把 iframe 存在或接口未开放当作下载路径证据。")
    A("- **没有**把「路径已跑通」写成「缺口已解决」。")
    A("- **没有**把「复核路径可执行」写成「复核已完成」。")
    A("- **没有**调整任何优先级。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 日志重生成
LOG_DIR = EVID / "logs"

REL_TESTS = [
    "tests/test_3b6_2_3_4_3_0_3_manual_path.py",
    "tests/test_3b6_2_3_4_3_0_2_solvable.py",
    "tests/test_3b6_2_3_4_3_0_1_gap_semantics.py",
    "tests/test_3b6_2_3_4_3_0_coverage.py",
    "tests/test_3b6_2_3_4_2_0_2_partial_change.py",
    "tests/test_3b6_2_3_4_2_0_1_benchmark_fix.py",
    "tests/test_3b6_2_3_4_2_0_evidence_collect.py",
    "tests/test_3b6_2_3_4_1_0_1_benchmark_dedup.py",
    "tests/test_3b6_2_3_4_1_0_benchmark_clause.py",
    "tests/test_3b6_2_3_4_0_contract_evidence.py",
    "tests/test_3b6_2_3_3_1_semantics_fix.py",
    "tests/test_3b6_2_3_3_tr_quality.py",
    "tests/test_3b6_2_3_3_1_1_report_consistency.py",
    "tests/test_3b6_2_3_2_2_0_publication_audit.py",
    "tests/test_3b6_2_3_2_2_0_1_semantics.py",
    "tests/test_3b6_2_3_2_2_0_2_padding_and_supersede.py",
    "tests/test_3b6_2_3_2_2_0_3_nonfinite_boundary.py",
    "tests/test_3b6_2_3_2_1_calendar.py",
    "tests/test_3b6_2_3_2_1_1_calendar_fix.py",
    "tests/test_3b6_2_3_2_1_2_calendar_full.py",
]


def git_head():
    return subprocess.run(
        [r"D:\software\Git\Git\cmd\git.exe", "rev-parse", "HEAD"],
        cwd=str(ROOT), capture_output=True, text=True).stdout.strip()


def run_and_log(args, out_name, labels):
    """真实执行 pytest 并写入含完整元数据的日志。"""
    head = git_head()
    cmd = "PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest " + " ".join(args)
    start = datetime.now().isoformat()
    p = subprocess.run(
        [str(ROOT / ".venv/Scripts/python.exe"), "-m", "pytest"] + args,
        cwd=str(ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace")
    end = datetime.now().isoformat()

    # 从输出解析统计，不硬编码
    import re
    summary_line = ""
    counts = {}
    for line in reversed(p.stdout.strip().splitlines()):
        if "passed" in line or "failed" in line or "error" in line:
            summary_line = line.strip()
            for n, k in re.findall(
                    r"(\d+)\s+(passed|failed|skipped|warnings?|errors?)",
                    summary_line):
                counts[k.rstrip("s")] = int(n)
            break
    # COLLECTED 必须来自实际输出；pytest 会在首行前可能有空行
    collected = ""
    for line in p.stdout.splitlines():
        st = line.strip()
        if st.startswith("collected ") and "items" in st:
            collected = st
            break
    if not collected:
        # 兜底：从最后统计行推算 collected = passed+failed+skipped+error
        total = (counts.get("passed", 0) + counts.get("failed", 0)
                 + counts.get("skipped", 0) + counts.get("error", 0))
        if total:
            collected = "collected %d items (derived from counts)" % total

    lines = [
        "=== COMMAND ===", cmd,
        "=== CWD ===", str(ROOT),
        "=== HEAD ===", head,
        "=== HEAD_SHORT ===", head[:12],
        "=== START ===", start,
        "=== END ===", end,
        "=== EXIT_CODE ===", str(p.returncode),
        "=== SUMMARY ===", summary_line,
        "=== COLLECTED ===", collected,
        "=== COUNTS ===",
        "  passed  = %s" % counts.get("passed", 0),
        "  failed  = %s" % counts.get("failed", 0),
        "  skipped = %s" % counts.get("skipped", 0),
        "  warning = %s" % counts.get("warning", counts.get("warnings", 0)),
        "  error   = %s" % counts.get("error", 0),
        "=== TEST_SCOPE ===",
    ]
    for lab in labels:
        lines.append("  " + lab)
    lines.append("")
    lines.append("=== FULL OUTPUT ===")
    lines.append(p.stdout)
    if p.stderr:
        lines += ["=== STDERR ===", p.stderr]
    (LOG_DIR / out_name).write_text(
        "\n".join(lines), encoding="utf-8", newline="\n")
    print("%-30s exit=%d  %s" % (out_name, p.returncode, summary_line))
    return p.returncode, counts


def main():
    doc = json.loads((EVID / "evidence_gap_register.json")
                     .read_text(encoding="utf-8"))
    gaps = doc["gaps"]
    changed = apply_fix(gaps)
    write_gap_json(doc, gaps)
    write_gap_md(doc, gaps)
    write_priority_md(gaps)
    print("field fixed:", changed)
    t = sum(1 for g in gaps if g["officially_solvable"])
    print("solvable true:", t, "| false:", len(gaps) - t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
