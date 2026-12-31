# P0-1 受限版实施方案（存续 ETF 双源行情与质量底座）

> **版本/基准**：基于 `e9824ac1c5bdf3d1662d59a18fd3e548175b0eba`（P0-0 实测报告）；遵循 W28/W28.1/W28.2 的 PIT、可信等级、版本管理与 tombstone 规则。  
> **本轮性质**：仅提交实施方案设计；**不修改生产业务代码、不修改生产数据库、不启动全市场采集、不购买 Tushare Token 或其他服务、不进入 W29、不新增数据源实验**。  
> **首期边界**：只做 **存续 ETF**；以 **Baostock + AKShare/新浪** 为双源；**东方财富暂不作为核心依赖**；先建立原始行情留存、批次来源、双源差异/缺失日期/零成交量检查和统一截止时间，再谈扩大范围或回测使用。**P0-0 的 15 只小样本表现不代表全市场 ETF 均可靠，不允许据此直接认定全市场可用。**

## 一、目标、范围与非目标

### 1.1 首期目标（P0-1A 受限版）

1. 对**当前存续 ETF** 形成可追溯的每日快照清单（记录快照日期、来源、批次、采集时间、状态），不把当前快照反推为历史退市/历史池。
2. 以 Baostock（主历史源，原始/前/后复权）和 AKShare/新浪（独立原始源）采集/回填存续 ETF 日线原始 OHLCV/成交额，保留每次请求的原始响应、来源、参数、抓取时间、批次与哈希。
3. 建立可执行的日级质量门禁：交易截止日/盘中拦截、Baostock vs 新浪双源价格/成交量/成交额对账、缺失交易日检查、零成交量/零成交额异常检查、OHLC 合法性与重复检查。
4. 按 W28 的 A/B/C/D 与版本规则落库：明确哪些数据可进入 `research_backtest`、哪些仅辅助参考、哪些必须隔离；任何回测记录完整披露 `availability_mode/availability_mix/as_of_cutoff/data_version_batch_id/excluded_data_count` 等字段。
5. 形成 staged/影子运行验收报告，宁可少用数据，也不静默拼接、前向填充或把未验证数据送入回测/决策。

### 1.2 明确不做（P0-1A 非目标）

- 不含退市 ETF、清盘基金、历史退市名单发现与全生命周期（属 P0-2；P0-1A 不声称修复幸存者偏差）。
- 东方财富 push2 的 `fund_etf_hist_em`/`fund_etf_spot_em` 不作为核心依赖，不在本方案自动重试或恢复；如未来启用，须另行通过限流治理评估。
- 不购买/接入 Tushare Token 或其他付费源；Tushare 退市覆盖仍未实测。
- 不把 Baostock 前/后复权单独作为已验证复权事实；不复权跨源验证完成前，只作辅助参考。
- 不做历史 PCF/IOPV、历史份额全量、公司行动全自动解析、全市场场外基金、宏观全量、策略/参数修改。
- 不启动 W29，不修改生产代码或数据库；本方案批准后仍需单独的实施授权。

## 二、数据源角色与禁止依赖（基于 P0-0 实测）

| 数据源 | 首期角色 | 允许用途 | 限制/禁止 |
| --- | --- | --- | --- |
| **Baostock 0.9.4** | 历史行情主源（raw/qfq/hfq）与存续 ETF 候选清单 | 15/15 小样本 raw/qfq/hfq 均返回；可提供 `tradestatus`；匿名 `login()` 无 Token | 全历史查询较慢（P0-0 单次 1.326~10.245 秒）；基本资料覆盖不足（全库 1774 只 type=5 仅 1 只 status=0，退市样本 510260/510110 basic 为空）；不能用于退市名单全量发现；P0-1A 仅取存续 status=1 并需与交易所清单/快照比对 |
| **AKShare 1.20.36 / 新浪** | 独立原始行情第二源（仅 raw） | `fund_etf_hist_sina` 15/15 成功且含退市代码（已知代码）；无复权字段 | 不提供 qfq/hfq；P0-0 观察到 159915/159934/159895 存在零成交量/零成交额异常日，必须按异常规则隔离；不能单独作为复权/成交量唯一依据；历史起点可能晚于上市日 |
| **交易所官方披露/官方清单（辅助）** | 存续 ETF 清单对账与交易日历/公告参考 | 用于校验存续状态/代码、交易日历、必要的官方公告；P0-0 已确认官方公告与交易所规模接口可访问 | 首期不做大规模网页抓取；官方公告/份额等不自动进入核心回测；涉及第三方页面抓取需合规确认；本方案不新增采集动作 |
| **东方财富（AKShare Eastmoney）** | **非核心、默认禁用** | P0-0 限流前探索性可用仅作历史事实记录；P0-1A 核心流水线不依赖 | P0-0 正式批次 `fund_etf_hist_em` 55 次 + `fund_etf_spot_em` 1 次触发 `Push2RateLimitError` IP 限流；禁止作为无节流主源，禁止在核心路径自动重试/绕过 |
| **Tushare Pro** | 不在首期范围 | 仅保留为未来低成本补充候选 | 无 Token；P0-0 未 API 实测，文档未承诺退市历史覆盖；本轮不购买、不调用 |

