# 阶段3B-6.2.3.2.2.0.1 指数历史行情记录与实际发布状态语义分离修复

> **修正上一轮逻辑错误：官方历史行情记录存在，不等于实际发布。
> 12 只候选的实际逐日发布状态全部为 `unknown`。**

**本轮任务基线 HEAD**：`1e941e5350f95b3f6dc3b54963ba2a7f5d85c7e8`
**上一阶段**：3B-6.2.3.2.2.0（中证指数发布日历数据源可行性审计）

---

## 1. 上一轮的错误

### 1.1 错在哪里

上一轮 `judge_publication_state()` 的实现：

```python
if has_official_record:
    return {"state": "published"}      # ← 错误
```

把「排除起点填充后的官方历史行情记录」当成 `published` 证据。

### 1.2 为什么错

| 错误假设 | 实际情况 |
| --- | --- |
| `tradeDate` 是实际发布时间 | `tradeDate` 只是**行情日期** |
| 有记录 = 当天发布过 | 记录可能是**事后回溯计算或补录** |
| `tradeDate >= publishDate` 就可信 | 发布日之后的数据同样可能是补录 |

**最直接的反证**：H20184 基日 2004-12-31、发布日 2013-07-15，
接口返回 2004 年起 **2,068 条**数据。这些数据在 2013 年之前物理上不可能存在。

---

## 2. 修复：三个维度严格分离

### 2.1 三维度定义

| 维度 | 回答的问题 | 取值 |
| --- | --- | --- |
| **来源真实性** | 来源是否真实、可复现、可核验？ | A / B / C / D |
| **历史行情记录存在性** | 官方接口当前是否有该日期的行情记录？ | `official_historical_record_observed` / `no_record_in_response` / `not_applicable` |
| **实际发布状态** | 该指数在该日是否实际对外发布？ | `published` / `confirmed_not_published` / `unknown` |

> **三个维度不可互相替代，不得用单一综合等级掩盖差异。**

### 2.2 新的状态判定函数

```python
def judge_publication_state(*, actual_publication_evidence=False,
                            official_absence_evidence=False,
                            reason=None):
    if actual_publication_evidence:
        return {"state": "published"}
    if official_absence_evidence:
        return {"state": "confirmed_not_published"}
    return {"state": "unknown"}
```

**关键变化**：

| 旧签名 | 新签名 |
| --- | --- |
| `has_official_record` | **已删除**（不再是判定依据） |
| `has_absence_proof` | 改为 `official_absence_evidence`（语义更严格） |
| — | 新增 `actual_publication_evidence`（唯一的 published 入口） |

### 2.3 历史行情记录改为独立函数

```python
def judge_record_observation(*, record_in_response, is_start_padding=False):
    # 返回 observation / record_reproducible / does_not_prove
```

**`does_not_prove` 固定包含三条**：

- 该指数在该日实际发布
- 该记录在当日已对外提供
- 该记录不是事后回溯计算或补录

### 2.4 起点填充记录被排除

`judge_record_observation(is_start_padding=True)` 返回
`not_applicable` + `record_reproducible=False`。

审计候选中 `record_count` 已剔除填充行：

```
raw_record_count = 5,323
start_padding_rows = 1
record_count = 5,322
```

---

## 3. `publishDate` 的边界

### 3.1 唯一用途

```python
"usage": "index_level_publish_start_boundary_only",
"may_derive_daily_state": False,
```

### 3.2 明确禁止的三种推导

| 禁止的推导 | 说明 |
| --- | --- |
| `tradeDate >= publishDate` → `published` | 发布日只是整体起点 |
| 发布日之后每个交易日 → `published` | 同上 |
| `publishDate` 之前的数据 → 实际发布记录 | 那是回溯计算结果 |

### 3.3 实测反证

| 代码 | 发布日期 | 发布后记录数 | 发布前记录数 |
| --- | --- | ---: | ---: |
| H00300 | 2005-04-08 | 5,260 | **63** |
| H00905 | 2007-01-15 | 4,831 | **492** |
| H00906 | 2007-01-15 | 4,831 | **492** |
| H00922 | 2008-05-26 | 4,501 | **822** |
| H00942 | 2009-10-28 | 4,153 | **1,170** |
| H20184 | 2013-07-15 | 3,254 | **2,068** |
| H20539 | 2015-01-21 | 2,882 | **1,470** |
| 399997CNY02 | 2015-01-21 | 2,881 | **1,470** |
| H20930 | 2017-01-16 | 2,439 | **566** |
| H00012 | 2018-01-02 | 2,161 | **1,217** |
| N00012 | 2018-01-02 | 2,161 | **1,217** |
| H00016 | 2004-01-02 | 5,564 | **1** |

**12 只全部有发布前数据**——即使全部标记为 unknown，也不能用发布日切分来推断。

---

## 4. 12 只候选的三维度结果

### 4.1 完整表格

| # | 代码 | 官方名称 | 来源 | 记录观察 | 实际发布状态 |
| ---: | --- | --- | --- | --- | --- |
| 1 | `399997CNY02` | 中证白酒净收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 2 | `H00012` | 上证国债指数(净价) | **A** | `official_historical_record_observed` | **`unknown`** |
| 3 | `H00016` | 上证50全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 4 | `H00300` | 沪深300全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 5 | `H00905` | 中证小盘500全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 6 | `H00906` | 中证800全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 7 | `H00922` | 中证红利全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 8 | `H00942` | 中证内需消费主题全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 9 | `H20184` | 中证全指半导体产品与设备全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 10 | `H20539` | 中证白酒全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 11 | `H20930` | 中证港股通综合全收益指数 | **A** | `official_historical_record_observed` | **`unknown`** |
| 12 | `N00012` | 上证国债指数(利息及再投资) | **A** | `official_historical_record_observed` | **`unknown`** |

