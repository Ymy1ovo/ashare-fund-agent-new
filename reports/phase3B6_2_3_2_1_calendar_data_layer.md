# 阶段3B-6.2.3.2.1 历史日历数据层结构与质量报告

> **数据层已建立，但日历数据为 0 天。空表好过假数据。**

**本轮任务基线 HEAD**：`7f38481d86843fab436acfcdf667a64a8c663029`

---

## 1. 三张表设计

### 1.1 `cal_source`（来源表）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `source_id` | TEXT PK | 来源标识 |
| `market` | TEXT | `stock` / `bond` / `hk`（CHECK 约束） |
| `exchange` | TEXT | SSE / SZSE / HKEX / CSI |
| `source_type` | TEXT | `official_web` / `official_api` / `official_pdf` / `official_html` |
| `official_url` | TEXT | 官方 URL（必填） |
| `source_title` | TEXT | 来源标题 |
| `retrieval_time` | TEXT | 获取时间 |
| `file_path` | TEXT | 本地文件路径 |
| `file_sha256` | TEXT | **文件 SHA256** |
| `file_bytes` | INTEGER | 文件大小 |
| `coverage_start` / `coverage_end` | TEXT | **真实覆盖区间** |
| `evidence_level` | TEXT | A / B / C / D（CHECK 约束） |
| `usable_for_history` | INTEGER | **是否可用于历史核验** |
| `limitation` | TEXT | 限制说明 |

### 1.2 `market_calendar_day`（市场开市日历）

| 字段 | 说明 |
| --- | --- |
| `market` + `exchange` + `calendar_date` | **联合主键**（保证同日不重复） |
| `is_open` | 1 开市 / 0 休市（CHECK 约束） |
| `session_type` | `normal` / `half_day` / `closed` / `special` |
| `holiday_name` | 假期名称 |
| `source_id` | **外键关联来源**（NOT NULL） |
| `evidence_status` | `verified` / `unverified` / `unknown` |

### 1.3 `index_publication_calendar`（指数发布日历）

| 字段 | 说明 |
| --- | --- |
| `index_code` + `calendar_date` | 联合主键 |
| `publication_status` | `published` / `not_published` / `unknown` |
| `publication_evidence` | 发布证据 |
| `source_id` | 外键关联来源 |

---

## 2. 核心设计约束

### 2.1 市场日历与指数发布日历严格分离

> **交易所开市 ≠ 该指数一定有正式行情发布。**

两张表独立存在，**不得互相替代**。

### 2.2 每条记录必须关联来源

`market_calendar_day.source_id` 是 **NOT NULL 外键**——
无来源的日历记录**无法插入**。

### 2.3 未取得即 unknown

`evidence_status` 默认 `unknown`。
`index_publication_calendar.publication_status` 默认 `unknown`。

**不得无证据补全。**

### 2.4 与行情表完全隔离

| 检查 | 结果 |
| --- | --- |
| 日历表前缀 | **`cal_`** |
| 是否触碰 `index_daily` | **否** |
| 是否触碰 `tr_index_daily_raw` | **否** |

---

## 3. 当前数据状态

| 表 | 行数 |
| --- | ---: |
| `cal_source` | **3** |
| `market_calendar_day` | **0** |
| `index_publication_calendar` | **0** |

### 3.1 已登记的 3 个来源

| source_id | market | exchange | evidence_level | usable_for_history |
| --- | --- | --- | --- | --- |
| `SZSE_CAL_PAGE_20261130` | stock | SZSE | **B** | **0** |
| `SSE_CLOSED_20261130` | bond | SSE | **B** | **0** |
| `SSE_CAL_PAGE_20261130` | stock | SSE | **D** | **0** |

**全部 `usable_for_history = 0`。**

### 3.2 为何日历数据为 0

| 来源 | 为何不能写入日历 |
| --- | --- |
| 深交所页 | 发现 API 路径，但 `report_path` 未确定，**未取得数据** |
| 上交所休市页 | 仅单年度，**无法覆盖 2004-2026** |
| 上交所「日历」页 | **实为股东大会日历**，与交易日历无关 |

**宁可有空表，也不填入推测数据。**

---

## 4. 覆盖缺口报告

| 市场 | 交易所 | 天数 | 覆盖起点 | 覆盖终点 | 覆盖年份 | 缺失年份 |
| --- | --- | ---: | --- | --- | --- | --- |
| stock | SZSE | **0** | — | — | **[]** | — |
| bond | SSE | **0** | — | — | **[]** | — |
| hk | HKEX | **0** | — | — | **[]** | — |

**三个市场全部无覆盖。**

---

## 5. 迁移与回滚

| 文件 | 用途 |
| --- | --- |
| `migrations/phase3b6_2_3_2_1_calendar.sql` | 建表（IF NOT EXISTS，幂等） |
| `migrations/phase3b6_2_3_2_1_calendar_down.sql` | 回滚（只删 `cal_*`） |

**回滚不触碰任何行情表或基金表。**

---

## 6. 质量约束

| # | 约束 | 实现 |
| ---: | --- | --- |
| 1 | 同一市场同一日期不重复 | 联合主键 |
| 2 | 日期合法性 | 应用层校验 |
| 3 | 每条记录关联来源 | NOT NULL 外键 |
| 4 | 不得无证据补全 | 默认 `unknown` |
| 5 | 未取得保持 unknown | 不插入任何记录 |
| 6 | 文件更新保留历史版本 | `cal_source` 允许多条 source_id |
| 7 | 可按年度检查覆盖缺口 | `coverage_report()` |

---

## 7. 数据保护核验

| 项 | 值 | 结果 |
| --- | --- | --- |
| `tr_index_daily_raw` | **55,942** | ✅ |
| `index_daily` | **50,603** | ✅ |
| `index_daily` 内容指纹 | `dbbd07c1…` | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |
| 隔离检查 | **True** | ✅ |

**数据库文件 SHA256 因新增 3 张表而变化（预期），但行情数据完全未变。**

---

## 8. 结论

| 项 | 结果 |
| --- | --- |
| 数据层已建立 | **是**（3 张表 + 迁移 + 回滚） |
| 来源已登记 | **3 条** |
| **日历数据** | **0 天** |
| 覆盖缺口 | **全部市场 100% 缺失** |
| 是否可支撑 T4 | **否** |

**数据层结构已就绪，一旦取得官方日历文件即可直接导入。**
**当前不具备任何可用于历史核验的日历数据。**

