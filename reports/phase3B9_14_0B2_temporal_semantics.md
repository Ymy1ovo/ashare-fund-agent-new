# 阶段 3B-9.14 第一批 0B-2：时间语义与数据日期可靠性

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`e5692f8e34eeb17e15bfe1ed0c2a37d9ffd2a0ed`
- 范围：基金数据层 `ingested_at`、`nav_date`、`first_observed_at`、`published_at`、AUM `report_date` 的时间语义与历史兼容。
- 结论：**完整 pytest（无 `--deselect`）4622 passed，0 failed，0 skipped，1 warning，exit 0**；正式库 SHA256/大小/mtime_ns/integrity_check 前后完全一致；前瞻 registry 与 52 个响应/元数据文件集合哈希不变；三门禁保持 False。**未在正式库执行任何迁移，未改写任何历史时间。**

## 1. 时间字段现状与问题清单

| 字段 | 修复前现状 | 问题 |
|---|---|---|
| `ingested_at`（基金主数据/净值/分红/质量等） | `app/fund/repo_base.py::now_iso()` 返回 `datetime.now().isoformat(timespec="seconds")`，本地 naive（如 `2026-11-19T13:41:30`）；被 `ingest.py`、`ingest_3b4_2.py`、`ingest_user_funds/_impl.py` 使用 | 新写入无时区信息，无法区分本地时间与 UTC；与未来 UTC-aware 时间混用可能比较/排序错误 |
| `ingested_at`（`ingest_3b4_4.py` 费率生效/经理/规模写入） | 三处硬编码 `now = "2026-11-20T13:45:00"` | 固定 naive 字符串，不是实际写入时间，也无时区 |
| `ingested_at`（`tr_layer.py` 的 `tr_index_daily_raw.ingested_at` 等） | `tr_layer.now_iso()` 也是本地 naive | 新写入仍产生 naive 时间 |
| `nav_date` 解析 | `app/fund/normalize.py::to_iso_date` 对任何带 `strftime` 的值直接取本地日期，对带时区字符串只取前 10 字符 | 带时区 UTC 时间（如 `2026-11-11T16:00:00Z`）会得到 UTC 日期 `2026-11-11`，而上海日历日应为 `2026-11-12`，净值日期提前一天 |
| `first_observed_at` | `forward_observation/store.py::record_observations` 首次创建 `first_observed_at_utc`，重复只追加 `history` | 现有实现已正确；需专项测试固化边界 |
| `published_at` | 基金正式表无该字段；前瞻 registry 条目无 `published_at`；来源为第三方 L4，无官方发布证据 | 现状正确（未知）；需专项测试防止未来被推断填充 |
| AUM `report_date`（`app/fund/ingest.py::ingest_aum`） | `AumRecord(report_date=report_date or ts[:10], ...)` | 报告期缺失时用抓取当天日期顶替，把采集时间伪装成报告期 |
| AUM `report_date`（`scripts/ingest_3b4_fund_sample.py`） | 脚本传入 `report_date=today` | 同上，用运行当天冒充报告期 |
| AUM `report_date`（`app/fund/ingest_3b4_4.py::ingest_aum`） | `report_date = p["report_date"]`，幂等查询 `report_date=?` | 源 JSON 缺键会 KeyError；空值/None 不能安全幂等；`report_date` 列在 schema 中为 `TEXT NOT NULL`，无法表达未知 |
| AUM 查询（`repository.list_aum`） | `ORDER BY report_date`（NULL/未知无明确语义） | 未知报告期没有“永不当作最新”的明确查询接口 |

## 2. 修改文件及逐项修改原因

