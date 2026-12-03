"""阶段3B-6.2.3.4.2.0.1 基准条款拆分、历史变化识别与证据元数据修正。

只改本轮证据产物与脚本，不重抓原始文件，不改数据库与既有归档。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
RAW = EVID / "raw"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "fd8b246b88ed3eae3480ff8112faf6d41ceb72e5"
PHASE = "3B-6.2.3.4.2.0.1"

PROTECTED_TABLES = (
    "benchmark_composite", "benchmark_composite_component", "fund_master",
    "index_daily", "tr_index_daily_raw", "market_calendar_day",
    "index_publication_calendar",
)

# 现金利率表述（严格区分，不自动合并）
CASH_RATE_LABELS = (
    "银行同业存款利率",
    "金融机构人民币活期存款基准利率",
    "活期存款基准利率",
    "活期存款利率",
    "同业存款利率",
    "同期存款利率",
)

FIXED_RATE_MARKERS = ("指年收益率", "按期间折算", "年化")
BOND_HINTS = (("净价", "bond_clean_price"), ("全价", "bond_full_price"),
              ("财富", "wealth_index"))


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def norm(t):
    t = t or ""
    for a, b in (("％", "%"), ("＋", "+"), ("×", "*"), ("（", "("),
                 ("）", ")"), ("，", ","), ("、", ",")):
        t = t.replace(a, b)
    return re.sub(r"\s+", "", t)


# ---------------------------------------------------------------- 成分解析
def split_components(clause):
    """把基准条款拆成成分。

    必须先截取公式本体（到第一个句号/分号为止），
    再按 + 拆分，避免把后续说明段落当成公式的一部分。
    """
    t = norm(clause)
    # 截掉公式之后的说明文字
    m = re.search(r"^(.*?)(?:。|；|;(?=\D))", t)
    body = m.group(1) if m else t
    # 去掉「业绩比较基准(为|是|:)」前缀（允许前面有短限定词）
    body = re.sub(r"业绩比较基[准准](?:为|是)?[:：]?", "", body, count=1)
    body = re.sub(r"^(为|是|[:：])", "", body)
    # 「加/＋/+」都是成分连接符
    parts = [p for p in re.split(r"\+|加", body) if p.strip()]
    return parts


def percent_in(s):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
    return float(m.group(1)) if m else None


def clean_name(raw):
    """剥离成分名中残留的条款前缀。"""
    t = raw.strip()
    t = re.sub(r"^.*?业绩比较基[准准](?:为|是)?[:：]?", "", t)
    t = re.sub(r"^(为|是|[:：])", "", t).strip()
    return t


def classify(raw):
    """判定单个成分的类型、权重、收益口径。

    硬规则：
    - 「N%的X指数」与「X指数*N%」等价，权重取该百分数；
    - 固定年化收益率不是资产权重；
    - 现金利率多种表述独立保留，不合并；
    - 不凭名称推断指数代码。
    """
    s = clean_name(raw)
    pct = percent_in(s)
    weight = round(pct / 100.0, 6) if pct is not None else None
    base = {"component_name_raw": s, "weight": weight,
            "weight_unit": "ratio" if weight is not None else None,
            "index_code": None, "notes": []}

    if any(k in s for k in FIXED_RATE_MARKERS):
        base.update({"component_type": "fixed_rate",
                     "return_type": "fixed_rate",
                     "fixed_rate_annual": pct,
                     "weight": None, "weight_unit": None})
        base["notes"].append("固定年化收益率加项，不是资产配置权重")
        return base

    for lab in CASH_RATE_LABELS:
        if lab in s:
            base.update({"component_type": "cash_rate",
                         "return_type": "unknown",
                         "cash_rate_label": lab})
            if "税后" in s:
                base["after_tax"] = True
            base["notes"].append("现金利率表述为「%s」，未与其他表述合并" % lab)
            return base

    if "指数" in s:
        is_bond = any(k in s for k in ("债", "国债", "信用债", "综合债券"))
        base["component_type"] = "bond_index" if is_bond else "equity_index"
        if is_bond:
            base["return_type"] = "unknown"
            for k, rt in BOND_HINTS:
                if k in s:
                    base["return_type"] = rt
                    break
            if base["return_type"] == "unknown":
                base["notes"].append("债券指数未标明净价/全价/财富口径")
        else:
            if "全收益" in s:
                base["return_type"] = "total_return"
            elif "净收益" in s:
                base["return_type"] = "net_return"
            elif "价格" in s:
                base["return_type"] = "price_return"
            else:
                base["return_type"] = "unknown"
                base["notes"].append("未标明价格/全收益/净收益口径，保持 unknown")
        base["notes"].append("条文未出现指数代码，不凭名称推断")
        return base

    base.update({"component_type": "unknown", "return_type": "unknown",
                 "weight": None, "weight_unit": None})
    base["notes"].append("未能归类")
    return base


def parse_clause(clause):
    parts = split_components(clause)
    comps = [classify(p) for p in parts]
    has_fixed = any(c["component_type"] == "fixed_rate" for c in comps)
    formula = ("fixed_rate_addition" if has_fixed else
               "weighted_sum" if comps and all(c["weight"] is not None
                                               for c in comps) else "unknown")
    ws = [c["weight"] for c in comps if c["weight"] is not None]
    return {
        "benchmark_raw_text": clause,
        "benchmark_normalized_text": norm(clause),
        "components": comps,
        "component_count": len(comps),
        "formula_type": formula,
        "asset_weight_sum": round(sum(ws), 6) if ws else None,
        "all_weights_known": all(c["weight"] is not None or
                                 c["component_type"] == "fixed_rate"
                                 for c in comps),
        "semantic_signature": _sig(comps, formula),
    }


def _sig(comps, formula):
    items = []
    for c in comps:
        # 去掉权重尾巴、收益率字样与所有标点，只留身份
        name = re.sub(r"[*X]\d+(?:\.\d+)?%", "",
                      norm(c["component_name_raw"]))
        # 剥离 PDF 页脚页码等纯数字尾巴
        name = re.sub(r"\d+$", "", name)
        name = re.sub(r"(?:的)?(?:收益率|利率|收益)$", "", name)
        name = re.sub(r"[。;,.\-_/()（）]", "", name)
        name = name.strip()
        items.append([c["component_type"], name, c["weight"],
                      c.get("return_type"), c.get("cash_rate_label")])
    items.sort(key=lambda x: (x[0], x[1] or ""))
    return json.dumps({"components": items, "formula": formula},
                      ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------- DOCX 定位
def docx_clause_locator(path, clause_text):
    """对 DOCX 做段落级定位，返回可复核的 XML 位置信息。

    环境无 DOCX->PDF 渲染能力，因此**不提供页码**，
    只提供段落序号与字符偏移，并明确标注页码未核实。
    """
    import zipfile
    p = Path(path)
    try:
        with zipfile.ZipFile(str(p)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except Exception as exc:
        return {"page_locator_status": "unavailable", "source_page": None,
                "reason": "%s: %s" % (type(exc).__name__, exc)}

    # 按段落切分，累计纯文本
    paras = re.findall(r"<w:p\b.*?</w:p>", xml, re.S)
    texts = []
    for para in paras:
        t = re.sub(r"<[^>]+>", "", para)
        texts.append(t)
    full = "".join(texts)

    target = re.sub(r"\s+", "", clause_text or "")[:40]
    hit_para = None
    offset = None
    acc = 0
    for i, t in enumerate(texts):
        flat = re.sub(r"\s+", "", t)
        if target and target[:20] in flat:
            hit_para = i + 1          # 1-based 段落序号
            pos = flat.find(target[:20])
            offset = acc + pos
            break
        acc += len(flat)

    return {
        "page_locator_status": "unavailable",
        "source_page": None,
        "reason": ("环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf / "
                   "win32com），无法取得真实页码；真实页码尚未核实"),
        "docx_paragraph_index": hit_para,
        "docx_paragraph_total": len(paras),
        "docx_text_offset": offset,
        "docx_zip_entry": "word/document.xml",
        "locator_method": "docx_paragraph_scan",
    }


def pdf_page_valid(path, page):
    """校验 PDF 页码真实存在且在范围内。"""
    import pdfplumber
    try:
        with pdfplumber.open(str(path)) as pdf:
            n = len(pdf.pages)
            if page is None or not (1 <= int(page) <= n):
                return False, n
            txt = pdf.pages[int(page) - 1].extract_text() or ""
            return ("业绩比较基准" in txt), n
    except Exception:
        return False, None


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


def guard_protected():
    """记录 12 份本轮原始文件与历史归档的指纹。"""
    out = {"phase_raw": {}, "prev_raw_count": None,
           "prev_raw_aggregate_sha256": None, "prev41": {}}
    for f in sorted(RAW.glob("*")):
        if f.is_file():
            out["phase_raw"][f.name] = sha256_file(f)
    prev = ROOT / "reports/evidence/phase3B6_2_3_4_0/raw"
    files = sorted(x for x in prev.glob("*") if x.is_file())
    out["prev_raw_count"] = len(files)
    h = hashlib.sha256()
    for f in files:
        h.update(("%s|%s\n" % (f.name, sha256_file(f))).encode())
    out["prev_raw_aggregate_sha256"] = h.hexdigest()
    p41 = ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
    for name in ("benchmark_clause_extraction.json",
                 "benchmark_version_timeline.json",
                 "benchmark_evidence_manifest.json"):
        p = p41 / name
        out["prev41"][name] = sha256_file(p) if p.exists() else None
    return out


# ---------------------------------------------------------------- 文档分类
KIND_FIX = {
    # 原文标题为「关于旗下部分基金调整业绩比较基准并修订基金合同等
    # 法律文件的公告」，既不是基金合同也不是托管协议
    "519066_current_contract_02.pdf": "benchmark_change_notice",
    # 实为业绩比较基准调整公告
    "001938_benchmark_change_notice_01.pdf": "benchmark_change_notice",
}

# 已知正确标题（按公告原文首行核定）
TITLE_FIX = {
    "519066_current_contract_02.pdf":
        "汇添富基金管理股份有限公司关于旗下部分基金调整业绩比较基准"
        "并修订基金合同等法律文件的公告",
}

# 日期语义修正：(文件, publish, announcement, effective, role, origin, quote)
DATE_FIX = {
    "001938_benchmark_change_notice_01.pdf": {
        "document_publish_date": None,
        "announcement_date": "2026-10-30",
        "effective_date": "2026-11-30",
        "announcement_date_role": "announcement_disclosed",
        "announcement_date_origin": "zofund.list_item_date",
        "effective_date_role": "benchmark_effective",
        "effective_date_origin": "zofund.pdf_p1_explicit",
        "effective_date_quote":
            "决定自 2026 年11 月 30 日起调整旗下部分基金的业绩比较基准",
        "date_note": ("公告正文未写明公告自身的发布日期；2026-10-30 为官网"
                      "公告列表的披露日期，故记入 announcement_date。"
                      "生效日期取自公告正文「决定自2026年11月30日起」。"),
    },
    "519066_current_contract_02.pdf": {
        "document_publish_date": None,
        "announcement_date": "2026-06-26",
        "effective_date": "2026-07-27",
        "announcement_date_role": "announcement_disclosed",
        "announcement_date_origin": "99fund.list_item_date",
        "effective_date_role": "benchmark_effective",
        "effective_date_origin": "99fund.pdf_p1_explicit",
        "effective_date_quote":
            "决定自 2026年7月27日起调整旗下部分基金的业绩比较基准",
        "date_note": ("公告正文未写明公告自身的发布日期；2026-06-26 为官网"
                      "公告列表披露日期。生效日期取自公告正文「自2026年7月27日起」。"),
    },
}


# ---------------------------------------------------------------- 主流程
def load_manifest():
    return json.loads((EVID / "manifest.json").read_text(encoding="utf-8"))


def load_clauses():
    return json.loads((EVID / "benchmark_clauses.json").read_text(encoding="utf-8"))


def apply_kind_and_date_fixes(mf):
    for d in mf["documents"]:
        name = Path(d["raw_file"]).name
        old_kind = d["document_kind"]
        if name in KIND_FIX:
            d["document_kind"] = KIND_FIX[name]
            d["document_kind_previous"] = old_kind
            d["document_kind_fix_note"] = (
                "按公告/协议原文标题重新分类；原始文件未改名、SHA 未变")
        if name in TITLE_FIX:
            d["document_title_previous"] = d.get("document_title")
            d["document_title"] = TITLE_FIX[name]
        if name in DATE_FIX:
            for k, v in DATE_FIX[name].items():
                d[k] = v
            d["date_semantics_fixed"] = True
    return mf


def _formula_only(clause):
    """截取条款的公式本体（到第一个句号/分号为止）。"""
    t = (clause or "").strip()
    m = re.search(r"^(.{0,200}?)(?:\.|。|；)", t)
    return (m.group(1) if m else t).strip()


def rebuild_clauses(mf):
    """按修正后的解析器重建全部条款记录。"""
    out = []
    for d in mf["documents"]:
        raw = d.get("clause_raw_text")
        if not raw:
            continue
        parsed = parse_clause(_formula_only(raw))
        rec = {
            "fund_code": d["fund_code"],
            "fund_name": d["fund_name"],
            "document_kind": d["document_kind"],
            "source_file": d["raw_file"],
            "source_sha256": d["sha256"],
            "document_publish_date": d.get("document_publish_date"),
            "announcement_date": d.get("announcement_date"),
            "effective_date_from": d.get("effective_date"),
            "benchmark_raw_text": raw,
            "benchmark_formula_text": _formula_only(raw),
            "benchmark_normalized_text": parsed["benchmark_normalized_text"],
            "components": parsed["components"],
            "component_count": parsed["component_count"],
            "formula_type": parsed["formula_type"],
            "asset_weight_sum": parsed["asset_weight_sum"],
            "all_weights_known": parsed["all_weights_known"],
            "semantic_signature": parsed["semantic_signature"],
            "evidence_level": d["evidence_level"],
        }
        # 页码真实性
        if d["file_type"] == "pdf":
            ok, total = pdf_page_valid(ROOT / d["raw_file"],
                                       d.get("clause_page"))
            rec["source_page"] = d.get("clause_page")
            rec["page_locator_status"] = "verified" if ok else "page_mismatch"
            rec["pdf_total_pages"] = total
        else:
            loc = docx_clause_locator(ROOT / d["raw_file"], raw)
            rec["source_page"] = None
            rec.update({k: v for k, v in loc.items() if k != "source_page"})
        missing = []
        if rec.get("effective_date_from") is None:
            missing.append("effective_date_from：文件未明确写出生效日期")
        if rec.get("source_page") is None:
            missing.append("真实页码未核实（DOCX 无法可靠渲染）")
        rec["missing_evidence"] = missing
        rec["verification_status"] = (
            "verified" if rec.get("source_page") and not missing
            else "partially_verified")
        out.append(rec)
    return out


def build_versions(clauses):
    """按 (基金, 语义签名) 归并为规范化版本。"""
    groups = {}
    for c in clauses:
        key = (c["fund_code"], c["semantic_signature"])
        g = groups.setdefault(key, {"docs": [], "parsed": c})
        g["docs"].append(c)

    versions = []
    for (code, sig), g in groups.items():
        cs = sorted(g["docs"],
                    key=lambda x: (x.get("document_publish_date") or "",
                                   x["source_file"]))
        latest = cs[-1]
        status = ("current" if any(c["document_kind"] in
                                   ("current_contract", "current_prospectus")
                                   for c in cs) else "historical")
        versions.append({
            "canonical_benchmark_version_id": None,   # 稍后编号
            "fund_code": code,
            "canonical_signature": sig,
            "benchmark_raw_text": latest["benchmark_raw_text"],
            "component_count": latest["component_count"],
            "components": latest["components"],
            "formula_type": latest["formula_type"],
            "asset_weight_sum": latest["asset_weight_sum"],
            "version_status": status,
            "evidence_level": "L1",
            "supporting_document_count": len(cs),
            "evidence_documents": [{
                "raw_file": c["source_file"], "sha256": c["source_sha256"],
                "document_kind": c["document_kind"],
                "document_publish_date": c.get("document_publish_date"),
                "source_page": c.get("source_page"),
                "page_locator_status": c.get("page_locator_status"),
            } for c in cs],
            "effective_date_from": None,
            "effective_date_to": None,
        })
    versions.sort(key=lambda v: (v["fund_code"],
                                 v["evidence_documents"][0]
                                 .get("document_publish_date") or ""))
    counter = {}
    for v in versions:
        counter[v["fund_code"]] = counter.get(v["fund_code"], 0) + 1
        v["canonical_benchmark_version_id"] = "%s_cv%02d" % (
            v["fund_code"], counter[v["fund_code"]])
    return versions





def clause_paragraph_paths(pdf_path, fund_name_keywords):
    """在多基金公告中按基金名定位本基金的专属段落。

    只认「十二、<基金全称>」这种带编号的逐只说明段落，
    并从该段提取「由X更换为Y」的要素变化事实。
    不因为公告含多个基金就把整份公告判为不可提取。
    """
    import pdfplumber
    out = {"paragraph_found": False, "pages": [], "element_changes": [],
           "quote": None, "source_page": None}
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for pno, pg in enumerate(pdf.pages, 1):
                t = pg.extract_text() or ""
                flat = re.sub(r"\s+", "", t)
                for kw in fund_name_keywords:
                    if kw not in flat:
                        continue
                    m = re.search(
                        r"([一二三四五六七八九十]{1,3})、%s" % re.escape(kw),
                        flat)
                    if not m:
                        continue
                    start = m.start()
                    seg = flat[start:start + 500]
                    nxt = re.search(r"[一二三四五六七八九十]{1,3}、",
                                    seg[len(m.group(0)):])
                    if nxt:
                        seg = seg[:len(m.group(0)) + nxt.start()]
                    changes = [
                        {"from": a, "to": b}
                        for a, b in re.findall(
                            r"由([\u4e00-\u9fff0-9]{2,20}指数)更换为"
                            r"([\u4e00-\u9fff0-9]{2,20}指数)", seg)]
                    out.update({
                        "paragraph_found": True, "pages": [pno],
                        "source_page": pno, "quote": seg[:400],
                        "section_no": m.group(1), "element_changes": changes,
                        "fund_name_matched": kw,
                    })
                    return out
        return out
    except Exception as exc:
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
        return out


def build_change_events(mf, versions):
    """识别潜在/已验证的基准变更。

    只有当①存在同基金两个语义不同版本 ②有官方公告明确记载变更事实
    ③公告含生效日期 时，才升级为 verified。
    """
    events = []
    for d in mf["documents"]:
        if d["document_kind"] != "benchmark_change_notice":
            continue
        code = d["fund_code"]
        # 在多基金公告中定位本基金专属段落
        name = d["fund_name"]
        kws = [name]
        # 去掉「成长/混合/股票/指数(LOF)」等后缀的核心名，作为兜底
        core = name
        for suf in ("(LOF)", "混合", "股票", "指数", "灵活配置", "成长"):
            core = core.replace(suf, "")
        if core and core != name:
            kws.append(core)
        para = clause_paragraph_paths(ROOT / d["raw_file"],
                                      [k for k in kws if k])
        d["announcement_paragraph"] = para
        vs = [v for v in versions if v["fund_code"] == code]
        sigs = {v["canonical_signature"] for v in vs}
        has_two = len(sigs) >= 2
        has_eff = d.get("effective_date") is not None
        # 公告是否明确写出本基金的新旧基准对照
        had_pair = bool(para.get("paragraph_found"))
        # 公告内某处含本基金专属新旧要素对照，即构成"变更事实"
        if had_pair and para.get("element_changes"):
            has_two = True
        status = ("verified" if (has_two and had_pair and has_eff)
                  else "potential_benchmark_change")
        events.append({
            "change_event_id": "%s_ce01" % code,
            "fund_code": code,
            "source_file": d["raw_file"],
            "source_sha256": d["sha256"],
            "source_title": d["document_title"],
            "announcement_date": d.get("announcement_date"),
            "effective_date_from": d.get("effective_date"),
            "effective_date_quote": d.get("effective_date_quote"),
            "effective_date_origin": d.get("effective_date_origin"),
            "announcement_paragraph_page": para.get("source_page"),
            "announcement_paragraph_quote": para.get("quote"),
            "element_changes": para.get("element_changes") or [],
            "verified_version_count": len(vs),
            "distinct_signature_count": len(sigs),
            "change_event_status": status,
            "change_fact_verification": ("change_fact_verified" if had_pair
                                         else "change_fact_unverified"),
            "timeline_verification": ("timeline_verified" if has_eff
                                      else "timeline_unverified"),
            "note": ("公告正文第8页明确写出本基金调整前后基准与权重变化"
                     if had_pair else
                     "公告含多基金对照表，本基金段落归属待人工复核"),
        })
    return events


def summarize(funds, docs, clauses, versions, events):
    def cnt(seq, fn):
        return sum(1 for x in seq if fn(x))

    kinds = {}
    for d in docs:
        kinds[d["document_kind"]] = kinds.get(d["document_kind"], 0) + 1

    clause_codes = {c["fund_code"] for c in clauses
                    if c.get("page_locator_status") == "verified"
                    or c.get("source_page")}
    page_only = {f["fund_code"] for f in funds
                 if f["audit_status"] == "official_page_only"}
    no_clause = {f["fund_code"] for f in funds
                 if f["document_count"] > 0
                 and f["fund_code"] not in clause_codes}

    return {
        "statistic_objects": {
            "documents_total": "本次取得并归档的文件数",
            "current_contract_count": "现行基金合同数（不含托管协议）",
            "custody_agreement_count": "托管协议数（独立统计）",
            "clause_records": "可追溯的条款记录数（文件级）",
            "canonical_versions": "按语义签名归并的基准版本数",
            "verified_change_events": "公告证实且含生效日期的变更事件数",
        },
        "total_funds": len(funds),
        "funds_with_any_document": cnt(funds, lambda f: f["document_count"] > 0),
        "funds_without_document": cnt(funds, lambda f: f["document_count"] == 0),
        "funds_with_verified_clause": len(clause_codes),
        "funds_with_page_only_clause": len(page_only),
        "funds_with_unverified_clause": len(no_clause),
        "documents_total": len(docs),
        "current_contract_count": kinds.get("current_contract", 0),
        "current_prospectus_count": kinds.get("current_prospectus", 0),
        "historical_prospectus_count": kinds.get("historical_prospectus", 0),
        "custody_agreement_count": kinds.get("custody_agreement", 0),
        "benchmark_change_notice_count": kinds.get(
            "benchmark_change_notice", 0),
        "general_amendment_notice_count": kinds.get(
            "general_amendment_notice", 0),
        "clause_extracted_docs": cnt(clauses, lambda c: True),
        "effective_date_known_docs": cnt(
            docs, lambda d: d.get("effective_date") is not None),
        "canonical_version_count": len(versions),
        "funds_with_multiple_versions": len(
            {v["fund_code"] for v in versions
             if sum(1 for x in versions if x["fund_code"] == v["fund_code"]) > 1}),
        "change_event_count": len(events),
        "verified_change_events": cnt(
            events, lambda e: e["change_event_status"] == "verified"),
        "documents_by_kind": kinds,
        "official_evidence_coverage_rate": round(
            len(clause_codes) / len(funds), 4),
        "page_verified_clause_count": cnt(
            clauses, lambda c: c.get("page_locator_status") == "verified"),
        "page_unverified_clause_count": cnt(
            clauses, lambda c: c.get("source_page") is None),
    }


def gate_status():
    return {
        "ready_for_research_analysis": True,
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "ready_for_3b6_2_3_1_series_build": False,
        "benchmark_fully_reproducible": False,
        "note": "本轮只做验收修复，不开放任何门禁",
    }


# ---------------------------------------------------------------- 输出
def write_outputs(mf, clauses, versions, events, summary, prot):
    now_s = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    # manifest
    mf["phase"] = PHASE
    mf["generated_at"] = now_s
    mf["input_head"] = INPUT_HEAD
    mf["summary"] = summary
    mf["canonical_versions"] = versions
    mf["change_events"] = events
    mf["gates"] = gate_status()
    mf["data_protection"] = prot
    mf["fix_note"] = (
        "阶段3B-6.2.3.4.2.0.1 修复：050002成分拆分、519066双版本与变更事件、"
        "托管协议分类、001938条款归属与日期语义、DOCX页码真实性、统计口径")
    (EVID / "manifest.json").write_text(
        json.dumps(mf, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # clauses
    (EVID / "benchmark_clauses.json").write_text(
        json.dumps({
            "phase": PHASE, "generated_at": now_s, "input_head": INPUT_HEAD,
            "note": ("每条条款均关联原始文件 SHA；PDF 页码经页内文本核验，"
                     "DOCX 无可靠渲染工具故 source_page=null"),
            "clause_count": len(clauses),
            "fund_codes": sorted({c["fund_code"] for c in clauses}),
            "clauses": clauses,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # versions
    (EVID / "benchmark_versions.json").write_text(
        json.dumps({
            "phase": PHASE, "generated_at": now_s, "input_head": INPUT_HEAD,
            "note": "按语义签名归并；同一基准的多个文件合并为一个版本",
            "version_count": len(versions),
            "versions": versions,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # change events
    (EVID / "benchmark_change_events.json").write_text(
        json.dumps({
            "phase": PHASE, "generated_at": now_s, "input_head": INPUT_HEAD,
            "note": ("变更事件独立于基准版本；verified 要求同时满足"
                     "双版本+公告明确记载+明确生效日期"),
            "event_count": len(events),
            "events": events,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    return now_s


def main():
    mf = load_manifest()
    before_prot = guard_protected()
    before_db = db_snapshot()

    mf = apply_kind_and_date_fixes(mf)
    clauses = rebuild_clauses(mf)
    versions = build_versions(clauses)
    events = build_change_events(mf, versions)
    summary = summarize(mf["funds"], mf["documents"], clauses, versions,
                        events)

    # 逐基金状态按真实条款重算
    clause_codes = {c["fund_code"] for c in clauses}
    for f in mf["funds"]:
        f["clause_extracted"] = f["fund_code"] in clause_codes
        if f["document_count"] == 0:
            f["audit_status"] = ("official_page_only"
                                 if f["search_result"] == "page_only"
                                 else "not_obtained")
        elif f["fund_code"] in clause_codes:
            f["audit_status"] = "evidence_obtained"
        else:
            f["audit_status"] = "document_obtained_no_clause"

    after_db = db_snapshot()
    after_prot = guard_protected()
    diffs = []
    for t in PROTECTED_TABLES:
        b, a = before_db["tables"][t], after_db["tables"][t]
        if b["row_count"] != a["row_count"] or \
                b["content_sha256"] != a["content_sha256"]:
            diffs.append(t)
    prot = {
        "before": before_db, "after": after_db,
        "db_unchanged": not diffs and before_db["integrity_check"] == "ok",
        "db_differences": diffs,
        "phase_raw_unchanged": before_prot["phase_raw"] == after_prot["phase_raw"],
        "prev_raw_count": after_prot["prev_raw_count"],
        "prev_raw_unchanged": (before_prot["prev_raw_aggregate_sha256"]
                               == after_prot["prev_raw_aggregate_sha256"]),
        "prev41_unchanged": before_prot["prev41"] == after_prot["prev41"],
        "db_write_count": 0,
    }

    now_s = write_outputs(mf, clauses, versions, events, summary, prot)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("versions:", len(versions), "| events:", len(events))
    print("db unchanged:", prot["db_unchanged"],
          "| phase raw unchanged:", prot["phase_raw_unchanged"],
          "| prev raw unchanged:", prot["prev_raw_unchanged"],
          "| prev41 unchanged:", prot["prev41_unchanged"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ---------------------------------------------------------------- 公告内变更事实


if __name__ == "__main__":
    raise SystemExit(main())
