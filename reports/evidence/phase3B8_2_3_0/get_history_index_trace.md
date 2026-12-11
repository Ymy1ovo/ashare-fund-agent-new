# getHistoryIndex 完整调用链追踪（3B-8.2.3.4 定向补证）

本文件只整理已有归档 JS 中的 getHistoryIndex 完整调用链，不做新的接口探测，不改变 12 指数结论。

## 1. 调用链总览

业务调用（s0188 Vue 方法）→ 别名 a（逗号表达式取末项 = 模块 3191）→ 3191.d 导出函数 p → axios GET 字面量路径 `/perf/indexCsiDsPe` → 响应解析取 `peg`/`tradeDate` 绘 PEG 折线。

并行配置侧：740e `indices.getHistoryIndex:"/perf/indexCsiDsPe"` → K 封装 `i["a"].get(s["a"].indices.getHistoryIndex, e)`，同一最终路径，互相印证。

## 2. 逐环证据（文件均为本目录 probe_raw/static 下归档原件）

| 环节 | 文件 | SHA256 | 字节数 | 定位 |
|---|---|---|---|---|
| 业务调用定义 | s0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js | e24efb5ca432e99480b343c7799502e0464a61e356af55d60717e6e5fc4401c | 1959430 | 偏移 24668：`getHistoryIndex:function(e,t,n)`，参数为 (indexCode,startDate,endDate) |
| 别名来源 | 同上 | 同上 | 同上 | 偏移 21967：`a=(n("d81d"),...,n("3191"))` 逗号表达式取末项，即模块 3191 |
| 直接调用 | 同上 | 同上 | 同上 | 偏移 24718：`Object(a["d"])({indexCode:e,startDate:t,endDate:n})` |
| 参数来源 | 同上 | 同上 | 同上 | 偏移 26540 附近：`getHistoryIndex(this.indexCode, preloadLineData...first/last dates strip slash)`，首末日期去 `/` 拼接 |
| 封装 d→p | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c852cc58fc4f6146a59691b73caac2815987da0c053b2ac4435 | 978869 | 模块 `3191`：`d` 导出 = `p=function(e){return i["a"].get("/perf/indexCsiDsPe",e)}`，GET 字面量直连路径，非 dataService 字段引用 |
| 配置对照 | s0130 同上 | 同上 | 同上 | 模块 `740e`：`indices.getHistoryIndex:"/perf/indexCsiDsPe"`；K 封装 `K=function(e){return i["a"].get(s["a"].indices.getHistoryIndex,e)}` |
| 请求实例 | s0130 同上 | 同上 | 同上 | 模块 `8298` axios 实例，baseURL `/csindex-home`，故完整在线 URL = `https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate=` |
| 响应解析 | s0188 同上 | 同上 | 同上 | 偏移 24973 附近：`if(200!=+e.code)throw e`；`e.data.map(e=>e.peg)` 取最大/最小；`e.data.map(e=>[date,e.peg])` 绘图 |

## 3. 方法与参数（均有源码证据）

- HTTP 方法：GET（封装 `i["a"].get(...)` 字面调用）。
- Query 参数：`{indexCode, startDate, endDate}`（业务调用逐项传入；日期格式为首末日期去 `/`，如 `20240101`）。
- 无需臆测：未发现登录/鉴权头要求；未发现分页参数。

## 4. 响应字段与口径判定

- 实际消费字段：`tradeDate`、`peg`（及展示用 `indexName`）。**无 `close`，无 `changePct`**。
- 结论：该接口返回 PEG 估值序列，用于指数详情页 PEG 走势图；**不是历史日度收盘行情，不能作为官方日度数据证据**。
- 12 个指数（399997CNY02、H00012、H00016、H00300、H00905、H00906、H00922、H00942、H20184、H20539、H20930、N00012，H00012/N00012 与 399997CNY02/H20539 均独立）仍全部保持 `unknown`，不得外推，不得改判 unavailable。

## 5. 归档恢复说明

- s0188 文件在上一提交中为 0 字节（下载失败占位），本轮已从父提交 `54b7f0d8e658208ab81e4495a8f22fe46995286c` 原样恢复，未修改一字节。
- 恢复后 git blob 哈希 `7e02b4f...84139e` 与父提交完全一致；SHA256 见上表；js_call_graph.md 中该文件 4 行引用已同步更新为真实 SHA/偏移/行号。
