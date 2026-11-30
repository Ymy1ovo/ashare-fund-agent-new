# 阶段3B-6.2.3.2.1 官方交易日历数据源审计报告

> **真实调查。未取得日历数据即如实报告，不补全、不编造。**

**本轮任务基线 HEAD**：`7f38481d86843fab436acfcdf667a64a8c663029`

---

## 0. 核心结论

| 市场 | 官方日历取得 | 可用天数 | 覆盖 2004-2026 |
| --- | --- | ---: | --- |
| A 股（上交所） | 部分（单年度休市） | **0** | **否** |
| A 股（深交所） | **发现真实 API，但未取得数据** | **0** | **否** |
| 债券（上交所） | 否 | **0** | **否** |
| 港股（HKEX） | 否 | **0** | **否** |
| **合计** | — | **0 天** | **否** |

**本轮未取得任何可用于历史核验的日历数据。**

---

## 1. 本轮最大发现：深交所真实交易日历 API

### 1.1 调查路径

| 步骤 | 操作 | 结果 |
| ---: | --- | --- |
| 1 | Edge headless 抓取 `https://www.szse.cn/aboutus/calendar/` | **成功（365,843 字符 DOM）** |
| 2 | 定位页面日历容器 `.trade-calendar` | **找到** |
| 3 | 提取年份下拉选项 | **2005–2026（22 年）** |
| 4 | 定位日历 JS 模块 | `tradeCanledar_new.min.js?version=1.2.226` |
| 5 | 分析 JS 中的 API 配置 | **找到真实接口路径** |

### 1.2 找到的真实 API 配置

```javascript
{
  minYear: 2005,
  templateUrl: "/modules/tradeCalendar/template/template_trade.htm",
  monthUrlFirst: pathObj.report_path + "/exchange/onepersistenthour/monthList",
  monthUrl: pathObj.report_path + "/exchange/onepersistenthour/monthList?month=",
  findDayUrlFirst: pathObj.report_path + "/exchange/onepersistenthour/findDay",
  findDayUrl: pathObj.report_path + "/exchange/onepersistenthour/findDay?day="
}
```

**这是真正的官方交易日历接口**：

| 接口 | 粒度 | 覆盖 |
| --- | --- | --- |
| `monthList?month=YYYY-MM` | 月 | 2005–2026 |
| `findDay?day=YYYY-MM-DD` | 日 | 2005–2026 |

### 1.3 阻塞：`report_path` 前缀未确定

| 尝试的 base | 结果 |
| --- | --- |
| `https://www.szse.cn` | **404** |
| `https://reportdocs.static.szse.cn` | **404** |
| `https://res.static.szse.cn` | **404** |
| `https://res.szse.cn` | **404** |
| `https://www.szse.cn/api` | **404** |

**原因**：`report_path` 由 `szsePath.js` 中的 `pathObj` **动态拼装**，
需执行 JS 才能得到真实值。当前环境：

| 工具 | 状态 |
| --- | --- |
| `playwright` | **MISSING** |
| `selenium` | **MISSING** |
| Edge `--dump-dom` | 可用，但**无法捕获 XHR 响应** |

**下一步**：安装 playwright 后捕获网络请求，或从浏览器 DevTools Network 面板手工确认。

---

## 2. 上交所调查

### 2.1 休市安排页

| 项 | 值 |
| --- | --- |
| URL | `https://www.sse.com.cn/disclosure/dealinstruc/closed/` |
| DOM 大小 | **152,434 字节** |
| 提取内容 | **7 行**休市安排 |
| **覆盖范围** | **仅单一年度**（元旦 1月1日为星期四 → 2015 年） |
| 页面生成时间 | `2023-06-05` |
| **可用于历史** | **否** |

### 2.2 「日历」页实为股东大会日历

| 项 | 值 |
| --- | --- |
| URL | `https://www.sse.com.cn/disclosure/dealinstruc/calendar/` |
| DOM 大小 | 170,799 字节 |
| 实际内容 | **股东大会日历**（证券代码 / 网络投票起始日 / 股东会开会日） |
| **与交易日历关系** | **无关** |

### 2.3 API 尝试

