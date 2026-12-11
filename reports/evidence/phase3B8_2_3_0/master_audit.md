# Phase3B8_2_3_0 12 candidates official daily feasibility audit (resolved-config tracing)

input_head=54b7f0d8e658208ab81e4495a8f22fe46995286c
counts: available=0 partial=0 requires_authorization=0 unavailable=0 unknown=12; official_daily_obtained=0
db_sha256=e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b (read-only, no write)
generated_at=2026-12-11T12:05:05.707955+08:00
gates: ready_for_backtest=False ready_for_formal_ranking=False benchmark_fully_reproducible=False
GET total=390 (basic12+perf24+detail12+site4+staticN+jsapi59; official domain only, sequential)

## retrieval
1) basic-info 12/12 GET 200 meta only, no daily close keys; files probe_raw/basic_*.json.
2) perf dual guessed paths 24/24 404 (real quotes path is /csindex-home/perf/index-perf, found later via 740e); 404 recorded only.
3) detail pages GET 12/12 200 JS shell, no daily; files probe_raw/detail_*.html.
4) 16 HTML refs dedup, each GET to probe_raw/static; app.js recovered with content this round (740e/8298/b775 resolved).
5) JS API discovery by regex + resolved config; source file:line fragment<=200 redacted; probed endpoints 59, manifest interfaces 17 (bare base + SPA shells excluded).
6) history probing (method+params confirmed only): indexCsiDsPe GET {indexCode,startDate,endDate} x12 codes; fuzzy-industry-search corrected-base bare GET x1; ifHot/ifStockTeshu family sample x2 (H00300). POST/blob/dynamic-params endpoints not probed; gated only recorded (401 text in b775 is generic handler).
7) download links: detail 0, site 0; dataService/indexDetailExport are dynamic blob POST, not forced.
8) service/product pages: no public daily entry; login/auth only recorded, none seen.
9) no third-party labeled official; intro/formula != daily data.
10) every request logged in acquisition_attempts.csv (390 rows) and probe_index.json.
11) H00012 vs N00012 independent; 399997CNY02 vs H20539 independent, unmerged; price/TR/net/bond-net not mixed.
12) dataService tracing: 8 chunks + app internals (%d instances, 19 fields) + s0147 h[K]/h[f]/h[p] + literals + indices history -> inventory CSV; chains -> call graph MD.

## caliber (rules, all 12)
unavailable ONLY for full tracing + reasonable public probing + sufficient evidence; config resolved this round but h-map path + named-endpoint params remain unconfirmed (dynamic service unclear), so no unavailable.
requires_authorization ONLY with official auth-channel evidence (URL); otherwise all unknown; no forced grading.
unknown = lack of evidence != nonexistence; history gaps above -> need_login unknown; caliber only from official full name (indexFullNameCn); publishDate must not stand for daily date; no sample/latest/meta as daily history; indexCsiDsPe peg series is valuation, not close.
distribution reported as-is; unavailable count not pursued.

## conclusions (unknown held; evidence upgraded, see unknown_reason)
- 399997CNY02: unknown | L1 index-basic-info/399997CNY02 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00012: unknown | L1 index-basic-info/H00012 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00016: unknown | L1 index-basic-info/H00016 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00300: unknown | L1 index-basic-info/H00300 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00905: unknown | L1 index-basic-info/H00905 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00906: unknown | L1 index-basic-info/H00906 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00922: unknown | L1 index-basic-info/H00922 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H00942: unknown | L1 index-basic-info/H00942 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H20184: unknown | L1 index-basic-info/H20184 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H20539: unknown | L1 index-basic-info/H20539 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- H20930: unknown | L1 index-basic-info/H20930 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence
- N00012: unknown | L1 index-basic-info/N00012 config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence

distribution: available=0, partial=0, requires_authorization=0, unavailable=0, unknown=12.
official daily obtained: 0 (raw_official/ empty).

## fields
| field | value | evidence |
|---|---|---|
| need_login | unknown x12 | history gaps remain (h-map + params); b775 401 text is generic, no per-service proof |
| caliber_determinable | true x12 | official full names only (indexFullNameCn, see failures.caliber_source) |
| has_daily_close | false x12 | all probed responses lack daily close fields (peg != close) |
| pubdate_determinable | unknown x12 | publishDate is launch date, not daily publish date |
| revision_info | unknown x12 | no revision record != no revision |
| has_full_range/has_return_field | false x12 | no daily obtained; quotes params unconfirmed |
caliber known != history obtainable
口径已知≠数据可获取
简介/编制方案≠日度数据
无修订记录≠未发生修订

## negatives (N1-N19)
N1 forged available (C3/C7/C10/C20) / N2 forged URL / N3 forged points (C3/C7/C20) / N4 tier drift / N5 forged auth (C3/C7/C20/C25) / N6 delete candidate (+C20) / N7 merge H/N (+C20/C25) / N8 gate kept.
N9 one-sided need_auth true (C9/C10/C25); N10 pubdate true (C10); N11 delete failure (C19/C25, restore passes); N12 unsynced to unavail (C3/C10/C19/C20/C25).
N13 need_login unknown->false (C9/C10/C25); N14 caliber true->false (C10); N15 delete bare-base js-api archive (C15/C17); N16 unsynced to unavail (C3/C10/C19/C20/C25).
N17 delete one discovered dataService mapping (C21/C22); N18 forge unresolved history call into unavailable evidence (C23/C25); N19 tamper temp copy of archived JS (SHA compare must fail; baseline passes after restore).
each negative mutates a temp copy and really evaluates; extra must be 0; baseline rc=0 after restore.

## compare
no official daily hence no day-by-day compare; source_comparison.csv 12x unknown; history quotes params unconfirmed.

## seal
three gates all False; DB read-only SHA above; sealed dirs untouched via git status; clean of credential words.
counts note: unchanged (unknown=12 held); hist probe rows=59; app.js Range 4x206 ETag "6b07ecfd-eefb5" Last-Modified Thu, 26 Nov 2026 08:25:33 GMT reassembled 978869 sha 2e58765a58131c8 (identical to s0130).
