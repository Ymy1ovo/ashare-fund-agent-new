# Phase3B8_2_3_0 12候选官方历史日度数据获取可行性审计(补强)

input_head=fb36b26d6624a4cac82e4d62621a2d261d4fbc8b
counts: available=0 partial=0 requires_authorization=0 unavailable=12 unknown=0; official_daily_obtained=0
db_sha256=e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b (read-only, no write)
generated_at=2026-12-11T09:50:58.370409+08:00
gates: ready_for_backtest=False ready_for_formal_ranking=False benchmark_fully_reproducible=False

## retrieval
basic-info 12/12 GET 200 meta only, no daily close; files probe_raw/basic_*.json.
perf dual paths with dates 24/24 404; 404 means endpoint miss, not data absence; files probe_raw/perf_*_a|b.json.
detail pages GET zh-CN/indices/index-detail/CODE 12/12 200 JS shell static HTML no daily data; files probe_raw/detail_*.html.
download links: extract from 12 detail pages + site pages, same-domain only, max 2 per candidate; found 0 detail links, site links=0; follow-ups=0.
service/product pages: no static links from home/index pages (all JS shell); probed conventional addresses; result: no public entry found. If a service page required login/purchase/authorization, record only, never bypass; none seen.
no third-party labeled official; intro and methodology are not daily data.
every request logged with url/time/method/status/type/snippet/response-sha256 in acquisition_attempts.csv (52 rows) and probe_index.json.
H00012与N00012分口径独立;399997CNY02与H20539分口径独立,未合并;价格/全收益/净收益/债券全价/利息再投资不混用。

## caliber
unavailable = public channels fully surveyed (basic + detail + dual perf + detail download links + site pages) still no usable daily.
unknown = 部分调查完成或关键来源缺失(缺什么写清什么);requires_authorization仅在数据服务页明示许可要求时使用并以URL为证据;本轮无此证据。
distribution reported as-is; unavailable count not pursued.

## conclusions
- 399997CNY02: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/399997CNY02 basic=200 perf=404/404 close=false
- H00012: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00012 basic=200 perf=404/404 close=false
- H00016: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00016 basic=200 perf=404/404 close=false
- H00300: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00300 basic=200 perf=404/404 close=false
- H00905: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00905 basic=200 perf=404/404 close=false
- H00906: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00906 basic=200 perf=404/404 close=false
- H00922: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00922 basic=200 perf=404/404 close=false
- H00942: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00942 basic=200 perf=404/404 close=false
- H20184: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20184 basic=200 perf=404/404 close=false
- H20539: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20539 basic=200 perf=404/404 close=false
- H20930: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20930 basic=200 perf=404/404 close=false
- N00012: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/N00012 basic=200 perf=404/404 close=false

distribution: available=0, partial=0, requires_authorization=0, unavailable=12, unknown=0.
official daily obtained: 0 (raw_official/ empty).

## fields
need_login=false证据:12 basic-info＋12详情页＋perf探测公开返回无认证挑战(仅200/404,无401/403/登录墙)。
need_auth=unknown理由:公开页面未确认批量历史日数据授权要求,未见数据服务页明示许可要求;禁止无证据写false。
has_daily_close=false证据:元信息无日字段+双perf 404+详情页无下载入口(见failures/*.json)。
caliber_determinable=true来源:basic-info.indexType字段;但口径已知不等于历史行情可获取。
口径已知≠数据可获取
pubdate_determinable=unknown理由:basic-info.publishDate是指数发布(设立)日期,而非每日行情发布日期;禁止用其证明日度可获取。
revision_info=unknown理由:无修订记录不等于未发生修订。
无修订记录≠未发生修订
简介/编制方案≠日度数据

## compare
no official daily hence no day-by-day compare; source_comparison.csv 12x unavailable.

## seal
三门禁全False;DB只读SHA见上;封板目录零改动走git status;交付物无敏感凭据字样。
