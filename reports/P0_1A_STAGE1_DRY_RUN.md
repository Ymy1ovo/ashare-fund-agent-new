# P0-1A Stage 1：存续 ETF 双源行情离线 Dry-run 报告

> **基准提交**：`bfb2d23e138ad909121ca2b16032c9c5e1fc3945`（P0-0 补证与 P0-1 方案提交）  
> **本轮日期**：2026-12-31  
> **规则版本**：`p0_1a_stage1_rules_v1` / `p0_1a_stage1_config_v1.0.0`  
> **Dry-run 批次**：`p0_1a_stage1_20261231_113309`（2026-12-31T11:33:09+08:00 ~ 11:34:01+08:00）  
> **性质声明**：本阶段仅验证离线 Dry-run 的采集、对账、质量门禁和隔离机制。**Dry-run 通过不代表全市场存续 ETF 已通过数据质量验收，更不代表可以启动回测或交易，也不授权进入 Stage 2。**

## 一、结论摘要

1. **12 只样本双源采集成功**：Baostock 12/12 成功（原始/不复权 `adjustflag=3`），新浪（AKShare `fund_etf_hist_sina`）12/12 成功；无请求失败、无限流、无重试、未调用东方财富 push2、未调用 Tushare、未采集退市 ETF、未采集 qfq/hfq。
2. **统一截止日正确**：运行时刻为 2026-12-31 11:33（交易日盘中，未收盘），按交易日历解析最新完整交易日 `T=2026-12-30`；所有行情均按 `T` 截止处理，实际 API 返回中未出现 `>T` 日期行（真实 cutoff violation = 0；CUT-01 拦截逻辑已由自动化测试覆盖）。
3. **双源覆盖与合格数据**：
   - 12 只样本并集日期 `34,361` 个，双源共同日期 `34,283` 个，整体共同日期覆盖率（共同/并集）`99.7730%`。
   - **合格数据 `34,237` 个标的-日**（占共同日期 `99.8658%`，占并集 `99.6391%`）；**隔离数据 `124` 个标的-日**（占并集 `0.3609%`），隔离原因条目 `146` 条。
   - 合格数据严格限制为“双源均存在、结构合法、非零量额、且通过全部质量规则”的标的-日；合格数据集**并排保留 Baostock 与新浪两套原始值**，不折叠为单一来源值，不做任何隐式选源。
4. **异常识别结果**：识别出 38 个价格冲突（全部为收盘价，集中在债券 ETF）、8 个新浪零成交量/零成交额异常日、5 个停牌无交易隔离日、1 个停牌状态与成交矛盾日（511260 2018-08-17）、61 个历史起点缺口日、17 个窗口内新浪缺失日；无 OHLC 结构非法、无重复日期、无解析错误、无前向填充、无静默补零、无静默选源（`forward_filled_rows=imputed_zero_rows=silent_source_selected_rows=0`）。
5. **可追溯性验证通过**：28 次请求（Baostock 登录/登出 + 12 次主查询 + 1 次重复查询；新浪 12 次主查询 + 1 次重复查询）全部记录参数、时间戳、状态、行数、原始路径与 SHA256；26 个原始响应对象（24 主 + 2 重复）全部落盘并通过 SHA256 复核（26/26）。对 `510300` 执行双源重复采集，Baostock 与新浪的原始 SHA256、规范化内容 SHA256 均与首次采集一致。
6. **自动化测试全部通过**：新增 18 项单元/集成测试全部通过，覆盖正常数据、价格冲突、成交量/成交额异常、日期缺失、盘中/未来日期、停牌零量、重复数据、请求失败/空返回/接口异常、隔离与不静默修补等场景。

## 二、交付物与代码结构

| 类型 | 路径 | 说明 |
| --- | --- | --- |
| 主报告 | `reports/P0_1A_STAGE1_DRY_RUN.md` | 本报告 |
| 独立模块 | `app/p0_1a/__init__.py`、`models.py`、`config.py`、`parsing.py`、`collectors.py`、`quality.py`、`pipeline.py` | 与生产策略/决策/采集无关的独立 P0-1A 包；不导入生产采集器、不写生产库 |
| 规则配置 | `configs/p0_1a_stage1_rules.json` | 版本化阈值、样本白名单、来源禁令、请求限速、截止时间、质量开关 |
| Dry-run 脚本 | `scripts/run_p0_1a_stage1_dry_run.py` | CLI：只读交易日历、解析完整交易日、执行离线 Dry-run 并输出证据 |
| 自动化测试 | `tests/test_p0_1a_quality.py`、`tests/test_p0_1a_collectors.py`、`tests/test_p0_1a_pipeline.py` | 18 项离线测试；全部使用临时目录与假 API，不访问外网、不写正式库 |
| Dry-run 证据 | `reports/evidence/p0_1a_stage1_dry_run/` | 摘要、覆盖率、隔离清单、请求日志、批次 manifest、原始哈希摘要、压缩原始响应与合格数据集副本 |
| 实验目录 | `data/experiments/p0_1a_stage1/p0_1a_stage1_20261231_113309/` | 本次运行完整未压缩产物（本地实验目录，已在 `.gitignore` 中忽略，不入库） |

### 2.1 模块职责

