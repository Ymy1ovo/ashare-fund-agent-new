# 阶段 3B-9.19 场外基金组合分析与持仓风险辅助（第一版）

- 执行日期：2026-12-18（Asia/Shanghai）
- 任务指定基线：`8e8b8357ecb6c0443449e9c06bac1800b98774a5`
- 开始工作时的实际 HEAD：`b7ad04a4e9931d95164f2c8a9fd4f4b6b67f66a9`（该提交是既有 DSH 前瞻观察日采集提交 `chore(forward_observation): 2026-12-17 前瞻观察日采集`，父提交为 `8e8b835…`；本轮未修改前瞻资产，正式资产前后指纹按实际开始时点保存）。
- 范围：第一版场外基金组合结构、静态权重历史回溯、收益/风险、相关性、集中度、静态压力情景、组合快照与只读研究 API。**不是自动交易/自动申赎/资金分配系统；不连接支付宝；不开放任何正式门禁；不修改正式数据库。**
- 结论：**新增组合专项 11 passed；完整 pytest（无 `--deselect`/`-k`/skip）4764 passed, 1 warning in 1457.29s（24:17），0 failed、0 skipped、exit 0；典型假设组合（正式库临时副本）分析完成；正式库/前瞻资产前后指纹一致；三项门禁 false。**

## 1. 架构设计与模块复用

### 1.1 代码与数据架构检查结论

- 基金主数据/份额：`fund_master`、`fund_share_classes`（6 位基金代码/份额代码、fund_id/share_class_id、fund_type、is_index_fund、tracking_index、benchmark）。
- 净值历史：`fund_nav_daily`（net_value 的 unit_nav/acc_nav；money_yield 的 per_10k_yield/seven_day_annual）。
- 既有收益/风险/质量：`app/fund/research/data_access.py::load_nav_series/audit_nav_series`、`indicators.py::compute_nav_indicators`、`return_contract.py`（MAX_GAP_DAYS_FOR_RETURN=15、日历月窗口/统一字段）。
- 分类与同类：`classification.py::classify_fund/index_scope/peer_group_key`。
- 研究服务接口：`engine.py::analyze_universe/analyze_fund`、`scoring.py::score_fund`、`practical_report.py`。
- API 架构：现有 `app/main.py` 使用 FastAPI + 直接 `@app` 路由、`get_connection` 同步 SQLite、HTTPException/列表/对象响应；无既有基金研究 HTTP 路由；无既有认证框架。本轮新增 APIRouter 并在 `app.main` `include_router`，沿用 FastAPI/HTTPException 风格；不发明交易接口或账户体系。
- 迁移/测试隔离：基金表由独立 `app/fund/migration.py::ensure_fund_schema` 管理；测试用 `tmp_path`/`temp_db`/`monkeypatch db_module.settings`，conftest 的 SQLite 守卫把正式库连接强制为只读；本轮同样只在 tmp_path/临时副本上建组合表。
- 数据库文件：`data/fund_agent.db` 仅做只读指纹/复制；正式库未执行组合表迁移。

### 1.2 新增模块与数据流

| 模块 | 职责 |
|---|---|
| `migrations/phase3b9_19_portfolio.sql` | 4 张组合/持仓/快照表（只增表、IF NOT EXISTS、CHECK 约束） |
| `app/portfolio/migration.py` | `ensure_portfolio_schema`（显式、幂等）、`inspect_portfolio_schema`（只读）；`PortfolioSchemaMissingError` |
| `app/portfolio/migration_cli.py` | 显式人工 CLI：`--check` 只读；`--apply` 先备份 DB 再建表；无默认自动迁移 |
| `app/portfolio/store.py` | 组合/持仓/快照 CRUD、批量导入、参数校验、主数据匹配标记；Schema 缺失时抛 503 对应异常 |
| `app/portfolio/analysis.py` | 结构/权重/类型与指数暴露/集中度、对齐后静态权重组合收益/风险、相关性、压力情景、降级与报告 |
| `app/api/portfolio.py` | Pydantic 参数模型（`extra="forbid"`）+ APIRouter 组合接口；研究只读分析 API |
| `app/main.py` | 仅新增 `include_router(portfolio_router)`，其他既有路由不动 |
| `tests/test_3b9_19_portfolio.py` | 11 项专项，全部 tmp_path/临时 SQLite/TestClient |