## 三、数据范围、交易日截止与采集批次规则

### 3.1 存续 ETF universe 快照

- 每次批次生成 `universe_snapshot_date`（= 最新完整交易日 T）与 `universe_snapshot_batch_id`，清单来自批次时刻可核验的存续清单（优先交易所官方列表/公告，Baostock `query_stock_basic` `type=5,status=1` 为交叉来源；仅保留**存续** ETF）。
- 每条 universe 记录必须含：`code`、`exchange`（SSE/SZSE）、`name`、`status`（仅 ingestion-time snapshot）、`source_id`、`batch_id`、`fetched_at`、`availability_level`、`available_at`、`row_hash`；不得只写“当前名称/当前类型”而不留快照证据。
- **禁止历史时点复用**：当前存续快照仅可用于快照日期之后的前瞻观察/受限研究；不得把今天的存续 ETF 清单当成历史任意日期的 universe（会重新引入幸存者偏差）。历史回测的 universe 需 P0-2 生命周期；P0-1A 不提供历史 as-of 全市场存续池。P0-1A 研究回测若运行，只能使用 P0-1A 上线后的连续快照窗口，并明确 `universe_basis='post_p0_1_snapshot_only'`；之前的日期不得伪装为 PIT universe。

### 3.2 统一交易日截止与盘中拦截（硬规则）

- **T 定义**：以官方交易日历（现有 `trade_calendar`/交易所日历，需质量校验）确定最新已收盘交易日 `T`；`T` 的收盘截止时间为 `T 15:00:00+08:00`。若批次在交易日 15:00 前或盘中运行，则有效截止只能取上一已收盘交易日；若在非交易日运行，取最近已收盘交易日。
- **批次时间窗口**：建议每日收盘后（如 `T 日 18:30` 之后，具体时间由产品负责人确认）串行执行；`data_cutoff = T 15:00:00+08:00`；`as_of_cutoff` 记录批次实际数据截点（不得晚于采集实际时间，建议为 `T 日 15:00` 之后且带时区）。
- **盘中数据禁止**：任何 `trade_date > T` 或来源返回当日未收盘行（尤其类似 P0-0 中东方财富盘中返回 2026-12-31 未收盘行的情形）必须**拒绝进入规范行情表**，记 `QUARANTINE_INTRADAY_OR_FUTURE_DATE`，并计入排除数；不得以任何方式补齐/截断/猜测收盘价。
- 若 `T` 日数据源尚未更新（Baostock/Sina 最新日期 `<T`），不得用前一日数据填充 `T`，应记录 `SOURCE_LAG`/`MISSING_DATE`，批次状态 `partial`，后续按重试队列处理；研究回测只使用完整日，缺失日按隔离规则处理。

### 3.3 采集批次、来源与原始留存

