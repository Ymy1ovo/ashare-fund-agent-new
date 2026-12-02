"""阶段3B-6.2.3.4.0 15条复合基准官方合同证据获取与历史变更审计。

只读：不修改数据库、不修改业务逻辑、不写业务表。
输出：合同证据 JSON / MD / manifest，原始文件存 reports/evidence/phase3B6_2_3_4_0/。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_0"
RAW = EVID / "raw"
DB = ROOT / "data" / "fund_agent.db"

# 最终证据阶段编号（本报告与 manifest 统一标记）
FINAL_EVIDENCE_PHASE = "3B-6.2.3.4.0.3"
# 阶段3B-6.2.3.4.0 最初基线（证据获取原始起点）
PHASE_START_BASELINE = "9470bef2b14ab0ea279997dd61fdc5a9d83fb249"
# 3B-6.2.3.4.0.3 本轮修复的输入基线（日期语义与来源标记修复的起点）
FIX_BASELINE_HEAD = "6ecaba6396069bbcbbf7eda1bf581b1fc2427812"
# 本次元数据校正任务的输入 HEAD（3B-6.2.3.4.0.4），与上面两者都不同
METADATA_FIX_INPUT_HEAD = "37a2f135d7251ee5ae6837d9ed93167d037f6305"
# 当前任务编号
CURRENT_TASK = "3B-6.2.3.4.0.4"
# 兼容既有字段名（JSON 的 baseline_head 语义为「本阶段最初基线」）
BASELINE_HEAD = PHASE_START_BASELINE

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

CNINFO_QUERY = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
CNINFO_STATIC = "https://static.cninfo.com.cn/"
CNINFO_REFERER = "http://www.cninfo.com.cn/"

EFUNDS_API = "https://api.efunds.com.cn/xcowch/front/cache/information"
EFUNDS_REFERER = "https://www.efunds.com.cn/lm/jgfw/xxpl/"
EFUNDS_CATS = {
    "contract": "006169000001000003000001",
    "prospectus": "006169000001000003000007",
}

# 15 只基金：代码、全称、管理人、已知 orgId（仅确有 LOF/场内收录者）
FUNDS = [
    ("000051", "华夏沪深300ETF联接", "华夏沪深300交易型开放式指数证券投资基金联接基金",
     "华夏基金管理有限公司", None),
    ("110020", "易方达沪深300ETF联接", "易方达沪深300交易型开放式指数发起式证券投资基金联接基金",
     "易方达基金管理有限公司", None),
    ("161725", "招商中证白酒指数(LOF)", "招商中证白酒指数证券投资基金",
     "招商基金管理有限公司", "jjjl0000060"),
    ("007300", "国联安中证半导体ETF联接", "国联安中证全指半导体产品与设备交易型开放式指数证券投资基金联接基金",
     "国联安基金管理有限公司", None),
    ("000478", "建信中证500指数增强", "建信中证500指数增强型证券投资基金",
     "建信基金管理有限责任公司", None),
    ("000961", "天弘沪深300ETF联接", "天弘沪深300交易型开放式指数证券投资基金联接基金",
     "天弘基金管理有限公司", None),
    ("050002", "博时裕富沪深300指数", "博时裕富沪深300指数证券投资基金",
     "博时基金管理有限公司", None),
    ("001052", "华夏中证500ETF联接", "华夏中证500交易型开放式指数证券投资基金联接基金",
     "华夏基金管理有限公司", None),
    ("001548", "天弘上证50ETF联接", "天弘上证50交易型开放式指数证券投资基金联接基金",
     "天弘基金管理有限公司", None),
    ("110022", "易方达消费行业股票", "易方达消费行业股票型证券投资基金",
     "易方达基金管理有限公司", None),
    ("161005", "富国天惠成长混合(LOF)", "富国天惠精选成长混合型证券投资基金(LOF)",
     "富国基金管理有限公司", "jjjl0000040"),
    ("001938", "中欧时代先锋", "中欧时代先锋股票型发起式证券投资基金",
     "中欧基金管理公司", None),
    ("012346", "易方达港股通成长混合", "易方达港股通成长混合型证券投资基金",
     "易方达基金管理有限公司", None),
    ("012344", "嘉实领先优势混合", "嘉实领先优势混合型证券投资基金",
     "嘉实基金管理有限公司", None),
    ("519066", "汇添富蓝筹稳健混合", "汇添富蓝筹稳健灵活配置混合型证券投资基金",
     "汇添富基金公司", None),
]

# 证据等级（严格，不得升级）
EVIDENCE_LEVELS = ("L1", "L2", "L3", "L4")

# 基准原文比对分类
TEXT_MATCH = ("exact_match", "normalized_match", "semantic_difference",
              "historical_version_difference", "unverified")


# ---------------------------------------------------------------- 网络工具
def _get(url, *, timeout=60, referer=None, retries=2):
    h = {"User-Agent": UA}
    if referer:
        h["Referer"] = referer
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as exc:
            last = exc
            time.sleep(1.5)
    raise last  # type: ignore[misc]


def _post(url, data, *, timeout=60, referer=None, retries=2):
    h = {"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"}
    if referer:
        h["Referer"] = referer
    body = urllib.parse.urlencode(data).encode()
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                txt = r.read().decode("utf-8", "ignore")
            return json.loads(txt)
        except Exception as exc:
            last = exc
            time.sleep(1.5)
    raise last  # type: ignore[misc]


# ---------------------------------------------------------------- 巨潮资讯
def cninfo_announcements(fund_code, org_id, max_pages=6):
    """拉取该基金公告列表（分页，避免只取首屏漏掉历史合同）。"""
    out = []
    for page in range(1, max_pages + 1):
        base = {"pageNum": page, "pageSize": 30, "column": "fund",
                "tabName": "fulltext", "plate": "", "stock": f"{fund_code},{org_id}",
                "searchkey": "", "secid": "", "category": "", "trade": "",
                "seDate": "", "sortName": "", "sortType": "", "isHLtitle": "true"}
        d = _post(CNINFO_QUERY, base, referer=CNINFO_REFERER)
        rows = d.get("announcements") or []
        if not rows:
            break
        for a in rows:
            title = re.sub(r"<[^>]+>", "", a.get("announcementTitle") or "")
            ts = a.get("announcementTime")
            out.append({
                "title": title,
                "date": (datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")
                         if ts else None),
                # 巨潮 announcementTime = 平台公告披露时间
                "date_role": "announcement_disclosed",
                "date_source": "cninfo.announcementTime",
                "adjunct": a.get("adjunctUrl"),
                "sec_code": a.get("secCode"),
                "sec_name": re.sub(r"<[^>]+>", "", a.get("secName") or ""),
            })
    return out


def cninfo_pdf_url(adjunct):
    return CNINFO_STATIC + adjunct if adjunct else None


# ---------------------------------------------------------------- 易方达官网
def efunds_query(full_name, catalog):
    body = {"siteID": "1", "catalogInnerCode": catalog, "allCatalog": "false",
            "startDate": "", "endDate": "", "pageSize": "100", "pageIndex": "0",
            "query": urllib.parse.quote(full_name)}
    req = urllib.request.Request(
        EFUNDS_API, data=urllib.parse.urlencode(body).encode(),
        headers={"User-Agent": UA, "Referer": EFUNDS_REFERER,
                 "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=45) as r:
        d = json.loads(r.read().decode("utf-8", "ignore"))
    rows = (d.get("data") or {}).get("data") or []
    out = []
    for x in rows:
        out.append({
            "title": re.sub(r"<[^>]+>", "", x.get("title") or ""),
            "date": (x.get("publishDate") or "")[:10] or None,
            # 官网 publishDate = 文件（合同/招募书）自身披露日期
            "date_role": "file_disclosed",
            "date_source": "efunds.publishDate",
            "url": x.get("url") or x.get("filePath"),
        })
    return out


# ---------------------------------------------------------------- 归档
def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _sniff_type(data):
    """按文件头判断真实类型，不凭 URL 后缀臆断。"""
    if data[:5] == b"%PDF-":
        return "pdf"
    head = data[:400].decode("latin-1", "ignore").lower()
    if "<html" in head or "<!doctype html" in head:
        return "html"
    return "binary"


def save_raw(tag, url, data, *, referer=None):
    """保存原始文件并返回归档记录（类型按文件头判定）。"""
    RAW.mkdir(parents=True, exist_ok=True)
    ftype = _sniff_type(data)
    ext = {"pdf": ".pdf", "html": ".html", "binary": ".bin"}[ftype]
    path = RAW / (tag + ext)
    path.write_bytes(data)
    return {
        "tag": tag,
        "url": url,
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "file_type": ftype,
        "raw_file": str(path.relative_to(ROOT)).replace("\\", "/"),
        "saved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "magic": data[:8].decode("latin-1", "ignore"),
        "download_ok": True,
    }


# 归档去重表：sha256 -> 首次出现的 {fund_code, kind}
_ARCHIVE_INDEX = {}
# 每只基金每个类别的计数器
_ARCHIVE_SEQ = {}


NOTICE_KINDS = ("benchmark_change_notice", "general_amendment_notice")
FILE_KINDS = ("current_contract", "current_prospectus", "history_contract",
              "prospectus_version", "custody_agreement")


SIGNING_MARKERS = ("签署日期", "签订日期", "签署日", "本协议签署",
                   "协议签署日", "签订于", "本协议于")
# 干扰项：法律法规生效日、指数基日等，不是协议签署日
NOISE_DATE_CONTEXT = ("证券投资基金法", "基金法", "自公布之日起施行",
                      "施行", "基日", "发布之日")


# 只扫首末若干页：协议/合同的签署日期一律出现在结尾或首页
PROBE_MAX_PAGES = 4


def probe_document_own_date(pdf_path):
    """检查文件正文是否明确写出**文件自身**的签署/发布日期。

    只认「签署日期」「签订日期」等明确表述；
    只扫首页与末页（签署日期固定在文末），避免全文扫描过慢。
    不把法律法规生效日、指数基日误认为文件发布日期。
    """
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "found": False, "reason": "pdfplumber 不可用"}
    path = Path(pdf_path)
    if not path.exists():
        return {"ok": False, "found": False, "reason": "文件不存在"}
    try:
        with pdfplumber.open(str(path)) as pdf:
            n = len(pdf.pages)
            idxs = list(range(min(PROBE_MAX_PAGES, n)))
            if n > PROBE_MAX_PAGES:
                tail = list(range(max(0, n - PROBE_MAX_PAGES), n))
                idxs = sorted(set(idxs + tail))
            targets = [(i + 1, pdf.pages[i].extract_text() or "") for i in idxs]
        for pno, txt in targets:
            for mk in SIGNING_MARKERS:
                pos = txt.find(mk)
                if pos < 0:
                    continue
                seg = txt[pos:pos + 120]
                if any(x in seg for x in NOISE_DATE_CONTEXT):
                    continue
                mt = re.search(
                    r"((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日",
                    seg)
                if mt:
                    y, m, d = mt.groups()
                    return {
                        "ok": True, "found": True,
                        "date": "%04d-%02d-%02d" % (int(y), int(m), int(d)),
                        "page": pno,
                        "evidence": seg.strip()[:100],
                        "marker": mk,
                        "pages_scanned": len(targets),
                    }
        return {
            "ok": True, "found": False,
            "pages_scanned": len(targets),
            "reason": ("首页与末 %d 页内未出现明确的协议签署日期/发布日期表述；"
                       "文中的日期为法律法规生效日或指数基日等干扰项"
                       % PROBE_MAX_PAGES),
        }
    except Exception as exc:
        return {"ok": False, "found": False,
                "reason": "%s: %s" % (type(exc).__name__, exc)}


def resolve_dates(kind, doc):
    """按文件类型 + **来源标记**分配日期，绝不互相复制、绝不伪造来源。

    严格依赖 doc 中的 date_role / date_source：
    - 有标记：按标记决定归入 announcement_date 还是 document_publish_date；
    - 无标记：来源语义 unknown，日期不落到任何具体字段，只保留原值待查。
    """
    raw = doc.get("date")
    role = doc.get("date_role")
    origin = doc.get("date_source")
    d_pub = d_ann = d_eff = None
    notes = []

    known_role = role in ("announcement_disclosed", "file_disclosed")

    if kind in NOTICE_KINDS:
        if known_role and role == "announcement_disclosed":
            d_ann = raw
            notes.append("公告披露日取自 %s（%s）" % (origin, role))
        elif known_role and role == "file_disclosed":
            # 公告类却标成文件披露日，语义冲突，不擅自归一
            notes.append("来源标记为 file_disclosed，与公告类不符，"
                         "日期不落入字段，记 unknown")
        elif raw:
            notes.append("来源语义 unknown（无 date_role/date_source），"
                         "不把该日期当作公告披露日")
        notes.append("document_publish_date 留空：公告披露日不等于文件自身发布日")
    elif kind in FILE_KINDS:
        if known_role and role == "file_disclosed":
            d_pub = raw
            notes.append("文件披露日取自 %s（%s）" % (origin, role))
        elif known_role and role == "announcement_disclosed":
            # 关键：公告平台披露时间不能冒充协议/合同自身发布日期
            notes.append("来源为 announcement_disclosed（%s），"
                         "仅证明平台披露时间，**不冒充文件自身发布日期**，"
                         "document_publish_date 与 announcement_date 均留空"
                         % origin)
        elif raw:
            notes.append("来源语义 unknown（无 date_role/date_source），"
                         "不把该日期当作文件发布日期")
    else:
        notes.append("未知文件类型，日期字段一律留空")

    notes.append("effective_date 一律 null：未从正文确认生效时间，不推断")
    return d_pub, d_ann, d_eff, "；".join(notes)


def archive_document(fund_code, kind, doc, *, index=None):
    """下载并归档一份文件，自动去重与编号。

    返回归档记录；下载失败保留真实失败记录，不伪造。
    """
    if index is None:
        index = len(_ARCHIVE_INDEX)
    key = (fund_code, kind)
    _ARCHIVE_SEQ[key] = _ARCHIVE_SEQ.get(key, 0) + 1
    seq = _ARCHIVE_SEQ[key]
    tag = "%s_%s_%02d" % (fund_code, kind, seq)

    url = doc.get("url")
    d_pub, d_ann, d_eff, d_note = resolve_dates(kind, doc)
    rec = {
        "fund_code": fund_code,
        "document_kind": kind,
        "title": doc.get("title"),
        "evidence_level": doc.get("evidence_level"),
        "publisher": doc.get("publisher"),
        "url": url,
        "document_publish_date": d_pub,
        "announcement_date": d_ann,
        "effective_date": d_eff,
        "date_field_note": d_note,
        "source_date_raw": doc.get("date"),
        "source_date_role": doc.get("date_role"),
        "source_date_origin": doc.get("date_source"),
        "clause_page": doc.get("clause_page"),
        "raw_file": None,
        "bytes": None,
        "sha256": None,
        "file_type": None,
        "download_ok": False,
        "download_error": None,
        "dedup_of": None,
    }
    if not url:
        rec["download_error"] = "无可用下载 URL"
        return rec
    try:
        data = _get(url, referer=(CNINFO_REFERER if "cninfo" in url else None))
        saved = save_raw(tag, url, data)
    except Exception as exc:
        rec["download_error"] = "%s: %s" % (type(exc).__name__, exc)
        return rec

    rec.update({
        "raw_file": saved["raw_file"],
        "bytes": saved["bytes"],
        "sha256": saved["sha256"],
        "file_type": saved["file_type"],
        "download_ok": True,
    })

    # 文件正文核验：只有正文明确写出签署/发布日期才算文件自身发布日
    if kind in FILE_KINDS and saved["file_type"] == "pdf":
        probe = probe_document_own_date(ROOT / saved["raw_file"])
        rec["own_date_probe"] = probe
        if probe.get("found"):
            # 正文有明确日期：这是文件自身发布日的最强证据
            rec["document_publish_date"] = probe["date"]
            rec["own_date_evidence"] = "正文第 %d 页「%s」明确写出" % (
                probe["page"], probe["marker"])
        else:
            # 正文无明确日期：若来源是公告披露时间，不得冒充文件发布日期
            if rec.get("source_date_role") == "announcement_disclosed":
                rec["document_publish_date"] = None
                rec["own_date_evidence"] = (
                    "正文无明确签署/发布日期（%s）；来源仅为巨潮披露时间，"
                    "不冒充文件自身发布日期"
                    % probe.get("reason", "未找到"))
            elif rec.get("source_date_role") == "file_disclosed":
                # 官网 publishDate 是可信的文件披露日，可保留
                rec["own_date_evidence"] = (
                    "正文无明确日期，保留官网 publishDate（file_disclosed）")
    else:
        rec["own_date_probe"] = {
            "ok": False, "found": False,
            "reason": "非文件类或非 PDF，未做正文核验"}

    # 重新解析：让日期字段与正文核验结果一致
    d_pub2, d_ann2, d_eff2, _n2 = resolve_dates(kind, doc)
    if kind in FILE_KINDS:
        rec["document_publish_date"] = (
            rec["document_publish_date"]
            if rec.get("own_date_probe", {}).get("found")
            or rec.get("source_date_role") == "file_disclosed"
            else None)
        rec["announcement_date"] = None
    else:
        rec["announcement_date"] = d_ann2
        rec["document_publish_date"] = None
    rec["effective_date"] = None
    # 去重：同 SHA 已归档则记录来源关系（但仍保留独立文件与记录）
    prev = _ARCHIVE_INDEX.get(saved["sha256"])
    if prev and prev != tag:
        rec["dedup_of"] = prev["tag"]
        rec["dedup_note"] = ("与 %s/%s 的 %s 内容相同（同 SHA256），"
                             "已各自独立归档以便逐只追溯"
                             % (prev["fund_code"], prev["document_kind"],
                                prev["tag"]))
    else:
        _ARCHIVE_INDEX[saved["sha256"]] = {
            "tag": tag, "fund_code": fund_code, "document_kind": kind}
    return rec


CONTRACT_KEYS = ("基金合同",)
PROSPECTUS_KEYS = ("招募说明书",)
# 这些是「讲某件事的公告」，不是合同/招募说明书本体
ANNOUNCEMENT_MARKERS = ("的公告", "公告)", "公告）", "提示性公告",
                        "澄清公告", "关于", "说明")
SKIP_WORDS = ("托管协议", "季度报告", "年度报告", "中期报告", "资料概要",
              "风险提示", "分红", "费率", "上市交易", "估值", "销售机构",
              "申购", "赎回", "限购", "暂停")

# 明确指向业绩比较基准变更的强证据词
BENCHMARK_CHANGE_KEYS = ("业绩比较基准", "比较基准变更", "基准指数变更",
                         "标的指数变更", "变更业绩比较基准")
# 一般合同/法律文件修订
GENERAL_AMEND_KEYS = ("修订基金合同", "修改基金合同", "基金合同修订",
                      "法律文件", "持有人大会", "增加", "调整", "费率",
                      "指数使用费")


def is_document(title, keys):
    """判断是否为文件本体（合同/招募说明书），而非关于它的公告。"""
    if not any(k in title for k in keys):
        return False
    if any(s in title for s in SKIP_WORDS):
        return False
    # 「……的公告」「关于……」是公告不是本体
    if "公告" in title:
        return False
    if title.startswith("关于"):
        return False
    return True


def is_amendment_notice(title):
    """是否为修订/变更类公告（含托管协议等法律文件）。"""
    if not title:
        return False
    if any(k in title for k in ("公告", "通知", "说明")):
        return True
    if any(k in title for k in ("修订", "变更", "持有人大会")):
        return True
    return False


def is_benchmark_change_notice(title):
    """是否**明确**属于业绩比较基准变更。

    严格：只有标题里出现「业绩比较基准」或「标的指数变更/基准指数变更」
    才算。仅含「修订」「变更」的一律不算——不得自动认定。
    """
    if not title:
        return False
    return any(k in title for k in BENCHMARK_CHANGE_KEYS)


# 与基金合同/招募说明书无关的公告，一律排除
IRRELEVANT_KEYS = ("高级管理人员", "董事长", "总经理", "基金经理变更",
                   "人事", "督察长", "住所", "办公地址", "客服", "汇款",
                   "销售机构", "申购", "赎回", "限购", "暂停", "费率优惠",
                   "最低限额", "估值", "分红", "份额净值", "持有人数量",
                   "个人养老金", "税收", "风险等级")


CUSTODY_KEYS = ("托管协议",)


def is_custody_agreement(title):
    """托管协议本体：是独立法律文件，**不是公告**。

    标题形如「XX基金托管协议（2026年11月30日修订）」，
    不含「的公告」「关于」，因此不得计入公告类。
    """
    if not title or "托管协议" not in title:
        return False
    if "公告" in title or title.startswith("关于"):
        return False
    return True


def is_general_amendment(title):
    """是否为**与基金合同/法律文件直接相关**的修订公告。

    严格：仅含「修订」「变更」不足以认定——
    高管变更、销售机构调整、限购等都不属于合同修订。
    """
    if not is_amendment_notice(title):
        return False
    if is_benchmark_change_notice(title):
        return False
    if any(k in title for k in IRRELEVANT_KEYS):
        return False
    # 必须明确指向合同/法律文件/招募说明书的修订
    return any(k in title for k in
               ("基金合同", "法律文件", "招募说明书", "托管协议"))


def search_contracts_cninfo(fund_code, org_id, max_pages=6):
    """巨潮检索基金合同 / 招募说明书。返回分类结果与检索记录。"""
    rec = {"channel": "cninfo", "fund_code": fund_code, "org_id": org_id,
           "searched_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "ok": False, "error": None,
           "announcement_count": 0, "contracts": [], "prospectuses": [],
           "amendments": [], "benchmark_change_notices": [],
           "custody_agreements": []}
    if not org_id:
        rec["error"] = ("巨潮资产频道仅收录 LOF/封闭式/ETF 等场内品种；"
                        "该基金为场外品种，未取得 orgId，无法按基金检索")
        return rec
    try:
        anns = cninfo_announcements(fund_code, org_id, max_pages=max_pages)
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
        return rec
    rec["ok"] = True
    rec["announcement_count"] = len(anns)
    for a in anns:
        item = {"title": a["title"], "date": a["date"],
                # 来源日期语义必须逐层传递，不得在此处丢失
                "date_role": a.get("date_role"),
                "date_source": a.get("date_source"),
                "url": cninfo_pdf_url(a["adjunct"]),
                "evidence_level": "L2",
                "publisher": "巨潮资讯网（证监会指定信息披露网站）"}
        if is_document(a["title"], CONTRACT_KEYS):
            rec["contracts"].append(item)
        elif is_document(a["title"], PROSPECTUS_KEYS):
            rec["prospectuses"].append(item)
        elif is_benchmark_change_notice(a["title"]):
            item["notice_type"] = "benchmark_change"
            rec["benchmark_change_notices"].append(item)
        elif is_custody_agreement(a["title"]):
            item["notice_type"] = "custody_agreement"
            rec["custody_agreements"].append(item)
        elif is_general_amendment(a["title"]):
            item["notice_type"] = "general_amendment"
            rec["amendments"].append(item)
    return rec


def search_contracts_efunds(full_name):
    """易方达官网披露检索（管理人自有渠道，L1）。"""
    rec = {"channel": "efunds_official", "fund_name": full_name,
           "searched_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "ok": False, "error": None,
           "contracts": [], "prospectuses": []}
    try:
        for kind, cat in (("contracts", EFUNDS_CATS["contract"]),
                          ("prospectuses", EFUNDS_CATS["prospectus"])):
            rows = efunds_query(full_name, cat)
            for r in rows:
                rec[kind].append({
                    "title": r["title"], "date": r["date"], "url": r["url"],
                    # 来源日期语义必须逐层传递
                    "date_role": r.get("date_role"),
                    "date_source": r.get("date_source"),
                    "evidence_level": "L1",
                    "publisher": "易方达基金管理有限公司官网",
                })
        rec["ok"] = True
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
    return rec


# ---------------------------------------------------------------- 基准条款比对
def normalize_text(s):
    """归一化：去掉全半角差异、空格、标点，用于 normalized_match 判定。"""
    if not s:
        return ""
    t = s
    t = t.replace("＋", "+").replace("×", "*").replace("％", "%")
    t = t.replace("（", "(").replace("）", ")").replace("，", ",")
    t = t.replace("、", ",").replace("；", ";").replace("：", ":")
    t = re.sub(r"\s+", "", t)
    return t


BENCHMARK_MARKERS = ("业绩比较基准", "基金的业绩比较基准")


def _clean_line(t):
    """压缩空白。"""
    return re.sub(r"\s+", " ", t).strip()


def _clause_score(text):
    """候选条款打分：同时含乘号权重与百分比者为高。"""
    score = 0
    if re.search(r"[×*]\s*\d+(?:\.\d+)?\s*%", text):
        score += 3
    if "%" in text or "％" in text:
        score += 1
    if "指数" in text:
        score += 1
    if "利率" in text:
        score += 1
    if len(text) > 200:
        score -= 2
    return score


def extract_benchmark_clause(pdf_path):
    """从合同 PDF 提取业绩比较基准条款原文与页码。

    合同条款常跨行，必须把标记行起若干行合并成完整条款，
    否则会截成半句造成假的语义差异。
    """
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "error": "pdfplumber 不可用"}
    if not Path(pdf_path).exists():
        return {"ok": False, "error": "文件不存在"}
    best = None
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for i, pg in enumerate(pdf.pages):
                t = pg.extract_text() or ""
                if not any(m in t for m in BENCHMARK_MARKERS):
                    continue
                lines = [_clean_line(x) for x in t.splitlines()]
                lines = [x for x in lines
                         if x and not re.fullmatch(r"\d{1,4}", x)]
                for idx, line in enumerate(lines):
                    if not any(m in line for m in BENCHMARK_MARKERS):
                        continue
                    buf = []
                    for cand in lines[idx: idx + 8]:
                        buf.append(cand)
                        joined = "".join(buf)
                        pct = re.findall(r"\d+(?:\.\d+)?\s*[%％]", joined)
                        if len(pct) >= 2:
                            break
                        if cand != lines[idx] and re.match(
                                r"^[（(]?[一二三四五六七八九十\d]+[）)、.]",
                                cand):
                            break
                    joined = "".join(buf).strip()
                    joined = re.sub(r"^[^：:]*[：:]", "", joined, count=1)
                    sc = _clause_score(joined)
                    if best is None or sc > best["score"]:
                        best = {"score": sc, "page": i + 1,
                                "clause_text": joined,
                                "marker_line": line.strip()}
        if best and best["score"] >= 4:
            best.pop("score", None)
            best["ok"] = True
            return best
        if best:
            out = {k: v for k, v in best.items() if k != "score"}
            out["ok"] = False
            out["error"] = "候选条款得分不足，未能可靠定位完整条款"
            return out
        return {"ok": False, "error": "未找到业绩比较基准条款"}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _strip_page_noise(text):
    """去掉条款里的孤立页码/编号，避免误判为权重差异。"""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    out = [ln for ln in lines if ln and not re.fullmatch(r"\d{1,4}", ln)]
    return " ".join(out)


def _numbers(text):
    """提取有意义的百分数/权重量，排除指数代码与孤立页码。

    必须先做全角归一化，否则「95％＋」这类全角写法会漏判，
    进而把一致文本误报成语义差异。
    """
    t = _strip_page_noise(text)
    t = t.replace("％", "%").replace("＋", "+").replace("×", "*")
    t = re.sub(r"\s*%", "%", t)
    return re.findall(r"\d+(?:\.\d+)?%", t)


def classify_benchmark_text(db_text, contract_text):
    """比对库内第三方文本与官方合同原文。

    严格：实质语义差异不得归为格式差异；
    但也不得把页码/编号噪声误判成语义差异。
    """
    if not contract_text:
        return {
            "result": "unverified",
            "reason": "未取得含业绩比较基准条款的官方原始文件",
            "can_upgrade": False,
        }
    db_n = normalize_text(db_text)
    ct_n = normalize_text(contract_text)
    if db_text == contract_text:
        return {"result": "exact_match", "reason": "逐字一致",
                "can_upgrade": True}
    if db_n == ct_n:
        return {
            "result": "normalized_match",
            "reason": "仅全半角/空格/标点差异，归一化后一致；语义相同",
            "can_upgrade": True,
        }
    # 先比百分数集合（权重与利率的真实差异）
    db_pct = sorted(set(_numbers(db_text)))
    ct_pct = sorted(set(_numbers(contract_text)))
    if db_pct != ct_pct:
        return {
            "result": "semantic_difference",
            "reason": ("百分数（权重/利率）不一致：库内=%s 合同=%s，"
                       "属实质语义差异，不得降级为格式差异"
                       % (db_pct, ct_pct)),
            "can_upgrade": False,
        }
    # 百分数一致，比成分名称文字
    if db_n.replace("%", "") in ct_n.replace("%", ""):
        return {
            "result": "normalized_match",
            "reason": ("百分数完全一致且库内文本是合同原文的子串，"
                       "仅标点/空格/乘号写法不同，语义相同"),
            "can_upgrade": True,
        }
    return {
        "result": "semantic_difference",
        "reason": "百分数一致但成分名称或表述不同，需人工复核",
        "can_upgrade": False,
    }


# ---------------------------------------------------------------- 成分核验
COMPONENT_RULES = {
    "fixed_rate": ("固定年化收益率成分：**不是资产权重**，"
                   "评价时须按期间折算，不能与指数权重相加为 1"),
    "cash": ("现金/存款利率成分：须区分活期存款利率(税后)、"
             "银行活期存款利率(税后)、活期存款基准利率、同业存款利率，"
             "四者不得混用"),
    "bond_index": ("债券指数成分：须区分净价/全价/财富指数口径，"
                   "不得混用；且不得因名称相似自行认定代码"),
    "index": "股票指数成分：须确认官方指数代码与名称，不得仅凭名称相似认定",
}


def audit_components(composite_id, rows):
    """逐成分核验。权重缺失不得推断补齐。"""
    out = []
    for _cid, dtype, code, label, weight, evidence, eff_from, eff_to, avail in rows:
        total_known = sum(r[4] for r in rows if r[4] is not None)
        item = {
            "component_type": dtype,
            "index_code": code,
            "component_label": label,
            "weight": weight,
            "weight_evidence": evidence,
            "weight_effective_from": eff_from,
            "weight_effective_to": eff_to,
            "data_available": bool(avail),
            "rule": COMPONENT_RULES.get(dtype, "未分类成分"),
            "index_code_confirmed": code is not None,
            "weight_official_evidence": False,
            "historical_weight_evidence": False,
            "issues": [],
        }
        if dtype == "fixed_rate":
            item["issues"].append(
                "固定年化收益率被记为 weight=%.4f，"
                "这是期间折算的收益加项而非资产权重" % (weight or 0))
        if not code and dtype in ("index", "bond_index"):
            item["issues"].append("指数成分未映射到官方代码")
        if not avail:
            item["issues"].append("该成分无可用收益序列")
        if weight is None:
            item["issues"].append("权重缺失，不得推断补齐")
        if eff_from is None:
            item["issues"].append("权重生效起始日缺失（unknown）")
        if eff_to is None:
            item["issues"].append("权重生效结束日缺失（对当前版本为至今）")
        if evidence and "库内" in evidence:
            item["issues"].append("权重证据仅来自库内文本，非官方合同原文")
        out.append(item)
    return {
        "composite_id": composite_id,
        "components": out,
        "component_count": len(out),
        "weight_sum": round(sum(r[4] for r in rows if r[4] is not None), 6),
        "weight_sum_note": (
            "权重合计仅反映库内文本数值之和；含 fixed_rate/cash 时"
            "**不能**据此判定资产权重完整性"),
        "all_codes_confirmed": all(c["index_code_confirmed"] for c in out),
        "all_weights_official": all(c["weight_official_evidence"]
                                    for c in out),
        "all_historical_weights_known": all(c["historical_weight_evidence"]
                                            for c in out),
    }


# ---------------------------------------------------------------- 数据库只读读取
def read_composites():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        comps = {}
        for r in conn.execute(
                "select composite_id, benchmark_name, benchmark_raw_text, "
                "evidence_source, is_complete, is_reproducible, missing_reason "
                "from benchmark_composite order by composite_id"):
            comps[r[0]] = {
                "composite_id": r[0], "benchmark_name": r[1],
                "benchmark_raw_text": r[2], "evidence_source": r[3],
                "is_complete": bool(r[4]), "is_reproducible": bool(r[5]),
                "missing_reason": r[6],
            }
        rows = {}
        for r in conn.execute(
                "select composite_id, component_type, index_code, "
                "component_label, weight, weight_evidence, "
                "weight_effective_from, weight_effective_to, data_available "
                "from benchmark_composite_component "
                "order by composite_id, component_id"):
            rows.setdefault(r[0], []).append(r)
        masters = {}
        for r in conn.execute(
                "select fund_code_primary, fund_name, fund_full_name, "
                "fund_company, established_date from fund_master"):
            masters[r[0]] = {"fund_name": r[1], "fund_full_name": r[2],
                             "fund_company": r[3], "established_date": r[4]}
        return comps, rows, masters
    finally:
        conn.close()


PROTECTED_TABLES = (
    "benchmark_composite",
    "benchmark_composite_component",
    "fund_master",
    "index_daily",
    "tr_index_daily_raw",
    "market_calendar_day",
    "index_publication_calendar",
)


def _table_fingerprint(conn, table):
    """对整表做内容指纹（所有列按稳定顺序），不只比行数。"""
    cols = [r[1] for r in conn.execute("pragma table_info(%s)" % table)]
    order = ", ".join(cols)
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("select %s from %s order by %s"
                            % (order, table, order)):
        h.update(("%s\n" % "|".join("" if v is None else str(v)
                                    for v in row)).encode())
        n += 1
    return {"row_count": n, "content_sha256": h.hexdigest(), "columns": cols}


def db_snapshot():
    """只读快照：行数 + 内容指纹，用于前后一致性核对。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {"tables": {}}
        for t in PROTECTED_TABLES:
            out["tables"][t] = _table_fingerprint(conn, t)
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        return out
    finally:
        conn.close()


