"""PDF 定位与临时副本篡改工具（供 verify.py 的负向测试使用）。
原件只读：所有篡改都发生在临时目录的副本上。
"""
import hashlib
import shutil
import tempfile
from pathlib import Path

import pdfplumber
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject


def pdf_text(path, pno):
    try:
        with pdfplumber.open(str(path)) as pdf:
            if pno > len(pdf.pages):
                return ''
            return pdf.pages[pno - 1].extract_text() or ''
    except Exception:
        return ''


def norm(t):
    return t.replace(' ', '').replace('\u3000', '').replace('\n', '')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _cid(ch):
    """该字体 CIDs 与 Unicode 为线性偏移 ord-29。"""
    return ord(ch) - 29


def _tj(ch):
    return b'<' + ('%04X' % _cid(ch)).encode() + b'>'


def _find_and_patch(data, find, repl):
    """在内容流中定位 find 并替换为 repl，返回 (新数据, 命中数)。

    兼容两种常见写法：
      A) 每字符独立 <CID>Tj，字符间夹 TD 间距（合同类 PDF）
      B) 普通字面串 (*90%+) Tj（年报类 PDF，数字用 WinAnsi）
    """
    import re as _re

    # --- 形式 B：字面串
    lit = find.encode('latin-1', errors='ignore')
    if lit and lit in data:
        # 同一页可能多次出现，全部替换才能保证抽取结果一致
        cnt = data.count(lit)
        return data.replace(lit, repl.encode('latin-1')), cnt

    # --- 形式 A：逐字符 Tj
    def code(ch):
        return b'<' + ('%04X' % (ord(ch) - 29)).encode() + b'>'

    parts = [code(c) + b'Tj' for c in find]
    pat = parts[0]
    for nxt in parts[1:]:
        pat += b'[^<]*TD' + nxt

    m = _re.search(pat, data)
    if not m:
        return data, 0

    whole = m.group(0)
    out = whole
    for cf, ct in zip(find, repl):
        if cf == ct:
            continue
        out = out.replace(code(cf), code(ct), 1)
    if out == whole:
        return data, 0
    return data[:m.start()] + out + data[m.end():], 1


def tamper_page_text(src, dst, pno, find, repl):
    """把副本第 pno 页的 find 文本替换为 repl。

    原件只读；返回 (命中数, 修改前SHA, 修改后SHA)。
    """
    src, dst = Path(src), Path(dst)
    shutil.copy2(src, dst)
    before = sha256(dst)

    r = PdfReader(str(dst))
    w = PdfWriter(clone_from=r)
    pg = w.pages[pno - 1]
    data = pg.get_contents().get_data()

    new_data, n = _find_and_patch(data, find, repl)
    if n == 0 or new_data == data:
        return 0, before, sha256(dst)

    cs = DecodedStreamObject()
    cs.set_data(new_data)
    pg[NameObject('/Contents')] = w._add_object(cs)
    with open(dst, 'wb') as f:
        w.write(f)
    return n, before, sha256(dst)


def make_tmpdir():
    return Path(tempfile.mkdtemp(prefix='b81_pdf_'))


def pdf_all_text(path, max_pages=None):
    """整册逐页抽取，用于全文扫描（不得只抽指定页）。

    返回 dict：
      page_count          PDF 实际物理页数
      extracted_pages     成功抽取页数
      failed_pages        抽取失败页数（异常或空文本不计入 extracted）
      failed_page_numbers 失败页物理页码列表
      per_page_text       {物理页: 文本}
      full_text           全部页拼接（未归一化）
      extraction_complete 是否整册全部成功
      readable            文件是否可打开
      error               不可打开时的异常摘要
    """
    res = {
        'page_count': 0,
        'extracted_pages': 0,
        'failed_pages': 0,
        'failed_page_numbers': [],
        'per_page_text': {},
        'full_text': '',
        'extraction_complete': False,
        'readable': False,
        'error': None,
    }
    p = Path(path)
    if not p.exists():
        res['error'] = 'file_not_found'
        return res
    try:
        pdf = pdfplumber.open(str(p))
    except Exception as e:
        res['error'] = 'open_failed: %s' % type(e).__name__
        return res
    try:
        res['readable'] = True
        n = len(pdf.pages)
        res['page_count'] = n
        limit = n if max_pages is None else min(n, max_pages)
        chunks = []
        for i in range(limit):
            try:
                t = pdf.pages[i].extract_text() or ''
                res['per_page_text'][i + 1] = t
                if t.strip():
                    res['extracted_pages'] += 1
                else:
                    res['failed_pages'] += 1
                    res['failed_page_numbers'].append(i + 1)
                chunks.append(t)
            except Exception:
                res['failed_pages'] += 1
                res['failed_page_numbers'].append(i + 1)
                res['per_page_text'][i + 1] = ''
                chunks.append('')
        res['full_text'] = '\n'.join(chunks)
        res['extraction_complete'] = (
            res['failed_pages'] == 0 and res['extracted_pages'] == n)
    finally:
        try:
            pdf.close()
        except Exception:
            pass
    return res


def scan_literals(all_text_res, literals):
    """在整册扫描结果里统计若干字面量的命中次数与页码。

    返回 {literal: {'total_hits': int, 'hit_pages': [物理页], 'contexts': [...]}}
    """
    out = {}
    per = all_text_res.get('per_page_text') or {}
    for lit in literals:
        pages, total, ctxs = [], 0, []
        for pno in sorted(per):
            t = per[pno] or ''
            c = t.count(lit)
            if c:
                total += c
                pages.append(pno)
                j = t.find(lit)
                seg = norm(t[max(0, j - 60):j + 60])
                ctxs.append({'page': pno, 'context': seg})
        out[lit] = {'total_hits': total, 'hit_pages': pages,
                    'contexts': ctxs}
    return out