- **配置与版本管理**（`app/p0_1a/config.py` + `configs/p0_1a_stage1_rules.json`）：所有阈值、样本 12 只白名单、来源启用/禁用、请求间隔、交易日截止规则、禁止前向填充/零值填补/静默选源开关全部由 JSON 配置加载并严格校验；`load_rule_config()` 拒绝扩池、退市样本、启用东方财富/Tushare、启用 qfq/hfq、放宽串行/限流策略等配置。
- **采集器**（`app/p0_1a/collectors.py`）：
  - `BaostockCollector`：匿名 `login()` 一次；仅查询 `query_history_k_data_plus`，固定 `adjustflag=3`（不复权），字段含 `tradestatus`；请求前/后经共享 `SerialRateLimiter`。
  - `SinaCollector`：仅调用 AKShare `fund_etf_hist_sina`（新浪接口）；不调用任何东方财富接口；返回 DataFrame 原样序列化为字符串化 raw payload 后落盘。
  - 共享 `SerialRateLimiter`：串行执行，上一请求结束到下一请求开始间隔至少 `0.35s`（配置范围 `0.3~0.5s`）。
  - 来源级熔断：遇限流/封禁模式（HTTP 429、RateLimit、访问频繁等）立即打开该来源熔断器，**不快速重试、不换 IP**，后续该来源请求记录为 `SKIPPED_RATE_LIMITED`；另一来源可继续。
  - 普通网络/接口失败允许最多 1 次延时后退重试（可配置），仍失败则记录 `ERROR`，不静默成功、不补数据。
  - 每次原始响应按 `(batch_id, source, code, interface, group)` 落盘为规范化 JSON 字节，计算 `raw_sha256` 与字节数；响应为空也保留 raw（`EMPTY`）；缺失必需列记录 `CONTRACT_ERROR` 并保留 raw。
- **解析器**（`app/p0_1a/parsing.py`）：保留原始字符串/行；解析 Decimal 行情；记录 `parse_errors` 与 `duplicate_dates`（不静默去重）；计算规范化内容 SHA256 用于重复采集一致性。
- **质量门禁**（`app/p0_1a/quality.py`）：实现 CUT-01、OHLC-01、SUSP-01、DATE-01、PRICE-01、VOL-01、AMT-01；`resolve_latest_complete_trading_day()` 只在交易日 `15:00:00+08:00` 后才把当日作为 `T`，盘中自动退回上一完整交易日；所有隔离原因写入隔离清单；合格行保留双源成对值。
- **Dry-run 编排**（`app/p0_1a/pipeline.py`）：按配置 12 只样本逐一串行采集 Baostock → 新浪；生成请求日志、raw manifest、覆盖摘要、隔离清单、批次 manifest 与汇总；内置不变量断言（合格/隔离互斥、无重复、无前向填充/补零/静默选源、日期账目守恒、raw 文件 SHA256 复核、来源白名单校验），任一失败即中止而非静默发布。
- **CLI**（`scripts/run_p0_1a_stage1_dry_run.py`）：使用 SQLite `mode=ro` 只读连接正式数据库的 `trade_calendar` 表获取日历；不执行任何 DDL/DML；输出批次与摘要路径。

### 2.2 配置版本与阈值（未放宽、未修改）

- `rule_version = p0_1a_stage1_rules_v1`
- `config_version = p0_1a_stage1_config_v1.0.0`
- 配置中记录阈值不可变说明：改变阈值需产品负责人批准、升级 `rule_version` 并完整重跑，不得为提高通过率自动放宽。

| 规则 | 阈值（来自配置） | 判定与处理 |
| --- | --- | --- |
| PRICE-01 | 绝对差 `0.001 元`；相对差 `0.05%`（`abs(a-b)/max(abs(a),abs(b))*100`） | 任一 OHLC 字段满足绝对差 `>= 0.001` **或**相对差 `>= 0.05%` → `PRICE_CONFLICT`，整日隔离；保留双源原值 |
| VOL-01 | 绝对下限 `100 股`；相对 `0.01%` | 统一单位为股；一方为零另一方非零 → `ZERO_VOLUME_ANOMALY`；双方非零且 `abs_diff > max(100, 0.01% × max(a,b))` → `VOLUME_CONFLICT`；双方均为零 → `ZERO_VOLUME_BOTH_UNVERIFIED`（SUSP-01，隔离） |
| AMT-01 | 绝对下限 `1 元`；相对 `0.01%` | 一方为零另一方非零 → `ZERO_AMOUNT_ANOMALY`；双方非零且 `abs_diff > max(1, 0.01% × max(a,b))` → `AMOUNT_CONFLICT`；双方均为零 → `ZERO_AMOUNT_BOTH_UNVERIFIED`（SUSP-01，隔离） |
| DATE-01 | 交易日历（只读正式库 `trade_calendar`） | 历史起点缺口、单源缺失日、窗口内缺失交易日、双源均缺失日分别记录；全部隔离，**绝不前向填充**，不合成缺失行 |
| CUT-01 | `T 15:00:00+08:00` | `trade_date > cutoff`，或 `trade_date == cutoff` 但运行时刻早于收盘 → `CUT_INTRADAY_OR_FUTURE_DATE` 拒绝并入隔离清单 |
| OHLC-01 | 价格关系/正值/重复/负量额 | 价格非正、OHLC 关系非法、负成交量/成交额、重复日期、解析失败 → 整日隔离 |
| SUSP-01 | Baostock `tradestatus` 与量额联动 | `tradestatus=1` 但零量 → `SUSPENDED_STATUS_CONFLICT`；`tradestatus=0` 但非零量额 → `SUSPENDED_STATUS_CONFLICT`；`tradestatus=0` 且零量额 → `SUSPENDED_NO_TRADE_ISOLATED`（仍隔离，不当正常零收益持有）；状态缺失/非法 → `SUSPENDED_STATUS_UNVERIFIED`；新浪无状态且零量额 → `ZERO_VOLUME_UNVERIFIED` |