- 每批一个 `batch_id`：建议 `p0_1_YYYYMMDD_active_etf_01`（同一批次补采/重跑生成新批次并关联 `parent_batch_id`，不得覆盖旧批次）。`data_version_batch` 记录：`data_domain='etf_active_daily'`、`run_mode`（full/backfill/incremental/correction）、`as_of_cutoff`、`started_at/finished_at`、`status`、`rows_in/rows_out`、`dataset_hash`（按表名+键排序的规范 `row_hash` 聚合）。
- 每次接口调用写 `ingest_observation`：`batch_id`、`source_id`（`baostock`/`akshare_sina`）、`interface_name`、请求参数（code/start/end/adjustflag）、`started_at/fetched_at/finished_at`、HTTP/错误码、`raw_id/raw_sha256`、`rows_in/rows_out`、`outcome ∈ {insert, update, unchanged, partial, error, dry_run}`。**重复采集内容无变化要记录 unchanged 观测，但不制造新修订版本**。
- 原始响应/文件存档到本地 `data/raw/p0_1/<source>/<date>/<batch>/...`（不入 Git；不提交密钥/账号），`raw_ingest_object` 保存：`source_id`、接口名、请求参数、URL/来源、HTTP/状态/错误、抓取时间、`published_at`（第三方历史源通常为 NULL，不伪造）、`sha256`、字节数、存储路径、解析器版本；同一内容按 `(source_id, interface_name, sha256)` 去重，不重复存大对象。
- 原始响应、解析结果、批次 manifest 必须可互相追溯；不得只保留清洗后的表而丢弃原始/哈希/批次信息。
- **节流/重试**：Baostock 与新浪均串行，不并发；建议每次请求间隔 `0.3~0.5s`，超时（如 Baostock 45s）与最多 2 次有限重试（仅在网络超时/临时错误，不含限流）；遇到限流/封禁立即停止并记录，不做快速重试或换 IP；**核心流水线不调用东方财富 push2 接口**。

## 四、双源核对与异常检查规则（P0-1A 必须实现）

以下阈值是**建议基线**（需产品负责人在实施前确认并版本化到配置/规则表，不得散落硬编码到策略）：

| 规则 ID | 检查对象 | 判定/阈值（建议） | 处理/门禁 |
| --- | --- | --- | --- |
| CUT-01 | 交易日截止 | `trade_date <= T` 且 `T` 为官方交易日；行日期时间不得晚于 `data_cutoff`；盘中/未来日期一律拒绝 | 阻断该行入库；`QUARANTINE_INTRADAY_OR_FUTURE_DATE` |
| UNIV-01 | 存续池快照 | 每条 ETF 有快照日期、来源、批次、抓取时间；与官方清单/Baostock status 对账差异逐条记录 | 缺失来源/状态的 ETF 不进当日快照；不得用当前快照冒充历史 |
| DATE-01 | 交易日期集合（Baostock vs 新浪） | 在共同覆盖窗口（两者均有数据的起止区间）内，若某官方交易日仅一方有行 → `DATE_MISSING`；若某源起点晚于另一源/上市日 → 早期日期归 `COVERAGE_GAP_AUX`，不能当作双源已验证 | 缺失日/仅单源日不进入双源已验证数据集；**禁止前向填充**；按标的/日期隔离并计入 `excluded_data_count` |
| PRICE-01 | 开盘/最高/最低/收盘（OHLC） | `abs(A-B) >= 0.001 元` 或 `rel(A,B) >= 0.05%`（任一超限）→ `PRICE_CONFLICT`；否则一致（含最小变动单位/舍入容差内） | 冲突日期隔离；保留双源原值与哈希；人工复核前不得进入回测；不得静默选一方 |
| VOL-01 | 成交量（统一为股） | 若一方 volume=0 而另一方>0，或 volume=0 但当日 OHLC 有明显振幅/成交迹象 → `ZERO_VOLUME_ANOMALY`；双方>0 时 `abs_diff > max(100股, 0.01%×max(A,B))` → `VOLUME_CONFLICT` | 零量异常/冲突日期隔离；隔离该源量额，不用新浪 0 值填补；若双方均 0 且有停牌/公告证据则标 `suspended_no_trade`，不当作正常交易日收益 |
| AMT-01 | 成交额（元） | 零与非零不一致 → `ZERO_AMOUNT_ANOMALY`；双方>0 时 `abs_diff > max(1元, 0.01%×max(A,B))` → `AMOUNT_CONFLICT` | 同 VOL-01；对舍入级差异仅记录 INFO/WARN，不静默删除 |
| OHLC-01 | 单源结构合法性 | `low <= open/close <= high`、四个价格 >0、high>=low、成交量/额非负、同日期不重复 | 非法/重复行隔离，写质量问题，block 该 symbol-date |
| SUSP-01 | 停牌/零量尾段 | Baostock `tradestatus` 与 volume=0 联动检查；零量但 tradestatus=1（如 159895 尾段）或 tradestatus=0 与行情不一致 | 不能仅凭 tradestatus 判停牌/最后交易日；标 `SUSPENDED_OR_ZERO_VOLUME_UNVERIFIED` 并隔离该日，不以收益 0 继续持有 |
| ADJ-01 | 复权价/复权因子（Baostock only） | qfq/hfq 与 raw 因子 >0、连续、变化仅能由已知事件解释；P0-0 仅 4 只样本出现非 1 因子，其余 11 只为 1；新浪无复权 | **单源复权仅作辅助参考**，不进入 P0-1A 双源验证回测；不因 P0-0 表现良好就认定复权可靠；等待后续 Tushare/公告交叉验证 |
| ADJ-02 | 分红/公司行动一致性 | 若存在官方/第三方分红事件但复权因子=1 或无法解释 → 标 `ADJUSTMENT_UNVERIFIED` | 辅助/隔离；不作为已验证复权数据；不伪造公司行动 |
| UNIT-01 | 单位/字段 | 成交量统一为股（若未来出现手单位需显式换算并记录原始单位）；字段名/列数变化告警 | 单位/字段缺失或变化 → 阻断该批次/该源并写接口变更报告 |
| PIT-01..05 | W28 PIT/版本规则 | 遵循已验收 W28/W28.1/W28.2：非 D 级来源/可用时间/记录时间完整；D 级允许 NULL 但不进 strict/research；同源修订留旧版本；重复不变不造修订；多源冲突记录；源删除 tombstone；as-of 唯一版本与 tombstone 不回退 | 违反则阻断批次/查询；详见 W28 §5.3 |
| BATCH-01 | 批次/来源/原始证据 | 每行可查 batch_id/source_id/raw_id/row_hash；批次 manifest 哈希可复现；原始对象 SHA 可回查 | 缺失即阻断发布与回测 |

