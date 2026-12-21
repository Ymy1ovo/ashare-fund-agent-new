# 阶段 3B-9.26.1 instrument_overrides 局部覆盖误锁死涨跌幅修复

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`db0ccbecdc8a3872d43588820c1463173ab187ce`
- 范围：只修 `rule_for()` 的 override 提取作用域 + 补上一阶段报告第 82 行结果占位符；不改 `price_limits.py`/`execution.py`/`engine.py`，不碰正式库/历史记录/门禁/前瞻数据/定时任务。

## 1. Bug 与修复

`app/backtest/config.py::rule_for()` 原逻辑在 `payload.update(overrides[code])` 后用 `payload.get("price_limit_pct")` 取 override：当 overrides 只覆盖非涨跌幅字段（如 `settlement_days`）时，读到的是类别默认 0.10 并被误当显式涨跌幅 override，使 159915 在 2020-08-24 后仍被锁死 10%。

修复：仅当 `"price_limit_pct" in overrides[code]` 时才取其值作为 `override_pct`；显式为 None 时保持 None（不算有效覆盖、继续走日期感知解析、不报错）。

## 2. 回归测试

在 `tests/test_3b9_26_price_limit_rules.py` 新增 `test_partial_override_does_not_lock_price_limit`：

- 159915 + `{"settlement_days": 0}`：settlement=0、override_pct=None，2020-08-21→0.10、2020-08-24→0.20、2024-01-02→0.20；
- 159915 + `{"price_limit_pct": 0.30}`：全日期 0.30（显式覆盖仍生效）；
- 159915 + `{"price_limit_pct": None}`：override_pct=None 且 2024 年按日期规则 0.20。

RED（修复前）：新测试失败，`price_limit_override_pct == 0.1`（误锁死复现，见 `red_new_tests.log`）。
GREEN：涨跌幅专项 + 策略参数专项 + 缺失哈希专项 + 回测引擎测试合计 **48 passed in 24.92s**（`green_new_tests.log`）。
完整 pytest：4905 passed, 1 warning in 1719.35s（28:39），0 failed、0 skipped、exit 0（见 `full_pytest.log`）。

## 3. 文档补齐

`reports/phase3B9_26_etf_price_limit_rules.md` 第 82 行表格占位符已替换为真实结果：**4904 passed, 1 warning in 1458.72s (0:24:18)**。

## 4. 安全证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，九项 unchanged 均为 true）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、无侧车文件；59 表、组合四表 0 行、历史计数不变；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。

（完）