## 三、Dry-run 运行结果

### 3.1 运行环境、参数与正式库保护

- 解释器：`.venv/Scripts/python.exe`（Python 3.11.2），pandas 2.3.3，AKShare 1.20.36。
- Baostock 0.9.4：**未安装到生产环境**；仅通过 `pip install --no-deps --target _p0_1a_tmp/pkg` 安装到仓库临时目录供本次实验使用（运行结束后删除，`.venv`、`requirements.txt` 未修改）。
- 正式数据库只读访问：`data/fund_agent.db::trade_calendar`，SQLite `mode=ro`；日历 9,040 个交易日（1990-12-19 ~ 2027-12-31）；运行前后文件大小 `415,129,600` 字节、`mtime_ns` 完全一致（未写入）。业务代码、策略、配置（除新增独立模块与配置）、正式行情表均未修改。
- 运行方式：
  ```bash
  .venv/Scripts/python.exe scripts/run_p0_1a_stage1_dry_run.py \
    --baostock-pkg-path _p0_1a_tmp/pkg --repeat-code 510300
  ```
- 运行时间窗：`2026-12-31T11:33:09+08:00` ~ `2026-12-31T11:34:01+08:00`；截止日解析：`now=2026-12-31 11:33:09+08:00`，`2026-12-31` 为交易日但未收盘 → `cutoff=2026-12-30`。
- 请求结果：28 次请求全部 `OK`；`rate_limit_events=0`、`skipped_after_rate_limit=0`、`retry_attempts=0`；串行限速等待 26 次、总睡眠 6.881 秒，配置间隔 0.35 秒；Baostock 单次查询 0.453~6.469 秒，新浪单次 0.125~1.406 秒。
- 当前调用方式未把数据写入任何正式表或生产采集流程；东方财富 push2 与 Tushare 调用次数均为 0。

### 3.2 12 只样本双源成功率与覆盖率

**双源共同日期覆盖率定义**：`common_dates / union_dates`，其中 `union_dates = |Baostock 日期集合 ∪ 新浪日期集合|`（仅 `<=cutoff`）。本次 12 只样本均满足 `only_sina=0`，即新浪日期集合是 Baostock 的子集，因此“共同/并集”与“共同/Baostock 日期”数值一致；`common/新浪日期` 均为 100%。

