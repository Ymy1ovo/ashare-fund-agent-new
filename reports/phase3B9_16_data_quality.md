# 阶段 3B-9.16 首批：首次/增量净值导入数据质量治理

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`89497d52de0ce556935d45d76ddfeab511be58c9`
- 范围：A 股场外基金首次导入、增量刷新、数据模型/Repository 写入链路的质量校验；不开发收益率计算、基金评分或交易信号。
- 结论：**新增专项 74 passed；相关历史测试 390 passed + 602 passed；完整 pytest（无 `--deselect`）4708 passed, 1 warning in 1576.93s（26:16），0 failed、0 skipped，exit 0；正式数据库与前瞻资产前后指纹完全一致；未执行任何正式数据库迁移、未修改历史记录。**

## 1. 本轮发现的真实问题与根因

| # | 真实问题 | 根因 | 影响入口 |
|---|---|---|---|
| 1 | `to_float` 只拒绝 NaN，不拒绝 `+inf`/`-inf`；`float("inf")` 可被当作有效数值 | `app/fund/normalize.py` 仅调用 `math.isnan`，未调用 `math.isfinite` | `FundIngestor.ingest_nav`、`UserFundIngestor` 首次导入、其他用 `to_float` 的字段 |
| 2 | 首次导入对净值只判断 `v is not None`，接受 0、负数、Infinity；`acc_nav` 同样未做正数/有限校验 | `app/fund/ingest_user_funds/_impl.py` 首次导入有两条重复解析分支（归组到已有本体 / 新建本体），绕过了 3B-9.13 在增量刷新中才加入的 `_parse_refresh_records` 校验 | `UserFundIngestor.ingest_one` 首次导入（含 A/C 归组分支） |
| 3 | 旧 `FundIngestor.ingest_nav` 对 unit/acc 也只判断非空，无有限/正数/日期质量校验，且坏行被静默丢弃或写入 | `app/fund/ingest.py` 使用 `if d and v is not None` 自建 `unit_map/acc_map`，没有统一校验器 | 样例采集脚本及任何直接调用 `FundIngestor.ingest_nav` 的入口 |
| 4 | `NavRepository.upsert_nav_batch` 可以直接写入 NaN/±Infinity、0/负数净值、非法日期或非法 `daily_return` | 仓储层没有任何字段校验，只有 SQLite DDL 的 NOT NULL/kind CHECK；SQLite 接受 Inf，NaN 可能变 NULL 或触发非预期错误 | 所有 `NavRepository` 直接调用方（校验绕过路径） |
| 5 | `to_iso_date` 的 `return s[:10]` 兜底接受非法日历日期和垃圾后缀（如 `2024-02-30`、`2023-02-29`、`2024-13-01`、`2024-01-02garbage`） | `datetime.fromisoformat` 抛 `ValueError` 后仍截取前 10 位，不做日历验证 | 净值解析、首次/增量导入及所有使用 `to_iso_date` 的日期字段 |
| 6 | 未来日期（如 `2099-01-01`）和明显过早日期（如 `1980-01-01`）会被接受写入 | 归一化与解析只验证可转日期，无合理区间和未来日期检查 | 首次/增量导入、Repository 直写 |
| 7 | 首次导入同一天重复记录：同值重复被字典后写覆盖（结果仍一条，但过程不可审计），**不同值冲突被最后一条静默覆盖** | 首次导入用 `unit_map[d] = v` / `acc_map[d] = v`；只有增量刷新解析器做了同日冲突检查 | `UserFundIngestor` 首次导入（含归组分支）；`FundIngestor.ingest_nav` |
| 8 | `acc_nav` 异常值（0/负数/Infinity/NaN）在首次导入路径可被写入或被静默跳过，未给出任何统计/原因 | 同 #2；`to_float` 对 NaN 返回 None 后走 `if d and v is not None` 被跳过 | `UserFundIngestor` 首次导入、`FundIngestor.ingest_nav` |
| 9 | `daily_return` 虽当前正式库全为 NULL、无采集器写入，但仓储直写对 NaN/Infinity 不设防，未来写入入口可能带入无效收益率 | `NavRepository` 未校验 `daily_return`；现有法定约束只有类型 REAL | `NavRepository.upsert_nav_batch` 及任何未来收益率写入方 |

