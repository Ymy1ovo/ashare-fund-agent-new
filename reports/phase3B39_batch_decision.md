# 阶段 3B-39 P2 产品化（十六）：同组多基金批量研究判断摘要（只读，不排名，不依赖持仓）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`5497d7bae6a002b9e7b23b71967d4470660fb22c`（3B-38 已通过 Muse 独立验收）
- 范围：新增 `app/fund_research_workbench/batch_decision.py`（同类组批量判断摘要生成与 Markdown 渲染）、CLI `scripts/generate_batch_decision_brief.py`、只读 API `POST /api/fund-research/decisions/batch`；页面 7“研究判断卡”标签页增加同组批量摘要；页面 13、用户指南与端点清单同步为 15 个端点；新增专项测试 `tests/test_3b39_batch_decision.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**同组多基金批量研究判断摘要已完成：仅允许同一可验证 `peer_key`，按输入代码顺序分组展示三档研究判断，输出每只基金的关键理由/风险限制/缺口/改变条件与组内共性限制、下一步核查；不按收益或评分排序、不生成正式排名、不依赖任何用户持仓；完整 pytest 5131 passed, 1 warning in 1860.95s (0:31:00)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 核心规则

- 输入 2～10 个 6 位基金/份额代码，格式非法、重复、超量均拒绝；不同请求代码解析到同一份额拒绝。
- 必须属于同一可验证 `peer_key` 同类组：跨组、unknown/缺失同类组、货币与净值型混选均返回 `not_comparable`；API 映射 400。
- 按输入顺序展示，**不按收益、评分或规模排序**；`ranking_generated=False`；不输出正式排名、资金分配或交易指令。
- 复用 3B-38 单基金判断卡：三档判断（`research_ready` / `conditional_research` / `insufficient_evidence`）、置信度、关键理由、风险标记、缺失核心指标与改变条件。
- 组内汇总：共有风险标记、高频风险标记、缺失核心指标统计、下一步核查清单。
- 不依赖用户持仓；输出不包含 `portfolio` / `holdings` 字段；不写数据库、不填 0。

## 2. 变更内容

- `app/fund_research_workbench/batch_decision.py`：
  - `build_batch_decision_summary(db_path, codes)`：校验代码列表、逐只复用 `build_decision_brief`、校验同类组与份额去重、按判断档位分组并生成组内汇总。
  - `render_batch_decision_markdown(doc)` / `batch_decision_to_json(doc)`：JSON/Markdown 字段对应；被拒绝请求也输出状态、原因与参与基金同类组信息。
  - 返回字段：`peer_key`、`same_peer_group`、`ranking_generated=False`、`ordering_note`、`posture_counts`、`posture_groups`、`funds`（逐只判断摘要 + 完整 decision）、`group_summary`、`limitations`、`gates`。
- `app/api/fund_research.py`：新增 `DecisionBatchRequest` 与 `POST /api/fund-research/decisions/batch`（`codes`、可选 `include_markdown`）；`invalid_request/invalid_code/not_comparable` → 400，`not_found` → 404，缺库/异常 → 503；成功合并 `_flags()`（`research_only=True`、`is_formal_advice=False`、三门禁 `gates`）；`API_ENDPOINTS` 同步为 15 个端点。
- `scripts/generate_batch_decision_brief.py`：CLI 支持逗号/空格分隔代码，输出 JSON/Markdown 或写入指定目录（只读 DB、拒绝覆盖并预检查双文件）。
- `dashboard/pages/7_基金筛选与对比.py`：研究判断卡标签页新增“批量研究判断摘要（同组基金）”，支持批量生成与 JSON/Markdown 下载。
- `dashboard/pages/13_研究入口与使用指南.py`、`reports/non_technical_user_guide.md`：同步批量判断入口说明与 15 个端点清单。
- `app/fund_research_workbench/__init__.py`：导出批量判断 API 与常量。
- `tests/test_3b29_api_discovery_health.py`：端点发现断言同步为 15 个；新增 `tests/test_3b39_batch_decision.py`（3 项）。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-39 专项 + 判断卡/入口/页面/API 关联测试（3B-39/3B-38/3B-29/3B-27/3B-13） | **22 passed, 1 warning in 50.03s**（exit 0） | `reports/evidence/phase3B39/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-39 + 既有 API/组合测试） | **524 passed, 1 warning in 111.24s (0:01:51)** | `reports/evidence/phase3B39/related_history.log` |
| 真实库只读冒烟（000001/000021/519066，`active_equity\|中证800`） | **000001 conditional_research / 000021 research_ready / 519066 research_ready / `ranking_generated=false` / `db_unchanged=true` / 三门禁 False** | `reports/evidence/phase3B39/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5131 passed, 1 warning in 1860.95s (0:31:00)** | `reports/evidence/phase3B39/full_pytest.log` |

- 专项覆盖：同组三档判断批量摘要（1200 天 ready / 800 天 conditional / 1 天 insufficient）、输入顺序与不排名断言、无持仓字段、JSON/Markdown 一致性、跨组/货币混选/非法代码/重复/过少/超量/不存在拒绝、API 200/400/404/503、只读库 SHA256 不变、页面 7 静态内容与 CLI 导出/拒覆盖。
- 真实库冒烟：同组 `000001`（conditional_research）与 `000021`、`519066`（research_ready）按输入顺序展示；`ranking_generated=false`；正式库 SHA256 前后不变。

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未改动 23:00 前瞻采集任务；生产输出无 8 个违禁买卖建议词。

## 5. 已知限制

1. 批量摘要仅按证据充分性分组，不是正式排名，也不比较收益高低；组内顺序始终按输入代码顺序。
2. 单次最多 10 只同组基金，避免只读计算与响应体过大；如未来需要更大批量应另行设计分页。
3. 真实库来源等级多为 B，因此 `research_ready` 置信度上限为 medium；更高置信度需回源官方合同/招募书/公告。
4. 不依赖用户持仓；个性化集中度与风险预警仍由页面 11 / 风险预警评估独立提供。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/batch_decision.py`
- 新增：`scripts/generate_batch_decision_brief.py`
- 新增：`tests/test_3b39_batch_decision.py`
- 修改：`app/fund_research_workbench/__init__.py`（导出批量判断 API）
- 修改：`app/api/fund_research.py`（新增 `/decisions/batch`，`API_ENDPOINTS` 15 个）
- 修改：`dashboard/pages/7_基金筛选与对比.py`（研究判断卡标签页新增批量摘要）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（导航说明与端点清单 15 个）
- 修改：`reports/non_technical_user_guide.md`（页面 7 说明）
- 修改：`tests/test_3b29_api_discovery_health.py`（端点数量/路径断言）
- 新增证据：`reports/evidence/phase3B39/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B39_batch_decision.md`；修改：`CHANGELOG.md`
