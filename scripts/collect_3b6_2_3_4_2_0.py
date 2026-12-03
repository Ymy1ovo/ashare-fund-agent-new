"""阶段3B-6.2.3.4.2.0 缺失10只基金官方合同证据补齐。

只读外部官方来源，写入新阶段目录，不改数据库、不覆盖既有归档。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
RAW = EVID / "raw"
DB = ROOT / "data" / "fund_agent.db"

PHASE = "3B-6.2.3.4.2.0"
INPUT_HEAD = "710d7d9211d577fb4087f16055516bfc4454f06a"
PREV_RAW = REPORTS / "evidence" / "phase3B6_2_3_4_0" / "raw"
PREV_JSON = REPORTS / "phase3B6_2_3_4_0_contract_evidence.json"
PREV41 = EVID.parent / "phase3B6_2_3_4_1_0"

TARGETS = [
    ("000051", "华夏沪深300ETF联接", "华夏基金管理有限公司"),
    ("007300", "国联安中证半导体ETF联接", "国联安基金管理有限公司"),
    ("000478", "建信中证500指数增强", "建信基金管理有限责任公司"),
    ("000961", "天弘沪深300ETF联接", "天弘基金管理有限公司"),
    ("050002", "博时裕富沪深300指数", "博时基金管理有限公司"),
    ("001052", "华夏中证500ETF联接", "华夏基金管理有限公司"),
    ("001548", "天弘上证50ETF联接", "天弘基金管理有限公司"),
    ("001938", "中欧时代先锋", "中欧基金管理公司"),
    ("012344", "嘉实领先优势混合", "嘉实基金管理有限公司"),
    ("519066", "汇添富蓝筹稳健混合", "汇添富基金公司"),
]

PROTECTED_TABLES = (
    "benchmark_composite", "benchmark_composite_component", "fund_master",
    "index_daily", "tr_index_daily_raw", "market_calendar_day",
    "index_publication_calendar",
)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def fetch(url, referer=None, timeout=60, binary=False):
    h = dict(UA)
    if referer:
        h["Referer"] = referer
    r = requests.get(url, headers=h, timeout=timeout, verify=False)
    r.raise_for_status()
    return r.content if binary else r.text


def save_raw(code, kind, seq, content, ext):
    RAW.mkdir(parents=True, exist_ok=True)
    name = "%s_%s_%02d.%s" % (code, kind, seq, ext)
    p = RAW / name
    p.write_bytes(content)
    return p


def sniff_type(data):
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        # 可能是 docx / xlsx / zip
        if b"word/" in data[:8000]:
            return "docx"
        return "zip"
    if data[:2] == b"\xd0\xcf":
        return "doc"
    if data[:5] == b"<!DOC" or data[:5].lower() == b"<html":
        return "html"
    return "unknown"


# ---------------------------------------------------------------- 数据保护
def _fp(conn, table):
    cols = [r[1] for r in conn.execute("pragma table_info(%s)" % table)]
    order = ", ".join(cols)
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("select %s from %s order by %s"
                            % (order, table, order)):
        h.update(("%s\n" % "|".join("" if v is None else str(v)
                                   for v in row)).encode())
        n += 1
    return {"row_count": n, "content_sha256": h.hexdigest()}


def db_snapshot():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {"tables": {}}
        for t in PROTECTED_TABLES:
            out["tables"][t] = _fp(conn, t)
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        return out
    finally:
        conn.close()


def guard_previous():
    """记录既有归档与封板文件的聚合指纹，证明未被覆盖。"""
    out = {}
    files = sorted(x for x in PREV_RAW.glob("*") if x.is_file())
    out["prev_raw_count"] = len(files)
    h = hashlib.sha256()
    for f in files:
        h.update(("%s|%s\n" % (f.name, sha256_file(f))).encode())
    out["prev_raw_aggregate_sha256"] = h.hexdigest()
    for name in ("phase3B6_2_3_4_0_contract_evidence.json",
                 "phase3B6_2_3_4_0_evidence_manifest.json"):
        p = REPORTS / name
        out[name] = sha256_file(p) if p.exists() else None
    for name in ("benchmark_clause_extraction.json",
                 "benchmark_version_timeline.json",
                 "benchmark_evidence_manifest.json"):
        p = PREV41 / name
        out["4_1_0/" + name] = sha256_file(p) if p.exists() else None
    return out


# ---------------------------------------------------------------- 博时（已验证路径）
BOSERA_LEGAL = ("https://www.bosera.com/column/index.do"
                "?classid=0002000200030004&fundCode=%s")
BOSERA_DETAIL = ("https://www.bosera.com/column/infoDetail.do"
                 "?infoid=%s&classid=%s&fundCode=%s")
BOSERA_DL = "https://www.bosera.com/common/downloadFile.do?fileId=%s"

# clsaaid 后缀：0001=招募说明书 0002=基金合同
BOSERA_KIND = {"00020002000300040001": "prospectus",
               "00020002000300040002": "contract"}


def collect_bosera(code, name, manager):
    """博时官网：法律文件页 -> 详情页 -> downloadFile.do。"""
    log = {"fund_code": code, "manager": manager, "channel": "amc_official",
           "steps": [], "files": []}
    try:
        page = fetch(BOSERA_LEGAL % code, referer="https://www.bosera.com/")
    except Exception as exc:
        log["steps"].append({"url": BOSERA_LEGAL % code,
                             "result": "error",
                             "detail": "%s: %s" % (type(exc).__name__, exc)})
        return log, []

    log["steps"].append({"url": BOSERA_LEGAL % code, "result": "ok",
                         "bytes": len(page)})
    # 从页面抽 infoid + classid
    pairs = re.findall(
        r"infoDetail\.do\?infoid=(\d+)&(?:amp;)?classid=(\w+)", page)
    pairs = list(dict.fromkeys(pairs))
    log["steps"].append({"step": "extract_infoids", "found": len(pairs)})

    saved = []
    for infoid, classid in pairs[:8]:
        kind = BOSERA_KIND.get(classid)
        if not kind:
            continue
        try:
            detail = fetch(BOSERA_DETAIL % (infoid, classid, code),
                           referer=BOSERA_LEGAL % code)
        except Exception as exc:
            log["steps"].append({"url": BOSERA_DETAIL % (infoid, classid, code),
                                 "result": "error",
                                 "detail": type(exc).__name__})
            continue
        title_m = re.search(r"<h1[^>]*>(.*?)</h1>", detail, re.S)
        date_m = re.search(r"时间[:：]\s*(\d{4}-\d{2}-\d{2})", detail)
        title = re.sub(r"<[^>]+>", "", title_m.group(1)).strip() if title_m else None
        pub = date_m.group(1) if date_m else None
        files = re.findall(
            r"downloadFile\.do\?fileId=([0-9A-Fa-f]+)[^>]*>([^<]+)", detail)
        for fid, fname in files[:1]:
            try:
                data = fetch(BOSERA_DL % fid,
                             referer=BOSERA_DETAIL % (infoid, classid, code),
                             binary=True)
            except Exception as exc:
                log["steps"].append({"url": BOSERA_DL % fid,
                                     "result": "error",
                                     "detail": type(exc).__name__})
                continue
            ftype = sniff_type(data)
            ext = "pdf" if ftype == "pdf" else (
                "docx" if ftype == "docx" else "bin")
            seq = len(saved) + 1
            p = save_raw(code, "current_" + kind, seq, data, ext)
            saved.append({
                "fund_code": code,
                "document_kind": "current_" + kind,
                "document_title": title or fname,
                "publisher": manager,
                "source_url": BOSERA_DETAIL % (infoid, classid, code),
                "download_url": BOSERA_DL % fid,
                "retrieval_timestamp": now(),
                "raw_file": str(p.relative_to(ROOT)).replace("\\", "/"),
                "file_type": ftype,
                "file_size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "document_publish_date": pub,
                "announcement_date": None,
                "effective_date": None,
                "evidence_level": "L1",
                "download_status": "ok",
            })
            log["steps"].append({"url": BOSERA_DL % fid, "result": "ok",
                                 "file_type": ftype, "bytes": len(data)})
    log["files"] = [x["raw_file"] for x in saved]
    return log, saved


# ---------------------------------------------------------------- 中欧（已验证路径）
ZOFUND_PAGE = "https://www.zofund.com/fundDetail/%s/index.html"


def collect_zofund(code, name, manager):
    """中欧官网：产品页含基准字段与附件 PDF 列表（attachmentUrl）。"""
    log = {"fund_code": code, "manager": manager, "channel": "amc_official",
           "steps": [], "files": []}
    url = ZOFUND_PAGE % code
    try:
        page = fetch(url)
    except Exception as exc:
        log["steps"].append({"url": url, "result": "error",
                             "detail": "%s: %s" % (type(exc).__name__, exc)})
        return log, []
    log["steps"].append({"url": url, "result": "ok", "bytes": len(page)})

    # 页内嵌 JS 变量里的基准原文
    bm = re.search(r"业绩比较基准[：:]?\s*([^\"<]{10,200})", page)
    page_clause = bm.group(1).strip() if bm else None

    # 附件 PDF：attachmentUrl
    atts = re.findall(
        r'"?title"?\s*:\s*"([^"]{4,120})"[^}]*?'
        r'"?attachmentUrl"?\s*:\s*"([^"]+\.pdf)"', page)
    if not atts:
        atts = [(None, u) for u in re.findall(
            r'"attachmentUrl"\s*:\s*"([^"]+\.pdf)"', page)]
    atts = list(dict.fromkeys(atts))
    log["steps"].append({"step": "extract_attachments", "found": len(atts)})

    saved = []
    for title, rel in atts[:10]:
        if not rel.startswith("http"):
            rel = "https://www.zofund.com" + rel.replace("\\u002F", "/")
        tl = (title or "").replace("\\u002F", "/")
        # 只归档与合同/招募书/基准变更相关的文件
        if not any(k in tl for k in ("基金合同", "招募说明书", "业绩比较基准",
                                     "托管协议")):
            continue
        if "基金合同" in tl and "修订" not in tl:
            kind = "current_contract"
        elif "招募说明书" in tl:
            kind = "current_prospectus"
        elif "业绩比较基准" in tl:
            kind = "benchmark_change_notice"
        else:
            kind = "custody_agreement"
        try:
            data = fetch(rel, referer=url, binary=True, timeout=120)
        except Exception as exc:
            log["steps"].append({"url": rel, "result": "error",
                                 "detail": type(exc).__name__})
            continue
        ftype = sniff_type(data)
        ext = "pdf" if ftype == "pdf" else "bin"
        seq = sum(1 for x in saved if x["document_kind"] == kind) + 1
        p = save_raw(code, kind, seq, data, ext)
        dm = re.search(r"(20\d{2}-\d{2}-\d{2})", tl)
        saved.append({
            "fund_code": code, "document_kind": kind,
            "document_title": tl, "publisher": manager,
            "source_url": url, "download_url": rel,
            "retrieval_timestamp": now(),
            "raw_file": str(p.relative_to(ROOT)).replace("\\", "/"),
            "file_type": ftype, "file_size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "document_publish_date": dm.group(1) if dm else None,
            "announcement_date": dm.group(1) if dm else None,
            "effective_date": None, "evidence_level": "L1",
            "download_status": "ok",
        })
        log["steps"].append({"url": rel, "result": "ok",
                             "file_type": ftype, "bytes": len(data)})
    log["files"] = [x["raw_file"] for x in saved]
    log["page_benchmark_text"] = page_clause
    return log, saved


# ---------------------------------------------------------------- 汇添富（已验证路径）
HTF_PAGE = "https://www.99fund.com/main/products/pofund/%s/fundgg.shtml"
HTF_BASE = "https://www.99fund.com"


def _classify_htf(title):
    if "基金合同" in title:
        return "current_contract"
    if "招募说明书" in title:
        return "current_prospectus"
    if "业绩比较基准" in title and "调整" in title:
        return "benchmark_change_notice"
    if "托管协议" in title:
        return "custody_agreement"
    return None


def collect_99fund(code, name, manager, max_docs=6):
    """汇添富：公告页 -> 按标题识别合同/招募书 -> 下载 PDF。"""
    log = {"fund_code": code, "manager": manager, "channel": "amc_official",
           "steps": [], "files": []}
    url = HTF_PAGE % code
    try:
        page = fetch(url)
    except Exception as exc:
        log["steps"].append({"url": url, "result": "error",
                             "detail": "%s: %s" % (type(exc).__name__, exc)})
        return log, []
    log["steps"].append({"url": url, "result": "ok", "bytes": len(page)})

    blocks = re.split(r"<li|<tr", page)
    cands = []
    for b in blocks:
        href = re.search(r'href=["\']([^"\']+\.pdf)', b)
        if not href:
            continue
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", b)).strip()
        txt = txt.lstrip("> ·").strip()
        kind = _classify_htf(txt)
        if not kind:
            continue
        dm = re.search(r"(20\d{2}-\d{2}-\d{2})", txt)
        title = re.split(r"\s+20\d{2}-\d{2}-\d{2}", txt)[0].strip()
        cands.append({"kind": kind, "title": title,
                      "date": dm.group(1) if dm else None,
                      "href": href.group(1)})
    log["steps"].append({"step": "classify", "found": len(cands)})

    saved, seen = [], set()
    for c in cands[:max_docs]:
        if c["href"] in seen:
            continue
        seen.add(c["href"])
        u = c["href"] if c["href"].startswith("http") else HTF_BASE + c["href"]
        try:
            data = fetch(u, referer=url, binary=True, timeout=120)
        except Exception as exc:
            log["steps"].append({"url": u, "result": "error",
                                 "detail": type(exc).__name__})
            continue
        ftype = sniff_type(data)
        ext = "pdf" if ftype == "pdf" else "bin"
        seq = sum(1 for x in saved if x["document_kind"] == c["kind"]) + 1
        p = save_raw(code, c["kind"], seq, data, ext)
        saved.append({
            "fund_code": code, "document_kind": c["kind"],
            "document_title": c["title"], "publisher": manager,
            "source_url": url, "download_url": u,
            "retrieval_timestamp": now(),
            "raw_file": str(p.relative_to(ROOT)).replace("\\", "/"),
            "file_type": ftype, "file_size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "document_publish_date": c["date"],
            "announcement_date": c["date"],
            "effective_date": None, "evidence_level": "L1",
            "download_status": "ok",
        })
        log["steps"].append({"url": u, "result": "ok",
                             "file_type": ftype, "bytes": len(data)})
    log["files"] = [x["raw_file"] for x in saved]
    return log, saved


# ---------------------------------------------------------------- 条款提取
CLAUSE_MARKERS = ("业绩比较基准", "业绩比较标准")


def _docx_text(p):
    import zipfile
    try:
        with zipfile.ZipFile(str(p)) as z:
            names = [n for n in z.namelist() if n == "word/document.xml"]
            if not names:
                return ""
            return re.sub(r"<[^>]+>", " ",
                          z.read("word/document.xml").decode("utf-8", "ignore"))
    except Exception:
        return ""


def _pdf_pages(p):
    import pdfplumber
    try:
        with pdfplumber.open(str(p)) as pdf:
            return [(i + 1, pg.extract_text() or "")
                    for i, pg in enumerate(pdf.pages)]
    except Exception:
        return []


def looks_like_benchmark_formula(text):
    """判定是否为真正的基准公式条款。

    必须同时具备：
    - 显式乘号权重（×/*/X + 百分数），或「N%的指数」写法；
    - 至少一个指数名或利率名。
    排除：费率超额收益说明、业绩比较基准收益率比较表、风险特征描述。
    """
    if not text:
        return False
    if "业绩比较基准收益率比较表" in text or "超额收益率" in text:
        return False
    if "年费率" in text and "指数" not in text:
        return False
    # 显式权重
    weighted = bool(re.search(
        r"[×*X]\s*\d+(?:\.\d+)?\s*[%％]", text))
    # 「95%的沪深300指数」写法
    pct_of_index = bool(re.search(
        r"\d+(?:\.\d+)?\s*[%％]\s*的\s*[^，。；]{2,20}指数", text))
    if not (weighted or pct_of_index):
        return False
    has_subject = ("指数" in text) or ("利率" in text)
    return has_subject


def extract_clause(path):
    """提取基准原文与页码。只接受真正的公式条款。"""
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        pages = _pdf_pages(p)
    elif p.suffix.lower() == ".docx":
        pages = [(1, _docx_text(p))]
    else:
        return {"ok": False, "status": "unsupported_type",
                "reason": "非 PDF/DOCX，未做正文提取"}

    if not pages:
        return {"ok": False, "status": "extract_failed",
                "reason": "无法打开或解析文件"}

    best = None
    for pno, txt in pages:
        if not txt:
            continue
        for m in CLAUSE_MARKERS:
            start = 0
            while True:
                i = txt.find(m, start)
                if i < 0:
                    break
                start = i + 1
                seg = txt[i:i + 260]
                seg = re.sub(r"\s+", " ", seg).strip()
                if not looks_like_benchmark_formula(seg):
                    continue
                if best is None or len(seg) > len(best["quote"]):
                    best = {"page": pno, "quote": seg}
    if best:
        return {"ok": True, "status": "extracted",
                "clause_page": best["page"],
                "clause_raw_text": best["quote"]}
    return {"ok": False, "status": "no_clause_in_text_layer",
            "reason": "文本层未定位到含权重的基准公式条款，需人工复核"}


# ---------------------------------------------------------------- 汇总
def summarize(t):
    s = {
        "total_funds": len(t),
        "funds_with_any_document": 0,
        "funds_without_document": 0,
        "documents_total": 0,
        "documents_by_kind": {},
        "documents_by_type": {},
        "clause_extracted_docs": 0,
        "clause_extracted_funds": 0,
        "effective_date_known_docs": 0,
        "change_notices": 0,
        "historical_versions": 0,
        "evidence_level_distribution": {},
    }
    for f in t:
        docs = f["documents"]
        if docs:
            s["funds_with_any_document"] += 1
        else:
            s["funds_without_document"] += 1
        if f.get("clause_extracted"):
            s["clause_extracted_funds"] += 1
        for d in docs:
            s["documents_total"] += 1
            k = d["document_kind"]
            s["documents_by_kind"][k] = s["documents_by_kind"].get(k, 0) + 1
            s["documents_by_type"][d["file_type"]] = \
                s["documents_by_type"].get(d["file_type"], 0) + 1
            lv = d["evidence_level"]
            s["evidence_level_distribution"][lv] = \
                s["evidence_level_distribution"].get(lv, 0) + 1
            if d.get("clause_page"):
                s["clause_extracted_docs"] += 1
            if d.get("effective_date"):
                s["effective_date_known_docs"] += 1
            if k == "benchmark_change_notice":
                s["change_notices"] += 1
            if k in ("current_prospectus",) and d.get("_seq", 0) > 1:
                s["historical_versions"] += 1
    return s


def gate_status():
    return {
        "ready_for_research_analysis": True,
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "ready_for_3b6_2_3_1_series_build": False,
        "benchmark_fully_reproducible": False,
        "note": "本轮只补齐证据，不开放任何门禁",
    }