| 文件 | 修改内容 | 原因 |
|---|---|---|
| `app/fund/repo_base.py` | `now_iso()` 改为 `datetime.now(timezone.utc).isoformat(timespec="seconds")`（形如 `2026-12-17T07:10:00+00:00`）；新增 `SHANGHAI_TZ`、`parse_timestamp_utc()`、`timestamp_sort_key()` | 新写入统一带明确 UTC 时区；提供历史 naive 与新 UTC 的兼容解析/排序键 |
| `app/fund/normalize.py` | `to_iso_date()`：对 `datetime`/pandas Timestamp 带 tzinfo 的值先 `astimezone(Asia/Shanghai)` 再取日期；对带时区 ISO 字符串同样换算；naive 值与纯日期/无时区字符串保持原日期 | 防止 UTC 转换使北京时间净值日期偏移；naive 不猜时区 |
| `app/fund/models.py` | `AumRecord.report_date: str \| None` | 允许显式表达未知报告期 |
| `app/fund/repository.py` | `add_aum`：空字符串/None 归一为 None；幂等查询改用 `report_date IS ?`（兼容 NULL）；`list_aum` 排序改为 `report_date IS NULL, report_date, aum_id`（已知日期升序在前、未知最后）；新增 `latest_aum()` 只取报告期已知的最大日期记录，仅有未知记录返回 None | 缺失报告期不兜底；未知报告期可安全幂等写入；查询不把未知当最新 |
| `app/fund/ingest.py` | `ingest_aum` 去掉 `or ts[:10]` 兜底；`report_date` 去空白后为空则 None | AUM 缺失报告期不再伪造当天日期 |
| `scripts/ingest_3b4_fund_sample.py` | 删除 `today = time.strftime(...)`，`ingest_aum(..., report_date=None)` | 样例采集脚本不再用运行当天冒充报告期 |
| `app/fund/ingest_3b4_4.py` | 三处硬编码 `now = "2026-11-20T13:45:00"` 改为 `now_iso()`（UTC-aware）；`ingest_aum` 中 `report_date = p.get("report_date") or None`、幂等查询 `report_date IS ?`、detail 增加 `report_date_status: known/unknown` | 不再写固定 naive 时间；缺失报告期安全写 NULL；证据说明明确状态 |
| `app/fund/tr_layer.py` | `now_iso()` 委托 `repo_base.now_iso()`（UTC-aware） | `tr_index_daily_raw.ingested_at` 等新写入不再产生 naive 时间 |
| `migrations/phase3b4_fund_data_layer.sql` | 新建库时 `fund_aum_history.report_date` 改为可空；唯一索引 `uq_fund_aum_natural` 使用 `COALESCE(report_date, '__UNKNOWN__')` | 新库直接支持未知报告期，且同一基金/份额/来源的未知报告期唯一 |
| `app/fund/migration_3b9_14.py`（新增） | `ensure_aum_report_date_nullable()`：检测旧表 `report_date NOT NULL` 或索引未更新时，在单个显式事务内重建表，保留全部列与行（含 `aum_id`），把 `report_date` 改为可空并重建索引；已迁移则直接 `changed=False`；`ensure_temporal_schema()` 按路径封装 | 对已有旧库的幂等迁移；不改动历史数据值；失败可回滚 |
| `app/fund/migration_3b4_4.py` | `ensure_3b4_4_schema` 末尾调用 `ensure_aum_report_date_nullable(conn)` | 保证执行 3B-4.4 迁移后旧库也获得可空 `report_date`；返回结构不变 |
| `tests/test_3b9_14_temporal_semantics.py`（新增） | 13 项专项测试 | 见第 6 节 |
| `reports/phase3B9_14_0B2_temporal_semantics.md`、`reports/evidence/phase3B9_14_0B2/`、`CHANGELOG.md` | 报告、证据日志与变更记录 | 交付要求 |

未修改：`app/fund/forward_observation/`（`first_observed_at_utc` 与无 `published_at` 的现有实现正确，仅新增专项测试覆盖）、`data/fund_agent.db`、`data/forward_observation/`、任何 `fund_nav_daily`/`daily_return` 数据、前瞻样本、DSH 任务、业务门禁。

## 3. 新旧时间格式兼容方案

### 3.1 新写入格式

- `repo_base.now_iso()`（以及委托它的 `ingest.py`、`ingest_3b4_2.py`、`ingest_user_funds/_impl.py`、`tr_layer.py`、`ingest_3b4_4.py`）统一输出：
  `YYYY-MM-DDTHH:MM:SS+00:00`（UTC，明确偏移 `+00:00`，秒精度）。
- 使用 `datetime.now(timezone.utc)`，不受运行机器本地时区影响。

### 3.2 读取/比较/排序

- 新增 `app/fund/repo_base.py::parse_timestamp_utc(value)`：
  - 带 `Z` / `±HH:MM` 偏移的 ISO 8601 字符串 → 解析为 aware datetime 并 `astimezone(timezone.utc)`；
  - 无时区的历史 naive 字符串 → 按旧代码生成时的本机时区 `Asia/Shanghai` 解释（仅用于比较/排序/展示），返回 UTC aware datetime；**不把它认定为 UTC，也不改写原字符串**；
  - 空值/非法字符串 → `ValueError`。