数据流：
`portfolio_holding`（当前）或 `portfolio_snapshot_holding`（历史快照）
→ `store._load_inputs`（主数据匹配 + `classify_fund`/`classify_type_group`/`index_scope`/`peer_group_key`）
→ `structure`（市值/权重/类型/指数方向/集中度）
→ `performance`（基金 `load_nav_series` 的 acc_nav 日期交集对齐 → 静态权重组合日收益 → 组合合成净值序列 → 复用 `compute_nav_indicators` 的窗口/年化/波动/回撤）
→ `correlations`（基金对相邻共同有效净值区间日收益 Pearson）
→ `stress_tests`（静态持仓市值冲击）→ 完整报告/API。

**重要边界**：
- 不使用单基金评分或评分权重推导组合收益/风险；`uses_fund_score_for_portfolio_metrics=False`。
- 不重复实现单基金指标：单基金窗口/年化/风险使用既有 `compute_nav_indicators`；组合层只做对齐和日收益加权后构造合成序列再交给既有指标函数。
- 不使用未来数据回测，不生成买入/卖出/申购/赎回/资金分配指令。

## 2. 数据模型和迁移说明

### 2.1 表结构（只增表）

1. `portfolio`：`portfolio_id INTEGER PK AUTOINCREMENT`、`portfolio_name TEXT NOT NULL`、`currency TEXT NOT NULL DEFAULT 'CNY'`、`created_at TEXT NOT NULL`、`updated_at TEXT NOT NULL`。
2. `portfolio_holding`（当前持仓，唯一当前状态，不等同历史）：`holding_id`、`portfolio_id`、`fund_code`、`fund_name`、`share_code`（可空）、`shares`、`market_value`、`cost_amount`、`cost_nav`、`purchase_date`、`redeem_fee_rate`、`recorded_at`，以及关联结果 `fund_id`/`share_class_id`/`match_status`/`match_reason`。
   - CHECK：6 位数字 fund/share code；非负 shares/market_value/cost_amount；cost_nav>0；redeem_fee_rate 0–1；shares 与 market_value 至少一个非空；FK portfolio。
   - 同一基金不同份额分别录入（`share_code`/`share_class_id` 区分），不做合并覆盖。
3. `portfolio_snapshot`（历史持仓快照头）：`snapshot_id`、`portfolio_id`、`snapshot_date`、`note`、`created_at`。
4. `portfolio_snapshot_holding`（快照持仓副本）：`snapshot_holding_id`、`snapshot_id`、`original_holding_id`、完整持仓字段快照；与当前表物理隔离，快照创建后是只读历史副本，后续编辑当前持仓不会改快照。

已建索引：持仓按 portfolio、按 fund/share；快照按 portfolio/date、快照持仓按 snapshot。

### 2.2 校验、匹配与迁移安全

- 参数校验（store + Pydantic）：
  - 基金代码必须为 6 位数字（结构非法 → 400/422，不入库）；
  - 负数/NaN/Inf/bool/非数字的金额、份额、成本、成本净值、费率 → 拒绝；
  - `shares` 与 `market_value` 不能同时为空；
  - 日期必须 YYYY-MM-DD；`recorded_at` 必须 ISO 日期时间；
  - 组合名称非空且 ≤120 字符；currency 3 位字母并转大写；
  - 额外字段（如 `auto_trade`、`alipay_account`）→ Pydantic `extra="forbid"` 422；直接 store 也拒绝未知字段。
- 主数据匹配：
  - 提供 `share_code`：必须匹配份额且归属 fund_code；匹配成功 `matched`；份额不存在 `unmatched_share_code`；份额属于另一 fund_id `share_code_fund_mismatch`（不强行关联）。
  - 未提供 `share_code`：按基金默认/主份额解析用于历史分析，`matched` 并记录 `match_reason`；若只有主数据无份额 → `matched_fund_only`。
  - 6 位结构合法但 `fund_master` 无代码：保留持仓并标记 `unmatched_fund_code`（不丢数据，不假装关联）；分析中明确列为 excluded/missing。