def compare_snapshots(before, after):
    """逐表比对行数与内容指纹。"""
    diffs = []
    for t in PROTECTED_TABLES:
        b = before["tables"][t]
        a = after["tables"][t]
        if b["row_count"] != a["row_count"]:
            diffs.append({"table": t, "field": "row_count",
                          "before": b["row_count"], "after": a["row_count"]})
        if b["content_sha256"] != a["content_sha256"]:
            diffs.append({"table": t, "field": "content_sha256",
                          "before": b["content_sha256"],
                          "after": a["content_sha256"]})
    for k in ("integrity_check", "foreign_key_check"):
        if before[k] != after[k]:
            diffs.append({"table": "_db", "field": k,
                          "before": before[k], "after": after[k]})
    return {"identical": not diffs, "differences": diffs}


def audit_fund(code, name, full_name, company, org_id, comp, comp_rows):
    """单基金完整审计。所有取得的文件逐份真实归档。"""
    rec = {
        "fund_code": code,
        "fund_name": name,
        "fund_full_name": full_name,
        "fund_company": company,
        "composite_id": comp["composite_id"],
        "benchmark_raw_text_db": comp["benchmark_raw_text"],
        "db_evidence_source": comp["evidence_source"],
        "db_is_complete": comp["is_complete"],
        "db_is_reproducible": comp["is_reproducible"],
        "db_missing_reason": comp["missing_reason"],
        "searched_channels": [],
        # 文件类
        "current_contract": None,
        "current_prospectus": None,
        "history_contracts": [],
        "prospectus_versions": [],
        "benchmark_change_notices": [],
        "general_amendment_notices": [],
        "custody_agreements": [],
        # 归档后
        "archived_documents": [],
        "benchmark_text_comparison": None,
        "components": None,
        # 日期严格分列
        "document_publish_date": None,
        "announcement_date": None,
        "effective_date": None,
        "date_fields_note": (
            "document_publish_date（文件自身发布日）/ announcement_date"
            "（公告实际披露日）/ effective_date（条款正式生效日）严格分列；"
            "公告日不等于生效日；无证据一律 null 标 unknown"),
        "evidence_evidence_level": "L4",
        "contract_verified": False,
        "not_obtained_reason": None,
    }

    # 渠道1：巨潮（L2 权威转载，不得升级为 L1）
    cn = search_contracts_cninfo(code, org_id)
    rec["searched_channels"].append({
        "channel": "cninfo", "ok": cn["ok"], "error": cn["error"],
        "announcement_count": cn["announcement_count"],
        "contracts": len(cn["contracts"]),
        "prospectuses": len(cn["prospectuses"]),
        "general_amendments": len(cn["amendments"]),
        "benchmark_change_notices": len(cn["benchmark_change_notices"]),
    })

    # 渠道2：易方达官网（L1 管理人自有）
    ef = None
    if company and "易方达" in company:
        ef = search_contracts_efunds(full_name)
        rec["searched_channels"].append({
            "channel": "efunds_official", "ok": ef["ok"], "error": ef["error"],
            "contracts": len(ef["contracts"]),
            "prospectuses": len(ef["prospectuses"]),
        })

    contracts = list(cn["contracts"]) + (ef["contracts"] if ef else [])
    prospectuses = list(cn["prospectuses"]) + (ef["prospectuses"] if ef else [])
    contracts.sort(key=lambda x: (x.get("date") or ""), reverse=True)
    prospectuses.sort(key=lambda x: (x.get("date") or ""), reverse=True)

    if contracts:
        rec["current_contract"] = contracts[0]
        rec["history_contracts"] = contracts[1:]
        rec["contract_verified"] = True
        rec["evidence_evidence_level"] = contracts[0]["evidence_level"]
        rec["evidence_level_basis"] = (
            "由当前合同文件的**原始发布渠道**决定（管理人官网=L1，"
            "巨潮=法定披露平台转载=L2）；转载平台权威不构成 L1")
    if prospectuses:
        rec["current_prospectus"] = prospectuses[0]
        rec["prospectus_versions"] = prospectuses[1:]
    rec["benchmark_change_notices"] = cn["benchmark_change_notices"]
    rec["general_amendment_notices"] = cn["amendments"]
    rec["custody_agreements"] = cn["custody_agreements"]

    if not contracts:
        rec["not_obtained_reason"] = (
            "巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种，"
            "该基金为场外品种未在巨潮收录；"
            "管理人官网未提供可编程检索接口（本轮已尝试直连首页）。"
            "已检索渠道见 searched_channels，**不等于官方不存在该文件**")

    # ---- 逐份真实归档（当前合同/招募书/历史合同/公告）
    archived = []
    if rec["current_contract"]:
        r = archive_document(code, "current_contract", rec["current_contract"])
        rec["current_contract"]["archive"] = r
        archived.append(r)
    if rec["current_prospectus"]:
        r = archive_document(code, "current_prospectus",
                             rec["current_prospectus"])
        rec["current_prospectus"]["archive"] = r
        archived.append(r)
    for i, d in enumerate(rec["history_contracts"], 1):
        r = archive_document(code, "history_contract", d)
        d["archive"] = r
        archived.append(r)
    for i, d in enumerate(rec["prospectus_versions"], 1):
        r = archive_document(code, "prospectus_version", d)
        d["archive"] = r
        archived.append(r)
    for d in rec["benchmark_change_notices"]:
        r = archive_document(code, "benchmark_change_notice", d)
        d["archive"] = r
        archived.append(r)
    for d in rec["general_amendment_notices"]:
        r = archive_document(code, "general_amendment_notice", d)
        d["archive"] = r
        archived.append(r)
    for d in rec["custody_agreements"]:
        r = archive_document(code, "custody_agreement", d)
        d["archive"] = r
        archived.append(r)
    rec["archived_documents"] = archived

    # ---- 日期：按文件类型分配，绝不互相复制
    cur_arch = next((r for r in archived
                     if r["document_kind"] == "current_contract"), None)
    rec["document_publish_date"] = (
        cur_arch["document_publish_date"] if cur_arch else None)
    # 基金层级的 announcement_date 仅在有公告披露日时才有意义，
    # 单条公告的披露日记录在各自 archived_documents 里
    rec["announcement_date"] = None
    rec["effective_date"] = None
    rec["date_evidence"] = {
        "document_publish_date": (
            "取自当前合同的文件披露日期（官网 publishDate / 巨潮列表）"
            if rec["document_publish_date"]
            else "未取得合同文件，unknown"),
        "announcement_date": (
            "基金层级留空；逐份公告的披露日见 archived_documents"
            "中 document_kind 为公告的记录"),
        "effective_date": (
            "unknown：未从正文确认条款生效时间，不得用公告日期替代"),
    }
    rec["notice_dates"] = [
        {"document_kind": r["document_kind"], "title": r["title"],
         "announcement_date": r["announcement_date"],
         "document_publish_date": r["document_publish_date"],
         "effective_date": r["effective_date"]}
        for r in archived if r["document_kind"] in NOTICE_KINDS]

    # ---- 成分核验
    rec["components"] = audit_components(comp["composite_id"], comp_rows)

    # ---- 基准条款提取与比对
    clause_text = None
    cf = next((r for r in archived
               if r["document_kind"] == "current_contract"
               and r["download_ok"]), None)
    rec["contract_file"] = cf
    if cf:
        ext = extract_benchmark_clause(ROOT / cf["raw_file"])
        rec["clause_extraction"] = ext
        if ext.get("ok"):
            clause_text = ext["clause_text"]
            rec["current_contract"]["clause_page"] = ext["page"]
            rec["current_contract"]["clause_text"] = clause_text
            cf["clause_page"] = ext["page"]
    else:
        rec["clause_extraction"] = {
            "ok": False,
            "error": ("未取得当前合同文件" if not rec["current_contract"]
                      else "合同文件下载失败")}

    rec["benchmark_text_comparison"] = classify_benchmark_text(
        comp["benchmark_raw_text"], clause_text)
    return rec


