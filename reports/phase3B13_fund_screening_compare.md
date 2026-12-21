# 阶段 3B-13 场外基金筛选、详情与多基金对比工作台 + 3B-12 报告占位符修复

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`212bf86a6bd9c261adf5a1d5cecc2a4103da244d`（与手册已验收基线一致；本地/远端开工前核实一致）
- 范围：新增独立只读工作台包 `app/fund_research_workbench/` 与页面 `dashboard/pages/7_基金筛选与对比.py`、专项测试 `tests/test_3b13_fund_screening_compare.py`；写入 `.agents/agents/reviewer.md`；修复 `reports/phase3B12_fund_dividends.md` 第 37 行占位符。未修改 `app/quant/*`、`app/data/*`、`app/backtest/*`、`app/fund/*`、`app/fund_backtest/*` 已验收逻辑。
- 结论：**场外基金筛选、详情与多基金对比工作台已落地：全程 SQLite URI `?mode=ro` + `PRAGMA query_only=ON` 只读，复用 3B-9.18 筛选/评分与同类比较边界，fail-closed 阻断跨 peer_key/货币混比/缺口/端点未命中，全部页面与汇总显式携带 `research_only=True / is_formal_advice=False`。完整 pytest 4992 passed, 1 warning in 2077.88s（34:37），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 只读数据层（`app/fund_research_workbench/data_access_ro.py`）

- `ro_connect` / `ro_session`：仅接受真实文件路径，SQLite URI `file:<path>?mode=ro`、`PRAGMA query_only=ON`、`PRAGMA temp_store=MEMORY`、`busy_timeout=5000`；文件不存在或连接失败抛 `WorkbenchDataError`（fail-closed）。不接受 `:memory:`。
- 只读加载器：研究池（复用 `classify_fund` / `is_offmarket_pool` / `peer_group_key` / `index_scope`，与既有 `load_universe` 同构）、净值 `NavSeries`（复用 `audit_nav_series`）、货币收益序列与统计（与 `compute_money_indicators`/`_money_stats` 口径一致）、规模 `fund_aum_history`、申赎状态 `fund_subscription_status`、费率摘要 `fund_fee_rules`、分红历史 `fund_dividends`、费率档位覆盖数、基准评估摘要（`assess_fund_benchmark` 内部 `open_readonly`）。
- 可选表缺失时按既有语义返回 `available=False`/条件 `insufficient_data`；关键列缺失直接 fail-closed。分红坏日期、非有限/非正 `cash_per_share` 或 `reinvest_nav` 显式标 `valid=False` 并列出 issues，不清洗、不填 0、不补造。货币统计遇到非法/非有限记录直接抛错。
- 数据查询覆盖：正式库只读核实 59 张表、`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=245,656`、`fund_fee_rules=90`、`fund_dividends=376`；研究池（默认不含清盘/QDII/场内 ETF）为 79 只基金本体 / 86 个份额。

## 2. 服务层（`app/fund_research_workbench/service.py`）

- `load_research_snapshot(db_path)`：只读构建研究池、代表份额记录（与 `engine._pick_representative` 同一显式规则）、质量/指标（净值用 `compute_nav_indicators(acc_nav)`；货币用独立万份收益/7日年化口径）、同类相对上下文（与 `scoring.build_peer_contexts` 同逻辑）、复用 `score_funds` 的 3B-9.18 可解释研究评分；返回 `research_only=True / is_formal_advice=False`、门禁状态、评分摘要与研究边界。首次全池指标计算在正式库实测约 66 秒（既有纯 Python 指标计算开销，未修改核心算法），页面按库指纹缓存后交互即时。
- `apply_screening(snapshot, config)` / `build_screening_workspace`：严格校验 3B-9.18 筛选配置键与类型（未知键/NaN/越界/非法 bool 等 fail-closed 抛错），调用既有 `screen_funds`；只过滤、不排序、`ranking_generated=False`、`cross_type_comparison_allowed=False`；默认配置下研究池全部通过，收益/风险条件缺指标时归入 `insufficient_data`（不当作 0 或 fail）。
- 工作区条目含：基金/份额标识、类型组与 peer_key、口径（`acc_nav_cumulative_proxy` 或 `money_yield`）、记录数/日期范围/历史天数、核心指标（近1/3/6/12/36月、年化、最大回撤、波动率、90日稳定性、Sharpe；不可算项值为 None 并保留 status/reason，最大回撤 degraded/波动率未年化/稳定性样本<5 均标不可用）、货币专属统计、质量摘要、费率完整性（只列示，不参与费率计算）、评分摘要；顶层与条目均带沙盒标识。
- `build_fund_detail(db_path, code, *, share_code=None, snapshot=None)`：支持基金本体代码与份额代码；区分 `found / no_nav_data / terminated / excluded_product / not_found / invalid_code`；返回基本信息、全部分额列表与代表份额、分类与同类组、质量摘要、指标与 `metrics_summary`（货币基金 `ret_1m` 等为 `not_applicable`，单独给 `money_metrics_summary`）、研究评分与维度分解、单位/累计净值走势原始点或货币独立收益序列、分红历史（含无效行显式标记）、费率/规模/申赎只读摘要、限制与沙盒标记。传入同一数据库快照时仅加载所选份额序列并复用快照评分/指标，不重算全池。
- `build_comparison(db_path, codes, *, start_date=None, end_date=None)`：至少 2 个代码且去重；解析份额/本体代码到默认研究池；仅允许同一 `peer_key` 同类组；货币基金、跨组、无序列、acc_nav 代理资格不成立、共同区间不可用、端点未在全部基金精确命中、区间内超阈值缺口或异常值、实际起止日不一致、共同有效日期不足等全部 fail-closed 阻断并返回明确原因与曲线空集。通过时基于共同历史区间输出每只基金 `window_return`（既有函数）、`cumulative_nav_change_rate` 与归一化起点=1.0 的 `normalized_acc_nav` 曲线；明确 `comparison_basis=acc_nav_common_window_descriptive_proxy`、非官方复权总回报、`excess_return_status=not_available`、`ranking_generated=False`。
- 所有公开返回（工作区、条目、详情各状态、对比各状态与阻断状态）均带 `research_only=True`、`is_formal_advice=False`、`notice`、`gates`。