- 批量导入：先完整校验全部行，再单事务写入；任一行非法整批不写入（避免半成功）。
- 快照：`POST snapshots` 复制当前持仓到快照表；可以按 `snapshot_id` 做历史快照权重回溯，`mode="historical_snapshot_weight_backfill"`、`uses_historical_snapshots=True`；仍标记 `is_real_account_return=False`（没有交易流水/现金流，快照权重仍不是完整真实账户收益）。无快照时 `mode="static_current_weight_backfill"`。
- 迁移：`app.portfolio.migration.ensure_portfolio_schema(db)` 仅显式调用，执行 `phase3b9_19_portfolio.sql`，幂等；`migration_cli --check` 只读，`--apply` 先复制数据库备份再执行；**未在 `app.main`/`init_db`/DSH 任务中自动执行**。本轮验证只在 tmp_path 与正式库临时副本 `logs/b919_prod_work.db` 上执行；正式库未迁移、指纹未变。

## 3. API 列表

前缀 `/api/portfolios`（现有 FastAPI 应用，`app/main.py` 已挂载）：

| 方法 | 路径 | 功能 |
|---|---|---|
| POST | `/api/portfolios` | 创建组合（portfolio_name/currency） |
| GET | `/api/portfolios` | 列出组合 |
| GET | `/api/portfolios/{portfolio_id}` | 查询组合及当前持仓 |
| PUT/PATCH | `/api/portfolios/{portfolio_id}` | 更新组合名称/币种 |
| DELETE | `/api/portfolios/{portfolio_id}` | 删除组合及当前/快照数据 |
| GET | `/api/portfolios/{portfolio_id}/holdings` | 查询持仓明细 |
| GET | `/api/portfolios/{portfolio_id}/holdings/{holding_id}` | 单条持仓 |
| POST | `/api/portfolios/{portfolio_id}/holdings` | 添加持仓 |
| PUT/PATCH | `/api/portfolios/{portfolio_id}/holdings/{holding_id}` | 修改持仓 |
| DELETE | `/api/portfolios/{portfolio_id}/holdings/{holding_id}` | 删除持仓 |
| POST | `/api/portfolios/{portfolio_id}/holdings/import` | 批量导入（`{"holdings":[...]}`，原子校验） |
| POST | `/api/portfolios/{portfolio_id}/snapshots` | 创建历史持仓快照（snapshot_date/note 可选） |
| GET | `/api/portfolios/{portfolio_id}/snapshots` | 列出快照 |
| GET | `/api/portfolios/{portfolio_id}/snapshots/{snapshot_id}` | 查询快照持仓（必须属于该组合） |
| GET | `/api/portfolios/{portfolio_id}/structure` | 结构/权重/类型/指数方向/集中度（可带 `snapshot_id`） |
| GET | `/api/portfolios/{portfolio_id}/performance` | 静态权重回溯收益与风险（可带 `snapshot_id`） |
| GET | `/api/portfolios/{portfolio_id}/correlations` | 基金相关性/高相关对/不足对（可带 `snapshot_id`） |
| GET | `/api/portfolios/{portfolio_id}/stress-test` | 单基金 5/10/20% 与股票型/指数型同步 -10% 静态情景 |
| GET | `/api/portfolios/{portfolio_id}/report` | 完整组合研究报告（structure/performance/risk/correlations/concentration/stress_tests/data_quality/unavailable/key_risks/data_dates/methodology/limitations） |

错误约定沿用现有 FastAPI 风格：参数/业务校验异常 → 400（Pydantic 结构/额外字段 → 422）；不存在组合/持仓/快照 → 404；组合表未显式迁移 → 503 并提示 `migration_cli --apply`，不自动改库。没有订单、交易、申购/赎回、支付宝连接接口（测试验证 `/api/orders`、`/api/trades` 等返回 404）。本项目现有 API 无认证，本轮保持不引入账户体系；所有写接口只操作本地研究组合表，不接触真实账户；网络暴露部署时应在反向代理/应用层另行加认证（见剩余风险）。

## 4. 典型组合测试结果

### 4.1 样本来源与输入

- 没有用户真实账户/持仓数据，也没有连接支付宝；使用**正式库临时副本** `logs/b919_prod_work.db`（从 `data/fund_agent.db` 复制，正式库未写）和显式迁移脚本建组合表；典型组合是手工录入的**假设研究组合**，不代表真实持仓或推荐。
- 组合 `3B-9.19 典型研究组合（假设持仓）`，总市值 100,000 CNY，4 只基金（均为已匹配主数据）：

