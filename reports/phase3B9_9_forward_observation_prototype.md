# 阶段3B-9.9 场外基金前瞻净值观察原型（5只样本、手动触发、隔离存储）

- 基线 HEAD：`5c548f443c9684e88add52694f6f37af1213cedc`
- 本阶段只建**可手动运行、可复核、不污染正式库**的前瞻观察原型；不回测、不排名、不开门禁
- 核心原则：先让数据采集正确、可追溯，而不是追求漂亮的收益数字

## 1. 先审计再开发（结构结论）

| 检查项 | 结论 |
|---|---|
| `app/fund/ingest.py` + `repo_nav.py` | 只写 `fund_nav_daily`，写入时仅单个批次时间戳，无逐条请求/响应时间，无原始响应落盘 —— **不可直接复用**（会污染正式库且缺证据链） |
| akshare 数据源适配 | `fund_open_fund_info_em`（单位/累计净值走势）、`fund_money_fund_info_em`（货币）—— 复用其**已验证的公开端点**（`fund.eastmoney.com/pingzhongdata/{code}.js`、`api.fund.eastmoney.com/f10/lsjz`），**不复用其丢弃原始响应的调用方式** |
| 测试规范 | `tmp_path` 隔离 + 真实行为断言（3B-9.6 模式）—— 本阶段沿用 |
| `.gitignore` | `data/*.db` 已忽略（正式库永不提交）；`data/forward_observation/` 可提交（小体积公开数据） |
| 3B-9.8 路线图 | 前瞻采集"每日 3 探针"设计 —— 本阶段只做**单次手动运行**验证链路，不部署定时任务 |

**架构决策**：新建独立包 `app/fund/forward_observation/`（`__init__/sources/fetch/parse/store/runner`），零 import 既有 `ingest`/`repo_nav`/研究引擎；证据隔离存放 `data/forward_observation/`。

## 2. 数据源选择（合规边界）

- 000005 的嘉实官方查询需 Thinkive 签名会话 —— **本原型不逆向签名**，该渠道标记 `SOURCE_BLOCKED`（见 `sources.py::HARVEST_OFFICIAL_SIGNED`）。
- 5 只样本全部经**公开、无需鉴权的第三方只读接口**验证（与项目 akshare 依赖消费的同一端点，GET、无签名、无 Cookie、无特殊认证）。
- 来源分级绝不混淆：第三方 = `L4_third_party_structured`；官方未接入 = `L1_potential_unverified`（通道存在但无值）；`harvest_official_fundnav` 永不出现在任何观察记录的 `source_name` 中（测试 N 级断言）。
- 货币基金（000198）走 `f10/lsjz` 独立口径，仅取第 1 页（最新 20 条），不全量翻页、不高频请求。

## 3. 手动触发原型（已真实运行）

- 入口：`python -m app.fund.forward_observation.runner [--dry-run] [--fund CODE] [--status] [--out DIR]`
- 一次执行默认 5 只基金、每只 1 个请求；无自动重试、无后台调度、无定时任务注册。
- 单只失败（异常/超时/非 200/解析失败）只记该只状态，不影响其他基金（`run_all` 内逐只 try/except）。
- dry-run：抓取+解析全走，**不写任何证据文件**（测试覆盖）。
- `--status`：只读注册表盘点，零网络请求。

### 3.1 真实运行结果（2026-12-11 手动执行，非模拟）

| 基金 | 类别 | 状态 | 记录数 | 响应 SHA256（前12） | 证据 |
|---|---|---|---|---|---|
| 050002 | 普通指数 | SUCCESS_WITH_NAV | 5658 | 9ccbe60384be | responses/2026-12-11/050002/ |
| 000051 | ETF联接 | SUCCESS_WITH_NAV | 4236 | 64e2f0dc3ce8 | responses/2026-12-11/000051/ |
| 000001 | 主动权益 | SUCCESS_WITH_NAV | 6063 | 09699d86271c | responses/2026-12-11/000001/ |
| 000005 | 债券 | SUCCESS_WITH_NAV | 3353 | c1e0347a3822 | responses/2026-12-11/000005/ |
| 000198 | 货币 | SUCCESS_WITH_NAV | 20 | b418ea29fd43 | responses/2026-12-11/000198/ |

