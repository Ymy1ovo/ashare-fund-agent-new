# -*- coding: utf-8 -*-
'''Phase 3B-8.2.1 manifest builder: 12 candidates plus new methodology retrieval.

Style follows gen_3820: runtime SHA plus manifest write.
Database is read-only. Never touches app, tests, data.
'''
import datetime
import hashlib
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_1'
RAW_NEW = OUT / 'raw_official_new'
MANIFEST_NAME = 'phase3B8_2_1_evidence_manifest.json'
REF3820_MANIFEST = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_evidence_manifest.json'
REF3820_REPORT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_tr_mapping_evidence.md'
DB_PATH = ROOT / 'data' / 'fund_agent.db'
DB_SHA_EXPECTED = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
STATIC_BASE = 'https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/'
PUBLISHER = 'ZHONGZHENG_Index_Co_Ltd'
RETRIEVAL_DATE = '2026-12-10'

def sha256_file(p, chunk=1048576):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

def git_head():
    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8', timeout=30)
        head = (r.stdout or '').strip()
        if len(head) == 40:
            return head
        return 'UNKNOWN'
    except Exception:
        return 'UNKNOWN'

CANDS = [
    ('399997CNY02', '399997', 'Baijiu_Net_Return', 'Baijiu_Price', 'net_total_return', 1, 1, 4349, 'verified', 'verified_against_proxy_calendar'),
    ('H00012', '000012', 'Treasury_Net_Price_TR', 'Treasury_Price', 'bond_clean_price', 0, 0, 3376, 'unknown', 'unknown'),
    ('H00016', '000016', 'SSE50_TR', 'SSE50_Price', 'gross_total_return', 1, 1, 5563, 'verified', 'has_unresolved_suspicion'),
    ('H00300', '000300', 'HS300_TR', 'HS300_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00905', '000905', 'Smallcap500_TR', 'Smallcap500_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00906', '000906', 'CSI800_TR', 'CSI800_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00922', '000922', 'Dividend_TR', 'Dividend_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00942', '000942', 'Inland_Consumption_TR', 'Inland_Consumption_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H20184', 'H30184', 'Semiconductor_TR', 'Semiconductor_Price', 'gross_total_return', 1, 1, 5320, 'verified', 'has_unresolved_suspicion'),
    ('H20539', '399997', 'Baijiu_TR', 'Baijiu_Price', 'gross_total_return', 1, 1, 4350, 'verified', 'has_unresolved_suspicion'),
    ('H20930', '930930', 'HK_Connect_Composite_TR', 'HK_Connect_Composite_Price', 'gross_total_return', 1, 1, 3003, 'verified', 'unknown'),
    ('N00012', '000012', 'Treasury_Interest_Reinvest_TR', 'Treasury_Price', 'bond_interest_reinvestment', 0, 0, 3376, 'unknown', 'unknown'),
]

ASSESS = {
    '399997CNY02': ('C', 'price_factsheet_plus_basic_json', 'CNY02无独立factsheet PDF,维持C'),
    'H00012': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A'),
    'H00016': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A'),
    'H00300': ('B', 'bilateral_factsheet_plus_methodology', '辅指数句仅名称层面无H代码,不升A'),
    'H00905': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A,第三方债券命名污染已排除'),
    'H00906': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A'),
    'H00922': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A'),
    'H00942': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A'),
    'H20184': ('B', 'bilateral_factsheet', 'TR无独立编制方案,不升A'),
    'H20539': ('B', 'bilateral_factsheet', 'TR无独立方案且价格方案无TR字样,不升A'),
    'H20930': ('B', 'bilateral_factsheet', 'TR无独立方案且价格方案未取得,不升A'),
    'N00012': ('B', 'bilateral_factsheet', '双边互印但无逐字映射句,不升A,不得与H00012合并'),
}

TR_DOCS = {
    '399997CNY02': ([], ['399997factsheet.pdf']),
    'H00012': (['H00012factsheet.pdf'], ['000012factsheet.pdf']),
    'H00016': (['H00016factsheet.pdf'], ['000016factsheet.pdf']),
    'H00300': (['H00300factsheet.pdf'], ['000300factsheet.pdf', '000300_Index_Methodology_cn.pdf']),
    'H00905': (['H00905factsheet.pdf'], ['000905factsheet.pdf']),
    'H00906': (['H00906factsheet.pdf'], ['000906factsheet.pdf']),
    'H00922': (['H00922factsheet.pdf'], ['000922factsheet.pdf']),
    'H00942': (['H00942factsheet.pdf'], ['000942factsheet.pdf']),
    'H20184': (['H20184factsheet.pdf'], ['H30184factsheet.pdf']),
    'H20539': (['H20539factsheet.pdf'], ['399997factsheet.pdf']),
    'H20930': (['H20930factsheet.pdf'], ['930930factsheet.pdf']),
    'N00012': (['N00012factsheet.pdf'], ['000012factsheet.pdf']),
}