| 基金 | 名称 | 市值（元） | 权重 | 类型 | 份额/近似股数录入 |
|---|---|---:|---:|---|---|
| 110020 | 易方达沪深300ETF联接 | 35,000 | 35% | 指数型基金 | 21,178.75 份 |
| 000051 | 华夏沪深300ETF联接 | 25,000 | 25% | 指数型基金 | 16,231.66 份 |
| 110022 | 易方达消费行业股票 | 20,000 | 20% | 股票型基金 | 6,644.52 份 |
| 000015 | 华夏纯债债券 | 20,000 | 20% | 债券型基金 | 12,488.29 份 |

输入副本：`reports/evidence/phase3B9_19/sample_portfolio_input.json`；完整分析：`sample_portfolio_report.json`；摘要运行日志：`sample_run.log`。

### 4.2 结构结果

- `weights_complete=true`；权重分母 `sum_of_holding_market_value=100,000`；最大单只权重 **35%**；前三大集中度 **80%**；前五大 100%。
- 基金类型分布：指数型 **60%**（2 只）、股票型 **20%**（1 只）、债券型 **20%**（1 只）。
- 指数暴露（基于 `tracking_index/benchmark/index_scope` 与既有分类/基准标准化）：**沪深300 60%**（110020 + 000051）；这是现有基准文本证据归组，不代表底层股票持仓穿透。
- 所有持仓均匹配 `fund_master`/`fund_share_classes`；无未匹配。类型暴露使用互斥 `type_group`。

### 4.3 组合历史收益与风险

- **模式：`static_current_weight_backfill`（当前持仓权重静态回溯）**；`is_static_weight_backfill=true`、`uses_historical_snapshots=false`、`is_real_account_return=false`。不是真实历史账户收益，不能当回测业绩/未来预测。
- 对齐方式：所有持仓**共同有效 acc_nav 净值日期交集**；`sample_count=3,310` 个共同净值日期；`actual_start_date=2013-03-08`、`actual_end_date=2026-11-18`；最大共同日期间隔未超阈值；无排除基金。
- 窗口收益（全部 `acc_nav_cumulative_proxy`，不是官方复权总回报）：

| 窗口 | 状态 | 数值 |
|---|---|---:|
| 近 1 个月 | ok | -0.8654% |
| 近 3 个月 | ok | -8.2275% |
| 近 6 个月 | ok | -8.5746% |
| 近 12 个月 | ok | -8.4184% |
| 近 36 个月 | ok | +9.9338% |
| 成立以来累计 | ok | +129.3171%（累计收益 1.29317057） |
| 年化收益 | ok | 6.2464% |

  （数值从 `sample_portfolio_report.json` 的收益节点读取；历史收益仅描述，不是未来预测。）
- 风险（由组合合成净值序列经既有 `compute_nav_indicators` 计算，**不是单基金最大回撤加权**）：
  - 年化波动率 `0.157187`（15.72%）；
  - 最大回撤 `0.338106`（33.81%）；峰 `2015-06-12`，谷 `2016-01-28`；谷底恢复到同段前高 `2017-11-21`（663 天）；
  - 下行波动率 `0.121365`（12.14%）；
  - 实际采用日期 `2013-03-08 ~ 2026-11-18`，样本 3,310 个共同净值点；
  - 数据质量状态 `ok_with_proxy_limitations`；所有 4 只匹配且有效 acc 代理完整；收益/风险仍带 `acc_nav` 非官方总回报、连续性 `cannot_verify`、PIT 未验证限制。

### 4.4 相关性/暴露示例

- 方法：相邻共同有效净值日期的 acc_nav 日收益 Pearson；最低共同有效收益样本 **30**；`|r|≥0.8` 标记高相关（`high_positive_correlation` 另标正相关≥0.8）。
- 6 对全部可计算（`valid_pair_count=6`、`insufficient_pair_count=0`）：
  - `110020 × 000051`：r=**0.99664765**，共同有效样本 4,185（两只沪深300联接高度同向；高相关对 1 对）。
  - `110020 × 110022`：r=0.78618627，样本 3,926。
  - `000051 × 110022`：r=0.78744916，样本 3,926。
  - `110020 × 000015`：r=-0.03959538，样本 3,309。
  - `000051 × 000015`：r=-0.04132971，样本 3,309。
  - `110022 × 000015`：r=-0.04626490，样本 3,309。
- 高相关只表示历史走势相似；`underlying_holdings_overlap_known=false`，没有声称识别底层股票重叠；样本数据库无持仓穿透数据，已在 `unavailable` 与 `limitations` 披露。

### 4.5 压力测试示例（静态假设，不是预测）