已正确、未改动的部分：负收益率本身是正常市场数据，不拒绝；缺失 `acc_nav`/`seven_day_annual` 保持 NULL，不填 0；`first_observed_at`/`published_at` 时间语义沿用 3B-9.14；`forward_observation` 前瞻解析（Asia/Shanghai 日期、原始归档）未修改。

## 2. 修改文件与原因

| 文件 | 修改内容 | 原因 |
|---|---|---|
| `app/fund/normalize.py` | `to_float` 改为 `math.isfinite`（NaN、+Inf、-Inf → None）；`to_iso_date` 去掉 `s[:10]` 兜底，`fromisoformat` 失败返回 None；新增 `MIN_NAV_DATE = date(2001, 1, 1)` | 修复非有限值工具层放行与非法日期截取蒙混 |
| `app/fund/nav_quality.py`（新增） | 纯函数共享校验：`validate_nav_date`（严格日历 + 未来 + 最早日期）、`parse_nav_payload`（首次/增量/旧入口共用的原始行解析）、`nav_record_problems`（仓储字段级校验） | 建立统一、可测试质量规则，消除首次与增量两套解析的分叉 |
| `app/fund/repo_nav.py` | `upsert_nav_batch` 每条记录写入前调用 `nav_record_problems`；非法记录返回 `rejected`/`skipped` 并写入 `reject_details`（含字段、原因、原值）；新建行缺失 `unit_nav`/货币 `per_10k_yield` 拒绝；既有行 incoming 全 NULL 的 no-op 行为保留 | 封堵 Repository 直写绕过；保证任何入口写入前都校验；保留已有历史值保护与幂等 |
| `app/fund/ingest_user_funds/_impl.py` | `_parse_refresh_records` 委托 `parse_nav_payload(..., missing_primary_as_reject=True)`；首次导入在开启事务/写入 master/share 前调用同一解析器（`missing_primary_as_reject=False`），有质量拒绝时报 `ST_REJECTED`、无有效记录时报 `ST_FAILED`，均不写任何表；删除两处重复解析代码，统一使用解析后的 `recs` | 首次导入不再绕过校验；坏数据不产生半成品；首次/增量规则一致 |
| `app/fund/ingest.py` | `FundIngestor.ingest_nav` 改用 `parse_nav_payload`；解析拒绝时返回 `inserted=0`、`rejected`、`reject_details`，不写库；日期不一致质量留痕改用有效记录计算 | 覆盖旧采集入口，避免静默丢弃或写入坏值 |
| `tests/test_3b9_16_data_quality.py`（新增） | 74 项专项测试（见第 5 节） | TDD；全部临时库/假抓取器 |
| `reports/phase3B9_16_data_quality.md` | 本报告 | 交付 |
| `reports/evidence/phase3B9_16/` | 测试日志与正式库/前瞻资产前后指纹 | 交付 |
| `CHANGELOG.md` | 追加 3B-9.16 记录 | 交付 |

未修改：`data/fund_agent.db`（只读检查）、`fund_nav_daily` 历史记录、`daily_return` 历史值、`data/forward_observation/`、任何前瞻原始响应归档、DSH 每晚 23:00 调度任务、基金样本数量、业务门禁、评分/收益计算逻辑。

## 3. 校验规则及适用字段

