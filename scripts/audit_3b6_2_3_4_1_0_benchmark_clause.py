"""阶段3B-6.2.3.4.1.0 15只基金业绩比较基准条款提取与历史版本时间线重建。

只读：不修改数据库、不改业务逻辑、不覆盖 3B-6.2.3.4.0 封板文件。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "reports"
PREV_JSON = REPORTS / "phase3B6_2_3_4_0_contract_evidence.json"
PREV_MANIFEST = REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "01b20db276086c7ffae2023da3b6ae3cb601c8db"
PHASE = "3B-6.2.3.4.1.0"

FIFTEEN = [
    ("000051", "华夏沪深300ETF联接"),
    ("110020", "易方达沪深300ETF联接"),
    ("161725", "招商中证白酒指数(LOF)"),
    ("007300", "国联安中证半导体ETF联接"),
    ("000478", "建信中证500指数增强"),
    ("000961", "天弘沪深300ETF联接"),
    ("050002", "博时裕富沪深300指数"),
    ("001052", "华夏中证500ETF联接"),
    ("001548", "天弘上证50ETF联接"),
    ("110022", "易方达消费行业股票"),
    ("161005", "富国天惠成长混合(LOF)"),
    ("001938", "中欧时代先锋"),
    ("012346", "易方达港股通成长混合"),
    ("012344", "嘉实领先优势混合"),
    ("519066", "汇添富蓝筹稳健混合"),
]

EVIDENCE_LEVELS = ("L1", "L2", "L3", "L4")
VERSION_STATUS = ("current", "historical", "proposed", "unknown")
VERIFICATION = ("verified", "partially_verified", "unverified", "conflicting")
COMPONENT_TYPES = ("equity_index", "bond_index", "cash_rate", "fixed_rate",
                   "other", "unknown")
RETURN_TYPES = ("price_return", "total_return", "net_return",
                "bond_full_price", "bond_clean_price", "wealth_index",
                "fixed_rate", "unknown")
FORMULA_TYPES = ("weighted_sum", "fixed_rate_addition", "other", "unknown")

# 基准条款定位标记
CLAUSE_MARKERS = ("业绩比较基准", "基金的业绩比较基准", "比较基准")
# 关键页面优先搜索的章节词
SECTION_HINTS = ("业绩比较基准", "投资范围", "标的指数", "基准指数")

PROTECTED_TABLES = (
    "benchmark_composite",
    "benchmark_composite_component",
    "fund_master",
    "index_daily",
    "tr_index_daily_raw",
    "market_calendar_day",
    "index_publication_calendar",
)


# ---------------------------------------------------------------- PDF 文本提取
def _clean(t):
    return re.sub(r"[ \t]+", " ", t or "").strip()


# 文本层噪声特征：同一字符连续重复（PDF 字体映射错乱）
_NOISE_RE = re.compile(r"([\u4e00-\u9fff])\1{2,}")


def has_text_noise(text):
    """检测文本层乱码：同字连续重复 4 次以上。"""
    return bool(_NOISE_RE.search(text or ""))


def looks_like_benchmark_clause(text):
    """判断文本是否真的是一条基准条款。

    硬条件：必须同时含「乘号权重」与「百分数」。
    仅有「业绩比较基准」字样但无数值权重的，是段落描述而非条款。
    """
    if not text:
        return False
    if has_text_noise(text):
        return False
    has_weight = bool(re.search(r"[×*X]\s*\d+(?:\.\d+)?\s*[%％]", text))
    has_pct = bool(re.search(r"\d+(?:\.\d+)?\s*[%％]", text))
    return has_weight and has_pct


def _clause_score(text):
    """条款候选打分。"""
    s = 0
    if re.search(r"[×*X]\s*\d+(?:\.\d+)?\s*[%％]", text):
        s += 4
    if re.search(r"\d+(?:\.\d+)?\s*[%％]", text):
        s += 1
    if "指数" in text:
        s += 1
    if "利率" in text:
        s += 1
    if len(text) > 240:
        s -= 2
    if has_text_noise(text):
        s -= 10
    return s


def extract_clause_from_pdf(pdf_path, max_scan_pages=None):
    """从 PDF 提取业绩比较基准条款原文、页码与摘录。

    返回结构含 extraction_status / notes / 是否有文本层，
    供后续判定是否需要图像复核。
    """
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "extraction_status": "no_library",
                "notes": "pdfplumber 不可用"}
    path = Path(pdf_path)
    if not path.exists():
        return {"ok": False, "extraction_status": "file_missing",
                "notes": "文件不存在"}
    try:
        with pdfplumber.open(str(path)) as pdf:
            total = len(pdf.pages)
            idxs = range(total) if max_scan_pages is None else \
                range(min(total, max_scan_pages))
            hits = []
            empty_pages = []
            for i in idxs:
                txt = pdf.pages[i].extract_text() or ""
                if len(txt.strip()) < 30:
                    empty_pages.append(i + 1)
                    continue
                if not any(m in txt for m in CLAUSE_MARKERS):
                    continue
                lines = [_clean(x) for x in txt.splitlines()]
                lines = [x for x in lines
                         if x and not re.fullmatch(r"\d{1,4}", x)]
                for j, line in enumerate(lines):
                    if not any(m in line for m in CLAUSE_MARKERS):
                        continue
                    buf = []
                    for cand in lines[j: j + 8]:
                        buf.append(cand)
                        joined = "".join(buf)
                        pct = re.findall(r"\d+(?:\.\d+)?\s*[%％]", joined)
                        if len(pct) >= 2:
                            break
                        if cand != lines[j] and re.match(
                                r"^[（(]?[一二三四五六七八九十\d]+[）)、.]",
                                cand):
                            break
                    joined = "".join(buf).strip()
                    joined = re.sub(r"^[^：:]*[：:]", "", joined, count=1)
                    hits.append({
                        "page": i + 1,
                        "clause_text": joined,
                        "marker_line": line.strip(),
                        "score": _clause_score(joined),
                    })
        # 过滤掉不合格候选（段落描述、乱码）
        hits = [h for h in hits if looks_like_benchmark_clause(h["clause_text"])]
        if hits:
            hits.sort(key=lambda x: -x["score"])
            best = hits[0]
            return {
                "ok": True,
                "extraction_status": "text_extracted",
                "page": best["page"],
                "clause_text": best["clause_text"],
                "marker_line": best["marker_line"],
                "candidate_count": len(hits),
                "total_pages": total,
                "empty_text_pages": empty_pages,
                "notes": ("文本层提取成功，共 %d 处候选，取最高分"
                          % len(hits)),
            }
        return {
            "ok": False,
            "extraction_status": ("no_clause_in_text_layer"
                                  if not empty_pages else "text_layer_sparse"),
            "total_pages": total,
            "empty_text_pages": empty_pages,
            "notes": ("文本层未定位到**含权重的**业绩比较基准条款"
                      "（仅有章节标题或段落描述不算条款）；"
                      "%d 页文本过少，可能为扫描件" % len(empty_pages)),
        }
    except Exception as exc:
        return {"ok": False, "extraction_status": "extract_error",
                "notes": "%s: %s" % (type(exc).__name__, exc)}


def render_page_image(pdf_path, page_no, out_dir):
    """渲染指定页为 PNG，供人工复核文本层缺失的页面。"""
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "error": "pdfplumber 不可用"}
    try:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = Path(pdf_path).stem
        target = out_dir / ("%s_p%d.png" % (stem, page_no))
        with pdfplumber.open(str(pdf_path)) as pdf:
            pg = pdf.pages[page_no - 1]
            img = pg.to_image(resolution=150)
            img.save(str(target))
        return {"ok": True, "image": str(target.relative_to(ROOT)).replace("\\", "/"),
                "page": page_no}
    except Exception as exc:
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}


# ---------------------------------------------------------------- 条款结构化
NORMALIZE_MAP = [("％", "%"), ("＋", "+"), ("×", "*"), ("（", "("),
                 ("）", ")"), ("，", ","), ("、", ",")]

# 现金利率表述（严格区分，不得自动合并）
CASH_RATE_VARIANTS = (
    "金融机构人民币活期存款基准利率",
    "银行活期存款利率",
    "活期存款基准利率",
    "活期存款利率",
    "同业存款利率",
    "同期存款利率",
    "一年期定期存款利率",
)

# 固定收益率表述标记
FIXED_RATE_MARKERS = ("指年收益率", "年收益率", "按期间折算", "年化")

# 债券口径关键词
BOND_RETURN_HINTS = (
    ("净价", "bond_clean_price"),
    ("全价", "bond_full_price"),
    ("财富", "wealth_index"),
)


def normalize_clause(text):
    t = text or ""
    for a, b in NORMALIZE_MAP:
        t = t.replace(a, b)
    t = re.sub(r"\s+", "", t)
    return t


def _split_components(text):
    """按 + 拆分成分（先归一化乘号与加号）。"""
    t = normalize_clause(text)
    parts = [p for p in re.split(r"\+", t) if p.strip()]
    return parts


def _extract_pct(s):
    m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
    return float(m.group(1)) if m else None


def classify_component(raw):
    """判定单个成分的类型、权重与收益口径。

    严格规则：
    - 固定年化收益率（含量词「年收益率」「按期间折算」）不是资产权重；
    - 现金利率多种表述独立保留，不合并；
    - 指数不凭名称填代码。
    """
    s = raw.strip()
    comp = {
        "component_name_raw": s,
        "component_type": "unknown",
        "index_code": None,
        "weight": None,
        "weight_unit": None,
        "return_type": "unknown",
        "notes": [],
    }
    pct = _extract_pct(s)

    # 1) 固定年化收益率
    if any(k in s for k in ("年收益率", "按期间折算", "年化")):
        comp["component_type"] = "fixed_rate"
        comp["return_type"] = "fixed_rate"
        comp["fixed_rate_annual"] = pct
        comp["weight"] = None
        comp["notes"].append(
            "固定年化收益率加项，不是资产配置权重；%s%% 应记入"
            " fixed_rate_annual，不得填入 weight" % (pct if pct else "?"))
        return comp

    # 2) 现金利率（保持原表述，不合并）
    for v in CASH_RATE_VARIANTS:
        if v in s:
            comp["component_type"] = "cash_rate"
            comp["return_type"] = "unknown"
            comp["cash_rate_label"] = v
            comp["weight"] = pct / 100.0 if pct is not None else None
            comp["weight_unit"] = "ratio" if pct is not None else None
            comp["notes"].append(
                "现金利率表述为「%s」，保留原文，未与其他表述合并" % v)
            if "(税后)" in s or "税后" in s:
                comp["after_tax"] = True
                comp["notes"].append("标注为税后口径")
            return comp

    # 3) 指数（股票或债券）
    if "指数" in s:
        is_bond = any(k in s for k in ("债", "国债", "信用债", "综合债券"))
        comp["component_type"] = "bond_index" if is_bond else "equity_index"
        comp["weight"] = pct / 100.0 if pct is not None else None
        comp["weight_unit"] = "ratio" if pct is not None else None
        # 收益口径
        if is_bond:
            comp["return_type"] = "unknown"
            for k, rt in BOND_RETURN_HINTS:
                if k in s:
                    comp["return_type"] = rt
                    comp["notes"].append("债券口径按关键词判定为 %s" % rt)
                    break
            if comp["return_type"] == "unknown":
                comp["notes"].append(
                    "债券指数未标明净价/全价/财富口径，保持 unknown")
        else:
            # 名称含「全收益」「净收益」「价格」才能定口径
            if "全收益" in s:
                comp["return_type"] = "total_return"
            elif "净收益" in s:
                comp["return_type"] = "net_return"
            elif "价格" in s:
                comp["return_type"] = "price_return"
            else:
                comp["return_type"] = "unknown"
                comp["notes"].append(
                    "股票指数名称未标明价格/全收益/净收益，保持 unknown，"
                    "不按默认假设")
        code = re.search(r"\b(\d{6}|H\d{5})\b", s)
        if code:
            comp["index_code"] = code.group(1)
            comp["notes"].append("条款原文中出现指数代码")
        else:
            comp["notes"].append(
                "条款原文未出现指数代码，不凭名称相似推断")
        return comp

    comp["notes"].append("未能归类，保持 unknown")
    return comp


def parse_clause(clause_text):
    """把条款原文解析为结构化版本记录。"""
    parts = _split_components(clause_text)
    comps = [classify_component(p) for p in parts]
    has_fixed = any(c["component_type"] == "fixed_rate" for c in comps)
    formula = "unknown"
    if has_fixed:
        formula = "fixed_rate_addition"
    elif comps and all(c["weight"] is not None for c in comps):
        formula = "weighted_sum"
    elif len(comps) == 1:
        formula = "other"

    weights = [c["weight"] for c in comps if c["weight"] is not None]
    return {
        "benchmark_raw_text": clause_text,
        "benchmark_normalized_text": normalize_clause(clause_text),
        "component_count": len(comps),
        "components": comps,
        "formula_type": formula,
        "asset_weight_sum": round(sum(weights), 6) if weights else None,
        "all_weights_known": all(c["weight"] is not None or
                                 c["component_type"] == "fixed_rate"
                                 for c in comps),
        "notes": ("固定收益率加项不参与资产权重合计"
                  if has_fixed else ""),
    }


# ---------------------------------------------------------------- 数据保护
def _table_fingerprint(conn, table):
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
            out["tables"][t] = _table_fingerprint(conn, t)
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        return out
    finally:
        conn.close()


def compare_snapshots(before, after):
    diffs = []
    for t in PROTECTED_TABLES:
        b, a = before["tables"][t], after["tables"][t]
        if b["row_count"] != a["row_count"]:
            diffs.append({"table": t, "field": "row_count",
                          "before": b["row_count"], "after": a["row_count"]})
        if b["content_sha256"] != a["content_sha256"]:
            diffs.append({"table": t, "field": "content_sha256"})
    for k in ("integrity_check", "foreign_key_check"):
        if before[k] != after[k]:
            diffs.append({"table": "_db", "field": k})
    return {"identical": not diffs, "differences": diffs}


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def guard_previous_snapshot():
    """记录上一阶段封板文件的 SHA，用于证明未被覆盖。"""
    out = {}
    for name in ("phase3B6_2_3_4_0_contract_evidence.json",
                 "phase3B6_2_3_4_0_evidence_manifest.json",
                 "phase3B6_2_3_4_0_contract_evidence.md",
                 "phase3B6_2_3_4_0_1_archive_and_protection_report.md"):
        p = REPORTS / name
        out[name] = sha256_file(p) if p.exists() else None
    raw = REPORTS / "evidence" / "phase3B6_2_3_4_0" / "raw"
    if raw.exists():
        out["__raw_count__"] = len([x for x in raw.glob("*") if x.is_file()])
        h = hashlib.sha256()
        for f in sorted(raw.glob("*")):
            if f.is_file():
                h.update(("%s|%s\n" % (f.name, sha256_file(f))).encode())
        out["__raw_aggregate_sha256__"] = h.hexdigest()
    return out


# ---------------------------------------------------------------- 逐基金提取
def _doc_priority(kind):
    """文件类型的版本优先级（数值小者优先作为当前版本）。"""
    order = {"current_contract": 0, "current_prospectus": 1,
             "history_contract": 2, "prospectus_version": 3,
             "benchmark_change_notice": 4, "general_amendment_notice": 5,
             "custody_agreement": 9}
    return order.get(kind, 8)


def _doc_date_key(doc):
    d = (doc.get("document_publish_date") or doc.get("announcement_date")
         or "")
    return d


def extract_versions_for_fund(code, prev_fund, image_dir):
    """对一只基金的所有归档文件逐份提取基准条款。"""
    docs = prev_fund.get("archived_documents") or []
    results = []
    for d in docs:
        kind = d["document_kind"]
        # 托管协议不载业绩比较基准条款，明确跳过并记录
        if kind == "custody_agreement":
            results.append({
                "fund_code": code,
                "document_kind": kind,
                "title": d["title"],
                "evidence_level": d["evidence_level"],
                "publisher": d.get("publisher"),
                "raw_file": d.get("raw_file"),
                "sha256": d.get("sha256"),
                "document_publish_date": d.get("document_publish_date"),
                "announcement_date": d.get("announcement_date"),
                "effective_date": d.get("effective_date"),
                "clause_page": None,
                "extraction_status": "skipped_by_document_type",
                "extraction_notes": ("托管协议不载业绩比较基准条款，"
                                     "按文件类型跳过正文提取"),
            })
            continue
        if d.get("file_type") != "pdf":
            results.append({
                "fund_code": code, "document_kind": kind,
                "title": d["title"],
                "evidence_level": d["evidence_level"],
                "publisher": d.get("publisher"),
                "raw_file": d.get("raw_file"),
                "sha256": d.get("sha256"),
                "document_publish_date": d.get("document_publish_date"),
                "announcement_date": d.get("announcement_date"),
                "effective_date": d.get("effective_date"),
                "clause_page": None,
                "extraction_status": "not_pdf",
                "extraction_notes": "非 PDF，未做正文提取",
            })
            continue
        ex = extract_clause_from_pdf(ROOT / d["raw_file"])
        # 变更公告是多基金表格，须按本基金名定位行，避免串到别的基金
        if kind == "benchmark_change_notice":
            full = prev_fund.get("fund_full_name") or ""
            short = (prev_fund.get("fund_name") or "").replace("(LOF)", "")
            # 多个关键词：全称 + 简称 + 去掉「混合/股票」等后缀的短名
            kws = [k for k in {full, short,
                               short.replace("成长", "").replace("精选", "")}
                   if k]
            row = extract_change_notice_row(ROOT / d["raw_file"], kws)
            ex = dict(ex)
            ex["change_notice_row"] = row
            if row.get("ok"):
                ex["ok"] = True
                ex["page"] = row["page"]
                ex["clause_text"] = row["merged_row"]
                ex["extraction_status"] = "change_notice_row_located"
                ex["notes"] = (row["note"] + "；原文为表格，"
                               "原/新基准列边界需人工复核")
        results.append({
            "fund_code": code,
            "document_kind": kind,
            "title": d["title"],
            "evidence_level": d["evidence_level"],
            "publisher": d.get("publisher"),
            "raw_file": d["raw_file"],
            "sha256": d["sha256"],
            "document_publish_date": d.get("document_publish_date"),
            "announcement_date": d.get("announcement_date"),
            "effective_date": d.get("effective_date"),
            "clause_page": ex.get("page"),
            "clause_text": ex.get("clause_text"),
            "extraction_status": ex.get("extraction_status"),
            "extraction_notes": ex.get("notes"),
            "text_layer_sparse_pages": ex.get("empty_text_pages"),
            "total_pages": ex.get("total_pages"),
            "change_notice_row": ex.get("change_notice_row"),
        })
    return results


# ---------------------------------------------------------------- 版本与时间线
def build_versions(code, extractions, prev_fund):
    """把提取结果转成基准版本记录。

    只有真正含基准条款原文的文件才生成版本；
    其余记录保留为文件级提取结果，不虚构版本。
    """
    versions = []
    idx = 0
    for ex in extractions:
        if not ex.get("clause_text"):
            continue
        kind = ex["document_kind"]

        # 变更公告：合并行含「原基准 + 新基准」，不得整体当一条条款解析
        if kind == "benchmark_change_notice":
            row = ex.get("change_notice_row") or {}
            idx += 1
            versions.append({
                "benchmark_version_id": "%s_v%02d" % (code, idx),
                "fund_code": code,
                "version_status": "proposed",
                "benchmark_raw_text": ex["clause_text"],
                "benchmark_normalized_text":
                    normalize_clause(ex["clause_text"]),
                "component_count": None,
                "components": [],
                "formula_type": "unknown",
                "asset_weight_sum": None,
                "all_weights_known": False,
                "document_publish_date": ex.get("document_publish_date"),
                "announcement_date": ex.get("announcement_date"),
                "effective_date_from": ex.get("effective_date"),
                "effective_date_to": None,
                "evidence_level": ex.get("evidence_level"),
                "source_file": ex.get("raw_file"),
                "source_sha256": ex.get("sha256"),
                "source_page": ex.get("clause_page"),
                "source_title": ex.get("title"),
                "source_quote": ex["clause_text"],
                "verification_status": "partially_verified",
                "change_notice_row": row,
                "missing_evidence": [
                    "变更公告原文为多基金表格，原/新基准列边界需人工复核后"
                    "才能拆分为两条独立条款",
                    "公告未明确写出本次变更的生效日期",
                ],
                "reviewer_notes": ex.get("extraction_notes"),
            })
            continue

        idx += 1
        parsed = parse_clause(ex["clause_text"])
        # 版本状态：当前合同/招募书为 current，其余为 historical/unknown
        if kind == "current_contract":
            status = "current"
        elif kind == "current_prospectus":
            status = "current_supporting"
        elif kind == "benchmark_change_notice":
            status = "proposed"
        elif kind in ("history_contract", "prospectus_version"):
            status = "historical"
        else:
            status = "unknown"

        # 生效日期：严格只取文件自身 effective_date 字段（该字段此前已核为 null）
        eff_from = ex.get("effective_date")
        missing = []
        if eff_from is None:
            missing.append("effective_date_from：文件未明确写出生效日期")
        if any(c["weight"] is None and c["component_type"] != "fixed_rate"
               for c in parsed["components"]):
            missing.append("部分成分权重缺失")
        if any(c["index_code"] is None and "指数" in c["component_name_raw"]
               for c in parsed["components"]):
            missing.append("指数代码未在条款原文中出现，未推断")

        levels = ex.get("evidence_level")
        verification = ("verified" if ex.get("clause_text")
                        and ex.get("clause_page") and ex.get("sha256")
                        and not missing else "partially_verified")

        versions.append({
            "benchmark_version_id": "%s_v%02d" % (code, idx),
            "fund_code": code,
            "version_status": status,
            "benchmark_raw_text": parsed["benchmark_raw_text"],
            "benchmark_normalized_text": parsed["benchmark_normalized_text"],
            "component_count": parsed["component_count"],
            "components": parsed["components"],
            "formula_type": parsed["formula_type"],
            "asset_weight_sum": parsed["asset_weight_sum"],
            "all_weights_known": parsed["all_weights_known"],
            "document_publish_date": ex.get("document_publish_date"),
            "announcement_date": ex.get("announcement_date"),
            "effective_date_from": eff_from,
            "effective_date_to": None,
            "evidence_level": levels,
            "source_file": ex.get("raw_file"),
            "source_sha256": ex.get("sha256"),
            "source_page": ex.get("clause_page"),
            "source_title": ex.get("title"),
            "source_quote": ex.get("clause_text"),
            "verification_status": verification,
            "missing_evidence": missing,
            "reviewer_notes": ex.get("extraction_notes"),
        })
    return versions


def build_timeline(code, versions, prev_fund):
    """按证据重建时间线，不做日期推断。"""
    dated = [v for v in versions if v["effective_date_from"]]
    current = [v for v in versions if v["version_status"] == "current"]
    historical = [v for v in versions
                  if v["version_status"] == "historical"]
    notices = [v for v in versions if v["version_status"] == "proposed"]

    # 变更检测：同一基金不同版本条款是否不同
    uniq = {v["benchmark_normalized_text"] for v in versions}
    has_change = len(uniq) > 1

    gaps = []
    if historical and not dated:
        gaps.append("历史版本已取得合同，但均无明确生效日期，"
                    "无法确定各版本实际适用区间")
    if has_change and not notices:
        gaps.append("检出条款差异但未取得基准变更公告，变更时点 unknown")
    if notices and not any(n["effective_date_from"] for n in notices):
        gaps.append("已取得基准变更公告，但公告未明确生效日期，"
                    "变更时点仍 unknown")
    if not historical:
        gaps.append("未取得历史合同版本，历史基准无法确认")
    if len(dated) < 2 and has_change:
        gaps.append("存在多个版本但明确生效日期少于 2 个，"
                    "时间线无法完整连接")

    return {
        "fund_code": code,
        "fund_name": prev_fund.get("fund_name"),
        "version_count": len(versions),
        "current_version_count": len(current),
        "historical_version_count": len(historical),
        "proposed_version_count": len(notices),
        "versions_with_effective_date": len(dated),
        "distinct_clause_count": len(uniq),
        "has_detected_change": has_change,
        "earliest_confirmable_version": (dated[0]["benchmark_version_id"]
                                         if dated else None),
        "current_version_id": (current[0]["benchmark_version_id"]
                               if current else None),
        "timeline_complete": bool(dated) and len(dated) >= 2
        and not gaps,
        "gaps": gaps,
        "note": ("时间线严格按证据构建：无明确生效日期的一律不排序推断；"
                 "不以文件发布日期代替生效日期；"
                 "不以新合同发布日期推断旧基准失效日"),
        "versions": [{
            "benchmark_version_id": v["benchmark_version_id"],
            "version_status": v["version_status"],
            "source_title": v["source_title"],
            "document_publish_date": v["document_publish_date"],
            "announcement_date": v["announcement_date"],
            "effective_date_from": v["effective_date_from"],
            "effective_date_to": v["effective_date_to"],
            "component_count": v["component_count"],
            "verification_status": v["verification_status"],
        } for v in versions],
    }


# ---------------------------------------------------------------- 汇总
def summarize(funds, versions):
    def cnt(fn, seq=None):
        return sum(1 for x in (seq if seq is not None else funds) if fn(x))

    lvl = {k: 0 for k in EVIDENCE_LEVELS}
    for v in versions:
        lvl[v["evidence_level"]] = lvl.get(v["evidence_level"], 0) + 1
    ver = {k: 0 for k in VERIFICATION}
    for v in versions:
        ver[v["verification_status"]] += 1
    status = {k: 0 for k in VERSION_STATUS}
    for v in versions:
        status[v["version_status"]] = status.get(v["version_status"], 0) + 1

    return {
        "total_funds": len(funds),
        "funds_audited": cnt(lambda f: f["audit_status"] == "audited"),
        "funds_with_any_clause": cnt(lambda f: f["version_count"] > 0),
        "funds_without_any_file": cnt(
            lambda f: f["audit_status"] == "no_archived_documents"),
        "total_documents_scanned": sum(f["documents_scanned"] for f in funds),
        "documents_with_clause": sum(
            f["documents_with_clause"] for f in funds),
        "total_versions": len(versions),
        "current_versions": status.get("current", 0),
        "historical_versions": status.get("historical", 0),
        "proposed_versions": status.get("proposed", 0),
        "versions_with_effective_date": cnt(
            lambda v: v["effective_date_from"] is not None, versions),
        "versions_with_all_weights": cnt(
            lambda v: v["all_weights_known"], versions),
        "versions_with_index_code": cnt(
            lambda v: any(c["index_code"] for c in v["components"]),
            versions),
        "estimated_fixed_rate_versions": cnt(
            lambda v: v["formula_type"] == "fixed_rate_addition", versions),
        "evidence_level_distribution": lvl,
        "verification_status_distribution": ver,
        "version_status_distribution": status,
        "timelines_complete": cnt(lambda f: f["timeline_complete"]),
        "funds_with_detected_change": cnt(
            lambda f: f["has_detected_change"]),
        "no_upgrade_note": (
            "本轮只做证据提取与时间线重建，不升级任何基准可用性；"
            "无证据的成分、权重、生效日期一律 null；"
            "不以文件发布日期代替生效日期"),
    }


def gate_status():
    return {
        "ready_for_research_analysis": True,
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "ready_for_3b6_2_3_1_series_build": False,
        "benchmark_fully_reproducible": False,
        "note": "本轮不开放任何门禁",
    }


def main():
    prev = json.loads(PREV_JSON.read_text(encoding="utf-8"))
    prev_by = {f["fund_code"]: f for f in prev["funds"]}
    before_db = db_snapshot()
    before_prev = guard_previous_snapshot()

    EVID.mkdir(parents=True, exist_ok=True)
    image_dir = EVID / "page_images"

    fund_records = []
    all_versions = []
    for code, name in FIFTEEN:
        pf = prev_by.get(code) or {}
        docs = pf.get("archived_documents") or []
        extractions = extract_versions_for_fund(code, pf, image_dir)
        versions = build_versions(code, extractions, pf)
        timeline = build_timeline(code, versions, pf)
        all_versions.extend(versions)

        with_clause = sum(1 for e in extractions if e.get("clause_text"))
        if not docs:
            status = "no_archived_documents"
            reason = ("该基金在上一阶段未取得任何官方归档文件；"
                      "巨潮基金频道仅收录场内品种，管理人官网无可编程接口。"
                      "检索失败不等于官方不存在")
        elif not versions:
            status = "documents_present_but_no_clause"
            reason = "已归档文件均未定位到业绩比较基准条款"
        else:
            status = "audited"
            reason = None

        fund_records.append({
            "fund_code": code,
            "fund_name": name,
            "audit_status": status,
            "audit_reason": reason,
            "documents_scanned": len(extractions),
            "documents_with_clause": with_clause,
            "version_count": len(versions),
            "current_version_id": timeline["current_version_id"],
            "historical_version_count": timeline["historical_version_count"],
            "versions_with_effective_date":
                timeline["versions_with_effective_date"],
            "has_detected_change": timeline["has_detected_change"],
            "timeline_complete": timeline["timeline_complete"],
            "gaps": timeline["gaps"],
            "db_benchmark_text": pf.get("benchmark_raw_text_db"),
            "db_is_reproducible": pf.get("db_is_reproducible"),
            "extractions": extractions,
        })
        print("[%s] docs=%d clause=%d versions=%d status=%s"
              % (code, len(extractions), with_clause, len(versions), status))

    after_db = db_snapshot()
    after_prev = guard_previous_snapshot()
    db_diff = compare_snapshots(before_db, after_db)
    prev_unchanged = before_prev == after_prev

    doc = {
        "phase": PHASE,
        "task": "15只基金业绩比较基准条款提取与历史版本时间线重建",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "input_head": INPUT_HEAD,
        "read_only": True,
        "no_db_write": True,
        "evidence_levels": {
            "L1": "基金管理人官网原始文件",
            "L2": "法定信息披露平台转载",
            "L3": "第三方平台（仅线索）",
            "L4": "无法核验",
        },
        "verification_levels": {
            "verified": "原文、页码、来源、SHA 均可追溯且无缺失",
            "partially_verified": "条款可追溯但存在字段缺失",
            "unverified": "证据不足",
            "conflicting": "正式文件之间存在无法解释的冲突",
        },
        "date_semantics": {
            "document_publish_date": "文件自身披露日期",
            "announcement_date": "公告披露日期",
            "effective_date_from": "基准条款正式生效日期（无证据即 null）",
            "rule": "三者不互相填充；公告日不等于生效日",
        },
        "funds": fund_records,
        "versions": all_versions,
        "summary": summarize(fund_records, all_versions),
        "gates": gate_status(),
        "data_protection": {
            "before": before_db,
            "after": after_db,
            "unchanged": db_diff["identical"],
            "differences": db_diff["differences"],
            "protected_tables": list(PROTECTED_TABLES),
        },
        "previous_stage_untouched": {
            "before": before_prev,
            "after": after_prev,
            "unchanged": prev_unchanged,
        },
    }
    (EVID / "benchmark_clause_extraction.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    tl = {
        "phase": PHASE,
        "generated_at": doc["generated_at"],
        "input_head": INPUT_HEAD,
        "rule": doc["date_semantics"]["rule"],
        "timelines": [
            {
                "fund_code": f["fund_code"],
                "fund_name": f["fund_name"],
                "audit_status": f["audit_status"],
                "version_count": f["version_count"],
                "current_version_id": f["current_version_id"],
                "historical_version_count": f["historical_version_count"],
                "versions_with_effective_date":
                    f["versions_with_effective_date"],
                "has_detected_change": f["has_detected_change"],
                "timeline_complete": f["timeline_complete"],
                "gaps": f["gaps"],
                "versions": [
                    {
                        "benchmark_version_id": v["benchmark_version_id"],
                        "version_status": v["version_status"],
                        "benchmark_raw_text": v["benchmark_raw_text"],
                        "document_publish_date": v["document_publish_date"],
                        "announcement_date": v["announcement_date"],
                        "effective_date_from": v["effective_date_from"],
                        "effective_date_to": v["effective_date_to"],
                        "source_title": v["source_title"],
                        "source_file": v["source_file"],
                        "source_sha256": v["source_sha256"],
                        "source_page": v["source_page"],
                        "evidence_level": v["evidence_level"],
                        "verification_status": v["verification_status"],
                        "missing_evidence": v["missing_evidence"],
                    }
                    for v in all_versions if v["fund_code"] == f["fund_code"]
                ],
            }
            for f in fund_records
        ],
    }
    (EVID / "benchmark_version_timeline.json").write_text(
        json.dumps(tl, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    manifest = build_manifest(doc)
    (EVID / "benchmark_evidence_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    write_markdown(doc)
    write_timeline_markdown(doc, tl)
    write_protection_report(doc)

    print("\nsummary:", json.dumps(doc["summary"], ensure_ascii=False,
                                   indent=1))
    print("db unchanged:", doc["data_protection"]["unchanged"],
          "| prev stage untouched:",
          doc["previous_stage_untouched"]["unchanged"])
    return 0


# ---------------------------------------------------------------- 输出
def build_manifest(doc):
    files = []
    for f in doc["funds"]:
        for e in f["extractions"]:
            files.append({
                "fund_code": e["fund_code"],
                "document_kind": e["document_kind"],
                "title": e["title"],
                "evidence_level": e["evidence_level"],
                "publisher": e["publisher"],
                "raw_file": e["raw_file"],
                "sha256": e["sha256"],
                "document_publish_date": e["document_publish_date"],
                "announcement_date": e["announcement_date"],
                "effective_date": e["effective_date"],
                "clause_page": e["clause_page"],
                "extraction_status": e["extraction_status"],
                "extraction_notes": e["extraction_notes"],
                "has_clause": bool(e.get("clause_text")),
            })
    return {
        "phase": PHASE,
        "generated_at": doc["generated_at"],
        "input_head": INPUT_HEAD,
        "document_count": len(files),
        "documents_with_clause": sum(1 for x in files if x["has_clause"]),
        "files": files,
        "note": ("逐份记录提取状态；skipped_by_document_type 表示该文件类型"
                 "不载基准条款（托管协议）；not_pdf 表示非 PDF 未提取"),
    }


def write_markdown(doc):
    s = doc["summary"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.1.0 业绩比较基准条款提取报告\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s" % doc["generated_at"])
    A("**证据目录**：`reports/evidence/phase3B6_2_3_4_1_0/`\n")
    A("> 本轮只做证据提取与时间线重建，不开放任何门禁，不升级基准可用性。\n")
    A("---\n")
    A("## 1. 汇总\n")
    A("| 项目 | 值 |")
    A("| --- | ---: |")
    A("| 审计基金 | **%d / 15** |" % s["total_funds"])
    A("| 完成审计（有归档文件） | %d |" % s["funds_audited"])
    A("| 取得基准条款的基金 | **%d** |" % s["funds_with_any_clause"])
    A("| 无归档文件的基金 | %d |" % s["funds_without_any_file"])
    A("| 扫描文档数 | %d |" % s["total_documents_scanned"])
    A("| 含条款文档数 | %d |" % s["documents_with_clause"])
    A("| 基准版本总数 | **%d** |" % s["total_versions"])
    A("| current 版本 | %d |" % s["current_versions"])
    A("| historical 版本 | %d |" % s["historical_versions"])
    A("| proposed（变更公告）版本 | %d |" % s["proposed_versions"])
    A("| **有明确生效日期的版本** | **%d** |" % s["versions_with_effective_date"])
    A("| **权重完整的版本** | **%d** |" % s["versions_with_all_weights"])
    A("| 含指数代码的版本 | %d |" % s["versions_with_index_code"])
    A("| 固定收益率加项版本 | %d |" % s["estimated_fixed_rate_versions"])
    A("| 时间线完整 | %d |" % s["timelines_complete"])
    A("| 检出条款变化的基金 | %d |" % s["funds_with_detected_change"])
    A("")
    A("### 1.1 证据等级分布\n")
    A("| 等级 | 版本数 |")
    A("| --- | ---: |")
    for k in EVIDENCE_LEVELS:
        A("| %s | %d |" % (k, s["evidence_level_distribution"].get(k, 0)))
    A("")
    A("### 1.2 验证状态分布\n")
    A("| 状态 | 版本数 |")
    A("| --- | ---: |")
    for k in VERIFICATION:
        A("| `%s` | %d |" % (k, s["verification_status_distribution"].get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 逐只基金状态\n")
    A("| # | 代码 | 名称 | 审计状态 | 扫描 | 含条款 | 版本 | 有生效日 | 时间线完整 |")
    A("| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- |")
    for i, f in enumerate(doc["funds"], 1):
        A("| %d | `%s` | %s | `%s` | %d | %d | %d | %d | %s |" % (
            i, f["fund_code"], f["fund_name"], f["audit_status"],
            f["documents_scanned"], f["documents_with_clause"],
            f["version_count"], f["versions_with_effective_date"],
            "✅" if f["timeline_complete"] else "❌"))
    A("")
    A("---\n")
    A("## 3. 基准版本明细\n")
    for v in doc["versions"]:
        A("### %s（%s）\n" % (v["benchmark_version_id"], v["version_status"]))
        A("- **基金**：`%s`" % v["fund_code"])
        A("- **来源**：%s（%s，第 %s 页）" % (
            v["source_title"], v["evidence_level"], v["source_page"]))
        A("- **原文**：`%s`" % v["benchmark_raw_text"])
        A("- **公式类型**：`%s`｜成分数 %s｜资产权重合计 %s" % (
            v["formula_type"],
            v["component_count"] if v["component_count"] is not None
            else "未拆分",
            v["asset_weight_sum"] if v["asset_weight_sum"] is not None
            else "unknown"))
        A("- **document_publish_date**：%s" % v["document_publish_date"])
        A("- **announcement_date**：%s" % v["announcement_date"])
        A("- **effective_date_from**：`%s`" % (
            v["effective_date_from"] or "unknown"))
        A("- **验证状态**：`%s`" % v["verification_status"])
        if v["missing_evidence"]:
            A("- **缺失证据**：%s" % "；".join(v["missing_evidence"]))
        A("")
        A("| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |")
        A("| --- | --- | ---: | --- | --- |")
        for c in v["components"]:
            A("| %s | %s | %s | %s | %s |" % (
                c["component_name_raw"],
                c["component_type"],
                c["weight"] if c["weight"] is not None else "null",
                c["index_code"] or "null",
                c["return_type"]))
        A("")
    A("---\n")
    A("## 4. 无法提取的基金\n")
    A("| 代码 | 名称 | 状态 | 原因 |")
    A("| --- | --- | --- | --- |")
    n = 0
    for f in doc["funds"]:
        if f["version_count"] > 0:
            continue
        n += 1
        A("| `%s` | %s | `%s` | %s |" % (
            f["fund_code"], f["fund_name"], f["audit_status"],
            f["audit_reason"] or ""))
    A("")
    A("> **检索失败不等于官方不存在。**")
    A("> 巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种，")
    A("> 场外开放式基金未在该频道收录；管理人官网可访问但未提供可编程检索接口。")
    A("")
    A("---\n")
    A("## 5. 门禁\n")
    A("| 门禁 | 值 |")
    A("| --- | --- |")
    for k, v in doc["gates"].items():
        if k == "note":
            continue
        A("| `%s` | **%s** |" % (k, str(v).lower()))
    A("")
    (EVID / "benchmark_clause_extraction.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_timeline_markdown(doc, tl):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.1.0 基准版本时间线\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % doc["generated_at"])
    A("> %s\n" % tl["rule"])
    A("---\n")
    for t in tl["timelines"]:
        A("## %s %s\n" % (t["fund_code"], t["fund_name"]))
        A("- 审计状态：`%s`" % t["audit_status"])
        A("- 版本数：%d（current %s / historical %d / proposed %d）" % (
            t["version_count"], t["current_version_id"] or "—",
            t["historical_version_count"],
            sum(1 for v in t["versions"]
                if v["version_status"] == "proposed")))
        A("- 有明确生效日期的版本：%d" % t["versions_with_effective_date"])
        A("- 检出条款变化：%s" % ("是" if t["has_detected_change"] else "否"))
        A("- 时间线完整：%s" % ("是" if t["timeline_complete"] else "**否**"))
        if t["gaps"]:
            A("- **缺口**：")
            for g in t["gaps"]:
                A("  - %s" % g)
        A("")
        if t["versions"]:
            A("| 版本 | 状态 | 来源 | 文件披露日 | 公告日 | 生效日 | 验证 |")
            A("| --- | --- | --- | --- | --- | --- | --- |")
            for v in t["versions"]:
                A("| %s | %s | %s | %s | %s | %s | %s |" % (
                    v["benchmark_version_id"], v["version_status"],
                    (v.get("source_title") or "")[:28],
                    v["document_publish_date"] or "—",
                    v["announcement_date"] or "—",
                    v["effective_date_from"] or "**unknown**",
                    v["verification_status"]))
            A("")
    (EVID / "benchmark_version_timeline.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_protection_report(doc):
    d = doc["data_protection"]
    b, a = d["before"], d["after"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.1.0 数据保护报告\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % doc["generated_at"])
    A("---\n")
    A("## 1. 数据库前后指纹\n")
    A("只读连接 `mode=ro`；行数与整表内容指纹双重比对。\n")
    A("| 表 | 行数 | 指纹一致 |")
    A("| --- | ---: | --- |")
    for t in d["protected_tables"]:
        bt, at = b["tables"][t], a["tables"][t]
        A("| `%s` | %d | %s |" % (
            t, bt["row_count"],
            "✅" if bt["content_sha256"] == at["content_sha256"] else "❌"))
    A("")
    A("| 检查项 | 值 |")
    A("| --- | --- |")
    A("| `integrity_check` | %s |" % b["integrity_check"])
    A("| `foreign_key_check` | %d |" % b["foreign_key_check"])
    A("| **总体一致** | **%s** |" % ("是" if d["unchanged"] else "否"))
    A("")
    A("---\n")
    A("## 2. 上一阶段封板文件未被覆盖\n")
    pb = doc["previous_stage_untouched"]
    A("| 文件 | SHA256 |")
    A("| --- | --- |")
    for k, v in pb["before"].items():
        if k.startswith("__") or v is None:
            continue
        A("| `%s` | `%s` |" % (k, v[:32] + "…"))
    A("")
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| 191 份原始文件数量 | %s |"
      % pb["before"].get("__raw_count__", "—"))
    A("| 原始文件聚合 SHA256 | `%s` |"
      % (pb["before"].get("__raw_aggregate_sha256__") or "—")[:32])
    A("| **前后完全一致** | **%s** |"
      % ("是" if pb["unchanged"] else "否"))
    A("")
    A("---\n")
    A("## 3. 本轮写入行为\n")
    A("| 操作 | 次数 |")
    A("| --- | ---: |")
    A("| 网络请求 | **0** |")
    A("| 数据库写入 | **0** |")
    A("| 修改 191 份原始文件 | **0** |")
    A("| 修改上一阶段封板报告 | **0** |")
    A("| 覆盖业务代码 | **0** |")
    A("")
    (EVID / "data_protection_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 变更公告专项
def extract_change_notice_row(pdf_path, fund_keywords):
    """从多基金变更公告中提取本基金的变更说明或对照表行。

    公告结构有两种可用形态：
    A) 后文逐只说明（如「15、富国天惠…（1）调整…权重从70%提高到90%」）；
    B) 前文多基金对照表（无表头，列被横向拆散）。
    优先取 A（表述明确），其次取 B 的合并行。
    两者都必须带页码与原文，供人工复核。
    """
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "reason": "pdfplumber 不可用"}
    path = Path(pdf_path)
    if not path.exists():
        return {"ok": False, "reason": "文件不存在"}
    if isinstance(fund_keywords, str):
        fund_keywords = [fund_keywords]
    fund_keywords = [k for k in fund_keywords if k]

    narrative = None
    table_row = None
    try:
        with pdfplumber.open(str(path)) as pdf:
            for pno, pg in enumerate(pdf.pages, 1):
                txt = pg.extract_text() or ""
                if not any(k in txt for k in fund_keywords):
                    continue
                lines = [re.sub(r"[ \t]+", " ", x).strip()
                         for x in txt.splitlines()]
                lines = [x for x in lines if x]
                for i, ln in enumerate(lines):
                    if not any(k in ln for k in fund_keywords):
                        continue
                    is_numbered = bool(re.match(r"^\d{1,2}\s*、", ln))
                    if is_numbered and narrative is None:
                        # 形态 A：逐只说明，向后合并到下一个序号行
                        buf = [ln]
                        for nxt in lines[i + 1: i + 12]:
                            if re.match(r"^\d{1,2}\s*、", nxt):
                                break
                            buf.append(nxt)
                        merged = " ".join(buf)
                        if re.search(r"\d+(?:\.\d+)?\s*%", merged):
                            narrative = {
                                "page": pno,
                                "merged_row": merged,
                                "raw_line": ln,
                                "continuation": buf[1:],
                                "matched_keyword":
                                    next(k for k in fund_keywords if k in ln),
                                "form": "narrative",
                            }
                    elif not is_numbered and table_row is None:
                        # 形态 B：对照表行，向后合并若干续行
                        buf = [ln]
                        for nxt in lines[i + 1: i + 5]:
                            if re.match(r"^\d{1,2}\s", nxt) and \
                                    "指数" not in nxt[:12]:
                                break
                            buf.append(nxt)
                            merged = " ".join(buf)
                            if len(re.findall(r"\d+(?:\.\d+)?\s*%",
                                              merged)) >= 5:
                                break
                        merged = " ".join(buf)
                        if len(re.findall(r"\d+(?:\.\d+)?\s*%",
                                          merged)) >= 3:
                            table_row = {
                                "page": pno,
                                "merged_row": merged,
                                "raw_line": ln,
                                "continuation": buf[1:],
                                "matched_keyword":
                                    next(k for k in fund_keywords if k in ln),
                                "form": "table_row",
                            }
                if narrative:
                    break
        chosen = narrative or table_row
        if not chosen:
            return {"ok": False, "reason": "未定位到本基金的变更说明或对照行"}
        chosen["ok"] = True
        chosen["both_forms_found"] = bool(narrative and table_row)
        chosen["note"] = (
            "形态为逐只说明，明确写出权重变化，可直接引用"
            if chosen["form"] == "narrative" else
            "形态为多基金对照表，列被横向拆散，原/新基准列边界需人工复核")
        return chosen
    except Exception as exc:
        return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}


if __name__ == "__main__":
    raise SystemExit(main())