- 5/5 成功，无 BLOCKED（第三方合规路径全通）、无失败、无解析错误。
- `registry.json` 共 19,330 个 (fund,nav_date,nav_type) 键，`first_observed_at_utc` 全部为本次运行时间（2026-12-11T11:27:47~49Z）—— 这是**本系统首次观察时间**，不是官方发布时间。
- 复跑验证（000198 第二次运行）：`new_first=0, repeated=20`，首次时间未被改写；同秒重跑触发 `FileExistsError` 时转为幂等复用（字节一致才继续）。
- 详见 `phase3B9_9_sample_results.csv`（逐只状态、记录数、首次观察时间、SHA、证据路径）。

## 4. 存储与证据（隔离、可复核）

- `data/forward_observation/responses/{date}/{fund}/{observation_id}.bin`（原始字节）+ `.meta.json`（URL/时间/状态码/Content-Type/SHA256/解析结果/版本）。
- SHA256 对**归档的原始字节**计算，写入前校验（不一致则删文件并报错 `ValueError`）；文件名含 sha 前 12 位；**同名文件拒绝覆盖**（`FileExistsError`）。
- `registry.json`：只追加历史、不改写 `first_observed_at`、不删除；净值变化保留逐次记录。
- 敏感数据：响应均为公开净值 JSON/JS，无个人信息、凭证、Cookie；归档前已确认无敏感字段。

## 5. first_observed_at 判定规则（已实现并测试）

- 同一 (fund, nav_date, nav_type) 首次成功取得有效净值 → 记 `first_observed_at_utc`。
- 请求失败 / 成功但无净值 / 解析失败 / 数据无效 → **不产生** first_observed。
- 后续重复只追加历史；净值变化保留逐次记录；**绝不用 request 时间冒充 published_at**。
- 历史 UNKNOWN 永久保持：本原型**不回填**任何历史字段，不写 `fund_nav_daily`。

## 6. 测试覆盖（21 项）

| # | 测试点 |
|---|---|
| 1 | 首次成功创建 first_observed_at |
| 2 | 请求失败不产生 first_observed_at |
| 3 | 成功但无净值不产生 first_observed_at |
| 4 | 后续重复不改写首次时间 |
| 5 | 净值变化保留历史 |
| 6 | SHA256 与实际文件一致 |
| 7 | 原始响应文件不被覆盖 |
| 8 | 同批部分成功部分失败 |
| 9 | 解析失败与无净值严格区分 |
| 10 | 第三方不伪装官方 |
| 11 | UTC 时间戳可解析且带时区 |
| 12 | dry-run 不写文件 |
| 13 | 正式数据库只读（mtime+size 比对） |
| 14 | 不创建正式收益字段/DB 文件 |
| 15 | 命名护栏（无 daily_return/total_return/adjusted_return/分红再投资） |
| N1 | 批量中途异常不丢其他结果 |
| N2 | 非 200 判失败而非"无净值" |
| N3 | 覆盖写被拒绝 |
| N4 | SHA 不一致被拒绝 |
| N5 | 货币不进净值路径 |
| N6 | 请求无鉴权头（无 Cookie/Token） |

全部断言**实际行为**（状态值、文件字节、注册表内容），非函数存在性检查。

## 7. 未实现 / 受限事项（如实说明）

1. **官方渠道未接入**：嘉实等签名接口保持 BLOCKED；5 只基金的观察全部是第三方来源（L4），**不是官方证据**。
2. **未取得任何 published_at**：本轮所有 `first_observed_at` 都是系统首次观察时间；历史 UNKNOWN 不变。
3. **未部署定时任务**：前瞻采集的"每日 3 探针"仅完成设计（见 3B-9.8 路线图），本阶段只验证单次手动链路。
4. **未扩展到 50 只**：按任务要求止于 5 只；扩大前需另立方案（频率合规、存储、负责人）。

## 7A. 3B-9.9.1 限定修复（验收发现，两项）

### 7A.1 净值日期时区偏移（已修复）

