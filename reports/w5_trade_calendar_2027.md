# W5 数据补证：按上交所 2027 年休市安排补录交易日历

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`016dffe`（W4 后补跑 000509 证据）
- 用户要求：继续推进下一步（W5 交易日历补录，避免 2026-12-31 之后 09:00 定时任务按工作日回退误判 2027 节假日）。
- 边界：独立备份后事务 `INSERT OR IGNORE` 新增 2027 交易日，不删除/不改写 1990–2026 既有日期；不伪造数据；未改 `app/gates.py`；不宣称可正式投资。

## 1. 证据来源与推导规则

- 证据：`reports/evidence/w5_trade_calendar_2027_2026-12-26/trade_calendar_2027_evidence.json`
  - 来源：上海证券交易所《关于上海证券交易所2027年部分节假日休市安排的通知》（上证函〔2026〕4229号，2026-12-23 发布）；通过联网搜索获取通知内容摘要，两次检索结果一致；搜索结果为跳转链接，未保存直接原文 URL，已如实记录文号/标题/发布日期与休市区间，供后续回源核对。
  - 2027 年休市区间（闭市日，含首尾）：
    - 元旦：01-01～01-03（01-04 开市）；
    - 春节：02-05～02-13（02-15 开市；01-31、02-14 周末休市）；
    - 清明节：04-03～04-05（04-06 开市）；
    - 劳动节：05-01～05-05（05-06 开市；05-08 周末休市）；
    - 端午节：06-09（06-10 开市）；
    - 中秋节：09-15（09-16 开市）；
    - 国庆节：10-01～10-07（10-08 开市；09-26、10-09 周末休市）。
  - 推导规则：2027 年内所有周一至周五，排除上述休市区间；周六/周日一律休市（不因调休开市）。
  - 推导结果：共 **243 个交易日**（首日 2027-01-04，末日 2027-12-31），与证据 `expected_trading_days=243` 一致。
- 新增 `scripts/backfill_trade_calendar.py`（默认 dry-run；`--apply` 先备份并校验 SHA/integrity，再事务 `INSERT OR IGNORE`；`expected_trading_days` 不符/区间非法 fail-closed；只补缺失日期，既有日期不删不改）。
- 新增 `tests/test_w5_trade_calendar_2027.py`（2 项：2027 交易日推导与关键开/休市日、临时库 dry-run/备份写入/幂等/异常 fail-closed），**2 passed in 33.76s**。

## 2. 正式库写入结果

- dry-run（`trade_calendar_plan_dryrun_2026-12-26.json`）：`planned_insert=243`、`skip_existing=0`、2027 既有 0 条。
- 正式写入（`trade_calendar_apply_result_2026-12-26.json`）：
  - 独立备份：`data/backups/fund_agent.backup_w5_trade_calendar_20261226_112927.db`，SHA256 `2443caaa27d92e0c04a124d6e8157d6600a6502ba8d0ba9ab2e79eefbbb8b749`（与写入前正式库一致），414,093,312 字节，`integrity_check=ok`；
  - 事务插入 **243 条**；应用后 `trade_calendar` **8,797 → 9,040** 行，范围 `1990-12-19`～`2027-12-31`，2027 年 243 条；幂等复跑 `skip_existing=243`、`planned_insert=0`；
  - 正式库 414,101,504 字节、SHA256 `ef29349eeb42348405124594dee3b25ea653d491368cab25c5fab603165f950d`、`integrity_check=ok`；内容指纹（仅覆盖 `fund_*` 表）保持 `08f1336ecddcf8596fbe0222ef12fa804d5c3834a08ce1be5ee98ae7fe769ced` 不变。
- 流水线交易日判断验证（`_trading_day_status`）：
  - 2027-01-01 → `False / trade_calendar_not_trading`（元旦休市，不再被周末回退误判为交易日）；
  - 2027-01-04 → `True / trade_calendar`；
  - 2027-02-05 → `False`；2027-02-15 → `True`；
  - 2027-10-08 → `True`；2027-10-09（周六）→ `False`。
- 既有 1990–2026 日期未被删改；其他业务表未动。

## 3. 测试与基线同步

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| `tests/test_w5_trade_calendar_2027.py` | **2 passed in 33.76s** | 本次执行 |
| 相关回归（25 个测试文件：W5 日历、daily pipeline、W2–W4 专项、3B-23/27/29/35/41/46/47、3B-6.0.1、历史指纹/行数基线） | **610 passed, 1 warning in 164.72s (0:02:44)** | `reports/evidence/w5_trade_calendar_2027_2026-12-26/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 历史基线同步：因昨晚定时任务新增 62 行净值与 000509 补跑新增 1 行净值，10 个测试文件的 `fund_nav_daily` 基线由 `312935` 更新为真实 `312998`；4 个内容指纹测试更新为 `08f1336e...`（与当前 `db_fingerprint()` 一致；`trade_calendar` 不在内容指纹覆盖范围）。
- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑。

## 4. 文件清单

- 新增：`scripts/backfill_trade_calendar.py`、`tests/test_w5_trade_calendar_2027.py`
- 新增证据：`reports/evidence/w5_trade_calendar_2027_2026-12-26/`（证据 JSON、dry-run、apply 结果、相关测试日志）
- 修改（基线同步）：`tests/test_3b6_1_0_3_2_snapshot.py`、`tests/test_3b6_1_1_1_raw_csv_scan.py`、`tests/test_3b6_1_1_bond_yield.py`、`tests/test_3b6_1_2_benchmark_audit.py`、`tests/test_3b6_2_1_benchmark_taxonomy.py`、`tests/test_3b6_2_3_0_3_h30184_repair.py`、`tests/test_3b6_2_3_0_4_placeholder.py`、`tests/test_3b6_2_3_1_0_1_fix.py`、`tests/test_3b6_2_3_1_0_2_evidence_fix.py`、`tests/test_3b6_2_3_1_0_3_1_proxy_start.py`、`tests/test_3b6_2_3_1_0_3_consistency.py`、`tests/test_3b6_2_3_1_0_total_return.py`
- 正式库（gitignore）：`data/fund_agent.db` 备份后补录 `trade_calendar` 243 行；备份 `data/backups/fund_agent.backup_w5_trade_calendar_20261226_112927.db`
- 报告：`reports/w5_trade_calendar_2027.md`；修改：`CHANGELOG.md`

## 5. 说明与后续

- 2027 休市安排最初来自联网搜索到的上交所通知摘要（文号/日期/区间已记录）；后续若取得可直接访问的官方原文 URL，可补存原文哈希升级证据等级。
- 交易日历只解决定时任务的交易日判断；验证样本仍需等待 2026-01 下旬自然积累 ≥20 条后续净值；门禁保持静态关闭。
- 其余 P1（持有期结构化规则、24 个终止份额费率缺口、同类组 blocked/low 15）与销售服务费缺口仍需官方合同/公告证据，不通过改数据清零。
