# JS call graph (js_call_graph)

method: read-only archived JS; extract dataService refs, aliases, get/post wrappers, literal paths; chain business-module -> config-field -> final-path -> method -> params; config definition located in s0130 app.js module "740e" (var i={home,esg,about,indices,dataService,...}).

## 0. getHistoryIndex end-to-end (independent recheck this round)

```mermaid
graph LR
  A["s0188 Vue getHistoryIndex(indexCode,startDate,endDate)"] --> B["a[d] = module 3191.d"]
  B --> C["GET literal /perf/indexCsiDsPe + baseURL /csindex-home"]
  K["740e indices.getHistoryIndex via K wrapper"] --> C
  C --> D["full GET csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate="]
  D --> E["e.data[] tradeDate+peg draws PEG line, no close"]
```

chain text: s0188 business call (preloadLineData first/last dates) -> Object(a["d"]) [a=(n("d81d"),...,n("3191"))] -> 3191.d p=function(e){return i["a"].get("/perf/indexCsiDsPe",e)} [GET literal] -> axios 8298 baseURL "/csindex-home" -> full GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate= -> response e.data[]{tradeDate,peg} PEG line, no close/changePct. Parallel config-side chain: 740e indices.getHistoryIndex:"/perf/indexCsiDsPe" -> K=function(e){return i["a"].get(s["a"].indices.getHistoryIndex,e)}.
background wording note: "GET /perf/indexCsiDsPe" is the wrapper path argument; the on-wire URL carries the 8298 baseURL prefix /csindex-home; probes used the full URL and got HTTP 200 peg series.

| link | file | sha256 | offset | line | module_or_evidence |
|---|---|---|---|---|---|
| config object | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c85 | 375543 | 1 | module 740e def |
| config field | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c85 | 378205 | 1 | indices.getHistoryIndex |
| encapsulation d | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c85 | 152277 | 1 | module 3191 d export |
| encapsulation K | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c85 | 428813 | 1 | indices K wrapper |
| http wrapper | s0130_www.csindex.com.cn_app.d6c5c993.js | 2e58765a58131c85 | 388778 | 1 | module 8298 axios baseURL /csindex-home |
| business call | s0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js | e24efb5ca432e99 | 24668 | 1 | Vue method def getHistoryIndex(indexCode,startDate,endDate) |
| alias source | s0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js | e24efb5ca432e99 | 21967 | 1 | a=(n("d81d"),...,n("3191")) comma-expr last item 3191 |
| param source | s0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js | e24efb5ca432e99 | 26540 | 1 | preloadLineData first/last dates strip slash, Object(a["d"]) call at 24718 |
| response parse | s0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js | e24efb5ca432e99 | 24973 | 1 | e.data.map(e.peg) min/max + [date,e.peg] chart; fields tradeDate+peg, no close/changePct |


## 1. config object location: RESOLVED
- file s0130_www.csindex.com.cn_app.d6c5c993.js, webpack module "740e":function(e,t,n){...var i={...}}; consumers use n("740e")["a"].dataService / .indices / .home / .staticData (8 chunks + app-internal modules).
- wrappers resolved in same file: 8298:function (axios create baseURL "/csindex-home", response unwrap code 200, .get/.post) and b775:function (baseURL "/csindex-home", 5s timeout, POST JSON body, accept 200/800, 401 handler text present but no per-service auth proof).
- URL rule: axios combineURLs(baseURL, path) => https://www.csindex.com.cn/csindex-home/<path>; leading-slash or not both join under /csindex-home.
- aliases r/o/c/s = x["a"].dataService; via-alias fields: representation/valuation/mainIndex/plate/PERatio/ratioDetail.
- dataService config (20 keys incl unreferenced industryClassifyExport) and indices history map fully extracted (see inventory).

