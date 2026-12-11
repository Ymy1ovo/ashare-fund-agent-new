# Phase3B8_2_3_0 12候选官方历史日度数据获取可行性审计

input_head=058c4dce5469540ccf95722dee0c94f63b143b6e
counts: available=0 partial=0 requires_authorization=0 unavailable=12 unknown=0; official_daily_obtained=0
db_sha256=e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b (read-only, no write)
generated_at=2026-12-11T09:34:08.631763+08:00

## 一、检索过程
meta 12/12 200 json仅元信息无日收盘; perf双路径各带日期试探24/24 404无日收盘; detail与数据服务页404无公开下载; 未绕过控制, 未把简介当日子, 未把第三方包装成官方。
每次记录request_time/url/method/http_status/content_type/snippet/登录授权/有无日收盘, 见acquisition_attempts.csv共36行与failures/*.json。
H00012/N00012独立, 399997CNY02/H20539独立, 未合并; 价格/全收益/净收益/债券全价/利息再投资不混用。

## 二、12候选逐项结论
- 399997CNY02: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/399997CNY02 basic=200 perf=404/404 close=false sha=900d51e82762 bytes=812
- H00012: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00012 basic=200 perf=404/404 close=false sha=7db12d476e57 bytes=824
- H00016: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00016 basic=200 perf=404/404 close=false sha=e2052cd2fab6 bytes=793
- H00300: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00300 basic=200 perf=404/404 close=false sha=4a2c782da6c6 bytes=779
- H00905: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00905 basic=200 perf=404/404 close=false sha=b1ac3733e668 bytes=812
- H00906: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00906 basic=200 perf=404/404 close=false sha=9d61703e8d54 bytes=797
- H00922: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00922 basic=200 perf=404/404 close=false sha=9698705a87b4 bytes=804
- H00942: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00942 basic=200 perf=404/404 close=false sha=7498475b3919 bytes=837
- H20184: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20184 basic=200 perf=404/404 close=false sha=dc3f32265597 bytes=891
- H20539: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20539 basic=200 perf=404/404 close=false sha=18907a63f4b6 bytes=810
- H20930: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H20930 basic=200 perf=404/404 close=false sha=faffba0d41b7 bytes=836
- N00012: official_data_unavailable | L1 https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/N00012 basic=200 perf=404/404 close=false sha=12625ae7ce88 bytes=850

结论分布: available=0, partial=0, requires_authorization=0, unavailable=12, unknown=0。
官方数据实际取得数量: 0 (raw_official/空)。

## 三、与L3对比说明
未取得官方日度, 故未逐日比较; source_comparison.csv 12行均为unavailable及原因。
价格与TR禁止直接比较; H00012与N00012分口径独立, 399997CNY02与H20539分口径独立, 未合并。
Q/A评级不改变: 本轮只做可行性审计。

## 四、保护与封板
三门禁全false; DB只读SHA见上; 封板目录零改动走git status。交付物不含敏感凭据字样。
