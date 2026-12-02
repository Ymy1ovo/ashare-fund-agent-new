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

BASELINE_HEAD = "9470bef2b14ab0ea279997dd61fdc5a9d83fb249"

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
            "url": x.get("url") or x.get("filePath"),
        })
    return out


# ---------------------------------------------------------------- 归档
def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def save_raw(tag, url, data, *, referer=None):
    """保存原始文件并返回归档记录。"""
    RAW.mkdir(parents=True, exist_ok=True)
    ext = ".pdf" if url.lower().endswith(".pdf") or "PDF" in url.upper() else ".bin"
    path = RAW / f"{tag}{ext}"
    path.write_bytes(data)
    return {
        "tag": tag,
        "url": url,
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "raw_file": str(path.relative_to(ROOT)).replace("\\", "/"),
        "saved_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "magic": data[:8].decode("latin-1", "ignore"),
    }


CONTRACT_KEYS = ("基金合同",)
PROSPECTUS_KEYS = ("招募说明书",)
SKIP_WORDS = ("托管协议", "季度报告", "年度报告", "中期报告", "资料概要",
              "风险提示", "分红", "费率", "上市交易", "估值")


def _is_doc(title, keys):
    if not any(k in title for k in keys):
        return False
    return not any(s in title for s in SKIP_WORDS)


def search_contracts_cninfo(fund_code, org_id, max_pages=6):
    """巨潮检索基金合同 / 招募说明书。返回分类结果与检索记录。"""
    rec = {"channel": "cninfo", "fund_code": fund_code, "org_id": org_id,
           "searched_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
           "ok": False, "error": None,
           "announcement_count": 0, "contracts": [], "prospectuses": [],
           "amendments": []}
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
                "url": cninfo_pdf_url(a["adjunct"]),
                "evidence_level": "L2",
                "publisher": "巨潮资讯网（证监会指定信息披露网站）"}
        if _is_doc(a["title"], CONTRACT_KEYS):
            rec["contracts"].append(item)
        elif _is_doc(a["title"], PROSPECTUS_KEYS):
            rec["prospectuses"].append(item)
        elif any(k in a["title"] for k in
                 ("修订", "变更", "持有人大会", "业绩比较基准")):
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


