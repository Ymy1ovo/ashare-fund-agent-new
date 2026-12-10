# Phase 3B-8.2.0 : 12 total-return candidate official mapping evidence

Input HEAD: 19d74a20818f9c2737d256f2e7a8ec2a88f72c78
Generated at: 2026-12-10T14:30:32
Conclusion: A=0, B=11, C=1, D=0, E=0; formal admission stays 0 of 12, three gates stay closed.

## 1. Summary table

| TR code | Price index | Official TR name | Official price name | Basis | Status | Status basis |
| --- | --- | --- | --- | --- | --- | --- |
| 399997CNY02 | 399997 | Baijiu_Net_Return | Baijiu_Price | net_total_return | **C** | price_factsheet_plus_basic_json |
| H00012 | 000012 | Treasury_Net_Price_TR | Treasury_Price | bond_clean_price | **B** | bilateral_factsheet |
| H00016 | 000016 | SSE50_TR | SSE50_Price | gross_total_return | **B** | bilateral_factsheet |
| H00300 | 000300 | HS300_TR | HS300_Price | gross_total_return | **B** | bilateral_factsheet_plus_methodology |
| H00905 | 000905 | Smallcap500_TR | Smallcap500_Price | gross_total_return | **B** | bilateral_factsheet |
| H00906 | 000906 | CSI800_TR | CSI800_Price | gross_total_return | **B** | bilateral_factsheet |
| H00922 | 000922 | Dividend_TR | Dividend_Price | gross_total_return | **B** | bilateral_factsheet |
| H00942 | 000942 | Inland_Consumption_TR | Inland_Consumption_Price | gross_total_return | **B** | bilateral_factsheet |
| H20184 | H30184 | Semiconductor_TR | Semiconductor_Price | gross_total_return | **B** | bilateral_factsheet |
| H20539 | 399997 | Baijiu_TR | Baijiu_Price | gross_total_return | **B** | bilateral_factsheet |
| H20930 | 930930 | HK_Connect_Composite_TR | HK_Connect_Composite_Price | gross_total_return | **B** | bilateral_factsheet |
| N00012 | 000012 | Treasury_Interest_Reinvest_TR | Treasury_Price | bond_interest_reinvestment | **B** | bilateral_factsheet |

## 2. Decision criteria (this round)

- A official_mapping_confirmed: one official document writes price name plus code and TR name plus code together and states the derivation relation verbatim. None of the 12 meets it, so A=0.
- B official_identity_only: TR-side official factsheet gives name plus code plus type, and price-side official factsheet derivative list shows the same TR code. All 11 meet it. Page anchor: TR code on TR sheet p1/p2 and on price sheet p2. B must not be promoted to A.
- C technical_inference_only: identity only from basic-info JSON or generic rule inference, TR-side factsheet PDF missing. 399997CNY02 is C: price factsheet net-return code column lists it but CNY02 has no standalone factsheet PDF, only basic-info JSON.
- D rejected and E pending_evidence: none this round, D=0, E=0.

## 3. Evidence cards (12)

### Card 1: 399997CNY02 -> 399997 (status C)

- Official TR name: Baijiu_Net_Return; official price name: Baijiu_Price; basis: net_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=4349, coverage=verified, continuity=verified_against_proxy_calendar.
- TR-side files: none (no standalone TR factsheet PDF).
- Price-side files: 399997factsheet.pdf.
- Can support: Price factsheet lists net-return code column 399997CNY02, basic JSON confirms identity.
- Cannot support: No TR-side factsheet PDF, cannot reach B.

### Card 2: H00012 -> 000012 (status B)

- Official TR name: Treasury_Net_Price_TR; official price name: Treasury_Price; basis: bond_clean_price.
- Original registration: mapping_verified=0, base_date_match=0, rows=3376, coverage=unknown, continuity=unknown.
- TR-side files: H00012factsheet.pdf.
- Price-side files: 000012factsheet.pdf.
- Can support: TR factsheet gives name plus code plus type, price factsheet derivative list shows H00012.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 3: H00016 -> 000016 (status B)

- Official TR name: SSE50_TR; official price name: SSE50_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5563, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00016factsheet.pdf.
- Price-side files: 000016factsheet.pdf.
- Can support: TR factsheet gives name plus code plus type, price derivative list shows H00016, base date and point match.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 4: H00300 -> 000300 (status B)

