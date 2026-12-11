# Phase3B8_2_3_0 12候选官方历史日度数据获取可行性审计(补强)

input_head=fa7e85df14318a7f2d39c36b279cc2299402d2ec
counts: available=0 partial=0 requires_authorization=0 unavailable=12 unknown=0; official_daily_obtained=0
db_sha256=e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b (read-only, no write)
generated_at=2026-12-11T10:12:49.042680+08:00
gates: ready_for_backtest=False ready_for_formal_ranking=False benchmark_fully_reproducible=False
GET总数=330 (basic12+perf24+detail12+site4+static275+jsapi3)

## retrieval(逐项)
1) basic-info 12/12 GET 200 meta only, 无日收盘字段(keys=close/closePrice/dailyClose/tradingDay/navDate全缺); 文件probe_raw/basic_*.json.
2) perf双路径24/24 404; 404只记404不解释为数据不存在; 文件probe_raw/perf_*_a|b.json.
3) 详情页GET zh-CN/indices/index-detail/CODE 12/12 200 JS壳静态HTML无日度; 文件probe_raw/detail_*.html.
4) 16HTML全部script[src]+link[href]提取去重275个, 逐个合法GET存probe_raw/static/, 记录URL/状态/类型/字节/SHA256; 失败记失败行不假设完成.
5) JS文本正则识别API路径(重点/csindex-home/、/ws-、/api/、download/xls/csv/zip/history/historyData/day/daily/kline/perf/index-perf/weight/constituent), 记录发现来源文件:行号片段(<=200字, 已脱敏); 共发现3个官方接口.
6) 仅探测官方HTML/JS实际发现接口: 逐个GET(带JS中参数形式, 无参数原样一次), 记录状态/类型/摘要/SHA256; 404只记404; 登录/授权/付费墙只记录不绕过, 本轮未见gated; 已探测过的basic/perf不再重复GET.
7) download links: 12详情页+站点页同域提取, 详情0个, 站点0个; follow-ups见attempts.
8) service/product站点级页面: 无公开日度入口; 若需登录/购买/授权只记录不绕过, 本轮未见.
9) no third-party labeled official; 简介/编制方案不等于日度数据.
10) every request logged with url/time/method/status/type/snippet/sha in acquisition_attempts.csv (330 rows) and probe_index.json.
11) H00012与N00012分口径独立;399997CNY02与H20539分口径独立,未合并;价格/全收益/净收益/债券净价/利息再投资不混用。
12) H00012/N00012独立记录与独立结论; 399997CNY02/H20539独立记录与独立结论.

## caliber(判定规则, 统一12个)
unavailable仅用于公开渠道充分调查(basic-info+详情页+双perf+JS发现接口+站点级页面)后仍无可用日度数据且无gated服务迹象.
发现官方授权通道可覆盖历史日度则requires_authorization(附URL证据); 关键领域未查明则unknown(写清缺什么).
unknown = 部分调查完成或关键来源缺失(缺什么写清什么);requires_authorization仅在数据服务页明示许可要求时使用并以URL为证据;本轮无此证据。
不得为凑数强行定级; distribution reported as-is; unavailable count not pursued.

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

## fields(字段证据表)
| 字段 | 取值 | 证据/理由 |
|---|---|---|
| need_login | unknown×12 | 公开basic/detail/perf开放(200/404无401/403)不能外推到历史日度服务; 历史日度服务本身未查明(JS追踪3个接口无可用日收盘); 除非JS发现数据服务且行为可观测才可改判 |
| caliber_determinable | true×12 | 禁止只引indexType; 引用官方全称原文: 399997CNY02:中证白酒净收益指数; H00012:上证国债指数(净价); H00016:上证50全收益指数; H00300:沪深300全收益指数 等12个(见failures.caliber_source) |
| has_daily_close | false×12 | 逐项: 元信息无日字段+双perf 404+详情页无下载入口+JS接口无日收盘(见failures.has_daily_close_evidence) |
| pubdate_determinable | unknown×12 | publishDate是指数发布(设立)日期, 而非每日行情发布日期; 禁止用其证明日度可获取 |
| revision_info | unknown×12 | 无修订记录不等于未发生修订 |
| has_full_range/has_return_field | false×12 | 无日度故无全区间/无收益字段 |
口径已知不等于历史行情可获取
口径已知≠数据可获取
简介/编制方案≠日度数据
无修订记录≠未发生修订

## negatives(N1-N16, 沿用现有编号并新增)
N1伪造available/N2伪造第三方URL/N3伪造点数/N4层级漂移/N5伪造授权/N6删除候选/N7合并H/N8篡改门禁(真实三门禁)保留并按新字段更新预期.
N9 need_auth=true但结论unavailable(预期C7失败); N10 pubdate擅改true(预期C10漂移失败); N11删除failure文件(预期C6/C8失败, 恢复后基线通过); N12 unavailable/unknown计数不同步(预期C3失败).
N13篡改need_login(unknown->false, 预期C9/C10/C19失败, 选实际触发项); N14篡改caliber_determinable(true->false, 预期C10/C19失败); N15删除某JS归档文件(预期C15/C16/C17失败); N16把unknown改为unavailable但不同步证据(预期C3/C19失败, 选实际触发项).
每个负向真实改临时副本并实际执行判定, 记录预期/实际/退出码/越界数(必须0), 恢复后基线rc=0.

## compare
no official daily hence no day-by-day compare; source_comparison.csv 12x unavailable.

## seal
三门禁全False;DB只读SHA见上;封板目录零改动走git status;交付物无敏感凭据字样。