| 规则 | 适用字段 | 具体行为 |
|---|---|---|
| 非有限值禁止 | `unit_nav`、`acc_nav`、`per_10k_yield`、`seven_day_annual`、`daily_return`（以及原始输入 `to_float`） | NaN、+Infinity、-Infinity、`"nan"`、`"inf"`、`"-inf"`、`"Infinity"` 等不得作为有效值；`to_float` 返回 None，解析器/仓储拒绝 |
| `unit_nav` 有限正数 | `net_value` 的 `unit_nav` | 必填主值；非空时必须为有限数值且 `>0`；`0.0`、负数、Inf、NaN 均拒绝；不得用 `acc_nav` 替代 |
| `acc_nav` 独立校验 | `net_value` 的 `acc_nav` | 可缺失（NULL）；存在时必须为有限正数且 `>0`；0、负、Inf、NaN 明确拒绝并给出 `acc_nav` 原因；不复制 `unit_nav`，不伪装成有效累计净值 |
| 货币基金收益字段 | `money_yield` 的 `per_10k_yield`、`seven_day_annual` | `per_10k_yield` 必填且有限数值；`seven_day_annual` 可缺失 NULL、存在时必须有限；`unit_nav`/`acc_nav` 不得出现在货币行（与既有 DDL 约束一致，校验层也会拒绝） |
| `daily_return` | 所有 `NavRecord.daily_return` | 存在时必须为有限数值；**允许负收益率和 0**（负收益是正常市场数据）；NaN/±Inf 拒绝；本轮不计算/不写入新的收益率 |
| 严格日期 | `nav_date` 及所有 `to_iso_date` 结果 | 先严格解析 ISO 日期/时间（带时区按 3B-9.14 换算 Asia/Shanghai），再验证真实日历日期；不再截取前 10 位；`2024-02-30`、`2023-02-29`、`2024-13-01`、`2024-04-29junk` 等返回 None/拒绝 |
| 日期合理区间 | `nav_date` | 不得晚于 Asia/Shanghai 的当天（未来日期拒绝）；不得早于 `2001-01-01`（明显过早日期拒绝）；2001-01-01 及之后的历史日期（正式库实际从 2001-12-18 起）保持兼容；闰年 2024-02-29 合法 |
| 缺失不伪造 | `unit_nav`、`acc_nav`、`seven_day_annual`、`daily_return` | 缺失保持 NULL/不写该行；不填 0；首次导入缺失主值行跳过（保持历史 `test_null_nav_not_zero` 行为），刷新对缺失主值报 rejected（保持 3B-9.13 既有行为），Repository 新建行缺失主值拒绝 |
| 重复/冲突 | `(share_class_id, nav_date, nav_kind)` | 同一日期同一字段相同值重复 → 折叠为一条/幂等 `unchanged`；同日期重复但值不同 → 显式 `同日重复且值冲突` 拒绝，不采用最后一条覆盖；不同来源既有规则（跨来源补空禁止、历史值不可改）保持不变 |
| 无效记录隔离 | 首次导入 / 增量刷新 | 首次导入在事务/建 master/share 之前解析；任何质量拒绝 → 整批 `ST_REJECTED`，不写任何表；刷新任何解析拒绝 → 整批 `ST_REJECTED`/已回滚，历史值保留；仓储逐条拒绝无效 `NavRecord`，不写该条 |
| 结构错误 | 原始响应形状 | 不是列表/映射、缺 `nav_date`、行不是对象等抛 `NavPayloadError`/`_RefreshParseError`，首次/刷新返回 `ST_FAILED`，不写库；与质量拒绝区分 |
| 原始响应 vs 标准化 | 全链路 | 原始行只在内存中解析；`fund_nav_daily` 只写标准化后的 ISO 日期与有限数值；拒绝原因中保留原值 `repr` 作为留痕；不修改/不伪造前瞻原始响应与归档；无新 raw 表/归档改动 |
| 质量有效 ≠ PIT | 全链路 | 本轮只保证写入值域与日历合法性；`published_at`/PIT 字段、`first_observed_at`、`continuity_verification` 与三门禁均未改动；质量通过仍不代表历史时点可知 |

## 4. 哪些数据会被拒绝、哪些会被标记/保留

**拒绝（不写入该记录/整批）：**

- `unit_nav`：NaN、±Inf、0、负数、非有限字符串；net_value 新建且 unit_nav 缺失。
- `acc_nav`：NaN、±Inf、0、负数；只要出现即拒绝并给出 `acc_nav` 字段原因。`acc_nav` 为 NULL/空白/缺行保持合法缺失（存 NULL）。
- `per_10k_yield`：NaN/±Inf/非数值或缺失主值；`seven_day_annual`：只要非空且 NaN/±Inf/非数值。
- `daily_return`：NaN/±Inf/非数值；负值、0 合法保留。
- `nav_date`：非法格式/不存在的日历日期、未来日期、早于 2001-01-01 的日期。
- 同日重复值冲突、非法 `nav_kind`、字段错位（net_value 带 per10k/seven；money_yield 带 unit/acc）。
- 首次导入、刷新解析阶段任何一个拒绝 → 整批不写（首次连基金本体/份额也不建）；Repository 直接写入逐条拒绝，`stats["rejected"]`/`skipped` 增加并给出 `reject_details`。

**标记/留痕但不拒绝：**

- JSON 结果：`IngestResult.status`（`rejected`/`failed`/`ingested`/`refreshed`/`already_present`）、`refresh.outcome`、`refresh.rejected`、`refresh.reasons`；旧 `FundIngestor.ingest_nav` 返回 `rejected`、`reject_details`；Repository 返回 `reject_details`（`reason`、`fields`、`detail`、来源）。
- 缺失 `acc_nav`/`seven_day_annual` 仍为 NULL，质量审计中的 `null_acc_nav` 等既有字段保留；不填 0。
- 合法负收益率（如 `-0.0567`）正常写入 `daily_return`，不视为异常；当前流水线不新计算 `daily_return`。

## 5. 专项测试与结果

新增 `tests/test_3b9_16_data_quality.py`，共 **74** 项（全部 `tmp_path` 临时库/注入式假抓取器，不联网、不访问正式库）：

- `to_float` 对 NaN、±Inf、字符串形式的 NaN/Inf/Infinity 返回 None（8 项参数化）；有限正负值仍可转。
- `to_iso_date` 对非法日历日期、垃圾后缀、斜杠日期、无意义字符串返回 None；闰年 2024-02-29 与 `YYYY-MM-DD HH:MM:SS` 兼容（8 项）。
- 首次导入拒绝非法 `unit_nav`（NaN/±Inf/0/负/nan 字符串，7 项）与非法 `acc_nav`（0/负/NaN/±Inf/字符串，7 项），断言 `ST_REJECTED`、原因含字段、`fund_nav_daily`/`fund_master`/`fund_share_classes` 0 行、内容指纹不变。
- 首次导入拒绝非法日期、未来日期、过早日期（6 项，含 `2024-02-30`、`2023-02-29`、`2024-13-01`、垃圾后缀、`2099-01-01`、`1980-01-01`）；合法闰年与正常负收益率（`daily_return=-0.0567`）保留。
- unit/acc 独立：unit 有效 + acc 缺失时 `acc_nav IS NULL`；unit 负、acc 正时只报 `unit_nav` 不报 `acc_nav`。
- 首次/增量一致性（4 项参数化 + 未来日期单测）：非法 acc/unit 值在首次导入为零写入 `ST_REJECTED`，在刷新为 `ST_REJECTED` 且历史指纹不变；未来日期同样在两边拒绝。
- 重复数据：同值重复折叠一条；冲突重复（unit 或 acc 同日不同值）首次/刷新均 `ST_REJECTED`、提示“重复/冲突”、不写/不改历史。
- Repository 直写校验（11 项参数化）：NaN/±Inf/0/负 unit、0/负/Inf acc、NaN/±Inf daily_return → `inserted=0`、`rejected=1`、`skipped=1`、`reject_details` 字段/原因正确、DB 0 行；6 项非法日期直写同样拒绝；合法负 `daily_return` 可写入并读回。
- 首次货币基金非有限 `per_10k_yield`/`seven_day_annual`（5 项）拒绝；`seven_day_annual=None` 正常存 NULL。
- `FundIngestor.ingest_nav` 对 Inf/0 unit、负/NaN acc 拒绝且 `rejected`/`reject_details` 明确、不写库；未来日期拒绝。
- 历史兼容：模拟历史 naive `ingested_at` 的既有行在错误刷新后原样保留（含 `ingested_at`）；随后合法刷新新增日期，旧两行逐字段不变、新行正确写入。

### 测试命令与结果

均在 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 日志 |
|---|---|---|---|
| RED（实现前） | 新增专项 | **68 failed, 6 passed in 52.72s**，exit 1 | `red_new_tests.log` |
| 专项 | `tests\test_3b9_16_data_quality.py` | **74 passed in 51.66s**，exit 0 | `green_new_tests.log` |
| 相关历史 1 | `test_fund_data_layer`、`test_3b5_2_code_lookup`、`test_3b5_3_user_ingest`、`test_3b5_3_1_atomic`、`test_3b5_3_2_fk_serialization`、`test_3b5_4_multi_type`、`test_3b5_5_quality_framework`、`test_3b9_13_incremental_refresh`、`test_3b9_14_temporal_semantics`、`test_3b4_3_data_quality`、`test_ingest_3b4_2` | **390 passed in 404.52s (0:06:44)**，exit 0 | `related_history.log` |
| 相关历史 2 | `test_3b9_6_nav_view`、`test_3b5_1_fund_research`、`test_3b4_4_data_gap`、`test_3b9_15_migration_cli`、`test_3b9_9_forward_observation`、`test_research_3b3_fund_data`、`test_research_3b4_1_critical_sources`、`test_3b5_5_quality_framework`、`test_3b5_4_multi_type`、`test_3b5_3_user_ingest` | **602 passed in 239.95s (0:03:59)**，exit 0 | `related_history_2.log` |
| 完整测试（无 `--deselect`） | 全量 | **4708 passed, 1 warning in 1576.93s (0:26:16)**；0 failed，0 skipped，exit 0 | `full_pytest.log` |

