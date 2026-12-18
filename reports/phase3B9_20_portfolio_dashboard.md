# 阶段 3B-9.20 场外基金组合分析工作台（第一版）

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`69a658290ac00cba3ecffb2b0a9b04b956cf96c7`
- 范围：把 3B-9.19 已完成的组合管理/分析能力接入现有 Streamlit Dashboard，新增可实际使用的组合分析工作台页面、页面辅助模块、页面专项测试与冒烟验证。**不扩展/不改写组合分析算法、组合 API、组合表结构或迁移逻辑；不执行正式数据库迁移；不连接支付宝、不生成交易指令；不开放门禁；不改前瞻资产/样本数量/DSH 定时任务。**
- 结论：**新增页面专项 19 passed；组合 API + 迁移安全 + 页面联合回归 43 passed；完整 pytest（无 `-k`/`--deselect`/skip）4796 passed, 1 warning in 1456.35s（24:16），0 failed、0 skipped、exit 0；隔离环境真实 Streamlit 启动 + Playwright 无头浏览器冒烟通过并截图（stException=0）；正式库与前瞻资产前后指纹一致。**

## 1. 页面实际实现的功能

新增页面：`dashboard/pages/5_组合分析.py`，页面标题 **场外基金组合分析工作台**；辅助模块 `app/portfolio/dashboard_service.py`。

页面直接调用既有组合分析函数（`app.portfolio.analysis.analyze_structure/analyze_performance/analyze_correlations/analyze_stress_test/build_portfolio_report`）与 `app.portfolio.store` CRUD，不重复实现收益/风险/相关性/压力算法，也不使用单基金评分推导组合指标。

### 1.1 组合管理

- 创建组合（名称 + 币种，表单提交）。
- 组合列表与选择当前组合（`pf_portfolio_selector` session_state）。
- 修改组合名称和币种。
- 删除组合二次确认：第一次点击仅进入确认状态（`pf_confirm_delete_portfolio`），显示不可撤销警告；需再次点击“确认删除组合（不可撤销）”才执行，可取消。
- 显示组合 ID、币种、持仓数量、组合名称、创建时间、更新时间。
- 无组合时显示清晰引导（“还没有组合…”）并可新建；无组合表时显示迁移未完成说明，不报错。

### 1.2 持仓录入

- **A. 页面表单录入**：基金代码（必填）、基金名称、份额代码、持有份额、当前市值、持仓成本金额、成本净值、买入日期、赎回费率；调用 `store.add_holding`，业务校验错误显示中文错误信息，不写入。
- **B. CSV 批量导入**：
  - 提供“下载 CSV 模板”（UTF-8 BOM，列：`fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,purchase_date,redeem_fee_rate,recorded_at`）；
  - 上传 CSV 后解析并显示：总数据行数、表头错误、逐行错误（CSV 行号/字段/错误原因）；
  - 有错误行时显示错误并**禁止导入**，不静默忽略；
  - 无错误时先显示“待导入预览（校验通过的行）”，用户点击“确认导入 N 条持仓（原子提交）”后才调用 `store.import_holdings`（该函数先全量校验再一次性写入，任一行非法整批不写）；
  - 未点击确认的 rerun 不写库、不重复导入。
- **持仓表格**：持仓ID、基金代码、名称、份额代码、份额、市值、成本金额、成本净值、买入日期、赎回费率、主数据匹配状态、匹配说明。
  - 未完全匹配的持仓明确显示“未完全匹配（状态）”并显示 `match_status`/`match_reason`；不自动猜测基金名称/份额。
  - 每条持仓提供展开的编辑表单（修改基金代码/名称/份额代码/份额/市值/成本/成本净值/买入日期/赎回费率，保存后刷新）与删除按钮（同样二次确认）。
  - 每次新增/编辑/删除/导入成功后通过 `st.rerun()` 刷新状态；通过 `_flash` + session_state 显示成功信息，不重复提交。

### 1.3 组合概览（调用 structure）

- 组合总市值、已知市值合计、已知市值覆盖率、持仓数量。
- 最大单只持仓权重、前三大集中度、前五大集中度、权重分母说明。
- 单只基金权重条形图、持仓结构表（市值/权重/类型/产品类别/投资子类型/指数方向/匹配状态）。
- 基金类型分布表 + 条形图；投资子类型分布；指数暴露/市场方向暴露（展开区域）。
- 未知类型显示为“其他无法明确分类”；不支持的指数暴露显示为未知/空，不猜测。
- 市值缺失时明确警告“持仓市值不完整或合计为 0，不能假装组合总市值/权重完整”，总市值/权重/集中度显示“数据不足”，不填 0。

### 1.4 组合收益与风险（调用 performance）

- 指标卡：近 1 个月、近 3 个月、近 6 个月、近 12 个月收益、累计收益、年化收益（可计算时）、年化波动率（可计算时）、最大回撤、下行风险（可计算时）、最差区间（峰/谷日期与回撤）。
- 组合收益曲线：折线图（合成净值，起点=1.0，静态权重回溯）。
- 显著警示：当前持仓分析时显示 **“静态权重回溯，不代表真实账户历史收益。”**；使用历史快照时显示快照权重回溯警示（非完整真实账户收益、不等同当前持仓）。
- 明细表：每个窗口指标显示状态、收益、实际起止日期、有效样本数、缺口天数、计算方法、原因；风险指标显示状态/数值/是否年化/是否降级/完整区间/有效样本/限制原因；风险指标实际采用日期、数据质量状态、计算方法。
- 数据不足时显示“组合收益/风险数据不足：原因”，指标显示“数据不足”（不填 0）；收益序列为空时显示空状态。
- 披露无法进入计算的持仓（`excluded_funds`）、`limitations`、最大回撤由组合序列计算而非加权单基金回撤。

### 1.5 相关性与重复暴露（调用 correlations）

- 显著说明 **“收益相关性不等于底层股票持仓重叠”**，并说明数据库无基金底层持仓数据、不称其为股票持仓重合率、底层重叠未知。
- 两两相关系数矩阵（空值=数据不足，不填 0）、共同有效样本数矩阵。
- 基金对明细：状态、相关系数、共同样本数、实际日期区间、高相关、同基金不同份额、原因。
- 高相关基金组合（|r|≥0.8）列表；不可计算基金对及原因列表。
- 方法/最低样本（30）/阈值（0.8）/可计算对数量/不足对数量展示。

### 1.6 压力测试（调用 stress-test）

- 显著标注 **“压力测试是静态假设情景，不是收益预测。”**
- 单只基金下跌 5% / 10% / 20%：表格显示基金、下跌幅度、组合权重、损失金额、影响比例。
- 股票型基金同步下跌 10%、指数型基金同步下跌 10%：表格显示类型组、覆盖基金数、暴露权重/市值、下跌幅度、损失金额、影响比例。
- 展示引擎的 `shock_basis`、`is_static_scenario`、`is_prediction`、`is_real_stress_model`、`double_counting_note`（互斥 type_group 分组、不重复计算）及 limitations。
- 权重不完整/数据不足时显示压力测试不可用原因，不显示虚假的 0 损失。

### 1.7 历史快照

- 创建当前持仓快照（快照日期可选=今天、备注可选）。
- 历史快照列表（快照ID、日期、持仓数、备注、创建时间）。
- 选择历史快照查看其持仓明细与结构分析（总市值/最大单只/前三大/类型分布），明确标注“以下为历史快照副本，不是当前持仓”。
- 页面顶部“分析视角”选择器可在当前持仓与历史快照之间切换（概览/收益风险/相关性/压力测试都按所选视角读取，`snapshot_id` 透传）。
- 至少两个快照时可比较两个快照持仓变化（按基金代码+份额代码匹配，状态=新增/移除/变更/未变，份额/市值/成本金额变化=快照B−快照A）。
- 明确区分：当前持仓 / 历史持仓快照 / 静态权重回溯；当前持仓与快照表物理隔离（测试验证旧快照不被当前修改污染）。

## 2. 页面启动方式

常规启动（在项目根目录 `D:\ymy\jj-agent`）：

```powershell
.\.venv\Scripts\streamlit.exe run dashboard\app.py
```

或直接启动本页面（项目已有 Dashboard 风格）：

```powershell
.\.venv\Scripts\streamlit.exe run "dashboard\pages\5_组合分析.py"
```

页面使用当前配置的数据库（`settings.database_path`）。**不会自动创建/迁移组合表**；若组合表尚未初始化，页面显示迁移未完成提示，不崩溃、不调用 `init_db`、不调用 `migration_cli`。需由操作者按 3B-9.19.1 安全迁移流程（备份+验证，禁止 CLI 直接迁移正式库）在独立授权的临时/目标库显式迁移后使用。