| ETF | 类别 | Baostock 状态/行数/首末 | 新浪状态/行数/首末 | 并集 | 共同 | 共同覆盖率(共同/并集) | 合格 | 隔离日期 | 隔离条目 | 主要原因 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 510300 华泰柏瑞沪深300ETF | A股宽基 | OK / 3548 / 2012-05-28~2026-12-30 | OK / 3548 / 2012-05-28~2026-12-30 | 3548 | 3548 | 100.0% | 3545 | 3 | 3 | PRICE_CONFLICT 3 |
| 510500 南方中证500ETF | A股宽基 | OK / 3353 / 2013-03-15~2026-12-30 | OK / 3351 / 2013-03-15~2026-12-30 | 3353 | 3351 | 99.9404% | 3350 | 3 | 5 | PRICE_CONFLICT 1, SINGLE_SOURCE_DATE_MISSING_IN_SINA 2, SUSPENDED_NO_TRADE_ISOLATED 2 |
| 159915 易方达创业板ETF | A股宽基 | OK / 3657 / 2011-12-09~2026-12-30 | OK / 3656 / 2011-12-09~2026-12-30 | 3657 | 3656 | 99.9727% | 3652 | 5 | 14 | SINGLE_SOURCE_DATE_MISSING_IN_SINA 1, SUSPENDED_NO_TRADE_ISOLATED 1, ZERO_AMOUNT_ANOMALY 4, ZERO_VOLUME_ANOMALY 4, ZERO_VOLUME_UNVERIFIED 4 |
| 512480 国联安半导体ETF | 行业主题 | OK / 1835 / 2019-06-12~2026-12-30 | OK / 1834 / 2019-06-12~2026-12-30 | 1835 | 1834 | 99.9455% | 1834 | 1 | 2 | SINGLE_SOURCE_DATE_MISSING_IN_SINA 1, SUSPENDED_NO_TRADE_ISOLATED 1 |
| 512880 国泰中证全指证券公司ETF | 行业主题 | OK / 2525 / 2016-08-08~2026-12-30 | OK / 2525 / 2016-08-08~2026-12-30 | 2525 | 2525 | 100.0% | 2525 | 0 | 0 | 无 |
| 515030 华夏中证新能源汽车ETF | 行业主题 | OK / 1658 / 2020-03-04~2026-12-30 | OK / 1658 / 2020-03-04~2026-12-30 | 1658 | 1658 | 100.0% | 1658 | 0 | 0 | 无 |
| 513100 国泰纳斯达克100(QDII-ETF) | 跨境 | OK / 3315 / 2013-05-15~2026-12-30 | OK / 3262 / 2013-07-31~2026-12-30 | 3315 | 3262 | 98.4012% | 3262 | 53 | 54 | HISTORICAL_START_GAP 52, SINGLE_SOURCE_DATE_MISSING_IN_SINA 1, SUSPENDED_NO_TRADE_ISOLATED 1 |
| 513050 易方达中证海外中国互联网50(QDII-ETF) | 跨境 | OK / 2416 / 2017-01-18~2026-12-30 | OK / 2405 / 2017-01-18~2026-12-30 | 2416 | 2405 | 99.5447% | 2404 | 12 | 12 | PRICE_CONFLICT 1, SINGLE_SOURCE_DATE_MISSING_IN_SINA 11 |
| 518880 华安黄金ETF | 黄金 | OK / 3265 / 2013-07-29~2026-12-30 | OK / 3265 / 2013-07-29~2026-12-30 | 3265 | 3265 | 100.0% | 3265 | 0 | 0 | 无 |
| 159934 易方达黄金ETF | 黄金 | OK / 3172 / 2013-12-16~2026-12-30 | OK / 3172 / 2013-12-16~2026-12-30 | 3172 | 3172 | 100.0% | 3168 | 4 | 12 | ZERO_AMOUNT_ANOMALY 4, ZERO_VOLUME_ANOMALY 4, ZERO_VOLUME_UNVERIFIED 4 |
| 511010 国泰上证5年期国债ETF | 债券 | OK / 3347 / 2013-03-25~2026-12-30 | OK / 3338 / 2013-04-09~2026-12-30 | 3347 | 3338 | 99.7311% | 3332 | 15 | 15 | HISTORICAL_START_GAP 9, PRICE_CONFLICT 6 |
| 511260 国泰上证10年期国债ETF | 债券 | OK / 2270 / 2017-08-24~2026-12-30 | OK / 2269 / 2017-08-24~2026-12-30 | 2270 | 2269 | 99.9559% | 2242 | 28 | 29 | PRICE_CONFLICT 27, SINGLE_SOURCE_DATE_MISSING_IN_SINA 1, SUSPENDED_STATUS_CONFLICT 1 |

**汇总**：Baostock 12/12（100%）、新浪 12/12（100%）；并集 `34,361`，共同 `34,283`，整体共同覆盖率 `99.7730%`；合格 `34,237`（占共同 `99.8658%`，占并集 `99.6391%`）；隔离标的-日 `124`，隔离条目 `146`。

### 3.3 每种异常数量及涉及 ETF

| 规则 | 原因码 | 条目数（=涉及标的-日数，除注明外） | 涉及 ETF 及数量 | 说明/示例 |
| --- | --- | ---: | --- | --- |
| PRICE-01 | `PRICE_CONFLICT` | 38 | 510300: 3；510500: 1；511010: 6；511260: 27；513050: 1 | 全部为收盘价冲突；open/high/low 冲突 0。例：511260 2018-01-25 收盘 Baostock 97.816 vs 新浪 97.502（绝对差 0.314）；511010 2018-08-17 112.634 vs 112.513（差 0.121）；513050 2018-08-15 1.340 vs 1.341（差 0.001，相对 0.0746%） |
| VOL-01 | `ZERO_VOLUME_ANOMALY` | 8 | 159915: 4；159934: 4 | 新浪成交量=0 而 Baostock 非零：159915 `2023-12-12/14/15、2024-11-01`；159934 `2023-12-11/12/18/19` |
| AMT-01 | `ZERO_AMOUNT_ANOMALY` | 8 | 159915: 4；159934: 4 | 与上表同 8 个日期，新浪成交额=0 而 Baostock 非零（例：159915 2024-11-01 Baostock 成交量 2,388,576,798、成交额 5,027,417,593，新浪 0/0） |
| SUSP-01 | `ZERO_VOLUME_UNVERIFIED` | 8 | 159915: 4；159934: 4 | 新浪无 `tradestatus` 字段且量额为 0，标记未核实并隔离（与上述 8 日重叠） |
| SUSP-01 | `SUSPENDED_STATUS_CONFLICT` | 1 | 511260: 1 | 511260 2018-08-17：Baostock `tradestatus=1` 但 volume=0、amount=0、OHLC 平盘 102.605；新浪同日缺失 |
| SUSP-01 | `SUSPENDED_NO_TRADE_ISOLATED` | 5 | 159915: 1（2021-02-08）；510500: 2（2015-04-13/14）；512480: 1（2021-03-26）；513100: 1（2022-01-13） | Baostock `tradestatus=0`、零量零额；新浪均无这些日期；仍按规则隔离，不能当作正常零收益持有 |
| DATE-01 | `HISTORICAL_START_GAP` | 61 | 513100: 52（2013-05-15~2013-07-30）；511010: 9（2013-03-25~2013-04-08） | 新浪历史起点晚于 Baostock：513100 新浪首日 2013-07-31；511010 新浪首日 2013-04-09；这部分不计入窗口内缺失交易日，单独隔离 |
| DATE-01 | `SINGLE_SOURCE_DATE_MISSING_IN_SINA` | 17 | 510500: 2；159915: 1；512480: 1；513100: 1；513050: 11；511260: 1 | 其中 513050 为连续 11 个交易日（2017-07-03~2017-07-17）；510500/159915/512480/513100 的缺失日与上述 5 个停牌日重合；511260 缺失日 2018-08-17 与状态冲突日重合 |
| DATE-01 | `MISSING_TRADING_DAY_IN_BOTH_SOURCES` | 0 | 无 | 窗口内无“双源均缺失”的交易日 |
| DATE-01 | 缺失交易日统计（按来源） | Baostock: 0；新浪: 17 | 同 `SINGLE_SOURCE_DATE_MISSING_IN_SINA` | 只在各自首日之后的自身覆盖窗口内统计；历史起点缺口另计 |
| CUT-01 | `CUT_INTRADAY_OR_FUTURE_DATE` | 0 | 无 | 本次运行实际 API 未返回 12-31 盘中/未来行；CUT-01 由自动化测试构造盘中/未来数据验证会被拒绝 |
| 其他 | `VOLUME_CONFLICT` / `AMOUNT_CONFLICT` / `OHLC_RELATION_INVALID` / `PRICE_NONPOSITIVE` / `NEGATIVE_VOLUME_OR_AMOUNT` / `DUPLICATE_DATE` / `INVALID_RAW_ROW` | 0 | 无 | 12 只样本未触发这些错误；对应检测与隔离逻辑由单元测试覆盖 |

