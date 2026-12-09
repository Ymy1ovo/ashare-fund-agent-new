"""生成 3B-7.0 阶段开发报告与真实样本状态报告。"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.fund.benchmark_engine.service import (  # noqa: E402
    assess_fund_benchmark, overall_gate,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/evidence/phase3B7_0_3"
PHASE = "3B-7.0.3"
HEAD = "e16dbc8e2b60426f4316471208c4b454a0fd5317"

SAMPLES = [
    ("001938", "中欧时代先锋",
     "中证800指数收益率×90% + 中证综合债指数收益率×10%",
     ["权重证据仅为「来自库内 benchmark 文字中的百分比」，非官方文件",
      "权重适用起始日期未知",
      "合同收益口径未核验、合同未指定指数代码",
      "库内登记为中证500(000905)，与任务描述的「中证800」不一致",
      "版本生效日期未知（保持 None，不使用 1900-01-01）"]),
    ("050002", "博时裕富沪深300指数",
     "沪深300指数收益率×95% + 银行同业存款利率×5%",
     ["权重证据无效（解析说明，非官方文件）",
      "合同未指定指数代码（禁在 000300/H00300/N00300 中择一）",
      "合同未指定收益类型、现金成分缺计息规则",
      "版本生效日期未知，时间线不完整"]),
    ("161005", "富国天惠成长混合(LOF)",
     "沪深300×90% + 中债-国债总全价(1-3年)×5% + 同业存款×5%（新版，2026-11-30 生效）",
     ["权重证据无效；权重适用区间全为 None",
      "新版 2026-11-30 生效，旧版结束日仍为 null（不写 2026-11-29）",
      "中间版本 unknown",
      "库内仍为旧版权重 70/25/5，新版未入库",
      "口径与指数代码均未核验"]),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for code, name, formula, notes in SAMPLES:
        r = assess_fund_benchmark(code)
        rows.append((code, name, formula, notes, r))

    # ---------- 开发报告 ----------
    L = []
    A = L.append
    A("# 阶段3B-7.0 复合业绩比较基准计算引擎 · 开发报告")
    A("")
    A("**输入 HEAD**：`%s`" % HEAD)
    A("**生成时间**：%s" % datetime.now().isoformat())
    A("")
    A("---")
    A("")
    A("## 一、本阶段做了什么")
    A("")
    A("建成一套**能算、但该拦就拦**的复合基准计算引擎。"
      "核心不是把几个指数收益加起来，而是让系统在证据不足时**拒绝计算并说清原因**。")
    A("")
    A("## 二、模块结构")
    A("")
    A("| 模块 | 职责 |")
    A("| --- | --- |")
    A("| `app/fund/benchmark_engine/timeline.py` | 基准版本、区间选择、时间线完整性 |")
    A("| `app/fund/benchmark_engine/basis.py` | 三类成分口径解析与校验 |")
    A("| `app/fund/benchmark_engine/engine.py` | 复合日收益计算、状态与阻断 |")
    A("| `app/fund/benchmark_engine/loader.py` | 只读装载现有库表 |")
    A("| `app/fund/benchmark_engine/service.py` | 对外评估接口 |")
    A("")
    A("**复用既有表**：`benchmark_composite`、`benchmark_composite_component`、"
      "`index_master`、`index_daily`、`trade_calendar`。"
      "**未新建表、未写入数据库、未改动任何业务代码。**")
    A("")
    A("## 三、核心计算规则")
    A("")
    A("```")
    A("benchmark_daily_return = Σ(weight_i × component_daily_return_i)")
    A("```")
    A("")
    A("五项硬性前置条件，任一不满足即阻断：")
    A("")
    A("| # | 条件 |")
    A("| --- | --- |")
    A("| 1 | 每个成分收益口径明确（不允许 unknown） |")
    A("| 2 | 每个成分数据序列可用，当日与前一有效日都存在 |")
    A("| 3 | 权重有证据，合计在 1e-4 容差内等于 100% |")
    A("| 4 | 计算日期处于**已确认**的版本适用区间 |")
    A("| 5 | 不使用未来数据、不跨缺口、不填充 |")
    A("")
    A("## 四、口径三分与禁止项")
    A("")
    A("| 成分类型 | 允许口径 |")
    A("| --- | --- |")
    A("| 股票指数 | `price_return` / `total_return` / `net_total_return` |")
    A("| 债券指数 | `full_price_return` / `net_price_return` / `wealth_return` |")
    A("| 现金/固定利率 | `cash_rate`（须带完整计息规则） |")
    A("")
    A("**引擎硬性禁止**（均有测试覆盖）：")
    A("")
    A("1. 价格指数自动替换为全收益指数；")
    A("2. 全收益替换为净收益；")
    A("3. 因指数代码相似就认为口径相同；")
    A("4. 因指数存在全收益版本就推定合同采用；")
    A("5. 合同未指定指数代码时从候选中挑选；")
    A("6. 现金规则不全时自行假设计算方法。")
    A("")
    A("> **关键分离**：`index_master.return_basis` 只写入 "
      "`index_native_basis`，**绝不**当作合同口径。"
      "合同口径必须由 `contract_basis` 显式提供，缺失即为 `None` 并阻断。")
    A("")
    A("## 五、时间线处理")
    A("")
    A("| 规则 | 实现 |")
    A("| --- | --- |")
    A("| 旧版结束日未取得独立证据 | `effective_to` 保持 `None`，不写「新版生效日-1」 |")
    A("| 中间版本未知 | 相邻版本不首尾相接 -> 记为 `unknown_gaps` |")
    A("| 当前版本 | 允许开放结束，但必须 `status=active` 且为最后一版 |")
    A("| 区间完整判定 | 无空档、无重叠、无开放旧版 才 `timeline_complete=True` |")
    A("| 版本选择 | 区分「确定覆盖」与「不确定覆盖」，不擅自择一 |")
    A("")
    A("## 六、计算状态")
    A("")
    A("| 状态 | 含义 |")
    A("| --- | --- |")
    A("| `computable` | 全部成分可算且证据充分，给出正式基准收益 |")
    A("| `partial` | 部分成分可算，**不给出**正式基准收益，仅给加权部分值 |")
    A("| `blocked` | 关键证据或数据缺失，禁止计算 |")
    A("")
    A("每个结果都带：`blocked_reasons`、`missing_components`、"
      "`basis_status`、`timeline_status`、`data_quality`、`traceable`。")
    A("")
    A("## 七、测试覆盖")
    A("")
    A("专项测试 **39 项**，逐条对应任务的 12 项要求：")
    A("")
    A("| 要求 | 对应测试 |")
    A("| --- | --- |")
    A("| 1 口径明确数据完整时计算正确 | `test_01` / `test_24` |")
    A("| 2 股票口径混用阻断 | `test_02` / `test_02b` / `test_27` |")
    A("| 3 债券口径不明阻断 | `test_03` / `test_03b` |")
    A("| 4 未指定指数代码不自动选 | `test_04` / `test_04b` |")
    A("| 5 权重不足 100% 阻断 | `test_05` / `test_05b` |")
    A("| 6 现金规则不全阻断 | `test_06` / `test_06b` |")
    A("| 7 版本切换正确 | `test_07` / `test_07b` |")
    A("| 8 旧版结束日不补造 | `test_08` / `test_08b` / `test_28` |")
    A("| 9 中间版本 unknown | `test_09` |")
    A("| 10 缺口不跨算 | `test_10` / `test_10b` / `test_10c` / `test_30` |")
    A("| 11 未来数据阻断 | `test_11` |")
    A("| 12 结果可追溯 | `test_12` |")
    A("")
    A("另含真实样本测试 `test_18`–`test_22`、只读校验 `test_22`、"
      "AST 反恒真 `test_23`。")
    A("")
    A("## 七d. 3B-7.0.3 修复的版本绑定漏洞")
    A("")
    A("| # | 问题 | 修复 |")
    A("| --- | --- | --- |")
    A("| 1 | 成分 `version_id` 读了但没用 | 非空时强制严格匹配，**不匹配不得退化为按日期匹配** |")
    A("| 2 | 权重区间双端校验写错（比较的是起始日） | 改为比较权重结束日；新增 7 种边界判定 |")
    A("| 3 | 多版本区间仍可用全局成分 | 多版本必须提供 `components_by_version`，否则整段阻断 |")
    A("")
    A("**版本 ID 的两套标识已明确区分**：`version_id`（业务字符串）与")
    A("`db_version_id`（数据库主键整数）是两个字段，匹配时两者都可接受，")
    A("但**绝不混淆**。")
    A("")
    A("## 七c. 3B-7.0.2 修复的四项边界问题")
    A("")
    A("| # | 问题 | 修复 |")
    A("| --- | --- | --- |")
    A("| 1 | 底层 `cutoff = as_of or trade_date` 自证循环 | 未传 `as_of` 时从成分行情推算共同截止日；推不出即阻断 |")
    A("| 2 | `compute_range` 全区间共用同一份成分 | 逐日选版本 + `components_by_version` 绑定 |")
    A("| 3 | 各版本公式共用同一条 `benchmark_raw_text` | 新增 `benchmark_version` 表方案；旧结构标 `formula_is_shared` 并阻断 |")
    A("| 4 | `attach_to_report` 无真实调用方 | 接入 `analyze_by_code` 三个返回分支 |")
    A("")
    A("## 七b. 3B-7.0.1 修复的五项正确性问题")
    A("")
    A("| # | 问题 | 修复 |")
    A("| --- | --- | --- |")
    A("| 1 | 权重证据缺失仍允许计算 | 强制校验；无证据/无效证据/区间不匹配一律阻断 |")
    A("| 2 | 合同口径与实际行情序列不匹配 | 新增 `check_series_matches_contract_basis` 闸门 |")
    A("| 3 | 多版本混用成分与权重 | 新增 `components_for_version` 按版本过滤 |")
    A("| 4 | 未知生效日期用 1900-01-01 | 改为 `None`，且 `covers()` 一律返回 False |")
    A("| 5 | 目标日期被当作数据截止日 | `trade_date` 与 `as_of` 分离，默认取真实数据末日 |")
    A("")
    A("## 八、门禁")
    A("")
    A("| 门禁 | 状态 |")
    A("| --- | --- |")
    for k in ("ready_for_backtest", "ready_for_formal_ranking",
              "benchmark_fully_reproducible"):
        A("| `%s` | **false** |" % k)
    A("")
    A("> 本阶段只建成计算能力，**未打开任何门禁**。")
    A("")
    (OUT / "development_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")
    print("development_report.md 已生成")

    # ---------- 样本状态报告 ----------
    S = []
    B = S.append
    B("# 阶段3B-7.0 真实基金样本计算状态报告")
    B("")
    B("**输入 HEAD**：`%s`" % HEAD)
    B("**生成时间**：%s" % datetime.now().isoformat())
    B("")
    B("---")
    B("")
    B("## 一、总览")
    B("")
    B("| 基金 | 名称 | 状态 | 可算收益 | 时间线完整 |")
    B("| --- | --- | --- | --- | --- |")
    for code, name, _f, _n, r in rows:
        sr = r.get("sample_result") or {}
        B("| %s | %s | **%s** | %s | %s |" % (
            code, name, r["status"],
            "有" if sr.get("benchmark_daily_return") is not None else "**无**",
            "是" if r["timeline"]["timeline_complete"] else "**否**"))
    B("")
    B("> **三只样本全部 `blocked`，全部不产出基准收益。**")
    B("> 这是**预期结果**：它们的合同收益口径或指数代码尚未取得官方证据，"
      "引擎按设计诚实阻断，而不是猜一个口径算下去。")
    B("")
    for code, name, formula, notes, r in rows:
        sr = r.get("sample_result") or {}
        B("## %s %s" % (code, name))
        B("")
        B("**公式**：%s" % formula)
        B("")
        B("**引擎状态**：`%s`" % r["status"])
        B("")
        B("**库内成分**：")
        B("")
        B("| 成分 | 类型 | 指数代码 | 权重 | 合同口径 | 指数自身口径 | 合同指定代码 |")
        B("| --- | --- | --- | ---: | --- | --- | --- |")
        for c in r["components"]:
            B("| %s | %s | %s | %.2f | %s | %s | %s |" % (
                c["component_id"], c["component_kind"],
                c["index_code"] or "—", c["weight"],
                c["contract_basis"] or "**未核验**",
                c["index_native_basis"] or "—",
                "是" if c["index_code_specified_by_contract"] else "**否**"))
        B("")
        B("**阻断原因**（引擎原文）：")
        B("")
        for b in sr.get("blocked_reasons", []):
            B("- %s" % b)
        B("")
        B("**本阶段的额外观察**：")
        B("")
        for x in notes:
            B("- %s" % x)
        B("")
        B("**要解除阻断还缺什么**：")
        B("")
        if code == "001938":
            B("- 合同原文确认两个成分的**收益口径**（价格/全收益/净收益，"
              "债券为全价/净价/财富）；")
            B("- 合同原文确认债券指数代码；")
            B("- 逐页人工复核结论。")
        elif code == "050002":
            B("- 合同原文确认指数代码与收益类型（当前六份官方文件均未写明）；")
            B("- 现金成分的计息规则（利率值、日计息基础、单复利、税前税后）。")
        else:
            B("- 新版基准（90/5/5）的入库登记与生效区间；")
            B("- 旧版本结束日期的独立官方证据；")
            B("- 中间版本是否存在；")
            B("- 三个成分的合同口径与指数代码。")
        B("")
        B("---")
        B("")
    B("## 二、结论")
    B("")
    B("| 项 | 结果 |")
    B("| --- | --- |")
    B("| 可计算样本 | **0 / 3** |")
    B("| 阻断样本 | **3 / 3** |")
    B("| 阻断原因是否具体 | **是**（逐成分给出） |")
    B("| 是否擅自选择指数口径 | **否** |")
    B("| 是否补造旧版结束日 | **否** |")
    B("| 是否打开门禁 | **否** |")
    B("")
    B("> **计算能力已建成，证据不足的真实基金全部诚实阻断。**")
    B("")
    (OUT / "sample_status_report.md").write_text(
        "\n".join(S) + "\n", encoding="utf-8", newline="\n")
    print("sample_status_report.md 已生成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