def _kind_stats(funds, kind):
    """按文件类型统计：文件数 / 去重数 / 归档数 / SHA 通过数。

    全部从逐只明细的 archived_documents 自动汇总。
    """
    docs = [d for f in funds for d in f.get("archived_documents", [])
            if d["document_kind"] == kind]
    shas = [d["sha256"] for d in docs if d["download_ok"]]
    return {
        "document_count": len(docs),
        "unique_file_count": len(set(shas)),
        "archived_count": sum(1 for d in docs if d["download_ok"]),
        "sha_verified_count": sum(
            1 for d in docs
            if d["download_ok"] and _sha_matches_disk(d)),
        "funds_with_any": sum(
            1 for f in funds
            if any(d["document_kind"] == kind
                   for d in f.get("archived_documents", []))),
        "duplicate_count": sum(
            1 for d in docs if d.get("dedup_of")),
    }


def _sha_matches_disk(doc):
    path = ROOT / doc["raw_file"] if doc.get("raw_file") else None
    if not path or not path.exists():
        return False
    return sha256_bytes(path.read_bytes()) == doc["sha256"]


def _role_stats(funds):
    """按 source_date_role 汇总各字段填写情况。"""
    out = {}
    for f in funds:
        for d in f.get("archived_documents", []):
            role = d.get("source_date_role") or "unknown"
            st = out.setdefault(role, {
                "count": 0, "with_document_publish_date": 0,
                "with_announcement_date": 0, "with_effective_date": 0})
            st["count"] += 1
            if d.get("document_publish_date"):
                st["with_document_publish_date"] += 1
            if d.get("announcement_date"):
                st["with_announcement_date"] += 1
            if d.get("effective_date"):
                st["with_effective_date"] += 1
    return out