> 注：隔离条目总数 146 大于隔离标的-日数 124，是因为：8 个新浪零量/零额异常日每个同时产生 `ZERO_VOLUME_ANOMALY`、`ZERO_AMOUNT_ANOMALY`、`ZERO_VOLUME_UNVERIFIED` 三条原因（多出 16 条），且 5 个停牌日各同时产生 `SINGLE_SOURCE_DATE_MISSING_IN_SINA` 与 `SUSPENDED_NO_TRADE_ISOLATED`（多出 5 条），另有 1 个 511260 日期同时产生缺失与状态冲突（多出 1 条）；`124 + 16 + 5 + 1 = 146`。

### 3.4 合格数据与隔离数据口径

- **合格数据**：`34,237` 行（`qualified_daily.csv`，本地实验目录与证据 gzip 副本），仅包含同时满足以下条件的 `(code, trade_date)`：
  1. Baostock 与新浪在该日均有有效行；
  2. 两源均通过 CUT-01、OHLC-01（正价格、OHLC 关系合法、非负量额、无重复、无解析错误）；
  3. 两源 OHLC 全部通过 PRICE-01，成交量/成交额通过 VOL-01/AMT-01（无零量零额异常、无冲突）；
  4. 通过 SUSP-01（无停牌/零量/状态矛盾）；
  5. 该日期不存在任何隔离原因。
- **合格行结构**：并排保留 `baostock_open/high/low/close/volume_shares/amount/tradestatus` 与 `sina_open/high/low/close/volume_shares/amount`，并记录 `price_max_abs_diff`、`price_max_rel_pct`、`volume_abs_diff`、`amount_abs_diff`、`dual_source_validated=true`、`canonical_policy=dual_source_pair_preserved_no_implicit_selection`。**不把两源折叠成一个来源值，不存在静默选源。**
- **隔离数据**：`124` 个标的-日、`146` 条原因记录，完整清单见 `quarantine_manifest.csv`；每条记录包含代码、名称、日期、规则 ID、原因码、涉及源的原值/细节 JSON。隔离数据**绝不进入合格数据集**（pipeline 断言合格/隔离 `(code, trade_date)` 交集为空、合格数据无重复、所有合格行双源标记为真、合格行日期不晚于 cutoff、合格行无零量零额）。
- **未做任何修补**：`summary.totals` 明确记录 `forward_filled_rows=0`、`imputed_zero_rows=0`、`silent_source_selected_rows=0`；`invariants.date_accounting_equal=true`，逐只 ETF 满足 `qualified_days + quarantined_scope_dates == union_dates`（例：510300 3545+3=3548；513100 3262+53=3315；511260 2242+28=2270；总计 34237+124=34361）。

### 3.5 批次、请求与原始数据追溯

- **批次 ID**：`p0_1a_stage1_20261231_113309`；`batch_manifest.json` 记录规则/配置版本、截止日、样本列表、来源角色、请求摘要、raw 摘要、数据集摘要、文件哈希与不变量结果。
- **请求日志**（`request_log.csv`）：共 28 条：
  - Baostock 15 条：`login` 1、`query_history_k_data_plus` 13（12 主 + 1 重复 `repeat_check`）、`logout` 1；全部 `OK`，0 重试，0 限流。
  - 新浪 13 条：`fund_etf_hist_sina` 13（12 主 + 1 重复），全部 `OK`。
  - 每条记录含 `seq`、`batch_id`、来源、接口、代码、交易所、分组（main/repeat_check/session）、attempt、请求参数 JSON、起止时间（`+08:00`）、耗时、状态、行数、列名、错误、raw_sha256、raw_bytes、raw_path、rate_limited 标记。
