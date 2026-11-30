# 阶段3B-6.2.3.2.1.1 深交所官方 API 突破报告

> **本轮取得真实官方日历数据 8,034 天，覆盖 2005-01-01 ~ 2026-12-31。**

**本轮任务基线 HEAD**：`c728576f5e524c80682cf9cfb8013afa8e7962fa`

---

## 1. 突破：`report_path` 解析成功

### 1.1 上一轮的阻塞

上一轮已从 `tradeCanledar_new.min.js` 找到接口模板：

```javascript
monthUrl: pathObj.report_path + "/exchange/onepersistenthour/monthList?month="
```

但 `report_path` 由 `pathObj` 动态拼装，尝试 5 个域名全部 404。

### 1.2 本轮解法：找到 `pathObj` 的真实定义文件

| 文件 | 大小 | 含 `pathObj` | 关键内容 |
| --- | ---: | --- | --- |
| `szsePath.js` | 5,267B | **否**（只有域名变量） | — |
| `concatJs.min.js` | 81,655B | 是 | 只用到 `pathObj.report_path` |
| **`concatversion.js`** | **22,398B** | **是** | **`report_path: '/api/report'`** ✅ |

**原文**：

```javascript
unifieduser_path: '/api/uum',    //统一用户接口
user_path: '/api/user',          //用户中心接口地址
search_path: '/api/search',      //搜索接口地址
market_path: '/api/market',      //行情接口地址
disc_path: '/api/disc',          //信息披露接口地址
report_path: '/api/report',      //报表接口地址
bond_path: '/api/bond',          //固收接口地址
```

**`report_path = '/api/report'`，是相对路径。**

---

## 2. 真实 API 响应

### 2.1 月接口

```
GET https://www.szse.cn/api/report/exchange/onepersistenthour/monthList?month=2018-06
Referer: https://www.szse.cn/aboutus/calendar/

{"data":[
  {"zrxh":6,"jybz":"1","jyrq":"2018-06-01"},
  {"zrxh":7,"jybz":"0","jyrq":"2018-06-02"},
  ...
]}
```

| 字段 | 含义 |
| --- | --- |
| `jyrq` | 交易日期 |
| `jybz` | **`1` = 开市，`0` = 休市** |
| `zrxh` | 周内序号（1-7） |

### 2.2 单日接口

```
GET .../findDay?day=2018-06-18
{"code":0,"data":{},"message":"成功"}
```

---

## 3. 抽样验证（4 个年份）

| 月份 | 天数 | 开市 | 休市 | 首日 |
| --- | ---: | ---: | ---: | --- |
| `2005-01` | 31 | 20 | 11 | 2005-01-01 |
| `2018-06` | 30 | 20 | 10 | 2018-06-01 |
| `2025-01` | 31 | 18 | 13 | 2025-01-01 |
| `2026-01` | 31 | 20 | 11 | 2026-01-01 |

**2005 与 2026 均正常返回，确认全区间可用。**

---

## 4. 全量采集结果

| 项 | 值 |
| --- | ---: |
| 采集月份 | **264**（2005-01 ~ 2026-12，22 年 × 12 月） |
| 成功 | **264** |
| 失败 | **0** |
| 总天数 | **8,034** |
| 覆盖率 | **100%** |

**原始响应已逐月保存**：`reports/evidence/phase3B6_2_3_2_1_1/szse_monthly/YYYY-MM.json`（每份含 SHA256）

---

## 5. 导入数据库

| 项 | 值 |
| --- | ---: |
| 表 | `market_calendar_day` |
| market / exchange | `stock` / `SZSE` |
| 导入天数 | **8,034** |
| 覆盖起点 | **2005-01-01** |
| 覆盖终点 | **2026-12-31** |
| 连续 | **True** |
| 缺失年份 | **[]** |
| 证据等级 | **A**（官方直接接口） |

---

## 6. 2018-06-18 官方核验（关键结论）

### 6.1 官方响应