**对 P0-0 已发现异常的强制回归**：

- 新浪 `159915`/`159934`/`159895` 的零成交量/零成交额异常日必须被 `ZERO_VOLUME_ANOMALY` 检出并隔离，不能作为“真实零成交”。
- `511260`（27 个收盘差异日，最大 0.322%）、`511010`（6 日，最大 0.108%）及 `510300`/`510500`/`513050` 的 0.001~0.002 元差异必须按 PRICE-01 隔离/复核（阈值待产品负责人最终确认）。
- 新浪对 `510500`、`159915`、`512480`、`513100`、`513050`、`511010`、`511260` 等缺失日期必须被 DATE-01 检出；不得用前向填充补齐。
- Baostock 历史尾段（510260/510110 停牌尾段、159895 零量尾段且 tradestatus 仍 1）必须按 SUSP-01 隔离处理。

## 五、PIT 可信等级、版本管理与回测准入矩阵

### 5.1 可信等级与可用时间（对齐 W28/W28.1/W28.2）

| 数据类别 | 来源/等级 | 证据与可用时间规则 | 允许的用途 |
| --- | --- | --- | --- |
| **双源验证通过的原始日线**（存续 ETF；Baostock raw 与新浪 raw 在 OHLC/量/额/日期上均通过检查） | **历史回填：`C_vendor_estimate`**（无逐行官方发布时间；`published_at=NULL`，`availability_level='C'`，`availability_basis='vendor_lag_assumption'`）；**上线后每日实时采集：`A_live`**（真实记录批次采集完成时间） | 历史 C 级统一研究滞后假设建议 `available_at = T+1 10:00:00+08:00`（仅研究假设，需产品负责人确认；不能称 A/B）；上线后 A_live `available_at = max(fetched_at, data_cutoff)` 且仅从系统上线运行后的批次开始；所有行记录 `source_id/raw_id/batch_id/row_hash/recorded_at` | 历史 C：**仅 `research_backtest`**，必须 `availability_mode='research_backtest'`、`includes_c_level=true`、`strict_pit_eligible=false` 并披露 `availability_mix`；A_live 上线后经过质量门禁可用于 `strict_pit` 前瞻观察（不得倒推历史）；均不可早于 `available_at` 成交 |
| **Baostock qfq/hfq 复权价**（单源） | `C`（单源辅助，`availability_basis='single_source_adjusted'`） | 仅由 Baostock `adjustflag=2/1` 提供，未完成跨源复权验证；因子统计保留；不伪造因子 | **仅 `auxiliary_reference`**；不进入 P0-1A 双源验证回测的自动化业绩计算；研究展示需显式“单源复权未验证”标签 |
| **单源日期/覆盖缺口数据**（仅 Baostock 有、或仅新浪有，且非官方已验证） | `auxiliary_reference`（保存可追溯但不进双源验证集） | 记录 `single_source_auxiliary` 标记与缺失原因 | 只能辅助人工核对/调查；不得用于 `research_backtest` 自动结果；不得前向填充成双源数据 |
| **新浪累计分红、交易所规模/PCF（若接入）** | 辅助参考（分批/口径限制） | 新浪分红覆盖不全且可能为 0；规模接口仅测试日期/区间，PCF 仅最新；未纳入 P0-1A 核心验证 | 仅辅助参考/人工核对；不进入 P0-1A 回测核心；P0-1A 不要求实现 |
| **当前存续 universe 快照** | `A_live`（快照采集时间）仅用于快照日之后的前瞻研究 | 有快照时间/来源/批次；不能回溯历史；不包含退市 ETF | 仅用于上线后前瞻观察/受限研究 universe；**禁止用于历史任意日期回测**（幸存者偏差未解决） |
| **任何质量冲突/隔离数据**：PRICE_CONFLICT、VOLUME/AMOUNT_CONFLICT、ZERO_VOLUME_ANOMALY、DATE_MISSING、OHLC 非法、重复、盘中/未来日期、SUSP-01 未决、未解决 `data_conflict_log`、tombstone/撤销记录、D 级未知 | `D`/`conflict_quarantined` | `available_at=NULL`（若 D）或保持冲突记录；保留原值与来源；进入质量隔离队列 | **禁止进入 `strict_pit` 和 `research_backtest`**；仅描述性统计/人工复核；回测必须计入 `excluded_data_count` 并披露原因；不得静默选择一方、不得前向填充 |

