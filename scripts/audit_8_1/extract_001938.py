"""3B-8.1.1：从已归档 PDF 逐页提取 001938 基准条款原文（只读）。"""
import json
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_4_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
OUT.mkdir(parents=True, exist_ok=True)

TARGETS = [
    ('001938_contract_20261130.pdf', 'current_contract', [50, 51, 52, 53]),
    ('001938_prospectus_20261130.pdf', 'current_prospectus', [53, 54, 55]),
    ('001938_annual_report_2025.pdf', 'annual_report', [7, 8, 9]),
    ('001938_interim_report_2026.pdf', 'interim_report', [6, 7, 8]),
    ('001938_contract_20261030.pdf', 'contract_revision',
     [50, 51, 52, 53]),
]

KEY = '业绩比较基准'
rec = {}
for fn, kind, pages in TARGETS:
    p = RAW / fn
    hits = []
    total = 0
    with pdfplumber.open(str(p)) as pdf:
        total = len(pdf.pages)
        for pno in pages:
            if pno > total:
                continue
            txt = pdf.pages[pno - 1].extract_text() or ''
            if KEY in txt:
                idx = txt.find(KEY)
                seg = txt[max(0, idx - 60): idx + 320]
                hits.append({'pdf_page': pno, 'segment': seg})
    rec[fn] = {'doc_kind': kind, 'total_pages': total, 'hits': hits}
    print('%-38s 共%3d页 | 命中页: %s'
          % (fn, total, [h['pdf_page'] for h in hits]))

(OUT / '_page_extraction.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('\n已写出 _page_extraction.json')