- **原始响应与哈希**：
  - 26 个原始响应对象（24 主 + 2 重复），未压缩总字节 `7,287,430`；`raw_manifest.csv` / `raw_manifest.json` 记录每个对象的来源、接口、参数、时间戳、行数、`raw_sha256`（规范化未压缩 JSON 字节 SHA256）、路径。
  - pipeline 对 26 个 raw 文件逐一复核文件存在与 SHA256，`raw_files_sha256_verified_count=26`、`raw_files_sha256_all_match=true`。
  - `raw_manifest.csv` SHA256=`8aee76127b6eeabb5757ee87ea64c082b6fb803754b41b057694c295ed61a07d`；`raw_manifest.json` SHA256=`05fb3fa060faffadfe3f9bbc08be5c51c0d0290252cd19bb34ecb86bd6177bdc`。
  - 证据目录中包含压缩副本 `raw_responses.tar.gz`（SHA256=`64e22b5eeb3b2feec6092ff2916a85241be41564ad66181e2f97ef4f606a9803`），解压后文件路径与 `raw_path` 一致，解压后字节 SHA256 与 manifest 一致。
- **重复采集一致性**：`510300` 双源重复采集：
  - Baostock：主/重复 `raw_sha256`=`39f037f0abd59c93e1990f30ccce6af7153335035b12605e8f206946d1956728`，规范化内容 SHA256=`f3e28cb9a3b680e4dda274e091e2e6eb7579b0a36ce4a0310a63d7f20b3c6715`，两次一致。
  - 新浪：主/重复 `raw_sha256`=`0101af08f26772048fe7d5d40fef2bb994f2f69564b252e1f0ecb327c696b8ee`，规范化内容 SHA256=`5f9e1dd021612570e3e08dcc80ef96da3027fac0e35bdf9a94948d6f81fe61a3`，两次一致。
  - `repeat_consistency.content_hash_consistent_both_sources=true`；重复采集只记入请求日志/raw manifest，不重复写入合格数据集。

## 四、自动化测试结果

- 本阶段新增测试命令：
  ```bash
  PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q \
    tests/test_p0_1a_quality.py tests/test_p0_1a_collectors.py tests/test_p0_1a_pipeline.py
  ```
- 结果：**18 passed**（0 failed；约 13.67 秒）；测试全程使用假 API、临时目录，不访问外网、不触碰正式数据。
- 覆盖要求对应关系：
  1. 双源采集与可追溯：`test_baostock_success_traceability_raw_hash_and_repeat_consistency`、`test_sina_success_empty_contract_and_rate_limit`、pipeline 端到端测试；实际 Dry-run 12/12 双源成功。
  2. 共同日期与单源缺失统计：`test_date_missing_single_source_historical_start_and_no_forward_fill`、pipeline 端到端测试。
  3. OHLC/成交量/成交额对账：`test_price_conflict_absolute_relative_and_within_tolerance`、`test_volume_amount_conflict_and_zero_anomaly`。
  4. 零成交量/零成交额异常：`test_volume_amount_conflict_and_zero_anomaly`、`test_pipeline_quarantines_price_conflict_zero_anomaly_and_status_conflict`。
  5. 停牌尾段/异常交易状态：`test_suspension_zero_volume_and_status_conflict_isolation`、`test_ohlc_structural_duplicate_and_parse_error_isolation`。
  6. 盘中/未来日期拒绝：`test_cutoff_resolver_and_intraday_or_future_rejection`（含 11:00 盘中解析为前一日、15:01 后解析为当日、`>cutoff` 行拒绝、cutoff 当日未收盘拒绝）。
  7. 重复采集与哈希一致性：`test_baostock_success_traceability_raw_hash_and_repeat_consistency`、`test_sina_success_empty_contract_and_rate_limit`、实际 `510300` 重复采集校验。
  8. 网络失败/空返回/接口异常：`test_baostock_empty_response_contract_error_and_network_failure`、`test_sina_success_empty_contract_and_rate_limit`、`test_rate_limit_stops_source_immediately_without_fast_retry`、`test_pipeline_handles_network_failure_and_empty_response`、`test_pipeline_rate_limit_skips_remaining_samples_and_keeps_other_source`。
  9. 隔离数据不能进入合格集：`test_quarantine_rows_never_enter_qualified_and_accounting_balances`、pipeline 全量不变量断言。
  10. 无前向填充/静默补零/静默选源：`test_date_missing_single_source_historical_start_and_no_forward_fill`、pipeline 不变量与 summary 计数器断言。
- 配置范围守卫测试：`test_rule_config_versions_thresholds_and_scope_guard` 验证 13 只扩池、混入退市样本、启用东方财富 push2 会触发 `ConfigError`。
- 全量仓库历史测试套件包含数千项非本阶段测试；本轮重点验证新增 18 项测试与离线 Dry-run。全量套件曾启动但因耗时远超本阶段范围而中止，未将其结果作为 Stage 1 验收依据；本轮仅新增独立 `app/p0_1a` 模块、配置、脚本和测试，并修改 `.gitignore`，未修改既有生产代码/策略/数据库。

## 五、是否发现系统性数据源问题