- `timestamp_sort_key(value)` 返回同一 UTC aware datetime，可直接用于混合格式列表 `sorted(key=timestamp_sort_key)`；不同格式不再产生 naive/aware 比较的 `TypeError`，且同一瞬间（如 `13:41:30` 上海本地与 `05:41:30+00:00`）相等。
- `normalize.to_iso_date()` 的兼容规则：
  - aware datetime/Timestamp/ISO 字符串（含 `Z`、`+00:00`、`+08:00`）→ 先换算 `Asia/Shanghai` 再取日历日；
  - naive datetime / 无时区字符串 / 纯日期字符串 → 保持原日期，不猜测时区；
  - `None`/NaT/`nan`/`--` → `None`。
- 现有 SQL 查询中，`ingested_at` 未参与任何 `ORDER BY` 或比较；`report_date` 的排序已在 `list_aum` 显式处理（见第 5 节）。其余按日期字符串排序的逻辑（`nav_date`、`as_of_date`、`ex_date`、`trade_date`）均为 `YYYY-MM-DD` 纯日期，不受本次格式变更影响。

## 4. 历史 naive 时间的处理原则

1. **不批量重写历史值**：本轮不执行任何数据 UPDATE；正式库中既有的 `2026-11-19T13:41:30` 等 naive 字符串原样保留（`db_forward_before/after.json` 中 `fund_nav_ingested_at_sample` 一致）。
2. **不把 naive 认定为 UTC**：`parse_timestamp_utc("2026-11-19T13:41:30")` 得到的是上海本地 13:41:30 对应的 UTC 05:41:30，而不是 13:41:30 UTC。
3. **只解释、不改写**：兼容解析只用于读取、排序、比较；写回原字段时仍写原始字符串（如 `FundRepository.get_master` 返回的 `ingested_at` 与写入时完全一致）。
4. **新数据一律 UTC-aware**：迁移后新写入的记录带 `+00:00`；同一张表中新旧格式可共存，通过 `parse_timestamp_utc`/`timestamp_sort_key` 比较。
5. 历史 naive 时间来自旧代码 `datetime.now()` 在本机（Asia/Shanghai）的本地时钟；如未来部署到其他时区的机器，历史 naive 值的解释需另行审计——本轮按项目运行环境约定，且不修改历史。

## 5. AUM 报告期修复前后行为

| 场景 | 修复前 | 修复后 |
|---|---|---|
| `ingest_aum(..., report_date=None)` | 写入 `ts[:10]`（当天日期）作为报告期 | 写入 `NULL`（报告期未知）；`ingested_at` 为 UTC-aware |
| `ingest_aum(..., report_date="")` | `"" or ts[:10]` → 当天日期 | 归一为 `None` → `NULL` |
| `ingest_aum(..., report_date="2024-12-31")` | 原样写入 | 原样写入（不转换） |
| 样例脚本 `ingest_3b4_fund_sample.py` | 传 `today` | 传 `None` |
| `ingest_3b4_4.ingest_aum` 源 JSON 缺 `report_date` | `p["report_date"]` KeyError；空值写入后 `report_date=?` 无法与 NULL 匹配 | `p.get("report_date") or None`；`report_date IS ?` 幂等；detail 增加 `report_date_status` |
| 重复写入同一未知报告期（同基金/份额/来源） | NOT NULL 约束下无法写入；或写入当天造成假日期 | 应用层 `report_date IS ?` 命中既有行，返回同一 `aum_id`，不重复插入、不覆盖原值 |
| 表结构 `fund_aum_history.report_date` | `TEXT NOT NULL` | 可空；唯一索引 `COALESCE(report_date, '__UNKNOWN__')` 使未知报告期也唯一 |
| `list_aum(fund_id)` | `ORDER BY report_date`（NULL 排序未定义语义） | `ORDER BY report_date IS NULL, report_date, aum_id`：已知日期升序在前，未知报告期排在最后 |
| 最新规模查询 | 无显式接口 | 新增 `latest_aum(fund_id)`：只在 `report_date IS NOT NULL` 中取最大日期，仅有未知记录时返回 `None`，不会把未知当最新 |

迁移（`ensure_aum_report_date_nullable`）：

