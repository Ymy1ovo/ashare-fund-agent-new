# 阶段 3B-9.26 ETF 回测涨跌幅限制规则可靠性治理

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`5f56550e6ba44a5c78346621b611512cce746593`（执行前本地/GitHub/Gitee 三方一致）
- 范围：只处理涨跌幅限制的识别与撮合接入；不改策略信号、撮合的价格/数量逻辑（除涨跌停判定本身）、收益与账本算法，不碰正式数据库、历史记录、门禁、前瞻数据、23:00 定时任务或样本数量。
- 结论：**规则改为按可验证证券元数据（名称/跟踪指数识别板块）+ 交易日期解析：159915 等创业板 ETF 在 2020-08-24 前为 10%、自该日起为 20%；科创板 ETF 自 2019-07-22 起为 20%；主板已确认类别维持 10%；元数据不足以确认时返回 UNKNOWN 且撮合以 `price_limit_unknown` 阻断，不再静默套用普通 10%；完整 pytest 4904 passed, 1 warning in 1458.72s（24:18），0 failed、0 skipped、exit 0。**

## 1. 修复前审计

| 检查点 | 修复前实际行为 |
|---|---|
| 规则定义位置 | `app/backtest/config.py::CATEGORY_RULES` 按类别统一给 10%，`rule_for` 再以代码前缀覆盖（仅 `588`→20%，注释声称覆盖 159/1599 但字典中根本没有） |
| 159915（创业板ETF易方达） | 池中 category=宽基指数ETF → 被套用 10%，全历史错误（2020-08-24 后应为 20%） |
| 类别/交易所/日期区分 | 无交易所/板块字段参与规则；规则在运行开始时每码生成一次，引擎与撮合终身不变，无生效日期概念 |
| 价格基准 | 撮合使用原始价 Quote 与前收盘（正确，未混用复权价）；但涨跌停价 `round(x,4)` 未按 0.001 最小价位取整，边界可差一个 tick |
| 未知类别 | `DEFAULT_CATEGORY_RULE` 静默给 10% 并继续撮合，仅 notes 提示未确认 |
| 前收盘缺失 | 不限制（既有行为，本阶段保留并在报告中说明） |

## 2. 规则来源及生效时间（官方证据）