**结论：是。** 虽然本轮 12 只样本的 API 可用性均为 12/12，但双源质量呈现出可复现的系统性问题，不能因接口成功率高就认为数据可直接使用：

1. **新浪历史覆盖系统性落后/缺失**：新浪对两只较早上市 ETF 缺失起点前历史（`513100` 缺 52 个交易日、`511010` 缺 9 个交易日），且在共同窗口内缺失 17 个 Baostock 交易日，包括 `513050` 2017-07-03~2017-07-17 连续 11 个交易日；新浪还会直接省略 Baostock 标记停牌的日期（510500/159915/512480/513100 共 5 日）。因此新浪不能单独作为历史行情源，也不能对缺失日期前向填充。
2. **新浪零量/零额缺陷具有样本集中性**：8 个异常日全部集中在深市 159915（易方达创业板 ETF，4 日）与 159934（易方达黄金 ETF，4 日），均为新浪 volume=0/amount=0 而 Baostock 有正常大额成交；属于可复现的供应商数据缺陷，必须隔离，不可用零值参与收益/流动性计算。
3. **债券 ETF 价格差异具有系统性集中**：38 个 PRICE_CONFLICT 全部来自收盘价，其中 33 个来自两只债券 ETF（511010 6 个、511260 27 个）；511260 最大绝对差 0.314 元（2018-01-25），511010 最大 0.121 元（2018-08-17），远超舍入量级；仅靠本轮 Dry-run 无法判断根因（供应商除权/净价/四舍五入/数据修订等），需后续数据源核查，期间持续隔离，禁止静默选源。
4. **Baostock 停牌标记不能单独信赖**：511260 2018-08-17 Baostock `tradestatus=1` 但 volume=0、amount=0、OHLC 平盘，同时新浪缺失；另有 5 个 Baostock 标记 `tradestatus=0` 的停牌日新浪完全缺失。仅靠 `tradestatus` 或单一来源判定正常交易/停牌尾段会出错，SUSP-01 的联合检查是必要的。
5. **舍入差异与真实冲突可区分**：在 P0-0 的绝对阈值统计中，12 只存续样本出现 2,528 个成交额差异日次和 12 个成交量差异日次；改用 P0-1A 已批准的 `max(1元, 0.01%)` / `max(100股, 0.01%)` 阈值后，`VOLUME_CONFLICT=0`、`AMOUNT_CONFLICT=0`，而 38 个价格冲突和 8 个零量额异常仍被完整捕获——说明初始阈值既过滤了供应商最小单位舍入噪声，又没有放过真实异常（阈值未放宽）。
6. **不可推广至全市场**：上述结论仅来自 12 只已授权存续 ETF 小样本，债券/跨境/宽基/主题/黄金类别间表现差异明显；全市场存续 ETF 的冲突率与接口稳定性仍需 Stage 2 影子对账验收，`P0-1A Stage 1 通过 != 全市场质量通过`。

## 六、与 P0-0 预期相比的新发现

1. **明确区分了历史起点缺口与窗口内缺失**：P0-0 只统计了 `only_bs/missing_in_sina_range` 汇总；P0-1A 进一步给出 61 个历史起点缺口交易日（`513100` 52 日、`511010` 9 日）与 17 个窗口内缺失日（6 只 ETF，其中 `513050` 连续 11 日），且确认 `only_sina=0`、`missing_in_both=0`、Baostock 缺失交易日为 0。
2. **发现存续样本中的停牌状态矛盾**：`511260` 2018-08-17 Baostock `tradestatus=1` 但零量零额且新浪缺失；P0-0 仅记录了 `511260` 有 1 行 `zero_volume_rows`、`tradestatus0_rows=0`，未按 SUSP-01 定性；本轮将其正式识别为 `SUSPENDED_STATUS_CONFLICT` 并隔离。
3. **停牌日双源行为明确**：`510500`（2015-04-13/14）、`159915`（2021-02-08）、`512480`（2021-03-26）、`513100`（2022-01-13）在 Baostock 为 `tradestatus=0` 零量额行，而新浪完全无该日期；P0-1A 同时标出单源缺失与停牌隔离，避免误当正常零收益日。
4. **零量额异常完整日期清单**：P0-0 报告只展示每只样本前 2 个 top anomalies；本轮确认 159915 的 4 个日期为 `2023-12-12/14/15、2024-11-01`，159934 的 4 个日期为 `2023-12-11/12/18/19`，全部隔离。
5. **价格冲突全部落在收盘价且债券 ETF 占主导**：确认 open/high/low 冲突为 0，38 个收盘冲突为 510300:3、510500:1、511010:6、511260:27、513050:1；与 P0-0 的收盘差异日次一致，但因 P0-1A 采用 `abs>=0.001 OR rel>=0.05%` 组合阈值，`513050 2018-08-15` 的 0.001 元差异也被正式纳入冲突（不能因绝对值小就放过）。
6. **阈值行为实测验证**：P0-0 的绝对阈值（成交额 1 元）会产生大量舍入噪声；P0-1A 阈值下成交量/成交额冲突降为 0，价格冲突与零量额异常保持 38/8，说明当前阈值组合适合作为 Stage 1 初始门禁；但需注意这仅在本 12 只样本验证，不是放宽阈值的理由。
7. **盘中截止与运行时间**：本次在 2026-12-31 11:33 盘中运行，正确解析 `cutoff=2026-12-30`；实际数据源未返回 12-31 行（CUT-01 真实触发 0 次），与 P0-0 当时东财曾返回盘中未完成行的情况不同；CUT-01 已通过构造盘中/未来行的自动化测试验证。
8. **可追溯性升级**：从 P0-0 的汇总统计升级为 26 个原始响应对象落盘 + SHA256 复核 + 28 条请求完整参数/时间戳/批次 + 重复采集原始与规范化哈希双一致；隔离数据集与合格数据集严格互斥并可逐行核对。

