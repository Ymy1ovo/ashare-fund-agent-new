# 阶段 3B-30 P2 数据治理：场外基金数据补录准备（只读清单/证据校验/回填演练）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`e83a3230030428706e274471f140fc10a6b0670f`（3B-29 已通过 Muse 独立验收）
- 范围：新增 `app/fund_research_workbench/backfill_prep.py`、CLI `scripts/prepare_fund_data_backfill.py`、专项测试 `tests/test_3b30_backfill_prep.py`；`app/fund_research_workbench/__init__.py` 导出补录准备 API；只读生成正式库补录缺口清单（`reports/evidence/phase3B30/backfill/`）。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**数据补录准备工具链已落地：只读生成缺口清单与证据模板，严格校验证据清单（拒绝缺来源、非法费率、重复键、无证据 0 费率），并在只读连接上预演回填计划（计划新增/已存在跳过/冲突）。正式库只读清单显示 120 基金/149 份额、141 份额缺费率（690 条缺失）、12 个持有期名称提示；本阶段不写正式库、不伪造数据。完整 pytest 5101 passed, 1 warning in 1726.09s（28:46），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 正式库只读补录缺口清单

证据：`reports/evidence/phase3B30/backfill/formal_backfill_manifest_2026-12-23.{json,md,_template.csv}`（只读生成，正式库 SHA256 前后不变）。

- 基金本体 120 只、份额 149 个。
- 缺失费率的份额数：141；缺失费率条目数：690。
  - `purchase` 缺 141 份额、`redemption` 缺 138、`management` 缺 137、`custody` 缺 137、`sales_service` 缺 137。
- 持有期名称提示份额 12 个（`000053/010006/010007/010046/010047/010074/010075/010078/010079/010096/010097/010098`），结构化持有期表不可用；禁止从名称推断天数。
- 模板 CSV 按“份额 × 缺失费率类型”逐行预填代码/名称/费率类型，证据字段留空，等待官方来源填写。

## 2. 代码变更

- 新增 `app/fund_research_workbench/backfill_prep.py`：
  - `build_backfill_gap_manifest(db_path)`：只读（`ro_session`）生成缺口清单与持有期名称提示清单，缺失项显式列出，不填 0。
  - `render_backfill_template_csv(manifest)`：生成待填证据 CSV 模板。
  - `render_backfill_manifest_markdown(manifest)`：生成研究沙盒清单报告。
  - `export_backfill_manifest(manifest, out_dir, prefix)`：写出 JSON/CSV/Markdown，拒绝覆盖、非法前缀、非目录。
  - `validate_backfill_manifest(manifest)`：严格校验 `share_code`（6 位 ASCII 数字）、`fee_type`、`rate`（有限且 [0,1]，拒绝布尔/缺失）、`source_name`、`source_url`（http/https）、`evidence_level`（A/A-/B/C）、`effective_from`（合法日期）、重复键；`rate=0` 必须提供显式 `zero_fee_evidence`，不得把缺失当 0。
  - `plan_backfill(db_path, manifest)`：只读预演：份额不存在/已有不同费率 → conflict；已有同费率 → skip_existing；无记录 → planned insert；不写库。
- 新增 `scripts/prepare_fund_data_backfill.py`：CLI `--db/--out-dir/--prefix`，只读生成清单文件；失败返回 1。
- 修改 `app/fund_research_workbench/__init__.py`：导出上述常量与函数。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-30 专项测试 | **4 passed in 16.11s**（exit 0） | `reports/evidence/phase3B30/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-30 + 既有 API/组合测试） | **494 passed, 1 warning in 73.52s (0:01:13)**（exit 0） | `reports/evidence/phase3B30/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5101 passed, 1 warning in 1726.09s (0:28:46)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B30/full_pytest.log` |

专项覆盖：临时库只读清单计数/缺失费率/持有期提示、CSV/Markdown 渲染、导出拒绝覆盖、临时 DB SHA256 不变；证据校验合法/非法用例（缺来源、非法费率、布尔/NaN/负值、缺证据 0 费率、重复键、非法代码/日期）；回填计划 insert/skip/conflict/unknown share/invalid manifest 且临时库 SHA256 不变；CLI 输出三文件、重复运行失败、缺库失败。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未写入正式库。

## 5. 已知限制

1. 本阶段只完成补录准备与演练，未对正式库执行任何写入；实际补录仍需官方来源证据、独立备份与明确迁移授权。
2. 正式库缺失费率 690 条、持有期名称提示 12 个；官方来源材料需逐项收集并填入模板后，经 `validate_backfill_manifest` / `plan_backfill` 校验再决定是否迁移。
3. `rate=0` 必须提供显式零费率证据；持有期天数禁止从基金名称推断。
4. 补录计划当前只处理 `fund_fee_rules` 插入预演；持有期结构化规则需另设迁移方案与授权。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/backfill_prep.py`
- 新增：`scripts/prepare_fund_data_backfill.py`
- 新增：`tests/test_3b30_backfill_prep.py`
- 修改：`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B30/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`backfill/formal_backfill_manifest_2026-12-23.{json,md,_template.csv}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B30_backfill_prep.md`；修改：`CHANGELOG.md`