- **原问题**：`parse.py` 对 Eastmoney `Data_netWorthTrend` 毫秒时间戳用 `tz=utc` 取整，中国净值日期整体向前偏移一天。实证：`1008604800000` = UTC 2001-12-17 16:00 = 北京时间 2001-12-18 00:00，旧代码输出 `2001-12-17`，正确应为 `2001-12-18`。
- **修复**：`timestamp_ms_to_nav_date()` 明确使用 `Asia/Shanghai`（`zoneinfo`，缺 tzdata 时回退等价固定 UTC+8；中国无夏令时，二者等价）。**不是** UTC 日期加一天，而是按时区转换。
- **货币基金**：`FSRQ` 字符串保持原始日期语义（未改动）；`_valid_date()` 升级为格式 + 真实日历双重校验，`2026-02-30`、`2026-13-01` 判 `DATA_INVALID`，不静默修正。
- **影响范围（已实测）**：重解析 6 个归档原始响应并逐条比对 —— 4 只 pingzhong 基金共 **19,310 条全部早一天**（050002/5658、000051/4236、000001/6063、000005/3353，每条恰好 +1 天；东财时间戳均为北京时间零点即 UTC 前一日 16:00）；货币 20 条不受影响（字符串日期）。
- **对已存注册表的影响**：19,330 条历史键的 `nav_date` 均来自旧解析器，其中 19,310 条 pingzhong 键的日期比真实上海日期早一天。**注册表不改写、不重键、不删记录**（原始证据 + 审计可追溯优先）；后续运行一律使用修复后解析器，新键日期正确。两代键并存时以 `observation_class` 与解析器版本区分，不得混算。
- **日期解释口径标记（3B-9.9.2 新增）**：已对全部 19,330 条补标 `date_interpretation` + `parser_version`（`stamp_legacy_interpretation()`，幂等；不触碰 `first_observed_at_utc`、数值、历史版本、SHA）。其中 19,310 条 pingzhong 记录标 `utc_calendar_day` / parser `0.1.0`（旧 UTC 取整口径，有 3B-9.9.1 代码与本轮重解析比对为证）；20 条货币 `FSRQ` 字符串记录标 `source_string_date` / parser `0.1.0`（字符串日期，不受 UTC 偏移影响）。新记录一律带当前解析器版本（`0.2.0`）与 `asia_shanghai_calendar_day`（净值型）或 `source_string_date`（货币型），逐次观察历史同样携带版本号。

### 7A.2 历史初始化基线与未来前瞻观察分离（已实现，3B-9.9.2 收紧为严格大于）

- **问题**：首次手动运行把 5 只基金的完整历史序列（19,330 键）全部记为"首次观察"，会污染未来新增净值的前瞻统计。
- **实现**：注册表条目新增 `observation_class`（`HISTORICAL_BASELINE` / `FORWARD`）、`forward_observation_eligible`、`baseline_imported_at_utc`、`baseline_first_seen_at_utc`；`record_observations` 按 `nav_date > 2026-12-11`（基线启动日，**严格大于**）划分；`migrate_registry_to_classified()` 迁移旧表（幂等）。
- **3B-9.9.2 边界修正**：原 `>=` 规则把基线启动日当天（2026-12-11）的 1 条记录（`000198|2026-12-11|money_yield`）划入 FORWARD；现统一为**启动日当天及之前一律历史基线**，只有 `nav_date > 2026-12-11` 才允许进入前瞻。`reclassify_baseline_boundary()` 已在真实注册表执行纠正（fixed=1），`first_observed_at_utc` 原样保留。
- **迁移结果（真实注册表，修正后）**：`HISTORICAL_BASELINE` = **19,330**（`forward_observation_eligible=false`），`FORWARD` = **0**。原 `first_observed_at_utc` 原样保留，并复制为 `baseline_first_seen_at_utc`。
- **前瞻统计口径**（`forward_stats()`）：只计 `forward_observation_eligible=true` 且有首次时间的键。当前：forward_keys=0；**基线启动日之后新出现的净值：0 条** —— 如实记 0，不把历史记录充数。
- **规则**：基线启动日之后才发现的历史日期（如重跑拉回 2026-11-20）仍判 `HISTORICAL_BASELINE`，不计入前瞻；`published_at` 仍然没有取得，`first_observed_at` 不能替代官方发布时间。

## 8. 数据库只读一致性（运行前/后）

| 项 | 运行前 | 运行后 |
|---|---|---|
| SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左（未变） |
| 文件大小 | 401,461,248 | 同左 |
| `PRAGMA integrity_check` | ok | ok |
| `daily_return` 非空 | 0 | 0 |

（正式库 mtime/size 由测试 13 与验证脚本双重比对；conftest 生产库守卫全程生效。）

## 9. 三项业务门禁（只读确认）

- `ready_for_backtest=False`
- `ready_for_formal_ranking=False`
- `benchmark_fully_reproducible=False`

本阶段未回测、未排名、未生成买卖建议、未注册任何定时任务/后台服务。