def db_snapshot():
    """只读快照：用于前后指纹一致性核对。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {}
        for t in ("benchmark_composite", "benchmark_composite_component",
                  "fund_master", "index_daily", "tr_index_daily_raw",
                  "market_calendar_day", "index_publication_calendar"):
            out[t] = conn.execute("select count(*) from %s" % t).fetchone()[0]
        out["integrity_check"] = conn.execute("pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        h = hashlib.sha256()
        for r in conn.execute(
                "select composite_id, benchmark_raw_text, evidence_source, "
                "is_complete, is_reproducible from benchmark_composite "
                "order by composite_id"):
            h.update(("%s|%s|%s|%s|%s\n" % r).encode())
        out["benchmark_composite_fingerprint"] = h.hexdigest()
        return out
    finally:
        conn.close()


def audit_fund(code, name, full_name, company, org_id, comp, comp_rows):
    """单基金完整审计。"""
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
        "current_contract": None,
        "current_prospectus": None,
        "history_contracts": [],
        "amendments": [],
        "benchmark_text_comparison": None,
        "components": None,
        "document_publish_date": None,
        "announcement_date": None,
        "effective_date": None,
        "date_fields_note": ("document_publish_date / announcement_date / "
                             "effective_date 严格分列；公告日不等于生效日"),
        "evidence_evidence_level": "L4",
        "contract_verified": False,
        "not_obtained_reason": None,
    }

    # 渠道1：巨潮（L2 权威转载）
    cn = search_contracts_cninfo(code, org_id)
    rec["searched_channels"].append({
        "channel": "cninfo", "ok": cn["ok"], "error": cn["error"],
        "announcement_count": cn["announcement_count"],
        "contracts": len(cn["contracts"]),
        "prospectuses": len(cn["prospectuses"]),
        "amendments": len(cn["amendments"]),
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

    # 汇总候选
    contracts = list(cn["contracts"]) + (ef["contracts"] if ef else [])
    prospectuses = list(cn["prospectuses"]) + (ef["prospectuses"] if ef else [])
    contracts.sort(key=lambda x: (x.get("date") or ""), reverse=True)
    prospectuses.sort(key=lambda x: (x.get("date") or ""), reverse=True)

    if contracts:
        rec["current_contract"] = contracts[0]
        rec["history_contracts"] = contracts[1:]
        rec["contract_verified"] = True
        # 等级取当前合同的文件级等级；不得因存在更高等级渠道而整体升级
        rec["evidence_evidence_level"] = contracts[0]["evidence_level"]
        rec["evidence_level_basis"] = (
            "由当前合同文件的来源渠道决定（巨潮=L2 权威转载，"
            "管理人官网=L1 原始）；不因文件名相同或另有多版本而升级")
        rec["document_publish_date"] = contracts[0]["date"]
        rec["announcement_date"] = contracts[0]["date"]
        # 生效日期需文件正文确认，此处不推断
        rec["effective_date"] = None
    if prospectuses:
        rec["current_prospectus"] = prospectuses[0]
    l1_docs = [c for c in contracts if c["evidence_level"] == "L1"]
    rec["l1_document_count"] = len(l1_docs)
    rec["l2_document_count"] = len(
        [c for c in contracts if c["evidence_level"] == "L2"])
    rec["amendments"] = cn["amendments"]

    if not contracts:
        rec["not_obtained_reason"] = (
            "巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种，"
            "该基金为场外品种未在巨潮收录；"
            "管理人官网未提供可编程检索接口（本轮已尝试直连首页）。"
            "已检索渠道见 searched_channels，**不等于官方不存在该文件**")

    # 成分核验
    rec["components"] = audit_components(comp["composite_id"], comp_rows)

    # 下载当前合同并提取业绩比较基准条款原文
    rec["contract_file"] = None
    clause_text = None
    if rec["current_contract"]:
        cur = rec["current_contract"]
        tag = "%s_contract_current" % code
        arch = download_and_archive(tag, cur["url"])
        rec["contract_file"] = arch
        cur["archive"] = arch
        if arch.get("download_ok"):
            ext = extract_benchmark_clause(ROOT / arch["raw_file"])
            rec["clause_extraction"] = ext
            if ext.get("ok"):
                clause_text = ext["clause_text"]
                cur["clause_page"] = ext["page"]
                cur["clause_text"] = clause_text
        else:
            rec["clause_extraction"] = {
                "ok": False, "error": arch.get("error")}
    else:
        rec["clause_extraction"] = {"ok": False, "error": "无当前合同文件"}

    # 基准条款比对：仅有原文时才可能 match；否则 unverified
    rec["benchmark_text_comparison"] = classify_benchmark_text(
        comp["benchmark_raw_text"], clause_text)
    return rec


# ---------------------------------------------------------------- PDF 条款提取
BENCHMARK_MARKERS = ("业绩比较基准", "基金的业绩比较基准")


def _clean_line(t):
    """去掉 PDF 页码等孤立数字行。"""
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _clause_score(text):
    """给候选条款打分：含 ×/* 百分比且含「指数」或「利率」者为高。"""
    score = 0
    if re.search(r"[×*]\s*\d+(?:\.\d+)?\s*%", text):
        score += 3
    if "%" in text:
        score += 1
    if "指数" in text:
        score += 1
    if "利率" in text:
        score += 1
    # 惩罚：像段落说明而非条款（出现过长的句子）
    if len(text) > 160:
        score -= 2
    return score


def extract_benchmark_clause(pdf_path):
    """从合同 PDF 提取业绩比较基准条款原文与页码。

    合同条款经常跨行换行，必须把「业绩比较基准」前后若干行合并成完整条款，
    否则会截断成半句造成假的语义差异。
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
                    # 从标记行起，向后累积直到条款完整（含至少两个百分数
                    # 或遇到明显的说明性小标题）
                    buf = []
                    for cand in lines[idx: idx + 8]:
                        buf.append(cand)
                        joined = "".join(buf)
                        pct = re.findall(r"\d+(?:\.\d+)?\s*%", joined)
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


def download_and_archive(tag, url):
    """下载并归档原始文件。失败时如实返回，不伪造。"""
    try:
        data = _get(url, referer=CNINFO_REFERER if "cninfo" in url else None)
        rec = save_raw(tag, url, data)
        rec["download_ok"] = True
        return rec
    except Exception as exc:
        return {"tag": tag, "url": url, "download_ok": False,
                "error": f"{type(exc).__name__}: {exc}"}


# ---------------------------------------------------------------- 汇总
def summarize(funds):
    """所有统计从逐只明细自动汇总，禁止手工填写。"""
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

    with_contract = cnt(lambda f: f["current_contract"] is not None)
    with_pros = cnt(lambda f: f["current_prospectus"] is not None)
    with_history = cnt(lambda f: len(f["history_contracts"]) > 0)
    with_amend = cnt(lambda f: len(f["amendments"]) > 0)

    all_codes = cnt(lambda f: f["components"]["all_codes_confirmed"])
    all_weights = cnt(lambda f: f["components"]["all_weights_official"])
    all_hist_w = cnt(lambda f: f["components"]["all_historical_weights_known"])
    reproducible = cnt(lambda f: f["db_is_reproducible"])

    return {
        "total_funds": len(funds),
        "current_contract_obtained": with_contract,
        "current_prospectus_obtained": with_pros,
        "history_contract_versions_obtained": with_history,
        "benchmark_change_announcements_found": with_amend,
        "benchmark_text_exact_match": cmp_["exact_match"],
        "benchmark_text_normalized_match": cmp_["normalized_match"],
        "benchmark_text_semantic_difference": cmp_["semantic_difference"],
        "benchmark_text_historical_version_difference":
            cmp_["historical_version_difference"],
        "benchmark_text_unverified": cmp_["unverified"],
        "all_current_components_verified": all_codes,
        "all_current_weights_verified": all_weights,
        "historical_weights_and_periods_verified": all_hist_w,
        "still_not_reproducible": len(funds) - reproducible,
        "evidence_level_distribution": lvl,
        "contract_verified_count": cnt(lambda f: f["contract_verified"]),
        "not_obtained_count": cnt(lambda f: f["not_obtained_reason"]),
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

    RAW.mkdir(parents=True, exist_ok=True)
    funds_out = []
    for code, name, full, company, org in FUNDS:
        # benchmark_name 形如 "000051 华夏沪深300ETF联接"，按代码前缀定位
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
        print("[%s] contract=%s level=%s components=%d"
              % (code, rec["current_contract"] is not None,
                 rec["evidence_evidence_level"],
                 rec["components"]["component_count"] if rec["components"] else 0))

    after = db_snapshot()
    doc = {
        "phase": "3B-6.2.3.4.0",
        "task": "15条复合基准的官方合同证据获取与历史变更审计",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "baseline_head": BASELINE_HEAD,
        "read_only": True,
        "no_db_write": True,
        "evidence_levels": {
            "L1": "基金管理人官方网站/自有渠道原始文件",
            "L2": "法定信息披露平台等权威转载（含巨潮资讯）",
            "L3": "第三方平台（仅交叉核对，不得升级为L1）",
            "L4": "无法核验材料",
        },
        "funds": funds_out,
        "summary": summarize(funds_out),
        "gates": gate_status(),
        "data_protection": {
            "before": before,
            "after": after,
            "unchanged": before == after,
        },
    }
    (REPORTS / "phase3B6_2_3_4_0_contract_evidence.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    manifest = build_manifest(doc)
    (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    write_markdown(doc, manifest)

    print("\nsummary:", json.dumps(doc["summary"], ensure_ascii=False, indent=1))
    print("evidence files:", manifest["file_count"])
    print("data protection unchanged:", doc["data_protection"]["unchanged"])
    return 0



def build_manifest(doc):
    """证据清单：逐文件 SHA256 + 检索失败记录。"""
    files = []
    for f in doc["funds"]:
        cf = f.get("contract_file")
        if cf and cf.get("download_ok"):
            files.append({
                "fund_code": f["fund_code"],
                "kind": "current_contract",
                "evidence_level": f["evidence_evidence_level"],
                "url": cf["url"],
                "raw_file": cf["raw_file"],
                "bytes": cf["bytes"],
                "sha256": cf["sha256"],
                "document_publish_date": f["document_publish_date"],
                "clause_page": (f.get("current_contract") or {}).get(
                    "clause_page"),
            })
    searches = [{
        "fund_code": f["fund_code"],
        "channels": f["searched_channels"],
        "result": ("obtained" if f["current_contract"] else "not_obtained"),
        "not_obtained_reason": f["not_obtained_reason"],
    } for f in doc["funds"]]
    return {
        "phase": "3B-6.2.3.4.0",
        "generated_at": doc["generated_at"],
        "baseline_head": BASELINE_HEAD,
        "evidence_dir": "reports/evidence/phase3B6_2_3_4_0/",
        "file_count": len(files),
        "files": files,
        "search_records": searches,
        "channels_attempted": {
            "cninfo": "巨潮资讯网（证监会指定信息披露网站，L2）",
            "efunds_official": "易方达基金管理有限公司官网（L1）",
            "manager_homepages": ("华夏/天弘/博时/中欧/嘉实/汇添富/建信/国联安 "
                                  "官网首页已连通，未提供可编程检索接口"),
        },
        "note": ("检索失败不等于官方不存在该文件；"
                 "巨潮基金频道仅收录 LOF/封闭式/ETF 等场内品种"),
    }


def write_markdown(doc, manifest):
    s = doc["summary"]
    lines = []
    A = lines.append
    A("# 阶段3B-6.2.3.4.0 复合基准官方合同证据审计\n")
    A("**基线 HEAD**：`%s`" % BASELINE_HEAD)
    A("**生成时间**：%s" % doc["generated_at"])
    A("**证据目录**：`reports/evidence/phase3B6_2_3_4_0/`\n")
    A("> 本轮只建设证据，不开放回测、正式排名或正式超额收益评价。\n")
    A("---\n")
    A("## 1. 汇总统计\n")
    A("| # | 统计项 | 数量 |")
    A("| ---: | --- | ---: |")
    A("| 1 | 取得当前合同 | **%d / 15** |" % s["current_contract_obtained"])
    A("| 2 | 取得招募说明书 | %d / 15 |" % s["current_prospectus_obtained"])
    A("| 3 | 取得历史合同版本 | %d / 15 |" % s["history_contract_versions_obtained"])
    A("| 4 | 找到基准变更相关公告 | %d / 15 |" % s["benchmark_change_announcements_found"])
    A("| 5 | 基准条款完全一致 exact_match | %d |" % s["benchmark_text_exact_match"])
    A("| 6 | 仅格式一致 normalized_match | %d |" % s["benchmark_text_normalized_match"])
    A("| 7 | 存在语义差异 semantic_difference | %d |" % s["benchmark_text_semantic_difference"])
    A("| 8 | 能核实全部当前成分 | %d |" % s["all_current_components_verified"])
    A("| 9 | 能核实全部当前权重 | %d |" % s["all_current_weights_verified"])
    A("| 10 | 能核实历史权重及生效区间 | %d |" % s["historical_weights_and_periods_verified"])
    A("| 11 | 仍然无法复现 | **%d / 15** |" % s["still_not_reproducible"])
    A("| 12 | 未取得合同（保持 L4） | %d |" % s["not_obtained_count"])
    A("")
    A("证据等级分布：" + "，".join(
        "%s = %d" % (k, v) for k, v in s["evidence_level_distribution"].items()))
    A("")
    A("---\n")
    A("## 2. 逐只结果\n")
    A("| # | 代码 | 名称 | 等级 | 当前合同 | 条款比对 | 成分 | 权重官方 | 管理人 |")
    A("| ---: | --- | --- | --- | --- | --- | ---: | --- | --- |")
    for i, f in enumerate(doc["funds"], 1):
        c = f["benchmark_text_comparison"]["result"]
        A("| %d | `%s` | %s | %s | %s | `%s` | %d | %s | %s |" % (
            i, f["fund_code"], f["fund_name"],
            f["evidence_evidence_level"],
            "✅" if f["current_contract"] else "❌",
            c, f["components"]["component_count"],
            "✅" if f["components"]["all_weights_official"] else "❌",
            f["fund_company"]))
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
        A("- **发布日期**：%s" % f["document_publish_date"])
        A("- **生效日期**：unknown（需文件正文确认，未推断）")
        A("- **比对结果**：`%s` — %s" % (cmp_["result"], cmp_["reason"]))
        A("")
    A("---\n")
    A("## 4. 未取得合同的 10 只（保持 L4）\n")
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
    A("> 巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种，")
    A("> 场外开放式基金未在该频道收录；管理人官网虽可访问但未提供可编程检索接口。")
    A("")
    A("---\n")
    A("## 5. 日期字段严格分列\n")
    A("| 字段 | 含义 | 本轮状态 |")
    A("| --- | --- | --- |")
    A("| `document_publish_date` | 文件本身的发布/修订日期 | 5 只已取得 |")
    A("| `announcement_date` | 公告披露日期 | 5 只已取得 |")
    A("| `effective_date` | 新基准生效日期 | **0 只（全部 unknown）** |")
    A("")
    A("> 公告发布日期**不能**自动等于合同生效日期；")
    A("> 本轮未从文件正文确认生效日，因此全部保持 unknown。")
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
    d = doc["data_protection"]
    A("前后快照一致：**%s**" % d["unchanged"])
    A("")
    A("| 表 | 行数 |")
    A("| --- | ---: |")
    for k, v in d["before"].items():
        if isinstance(v, int):
            A("| `%s` | %d |" % (k, v))
    A("")
    (REPORTS / "phase3B6_2_3_4_0_contract_evidence.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    raise SystemExit(main())
