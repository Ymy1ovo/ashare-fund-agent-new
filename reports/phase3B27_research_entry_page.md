# 阶段 3B-27 P2 产品化（十）：研究入口与使用指南页面（页面 13）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`49f293f6cc4e5538e083c7a44abf61e8293be137`（3B-26 已通过 Muse 独立验收）
- 范围：新增 Streamlit 页面 `dashboard/pages/13_研究入口与使用指南.py`（只读静态导航页）；更新 `reports/non_technical_user_guide.md` 补充页面 13 说明；新增专项测试 `tests/test_3b27_research_entry_page.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**研究入口与使用指南页面已落地：集中展示三项业务门禁状态（全关闭）、`research_only=True / is_formal_advice=False` 沙盒标识、页面 6～12 导航、常用操作路径、7 个只读研究 API 端点与数据安全说明；纯静态只读页面，不写库、不采集、不接交易接口。完整 pytest 5092 passed, 1 warning in 1518.47s（25:18），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 页面内容

- `dashboard/pages/13_研究入口与使用指南.py`：
  - 顶部标题与沙盒声明；`report_gate_dict()` 读取三门禁状态并展示 `st.metric`（回测执行/正式排名/基准可复现均为“关闭”）与门禁横幅。
  - “研究页面导航（页面 6～12）”：逐项列出页面 6～12 名称与用途。
  - “常用操作路径”：查基金、同类对比、今日日报、风险预警、保存研究参数五条路径。
  - “只读研究 API”：列出 3B-24～3B-26 的 7 个 `/api/fund-research` 端点及说明。
  - “数据与安全说明”：正式库只读 `?mode=ro`、缺失 fail-closed 不填 0、沙盒标识、23:00 前瞻任务不改。
- `reports/non_technical_user_guide.md`：适用版本更新为阶段 3B-27，导航范围更新为页面 6～13，新增页面 13 条目。

## 2. 安全边界

- 页面为纯静态只读导航：不导入数据库写入函数、不执行 `init_db`、不采集、不提供交易/下单接口；仅调用 `report_gate_dict()` 读取门禁状态。
- 页面显式展示 `research_only=True`、`is_formal_advice=False` 与三项门禁关闭状态；不包含任何违禁买卖建议词。
- 测试仅静态检查页面源码与使用 `streamlit.testing.v1.AppTest` 渲染临时页面，不触碰正式库；调用前后正式库快照一致。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-27 专项测试 | **2 passed in 12.35s**（exit 0） | `reports/evidence/phase3B27/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-27 + 既有 API/组合测试） | **485 passed, 1 warning in 57.38s**（exit 0） | `reports/evidence/phase3B27/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5092 passed, 1 warning in 1518.47s (0:25:18)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B27/full_pytest.log` |

专项覆盖：页面文件存在且编译通过；源码包含标题/沙盒标识/`research_only`/`is_formal_advice`/`report_gate_dict`/页面 6～12 标题/7 个 API 端点/23:00 说明，且不含 `init_db` 与 8 个违禁词；AppTest 渲染无异常无错误，渲染文本含标题、沙盒、页面 6 导航、单基金详情端点、回测执行门禁，且至少 3 个门禁指标为“关闭”；非技术指南提及阶段 3B-27 与页面 13，页面 6～13 文件均存在。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `app/api/portfolio.py`、`app/fund_backtest/*`、`app/fund_research_workbench/*` 核心逻辑；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 页面 13 为静态导航与说明页，不直接嵌入实时数据图表；具体功能通过左侧边栏或指南进入页面 6～12。
2. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。
3. 实用报告（3B-5.5）等既有能力仍通过既有页面/工作台使用；后续如新增报告类只读端点需保持 `?mode=ro` 只读连接。

## 6. 本轮文件清单

- 新增：`dashboard/pages/13_研究入口与使用指南.py`
- 新增：`tests/test_3b27_research_entry_page.py`
- 修改：`reports/non_technical_user_guide.md`（补充页面 13 与阶段 3B-27 说明）
- 新增证据：`reports/evidence/phase3B27/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B27_research_entry_page.md`；修改：`CHANGELOG.md`