### 4.2 分维度等级（取代原单一 B 级）

| 维度 | 等级 | 依据 |
| --- | --- | --- |
| 来源真实性 | **A** | 官方域名、可复现、SHA256 已核验、`indexCode`/名称匹配 |
| 历史行情记录存在性 | **A** | 56 份原始响应全部可复核 |
| **实际发布状态** | **D** | 无任何官方逐日发布证据 |

> **原报告用单一「B 级」掩盖了这三个维度的巨大差异，本轮已拆分。**

---

## 5. 六个必须明确的结论

| # | 结论 |
| ---: | --- |
| 1 | **官方历史行情记录存在，不等于实际发布** |
| 2 | **`tradeDate` 不是实际发布时间** |
| 3 | **`publishDate` 不能证明发布日之后每天都实际发布** |
| 4 | **当前没有取得足以证明逐日实际发布的官方证据** |
| 5 | **当前没有取得足以证明逐日未发布的官方证据** |
| 6 | **因此 12 只候选的实际逐日发布状态均不能根据当前证据确定** |

**补充**：官方历史行情记录仍然保留为独立研究证据（维度 2，A 级）。

---

## 6. 发布状态可用性

| 状态 | 是否支持 | 原因 |
| --- | --- | --- |
| `published` | **不支持** | 未取得任何官方逐日实际发布证据（发布时间/发布记录/发布日志） |
| `confirmed_not_published` | **不支持** | 未取得任何官方明确未发布证据；接口无缺失语义 |
| `unknown` | **支持** | 默认状态，适用于 12 只候选的全部日期 |

---

## 7. 上一轮已取得的证据全部保留

| 保留项 | 状态 |
| --- | --- |
| 56 份官方接口原始响应 | **全部保留**，SHA256 不变 |
| 请求清单 `request_manifest.json` | **保留** |
| 日期抽样 `date_samples.json` | **保留** |
| 历史行情记录 | **保留为独立维度证据** |
| 历史行情数据来源真实性等级 | **仍为 A 级，未降低** |
| 起点填充发现 | **保留**，并明确排除其作为记录证据 |
| 回溯数据发现 | **保留**，并明确排除其作为发布证据 |
| 交易所日历对照发现 | **保留** |

**未重新抓取任何证据文件**（无文件损坏）。

---

## 8. 数据保护

| 项 | 值 | 结果 |
| --- | --- | --- |
| SSE 日历 | **1,096** | ✅ |
| SZSE 日历 | **8,034** | ✅ |
| `market_calendar_day` | **9,130** | ✅ |
| `cal_source` | **7** | ✅ |
| `index_publication_calendar` | **0** | ✅ |
| `tr_index_daily_raw` | **55,942** | ✅ |
| `index_daily` | **50,603** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…` | ✅ |
| `H20184` 零值 | **`0.0`** | ✅ |
| 深交所 264 份 SHA | **不变** | ✅ |
| 原有 34 份证据 SHA | **不变** | ✅ |
| **本轮 56 份官方响应 SHA** | **全部不变** | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |

---

## 9. 测试

| 项目 | 结果 |
| --- | --- |
| 专项测试 | 见日志 |
| 全量测试 | 见日志 |

### 9.1 新增测试覆盖（16 项要求全部覆盖）

| # | 要求 | 测试 |
| ---: | --- | --- |
| 1 | 有记录但无发布时间证据 → unknown | `test_record_exists_but_no_publish_evidence_is_unknown` |
| 2 | tradeDate 晚于 publishDate 不自动 published | `test_tradedate_after_publishdate_not_published` |
| 3 | tradeDate 等于 publishDate 不自动 published | `test_tradedate_equal_publishdate_not_published` |
| 4 | publishDate 之前回溯记录不作发布证据 | `test_backfilled_rows_not_publication_evidence` |
| 5 | 起点填充不作真实记录 | `test_start_padding_not_real_record` |
| 6 | 只有官方发布证据才判 published | `test_published_requires_direct_evidence` |
| 7 | 只有官方未发布证据才判 confirmed | `test_confirmed_requires_absence_evidence` |
| 8 | 接口缺失日期仍为 unknown | `test_missing_date_is_unknown` |
| 9 | 交易所休市不判 confirmed | `test_exchange_closed_not_confirmed` |
| 10 | 周末不判 confirmed | `test_weekend_not_confirmed` |
| 11 | 交易所开市不判 published | `test_exchange_open_not_published` |
| 12 | 记录与状态独立保存 | `test_independent_storage` |
| 13 | 12 只全部具备独立状态字段 | `test_all_twelve_have_three_dimensions` |
| 14 | 原始响应 SHA 仍通过 | `test_all_raw_sha_still_valid` |
| 15 | 报告与 JSON 结论一致 | `test_md_and_json_consistent` |
| 16 | `index_publication_calendar` 保持 0 条 | `test_publication_calendar_zero` |

---

## 10. 门禁（不变）

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

---

## 11. 边界

| 项 | 状态 |
| --- | --- |
| 建设正式发布日历 | **未做** |
| 写入 `index_publication_calendar` | **未做**（仍 0 条） |
| 重新抓取证据 | **未做**（无损坏） |
| 修改原始行情数据 | **未做** |
| 降低历史行情来源真实性等级 | **未做**（仍 A 级） |
| 扩大任务范围 | **未做** |

