# 阶段 3B-17 场外基金回测进阶（四）：管理费 / 托管费显式核对

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`beb46e59160a72b18972aca4d76499e8c60d89c0`（3B-16 已通过独立验收；开工前核对）
- 范围：新增独立只读模块 `app/fund_backtest/annual_fees.py`、专项测试 `tests/test_3b17_annual_fees.py`；在 `app/fund_backtest/__init__.py` 导出 API；页面 6 与页面 8 在回测结果中展示“管理费/托管费显式核对”；同步 3 个历史守卫白名单（仅追加 `annual_fees.py`）。未修改正式数据库、无迁移；三门禁保持 False。
- 结论：**管理费/托管费显式核对已落地：只读加载 `fund_fee_rules` 中 management/custody/sales_service 年度费率，校验 `is_annual=1`、费率有限且在 `[0, 0.10]`、无重复规则、与 `fund_share_classes` 年度费率列（若存在且非 NULL）一致；缺管理费/托管费默认 fail-closed，显式允许不完整时返回 None/incomplete 而非 0；传入回测结果时按平均持仓市值估算年度费用金额，明确标注“已嵌入净值、不重复扣减回测权益”。完整 pytest 5051 passed, 1 warning in 1704.25s（28:24），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计边界与口径

- 正式库只读核查：`fund_fee_rules` 含 `management` 12 条、`custody` 12 条、`sales_service` 12 条，均为 `is_annual=1`，费率区间 management `0.0015~0.012`、custody `0.0005~0.002`、sales_service `0.0~0.004`；`fund_share_classes.management_fee/custody_fee/sales_service_fee` 全部为 NULL。库内仅部分份额具备年度费率规则，其余基金缺管理费/托管费规则。
- 核心原则：场外基金单位净值通常已扣除管理费/托管费，本阶段**只做显式披露与核对，不重复扣减回测权益**；`deducted_from_equity=False`、`already_embedded_in_nav=True`、`estimate_only=True`。
- Fail-closed：
  - 费率非数值、NaN/Inf、负数、超过 0.10 一律抛 `FundRuleError`；
  - 同一基金同一 fee_type 出现多条规则（包括不同生效期）一律 fail-closed，不静默选择；
  - 存在年度费率记录但缺 `is_annual` 列或 `is_annual != 1` 一律 fail-closed；
  - `fund_share_classes` 年度费率列非 NULL 但缺对应规则或与规则不一致一律 fail-closed；
  - 缺失 management/custody 默认 `require_complete=True` 抛 `FundRuleError`；调用方显式 `require_complete=False` 时返回 `complete=False`、`missing`、对应费率为 `None`，展示层显示 N/A，不填 0；
  - 传入回测结果时校验类型、曲线非空、最终对账与逐日对账通过、持仓市值有限非负，否则 fail-closed；
  - 旧库缺少 `is_annual`/`announcement_id` 等可选列时，无年度规则仍可返回 incomplete；若存在年度规则但缺 `is_annual` 列则 fail-closed；旧库无 `fund_share_classes` 年度费率列时跳过列交叉核对。

## 2. `app/fund_backtest/annual_fees.py` 新增 API

- 常量：`ANNUAL_FEE_TYPES = ("management","custody","sales_service")`、`REQUIRED_ANNUAL_FEE_TYPES = ("management","custody")`、`ANNUAL_FEE_NOTE`。
- `AnnualFeeRates`（frozen dataclass）：`fund_code`、`management_fee`、`custody_fee`、`sales_service_fee`、`sources`（含 source/evidence_level/effective_from/effective_to/announcement_id）、`missing`、`complete`、`combined_management_custody_rate`、`note`、`research_only=True`、`is_formal_advice=False`；提供 `to_dict()`。
- `load_annual_fee_rates(db_path, fund_code, *, require_complete=True) -> AnnualFeeRates`：复用既有 `_ro_connect` / `_resolve_share_class`（SQLite URI `?mode=ro`），只读加载并核对年度费率；不写库。
- `reconcile_annual_fees(db_path, fund_code, *, result=None, require_complete=True) -> dict`：返回费率披露、缺失项、状态（`ok`/`incomplete`）、平均持仓市值、估算年管理费/托管费/合计（基于平均持仓市值 × 年费率；缺失时为 None）、`already_embedded_in_nav=True`、`deducted_from_equity=False`、`estimate_only=True`、`research_only=True`、`is_formal_advice=False`。
- 导出：`__init__.py` 新增 `AnnualFeeRates`、`ANNUAL_FEE_TYPES`、`REQUIRED_ANNUAL_FEE_TYPES`、`ANNUAL_FEE_NOTE`、`load_annual_fee_rates`、`reconcile_annual_fees`。