- 只作用于临时库/未来部署时的显式迁移；**本轮未对正式库执行**。
- 检测到旧结构（`report_date NOT NULL` 或索引未使用 `COALESCE(report_date...)`）时，在显式事务中：补缺失的 3B-4.4 列 → `ALTER TABLE ... RENAME` → 删除旧索引 → 建新表（`report_date` 可空）→ 按 `aum_id` 原样复制全部列与行 → 删除旧表 → 重建索引；迁移后行数校验，不一致即抛错回滚。
- 幂等：已迁移（可空且索引已更新）直接返回 `changed=False`，不做任何写入；重复执行数据不变。
- 回滚方案：迁移前备份数据库文件；迁移在一个事务内，异常由 `get_connection` 自动回滚（专项测试验证注入异常后表结构与行完全恢复旧状态）；如需手工回滚，可在表中无 `NULL report_date` 时反向重建为 `NOT NULL`，或直接恢复备份。
- 新库：`migrations/phase3b4_fund_data_layer.sql` 已直接定义 `report_date` 可空与新的唯一索引，新建临时库无需重建。

## 6. 新增测试及完整测试结果

### 6.1 新增 `tests/test_3b9_14_temporal_semantics.py`（13 项，全部临时库/临时目录）

1. `test_now_iso_is_utc_aware_and_close_to_utc_now` — 新时间戳含明确 UTC 偏移、接近当前 UTC。
2. `test_new_ingest_writes_utc_aware_ingested_at` — 首次导入与增量刷新写入的 `fund_master`/`fund_share_classes`/`fund_nav_daily.ingested_at` 均为 aware UTC。
3. `test_utc_conversion_and_beijing_nav_date_do_not_shift` — `2026-11-11 16:00 UTC` → `2026-11-12`；`15:59 UTC` → `2026-11-11`；`Z`/`+00:00` 字符串；上海本地 datetime；naive 与纯日期不偏移；既有 `"2024-04-29 00:00:00"` 兼容。
4. `test_legacy_naive_timestamp_is_readable_and_not_treated_as_utc` — 历史 naive 可解析、与同瞬间 UTC 等价、不等同于把它当 UTC；库中历史字符串原样保留。
5. `test_mixed_timestamp_formats_sort_chronologically` — naive 与 UTC/`+08:00`/`Z` 混合排序结果正确，无 TypeError；非法字符串 `ValueError`。
6. `test_aum_missing_report_date_is_null_not_today` — `report_date=None`/`""` 写 NULL 不写当天；`ingested_at` aware UTC；重复未知报告期幂等且不覆盖原值。
7. `test_aum_explicit_report_date_preserved` — 明确报告期 `2024-12-31` 原样保留、幂等。
8. `test_aum_unknown_report_date_never_treated_as_latest` — `list_aum` 未知排最后；`latest_aum` 只返回已知最大报告期，仅有未知时返回 None。
9. `test_first_observed_at_not_overwritten_and_published_at_stays_null` — 重复观察不改写 `first_observed_at_utc`，`history` 追加两次；无 `published_at` 字段/为 None，不按首次观察或净值日推断。
10. `test_migration_makes_report_date_nullable_idempotently_and_preserves_rows` — 旧 NOT NULL 表迁移后可空、列顺序与全部行完全保留、索引含 `COALESCE(report_date`、可写 NULL 且同源未知报告期唯一索引生效；重复执行 `changed=False` 数据不变、`integrity_check=ok`。
11. `test_migration_rolls_back_on_failure` — 迁移后注入异常，回滚恢复旧表结构与原数据。
12. `test_fresh_schema_is_already_nullable_and_migration_is_noop` — 新库直接可空，迁移为 no-op。
13. `test_ingest_3b4_4_aum_ingested_at_is_utc_and_missing_date_is_unknown` — 3B-4.4 AUM 入库 `ingested_at` 为 UTC-aware，不再出现硬编码 `2026-11-20T13:45:00`；明确报告期保持原日期。

### 6.2 测试命令与结果