NEW_FILE_MAP = {
    '399997CNY02': '20231208175434-399997_Index_Methodology_cn.pdf',
    'H00012': '',
    'H00016': '000016_Index_Methodology_cn.pdf',
    'H00300': '',
    'H00905': '000905_Index_Methodology_cn.pdf',
    'H00906': '',
    'H00922': '000922_Index_Methodology_cn.pdf',
    'H00942': '000942_Index_Methodology_cn.pdf',
    'H20184': 'H30184_Index_Methodology_cn.pdf',
    'H20539': '20231208175434-399997_Index_Methodology_cn.pdf',
    'H20930': '',
    'N00012': '',
}

NEW_QUOTE = {
    '399997CNY02': '价格家族编制方案逐字抽取:仅含399997代码1次,H20539与CNY02代码0次,全收益净收益辅指数及TR字样0次;CNY02仍无独立factsheet,维持C',
    'H00012': '000012编制方案未取得,登记为official_source_not_found;双边factsheet互印存在,但无同一文档逐字句,不升A',
    'H00016': '家族编制方案逐字抽取:仅含000016价格代码1次,H00016代码0次,全收益净收益辅指数0次,无逐字映射句,不升A',
    'H00300': '000300编制方案p6辅指数句抽取确认无H00300与N00300代码,仅名称层面;H00300独立方案未取得,登记为official_source_not_found,不升A',
    'H00905': '家族编制方案逐字抽取:仅含000905价格代码1次,H00905代码0次,全收益净收益辅指数0次;官方H00905事实单证伪D质疑,第三方债券命名污染已排除,不升A',
    'H00906': '000906家族编制方案本轮未检索;双边factsheet互印存在,但无同一文档逐字句,不升A',
    'H00922': '家族编制方案逐字抽取:仅含000922价格代码1次,H00922代码0次,全收益净收益辅指数0次,无逐字映射句,不升A',
    'H00942': '家族编制方案逐字抽取:仅含000942价格代码1次,H00942代码0次,全收益净收益辅指数0次,无逐字映射句,不升A',
    'H20184': 'H30184家族编制方案逐字抽取:仅含H30184价格代码1次,H20184代码0次,全收益净收益辅指数0次;H20184独立方案未取得,不升A',
    'H20539': '价格家族编制方案逐字抽取:仅含399997代码1次,H20539代码0次,TR字样0次;H20539独立方案未取得,不升A',
    'H20930': '930930编制方案未取得,标准名与592_930930及日期前缀变体均登记为official_source_not_found;双边factsheet互印维持B,不升A',
    'N00012': '000012编制方案未取得,登记为official_source_not_found;双边factsheet互印存在,口径为利息再投资,与H00012分离,不升A',
}

NEWCAN = {
    '399997CNY02': '价格端factsheet净收益代码列列示399997CNY02,basic JSON确认身份;价格家族方案佐证价格口径',
    'H00012': 'TR端factsheet给出名称代码类型,价格端衍生清单列示H00012',
    'H00016': 'TR端给出名称代码类型,价格端衍生清单列示H00016,基日基点相符;家族方案佐证价格口径',
    'H00300': 'TR端确认名称代码,价格端衍生清单列示H00300;000300方案辅指数句名称层面佐证',
    'H00905': 'TR端确认中证500全收益H00905,价格端衍生清单列示同代码;第三方债券命名污染已排除',
    'H00906': 'TR端给出名称代码类型,价格端衍生清单列示H00906',
    'H00922': 'TR端给出名称代码类型,价格端衍生清单列示H00922,基日基点相符;家族方案佐证价格口径',
    'H00942': 'TR端给出名称代码类型,价格端衍生清单列示H00942,基日基点相符;家族方案佐证价格口径',
    'H20184': 'TR端给出名称代码,价格H30184衍生清单列示H20184,87样本交叉核对;H30184家族方案佐证价格口径',
    'H20539': 'TR端给出名称代码,价格399997衍生清单列示H20539;价格家族方案佐证价格口径',
    'H20930': 'TR端给出名称代码,价格930930衍生清单列示H20930,663样本交叉核对',
    'N00012': 'TR端确认利息再投资名称代码,价格端衍生清单列示N00012',
}

NEWCANNOT = {
    '399997CNY02': '无TR端factsheet PDF,价格方案无TR字样,到不了B,维持C',
    'H00012': '无同一文档同时写出双方代码并陈述派生关系的逐字句,000012方案未取得,不升A',
    'H00016': '无同一文档逐字句,家族方案抽取H代码0次,不升A',
    'H00300': '辅指数句无H代码,H00300独立方案未取得,不升A',
    'H00905': '无同一文档逐字句,家族方案抽取H代码0次,不升A',
    'H00906': '无同一文档逐字句,不升A',
    'H00922': '无同一文档逐字句,家族方案抽取H代码0次,不升A',
    'H00942': '无同一文档逐字句,家族方案抽取H代码0次,不升A',
    'H20184': 'H20184无独立编制方案,家族方案抽取H代码0次,不升A',
    'H20539': 'H20539无独立方案且价格方案无TR字样,不升A;未解决备注:第三方转载称价格为H30539与登记399997不一致,第三方不计证据,映射不变',
    'H20930': 'H20930无独立方案且价格方案未取得,不升A',
    'N00012': '无同一文档逐字句,不升A;不得与H00012合并',
}