- Official TR name: HS300_TR; official price name: HS300_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5321, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00300factsheet.pdf.
- Price-side files: 000300factsheet.pdf, 000300_Index_Methodology_cn.pdf.
- Can support: TR factsheet confirms name and code, price derivative list shows H00300, methodology has auxiliary derivation sentence.
- Cannot support: Auxiliary sentence does not write the H code.

### Card 5: H00905 -> 000905 (status B)

- Official TR name: Smallcap500_TR; official price name: Smallcap500_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5321, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00905factsheet.pdf.
- Price-side files: 000905factsheet.pdf.
- Can support: TR factsheet confirms Smallcap500 TR H00905, price derivative list shows same code.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 6: H00906 -> 000906 (status B)

- Official TR name: CSI800_TR; official price name: CSI800_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5321, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00906factsheet.pdf.
- Price-side files: 000906factsheet.pdf.
- Can support: TR factsheet gives name plus code plus type, price derivative list shows H00906.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 7: H00922 -> 000922 (status B)

- Official TR name: Dividend_TR; official price name: Dividend_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5321, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00922factsheet.pdf.
- Price-side files: 000922factsheet.pdf.
- Can support: TR factsheet gives name plus code plus type, price derivative list shows H00922, base date and point match.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 8: H00942 -> 000942 (status B)

- Official TR name: Inland_Consumption_TR; official price name: Inland_Consumption_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5321, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H00942factsheet.pdf.
- Price-side files: 000942factsheet.pdf.
- Can support: TR factsheet gives name plus code plus type, price derivative list shows H00942, base date and point match.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

### Card 9: H20184 -> H30184 (status B)

- Official TR name: Semiconductor_TR; official price name: Semiconductor_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=5320, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H20184factsheet.pdf.
- Price-side files: H30184factsheet.pdf.
- Can support: TR factsheet gives name plus code, price H30184 derivative list shows H20184, 87 samples cross-check.
- Cannot support: No standalone TR compilation plan.

### Card 10: H20539 -> 399997 (status B)

- Official TR name: Baijiu_TR; official price name: Baijiu_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=4350, coverage=verified, continuity=has_unresolved_suspicion.
- TR-side files: H20539factsheet.pdf.
- Price-side files: 399997factsheet.pdf.
- Can support: TR factsheet gives name plus code, price 399997 derivative list shows H20539.
- Cannot support: No standalone TR compilation plan.

### Card 11: H20930 -> 930930 (status B)

- Official TR name: HK_Connect_Composite_TR; official price name: HK_Connect_Composite_Price; basis: gross_total_return.
- Original registration: mapping_verified=1, base_date_match=1, rows=3003, coverage=verified, continuity=unknown.
- TR-side files: H20930factsheet.pdf.
- Price-side files: 930930factsheet.pdf.
- Can support: TR factsheet gives name plus code, price 930930 derivative list shows H20930, 663 samples cross-check.
- Cannot support: No standalone TR compilation plan.

### Card 12: N00012 -> 000012 (status B)

- Official TR name: Treasury_Interest_Reinvest_TR; official price name: Treasury_Price; basis: bond_interest_reinvestment.
- Original registration: mapping_verified=0, base_date_match=0, rows=3376, coverage=unknown, continuity=unknown.
- TR-side files: N00012factsheet.pdf.
- Price-side files: 000012factsheet.pdf.
- Can support: TR factsheet confirms interest-reinvestment name and code, price derivative list shows N00012.
- Cannot support: Compilation plan verbatim mapping sentence not obtained.

## 4. Official file list