| 日期 | `jybz` | 状态 |
| --- | --- | --- |
| 2018-06-15 | `1` | **开市** |
| 2018-06-16 | `0` | 休市（周六） |
| 2018-06-17 | `0` | 休市（周日） |
| **2018-06-18** | **`0`** | **休市** |
| 2018-06-19 | `1` | **开市** |

### 6.2 结论

> **深交所官方 API 明确返回 `2018-06-18` 休市（`jybz=0`）。**

**这解释了 8 条疑似休市占位行情的技术来源**：
该日 A 股确实休市，但中证指数接口仍返回了一行数据。

### 6.3 边界声明（必须遵守）

| 项 | 说明 |
| --- | --- |
| 已证明 | 深交所**开市状态**为该日休市 |
| **未证明** | 中证指数当日**是否发布行情** |
| 原因 | `market_calendar_day` 是**交易所日历**，`index_publication_calendar` 是**指数发布日历**，两者分离 |

**因此 8 条记录仍保持 `has_unresolved_suspicion`，不因取得交易所日历而升级。**

---

## 7. 数据层边界修复

### 7.1 修复项

| # | 缺陷 | 修复 |
| ---: | --- | --- |
| 1 | `index_publication_calendar.source_id` 允许 NULL | **改为 NOT NULL + 外键** |
| 2 | `insert_calendar_days()` 无日期校验 | **`validate_date()` 严格校验** |
| 3 | `1 if d.get("is_open") else 0` 把 None 转成休市 | **`validate_is_open()` 拒绝 None** |
| 4 | `session_type` 无校验 | **`validate_session_type()` 白名单** |
| 5 | `SSE_CLOSED_20261130` 被标为 `bond` | **改为 `exchange_common`** |

### 7.2 严格日期校验

| 输入 | 结果 |
| --- | --- |
| `2024-02-29` | **接受**（闰年） |
| `2023-02-29` | **拒绝** |
| `2024-13-01` | **拒绝** |
| `2024-00-10` | **拒绝** |
| `2024-1-1` | **拒绝**（格式） |
| `None` / 空值 | **拒绝** |

### 7.3 `is_open` 严格校验

| 输入 | 结果 |
| --- | --- |
| `True` / `1` | 开市 |
| `False` / `0` | 休市 |
| **`None`** | **拒绝**（未知不得当休市） |
| **缺失字段** | **拒绝** |
| `"1"` / `"yes"` | **拒绝** |

### 7.4 来源分类修正

| source_id | 修复前 | 修复后 |
| --- | --- | --- |
| `SSE_CLOSED_20261130` | `bond` | **`exchange_common`** |

**`market` 枚举已扩展**：`stock` / `bond` / `hk` / **`exchange_common`**

**该来源 `usable_for_history` 保持 `0`，不得用于债券指数发布日历。**

---

## 8. 当前数据层状态

| 表 | 行数 |
| --- | ---: |
| `cal_source` | **4** |
| **`market_calendar_day`** | **8,034** |
| `index_publication_calendar` | **0** |

### 8.1 已登记来源

| source_id | market | exchange | 等级 | 可用于历史 |
| --- | --- | --- | --- | --- |
| **`SZSE_API_MONTHLIST_20261130`** | stock | SZSE | **A** | **1** ✅ |
| `SZSE_CAL_PAGE_20261130` | stock | SZSE | B | 0 |
| `SSE_CLOSED_20261130` | **exchange_common** | SSE | B | 0 |
| `SSE_CAL_PAGE_20261130` | stock | SSE | D | 0 |

---

## 9. 覆盖缺口（更新）

| 市场 | 交易所 | 天数 | 覆盖 | 连续 |
| --- | --- | ---: | --- | --- |
| **stock** | **SZSE** | **8,034** | **2005-01-01 ~ 2026-12-31** | **✅** |
| stock | SSE | **0** | — | — |
| bond | SSE | **0** | — | — |
| hk | HKEX | **0** | — | — |

**深交所已完全覆盖；上交所、债券、港股仍为 0。**

---

## 10. 数据保护

| 项 | 值 | 结果 |
| --- | --- | --- |
| `tr_index_daily_raw` | **55,942** | ✅ |
| `index_daily` | **50,603** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…` | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |

