# 阶段3B-6.2.3.2.0.1 官方交易日历浏览器调查审计

> **真实浏览器自动化尝试。记录真实障碍，不伪造成功。**

**本轮任务基线 HEAD**：`88f0a021c2c50a6ef266d5c679459644225acb37`

---

## 1. 调查方法

| 项 | 内容 |
| --- | --- |
| 浏览器 | **Microsoft Edge**（`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`） |
| 方式 | `--headless --disable-gpu --dump-dom`（**真实渲染后 DOM**） |
| 自动化库 | `playwright` **MISSING**、`selenium` **MISSING** |
| 替代方案 | Edge headless 直接 dump DOM |

**这不是 HTTP 请求重试，而是真实浏览器渲染。**

---

## 2. 四项调查结果

### 2.1 上交所休市安排（债券候选）— **部分成功但不可用**

| 项 | 内容 |
| --- | --- |
| URL | `https://www.sse.com.cn/disclosure/dealinstruc/closed/` |
| 结果 | **PARTIAL_SUCCESS** |
| DOM 大小 | **149,372 字节** |
| 提取表格 | **7 行**休市安排 |
| 保存文件 | `sse_closed_dom.html` + `sse_closed_schedule.json` |

**提取到的内容示例**：

```
元旦： 1月1日（星期四）至1月3日（星期六）休市，1月5日（星期一）起照常开市。
春节： 2月15日（星期日）至2月23日（星期一）休市，2月24日（星期二）起照常开市。
清明节：4月4日（星期六）至4月6日（星期一）休市，4月7日（星期二）起照常开市。
```

**为何不可用**：

| 问题 | 说明 |
| --- | --- |
| **仅覆盖单一年度** | 「1月1日为星期四」对应 **2015 年** |
| 页面生成时间 | `2023-06-05`（已过期） |
| **不是债券专用** | 这是**交易所休市安排**，不是债券市场日历 |
| 无法覆盖 | 2004-2026 全区间 |

**结论：`usable_for_history = false`**

### 2.2 上交所债券数据 API — **失败**

| 尝试的 `sqlId` | 结果 |
| --- | --- |
| `COMMON_SSE_ZQPZ_GPLB_MCJS_SSZQ_ALL_L` | HTTP 200 但 `data: null` |
| `COMMON_SSE_ZQPZ_GPLB_MCJS_ZZQ_L` | HTTP 200 但 `data: null` |
| `COMMON_SSE_SCSJ_JYRL_L` | HTTP 200 但 `data: null` |
| `COMMON_SSE_XXPL_JYRL_L` | HTTP 200 但 `data: null` |

**原因**：`sqlId` 参数不正确。上交所需要精确的查询标识符，
无法通过猜测获得。**需要从页面 JS 中提取真实 sqlId。**

### 2.3 港交所交易日历 — **失败**

| 尝试的 URL | 结果 |
| --- | --- |
| `.../Trading-Hours?sc_lang=en` | 渲染成功（373,060B）但**无日历数据** |
| `.../Trading-Calendar?sc_lang=en` | **404** |
| `.../-/media/.../2024-Trading-Calendar.pdf` | **404** |
| `.../Exchange-Holidays?sc_lang=en` | **404** |

**渲染成功页面的内容分析**：

| 关键词 | 出现次数 |
| --- | ---: |
| `Trading Calendar` | **0** |
| `Holiday` | **0** |
| `Typhoon` | **0** |
| `Half Day` | 2 |
| PDF/xlsx 链接 | **0** |

**结论**：页面存在但**不含日历数据**；日历页与 PDF 均 404。

**未覆盖的港股特殊性**：

| # | 事项 | 状态 |
| ---: | --- | --- |
| 1 | 正常交易日 | **未取得** |
| 2 | 公共假期 | **未取得** |
| 3 | **半日市** | **未取得** |
| 4 | **台风及恶劣天气停市** | **未取得** |
| 5 | 特殊停市 | **未取得** |

### 2.4 中证指数官方日历 — **失败**

| 尝试的 URL | 结果 |
| --- | --- |
| `.../csindex-home/calendar` | **404**（Whitelabel Error Page） |
| `.../csindex-home/calendar/trade-date` | **404** |
| `.../csindex-home/common/calendar` | **404** |

**中证官网未提供公开的交易日历接口。**

---

## 3. 汇总

| 目标 | 市场 | 候选 | 结果 | 可用于历史 |
| --- | --- | --- | --- | --- |
| 上交所休市安排 | 债券 | `H00012` `N00012` | **部分成功** | **否** |
| 上交所债券 API | 债券 | 同上 | 失败 | 否 |
| 港交所日历 | 港股 | `H20930` | 失败 | 否 |
| 中证官方日历 | A 股 | 9 个 | 失败 | 否 |

**官方日历取得数：0 / 4 项尝试。**

---

## 4. 已保存的真实障碍证据

| 文件 | 内容 |
| --- | --- |
| `sse_closed_dom.html` | 上交所休市页渲染后 DOM（149,372B） |
| `sse_closed_schedule.json` | 提取的 7 行 + 年份分析 |
| `hkex_trading_hours_dom.html` | 港交所页渲染后 DOM（373,060B，无日历数据） |
| `csindex_calendar_404.html` | 中证 404 页面 |
| `calendar_browser_audit.json` | 全部尝试的结构化记录 |

**每份文件均记录 SHA256。**

---

## 5. 连续性状态：未变

| 候选组 | 连续性 | 变化 |
| --- | --- | --- |
| 9 个股票（除 `399997CNY02`） | `has_unresolved_suspicion` | **无** |
| `399997CNY02` | `verified_against_proxy_calendar` | **无** |
| 债券 2 个 | `unknown` | **无** |
| 港股 1 个 | `unknown` | **无** |

**未取得官方日历 → 不得升级任何连续性状态。**

---

## 6. 对 2018-06-18 疑似休市记录的核验

| 项 | 结果 |
| --- | --- |
| 官方日历证据 | **未取得** |
| 能否解释该日 | **否** |
| 状态 | 保持 `has_unresolved_suspicion` |

**上交所休市页只覆盖单年，无法核验 2018 年。**

---

## 7. 对 2004-01-01 疑似合成记录的核验

| 项 | 结果 |
| --- | --- |
| 官方日历证据 | **未取得** |
| 技术证据 | 对照实验已证实（改起始日后消失） |
| 状态 | 保持 `suspected_synthetic` |

---

## 8. 复现步骤（真实记录）

```bash
# 1. 上交所休市安排
"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless --disable-gpu --dump-dom \
  "https://www.sse.com.cn/disclosure/dealinstruc/closed/" \
  > sse_closed_dom.html

# 2. 港交所交易日历
"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless --disable-gpu --dump-dom \
  "https://www.hkex.com.hk/Services/Trading-hours-and-Severe-Weather-Arrangements/Trading-Hours?sc_lang=en" \
  > hkex_dom.html

# 3. 中证日历
"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless --disable-gpu --dump-dom \
  "https://www.csindex.com.cn/csindex-home/calendar" \
  > csi_cal.html
```

---

## 9. 结论

| 项 | 结果 |
| --- | --- |
| 浏览器自动化已真实执行 | **是**（Edge headless） |
| 官方日历取得 | **0** |
| 部分数据取得 | 1（**不可用于历史**） |
| 连续性状态变化 | **无** |
| T 层级变化 | **无** |

**本轮未取得任何可用于历史核验的官方交易日历。**
**T4 所需的「官方交易日历」条件仍未满足。**