- `status=ok`；`is_static_scenario=true`、`is_prediction=false`、`is_real_stress_model=false`。总市值 100,000。
- 单基金情景（每只基金分别 -5%/-10%/-20%）：以 110020 权重 35% 为例，损失分别为 1,750 / 3,500 / 7,000 元，损失比例 1.75% / 3.50% / 7.00%；其余基金按各自权重同公式。
- 同步组情景（统一 -10%，按互斥 `type_group` 分组；股票型与指数型不重叠，不相加为总损失）：
  - 股票型基金：暴露权重 20%、暴露市值 20,000 元，模拟损失 **2,000 元 / 2.00%**；
  - 指数型基金：暴露权重 60%、暴露市值 60,000 元，模拟损失 **6,000 元 / 6.00%**；
  - 债券基金不在上述两类情景暴露中，不重复计入。
- 模型不含流动性、相关性变化、汇率、税、交易成本、现金/申赎在途；不是买卖建议。

### 4.6 数据不足与降级示例（测试覆盖）

- 持仓 `market_value` 缺失：`weights_complete=false`、`total_market_value=null`、`weights=null`、所有类型分布 weight=null、集中度 null；`performance`/`stress_tests` 返回 `insufficient_data`，不是零风险。
- 未匹配基金（合法 6 位但库内无主数据，或份额属于另一基金）：保留持仓并标记 `unmatched_*`；报告中 `unmatched_holdings` 列出；performance 返回 `excluded_funds`/`insufficient_data`，不默默剔除。
- 某基金缺少 40 天数据造成共同日期跨阈值缺口：`date_alignment.gaps_over_threshold` 非空；performance `status=insufficient_data`、`series=[]`、risk `insufficient_data`，不跨缺口。
- 组合含货币基金：结构权重仍可展示；但本轮净值型组合 performance/risk 明确 `insufficient_data`（货币基金独立万份收益/7日年化口径，不混入净值型波动/回撤），相关性与该基金的配对也返回 insufficient_data。
- 相关性样本 <30 的基金对：pair `status=insufficient_data`、`correlation=null`；不生成高相关结论。
- 组合快照：创建快照后修改当前持仓，快照持仓不变；当前 mode `static_current_weight_backfill`，历史快照 mode `historical_snapshot_weight_backfill`、`uses_historical_snapshots=true`，两者权重不同；均 `is_real_account_return=false`（没有真实账户流水）。

## 5. 专项测试与完整测试结果

### 5.1 新增专项（`tests/test_3b9_19_portfolio.py`，11 项）

全部使用 tmp_path 隔离数据库/`TestClient(app)` + monkeypatch 临时库，覆盖：

1. 组合 CRUD、持仓添加/更新/删除、同一基金不同份额、非法代码/负金额/非法份额/成本净值/费率/日期/额外字段、合法不存在代码标记 unmatched、份额归属冲突标记。
2. 批量导入原子性（任一非法整批不写）、历史快照隔离（当前修改不影响快照）、当前 vs 快照权重回溯模式区分。
3. 结构权重分母、总市值、类型/产品类别/投资子类型分布、指数暴露、最大单只/前三大集中度、金额缺失不完整权重、未知类型。
4. 组合收益静态权重回溯、1/3/6/12/36 月收益、累计/年化、实际起止日期、共同日期对齐、组合最大回撤由合成序列计算（独立扫描验证）、波动率/下行波动/最差区间、追踪公式。
5. 缺失基金/未匹配/缺口/不足样本降级；组合含货币基金独立口径边界。
6. 相关性：高相关基金对、样本数、日期区间、货币/未匹配对 insufficient_data、不声称股票持仓重叠。
7. 压力测试：单基金 5/10/20% 金额/比例、股票型/指数型同步组、互斥分组不重复、静态标志、金额缺失 insufficient_data。
8. 完整报告可追溯字段与不使用单基金评分标志。
9. 组合表迁移幂等、`--check`/`--apply` 备份、不自动迁移 Schema 缺失 API 503。
10. API 创建/查询/更新/删除、持仓 CRUD、批量导入、快照、structure/performance/correlations/stress-test/report、404/400/422 参数校验、`auto_trade`/`alipay_account` 额外字段拒绝、不存在交易/下单路径 404。
11. 组合表未初始化时 API 503，提示显式 `migration_cli --apply`（不自动写正式库）。

### 5.2 测试结果与证据