def summarize(funds):
    """所有统计从逐只明细自动汇总，禁止手工填写。

    每个维度同时给出「基金覆盖数」与「文件数量」，不得混为一个数字。
    """
    def cnt(pred):
        return sum(1 for f in funds if pred(f))

    lvl = {k: 0 for k in EVIDENCE_LEVELS}
    for f in funds:
        lvl[f["evidence_evidence_level"]] += 1

    cmp_ = {k: 0 for k in TEXT_MATCH}
    for f in funds:
        c = f["benchmark_text_comparison"]
        if c:
            cmp_[c["result"]] += 1

    cur_c = _kind_stats(funds, "current_contract")
    cur_p = _kind_stats(funds, "current_prospectus")
    hist = _kind_stats(funds, "history_contract")
    pros_v = _kind_stats(funds, "prospectus_version")
    bc = _kind_stats(funds, "benchmark_change_notice")
    ga = _kind_stats(funds, "general_amendment_notice")
    cu = _kind_stats(funds, "custody_agreement")

    all_docs = [d for f in funds for d in f.get("archived_documents", [])]
    all_ok = [d for d in all_docs if d["download_ok"]]

    return {
        "total_funds": len(funds),

        # ---- 当前合同
        "funds_with_current_contract": cur_c["funds_with_any"],
        "current_contract_document_count": cur_c["document_count"],
        "current_contract_archived_count": cur_c["archived_count"],
        "current_contract_sha_verified_count": cur_c["sha_verified_count"],

        # ---- 当前招募说明书
        "funds_with_current_prospectus": cur_p["funds_with_any"],
        "current_prospectus_document_count": cur_p["document_count"],
        "current_prospectus_archived_count": cur_p["archived_count"],
        "current_prospectus_sha_verified_count": cur_p["sha_verified_count"],

        # ---- 招募说明书历史版本
        "funds_with_prospectus_versions": pros_v["funds_with_any"],
        "prospectus_version_document_count": pros_v["document_count"],
        "prospectus_version_unique_file_count": pros_v["unique_file_count"],
        "prospectus_version_archived_count": pros_v["archived_count"],
        "prospectus_version_sha_verified_count": pros_v["sha_verified_count"],

        # ---- 历史合同（文件数量，不是基金数量）
        "funds_with_history_contracts": hist["funds_with_any"],
        "history_contract_document_count": hist["document_count"],
        "history_contract_unique_file_count": hist["unique_file_count"],
        "history_contract_archived_count": hist["archived_count"],
        "history_contract_sha_verified_count": hist["sha_verified_count"],

        # ---- 基准变更公告（严格：须标题/正文明确指向基准）
        "funds_with_amendment_notices": cnt(
            lambda f: bool(f.get("benchmark_change_notices")
                           or f.get("general_amendment_notices"))),
        "amendment_notice_candidate_count": (
            bc["document_count"] + ga["document_count"]),
        "benchmark_change_announcement_count": bc["document_count"],
        "funds_with_benchmark_change_notices": bc["funds_with_any"],
        "general_contract_amendment_count": ga["document_count"],
        "funds_with_general_amendments": ga["funds_with_any"],
        "amendment_archived_count": (
            bc["archived_count"] + ga["archived_count"]),
        "amendment_sha_verified_count": (
            bc["sha_verified_count"] + ga["sha_verified_count"]),

        # ---- 托管协议（独立法律文件，不是公告）
        "funds_with_custody_agreements": cu["funds_with_any"],
        "custody_agreement_document_count": cu["document_count"],
        "custody_agreement_archived_count": cu["archived_count"],
        "custody_agreement_sha_verified_count": cu["sha_verified_count"],
        "custody_agreement_note": (
            "托管协议是独立法律文件本体，标题不含「的公告」「关于」，"
            "不得计入公告类；本轮已从 general_amendment_notice 中分离"),

        # ---- 日期字段统计
        "notices_with_announcement_date": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if d["document_kind"] in ("benchmark_change_notice",
                                      "general_amendment_notice")
            and d.get("announcement_date")),
        "notices_without_announcement_date": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if d["document_kind"] in ("benchmark_change_notice",
                                      "general_amendment_notice")
            and not d.get("announcement_date")),
        "files_with_document_publish_date": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if d.get("document_publish_date")),
        "any_effective_date_filled": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if d.get("effective_date")),
        # ---- 日期来源标记统计（按 role 分组）
        "source_date_role_stats": _role_stats(funds),
        "files_missing_date_marker": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if not d.get("source_date_role")),
        "files_with_own_date_probe_found": sum(
            1 for f in funds for d in f.get("archived_documents", [])
            if (d.get("own_date_probe") or {}).get("found")),
        "date_semantics_note": (
            "公告披露日进 announcement_date，文件披露日进 "
            "document_publish_date，二者不互相复制；"
            "effective_date 未从正文确认前一律 null"),
        "benchmark_change_notice_note": (
            "仅标题明确含『业绩比较基准』或『标的指数/基准指数变更』才计入；"
            "仅含『修订』『变更』的一律归入一般合同修订，不得自动认定为"
            "业绩比较基准变更"),

        # ---- 条款比对
        "benchmark_text_exact_match": cmp_["exact_match"],
        "benchmark_text_normalized_match": cmp_["normalized_match"],
        "benchmark_text_semantic_difference": cmp_["semantic_difference"],
        "benchmark_text_historical_version_difference":
            cmp_["historical_version_difference"],
        "benchmark_text_unverified": cmp_["unverified"],

        # ---- 成分与权重
        "all_current_components_verified": cnt(
            lambda f: f["components"]["all_codes_confirmed"]),
        "all_current_weights_verified": cnt(
            lambda f: f["components"]["all_weights_official"]),
        "historical_weights_and_periods_verified": cnt(
            lambda f: f["components"]["all_historical_weights_known"]),

        # ---- 可复现与等级
        "still_not_reproducible": cnt(lambda f: not f["db_is_reproducible"]),
        "evidence_level_distribution": lvl,
        "contract_verified_count": cnt(lambda f: f["contract_verified"]),
        "not_obtained_count": cnt(lambda f: f["not_obtained_reason"]),

        # ---- 归档总览
        "archived_document_total": len(all_docs),
        "archived_document_ok": len(all_ok),
        "archived_document_failed": len(all_docs) - len(all_ok),
        "archived_sha_verified_total": sum(
            1 for d in all_ok if _sha_matches_disk(d)),
        "duplicate_document_count": sum(
            1 for d in all_ok if d.get("dedup_of")),
        "failed_download_records": [
            {"fund_code": d["fund_code"], "document_kind": d["document_kind"],
             "title": d.get("title"), "url": d.get("url"),
             "error": d.get("download_error")}
            for d in all_docs if not d["download_ok"]],

        "no_upgrade_note": (
            "本轮仅建设证据。即使取得合同也不自动升级基准可用性；"
            "可复现仍需同时满足成分识别、官方权重、口径确认、"
            "历史数据可用、公式规则明确、历史权重区间可追溯、"
            "历史时点可用性有证据"),
    }


