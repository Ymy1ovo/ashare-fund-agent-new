# 阶段 3B-22 P2 产品化（五）：用户参数配置与非技术用户验收

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`19e8f70c4a339bce23dae6027aec5373fd1ecb4b`（3B-21 已通过独立验收；开工前核对）
- 范围：新增 `app/fund_research_workbench/user_config.py`、`dashboard/pages/12_用户配置.py`、`reports/non_technical_user_guide.md`、专项测试 `tests/test_3b22_user_config.py`；在 `app/fund_research_workbench/__init__.py` 导出用户配置 API。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**用户参数配置与非技术用户操作指南已落地：`UserConfig` 校验风险偏好/投资期限/可接受回撤/自选基金/风险预警阈值；配置独立存储为 `current.json` + 只追加 `history.jsonl`（不写正式数据库），损坏/非法配置 fail-closed；页面 12 可查看/编辑/保存配置与历史；提供覆盖页面 6～12 的非技术用户操作指南。完整 pytest 5079 passed, 1 warning in 1622.77s（27:02），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计与边界

- 独立文件存储：默认 `data/user_config/`；`current.json` 原子替换（写临时文件后 `os.replace`），`history.jsonl` 只追加保存每次配置；不写入正式数据库 `data/fund_agent.db`，不迁移。
- 配置字段与校验：
  - `risk_preference`：`conservative / balanced / aggressive`；
  - `investment_horizon_years`：(0, 50] 有限数值；
  - `max_acceptable_drawdown`：(0, 1]；
  - `watchlist`：6 位数字基金代码列表，去空白、去重、非法代码 fail-closed；
  - 风险预警默认阈值：单基金/前三大/现金/回撤/波动/净值滞后/偏离容差，全部构造期校验；
  - 强制 `research_only=True / is_formal_advice=False`；未知键/非法类型/布尔/NaN/Inf/损坏 JSON 均抛 `WorkbenchDataError`。
- 页面 12：展示当前配置与历史表；表单编辑风险偏好/期限/回撤/自选/阈值/备注；保存后写入独立配置目录并显示结果；不调用 `init_db`、不写正式库、无违禁建议词、保留研究沙盒标识与门禁横幅。
- 非技术用户指南 `reports/non_technical_user_guide.md`：启动命令、页面 6～12 导航、四条操作路径（查看日报、对比历史日报、检查持仓风险、保存用户配置）、数据与安全说明、常见问题；明确不构成正式投资建议、三门禁关闭、23:00 采集任务不变。

## 2. 新增 API

- `app/fund_research_workbench/user_config.py`：
  - 常量 `PHASE="3B-22"`、`RESEARCH_ONLY=True`、`IS_FORMAL_ADVICE=False`、`VALID_RISK_PREFERENCES`、`USER_CONFIG_NOTE`。
  - `UserConfig`（frozen dataclass）与 `to_dict()`。
  - `validate_user_config(config)`：接受 `UserConfig` 或 Mapping，未知键/非法值 fail-closed。
  - `save_user_config(base_dir, config, *, saved_at=None, note="")`：校验后追加 `history.jsonl` 并原子更新 `current.json`。
  - `load_user_config(base_dir)`：不存在返回 None，损坏/非法 fail-closed。
  - `list_config_history(base_dir)`：读取只追加历史，损坏行 fail-closed。
- 页面 helper：`parse_watchlist_text`、`config_from_form_inputs`、`save_from_form`。
- 导出：`__init__.py` 新增 `USER_CONFIG_NOTE`、`VALID_RISK_PREFERENCES`、`UserConfig`、`list_config_history`、`load_user_config`、`save_user_config`、`validate_user_config`。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-22 专项测试 | **4 passed in 16.82s**（exit 0） | `reports/evidence/phase3B22/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-22） | **450 passed in 52.57s**（exit 0） | `reports/evidence/phase3B22/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5079 passed, 1 warning in 1622.77s (0:27:02)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B22/full_pytest.log` |

专项覆盖：配置字段全量 fail-closed（风险偏好、期限、回撤、自选代码重复/格式、阈值、布尔/NaN/未知键/研究标识篡改）；保存/读取/只追加历史（第一条记录字节不变、current 更新、损坏 current/history fail-closed、非目录目标 fail-closed）；页面 12 helper（自选解析、表单校验、保存）与静态检查（无 init_db/违禁词、研究沙盒标识）、Streamlit AppTest 初始渲染无异常；非技术指南存在且覆盖启动命令、页面 6～12、配置目录、23:00 与安全声明。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `daily_report.py`、`daily_report_history.py`、`risk_alerts.py`、`data_access_ro.py`、`service.py`、`app/fund_backtest/*`；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 用户配置为文件存储（`current.json` + 只追加 `history.jsonl`），未写入正式数据库；多用户/多环境共享需后续设计。
2. 页面 12 的 `max_drawdown_warn` 暂沿用当前配置默认值（表单未单独暴露，保持与 3B-20 默认一致）；其余阈值可在页面配置。
3. 非技术指南假设用户本机已有项目与 `.venv` 环境；未提供安装包/浏览器自动启动脚本。
4. 页面 6 等旧版页面沿用既有入口 `dashboard/app.py`；该入口原有 `init_db()` 逻辑未在本阶段改动，页面 6～12 本身均为只读正式库（页面 12 仅写独立配置目录）。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/user_config.py`
- 新增：`dashboard/pages/12_用户配置.py`
- 新增：`reports/non_technical_user_guide.md`
- 新增：`tests/test_3b22_user_config.py`
- 修改：`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B22/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B22_user_config.md`；修改：`CHANGELOG.md`