## 3. 页面集成

- `dashboard/pages/6_场外基金回测.py`：新增 `build_annual_fee_audit_row` helper；回测完成后显示“管理费/托管费显式核对”表格（管理费率、托管费率、销售服务费率、管理+托管合计、平均持仓市值、估算年管理费/托管费/合计、状态、缺失项）；缺失项提示 fail-closed；说明“管理费/托管费通常已嵌入净值，本核对仅作显式披露，不重复扣减回测权益”。
- `dashboard/pages/8_多基金组合定投回测.py`：新增 `build_annual_fee_audit_rows` helper；`render_results` 支持可选 `annual_fee_rows` 并展示多基金年度费率核对表；同样标注已嵌入净值、不重复扣减；缺失项显示 N/A 不填 0。
- 页面保持只读 DB、不调用 `init_db`、不输出违禁建议措辞，所有结果保留研究沙盒标识。

## 4. 守卫测试白名单同步

按手册要求，向 `app/fund_backtest/` 新增 `annual_fees.py` 后同步更新 3 个历史守卫测试的允许文件名集合（仅在原集合中追加 `"annual_fees.py"`，不放宽任何其他断言）：
- `tests/test_3b4_3_data_quality.py`
- `tests/test_research_3b3_fund_data.py`
- `tests/test_research_3b4_1_critical_sources.py`（两处）

## 5. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-17 专项测试 | **6 passed in 20.69s**（exit 0） | `reports/evidence/phase3B17/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11 + 3B-12 + 3B-14 + 3B-15 + 3B-16 + 3B-17） | **412 passed in 43.34s**（exit 0） | `reports/evidence/phase3B17/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5051 passed, 1 warning in 1704.25s (0:28:24)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B17/full_pytest.log` |

专项覆盖：完整年度费率加载与来源披露；缺管理费/托管费默认 fail-closed 与 `require_complete=False` 返回 None/incomplete（不填 0）；负费率/超上限/`is_annual=0`/重复规则/列冲突/列非空但缺规则/未知基金/缺表 fail-closed；旧库缺年度列兼容；传入回测结果的显式核对与不重复扣减（`final_equity` 前后不变、JSON 可序列化）；非法结果类型/空曲线/NaN/负持仓市值 fail-closed；临时 SQLite 文件 SHA256 前后不变；页面 6/8 helper 与静态文案/无违禁词检查。

## 6. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `fees.py`、`ledger.py`、`engine.py`、`metrics.py`、`holding.py`、`report_export.py`、`adapter.py`、`models.py`、`portfolio.py`；完整 pytest 后未出现额外工作区副作用。

## 7. 已知限制

1. 正式库仅 12 个份额具备 management/custody 年度费率规则；其余基金默认 fail-closed，页面显示缺失（N/A），不填 0；如需覆盖更多基金需补数据。
2. 估算年度费用按回测期间平均持仓市值 × 年费率计算，仅作披露参考，不等于基金净值中实际逐日计提金额（净值已扣除费用，无法从净值反推精确每日计提）。
3. 同一基金同一 fee_type 存在多个生效期规则时目前 fail-closed，不做按区间切换选择；后续如需要可在数据层补齐生效区间语义后扩展。
4. 页面 6/8 的年度费率核对在回测完成后展示，不改变既有汇总指标、账本守恒或报告导出格式。
5. 3B-17 完成后，手册中“场外基金回测进阶”四项（持有期、多基金组合、报告导出、管理/托管费核对）均已落地；后续 P2 产品化（日报/历史报告/风险预警）或 P2/P3 决策辅助需另行规划，三门禁仍保持关闭。

## 8. 本轮文件清单

- 新增：`app/fund_backtest/annual_fees.py`
- 新增：`tests/test_3b17_annual_fees.py`
- 修改：`app/fund_backtest/__init__.py`
- 修改：`dashboard/pages/6_场外基金回测.py`、`dashboard/pages/8_多基金组合定投回测.py`
- 修改（仅白名单追加）：`tests/test_3b4_3_data_quality.py`、`tests/test_research_3b3_fund_data.py`、`tests/test_research_3b4_1_critical_sources.py`
- 新增证据：`reports/evidence/phase3B17/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B17_annual_fees.md`；修改：`CHANGELOG.md`
