# 阶段 3B-41 P2 产品化（十八）：同类组发现与按 peer_key 的整组研究判断

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`565e0619eee81ee6005cd352b00cf64d460cb87a`（3B-40 已通过 Muse 独立验收）
- 范围：新增 `app/fund_research_workbench/peer_group_decision.py`（同类组发现与整组判断）、CLI `scripts/generate_peer_group_decision.py`、API `GET /api/fund-research/peer-groups` 与 `POST /api/fund-research/peer-groups/decision`；页面 7 研究判断卡标签页支持按同类组自动生成批量摘要；页面 13 与端点清单同步为 17 个端点；新增专项测试 `tests/test_3b41_peer_group_decision.py`。未修改正式数据库、无迁移；未注册定时任务；三门禁保持 False。
- 结论：**同类组发现与整组研究判断已完成：只读列出 28 类同类组及成员，按 peer_key 自动选择每个基金主份额（按 fund_code 升序），复用 3B-39 批量判断；跨组/unknown/成员不足 2 只/超过 10 只均 fail-closed，不按收益/评分排序、不生成正式排名、不依赖持仓；完整 pytest 5138 passed, 1 warning in 1646.43s (0:27:26)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 核心规则

- `list_peer_groups`：只读 `load_universe_ro`，按 `peer_key` 字典序展示同类组（不按收益/评分排序），返回成员数、份额数、成员列表与是否可整组判断；不写库、不填 0。
- `build_peer_group_decision`：按 `peer_key` 自动选择同组成员，每个基金取主份额（无主份额时取 share_code 最小），按 `fund_code` 升序生成批量判断摘要；`ranking_generated=False`、`not holdings`。
- 拒绝路径：空/不存在的 `peer_key`、基准族 unknown、成员不足 2 只、成员超过单次上限 10 只均返回明确状态并拒绝，不生成半截结论。
- 复用 3B-39 的同类组校验与三档判断（`research_ready` / `conditional_research` / `insufficient_evidence`），不重新定义口径。

## 2. 变更内容

- `app/fund_research_workbench/peer_group_decision.py`：新增 `list_peer_groups`、`build_peer_group_decision`、常量 `PEER_GROUP_NOTE`。
- `app/api/fund_research.py`：新增 `GET /peer-groups`（只读同类组列表）与 `POST /peer-groups/decision`（`peer_key`，可选 `include_markdown`）；invalid/not_comparable→400、not_found→404、缺库/异常→503；成功合并 `_flags()`（research_only/is_formal_advice/gates）；`API_ENDPOINTS` 同步为 17 个端点。
- `scripts/generate_peer_group_decision.py`：支持 `--list` 列出同类组，或按 `peer_key` 输出整组 JSON/Markdown / 写指定目录（只读 DB、双文件预检查、拒绝覆盖）。
- `dashboard/pages/7_基金筛选与对比.py`：新增 `peer_group_options` 与“按同类组生成判断摘要”选择框/按钮（来自筛选结果的同类组，按 peer_key 字典序）。
- `dashboard/pages/13_研究入口与使用指南.py`、`reports/non_technical_user_guide.md`：同步同类组整组判断入口与 17 个端点清单。
- `app/fund_research_workbench/__init__.py`：导出同类组 API。
- `tests/test_3b29_api_discovery_health.py`：端点发现断言同步为 17 个；新增 `tests/test_3b41_peer_group_decision.py`（3 项）。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-41 专项 + 批量/入口/页面/API 关联测试（3B-41/3B-39/3B-29/3B-27/3B-13） | **21 passed, 1 warning in 69.55s (0:01:09)** | `reports/evidence/phase3B41/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-41 + 既有 API/组合测试） | **531 passed, 1 warning in 144.11s (0:02:24)** | `reports/evidence/phase3B41/related_history.log` |
| 真实库只读冒烟（同类组列表 + 整组判断 + 异常拒绝） | **28 个同类组 / 13 个可整组判断；`active_equity|中证800` 3 只 `research_ready=2 / conditional_research=1`；不存在 404、unknown 400；`db_unchanged=true`；三门禁 False** | `reports/evidence/phase3B41/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5138 passed, 1 warning in 1646.43s (0:27:26)** | `reports/evidence/phase3B41/full_pytest.log` |

- 专项覆盖：同类组列表与成员/排序/无持仓；整组判断三档结果与 fund_code 顺序；unknown/单成员/超 10 只/不存在拒绝；API 200/400/404/503 与 include_markdown；CLI `--list`/导出/拒覆盖；页面 7 `peer_group_options` 与静态内容；只读库 SHA256 不变。

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务。

## 5. 已知限制

1. 整组判断按成员主份额自动生成；若基金存在多个份额（A/C），其他份额不单独纳入，避免同一基金重复计入。
2. 单次整组判断上限 10 只；超过上限的同类组（如 `bond_pure|unknown` 无效组、或未来扩样后的超限组）明确拒绝，需扩展分页后再做。
3. 同类组发现按 peer_key 字典序、成员按 fund_code 升序，不按收益/评分排序。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/peer_group_decision.py`
- 新增：`scripts/generate_peer_group_decision.py`
- 新增：`tests/test_3b41_peer_group_decision.py`
- 修改：`app/fund_research_workbench/__init__.py`（导出同类组 API）
- 修改：`app/api/fund_research.py`（新增 `/peer-groups`、`/peer-groups/decision`，`API_ENDPOINTS` 17 个）
- 修改：`dashboard/pages/7_基金筛选与对比.py`（按同类组生成判断摘要）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（导航说明与端点清单 17 个）
- 修改：`reports/non_technical_user_guide.md`（页面 7 说明）
- 修改：`tests/test_3b29_api_discovery_health.py`（端点数量/路径断言）
- 新增证据：`reports/evidence/phase3B41/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B41_peer_group_decision.md`；修改：`CHANGELOG.md`