## 6. 正式数据库与前瞻数据资产

仅对正式库做只读检查（未执行任何写入/迁移/历史记录修改）：

| 项目 | 前 | 后 |
|---|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左（完全一致） |
| 大小（字节） | 401,461,248 | 同左（完全一致） |
| mtime_ns | 1796087364436571000 | 同左（完全一致） |
| `integrity_check` | `ok` | `ok` |
| `fund_nav_daily` 行数 | 245,656 | 245,656 |
| `fund_master` / `fund_share_classes` | 120 / 149 | 120 / 149 |
| `daily_return` 非空 | 0 | 0 |
| `acc_nav` 缺失（净值型） | 83 | 83 |
| `fund_aum_history` 行数 / NULL report_date | 683 / 0 | 683 / 0 |

- 正式库 `fund_nav_daily` 只读抽查：日期范围 `2001-12-18 .. 2026-11-23`；`net_value` 214,466 行、`money_yield` 31,190 行；`unit_nav <= 0` 0 行、`acc_nav <= 0` 0 行、`daily_return` 非空 0 行、未来日期 0 行；这些只是只读统计，**没有对历史数据做任何更新或清洗**。
- 前瞻 `registry.json` SHA256：`9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1`（前：同值，后：同值）；`responses/` 文件数 52；响应/元数据文件集合哈希 `c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a`（前：同值，后：同值）。
- 三项业务门禁保持 `ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`。
- `reports/evidence/phase3B9_16/prod_forward_before.json` 与最终后验指纹文件 `prod_forward_after.json` 整对象比较：**完全相等**（`EQUAL_TO_BEFORE True`）。

## 7. 尚未解决的问题与后续风险

1. **历史存量数据未清洗/未迁移**：正式库已有 245,656 行历史净值保持原样（本轮禁止修改历史记录）；本轮只阻止新的无效数据进入。若未来要对历史异常值做治理，需要单独审批的数据修复方案与备份/回滚流程。
2. **未新增数据库 CHECK 约束**：修订 DDL 需要正式库迁移，而本轮禁止迁移；目前防线在应用层解析/校验/仓储。绕过应用层直接执行 SQL 仍可写入不符合值域的数据（例如手工 INSERT `-1` 到 `unit_nav`），未来可考虑新增约束迁移，但必须在授权窗口做。
3. **严格日期改变历史行为边界**：`to_iso_date` 对 `YYYY/MM/DD`、垃圾尾缀、非法日历日期由原先返回截取字符串改为 None；这是有意的质量修复；若旧调用方依赖宽松截取会得到 None（缺失）而非非法日期，相关测试已通过。
4. **累计净值与单位净值的相对关系未新增规则**：本轮要求 valid finite positive + 独立字段校验；未强制 `acc_nav >= unit_nav`（避免对折算/特殊份额产生误判），只读正式库当前无 `acc_nav < unit_nav` 行。未来若确认业务口径，可另立规则。
5. **货币基金 `per_10k_yield` 负值**：沿用既有增量刷新规则，仅要求有限数值，未拒绝负值（个别货币基金阶段性负收益可能是真实数据）；如业务要求非负需另行确认。`seven_day_annual` 同理允许有限负值。
6. **`daily_return` 目前无采集写入方**：本轮只在仓储层校验“若提供则必须有限”，不计算收益率；负收益率已测试允许。后续收益率计算/回填必须另行遵守该口径，并注意质量有效不等于 PIT 可用。
7. **原始响应归档仍不在本轮范围**：`UserFundIngestor`/`FundIngestor` 仍只保存标准化后的 `fund_nav_daily`（拒绝原因中保留 raw repr）；本轮未新增 raw 响应表或改动前瞻原始响应/registry；如需审计级原始响应持久化，需另批设计与存储审批。
8. **`first_observed_at`/`published_at`/PIT 未改变**：本轮只修数据质量，不把质量有效当 PIT；历史 PIT 缺口仍由后续阶段处理。

（完）