| File | Bytes | SHA256 | Publisher | URL |
| --- | --- | --- | --- | --- |
| 000012factsheet.pdf | 422037 | bb5418d98b8f6e9219cf51417b6890e3ca64a222b96db16d106de62ee1d1edda | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000012factsheet.pdf |
| 000016factsheet.pdf | 448733 | c7196daa6a4a06ef706da7c0ca746bc7c52e9962c9b094129450bd63f2d4b051 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000016factsheet.pdf |
| 000300_Index_Methodology_cn.pdf | 1184619 | de6491e03e5d57ecf1aca104b1412543643a59e387a5343c9bd21ecbbdeba5b6 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000300_Index_Methodology_cn.pdf |
| 000300factsheet.pdf | 454679 | 18bd56ec3c61893409fb8e0d59bf5c5282e649b51244e6a0e59a00a3b9608e9e | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000300factsheet.pdf |
| 000905factsheet.pdf | 444063 | 9bf183dbc24c921be6c42a15bcdeec09bb689f43e458bb825da91d426b9e527f | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000905factsheet.pdf |
| 000906factsheet.pdf | 449671 | 0ae1b1a7d76bc0a04d679c64cf70a5866bb6c301bee5dc234ad1aab3b12c7426 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000906factsheet.pdf |
| 000922factsheet.pdf | 451835 | abb223a49be629a309a82efe0c3f0bfa783ac9cbaa77e5edf44cb2c89f3f7116 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000922factsheet.pdf |
| 000942factsheet.pdf | 441019 | 97a2c87da1557e9bb2b6734352e2016e69e1d1540f5a23694302704cadcea8ce | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000942factsheet.pdf |
| 399997factsheet.pdf | 432869 | 3329d2ffc35b755971e1c78faeefdc91ee01bac3ba55ab512e237f1f4c258aa2 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/399997factsheet.pdf |
| 930930factsheet.pdf | 446165 | 6ab8d1c52b20a8b30e2a3d1d8568e08696c9639ef6fc3ae4ae7c657fbbdab158 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/930930factsheet.pdf |
| H00012factsheet.pdf | 274466 | a91974080a21fc1ae2738898d404f4b2396eeee70a0555c948bb60dfdd251129 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00012factsheet.pdf |
| H00016factsheet.pdf | 299822 | d09b8a2d763aef4c77b7e38f4e702abbe5569335b901de07a43ac87c2b6b8851 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00016factsheet.pdf |
| H00300factsheet.pdf | 306781 | 62fd146d60bb56b1915e56b70ed68c10b22a623b11a591fae2f50771210d62aa | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00300factsheet.pdf |
| H00905factsheet.pdf | 311629 | 8b70d51ff9ed44d878c20928cb26d495211af40f3a1603650217163a4c1d01dd | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00905factsheet.pdf |
| H00906factsheet.pdf | 303733 | a21613ad967ec365a17e56696ae09a75b47a5d59b950fffb3b60b507b0b2ffc5 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00906factsheet.pdf |
| H00922factsheet.pdf | 311649 | 9870daeae4d00e95d8c555eba258f8d9a699523a7cd7f2c151a2dd3cb5146fbb | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00922factsheet.pdf |
| H00942factsheet.pdf | 296903 | a6f739d4e8fd0e8a9fa9d8178049e34d99cb55bc9c63d1ebae55bc550cee3c8a | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H00942factsheet.pdf |
| H20184factsheet.pdf | 292442 | 2b867bb86dfbaf44562c317982c846de9601c3b96e3b4c3c087d29e06197b6f9 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H20184factsheet.pdf |
| H20539factsheet.pdf | 293432 | 78eea87dee04b6aacb22312c29bf932fa5db408e86e971277b8c3c57df172a58 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H20539factsheet.pdf |
| H20930factsheet.pdf | 304237 | 130b209eed0455a254b99392c51ecd73a509990543161fc5b21cdeb5e0a5fe16 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H20930factsheet.pdf |
| H30184factsheet.pdf | 434363 | 7c1d4cf1a23d713ca6aa949068162403a8ef509fe75e3fadc516310310057432 | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/H30184factsheet.pdf |
| N00012factsheet.pdf | 275909 | 45249c51418fdc66f192be69ace68ee6b8335beb881870fe3859ad99426f408c | ZHONGZHENG_Index_Co_Ltd | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/N00012factsheet.pdf |

## 5. Retrieval process and unobtained items

- Detail pages are JS-rendered with empty body text, so evidence is anchored on official PDF factsheets, not on page text.
- TR standalone compilation plans not obtained: H20184, H20539, H20930 have no standalone TR plan; 000300 methodology p6 derivation sentence is at index-name level without the H code, supporting only.
- H00905 third-party bond naming pollution was found during retrieval and has been excluded; the mapping uses only the CSI Smallcap 500 TR index H00905 identity.
- Basic-info JSON files are reused from reports/evidence/phase3B6_2_3_1_0, re-fetched 2026-12-10 with all 22 SHA values identical; files are referenced, not copied. See basic_json_files in the manifest.
- Every file above records real-time bytes and SHA256 computed at generation time; no hash is hardcoded.

## 6. Protection boundary

- No change to app, tests, data, or database gates; the database was only read for SHA verification.
- DB path: data/fund_agent.db; expected SHA e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b; actual SHA e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b; match=True.
- No backtest was run and no formal ranking was issued; formal admission stays 0 of 12.
