# 维护：前瞻观察 registry 存储瘦身（2026-12-25）

- 背景：昨晚（2026-12-24 收盘）样本基金前瞻观察采集成功后，GitHub 推送提示 `data/forward_observation/registry.json` 已达 **87.6 MiB**（超过 50MB 建议值，接近 100MB 硬限制）。
- 根因：`app/fund/forward_observation/store.py::record_observations` 每次拉取全量历史净值时，都会对每个已存在的历史日期追加一条完整 `history` 项；5 只样本基金约有 19,370 个历史日期，每天重复写入相同历史基线观察，导致 registry 每天增长约 7MB（瘦身前 23,484 条目 / 212,869 个 history 项 / 91,851,754 字节）。
- 方案：选择 **registry 存储瘦身**（不迁移 Git LFS，避免改写既有已推送历史；瘦身后文件 <50MB 且不再随历史基线重复膨胀）。

## 1. 代码修改

- `app/fund/forward_observation/store.py`
  - 新增历史观察去重签名 `_history_signature`（`nav_value`、`extra`、`source_name`、`evidence_level`、`parser_version`；忽略仅 `observed_at_utc`/`observation_id` 不同的完全重复记录）。
  - `record_observations`：对 `forward_observation_eligible=False` 的历史基线条目，仅在签名变化时追加 `history`；前瞻条目（`forward_observation_eligible=True`）保留全部重复观察历史；首次观察时间 `first_observed_at_utc` 与条目字段不变。
  - 新增幂等 `compact_registry(root, dry_run=False)`：只压缩历史基线重复 `history` 项，不改 observations 键集合、前瞻历史、首次时间与任何 `responses/` 原始响应文件。
- 新增 `scripts/compact_forward_registry.py`：支持 `--dry-run` 与 `--root`，输出 JSON 统计。
- 测试：新增 `tests/test_forward_registry_compact.py`（3 项：基线去重/前瞻保留、dry-run/压缩幂等/响应与首次时间保护、CLI 与坏 registry fail-closed）；更新 `tests/test_3b9_9_forward_observation.py` 中基线重复历史断言（`test_04` 基线重复不再追加 history；`test_35` 改为前瞻日期验证重复版本历史保留）。

## 2. 实库瘦身结果

- 执行：`PYTHONUTF8=1 .venv/Scripts/python.exe scripts/compact_forward_registry.py`（先 `--dry-run` 确认，再实际写入；执行前版本已提交在 `45093b0`，可回溯）。
- 结果（`reports/evidence/forward_registry_compaction_2026-12-25/` 的 `before.json` / `after.json` / `verification.json` / `compaction_stats.json`）：
  - 条目数不变：**23,484**（历史基线 23,435 / 前瞻 49）；前瞻基金 5 只、`forward_max_nav_date=2026-12-24` 不变；
  - `history` 项：**212,869 → 38,916**，去重 **173,953** 项（保留解析版本 `0.1.0 → 0.2.0` 过渡与数值/来源变化；15,234 个基线条目保留 2 个版本属正常）；
  - registry 字节数：**91,851,754 → 29,182,524**（减少 **62,669,230 字节，-68.23%**，约 87.6MiB → 27.8MiB）；
  - 幂等：再次 `--dry-run` 返回 `dropped_history_items=0`、`entries_changed=0`；
  - 原始响应未动：112 个响应文件集合 SHA256 `b5417655c096779e221344feab8fca2034bc9701ce6e26709df5d4f476ff4240` 前后一致；
  - 正式库未动：SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、245,656 条净值、integrity `ok`；
  - 日报前瞻摘要（`2026-12-25`）：total 23,484 / FORWARD 49 / `latest_forward_nav_date=2026-12-24` / 当日新增 5 / 响应文件 112，读取正常。

## 3. 测试与验证

- 相关测试（3B-9.9 / 3B-9.14 / registry 去重专项 / 日报与历史日报 API / 3B-40~46 / API 发现）：**94 passed, 1 warning in 87.15s (0:01:27)**，日志 `reports/evidence/forward_registry_compaction_2026-12-25/related_tests.log`。
- 未重跑完整 5153 项全量（本次只改前瞻观察 store 及对应测试，相关读取路径均已覆盖）；如需重新验收可单独补跑全量。
- 合规：未写正式数据库、未改 `app/quant`/`app/data`、未注册定时任务、三门禁保持 False；只瘦身 registry 并修改前瞻观察存储层与相关测试。

## 4. 后续建议

- 当前 registry 29.18MB < 50MB 建议值；后续每日采集仅新增少量前瞻条目，历史基线不再重复膨胀；若未来仍显著增长或需要跨机器管理，再评估 Git LFS。
- 已推送历史提交中仍包含旧 87.6MB blob（GitHub 已接受且禁止 force push），不在本轮改写历史。