- **创业板（含 159915）**：深交所《创业板交易特别规定》（2020年修订）确立差异化涨跌幅；深交所 2020-08-21 新闻发言人答记者问与新闻发布会明确：“创业板存量股票、相关基金涨跌幅限制8月24日调整为20%”。即相关基金（含创业板ETF）在 **2020-08-24 起 20%**，此前存量为 **10%**。
  - 来源：[深交所新闻发言人答记者问](https://www.szse.cn/aboutus/trends/news/t20200821_580924.html)、[深交所 2020-08-21 新闻发布会](http://www.szse.cn:8080/aboutus/trends/conference/t20200821_580925.html)、[深交所投教规则解读](https://www.szse.cn/investor/institute/rules/t20200807_580310.html)
- **科创板（588xxx）**：上交所《科创板股票交易特别规定》竞价交易涨跌幅比例 20%（新股上市前5日不设限制为股票口径；池内科创板ETF均于 2019-07-22 开市后上市，按 20% 处理）；2019-07-22 前规则不适用、返回 UNKNOWN。
  - 来源：[上交所投资者教育-科创板交易规则](https://edu.sse.com.cn/attention/c/4869120.shtml)、[上交所 2019-07-19 新闻发布会](https://www.sse.com.cn/aboutus/mediacenter/conference/c/c_20190719_4866750.shtml)
- **主板普通 ETF**：10%（既有确认类别口径不变，不设日期边界）。

## 3. 本阶段实现

### 3.1 日期感知规则模块 `app/backtest/price_limits.py`（新增）

- `resolve_price_limit(code, on_date, *, category, name, tracking_index, override_pct, category_known)` 返回 `PriceLimitDecision{pct, status, board, effective_from, source, rule_version, reason}`。
- 板块识别只依据可验证元数据文本：名称/跟踪指数含“创业板”→chinext、含“科创”→star；**不按代码前缀猜测**（159915 无任何元数据时返回 UNKNOWN，已由测试证明）。
- 显式 `instrument_overrides` 优先级最高（source=instrument_override）。
- 无法确认（元数据不足、日期缺失、科创板生效前、override 非法）一律 `status=unknown, pct=None` 并写明 reason。

### 3.2 配置与规则对象 `app/backtest/config.py`

- 删除仅覆盖 588 的前缀表 `PRICE_LIMIT_OVERRIDES`；`rule_for(code, category, overrides, *, name, tracking_index)` 改为经解析器生成决议元数据，并把决议存入规则字段（board/status/source/version/security_name/tracking_index/override_pct）。
- `price_limit_pct` 保留为兼容字段（override 优先，其次以今日决议为准；未知时保留类别默认 10% 仅作字段占位，撮合不再使用它）。
- 新增 `InstrumentRule.price_limit_decision(on_date)` / `price_limit_pct_on(on_date)` 按交易日动态解析；同一规则对象在 2020-08-21 与 2024-01-02 得到 10% 与 20%，历史/当前互不覆盖。

### 3.3 撮合接入 `app/backtest/execution.py`

- `limit_prices` 改为按 `quote.trade_date` 解析当日比例，并按最小价位 0.001 四舍五入（交易所涨跌停价口径），修正 4 位小数边界差一个 tick 的问题。
- `limit_blocked`：前收盘有效但规则未知 → 返回 `price_limit_unknown`（Broker 既有 defer 路径处理，不假装已验证）；已知的买入 >= 涨停 / 卖出 <= 跌停保守阻断不变；`fill_price` 的区间钳制与阻断顺序不变。
- 前收盘缺失时仍不限制（既有行为；无前收盘无法计算涨跌停价，与本阶段“规则未知”不是同一情形）。

### 3.4 引擎规则来源 `app/backtest/engine.py`

- `_rules` 将池中 `name/tracking_index` 传给 `rule_for`（159915 池行：创业板ETF易方达/创业板指数，验证后可识别），规则未知时在运行 notes 中显式留痕。

159915 历史验证结果：

| 日期 | 识别板块 | 比例 | 来源/版本 |
|---|---|---|---|
| 2020-08-21（生效前交易日） | chinext | 10% | chinext-10pct-before-2020-08-24 |
| 2020-08-24（生效日） | chinext | 20% | chinext-20pct-from-2020-08-24（深交所《创业板交易特别规定》2020修订） |
| 2024-01-02 | chinext | 20% | 同上 |

## 4. 专项测试（对应任务 10 项）

新增 `tests/test_3b9_26_price_limit_rules.py`（15 项含参数化，临时 SQLite + 人工 Quote + 真实 Broker/Engine 路径）：

1. 159915 生效前后解析差异（含同对象两次查询互不覆盖）；
2. 生效后涨停边界（12.0 阻断、11.5 放行）；
3. 生效后跌停边界（8.5 放行、8.0 阻断）与生效前跌停（9.0 阻断）；
4. 超过涨停、低于跌停的异常价经 `fill_price` 钳制后仍阻断；
5. 普通 ETF（510300）2019/2020/2024 三时点均 10% 且边界行为不变；
6. 未知证券/仅代码无元数据：UNKNOWN 且不返回 pct；
7. 缺元数据/类别未知：UNKNOWN 不猜板块、不猜日期外覆盖；
8. 规则未知时撮合返回 `price_limit_unknown`；
9. 引擎按日期用规则：2020-08-24 以 +15% 开盘真实成交（20% 规则）、2020-08-21 同样涨幅被 10% 上限阻断（无当日成交且订单理由含 limit_up）；
10. 科创板 2019-07-22 前 UNKNOWN、生效日 20%；显式 override 全日期生效。

## 5. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 涨跌幅专项 RED | `app/backtest/price_limits` 不存在（collection error，exit 2） | `red_new_tests.log` |
| 涨跌幅专项 GREEN | **15 passed in 13.32s** | `green_new_tests.log` |
| 相关历史回归（回测引擎/撮合/公司行为/验证/重放/门禁与账本专项等 19 文件） | **399 passed, 1 warning in 161.02s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4904 passed, 1 warning in 1458.72s (0:24:18)** | `full_pytest.log` |

## 6. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 九项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；backtest_runs 507、validation_runs 64（与基线一致，测试只用临时库）
- 前瞻 registry 与 62 个响应归档集合哈希不变
- 三门禁仍 False（source=`static_closed`，gate_version=`3B-9.23.v1`），前后一致

兼容说明：

- 未改策略信号、撮合价格/数量算法（仅涨跌停比例来源与取整）、收益与账本/对账逻辑、参数指纹逻辑；
- 普通已确认类别 ETF 的历史行为不变（10%、边界保守阻断、tick 取整对既有 0.05/0.1 步长种子价格无影响）；
- 未知类别证券现在会被涨跌停未知阻断而非静默套用 10%——这是本阶段要求的 fail-closed 变化，会在运行 notes 中留痕。

## 7. 仍未解决的问题及影响

1. **板块识别依赖名称/跟踪指数文本**：池元数据缺失或命名字段不含“创业板/科创”时，即使代码实际属于对应板块也返回 UNKNOWN 并阻断撮合；需在证券主数据层补交易所/板块权威字段时再升级识别（本阶段不改主数据）。
2. **上市首日/前5日无涨跌幅的股票口径未扩展到 ETF**：池内 ETF 均非 IPO 首日股票场景；若未来纳入新上市创业板/科创板基金的首五日数据，需另行建模。
3. **ST/退市整理等股票特殊比例不适用于 ETF**，未建模（池内均为 ETF）。
4. **前收盘缺失仍不限制**：回测首日等无前收情形无法计算涨跌停，沿用既有行为；如需 fail closed 应另行授权改撮合语义。

（完）