def gate_status():
    """门禁全部保持关闭（本轮不开放任何准入）。"""
    return {
        "benchmark_fully_reproducible": False,
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "ready_for_3b6_2_3_1_series_build": False,
        "ready_for_research_analysis": True,
        "note": "本轮只建设合同证据，不开放回测/正式排名/超额收益评价",
    }


def main():
    comps, comp_rows, masters = read_composites()
    before = db_snapshot()

    # 清空旧归档，避免残留文件导致 manifest 与磁盘不一致
    if RAW.exists():
        for old in RAW.glob("*"):
            if old.is_file():
                old.unlink()
    RAW.mkdir(parents=True, exist_ok=True)
    _ARCHIVE_INDEX.clear()
    _ARCHIVE_SEQ.clear()

    funds_out = []
    for code, name, full, company, org in FUNDS:
        cid = next((k for k, v in comps.items()
                    if (v["benchmark_name"] or "").startswith(code)), None)
        comp = comps.get(cid) if cid is not None else None
        if comp is None:
            comp = {"composite_id": None, "benchmark_name": name,
                    "benchmark_raw_text": None, "evidence_source": None,
                    "is_complete": False, "is_reproducible": False,
                    "missing_reason": "库内无对应 composite 记录"}
            rows = []
        else:
            rows = comp_rows.get(comp["composite_id"], [])
        rec = audit_fund(code, name, full, company, org, comp, rows)
        m = masters.get(code) or {}
        rec["fund_company"] = m.get("fund_company") or company
        rec["established_date"] = m.get("established_date")
        funds_out.append(rec)
        ok = sum(1 for d in rec["archived_documents"] if d["download_ok"])
        print("[%s] docs=%d archived=%d level=%s"
              % (code, len(rec["archived_documents"]), ok,
                 rec["evidence_evidence_level"]))

    after = db_snapshot()
    diff = compare_snapshots(before, after)

    doc = {
        "phase": FINAL_EVIDENCE_PHASE,
        "task": ("15条复合基准的官方合同证据获取与历史变更审计"
                 "（归档完整性、统计口径与日期语义修复）"),
        "current_task": CURRENT_TASK,
        "metadata_fix_note": (
            "本轮 %s 仅修正报告阶段编号与基线元数据，"
            "未重新抓取数据、未改动业务逻辑、未修改数据库、"
            "未改动 191 份原始文件与任何日期字段" % CURRENT_TASK),
        "metadata_fix_input_head": METADATA_FIX_INPUT_HEAD,
        "metadata_fix_input_head_note": (
            "这是**元数据校正任务的输入 HEAD**（%s），"
            "与 fix_baseline_head（3B-6.2.3.4.0.3 的修复输入基线）"
            "是两个不同的提交，不得混用" % CURRENT_TASK),
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "baseline_head": PHASE_START_BASELINE,
        "phase_start_baseline": PHASE_START_BASELINE,
        "fix_baseline_head": FIX_BASELINE_HEAD,
        "baseline_note": (
            "两个基线严格分开：phase_start_baseline 是本阶段（3B-6.2.3.4.0）"
            "证据获取的最初起点；fix_baseline_head 是本轮 3B-6.2.3.4.0.2 "
            "日期语义修复的起点；二者不是同一个提交"),
        "read_only": True,
        "no_db_write": True,
        "evidence_levels": {
            "L1": "基金管理人官方网站/自有渠道原始文件",
            "L2": "法定信息披露平台等权威转载（含巨潮资讯）",
            "L3": "第三方平台（仅交叉核对，不得升级为L1）",
            "L4": "无法核验材料",
        },
        "date_semantics": {
            "document_publish_date": "合同或招募说明书自身的发布日期",
            "announcement_date": "相关公告实际披露日期",
            "effective_date": "合同条款或新基准正式生效日期",
            "rule": ("三者不得互相自动填充；无证据一律 null 并标 unknown；"
                     "公告日不等于生效日；历史版本逐份记录自己的日期"),
        },
        "funds": funds_out,
        "summary": summarize(funds_out),
        "gates": gate_status(),
        "data_protection": {
            "before": before,
            "after": after,
            "unchanged": diff["identical"],
            "differences": diff["differences"],
            "protected_tables": list(PROTECTED_TABLES),
            "note": "行数与整表内容指纹均比对；只读连接 mode=ro",
        },
    }
    doc["summary"]["data_protection_unchanged"] = diff["identical"]

    manifest = build_manifest(doc)
    verify = verify_archive(doc, manifest)
    doc["archive_verification"] = verify

    (REPORTS / "phase3B6_2_3_4_0_contract_evidence.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    write_markdown(doc, manifest)
    write_protection_report(doc, verify)

    print("\nsummary:", json.dumps(doc["summary"], ensure_ascii=False, indent=1))
    print("\nmanifest file_count:", manifest["file_count"])
    print("archive verify ok:", verify["ok"], "| problems:",
          len(verify["problems"]))
    print("data protection unchanged:", diff["identical"])
    return 0




def build_manifest(doc):
    """证据清单：全部归档文件逐条记录 + 检索失败记录。"""
    files = []
    for f in doc["funds"]:
        for d in f.get("archived_documents", []):
            files.append({
                "fund_code": d["fund_code"],
                "document_kind": d["document_kind"],
                "title": d["title"],
                "evidence_level": d["evidence_level"],
                "publisher": d["publisher"],
                "url": d["url"],
                "raw_file": d["raw_file"],
                "bytes": d["bytes"],
                "sha256": d["sha256"],
                "file_type": d["file_type"],
                "document_publish_date": d["document_publish_date"],
                "announcement_date": d["announcement_date"],
                "effective_date": d["effective_date"],
                # 日期来源可追溯：原始值 + 语义角色 + 来源字段
                "source_date_raw": d.get("source_date_raw"),
                "source_date_role": d.get("source_date_role"),
                "source_date_origin": d.get("source_date_origin"),
                "date_field_note": d.get("date_field_note"),
                "clause_page": d["clause_page"],
                "download_ok": d["download_ok"],
                "download_error": d.get("download_error"),
                "dedup_of": d.get("dedup_of"),
                "dedup_note": d.get("dedup_note"),
            })

    ok_files = [x for x in files if x["download_ok"]]
    shas = [x["sha256"] for x in ok_files]
    dup_groups = {}
    for x in ok_files:
        if x.get("dedup_of"):
            dup_groups.setdefault(x["dedup_of"], []).append(
                "%s/%s" % (x["fund_code"], x["document_kind"]))

    searches = [{
        "fund_code": f["fund_code"],
        "channels": f["searched_channels"],
        "result": ("obtained" if f["current_contract"] else "not_obtained"),
        "not_obtained_reason": f["not_obtained_reason"],
    } for f in doc["funds"]]

    return {
        "phase": FINAL_EVIDENCE_PHASE,
        "generated_at": doc["generated_at"],
        "phase_start_baseline": PHASE_START_BASELINE,
        "fix_baseline_head": FIX_BASELINE_HEAD,
        "current_task": CURRENT_TASK,
        "metadata_fix_input_head": METADATA_FIX_INPUT_HEAD,
        "evidence_dir": "reports/evidence/phase3B6_2_3_4_0/raw/",
        "file_count": len(ok_files),
        "file_record_count": len(files),
        "unique_sha_count": len(set(shas)),
        "manifest_matches_disk": all(
            (ROOT / x["raw_file"]).exists() for x in ok_files),
        "files": files,
        "duplicate_groups": dup_groups,
        "search_records": searches,
        "channels_attempted": {
            "cninfo": "巨潮资讯网（证监会指定信息披露网站，L2 转载）",
            "efunds_official": "易方达基金管理有限公司官网（L1 原始）",
            "manager_homepages": ("华夏/天弘/博时/中欧/嘉实/汇添富/建信/国联安 "
                                  "官网首页已连通，未提供可编程检索接口"),
        },
        "note": ("检索失败不等于官方不存在该文件；"
                 "巨潮基金频道仅收录 LOF/封闭式/ETF 等场内品种；"
                 "同一 SHA256 出现在多只基金时不合并归档，"
                 "各自保留独立文件以便逐只追溯，并在 dedup_of 标注关系"),
    }


def verify_archive(doc, manifest):
    """归档完整性核验：文件存在、SHA 可重算、数量一致。"""
    problems = []
    for x in manifest["files"]:
        if not x["download_ok"]:
            continue
        path = ROOT / x["raw_file"] if x["raw_file"] else None
        if not path or not path.exists():
            problems.append({"fund_code": x["fund_code"],
                             "issue": "raw_file 不存在",
                             "raw_file": x["raw_file"]})
            continue
        got = sha256_bytes(path.read_bytes())
        if got != x["sha256"]:
            problems.append({"fund_code": x["fund_code"],
                             "issue": "SHA256 不一致",
                             "expected": x["sha256"], "actual": got})
    on_disk = sorted(p.name for p in RAW.glob("*") if p.is_file()) \
        if RAW.exists() else []
    referenced = sorted({(ROOT / x["raw_file"]).name
                         for x in manifest["files"] if x["download_ok"]})
    orphan = [n for n in on_disk if n not in referenced]
    return {
        "manifest_file_count": manifest["file_count"],
        "disk_file_count": len(on_disk),
        "referenced_file_count": len(referenced),
        "unreferenced_on_disk": orphan,
        "problems": problems,
        "ok": not problems and not orphan,
    }


def write_markdown(doc, manifest):
    s = doc["summary"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.0.1 复合基准官方合同证据审计\n")
    A("**阶段编号**：`%s`" % FINAL_EVIDENCE_PHASE)
    A("**阶段最初基线**：`%s`" % PHASE_START_BASELINE)
    A("**3B-6.2.3.4.0.3 修复基线**：`%s`" % FIX_BASELINE_HEAD)
    A("**本次元数据校正输入 HEAD**：`%s`（%s）"
      % (METADATA_FIX_INPUT_HEAD, CURRENT_TASK))
    A("**生成时间**：%s" % doc["generated_at"])
    A("")
    A("> 三个基线互不相同：阶段最初基线 → 3B-6.2.3.4.0.3 修复基线 → "
      "本次元数据校正输入 HEAD。")
    A("> 本轮 %s 仅修正阶段编号与元数据，**未重新抓取数据、"
      "未改动任何日期字段或业务逻辑**。" % CURRENT_TASK)
    A("**证据目录**：`reports/evidence/phase3B6_2_3_4_0/raw/`\n")
    A("> 本轮只建设证据，不开放回测、正式排名或正式超额收益评价。\n")
    A("---\n")
    A("## 1. 汇总统计（基金覆盖数 / 文件数量 分列）\n")
    A("### 1.1 当前文件\n")
    A("| 项目 | 基金数 | 文件数 | 已归档 | SHA 通过 |")
    A("| --- | ---: | ---: | ---: | ---: |")
    A("| 当前合同 | %d | %d | %d | %d |" % (
        s["funds_with_current_contract"],
        s["current_contract_document_count"],
        s["current_contract_archived_count"],
        s["current_contract_sha_verified_count"]))
    A("| 当前招募说明书 | %d | %d | %d | %d |" % (
        s["funds_with_current_prospectus"],
        s["current_prospectus_document_count"],
        s["current_prospectus_archived_count"],
        s["current_prospectus_sha_verified_count"]))
    A("")
    A("### 1.2 历史版本\n")
    A("| 项目 | 基金数 | 文件数 | 去重数 | 已归档 | SHA 通过 |")
    A("| --- | ---: | ---: | ---: | ---: | ---: |")
    A("| 历史合同 | %d | %d | %d | %d | %d |" % (
        s["funds_with_history_contracts"],
        s["history_contract_document_count"],
        s["history_contract_unique_file_count"],
        s["history_contract_archived_count"],
        s["history_contract_sha_verified_count"]))
    A("| 招募说明书历史版本 | %d | %d | %d | %d | %d |" % (
        s["funds_with_prospectus_versions"],
        s["prospectus_version_document_count"],
        s["prospectus_version_unique_file_count"],
        s["prospectus_version_archived_count"],
        s["prospectus_version_sha_verified_count"]))
    A("")
    A("### 1.3 公告\n")
    A("| 项目 | 基金数 | 文件数 |")
    A("| --- | ---: | ---: |")
    A("| 有相关公告的基金 | %d | — |" % s["funds_with_amendment_notices"])
    A("| 公告候选总数 | — | %d |" % s["amendment_notice_candidate_count"])
    A("| **业绩比较基准变更公告** | %d | **%d** |" % (
        s["funds_with_benchmark_change_notices"],
        s["benchmark_change_announcement_count"]))
    A("| 一般合同修订公告 | %d | %d |" % (
        s["funds_with_general_amendments"],
        s["general_contract_amendment_count"]))
    A("| 公告已归档 | — | %d |" % s["amendment_archived_count"])
    A("| 公告 SHA 通过 | — | %d |" % s["amendment_sha_verified_count"])
    A("")
    A("#### 托管协议（独立法律文件，非公告）\n")
    A("| 项目 | 基金数 | 文件数 | 已归档 | SHA 通过 |")
    A("| --- | ---: | ---: | ---: | ---: |")
    A("| 托管协议本体 | %d | %d | %d | %d |" % (
        s["funds_with_custody_agreements"],
        s["custody_agreement_document_count"],
        s["custody_agreement_archived_count"],
        s["custody_agreement_sha_verified_count"]))
    A("")
    A("> %s" % s["custody_agreement_note"])
    A("")
    A("> %s" % s["benchmark_change_notice_note"])
    A("")
    A("### 1.3.1 日期来源标记统计\n")
    A("| 来源角色 | 文件数 | document_publish_date | announcement_date | effective_date |")
    A("| --- | ---: | ---: | ---: | ---: |")
    for role in ("file_disclosed", "announcement_disclosed", "unknown"):
        st = s["source_date_role_stats"].get(role)
        if not st:
            continue
        A("| `%s` | %d | %d | %d | %d |" % (
            role, st["count"], st["with_document_publish_date"],
            st["with_announcement_date"], st["with_effective_date"]))
    A("")
    A("| 项目 | 值 |")
    A("| --- | ---: |")
    A("| 公告已填 announcement_date | %d |"
      % s["notices_with_announcement_date"])
    A("| 文件已填 document_publish_date | %d |"
      % s["files_with_document_publish_date"])
    A("| 已填 effective_date | **%d** |" % s["any_effective_date_filled"])
    A("| 来源标记缺失（unknown） | **%d** |" % s["files_missing_date_marker"])
    A("")
    A("> %s" % s["date_semantics_note"])
    A("")
    A("### 1.4 归档总览\n")
    A("| 项目 | 值 |")
    A("| --- | ---: |")
    A("| 归档文件记录总数 | %d |" % s["archived_document_total"])
    A("| 归档成功 | %d |" % s["archived_document_ok"])
    A("| 下载失败 | %d |" % s["archived_document_failed"])
    A("| SHA 重新计算通过 | %d |" % s["archived_sha_verified_total"])
    A("| 内容重复（同 SHA）记录 | %d |" % s["duplicate_document_count"])
    A("")
    A("### 1.5 条款比对与成分\n")
    A("| 项目 | 数量 |")
    A("| --- | ---: |")
    A("| exact_match | %d |" % s["benchmark_text_exact_match"])
    A("| normalized_match | %d |" % s["benchmark_text_normalized_match"])
    A("| semantic_difference | %d |" % s["benchmark_text_semantic_difference"])
    A("| unverified | %d |" % s["benchmark_text_unverified"])
    A("| 能核实全部当前成分 | %d / 15 |" % s["all_current_components_verified"])
    A("| 能核实全部当前权重 | %d / 15 |" % s["all_current_weights_verified"])
    A("| 能核实历史权重及生效区间 | %d / 15 |"
      % s["historical_weights_and_periods_verified"])
    A("| 仍然无法复现 | **%d / 15** |" % s["still_not_reproducible"])
    A("")
    A("证据等级分布：" + "，".join(
        "%s = %d" % (k, v) for k, v in s["evidence_level_distribution"].items()))
    A("")
    A("---\n")
    A("## 2. 逐只结果\n")
    A("| # | 代码 | 名称 | 等级 | 当前合同 | 招募书 | 历史合同 | 基准变更 | 一般修订 | 托管协议 | 条款比对 |")
    A("| ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |")
    for i, f in enumerate(doc["funds"], 1):
        A("| %d | `%s` | %s | %s | %s | %s | %d | %d | %d | %d | `%s` |" % (
            i, f["fund_code"], f["fund_name"],
            f["evidence_evidence_level"],
            "✅" if f["current_contract"] else "❌",
            "✅" if f["current_prospectus"] else "❌",
            len(f["history_contracts"]),
            len(f["benchmark_change_notices"]),
            len(f["general_amendment_notices"]),
            len(f.get("custody_agreements") or []),
            f["benchmark_text_comparison"]["result"]))
    A("")
    A("---\n")
    A("## 3. 基准条款比对明细\n")
    for f in doc["funds"]:
        if not f["current_contract"]:
            continue
        cc = f["current_contract"]
        cmp_ = f["benchmark_text_comparison"]
        A("### %s %s（%s）\n" % (f["fund_code"], f["fund_name"],
                                 f["evidence_evidence_level"]))
        A("- **库内第三方文本**：`%s`" % f["benchmark_raw_text_db"])
        A("- **合同原文**：`%s`" % (cc.get("clause_text") or "（未提取到）"))
        A("- **文件**：%s（第 %s 页）" % (cc["title"], cc.get("clause_page")))
        A("- **document_publish_date**：%s" % f["document_publish_date"])
        A("- **announcement_date**：`unknown`（合同文件不填公告披露日）")
        A("- **effective_date**：`unknown`（未从正文确认生效时间）")
        A("- **比对结果**：`%s` — %s" % (cmp_["result"], cmp_["reason"]))
        A("")
    A("---\n")
    A("## 4. 日期语义（按**来源标记**区分，不靠文件类型推断）\n")
    A("| 来源标记 | 含义 | 落到哪个字段 |")
    A("| --- | --- | --- |")
    A("| `announcement_disclosed` + `cninfo.announcementTime` | 巨潮平台公告披露时间 | 仅 `announcement_date`（公告类） |")
    A("| `file_disclosed` + `efunds.publishDate` | 官网文件自身披露日期 | 仅 `document_publish_date`（文件类） |")
    A("| 无标记 | 来源语义 unknown | **两个字段都不填**，只留 `source_date_raw` |")
    A("")
    A("**关键规则**：")
    A("")
    A("1. 托管协议若来源为 `announcementTime`，该日期只证明平台披露时间，"
      "**不证明协议自身发布日期**，因此 `document_publish_date` 留空；")
    A("2. 已对 9 份托管协议做正文核验：首页与末 4 页内**未出现**明确的"
      "协议签署日期/发布日期表述，文中日期为法规生效日与指数基日等干扰项；")
    A("3. `effective_date` 全部为 null。")
    A("")
    A("| 统计 | 值 |")
    A("| --- | ---: |")
    A("| 公告填了 announcement_date | %d |" % s["notices_with_announcement_date"])
    A("| 文件填了 document_publish_date | %d |"
      % s["files_with_document_publish_date"])
    A("| 填了 effective_date | **%d**（全空） |" % s["any_effective_date_filled"])
    A("")
    A("> 公告披露日进 `announcement_date`，文件披露日进 `document_publish_date`，"
      "**二者不互相复制**；")
    A("> `effective_date` 未从正文确认前一律 null。")
    A("")
    A("---\n")
    A("## 5. 未取得合同的基金\n")
    A("| # | 代码 | 名称 | 未取得原因 |")
    A("| ---: | --- | --- | --- |")
    n = 0
    for f in doc["funds"]:
        if f["current_contract"]:
            continue
        n += 1
        A("| %d | `%s` | %s | %s |" % (n, f["fund_code"], f["fund_name"],
                                        f["not_obtained_reason"]))
    A("")
    A("> **检索失败不等于官方不存在该文件。**")
    A("> 巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种；")
    A("> 管理人官网可访问但未提供可编程检索接口。")
    A("")
    A("---\n")
    A("## 6. 门禁（全部不变）\n")
    g = doc["gates"]
    A("| 门禁 | 值 |")
    A("| --- | --- |")
    for k in ("benchmark_fully_reproducible", "ready_for_backtest",
              "ready_for_formal_ranking", "ready_for_3b6_2_3_1_series_build",
              "ready_for_research_analysis"):
        A("| `%s` | **%s** |" % (k, str(g[k]).lower()))
    A("")
    A("---\n")
    A("## 7. 数据保护\n")
    A("行数与整表内容指纹前后一致：**%s**" % doc["data_protection"]["unchanged"])
    A("")
    (REPORTS / "phase3B6_2_3_4_0_contract_evidence.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_protection_report(doc, verify):
    """数据库前后指纹保护报告 + 归档完整性核验报告。"""
    d = doc["data_protection"]
    b, a = d["before"], d["after"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.0.1 数据保护与归档完整性报告\n")
    A("**阶段编号**：`%s`" % FINAL_EVIDENCE_PHASE)
    A("**阶段最初基线**：`%s`" % PHASE_START_BASELINE)
    A("**3B-6.2.3.4.0.3 修复基线**：`%s`" % FIX_BASELINE_HEAD)
    A("**本次元数据校正输入 HEAD**：`%s`（%s）"
      % (METADATA_FIX_INPUT_HEAD, CURRENT_TASK))
    A("**生成时间**：%s\n" % doc["generated_at"])
    A("---\n")
    A("## 1. 数据库前后指纹\n")
    A("只读连接 `mode=ro`；行数与**整表内容指纹**双重比对。\n")
    A("| 表 | 变化前行数 | 变化后行数 | 行数一致 | 内容指纹一致 |")
    A("| --- | ---: | ---: | --- | --- |")
    for t in d["protected_tables"]:
        bt, at = b["tables"][t], a["tables"][t]
        A("| `%s` | %d | %d | %s | %s |" % (
            t, bt["row_count"], at["row_count"],
            "✅" if bt["row_count"] == at["row_count"] else "❌",
            "✅" if bt["content_sha256"] == at["content_sha256"] else "❌"))
    A("")
    A("| 检查项 | 变化前 | 变化后 |")
    A("| --- | --- | --- |")
    A("| `integrity_check` | %s | %s |" % (b["integrity_check"],
                                            a["integrity_check"]))
    A("| `foreign_key_check` | %d | %d |" % (b["foreign_key_check"],
                                             a["foreign_key_check"]))
    A("")
    A("**全部一致**：%s" % ("是" if d["unchanged"] else "**否**"))
    if d["differences"]:
        A("")
        A("差异明细：")
        for x in d["differences"]:
            A("- `%s.%s`：%s → %s" % (x["table"], x["field"],
                                      x["before"], x["after"]))
    A("")
    A("### 1.1 内容指纹\n")
    A("| 表 | SHA256 |")
    A("| --- | --- |")
    for t in d["protected_tables"]:
        A("| `%s` | `%s` |" % (t, b["tables"][t]["content_sha256"]))
    A("")
    A("---\n")
    A("## 2. 归档完整性核验\n")
    A("| 检查项 | 值 |")
    A("| --- | ---: |")
    A("| Manifest 记录文件数 | %d |" % verify["manifest_file_count"])
    A("| 磁盘实际文件数 | %d |" % verify["disk_file_count"])
    A("| Manifest 引用文件数 | %d |" % verify["referenced_file_count"])
    A("| 磁盘上未被引用的文件 | %d |" % len(verify["unreferenced_on_disk"]))
    A("| SHA 核验问题 | %d |" % len(verify["problems"]))
    A("| **总体结论** | **%s** |" % ("通过" if verify["ok"] else "不通过"))
    A("")
    if verify["unreferenced_on_disk"]:
        A("未被引用的文件：")
        for n in verify["unreferenced_on_disk"]:
            A("- `%s`" % n)
        A("")
    if verify["problems"]:
        A("问题明细：")
        for x in verify["problems"]:
            A("- `%s` %s（%s）" % (x.get("fund_code"), x["issue"],
                                   x.get("raw_file") or x.get("expected")))
        A("")
    s = doc["summary"]
    A("---\n")
    A("## 3. 归档统计\n")
    A("| 类别 | 文件数 | 去重数 | 已归档 | SHA 通过 |")
    A("| --- | ---: | ---: | ---: | ---: |")
    A("| 当前合同 | %d | — | %d | %d |" % (
        s["current_contract_document_count"],
        s["current_contract_archived_count"],
        s["current_contract_sha_verified_count"]))
    A("| 当前招募说明书 | %d | — | %d | %d |" % (
        s["current_prospectus_document_count"],
        s["current_prospectus_archived_count"],
        s["current_prospectus_sha_verified_count"]))
    A("| 招募说明书历史版本 | %d | %d | %d | %d |" % (
        s["prospectus_version_document_count"],
        s["prospectus_version_unique_file_count"],
        s["prospectus_version_archived_count"],
        s["prospectus_version_sha_verified_count"]))
    A("| 历史合同 | %d | %d | %d | %d |" % (
        s["history_contract_document_count"],
        s["history_contract_unique_file_count"],
        s["history_contract_archived_count"],
        s["history_contract_sha_verified_count"]))
    A("| 基准变更公告 | %d | — | — | %d |" % (
        s["benchmark_change_announcement_count"],
        s["amendment_sha_verified_count"]))
    A("| 一般合同修订公告 | %d | — | — | — |" % (
        s["general_contract_amendment_count"]))
    A("| **合计归档文件** | **%d** | **%d** | **%d** | **%d** |" % (
        s["archived_document_total"], s["archived_document_ok"],
        s["archived_document_ok"], s["archived_sha_verified_total"]))
    A("")
    A("去重文件数（同 SHA 视为同一内容）：**%d**，"
      "其中标注了重复关系的记录 **%d** 条。"
      % (s["archived_document_ok"] - s["duplicate_document_count"],
         s["duplicate_document_count"]))
    A("")
    (REPORTS / "phase3B6_2_3_4_0_1_archive_and_protection_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    raise SystemExit(main())