- **B 级规则**：P0-1A 不把 Baostock/新浪历史数据标 B；只有产品负责人明确批准的官方披露时间规则才可产生 B（例如官方交易所固定披露时间），且须有 `data_availability_rule.approval_status='approved'` + 批准人/时间/证据；未批准不得用于 strict。
- **D 级未知**：所有无法确认来源/可用时间/冲突状态的数据按 D 保存（`available_at=NULL`），不得为满足约束伪造时间；只能描述性统计/人工复核；W28.1 DDL/质量规则继续适用。

### 5.2 版本管理与冲突处理（对齐 W28/W28.1/W28.2）

- **首次采集**：规范表 `revision_no=1`，写 raw/observation/batch/hash；历史回填标 `backfill_flag=1`。
- **重复采集无变化**：只写 `ingest_observation(outcome='unchanged')` 与批次；不增 `revision_no`、不写 `data_revision_log`、不改旧 `available_at`。
- **同源修订**：同源给出新值/更正 → 旧版本整行归档 `data_revision_log(record_state='superseded')`，当前行 `revision_no+1`，保存新版本源修订时间（若源无则 `revised_at=NULL`）与实际抓取时间；旧 as-of 查询保留旧值。
- **多源冲突**：Baostock 与新浪候选分别写 `fact_source_observation`；冲突写 `data_conflict_log`（`open`/`quarantined`）；P0-1A **默认隔离不自动选源**；只有经批准 `field_priority_rule` 且同优先级唯一时才可 `auto_resolved`；人工解决后写 `manual_resolved` 并生成新 revision；未决冲突键不进 strict/research。
- **源删除/撤销**：不得物理 DELETE；归档旧版本 + 当前标记 `is_tombstone=1`，新 revision；tombstone 按 W28.2 规则参与版本排序（不可在排序前过滤，最新为 tombstone 返回 UNAVAILABLE，不回退旧版本；D 级 NULL 时间 tombstone 隔离）；恢复需更高 revision ACTIVE。
- **唯一性/查询**：`data_revision_log UNIQUE(table_name,row_key_json,revision_no)`、当前表自然主键（如 `(code,trade_date)`）、`fact_source_observation`/`data_conflict_log` 唯一键；as-of 查询按 W28.2 顺序筛选/排序，禁止 `WHERE is_tombstone=0` 预过滤；同一 `(table,key,cutoff,mode)` 最多一个规范版本。
- **回测记录强制字段**：按 W28 §5.2.1 记录 `availability_mode`、`availability_mix`（A/B/C/D 计数与占比、B 批准规则 IDs）、`as_of_cutoff`、`data_version_batch_id`、`excluded_data_count`、`excluded_reason_mix`、`includes_c_level`、`strict_pit_eligible`；P0-1A 历史回测含 C 必须标 `research_backtest` 且 `strict_pit_eligible=false`，禁止包装严格 PIT。