工作目录 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 范围 | 结果 | 日志 |
|---|---|---|
| 新增组合专项 | **11 passed, 1 warning in 20.63s**，exit 0 | `reports/evidence/phase3B9_19/green_new_tests.log` |
| 完整 pytest（无 `--deselect`/`-k`/skip） | **4764 passed, 1 warning in 1457.29s (0:24:17)**；failed=0、skipped=0、deselected=0，exit 0 | `reports/evidence/phase3B9_19/full_pytest.log` |

完整 pytest 没有使用 `--deselect`、`-k` 或 skip；唯一 warning 为既有 Starlette/httpx 弃用提示。

## 6. 正式数据库和前瞻资产前后指纹

正式库只读访问/复制，未执行迁移、未写入；临时副本 `logs/b919_prod_work.db` 上执行的组合表迁移不属于正式库。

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

说明：开始前实际 HEAD 已包含定时任务提交 `b7ad04a`（父 `8e8b835`），因此本轮前后指纹的前瞻 registry/响应为 62 个文件、对应哈希 `c01499…` / `e00902…`；本轮未改动这些文件，前后整对象比较见下。

**前后整对象比较：完全相等（EQUAL_TO_BEFORE True）。**

## 7. 仍未解决的问题及影响

1. **静态权重回溯不是真实历史账户收益**：当前持仓没有交易流水/现金流历史，只能提供 A（当前权重静态回溯）；没有完整历史持仓/现金流时不能声称真实业绩。快照模式仅是历史快照权重的静态回溯（`historical_snapshot_weight_backfill`），同样不是完整真实账户收益。
2. **未实现真实历史组合收益 B 的完整现金流/交易建模**：本版只支持快照权重回溯并明确标注 `is_real_account_return=false`，没有现金流入流出、申购赎回、税费、分红再投资流水；若需要真实账户收益，需后续接入交易流水/持仓变动快照序列。
3. **货币基金未并入净值型组合收益/风险**：货币基金独立万份收益/7日年化口径不与净值型波动/回撤混算。当前若组合含货币基金，结构/权重/压力仍可看，但组合 performance/risk 返回 insufficient_data；后续需单独货币组合收益/流动性模型。
4. **无底层持仓穿透**：数据库没有基金底层股票持仓；`underlying_holdings_overlap_known=false`，高相关仅历史收益走势相似，不证明同一批股票，也不代表真实重复持仓完全识别。
5. **阈值是研究约定**：相关性最低 30 个共同有效收益样本、高相关 `|r|≥0.8`、压力单基金 5/10/20%、组同步 -10%、组合绝对阈值非统计校准；样本/区间不同会变化，不是预测或统计显著性。
6. **数据质量与口径限制未消失**：acc_nav 是累计净值描述性代理，不是官方复权总回报；净值连续性 `cannot_verify`、PIT 未验证；审计净值异常/缺口导致组合风险不足时不插值、不造零；组合数据依赖现有基金历史质量。
7. **收益相关性/压力测试不是因果或预测模型**：相关性只描述历史同期走势；压力测试静态市值冲击未建模流动性、汇率、相关性变化、税/交易成本、赎回限制，不是真实压力测试系统，不是买卖信号。
8. **API 认证边界**：现有项目没有认证框架，本轮保持不引入认证/账户体系；Pydantic 禁止额外字段并拒绝 `auto_trade`/`alipay_account` 等，且无交易/下单路由；若将 API 暴露到不可信网络，需要外部认证/访问控制；组合表迁移必须由操作者在授权副本/数据库上执行备份后显式 CLI，正式库本轮未迁移。
9. **样本不代表用户账户**：典型组合是公开基金数据的假设研究组合（4 只基金，100,000 元），不是用户真实持仓，也不是全市场代表样本；组合长共同区间来自历史数据倒推当前权重，不能用于实盘业绩归因或自动交易。
10. **组合表迁移尚未应用到正式库**：正式库仍没有组合表（未执行 migration），API 对正式库现有组合数据会 503 直到人工显式迁移；本轮严格遵守不修改正式数据库。旧正式库的其他历史限制（3B-9.15 迁移工具待授权等）未改变；三项业务门禁保持 false，DSH 23:00 定时任务未改。
11. **naive 时间/账户偏好**：created_at/recorded_at 为 ISO 字符串（UTC 生成）；未做用户时区/本地化、份额费用精确计算、现金头寸管理、资金分配或多币种汇率换算；currency 仅记录字符串，不进行汇率折算。

（完）