均在 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 日志 |
|---|---|---|---|
| RED（实现前） | `tests\test_3b9_14_temporal_semantics.py` | `1 error in 2.14s`（`ImportError: parse_timestamp_utc`），exit 2 | `red_new_tests.log` |
| 专项 | `tests\test_3b9_14_temporal_semantics.py` | **13 passed in 34.91s**，exit 0 | `green_new_tests.log` |
| 相关历史 | `test_fund_data_layer`、`test_3b5_3_user_ingest`、`test_3b5_3_1_atomic`、`test_3b5_3_2_fk_serialization`、`test_3b5_4_multi_type`、`test_3b4_4_data_gap`、`test_3b4_3_data_quality`、`test_ingest_3b4_2`、`test_3b9_13_incremental_refresh`、`test_3b9_9_forward_observation`、`test_3b5_5_quality_framework`、`test_research_3b3_fund_data`、`test_research_3b4_1_critical_sources` | **664 passed in 376.40s (0:06:16)**，exit 0 | `related_history.log` |
| 相关 tr_layer | `test_3b6_2_3_1_1_tr_layer`、`test_3b6_2_3_1_1_1_1_verify` | **64 passed in 105.96s (0:01:45)**，exit 0 | `related_tr.log` |
| 完整测试（无 `--deselect`） | 全量 | **4622 passed, 1 warning in 1575.26s (0:26:15)**；0 failed，0 skipped，exit 0 | `full_pytest.log` |

唯一 warning 为既有 `StarletteDeprecationWarning`（FastAPI TestClient / httpx），非本轮引入。

## 7. 正式数据库前后指纹

`db_forward_before.json` 与 `db_forward_after.json` 整对象比较完全相等：

| 项目 | 前 | 后 |
|---|---|---|
| SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左 |
| 大小 | 401,461,248 字节 | 同左 |
| mtime_ns | 1796087364436571000 | 同左 |
| `integrity_check` | `ok` | 同左 |
| `daily_return` 非空 | 0 | 同左 |
| `acc_nav` 缺失（净值型） | 83 | 同左 |
| `fund_nav_daily` 行数 | 245,656 | 同左 |
| `fund_master` / `fund_share_classes` | 120 / 149 | 同左 |
| `fund_aum_history` 行数 / NULL report_date | 683 / 0 | 同左 |
| `fund_nav_daily.ingested_at` 样本 | `2026-11-19T13:41:30`（历史 naive 原样） | 同左 |

未对正式库执行迁移；未修改任何历史时间或业务数据；所有写入/迁移验证均在 `tmp_path` 临时 SQLite 中完成。

## 8. 前瞻 registry 与原始归档前后校验

| 项目 | 前 | 后 |
|---|---|---|
| `data/forward_observation/registry.json` SHA256 | `9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1` | 同左 |
| `responses/` 文件数（.bin + .meta.json） | 52 | 同左 |
| 响应/元数据文件集合哈希（相对路径 + 每文件 SHA256） | `c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a` | 同左 |

三项业务门禁：`ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`。未修改前瞻代码、registry、原始响应或 23:00 DSH 定时任务。

## 9. 未解决问题与风险

1. **历史数据未迁移**：正式库 `fund_aum_history` 仍是旧 `report_date NOT NULL` 结构（本轮禁止改正式库）；未来部署时需在备份后显式执行 `ensure_aum_report_date_nullable`（或 `ensure_3b4_4_schema`），迁移本身幂等且可回滚。
2. **未知报告期幂等桶**：同一基金/份额/来源的 `report_date IS NULL` 只有一条；后续再出现未知报告期的不同规模值时不会新增/覆盖，只返回已有行。这是保守防重复策略；若业务需要保留多个未知报告期快照，需另设计。
3. **历史 naive 时间仍保留原格式**：未批量改写（符合要求）；如需统一展示/导出，可调用 `parse_timestamp_utc`，但不要回写历史字段。
4. **部分模块仍有本地 naive 时间**：`app/fund/index_layer.py`、`calendar_layer.py`、`composite_benchmark.py` 以及研究报告的 `generated_at` 等非 `ingested_at` 字段仍用本地 naive 时间（不属于本轮基金主数据时间语义范围，未修改）；如需全局统一应另立任务。
5. **`to_iso_date` 对无时区纯字符串仍只取前 10 位**：未新增严格日历校验（避免改变既有行为）；非法日期字符串不会被静默修正为其他日期，但可能返回原前 10 位。严格日历校验目前仅在前瞻解析器 `forward_observation/parse.py::_valid_date` 中具备。
6. **AUM 报告期本身的可信度未变**：`ingest_3b4_4` 的 report_date 仍是“平台观测日期”，未逐条核实等于报告期末，`period_end_verified=false`、`point_in_time_usable=false` 保持；本轮只修复“缺失时不伪造日期”与“不把未知当最新”。
7. **`published_at` 仍为 UNKNOWN**：本轮未取得任何官方发布时间证据，也未新增 `published_at` 字段；`first_observed_at_utc` 只表示首次观察时间。
8. **未做正式库迁移演练**：迁移只在临时库上验证；正式库升级需另行审批并先备份。

（完）