## 3. 页面（`dashboard/pages/7_基金筛选与对比.py`）

- Streamlit 研究沙盒工作台：顶部动态门禁横幅（来自 `app.gates.report_gate_dict()`）、研究沙盒标识说明；侧栏复用 3B-9.18 条件的筛选表单（产品类别/类型组/投资子类型/最小历史天数/最小记录数/近12月与近36月收益下限/最大回撤上限/波动率上限/90日稳定性下限/质量合格/同类可用），非法输入直接报错并阻断。
- 三个页签：筛选结果（通过列表 + 未通过/数据不足折叠表 + JSON 下载）、单基金详情（选择基金或直接输入 6 位代码，展示基本信息/份额/评分及维度/指标卡/质量/净值或货币走势/分红表/费率规模申赎只读摘要/限制）、多基金对比（多选同一同类组份额、可选起止日期，展示共同区间、区间累计净值变化率表、归一化曲线；阻断时展示原因与逐代码状态）。
- 只读与缓存：不调用 `init_db`、不写库；`st.cache_data` 以数据库路径 + `mtime_ns` + `size` 为缓存键；页面不含任何买卖建议措辞。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-13 专项测试 | **10 passed in 29.04s**（exit 0） | `reports/evidence/phase3B13/green_new_tests.log` |
| 相关历史回归（3B-9.18 评分、连续性质检、3B-10.4 适配器、3B-11 回测页面、3B-12 分红） | **50 passed in 20.91s**（exit 0） | `reports/evidence/phase3B13/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4992 passed, 1 warning in 2077.88s (0:34:37)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B13/full_pytest.log` |

专项测试覆盖：只读连接拒绝写入（`PRAGMA query_only=1` + 写操作抛 `OperationalError`）且测试前后文件 SHA256 不变、缺失数据库 fail-closed；研究池剔除清盘/QDII、无净值/货币口径独立、评分与沙盒标识；筛选类型/历史长度/收益阈值与 `insufficient_data` 语义、非法配置拒绝、不排名不改变顺序；详情含指标/评分维度/有效与坏值分红显式标记/费率完整/规模/申赎、C 份额切换、货币独立口径、无净值/清盘/排除/未找到/非法代码状态与快照复用一致；对比同组成交与归一化起点、起止日期边界、跨组/货币/重复/非法/缺失代码阻断、删除 20 个交易日制造超阈值缺口阻断；页面静态检查（编译、无 `init_db`、无违禁建议措辞、占位符已清理）、helper（门禁横幅/百分比/数字/筛选配置解析），以及 `Streamlit AppTest` 使用临时库无异常渲染且无 error。

## 5. 安全与兼容证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产不变：`registry_sha256=c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda`、62 个响应归档、`response_set_sha256=e00902b25f4dabe3d41241d41d92938b787cfd568d82427b52112b957c695698`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移。
- 顺手修复：`reports/phase3B12_fund_dividends.md` 第 37 行原占位符已替换为真实完整结果 `4982 passed, 1 warning in 1499.87s (0:24:59)`；已写入 `.agents/agents/reviewer.md`。

## 6. 已知限制

1. 首次打开工作台需对研究池逐份额计算既有 3B-9.18 指标（正式库实测约 66 秒）；页面按数据库指纹缓存，后续交互即时。未修改既有指标算法。
2. 对比仅允许同一 `peer_key` 同类组；货币基金仅提供独立口径详情，不参与净值走势对比（阻断）；`verifiable_group=False` 的同类组仅作描述性并排对照并明示限制。
3. 工作台不提供费率筛选条件（仅列示费率档位完整性；筛选条件复用 3B-9.18 既有筛选器）；费率、规模、申赎状态缺失均显示不可用/unknown，不补默认值。
4. 分红记录完整性未验证（3B-4.4 已核验）；工作台只展示原始历史与坏值标记，不用其修复或推算收益。
5. 本阶段仍为研究沙盒：不生成正式排名、超额收益、Alpha、资金分配或申赎信号；三门禁保持关闭，后续阶段需用户明确指令/授权。

## 7. 本轮文件清单

- 新增：`.agents/agents/reviewer.md`
- 新增：`app/fund_research_workbench/__init__.py`、`data_access_ro.py`、`service.py`
- 新增：`dashboard/pages/7_基金筛选与对比.py`
- 新增：`tests/test_3b13_fund_screening_compare.py`
- 新增证据：`reports/evidence/phase3B13/`（`formal_before.json`、`formal_after.json`、去敏脚本、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、快照日志）
- 新增报告：`reports/phase3B13_fund_screening_compare.md`
- 修改：`reports/phase3B12_fund_dividends.md`（第 37 行占位符修复）、`CHANGELOG.md`