NOT_FOUND_SPECS = [
    ('H20184_Index_Methodology_cn.pdf', ['H20184_Index_Methodology_cn.pdf']),
    ('H20539_Index_Methodology_cn.pdf', ['H20539_Index_Methodology_cn.pdf']),
    ('H20930_Index_Methodology_cn.pdf', ['H20930_Index_Methodology_cn.pdf']),
    ('H00300_Index_Methodology_cn.pdf', ['H00300_Index_Methodology_cn.pdf']),
  
    ('930930_Index_Methodology_cn.pdf', ['930930_Index_Methodology_cn.pdf', '592_930930_Index_Methodology_cn.pdf', '20231208175434-930930_Index_Methodology_cn.pdf']),
    ('000012_Index_Methodology_cn.pdf', ['000012_Index_Methodology_cn.pdf']),
]

def main():
    now = datetime.datetime.now().isoformat(timespec='seconds')
    head = git_head()
    files_new = []
    new_index = {}
    for p in sorted(RAW_NEW.glob('*.pdf')):
        e = {'file': p.name, 'path': 'reports/evidence/phase3B8_2_1/raw_official_new/' + p.name, 'bytes': p.stat().st_size, 'sha256': sha256_file(p), 'publisher': PUBLISHER, 'url': STATIC_BASE + p.name}
        files_new.append(e)
        new_index[p.name] = e
    sealed_manifest_sha = sha256_file(REF3820_MANIFEST)
    sealed_manifest_bytes = REF3820_MANIFEST.stat().st_size
    sealed_report_sha = sha256_file(REF3820_REPORT)
    sealed_report_bytes = REF3820_REPORT.stat().st_size
    if DB_PATH.exists():
        db_actual = sha256_file(DB_PATH)
    else:
        db_actual = 'FILE_NOT_FOUND'
    records = []
    for (tr, price, tname, pname, ret, mr, bm, rows, cov, cont) in CANDS:
        st, basis, why = ASSESS[tr]
        tr_docs, pr_docs = TR_DOCS[tr]
        fn = NEW_FILE_MAP.get(tr, '')
        if fn == '':
            files_found = []
            fsha = ''
        else:
            files_found = [fn]
            e = new_index.get(fn)
            if e is None:
                fsha = 'FILE_NOT_FOUND'
            else:
                fsha = e['sha256']
        records.append({'tr_code': tr, 'price_index_code': price, 'return_basis': ret, 'official_tr_name': tname, 'official_price_name': pname, 'original_registration': {'mapping_verified': mr, 'base_date_match': bm, 'row_count': rows, 'coverage_status': cov, 'continuity_status': cont}, 'assessment': {'status': st, 'status_basis': basis, 'why_not_higher': why}, 'official_evidence': {'tr_factsheets': tr_docs, 'price_docs': pr_docs}, 'new_retrieval': {'keywords': [tr, price, 'Index Methodology'], 'sites': ['oss-ch.csindex.com.cn'], 'dates': [RETRIEVAL_DATE], 'files_found': files_found, 'sha256': fsha, 'quote_or_extraction_result': NEW_QUOTE[tr], 'can_support': NEWCAN[tr], 'cannot_support': NEWCANNOT[tr]}, 'final_status': st})
    counts = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'E': 0}
    for r in records:
        counts[r['assessment']['status']] += 1
    not_found = []
    for (fname, variants) in NOT_FOUND_SPECS:
        not_found.append({'file': fname, 'attempted_urls': [STATIC_BASE + v for v in variants], 'tried_dates': [RETRIEVAL_DATE], 'status': 'official_source_not_found_404'})
    manifest = {'phase': '3B-8.2.1', 'generated_at': now, 'input_head': head, 'candidates_total': 12, 'counts': counts, 'records': records, 'files_new': files_new, 'files_new_count': len(files_new), 'official_source_not_found': not_found, 'sealed_3820': {'manifest_path': 'reports/evidence/phase3B8_2_0/phase3B8_2_0_evidence_manifest.json', 'manifest_sha256': sealed_manifest_sha, 'manifest_bytes': sealed_manifest_bytes, 'report_path': 'reports/evidence/phase3B8_2_0/phase3B8_2_0_tr_mapping_evidence.md', 'report_sha256': sealed_report_sha, 'report_bytes': sealed_report_bytes}, 'protection': {'gates_all_false': True, 'no_db_write': True, 'no_backtest': True, 'no_formal_ranking': True, 'db_path': 'data/fund_agent.db', 'db_sha_expected': DB_SHA_EXPECTED, 'db_sha_actual': db_actual, 'db_sha_match': (db_actual == DB_SHA_EXPECTED), 'db_access': 'read_only_verify'}}
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / MANIFEST_NAME, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('files_new_count=%d counts=%s db_match=%s' % (len(files_new), json.dumps(counts, sort_keys=True), str(db_actual == DB_SHA_EXPECTED)))

if __name__ == '__main__':
    main()