## 六、建议的落库与代码边界（设计，不执行）

### 6.1 复用 W28 已验收设计的最小表集合

- **通用治理表**：复用 W28/W28.1 设计的 `data_source_registry`、`raw_ingest_object`、`data_version_batch`、`ingest_observation`、`fact_source_observation`、`data_conflict_log`、`field_priority_rule`、`data_revision_log`、`data_availability_rule`、`data_quality_run`、`fund_data_quality`；不另造一套平行 PIT 表。
- **规范行情表**：复用/扩展现有 `etf_daily_prices`（不重建大表；按 W28 §6.4 增补 PIT/source/batch/revision/is_tombstone/row_hash/recorded_at 等列）与 `etf_pool`；P0-1A **只把通过双源原始验证的当前规范行写入**；未通过检查的候选留在 `fact_source_observation`/`data_conflict_log`/质量表，不覆盖已发布规范行。
- **建议的最小新增快照/辅助结构（仅设计）**：
  - `etf_universe_snapshot(snapshot_date, code, exchange, name, status, source_id, batch_id, fetched_at, availability_level, available_at, row_hash, PK(snapshot_date, code))`：只保存快照，不覆盖历史；仅用于前瞻及溯源，不用于历史回退。
  - `etf_daily_adjusted_aux(code, trade_date, source_id, adjust_type, adjusted_open/high/low/close, implied_factor, batch_id, availability_level='C', row_hash)`：**单源辅助表**，仅存放 Baostock qfq/hfq 参考，不进入规范验证行情表；P0-1A 不作为回测核心输入。
- **不新增/不修改**：不迁移 35.6M 行市场库大表；不新建第三个数据库；不修改策略表/参数；不执行 DDL（未来实施需新 `migrations/*.sql` 并单独审批）。

### 6.2 未来实施模块建议（本轮不写代码）

- 采集适配器：Baostock 适配器（仅存续清单 + raw/qfq/hfq，串行/限速/超时）、新浪适配器（raw）；统一返回原始对象 + 归一化记录 + 观测日志；**不引入东财 push2 核心路径**。
- 协调器/质量引擎：执行 CUT/UNIV/DATE/PRICE/VOL/AMT/OHLC/SUSP/ADJ/BATCH 等规则；输出 `QUARANTINE`、`WARN`、`PASS` 状态及依据；把冲突/隔离写入 `data_conflict_log`/`fund_data_quality`/`data_quality_run`。
- PIT/版本仓库：按 W28.2 规则写当前表/观测/修订日志；支持按 `as_of_cutoff` 查询返回 `availability_mix`、`excluded_data_count`、`UNAVAILABLE` 原因；旧模块/旧 API 保持不修改（W29+ 另批）。
- 批次与报告：生成每批 raw manifest、质量摘要、隔离清单、双源差异报表和覆盖率；批次失败/部分成功显式状态，禁止静默通过。

## 七、实施顺序与验收（仅方案）

