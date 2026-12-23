# 阶段 3B-38 P2 产品化（十五）：基金研究判断卡（不依赖持仓，Agent 决策辅助）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`c02ef2a628503ed967c8d23c2fd75aa8b0fb5ba0`（3B-37 已通过 Muse 独立验收）
- 范围：新增 `app/fund_research_workbench/decision_brief.py`（研究判断卡生成与 Markdown 渲染）、CLI `scripts/generate_fund_decision_brief.py`、只读 API `GET /api/fund-research/funds/{code}/decision`；页面 7 新增“研究判断卡”标签页，页面 13 导航与 API 清单同步；新增专项测试 `tests/test_3b38_decision_brief.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**基金研究判断卡已完成：把数据质量、核心指标证据等级、同类比较、费率证据与数据缺口收敛为“可进入常规研究 / 有条件研究 / 证据不足暂不下判断”三档研究判断，输出理由、风险限制、改变条件与结论边界；不依赖任何用户持仓；完整 pytest 5128 passed, 1 warning in 1498.42s (0:24:58)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 核心判断设计

- 判断只基于**历史数据完整性与证据等级**，不基于未来收益预测，不做正式排名；数据不足时明确输出 `insufficient_evidence`，不填 0、不编造结论。
- 三档研究判断：
  - `research_ready`：可进入常规研究（序列质量与核心指标证据齐备；仍受总体来源等级限制，置信度最高为 medium）。
  - `conditional_research`：有条件研究（存在缺口、回撤分段、波动不可年化、长期窗口缺失等明确限制，需先核查）。
  - `insufficient_evidence`：证据不足，暂不下判断（序列质量 D，或核心收益/回撤/货币收益证据同时缺失）。
- 置信度：`high / medium / low`，由总体数据质量、序列质量与高优先级限制共同决定；所有判断带 `key_reasons`、`risk_flags`、`what_would_change_judgment`、`boundary`。
- 与持仓完全解耦：判断卡不读取组合持仓，不包含 `portfolio`/`holdings` 字段；持仓仅影响个性化风险预警，不影响基金本体研究判断。

## 2. 变更内容

- `app/fund_research_workbench/decision_brief.py`：
  - `build_decision_brief(code, db_path, universe=None)`：只读上下文（`readonly_db_mode`）内复用 3B-5.5 `build_practical_report`，输出 `decision`（posture/posture_label/verdict/confidence/key_reasons/risk_flags/flag_counts/what_would_change_judgment/boundary）、`basic_info`、`data_quality`、`core_metrics`、`money_metrics`、`data_gaps`、`peer_context`、`share_cost`、`facts`、`conditional_judgements`、`cannot_prove_yet`、`limitations`。
  - `render_decision_brief_markdown(doc)` 与 `decision_to_json(doc)`：JSON/Markdown 字段一一对应；不可计算值显示 N/A，不填 0。
  - 风险标记覆盖：序列质量 B/C/D、来源第三方/未审计/缺失、近1年/近3年收益缺失、最大回撤分段/不可算、年化波动阻塞、缺口与异常标记、同类比较样本不足、费率证据不足、终止基金、连续性 cannot_verify。
  - `what_would_change_judgment`：按缺口/缺失项生成可操作的“什么条件下判断会改变”。
- `app/api/fund_research.py`：新增 `GET /api/fund-research/funds/{code}/decision`（可选 `include_markdown`）；6 位代码校验 400、缺失库/异常 503、不存在 404；成功响应合并 `_flags()`（`research_only=True`、`is_formal_advice=False`、三门禁 `gates`）；`API_ENDPOINTS` 同步为 14 个端点。
- `scripts/generate_fund_decision_brief.py`：CLI 输出 JSON/Markdown 或写到指定目录（拒绝覆盖，只读 DB）。
- `dashboard/pages/7_基金筛选与对比.py`：新增“研究判断卡”标签页，输入代码生成判断卡并支持下载 JSON/Markdown；不依赖持仓。
- `dashboard/pages/13_研究入口与使用指南.py`、`reports/non_technical_user_guide.md`：同步研究判断卡入口说明与 14 个端点清单。
- `app/fund_research_workbench/__init__.py`：导出判断卡 API 与常量。
- `tests/test_3b29_api_discovery_health.py`：端点发现断言同步为 14 个；新增 `tests/test_3b38_decision_brief.py`（4 项）。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-38 专项 + 入口/页面/API 关联测试（3B-38/3B-29/3B-27/3B-36/3B-13） | **22 passed, 1 warning in 36.69s**（exit 0） | `reports/evidence/phase3B38/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-38 + 既有 API/组合测试） | **521 passed, 1 warning in 81.57s (0:01:21)** | `reports/evidence/phase3B38/related_history.log` |
| 真实库只读冒烟（001938/000001/000509） | **001938 research_ready / 000001 conditional_research / 000509 research_ready / `db_unchanged=true` / 三门禁 False** | `reports/evidence/phase3B38/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5128 passed, 1 warning in 1498.42s (0:24:58)** | `reports/evidence/phase3B38/full_pytest.log` |

- 专项覆盖：三档判断（1200 天 ready / 800 天 conditional / 1 天 insufficient / 货币基金 ready）、无持仓依赖、JSON/Markdown 一致、非法代码与不存在状态、API 200/400/404/503、只读库 SHA256 不变、页面 7 静态内容、CLI 导出与拒绝覆盖。
- 真实库冒烟：001938 与 000509 为核心证据齐备的 `research_ready`（总体 B → 置信度 medium），000001 因序列 B/缺口/回撤分段/年化波动阻塞进入 `conditional_research`；三只基金均带 `research_only=True`、`is_formal_advice=False` 与三门禁 False。

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未改动 23:00 前瞻采集任务；未输出 8 个违禁买卖建议词。

## 5. 已知限制

1. 判断卡是**规则化证据判断**，不是收益预测或正式排名；三档判断反映证据充分性与限制，不代表基金未来表现。
2. 总体数据质量受第三方数据源等级上限约束（真实库来源多为 B），因此 `research_ready` 的置信度最高为 medium；如需更高置信度需回源官方合同/招募书/公告。
3. 持有期结构化规则仍缺官方材料，判断卡仅在限制中体现相关缺口，不从名称推断。
4. 与用户持仓无关；个性化集中度、目标偏离与回撤预警仍由页面 11 / 风险预警评估独立提供。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/decision_brief.py`
- 新增：`scripts/generate_fund_decision_brief.py`
- 新增：`tests/test_3b38_decision_brief.py`
- 修改：`app/fund_research_workbench/__init__.py`（导出判断卡 API）
- 修改：`app/api/fund_research.py`（新增 `/funds/{code}/decision`，`API_ENDPOINTS` 14 个）
- 修改：`dashboard/pages/7_基金筛选与对比.py`（新增研究判断卡标签页）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（导航说明与端点清单 14 个）
- 修改：`reports/non_technical_user_guide.md`（页面 7 说明）
- 修改：`tests/test_3b29_api_discovery_health.py`（端点数量/路径断言）
- 新增证据：`reports/evidence/phase3B38/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B38_decision_brief.md`；修改：`CHANGELOG.md`