## 2. chains (field -> method -> params -> endpoint verdict)
- board GET (8298): representation/valuation/mainIndex/plate/PERatio/ratioDetail -> resolved, params t opaque unconfirmed.
- industry: industryClassify GET / industrySearchByTree POST(8298) / industryTable POST(b775) / fuzzy-industry-search GET -> all resolved under /csindex-home.
- sample: sampleTable POST(b775) / sampleSearch GET -> resolved; sampleSearchExport config+t dynamic blob POST.
- export: exportIndustryByInput/Tree (dynamic POST), exportPE GET file, exportDailyPlatePrice GET, conversionRate GET.
- account: agent/user GET resolved; unrelated to daily history.
- history (indices.*): stockIndexQuotes/bondIndexQuotes/oneQuotes/derivativeIndex GET e-opaque; getHistoryIndex GET {indexCode,startDate,endDate} CONFIRMED (app K wrapper + s0188 literal call, peg series); indexDetailExport POST blob ?language=+t dynamic; indicesRatioTable GET +indexCode concat.
- detail history (s0147): h["K"]/h["f"]({indexCode,startDate,endDate})/h["p"] -> method+params confirmed, PATH unconfirmed (h map absent).
- literals: getsecurityIndustrySearchData (200 date string), trade-date-new (200 date), fuzzy-industry-search (corrected base re-probed), esg-index-sample-information (POST params unknown, unprobed).