1. **阶段 0：方案与阈值确认**（本轮结束点）：产品负责人确认 P0-1A 范围、双源阈值（PRICE-01/VOL-01/AMT-01）、交易日截止调度时间、C 级滞后假设（建议 T+1 10:00）、准入矩阵与无法接受的全市场条件。未确认前不写生产代码、不采集。
2. **阶段 1：离线 dry-run/影子采集（需另行授权）**：仅运行存续 ETF 清单 + Baostock/Sina 原始采集与本地质量检查/质量报告（不写生产库）；验证成交量单位、盘中拦截、缺失日期、零量异常、冲突隔离、raw 哈希和批次 manifest；如发现任何系统性冲突，停止并修正规则而非放宽阈值。
3. **阶段 2：全量存续 ETF shadow 对账**：对当前存续 ETF 做一次全量双源影子对账（非全市场采集任务长期化，先作为验收跑）；产出股票级覆盖率、缺失日期分布、OHLC/量/额冲突分布、零量异常清单和原始证据；**该阶段只报告，不自动进入回测/决策**；产品负责人复核后才决定是否进入阶段 3。**不得用 P0-0 12 只存续样本表现良好代替全量存续 ETF 可靠性验收**。
4. **阶段 3：受限生产运行**：只有通过双源验证、无隔离的原始日线进入 `research_backtest`（历史 C 级注明警告）；系统上线后每日 A_live 批次按交易日截止时间进入前瞻/严格模式；所有隔离记录在报告中可见，回测记录的 `availability_mix`/`excluded_data_count` 强制完整。任何未通过项不得绕过门禁。

### 验收清单（未来实施必须逐项通过）

- [ ] 批次只包含 `trade_date <= T` 的完整已收盘日；构造盘中/当日未收盘输入必须被 CUT-01 拒绝并计数。
- [ ] 原始响应/字节/SHA/请求参数/批次/来源/抓取时间完整保存且可回查；重复不变不产生新 revision；同源修订留旧版；源删除 tombstone 不回退。
- [ ] 双源 OHLC 差异、成交量/成交额差异、零成交量/零成交额异常、缺失日期、OHLC 非法/重复均按规则检出并隔离；隔离数据绝不进入 `research_backtest`/决策。
- [ ] 每条回测记录包含 `availability_mode`、`availability_mix`、`as_of_cutoff`、`data_version_batch_id`、`excluded_data_count`、`excluded_reason_mix`、`includes_c_level`、`strict_pit_eligible`；含 C 回测不得标 `strict_pit`。
- [ ] 存续快照不得用于快照日之前的历史 universe；P0-1A 明确不声称覆盖退市 ETF。
- [ ] 核心路径不依赖东财 push2；运行日志显示未调用东财 push2；Baostock/Sina 串行限速、错误记录、无大规模并发。
- [ ] 全量存续 ETF shadow 报告经产品负责人审阅并签字后，才决定是否开放研究回测准入。

## 八、风险与需要产品负责人决定的事项

- **风险**：新浪零成交量/零成交额异常与覆盖缺失可能使大量日期进入隔离；债券 ETF 价格差异（511260/511010）需要源修订/口径调查；Baostock 复权单源且部分样本无调整，不能直接作为已验证复权；Baostock 全历史响应慢、单次可达 10 秒；当前存续快照不能解决历史幸存者/退市问题；全市场存续 ETF 的接口稳定性与冲突率未知；不依赖东财 push2 会降低第三源交叉冗余；未来 P0-2/P0-3 的退市/生命周期数据缺口仍可能限制回测范围。
- **需要产品负责人确认（实施前）**：
  1. 批准 P0-1A 仅限存续 ETF 原始日线（双源 raw），复权/份额/PCF/分红仅辅助参考或后置；
  2. 批准 PRICE-01/VOL-01/AMT-01 具体阈值与隔离规则（阈值变更需版本化并重跑）；
  3. 批准每日采集调度时间、交易日截点、以及历史 C 级统一滞后假设（建议 T+1 10:00）和回测不得早于 available_at 执行要求；
  4. 批准存续 universe 快照来源/对账规则（不将快照复用于历史回测）；
  5. 批准阶段 1/2 dry-run/shadow 的权限与是否允许未来写入规范库；当前仅完成方案，不执行采集或数据库变更；
  6. 确认东财保持非核心禁用；Tushare 继续不购买，退市/扩充覆盖另行决策。
