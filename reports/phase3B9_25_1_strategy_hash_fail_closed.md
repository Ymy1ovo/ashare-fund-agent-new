# 阶段 3B-9.25.1 策略参数快照缺失哈希时必须拒绝验证

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`db4bf3c0027df092289c260ca946ee947516445e`（执行前本地/GitHub/Gitee 三方一致）
- 范围：只修复参数快照完整性校验的一个边界（存储哈希缺失），不改哈希算法、不改任何已保存记录、不碰正式库/门禁/前瞻数据/定时任务/策略与账本算法。
- 结论：**快照必须同时满足 schema 支持、`proof_status=proven`、存储哈希存在且为非空字符串、且与重算哈希完全一致，才可认定为已验证（含 manifest 的 `snapshot_verified` 与 replay 的放行）；哈希缺失（None/空/空白/非字符串）与哈希不匹配分别报告并拒绝，replay 在登记 attempt 之前拒绝且不新建任何记录；完整 pytest 4889 passed, 1 warning in 1314.72s（21:54），0 failed、0 skipped、exit 0。**

## 1. 修复前问题

`app/backtest/strategy_params.py::verify_strategy_snapshot` 原实现仅在 `expected_hash` 为真值时比较：

```python
if expected_hash:
    actual = strategy_params_hash(snapshot)
    if actual != expected_hash:
        reasons.append("strategy params hash mismatch")
```

快照存在但存储哈希缺失/为空/`None` 时比较被整段跳过，叠加 schema/proof 均合法即可返回 ok，进而被 manifest 标为 `snapshot_verified`、被 replay 放行并登记 attempt——实测（专项 RED）缺失哈希的临时记录可成功重放。

## 2. 本阶段修复

只改两处：

### 2.1 `app/backtest/strategy_params.py::verify_strategy_snapshot`

- 校验顺序不变：快照非空 dict → schema 在支持集内 → proof_status 为 proven；
- 哈希校验改为始终执行：
  - `expected_hash` 不是非空字符串（None / `""` / 空白 / 非字符串）→ 原因 `strategy params hash missing`；
  - 非空字符串但与 `strategy_params_hash(snapshot)` 重算值不一致 → 原因 `strategy params hash mismatch`；
- 两类原因互不冒充：缺失不再被误报为匹配或静默跳过。哈希算法本身未改。

### 2.2 `app/replay/manifest.py` 原因分类

- manifest 读取存储哈希沿用既有兜底：`config_json` 缺失/为空时回退 `summary_json`（两处都在 JSON 中由同一落盘写入）；
- 校验原因中新增 `hash missing` 分支，记缺失项 `strategy_params_hash_missing`，`params_proof.strategy_params` 不再是 `snapshot_verified`，记录不可忠实重放；
- `app/replay/runner.py` 无需改调用顺序：其既有快照预检（登记 attempt 之前）直接消费同一校验结果，缺失哈希时返回 failed、理由含 `hash missing`，且不新建 attempt/回测记录（专项断言计数不变）。

## 3. 专项测试（新增 10 项，全部临时 SQLite）

新增 `tests/test_3b9_25_1_strategy_hash_fail_closed.py`：

| # | 场景 | 断言 |
|---|---|---|
| 1 | 快照存在但 config+summary 两处哈希均缺失 | manifest 非 snapshot_verified、缺失项含 `strategy_params_hash_missing`、`replayable is False` |
| 2 | 哈希为空字符串 replay 拒绝 | outcome failed 且理由含 `hash missing` |
| 3 | 哈希为 None replay 拒绝 | 同上 |
| 4 | 拒绝发生在 attempt 登记之前 | replay 前后 backtest_runs 计数与 replay_attempts 计数均不变 |
| 5 | config 缺哈希、summary 有有效哈希 | manifest 仍 `snapshot_verified` 且 replay 成功（research_success） |
| 6 | 原有效快照正常 manifest/读取/重放 | 参数窗口 20 快照与重放一致 |
| 单元 | None/`""`/空白/非字符串(int) 四种缺失形态 | 均拒绝且理由为 hash missing（非 mismatch） |
| 单元 | 正确哈希通过、错误哈希 mismatch 且与 missing 区分 | 两类原因互不冒充 |

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 缺失哈希专项 RED | 7 failed, 3 passed（缺失形态/manifest/replay 放行问题确认） | `red_new_tests.log` |
| 专项 + 3B-9.25 原专项 GREEN | **20 passed in 22.95s**（新增 10 项含参数化，原 10 项不变） | `green_new_tests.log` |
| 相关回归（replay/manifest/审计/存储/集成/门禁/账本/参数等 12 文件） | **266 passed, 1 warning in 212.78s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **FULL_PYTEST_RESULT** | `full_pytest.log` |

## 5. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 九项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；backtest_runs 507、validation_runs 64（与基线一致，测试只用临时库）
- 前瞻 registry 与 62 个响应归档集合哈希不变
- 三门禁仍 False（source=`static_closed`，gate_version=`3B-9.23.v1`），前后一致

兼容说明：

- 有效快照的校验结果与既有行为完全一致（哈希算法、schema、proof 口径未变；3B-9.25 专项全绿）；
- 仅当存储哈希缺失时由“放行”变为“拒绝”，受影响的是完整性不达标的记录，符合 fail-closed 预期；
- 未改历史记录、未执行任何数据库迁移。

## 6. 仍未解决的问题及影响

1. **无快照的历史记录仍可能走旧证明路径**（`config.strategy_params` 中真实存在 ma_window/weights 时）：这是 3B-9.25 已建立的兼容口径，本阶段不扩大范围；其参数可证明性低于快照路径。
2. **哈希缺失与哈希不匹配在 manifest 缺失项中分别记名**，runner 理由文本区分二者；下游若按字符串匹配原因文案，需同步新原因词 `hash missing`。
3. 快照本身不含独立签名：存储哈希防的是“参数与哈希不一致/缺失”，不防持有写权限者同时篡改参数并重算哈希——这与 3B-9.25 既有威胁模型一致，非本阶段范围。

（完）
