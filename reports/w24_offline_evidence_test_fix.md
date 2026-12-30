# W24 修复既有 3B-6.2.3.0 官方证据测试在线覆盖受控 PDF 的副作用（离线夹具；不写库）

- 执行日期：2026-12-30（Asia/Shanghai）
- 基线提交：`2c8c50f`（W23：W22 后完整 pytest 全量回归收口）
- 用户要求：“进行后续工作吧”，落实 W22/W23 报告与 Muse 复核建议（W23 全量 pytest 期间既有 `test_3b6_2_3_0_official_evidence.py::test_api_name_mismatch_fails` 在线调用 `verify_index("000300")` 覆盖受版本控制的 `000300_factsheet.pdf`，需改为离线/临时目录）。
- 边界：仅修改测试夹具使该用例离线只读；未改正式库/schema、未改 `app/gates.py`、无新备份；`research_only=True`、`is_formal_advice=False`。

## 1. 问题与修复

- 问题：`tests/test_3b6_2_3_0_official_evidence.py::test_api_name_mismatch_fails` 直接调用 `scripts.audit_3b6_2_3_0_evidence.verify_index("000300", conn)`，内部 `fetch_methodology`/`fetch_factsheet` 在线下载并 `write_bytes` 覆盖受版本控制的 `reports/evidence/phase3B6_2_3_0/000300_factsheet.pdf`（W23 全量运行中 451,156→454,679 B，10:15:38），且 `probe_series` 会走 akshare 网络/缓存；导致全量 pytest 后工作区变脏、结果依赖外网。
- 修复（仅测试文件）：该用例改为 `monkeypatch` 离线夹具——
  - `fetch_index_basic`、`fetch_methodology`、`probe_series`、`numerical_verify` 全部替换为固定本地返回（`fetch_methodology` 指向已入库的只读 `000300_Index_Methodology_cn.pdf`，不写文件）；
  - `audit_db_series`/`audit_master_row` 仍对正式库只读查询（`_db_connect` mode=ro，无写入）；
  - 同时校验两种情形：API 返回名称与官方全称一致 → `api_name_identity_verified is True`；仅代码相同但名称改为“沪深300全收益指数” → `api_name_identity_verified is False`（真正覆盖“名称不匹配必须失败”的原意）。
- 未修改 `scripts/audit_3b6_2_3_0_evidence.py` 生产逻辑。

## 2. 验证结果

- 该测试文件单独运行：**53 passed in 18.09s**（exit 0，无网络下载、无文件写入）。
- 相关 4 文件（`test_3b6_2_3_0_official_evidence.py`、`test_3b6_2_3_0_2_continuity.py`、`test_3b6_2_3_0_3_h30184_repair.py`、`test_3b6_2_3_0_4_placeholder.py`）：**199 passed in 61.75s (0:01:01)**（日志 `related_tests.log`，exit 0）。
- 受控 PDF 核验：运行前后 blob hash 均为 `22e120c88b213c1ce00a3f8fc9e99c97114bfedc`（= HEAD，未再被覆盖）；工作区仅本测试文件与 W24 新证据。
- 正式库只读核验：前后快照一致（415,117,312 B、SHA `db20630b…`、mtime_ns `1798595111629835600`、integrity ok、FK 0、61 表、`fund_open_closed_periods=0`、12 表指纹 `ba2d93b1…`）。
- `compileall` 退出码 0；违禁词扫描（报告/CHANGELOG/W24 证据/测试文件）0 命中。

## 3. 文件清单

- 修改：`tests/test_3b6_2_3_0_official_evidence.py`、`CHANGELOG.md`
- 新增报告：`reports/w24_offline_evidence_test_fix.md`
- 新增证据：`reports/evidence/w24_offline_evidence_test_2026-12-30/`（`related_tests.log`、`db_state_before/after_w24.json`、`w24_offline_test_result_2026-12-30.json`）
- 未修改正式库/无新备份。

## 4. 说明与后续

1. 全量 pytest 不再因该用例覆盖受控证据 PDF，后续收口工作区可保持干净、结果不依赖外网。
2. 501055 仍待 2021-03-13 第二开放期公告官方原文（E1），取得后按 W22 清单格式 dry-run → 独立备份 → apply → 复检；`validation_samples` 继续等每日 09:00 流水线累计（下次 2026-12-31 09:00），三门禁保持 `false / static_closed`。