## 七、限制、风险与验收说明

- **范围限制**：仅 12 只授权存续 ETF；未包含退市/清盘 ETF，不解决历史幸存者偏差；不构建历史 PIT universe，不写 W28 表结构，不改数据库迁移。
- **数据限制**：合格数据集保留双源成对值，未确定最终生产口径；`511010`/`511260` 债券价格差异、`513050` 连续缺失、新浪零量额异常等仍需后续专项调查或源修订；新浪覆盖缺口导致部分历史日期只能隔离，不能用于 `research_backtest`。
- **运行限制**：Baostock 仅在临时目录安装用于实验，生产运行方式尚未实现；本次仅离线 Dry-run，不启动常驻任务/定时任务/全市场采集/Stage 2。
- **测试边界**：本阶段新增 18 项自动化测试全部通过（18 passed，0 failed）；全量历史回归套件未在本阶段完整运行（非 Stage 1 验收项），既有生产代码未修改。
- **验收声明**：本 Dry-run 已证明 12 只样本离线双源采集可重复、双源对账可追溯、质量规则能识别预设异常、隔离机制有效、未修改生产数据库与策略、未将不合格数据混入合格数据集。**Dry-run 通过不代表全市场存续 ETF 已通过数据质量验收，不代表可启动回测或交易；本轮完成后停止，等待产品负责人验收，不自行进入 Stage 2。**

## 八、证据文件摘要（`reports/evidence/p0_1a_stage1_dry_run/`）

| 文件 | 大小（字节） | SHA256 | 说明 |
| --- | ---: | --- | --- |
| `dry_run_summary.json` | 51,238 | `a929c73637f3b0bb85c530d7353f37346c8f2aeecb397698f06b41d13168cf2f` | 运行摘要：配置、样本、逐只指标、总量、异常、重复一致性、请求摘要、不变量 |
| `batch_manifest.json` | 7,633 | `8517e4ea2be97ac5b033d8572b8e527262866a4960b8d50a6626dcb69a4b44b6` | 批次 manifest：批次元数据、文件哈希、raw/数据摘要、不变量 |
| `coverage_summary.csv` | 3,943 | `b71afe6cfc4284394103657f1bdd12fe3d254d9891929c9b528a77524c298fc8` | 12 只 ETF 逐只覆盖/缺失/合格/隔离指标 |
| `quarantine_manifest.csv` | 50,322 | `021961f36ae6ba4fcdbfa6a87c3ebc5533abc4fb342a19a1abd3eeca20491554` | 146 条隔离原因明细（含双源原值/细节 JSON） |
| `quarantine_reason_summary.csv` | 1,812 | `0bec1e9e1db0b7f98ad5932d441f9883ad36d005984bb0ef29bc7da683f36784` | 按 ETF × 规则 × 原因码聚合计数 |
| `request_log.csv` | 14,377 | `313e0fbcf8c1c0381432146ffd7c2306e3b6852be267adcf1c475f4e92b32c1e` | 28 条请求参数/时间/状态/raw SHA256 日志 |
| `raw_manifest.csv` | 10,604 | `8aee76127b6eeabb5757ee87ea64c082b6fb803754b41b057694c295ed61a07d` | 26 个 raw 对象的哈希与路径清单 |
| `raw_manifest.json` | 21,464 | `05fb3fa060faffadfe3f9bbc08be5c51c0d0290252cd19bb34ecb86bd6177bdc` | 同上，JSON 形式 |
| `qualified_daily.csv.gz` | 924,128 | `a5b199eefaadecebd65526d59318148667a4a8d5d02066bd26ea90d2a1e3c048` | 合格数据集 gzip 副本（34,237 行；解压后 SHA256=`c0d2a8f2c765183c56d1d7d93f33d6e9f6d1ae6e3e744d8f872100fe6ce521af`，大小 7,232,973 字节） |
| `raw_responses.tar.gz` | 1,825,270 | `64e22b5eeb3b2feec6092ff2916a85241be41564ad66181e2f97ef4f606a9803` | 26 个原始响应 JSON 的 tar.gz（解压后每个文件路径对应 `raw_path`，未压缩 SHA256 与 raw manifest 一致） |
| `SHA256SUMS.txt` | — | — | 以上证据文件校验和汇总 |

> 本地完整实验目录 `data/experiments/p0_1a_stage1/p0_1a_stage1_20261231_113309/` 保留未压缩 `qualified_daily.csv`、`raw/` 原始响应与全部 JSON/CSV；该目录已在 `.gitignore` 忽略、不入库。证据目录中的 `.gz` 为上述文件的压缩副本，便于复核。
