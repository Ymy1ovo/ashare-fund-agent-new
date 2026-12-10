"""DOCX 定位与临时副本篡改工具（供 050002 验证使用）。
原件只读：所有篡改都发生在临时目录的副本上。
DOCX 本质是 zip + word/document.xml，用标准库处理。
"""
import hashlib
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

ENT = {'&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"',
       '&apos;': "'"}


def _unescape(t):
    for k, v in ENT.items():
        t = t.replace(k, v)
    return t


def paragraphs(path):
    """返回 DOCX 段落纯文本列表（索引即段落序号）。"""
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read('word/document.xml').decode('utf-8', errors='ignore')
    out = []
    for p in re.findall(r'<w:p[ >].*?</w:p>', xml, re.S):
        # 必须限定 w:t 后跟 '>' 或空白，否则会误吃 <w:tab>/<w:tbl>
        t = ''.join(re.findall(r'<w:t(?:\s[^>]*)?>(.*?)</w:t>', p, re.S))
        out.append(_unescape(t))
    return out


def full_text(path):
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read('word/document.xml').decode('utf-8', errors='ignore')
    return _unescape(re.sub(r'<[^>]+>', '', xml))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def find_para(path, keyword):
    """返回所有含 keyword 的段落序号。"""
    return [i for i, t in enumerate(paragraphs(path)) if keyword in t]


def cell_text(path):
    """DOCX 表格中的文本（基准条款可能位于表格）。"""
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read('word/document.xml').decode('utf-8', errors='ignore')
    out = []
    for tc in re.findall(r'<w:tc[ >].*?</w:tc>', xml, re.S):
        t = ''.join(re.findall(r'<w:t[^>]*>(.*?)</w:t>', tc, re.S))
        out.append(_unescape(t))
    return out


def make_tmpdir():
    return Path(tempfile.mkdtemp(prefix='b81_docx_'))


def tamper_docx(src, dst, old, new, count=0):
    """把副本中的文本 old 替换为 new，返回 (命中数, 前SHA, 后SHA)。

    优先整串替换；若文本被拆进多个 run（DOCX 常见），
    则退化为按 <w:t> 节点内容精确替换。
    count=0 表示替换全部出现。
    """
    src, dst = Path(src), Path(dst)
    shutil.copy2(src, dst)
    before = sha256(dst)

    with zipfile.ZipFile(str(src)) as z:
        names = z.namelist()
        payload = {n: z.read(n) for n in names}

    xml = payload['word/document.xml'].decode('utf-8')
    n = 0

    if old in xml:
        xml2 = xml.replace(old, new) if not count else xml.replace(old, new, count)
        n = xml.count(old) if not count else min(xml.count(old), count)
        xml = xml2
    else:
        # 按 <w:t> 节点精确替换（处理 run 拆分）
        def _sub(m):
            nonlocal n
            body = m.group(1)
            if body == old:
                n += 1
                return '<w:t>%s</w:t>' % new
            return m.group(0)
        xml = re.sub(r'<w:t[^>]*>(.*?)</w:t>', _sub, xml, flags=re.S)

    if n == 0:
        return 0, before, sha256(dst)

    payload['word/document.xml'] = xml.encode('utf-8')
    with zipfile.ZipFile(str(dst), 'w', zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.writestr(name, payload[name])
    return n, before, sha256(dst)