## 3. excluded non-APIs
- bare https://www.csindex.com.cn/csindex-home: site base path, bare 404, not an API.
- SPA-shell responses (same SHA as site_home): page fallback, excluded from manifest interface list, probe records kept.
- static page routes (/dataService/* router-links): not HTTP data APIs.
- dynamic paths: sampleSearchExport+t, exportIndustry choice, indexDetailExport ?language=+t.

## 4. history-related probing (this round, sequential, official domain, timeout 25s)
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=399997CNY02&startDate=20240101&endDate=20240110 -> http 200 sha256 d5a856db76396d40 file api_indexCsiDsPe_48d8edf873.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00012&startDate=20240101&endDate=20240110 -> http 200 sha256 8309cff714d5f872 file api_indexCsiDsPe_21eab252c3.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00016&startDate=20240101&endDate=20240110 -> http 200 sha256 a4a9e1d5b6bb2feb file api_indexCsiDsPe_726ae78221.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00300&startDate=20240101&endDate=20240110 -> http 200 sha256 194948f27f7d4775 file api_indexCsiDsPe_437839e951.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00905&startDate=20240101&endDate=20240110 -> http 200 sha256 f6a91ba37cc3434b file api_indexCsiDsPe_14e7967ab6.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00906&startDate=20240101&endDate=20240110 -> http 200 sha256 bfd7dc7ecd1d56f8 file api_indexCsiDsPe_25b95da521.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00922&startDate=20240101&endDate=20240110 -> http 200 sha256 867a1c10037d7114 file api_indexCsiDsPe_f6d79124d5.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H00942&startDate=20240101&endDate=20240110 -> http 200 sha256 9af47e92ca89f4a3 file api_indexCsiDsPe_494821a5bd.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H20184&startDate=20240101&endDate=20240110 -> http 200 sha256 898edb5438bc7c3f file api_indexCsiDsPe_7e7600a0dd.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H20539&startDate=20240101&endDate=20240110 -> http 200 sha256 7d0bccf918970cbf file api_indexCsiDsPe_128be786a6.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=H20930&startDate=20240101&endDate=20240110 -> http 200 sha256 e8b498b0275dcb2b file api_indexCsiDsPe_55ffdc9fdf.dat
- GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=N00012&startDate=20240101&endDate=20240110 -> http 200 sha256 8309cff714d5f872 file api_indexCsiDsPe_22936f6150.dat
- GET https://www.csindex.com.cn/csindex-home/indexInfo/fuzzy-industry-search -> http 200 sha256 94a966b1af920915 file api_fuzzy-industry-search_38b0782164.dat
- GET https://www.csindex.com.cn/csindex-home/perf/ifHot?indexCode=H00300 -> http 200 sha256 6b2c40b600d43e1d file api_ifHot_d156aa1b72.dat
- GET https://www.csindex.com.cn/csindex-home/perf/ifStockTeshu?indexCode=H00300 -> http 200 sha256 44ae9493c0529cef file api_ifStockTeshu_565f4cc119.dat
- indexCsiDsPe x12: response {tradeDate,peg} valuation series, no close fields -> NOT daily close; has_close stays false; H00012/N00012 return empty data[] (no peg series for these codes in window).
- fuzzy corrected-base: http 200 with code 500 (endpoint exists, params required); ifHot H00300: 200 data false (flag); ifStockTeshu H00300: 500 null-pointer; none carry daily close.
- discipline: no sample/latest/meta as daily; no third-party as official; params-unknown endpoints not probed; gated only recorded.

| file | bytes | service_keys | params_seen |
|---|---|---|---|
| s0130_www.csindex.com.cn_app.d6c5c993.js | 978869 | 13 | close,indexCode,tradeDate,value |
| s0131_www.csindex.com.cn_chunk-009ba85a.feaf6fb6.js | 19110 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0140_www.csindex.com.cn_chunk-0af17c56.756fdda6.js | 17748 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0145_www.csindex.com.cn_chunk-0ed82c0a.d7a36196.js | 18599 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0146_www.csindex.com.cn_chunk-118867c6.3bf62d4c.js | 30695 | 1 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0147_www.csindex.com.cn_chunk-11a97808.d4db8a3b.js | 160689 | 44 | close,endDate,indexCode,peg,startDate,tradeDate,value |
| s0153_www.csindex.com.cn_chunk-191c4505.4aede034.js | 22199 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0155_www.csindex.com.cn_chunk-1d940886.66dabbef.js | 28170 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0156_www.csindex.com.cn_chunk-1f61c035.40546be8.js | 46499 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0157_www.csindex.com.cn_chunk-217ad412.c0fe6a37.js | 22070 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0158_www.csindex.com.cn_chunk-25306142.f17d34ab.js | 62553 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0163_www.csindex.com.cn_chunk-2cf96d0f.3ddeef40.js | 28360 | 12 | close,endDate,indexCode,startDate,tradeDate,value |
| s0173_www.csindex.com.cn_chunk-2e624236.47abe063.js | 58637 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0179_www.csindex.com.cn_chunk-3b1302f5.4972db90.js | 50735 | 20 | close,endDate,indexCode,peg,startDate,tradeDate,value |
| s0186_www.csindex.com.cn_chunk-40fb988b.2c3747d3.js | 18991 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0187_www.csindex.com.cn_chunk-41b09d74.aee02841.js | 23058 | 1 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0190_www.csindex.com.cn_chunk-485d5bc2.a8a2849f.js | 18852 | 6 | close,endDate,indexCode,startDate,tradeDate,value |
| s0201_www.csindex.com.cn_chunk-57ef014f.666d6120.js | 20551 | 7 | close,indexCode,peg,tradeDate,value |
| s0202_www.csindex.com.cn_chunk-58dbc324.d557727f.js | 18107 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0206_www.csindex.com.cn_chunk-5d93c796.9fdfc552.js | 21903 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0213_www.csindex.com.cn_chunk-66b01624.3797df35.js | 25888 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0214_www.csindex.com.cn_chunk-67afbb85.9b052f04.js | 17476 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0215_www.csindex.com.cn_chunk-67ea8e55.819824f8.js | 134203 | 44 | close,endDate,indexCode,peg,startDate,tradeDate,value |
| s0227_www.csindex.com.cn_chunk-72117b86.9d1d2274.js | 15612 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0241_www.csindex.com.cn_chunk-8b045778.e0443542.js | 27867 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0251_www.csindex.com.cn_chunk-b23c3e2e.a33a420a.js | 26292 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0252_www.csindex.com.cn_chunk-b836bc8e.ccd62042.js | 21283 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0254_www.csindex.com.cn_chunk-c0aa6ad4.419e4874.js | 26467 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0262_www.csindex.com.cn_chunk-e1eb6aba.6680d121.js | 22082 | 3 | close,endDate,indexCode,startDate,tradeDate,value |
| s0264_www.csindex.com.cn_chunk-ecef739e.b0326207.js | 17145 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0266_www.csindex.com.cn_chunk-f0fbac5c.04d58c22.js | 54668 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |
| s0268_www.csindex.com.cn_chunk-f9d77c50.9158ad0c.js | 17700 | 2 | close,endDate,indexCode,startDate,tradeDate,value |
| s0269_www.csindex.com.cn_chunk-fc1d4844.cd100176.js | 33731 | 2 | close,codes,endDate,indexCode,startDate,tradeDate,value |

## 5. counts
- dataService instances: 139 (19 referenced fields)
- inventory rows: 167; history rows: 13; unresolved (final unknown): 4; probed: 3
