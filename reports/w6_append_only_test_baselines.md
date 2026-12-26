# W6 维护：历史数据库基线测试改为“追加式不变量”，兼容每日 09:00 授权增量

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`33269ce`（W5 交易日历补录）
- 背景：定时任务改为每天 09:00 运行前一日收盘数据后，`fund_nav_daily` 每个交易日自然新增；昨晚 +62 行与 000509 补跑 +1 行已使 12 个历史阶段测试的精确行数 `312935` 与 4 个精确内容指纹 `32ca693f…` 连续失效，每次维护手动同步不可持续。
- 范围：仅测试与测试辅助（`tests/_db_baseline_invariants.py`、`tests/test_w6_baseline_invariants.py` 及 12 个历史测试文件）；不写正式库、不改业务代码/门禁/数据。

## 1. 变更内容

### 1.1 统一指纹不变量辅助

新增 `tests/_db_baseline_invariants.py`：
- `MIN_NAV_ROWS = 312998`（2026-12-26 当前真实行数基线）；
- `CORE_FUND_TABLES`（10 张 `fund_*` 表）；
- `assert_fingerprint_append_only(fp)` 校验：
  - `algorithm == "sha256(stable_serialized_rows)"`，主 `sha256` 为 64 位；
  - `row_counts["fund_master"] == 120`、`row_counts["fund_share_classes"] == 149`；
  - `row_counts["fund_nav_daily"] >= 312998`（只增不减，防止历史净值被删除）；
  - 10 张核心表均存在，`table_digests[k]["rows"] == row_counts[k]` 且摘要为 64 位十六进制 SHA256（防结构漂移/摘要缺失）。
- 新增 `tests/test_w6_baseline_invariants.py`：验证接受 `MIN_NAV_ROWS` 与 `MIN_NAV_ROWS+62`，拒绝 `MIN_NAV_ROWS-1` 与摘要行数不一致。

### 1.2 12 个历史测试同步

- **8 个业务行数字典循环**（`test_3b6_2_1_benchmark_taxonomy.py`、`test_3b6_2_3_0_3_h30184_repair.py`、`test_3b6_2_3_0_4_placeholder.py`、`test_3b6_2_3_1_0_1_fix.py`、`test_3b6_2_3_1_0_2_evidence_fix.py`、`test_3b6_2_3_1_0_3_1_proxy_start.py`、`test_3b6_2_3_1_0_3_consistency.py`、`test_3b6_2_3_1_0_total_return.py`）：
  - 仅对 `fund_nav_daily` 改为 `>= 基线`；其余 `fund_master / index_master / index_daily / index_daily_suspect` 仍精确相等；
- **2 个直接行数断言**（`test_3b6_1_1_1_raw_csv_scan.py`、`test_3b6_1_1_bond_yield.py`）：`fund_nav_daily == 312998` → `>= 312998`；`index_daily == 50603` 不变；
- **4 个内容指纹测试**（`test_3b6_1_0_3_2_snapshot.py`、`test_3b6_1_1_1_raw_csv_scan.py`、`test_3b6_1_1_bond_yield.py`、`test_3b6_1_2_benchmark_audit.py`）：精确哈希改为 `assert_fingerprint_append_only(db_fingerprint())`。

## 2. 理由与边界

- 原精确指纹/行数是“当日只读阶段未写入正式库”的快照式断言；在用户授权建立每日增量刷新后，快照必然过时。改为追加式不变量后：
  - 仍强制核心表结构、算法、关键基金/份额数量、历史净值不减少；
  - 仍对非每日变化的业务行数（`index_daily` 等）精确断言；
  - 不再因每日合法新增净值而误报，减少每次维护手动同步风险。
- 若未来新增非 `fund_nav_daily` 的历史数据/表结构变化，仍需按授权流程同步对应断言或证据；本步未放宽 `app/gates.py`、未改研究/回测逻辑。

## 3. 测试结果

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W6 不变量 + 12 个历史基线测试 | **543 passed in 176.89s (0:02:56)** | `reports/evidence/w6_test_baseline_resilience_2026-12-26/related_tests.log` |
| `compileall` | 退出码 0 | 本次执行 |

- 本步仅测试维护，未跑约 24 分钟完整 pytest；正式收口前仍需补跑完整 pytest。
- 未写正式库（DB 状态与 W5 后一致：SHA `ef29349e…`、414,101,504 字节、integrity ok；`fund_nav_daily=312,998`、`trade_calendar=9,040`）。

## 4. 文件清单

- 新增：`tests/_db_baseline_invariants.py`、`tests/test_w6_baseline_invariants.py`
- 修改：上述 12 个历史测试文件
- 新增报告：`reports/w6_append_only_test_baselines.md`；证据：`reports/evidence/w6_test_baseline_resilience_2026-12-26/`；修改 `CHANGELOG.md`