| `sqlId` | 结果 |
| --- | --- |
| `COMMON_SSE_ZQPZ_GPLB_MCJS_SSZQ_ALL_L` | HTTP 200 / `data: null` |
| `COMMON_SSE_ZQPZ_GPLB_MCJS_ZZQ_L` | HTTP 200 / `data: null` |
| `COMMON_SSE_SCSJ_JYRL_L` | HTTP 200 / `data: null` |
| `COMMON_SSE_XXPL_JYRL_L` | HTTP 200 / `data: null` |
| `COMMON_SSE_XXPL_GGLL_L` | HTTP 200 / `data: null` |

**JS 静态分析未找到任何 `sqlId` 定义**（`sse_full.js` 373KB、`page_list_category.js` 22KB 均无）。
上交所接口需精确 `sqlId`，**猜测无效**。

---

## 3. 中证指数调查

| 项 | 结果 |
| --- | --- |
| 首页 `https://www.csindex.com.cn/` | **Edge headless 超时**（300s 未完成，页面过重） |
| `/csindex-home/calendar` | **404** |
| `/csindex-home/calendar/trade-date` | **404** |
| `/csindex-home/common/calendar` | **404** |
| `/csindex-home/index-list/query-index-item` | HTTP **500**（服务器异常） |

**中证官网未取得任何日历数据。**

---

## 4. 港股调查

| 项 | 结果 |
| --- | --- |
| Trading Hours 页 | 渲染成功（373,060B）但 **`Trading Calendar` 0 次、`Holiday` 0 次、PDF 链接 0 个** |
| Trading Calendar 页 | **404** |
| 2024 Calendar PDF | **404** |
| Exchange Holidays 页 | **404** |

**港股特殊性全部未取得**：

| # | 事项 | 状态 |
| ---: | --- | --- |
| 1 | 正常交易日 | **未取得** |
| 2 | 公共假期 | **未取得** |
| 3 | **半日市** | **未取得** |
| 4 | **台风及恶劣天气停市** | **未取得** |
| 5 | 特殊停市 | **未取得** |
| 6 | 历史交易时段规则变化 | **未取得** |

---

## 5. 债券市场调查

| 项 | 结果 |
| --- | --- |
| 上交所债券市场专用日历 | **未取得**（休市安排页为单年度） |
| 银行间债券市场日历 | **未调查**（本轮聚焦交易所） |
| 中债指数发布日历 | **未取得** |
| 上交所债券指数发布日历 | **未取得** |

**`H00012` / `N00012` 的适用日历仍为 `unknown`。**
**未将 A 股日历套用于债券。**

---

## 6. 已保存的原始证据

| 文件 | 大小 | 内容 |
| --- | ---: | --- |
| `szse_calendar_dom.html` | **386,656B** | 深交所交易日历页（含 2005-2026 年份选项） |
| `sse_closed_dom.html` | **152,434B** | 上交所休市安排页（7 行） |
| `sse_calendar_page_dom.html` | **170,799B** | 上交所「日历」页（实为股东大会） |
| `calendar_source_discovery.json` | — | 全部调查的结构化记录 |

**每份文件均记录 SHA256。**

---

## 7. 对 2018-06-18 的核验

| 候选 | 市场是否开市 | 指数是否发布 | 能否解释该日行情 |
| --- | --- | --- | --- |
| 8 个股票候选 | **无官方日历证据** | **无** | **否** |

**该日仍保持 `has_unresolved_suspicion`，未升级、未降级。**

---

## 8. 对 2004-01-01 的核验

| 项 | 结果 |
| --- | --- |
| 官方日历能否判断该日是否交易日 | **否**（未取得日历） |
| 能否解释 API 为何返回请求起始日 | **否** |
| 12 条记录状态 | **保持 `suspected_synthetic`** |

**日历证据不能升级为合成机制的官方解释。**

---

## 9. 结论

| 项 | 结果 |
| --- | --- |
| 官方日历取得 | **0 天** |
| 发现真实 API 路径 | **1 个**（深交所，`report_path` 未确定） |
| 可复现的阻塞原因 | **已记录** |
| 连续性状态变化 | **无** |
| T 层级变化 | **无** |

**本轮最大的实质进展是「找到深交所真实 API 路径并确认其覆盖 2005-2026」，
但受限于缺少浏览器网络捕获能力，未能取得实际数据。**