说明：仓库现有 `dashboard/app.py` 在入口会调用 `init_db()`（ETF 基础表）且其他旧页面也各自调用 `init_db()`；新页面本身**不调用 init_db**、不调用任何迁移函数。若通过 `dashboard/app.py` 启动，入口会先执行既有 `init_db()`（该函数只创建/迁移 ETF 基础表，不创建组合表）；如操作者需要绝对避免任何 init_db，可直接运行 `streamlit run "dashboard/pages/5_组合分析.py"`。测试验证新页面执行期间没有调用 `init_db` 或 `ensure_portfolio_schema`。

## 3. 持仓录入与 CSV 导入方式

- 表单录入：页面“2. 持仓录入与当前持仓 → A. 页面表单录入持仓”逐字段填写后提交“添加持仓”；成功/校验错误通过页面提示，成功后自动刷新。
- CSV 导入：展开“B. CSV 批量导入（先预览，再确认提交）”→ 点击“下载 CSV 模板” → 按模板填写（`fund_code` 必填，6 位数字；`shares` 与 `market_value` 至少一个；其余可选）→ 上传 → 查看待导入预览与错误行 → 无错误后点击“确认导入 N 条持仓（原子提交）”。
- CSV 表头未知列、缺少必填列、重复列、非 UTF-8、字段数多于表头、非数值、负数、非法日期/费率、代码非法等都会进入错误列表并阻止导入；不会静默跳过或部分导入。
- 导入解析与校验在 `app/portfolio/dashboard_service.py::parse_holdings_csv`（只读临时校验）；实际写入复用 `store.import_holdings`（全量校验 + 单事务写入）。

## 4. 组合分析展示情况

- 全部组合分析展示均复用 `app/portfolio/analysis.py` 的现有输出字段：structure / performance / correlations / stress-test / snapshot，页面不重算收益风险指标。
- 关键口径与风险提示全部保留：acc_nav 是累计净值代理不是官方完整复权总回报、静态权重回溯不是真实账户历史收益、收益相关性不是底层持仓重叠、数据不足不输出虚假低风险结论、未匹配不猜测、暂定评分不包装为正式排名、投资研究辅助非自动投资系统。
- 页面中文化；指标卡、条形图/折线图、表格、说明文字、空状态与错误提示均为中文，未直接以原始 JSON 作为主要展示。

## 5. 页面截图与可验证运行证据

### 5.1 真实 Streamlit 启动冒烟（隔离环境）

- 在 `logs/b920_smoke/` 创建正式库临时副本 `portfolio_smoke.db`（通过 SQLite backup 从只读正式库复制；仅对副本显式迁移组合表，未触碰正式库），写隔离包装入口 `smoke_entry.py`（monkeypatch 页面数据库路径为副本，创建 4 只假设持仓 + 1 个历史快照），以：
  `streamlit run logs/b920_smoke/smoke_entry.py --server.headless true --server.port 8765 --server.address 127.0.0.1 --browser.gatherUsageStats false`
  启动。
- 启动日志显示 `Uvicorn server started on 127.0.0.1:8765`；`/_stcore/health` 返回 **200 ok**。
- 用系统 Python Playwright（1.62.0，headless Chromium）访问 `http://127.0.0.1:8765`，等待渲染并保存：
  - `reports/evidence/phase3B9_20/streamlit_smoke_server.log`（启动日志）
  - `streamlit_smoke_playwright.log`（断言结果）
  - `streamlit_smoke_page_text.txt`（页面文本）
  - `streamlit_smoke_top.png` / `streamlit_smoke_full.png` / `streamlit_smoke_performance.png` / `streamlit_smoke_correlation.png` / `streamlit_smoke_stress.png`（截图）
- Playwright 断言结果：`title_present True`、`exceptions 0`、`alerts 4`；页面文本包含：冒烟组合名、`静态权重回溯，不代表真实账户历史收益。`、`收益相关性不等于底层股票持仓重叠`、`压力测试是静态假设情景，不是收益预测。`、`基金两两收益相关系数矩阵`、`单只基金下跌 5% / 10% / 20% 的组合影响`、`历史快照` 全部为 True。
- 冒烟后已停止隔离 Streamlit 进程（8765 端口无监听）并删除 `logs/b920_smoke` 临时副本/包装入口；截图与日志保留在证据目录。

### 5.2 页面截图

![工作台顶部](/D:/ymy/jj-agent/reports/evidence/phase3B9_20/streamlit_smoke_top.png)

![组合收益与风险](/D:/ymy/jj-agent/reports/evidence/phase3B9_20/streamlit_smoke_performance.png)

![相关性与重复暴露](/D:/ymy/jj-agent/reports/evidence/phase3B9_20/streamlit_smoke_correlation.png)

![压力测试](/D:/ymy/jj-agent/reports/evidence/phase3B9_20/streamlit_smoke_stress.png)

（截图来自隔离临时副本上的 4 只假设持仓 + 1 个历史快照，不代表真实账户或推荐。）

## 6. 专项测试、联合回归、完整测试结果

### 6.1 新增页面专项（`tests/test_3b9_20_portfolio_dashboard.py`，19 项）

使用 Streamlit `AppTest.from_file("dashboard/pages/5_组合分析.py")` 真实执行页面，全部用 `tmp_path` 临时 SQLite 并 monkeypatch 数据库 settings 为临时测试库（不连接/不写真实正式数据库）。覆盖：

1. 页面可正常导入/执行（无 exception），空状态无组合时显示引导。
2. 页面源码检查：不调用 `init_db(`，包含迁移安全说明。
3. 无组合表时显示安全提示（组合数据库表尚未初始化、独立授权、migration_cli），不崩溃、不创建组合表、数据库指纹不变。
4. 页面创建组合成功，普通 rerun 不重复创建；修改名称/币种成功。
5. 页面删除组合需二次确认：首次只进入确认状态，取消保留；再次确认才删除。
6. 页面表单添加持仓：负数市值被拒绝并显示错误、原持仓不变；合法未匹配基金保留并标记 `unmatched_fund_code` 并在页面提示；编辑持仓市值成功；删除持仓需二次确认后生效。
7. CSV 模板列与 BOM 格式正确。
8. CSV 解析识别非法基金代码、负数市值、未知列、缺少必填列，不静默忽略。
9. 页面上传含错误行 CSV：显示错误与错误表、无确认导入按钮、不写入；上传合法 CSV：先显示预览/确认按钮，未确认不写入，点击确认后原子导入 2 条。
10. store 批量导入原子性（合法+非法混合整批不写）。
11. 页面分析区域：总市值/权重/集中度指标、近1月/波动/回撤等指标、图表、相关性矩阵、高相关对、压力情景、历史快照；静态权重回溯警示、相关性不等于底层持仓重叠、压力静态假设、acc_nav 限制等文案存在。
12. 缺失市值：显示“持仓市值不完整/不能假装组合总市值/权重完整”，总市值/最大单只/前三大显示“数据不足”（不填 0）。
13. 未匹配基金：页面显示未完全匹配/未匹配，数据不足或分析降级提示。
14. 数据不足/相关性样本不足：未匹配持仓组合显示数据不足，最大回撤显示“数据不足”，不显示虚构 0 风险。
15. 历史快照：页面创建两个快照（2024-01-31/2024-02-29）、列表/表格展示备注，旧快照市值不被当前修改污染，快照结构分析/比较区域存在。
16. 页面操作不触发数据库迁移/init_db（monkeypatch 这两个函数为抛错，页面正常执行且数据库指纹不变）。
17. 无组合表页面多次 rerun 后仍不创建组合表、数据库指纹不变。
18. `dashboard_service` 相关性矩阵（不足值 NaN 不填0、对称、样本矩阵）与快照差异（新增/移除/变更及数值差）。
19. 页面文案包含“不是自动投资系统”“不构成投资建议/不展示或包装暂定评分为正式排名”等边界提示。

> 测试基础设施修复：Streamlit `AppTest.from_file` 会把 `sys.modules["__main__"]` 替换为页面模块且执行结束后不恢复，导致后续使用 `multiprocessing` spawn 的既有测试（`test_final_acceptance.py::test_multiprocess_shared_lock`、`test_timeout.py::test_subprocess_returns_result`）在子进程中被当作主脚本重跑页面而失败。页面测试文件新增 `autouse` fixture `_restore_main_module`，在每个用例后还原原 `__main__` 模块；未修改页面生产逻辑，也未改动既有测试。复测 21 passed（19 页面 + 2 多进程）；最终完整 pytest 结果见下。

### 6.2 结果

工作目录 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 范围 | 结果 | 日志 |
|---|---|---|
| 页面专项 | **19 passed in 45.92s**，exit 0 | `reports/evidence/phase3B9_20/green_new_tests.log` |
| 组合专项 + 迁移安全专项 + 页面专项联合回归 | **43 passed, 1 warning in 55.82s**，exit 0 | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4796 passed, 1 warning in 1456.35s (0:24:16)**；failed=0、skipped=0、deselected=0，exit 0 | `full_pytest.log` |
| 隔离 Streamlit + Playwright 冒烟 | 启动成功 health 200；stException=0；关键文案全为 True；截图 5 张 | `streamlit_smoke_*` |

完整 pytest 未使用 `-k`、`--deselect` 或 skip；唯一 warning 为既有 Starlette/httpx 弃用提示。完整测试期间既有网络审计测试（`test_3b6_2_3_0_official_evidence.py`）重新下载并改写了受版本控制的证据 PDF `reports/evidence/phase3B6_2_3_0/index_methodology/000300_factsheet.pdf`（属既有测试副作用，与本轮改动无关），已用 `git restore` 恢复为 HEAD 版本，未纳入本轮提交。

## 7. 正式数据库安全核验

- 本轮只读访问正式库（`data/fund_agent.db`）做指纹；冒烟测试使用正式库临时副本 `logs/b920_smoke/portfolio_smoke.db` 并仅对副本显式迁移组合表，随后已删除该临时目录；页面测试全部 tmp_path + monkeypatch。
- 未执行正式数据库迁移、未调用 `migration_cli --apply`、未在页面/测试中对正式库执行 `init_db`/`ensure_portfolio_schema`；页面源码无 `init_db(` 调用；专项测试通过 monkeypatch 证明页面执行时不调用迁移/init_db。
- 未修改正式数据库、历史基金净值、前瞻 registry、原始响应归档、基金样本数量、三项业务门禁或 DSH 23:00 定时任务。

| 项目 | 前（`prod_forward_before.json`） | 后（`prod_forward_after.json`） |
|---|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左（完全一致） |
| 大小（字节） | 401,461,248 | 同左（完全一致） |
| mtime_ns | 1796087364436571000 | 同左（完全一致） |
| integrity_check | ok | ok |
| fund_nav_daily 行数 | 245,656 | 245,656 |
| fund_master / fund_share_classes | 120 / 149 | 120 / 149 |
| daily_return 非空 | 0 | 0 |
| acc_nav 缺失（净值型） | 83 | 83 |
| fund_aum_history / NULL report_date | 683 / 0 | 683 / 0 |
| 前瞻 registry SHA256 | `c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda` | 同左（完全一致） |
| responses 文件数 / 集合哈希 | 62 / `e00902b25f4dabe3d41241d41d92938b787cfd568d82427b52112b957c695698` | 同左（完全一致） |
| 三项业务门禁 | 均 False | 均 False（ready_for_backtest / ready_for_formal_ranking / benchmark_fully_reproducible） |

前后整对象比较：**完全相等（EQUAL_TO_BEFORE True）**。

## 8. 目前还不能使用的功能及原因

1. **正式库尚未迁移组合表**：页面在正式库上会显示“组合数据库表尚未初始化”，需由授权操作者按独立安全迁移流程备份并在允许的目标库显式迁移后使用；本阶段禁止页面/自动流程/CLI 迁移正式库。测试/冒烟均在临时副本完成。
2. **无真实账户/支付宝持仓**：页面只支持手工表单/CSV 导入研究组合；不连接支付宝、不采集账户密码/Cookie/验证码，不自动申购赎回、不自动交易、不生成买卖指令。
3. **组合历史收益仅为静态权重回溯**：没有真实交易流水/现金流/逐日持仓快照序列，页面显著提示“静态权重回溯，不代表真实账户历史收益。”历史快照模式也只是快照权重回溯，仍非完整真实账户收益。
4. **含货币基金/未匹配基金/市值缺失时组合收益风险不可算**：页面显示数据不足与原因，不填 0、不造虚假低风险结论；货币基金独立万份收益口径未并入净值型组合风险。
5. **无底层股票持仓穿透**：页面展示收益相关性/类型/指数暴露，明确说明相关性不等于底层股票持仓重叠，不能给出真实股票持仓重合率。
6. **暂定评分不展示为正式排名**：本页不展示单基金评分排名；所有分析仅为研究辅助，不是正式投资资格、Alpha 或收益预测。
7. **旧 Dashboard 入口 `dashboard/app.py` 的既有 `init_db()` 行为未改**：本页面自身不调用 init_db/迁移；若通过旧入口启动，入口会执行其原有 ETF 基础表初始化（不会创建组合表）；为避免任何 init_db 可直接 `streamlit run "dashboard/pages/5_组合分析.py"`。
8. **环境限制**：页面冒烟使用系统 Python Playwright（仓库 `.venv` 未安装 playwright，未新增项目依赖）；截图来自隔离临时副本假设组合，不代表真实账户。

（完）
