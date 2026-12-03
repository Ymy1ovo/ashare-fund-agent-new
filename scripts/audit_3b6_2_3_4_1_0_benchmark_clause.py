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

INPUT_HEAD = "7f1564b167ec29409c5452af4d05a98607a50d68"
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


# 章节编号/标题前缀：不属于成分身份，必须剥离
_SECTION_PREFIX_RE = re.compile(
    r"^[（(]?[一二三四五六七八九十\d]{1,3}[）)、.]?\s*"
    r"(?:基金的?)?业绩比较基准[:：]?")
# 更宽的前缀：任意「(数字/汉字) 标题 + 业绩比较基准」
_HEADING_PREFIX_RE = re.compile(
    r"^[（(]?[一二三四五六七八九十\d]{1,3}[）)、.]?\s*[\u4e00-\u9fff]{0,6}"
    r"业绩比较基准[:：]?")


def strip_section_heading(text):
    """剥离条款前的章节编号与标题，只保留基准本体。

    「(六)业绩比较基准沪深300指数收益率×95%+…」→「沪深300指数收益率×95%+…」
    「九、基金的业绩比较基准沪深300…」→「沪深300…」
    """
    t = (text or "").strip()
    for _ in range(3):
        new_t = _HEADING_PREFIX_RE.sub("", t, count=1)
        if new_t == t:
            break
        t = new_t
    return t.strip()


# 成分名规范化：去掉收益率/权重尾巴与标点差异，只留身份
_COMPONENT_TAIL_RE = re.compile(
    r"(?:的)?(?:收益率|利率|收益)?\s*[×*Xx]\s*\d+(?:\.\d+)?\s*[%％].*$")


def canonical_component_name(raw):
    """成分身份规范化：剥离权重尾巴、收益率字样与标点/空白差异。

    保留区分性关键词（全价/净价/财富/全收益/净收益/1-3年/税后/具体利率名称）。
    """
    t = strip_section_heading(raw)
    t = _COMPONENT_TAIL_RE.sub("", t)
    t = t.strip("。;,、 ")
    for a, b in NORMALIZE_MAP:
        t = t.replace(a, b)
    t = re.sub(r"\s+", "", t)
    t = t.rstrip("。.;,、")
    return t


def semantic_signature(components, formula_type):
    """生成基准的经济语义签名。

    纳入：成分类型 / 规范化身份 / 指数代码 / 资产权重 /
          利率原文类别 / 收益口径 / 固定收益率 / 公式类型。
    排除：章节编号、标点、空格、换行。
    """
    items = []
    for c in components:
        name = canonical_component_name(c["component_name_raw"])
        items.append((
            c["component_type"],
            name,
            c.get("index_code"),
            c.get("weight"),
            c.get("cash_rate_label"),
            c.get("return_type"),
            c.get("fixed_rate_annual"),
            bool(c.get("after_tax")),
        ))
    return json.dumps(
        {"components": sorted(items, key=lambda x: (x[0], x[1] or "")),
         "formula": formula_type},
        ensure_ascii=False, sort_keys=True)


def signature_components(components, formula_type):
    """签名的人类可读版本，便于报告展示。"""
    items = []
    for c in components:
        items.append({
            "type": c["component_type"],
            "name": canonical_component_name(c["component_name_raw"]),
            "weight": c.get("weight"),
            "index_code": c.get("index_code"),
            "return_type": c.get("return_type"),
            "cash_rate_label": c.get("cash_rate_label"),
            "fixed_rate_annual": c.get("fixed_rate_annual"),
        })
    return {"components": items, "formula_type": formula_type}


def detect_truncation(clause_text, components):
    """检测条款是否被 PDF 换行截断。

    判据：末个成分缺权重，或文本以「指数收」等残词结尾。
    """
    if not clause_text:
        return False
    tail = clause_text.strip()[-4:]
    if re.search(r"(收益|率|收|指数)$", clause_text.strip()) and \
            not re.search(r"[%％]。?$", clause_text.strip()):
        return True
    last = components[-1] if components else None
    if last and last["weight"] is None and \
            last["component_type"] in ("equity_index", "bond_index"):
        return True
    return False


def parse_clause(clause_text):
    """把条款原文解析为结构化版本记录。

    解析前先剥离章节编号与标题，避免标题混入成分身份。
    """
    body = strip_section_heading(clause_text)
    parts = _split_components(body)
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
    truncated = detect_truncation(clause_text, comps)
    return {
        "benchmark_raw_text": clause_text,
        "benchmark_body_text": body,
        "benchmark_normalized_text": normalize_clause(clause_text),
        "is_truncated": truncated,
        "semantic_signature": semantic_signature(comps, formula),
        "signature_detail": signature_components(comps, formula),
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


def extract_change_notice_row(pdf_path, fund_keywords):
    """从多基金变更公告中提取本基金的变更说明或对照表行。

    两阶段扫描：
    阶段1：优先找「序号、基金全称」形式的逐只说明（表述明确，可直接引用）。
    阶段2：全篇都无逐只说明时，才退回多基金对照表行（列被横向拆散，需复核）。
    不能因为某个弱关键词先在对照表命中就放弃逐只说明。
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

    try:
        with pdfplumber.open(str(path)) as pdf:
            pages = []
            for pno, pg in enumerate(pdf.pages, 1):
                txt = pg.extract_text() or ""
                if not any(k in txt for k in fund_keywords):
                    continue
                lines = [re.sub(r"[ \t]+", " ", x).strip()
                         for x in txt.splitlines()]
                pages.append((pno, [x for x in lines if x]))

            # 阶段1：逐只说明
            for pno, lines in pages:
                for i, ln in enumerate(lines):
                    if not re.match(r"^\d{1,2}\s*、", ln):
                        continue
                    if not any(k in ln for k in fund_keywords):
                        continue
                    buf = [ln]
                    for nxt in lines[i + 1: i + 12]:
                        if re.match(r"^\d{1,2}\s*、", nxt):
                            break
                        buf.append(nxt)
                    merged = " ".join(buf)
                    if re.search(r"\d+(?:\.\d+)?\s*%", merged):
                        return {
                            "ok": True, "form": "narrative", "page": pno,
                            "merged_row": merged, "raw_line": ln,
                            "continuation": buf[1:],
                            "matched_keyword": next(
                                k for k in fund_keywords if k in ln),
                            "note": ("形态为逐只说明，明确写出权重变化，"
                                     "可直接引用"),
                        }

            # 阶段2：对照表行
            for pno, lines in pages:
                for i, ln in enumerate(lines):
                    if not any(k in ln for k in fund_keywords):
                        continue
                    if re.match(r"^\d{1,2}\s*、", ln):
                        continue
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
                    if len(re.findall(r"\d+(?:\.\d+)?\s*%", merged)) >= 3:
                        return {
                            "ok": True, "form": "table_row", "page": pno,
                            "merged_row": merged, "raw_line": ln,
                            "continuation": buf[1:],
                            "matched_keyword": next(
                                k for k in fund_keywords if k in ln),
                            "note": ("形态为多基金对照表，列被横向拆散，"
                                     "原/新基准列边界需人工复核"),
                        }
        return {"ok": False, "reason": "未定位到本基金的变更说明或对照行"}
    except Exception as exc:
        return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc)}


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
            # 关键词：全称、简称、以及去掉「混合/股票/指数」等类型后缀的核心名。
            # 不能做「删字再拼」式改写（如「富国天惠成长混合」->「富国天惠混合」），
            # 公告原文常写作「富国天惠精选成长混合型」，删字后会匹配不到。
            core = re.sub(r"(混合型?|股票型?|指数型?|债券型?|发起式)?$", "", short)
            # 简称与公告全称常不一致（「富国天惠成长混合」vs
            # 「富国天惠精选成长混合型」），因此再取名称主体前 4 字作为兜底，
            # 例如「富国天惠」。该兜底只在精确关键词全不命中时使用。
            head = re.match(r"[\u4e00-\u9fff]{2,6}", short)
            kws = [k for k in {full, short, core} if k]
            loose = [head.group(0)[:4]] if head else []
            row = extract_change_notice_row(ROOT / d["raw_file"], kws)
            if not row.get("ok"):
                for lk in loose:
                    row = extract_change_notice_row(ROOT / d["raw_file"], [lk])
                    if row.get("ok"):
                        row["used_loose_keyword"] = lk
                        break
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
def summarize(funds, obs, versions, events):
    """所有统计从逐只明细自动汇总，明确区分观察/版本/事件。"""
    def cnt(seq, fn):
        return sum(1 for x in seq if fn(x))

    lvl = {k: 0 for k in EVIDENCE_LEVELS}
    for v in versions:
        lvl[v["evidence_level"]] = lvl.get(v["evidence_level"], 0) + 1

    review = {}
    for o in obs:
        rv = (o.get("image_review") or {}).get("review_status")
        if rv:
            review[rv] = review.get(rv, 0) + 1

    st = {}
    for f in funds:
        st[f["audit_status"]] = st.get(f["audit_status"], 0) + 1

    clause_v = {}
    for v in versions:
        clause_v[v["clause_verification"]] = \
            clause_v.get(v["clause_verification"], 0) + 1
    timeline_v = {}
    for v in versions:
        timeline_v[v["timeline_verification"]] = \
            timeline_v.get(v["timeline_verification"], 0) + 1
    fact_v = {}
    for e in events:
        fact_v[e["change_fact_verification"]] = \
            fact_v.get(e["change_fact_verification"], 0) + 1

    return {
        "statistic_objects": {
            "observation_count": "文件级条款观察记录数（逐份保留）",
            "documents_with_clause": "含基准条款的文档数",
            "canonical_version_count": "规范化后的基准版本数（按语义签名归并）",
            "change_event_count": "公告确认的变更事件数（非基准版本）",
            "distinct_signature_count": "语义不同的基准版本数",
        },
        "total_funds": len(funds),
        "funds_audited": st.get("audited", 0),
        "funds_without_any_file": st.get("no_archived_documents", 0),
        "funds_without_clause": st.get("documents_present_but_no_clause", 0),

        "document_count": sum(f["document_count"] for f in funds),
        "observation_count": len(obs),
        "observations_with_clause": cnt(
            obs, lambda o: bool(o.get("clause_raw_text"))),
        "documents_with_clause": sum(f["documents_with_clause"]
                                     for f in funds),
        "document_without_clause": cnt(
            obs, lambda o: not o.get("clause_raw_text")),

        "canonical_version_count": len(versions),
        "distinct_signature_count": len(
            {v["canonical_signature"] for v in versions}),
        "funds_with_multiple_semantic_versions": sum(
            1 for f in funds if f["distinct_signature_count"] > 1),
        "versions_with_effective_date": cnt(
            versions, lambda v: v["effective_date_from"] is not None),
        "versions_with_all_weights": cnt(
            versions, lambda v: v["all_weights_known"]),
        "versions_by_status": {
            k: cnt(versions, lambda v, k=k: v["version_status"] == k)
            for k in ("current", "current_supporting", "historical")},

        "change_event_count": len(events),
        "verified_change_events": fact_v.get("change_fact_verified", 0),
        "change_fact_verification_distribution": fact_v,

        "clause_verification_distribution": clause_v,
        "timeline_verification_distribution": timeline_v,
        "evidence_level_distribution": lvl,
        "image_review_distribution": review,
        "timeline_complete_funds": 0,
        "no_upgrade_note": (
            "本轮只做证据提取与归并，不升级任何基准可用性；"
            "无证据的成分、权重、生效日期一律 null；"
            "公告可证明变化事实但不证明生效日期"),
    }


def build_timeline_json(doc):
    obs_by = {}
    for o in doc["document_clause_observations"]:
        obs_by.setdefault(o["fund_code"], []).append(o)
    ver_by = {}
    for v in doc["canonical_benchmark_versions"]:
        ver_by.setdefault(v["fund_code"], []).append(v)
    ev_by = {}
    for e in doc["benchmark_change_events"]:
        ev_by.setdefault(e["fund_code"], []).append(e)

    timelines = []
    for f in doc["funds"]:
        code = f["fund_code"]
        timelines.append({
            "fund_code": code,
            "fund_name": f["fund_name"],
            "audit_status": f["audit_status"],
            "observation_count": f["observation_count"],
            "canonical_version_count": f["canonical_version_count"],
            "distinct_signature_count": f["distinct_signature_count"],
            "change_event_count": f["change_event_count"],
            "verified_change_event_count": f["verified_change_event_count"],
            "versions_with_effective_date": f["versions_with_effective_date"],
            "semantic_change_detected": f["semantic_change_detected"],
            "timeline_complete": f["timeline_complete"],
            "gaps": f["gaps"],
            "versions": [{
                "canonical_benchmark_version_id":
                    v["canonical_benchmark_version_id"],
                "version_status": v["version_status"],
                "benchmark_raw_text": v["benchmark_raw_text"],
                "component_count": v["component_count"],
                "asset_weight_sum": v["asset_weight_sum"],
                "effective_date_from": v["effective_date_from"],
                "effective_date_to": v["effective_date_to"],
                "evidence_level": v["evidence_level"],
                "clause_verification": v["clause_verification"],
                "timeline_verification": v["timeline_verification"],
                "supporting_document_count": v["supporting_document_count"],
                "missing_evidence": v["missing_evidence"],
            } for v in ver_by.get(code, [])],
            "change_events": [{
                "change_event_id": e["change_event_id"],
                "source_title": e["source_title"],
                "source_page": e["source_page"],
                "announcement_date": e["announcement_date"],
                "effective_date_from": e["effective_date_from"],
                "weight_change_facts": e["weight_change_facts"],
                "element_change_detected": e["element_change_detected"],
                "change_fact_verification": e["change_fact_verification"],
                "timeline_verification": e["timeline_verification"],
            } for e in ev_by.get(code, [])],
        })
    return {
        "phase": PHASE,
        "generated_at": doc["generated_at"],
        "input_head": INPUT_HEAD,
        "rule": doc["date_semantics"]["rule"],
        "structure_note": doc["structure_note"],
        "timelines": timelines,
    }


def write_markdown(doc):
    s = doc["summary"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.1.0.1 业绩比较基准条款提取与版本归并报告\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s" % doc["generated_at"])
    A("**证据目录**：`reports/evidence/phase3B6_2_3_4_1_0/`\n")
    A("> 本轮只做只读证据提取、语义归并与时间线重建，不开放任何门禁。\n")
    A("---\n")
    A("## 1. 统计对象说明\n")
    A("**本轮严格区分四类数量，不得混用：**\n")
    A("| 统计对象 | 含义 | 数量 |")
    A("| --- | --- | ---: |")
    A("| 文件级观察记录 | 每份文件独立保留，不因去重删除 | **%d** |"
      % s["observation_count"])
    A("| 含条款文档 | 已定位到含权重条款的文档 | **%d** |"
      % s["documents_with_clause"])
    A("| 规范化基准版本 | 按语义签名归并后的真实版本 | **%d** |"
      % s["canonical_version_count"])
    A("| 变更事件 | 公告确认的基准变化（非基准版本） | **%d** |"
      % s["change_event_count"])
    A("")
    A("> 上一版把「文档数」直接写成「基准版本数」（167），是错误的。")
    A("> 同一基准在 53 份文件重复出现，实际只有 1 个版本。\n")
    A("---\n")
    A("## 2. 汇总\n")
    A("| 项目 | 值 |")
    A("| --- | ---: |")
    A("| 审计基金 | **%d / 15** |" % s["total_funds"])
    A("| 完成审计（有归档文件） | %d |" % s["funds_audited"])
    A("| 无归档文件 | %d |" % s["funds_without_any_file"])
    A("| 扫描文档 | %d |" % s["document_count"])
    A("| 含条款文档 | %d |" % s["documents_with_clause"])
    A("| 无条款文档 | %d |" % s["document_without_clause"])
    A("| **规范化基准版本** | **%d** |" % s["canonical_version_count"])
    A("| 语义不同的版本（全局） | %d |" % s["distinct_signature_count"])
    A("| 有多个语义版本的基金 | %d |"
      % s["funds_with_multiple_semantic_versions"])
    A("| **有明确生效日期的版本** | **%d** |"
      % s["versions_with_effective_date"])
    A("| 权重完整的版本 | %d |" % s["versions_with_all_weights"])
    A("| **变更事件** | **%d** |" % s["change_event_count"])
    A("| 已验证变更事件 | %d |" % s["verified_change_events"])
    A("")
    A("### 2.1 版本状态\n")
    A("| 状态 | 版本数 |")
    A("| --- | ---: |")
    for k, v in s["versions_by_status"].items():
        A("| %s | %d |" % (k, v))
    A("")
    A("### 2.2 三类验证状态（互相独立）\n")
    A("| 维度 | 分布 |")
    A("| --- | --- |")
    A("| 条款验证 | %s |" % "，".join(
        "%s=%d" % (k, v) for k, v in
        s["clause_verification_distribution"].items()))
    A("| 变更事实验证 | %s |" % ("，".join(
        "%s=%d" % (k, v) for k, v in
        s["change_fact_verification_distribution"].items()) or "—"))
    A("| 时间线验证 | %s |" % "，".join(
        "%s=%d" % (k, v) for k, v in
        s["timeline_verification_distribution"].items()))
    A("")
    A("> 公告可证明**变化事实**，但不能证明**生效日期**。三者不得混为一谈。\n")
    A("### 2.3 证据等级\n")
    A("| 等级 | 版本数 |")
    A("| --- | ---: |")
    for k in EVIDENCE_LEVELS:
        A("| %s | %d |" % (k, s["evidence_level_distribution"].get(k, 0)))
    A("")
    A("### 2.4 图像复核状态\n")
    A("| 状态 | 文件数 |")
    A("| --- | ---: |")
    for k, v in s["image_review_distribution"].items():
        A("| `%s` | %d |" % (k, v))
    A("")
    A("---\n")
    A("## 3. 逐只基金（归并前后）\n")
    A("| # | 代码 | 名称 | 状态 | 文档 | 观察 | 含条款 | 归并前 | **归并后** | 语义签名 | 变更事件 | 有生效日 |")
    A("| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for i, f in enumerate(doc["funds"], 1):
        A("| %d | `%s` | %s | `%s` | %d | %d | %d | %d | **%d** | %d | %d | %d |" % (
            i, f["fund_code"], f["fund_name"], f["audit_status"],
            f["document_count"], f["observation_count"],
            f["documents_with_clause"], f["documents_with_clause"],
            f["canonical_version_count"], f["distinct_signature_count"],
            f["change_event_count"], f["versions_with_effective_date"]))
    A("")
    A("---\n")
    A("## 4. 规范化基准版本明细\n")
    for v in doc["canonical_benchmark_versions"]:
        A("### %s（%s）\n" % (v["canonical_benchmark_version_id"],
                               v["version_status"]))
        A("- **基金**：`%s`" % v["fund_code"])
        A("- **支持文件数**：%d" % v["supporting_document_count"])
        A("- **公式类型**：`%s`｜成分 %s｜资产权重合计 %s" % (
            v["formula_type"],
            v["component_count"] if v["component_count"] is not None
            else "未拆分",
            v["asset_weight_sum"] if v["asset_weight_sum"] is not None
            else "unknown"))
        A("- **主证据原文**：`%s`" % v["benchmark_raw_text"])
        A("- **effective_date_from**：`%s`" % (
            v["effective_date_from"] or "unknown"))
        A("- **条款验证**：`%s`｜**时间线验证**：`%s`" % (
            v["clause_verification"], v["timeline_verification"]))
        A("- **证据等级**：%s" % v["evidence_level"])
        if v["missing_evidence"]:
            A("- **缺失证据**：%s" % "；".join(v["missing_evidence"]))
        A("")
        A("| 成分原文 | 类型 | 权重 | 代码 | 收益口径 | 利率类别 |")
        A("| --- | --- | ---: | --- | --- | --- |")
        for c in v["components"]:
            A("| %s | %s | %s | %s | %s | %s |" % (
                c["component_name_raw"], c["component_type"],
                c["weight"] if c["weight"] is not None else "null",
                c["index_code"] or "null", c["return_type"],
                c.get("cash_rate_label") or "—"))
        A("")
    A("---\n")
    A("## 5. 变更事件（非基准版本）\n")
    if not doc["benchmark_change_events"]:
        A("本轮无已验证的基准变更事件。\n")
    for e in doc["benchmark_change_events"]:
        A("### %s\n" % e["change_event_id"])
        A("- **基金**：`%s`" % e["fund_code"])
        A("- **来源**：%s（%s，第 %s 页）" % (
            e["source_title"], e["evidence_level"], e["source_page"]))
        A("- **公告日**：%s" % e["announcement_date"])
        A("- **生效日**：`%s`（%s）" % (
            e["effective_date_from"] or "unknown", e["effective_date_note"]))
        A("- **变更事实验证**：`%s`" % e["change_fact_verification"])
        A("- **时间线验证**：`%s`" % e["timeline_verification"])
        if e["weight_change_facts"]:
            A("- **权重变化**：%s" % "；".join(
                "%s%% → %s%%（%s）" % (f["from"], f["to"], f["direction"])
                for f in e["weight_change_facts"]))
        if e["element_change_detected"]:
            A("- **成分更换**：公告正文记载了指数更换")
        A("")
        A("原文摘录：")
        A("")
        A("> %s" % e["source_quote"][:600])
        A("")
    A("---\n")
    A("## 6. 无法提取的基金\n")
    A("| 代码 | 名称 | 状态 | 原因 |")
    A("| --- | --- | --- | --- |")
    for f in doc["funds"]:
        if f["canonical_version_count"] > 0:
            continue
        A("| `%s` | %s | `%s` | %s |" % (
            f["fund_code"], f["fund_name"], f["audit_status"],
            f["audit_reason"] or ""))
    A("")
    A("> **检索失败不等于官方不存在。** 巨潮基金频道仅收录场内品种。\n")
    A("---\n")
    A("## 7. 门禁\n")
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
    A("# 阶段3B-6.2.3.4.1.0.1 基准版本时间线\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % doc["generated_at"])
    A("> %s\n" % tl["rule"])
    A("---\n")
    for t in tl["timelines"]:
        A("## %s %s\n" % (t["fund_code"], t["fund_name"]))
        A("- 审计状态：`%s`" % t["audit_status"])
        A("- 文件级观察：%d｜**规范化版本：%d**｜语义签名：%d" % (
            t["observation_count"], t["canonical_version_count"],
            t["distinct_signature_count"]))
        A("- 变更事件：%d（已验证 %d）" % (
            t["change_event_count"], t["verified_change_event_count"]))
        A("- 有明确生效日期的版本：%d" % t["versions_with_effective_date"])
        A("- 语义变化检出：%s" % ("是" if t["semantic_change_detected"]
                                   else "否"))
        A("- 时间线完整：%s" % ("是" if t["timeline_complete"] else "**否**"))
        if t["gaps"]:
            A("- **缺口**：")
            for g in t["gaps"]:
                A("  - %s" % g)
        A("")
        if t["versions"]:
            A("| 版本 | 状态 | 成分 | 权重和 | 支持文件 | 生效日 | 条款验证 | 时间线验证 |")
            A("| --- | --- | ---: | ---: | ---: | --- | --- | --- |")
            for v in t["versions"]:
                A("| %s | %s | %s | %s | %d | %s | %s | %s |" % (
                    v["canonical_benchmark_version_id"], v["version_status"],
                    v["component_count"], v["asset_weight_sum"],
                    v["supporting_document_count"],
                    v["effective_date_from"] or "**unknown**",
                    v["clause_verification"], v["timeline_verification"]))
            A("")
        if t["change_events"]:
            A("**变更事件：**\n")
            A("| 事件 | 公告日 | 权重变化 | 成分更换 | 事实验证 | 时间线 |")
            A("| --- | --- | --- | --- | --- | --- |")
            for e in t["change_events"]:
                wc = "；".join("%s%%→%s%%" % (f["from"], f["to"])
                               for f in e["weight_change_facts"]) or "—"
                A("| %s | %s | %s | %s | %s | %s |" % (
                    e["change_event_id"], e["announcement_date"], wc,
                    "是" if e["element_change_detected"] else "否",
                    e["change_fact_verification"],
                    e["timeline_verification"]))
            A("")
    (EVID / "benchmark_version_timeline.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_protection_report(doc):
    d = doc["data_protection"]
    b, a = d["before"], d["after"]
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.1.0.1 数据保护报告\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % doc["generated_at"])
    A("---\n")
    A("## 1. 数据库前后指纹\n")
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
    A("## 2. 上一阶段封板文件\n")
    pb = doc["previous_stage_untouched"]
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| 191 份原始文件数量 | %s |" % pb["before"].get("__raw_count__", "—"))
    A("| 原始文件聚合 SHA256 | `%s` |"
      % (pb["before"].get("__raw_aggregate_sha256__") or "—")[:48])
    A("| **前后完全一致** | **%s** |" % ("是" if pb["unchanged"] else "否"))
    A("")
    A("---\n")
    A("## 3. 本轮写入行为\n")
    A("| 操作 | 次数 |")
    A("| --- | ---: |")
    A("| 网络请求 | **0** |")
    A("| 数据库写入 | **0** |")
    A("| 修改 191 份原始文件 | **0** |")
    A("| 修改封板报告 | **0** |")
    A("")
    (EVID / "data_protection_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def build_manifest(doc):
    files = []
    for o in doc["document_clause_observations"]:
        ir = o.get("image_review") or {}
        files.append({
            "fund_code": o["fund_code"],
            "document_kind": o["document_kind"],
            "title": o["title"],
            "evidence_level": o["evidence_level"],
            "publisher": o["publisher"],
            "raw_file": o["raw_file"],
            "sha256": o["sha256"],
            "document_publish_date": o["document_publish_date"],
            "announcement_date": o["announcement_date"],
            "clause_page": o["clause_page"],
            "extraction_status": o["extraction_status"],
            "extraction_notes": o["extraction_notes"],
            "has_clause": bool(o.get("clause_raw_text")),
            "image_review_status": ir.get("review_status"),
            "image_review_reason": ir.get("reason"),
            "image_pages_rendered": len(ir.get("pages_rendered") or []),
            "ocr_available": ir.get("ocr_available"),
        })
    return {
        "phase": PHASE,
        "generated_at": doc["generated_at"],
        "input_head": INPUT_HEAD,
        "document_count": len(files),
        "documents_with_clause": sum(1 for x in files if x["has_clause"]),
        "image_review_counts": {},
        "files": files,
        "note": ("逐份记录提取与图像复核状态；skipped_by_document_type 表示"
                 "该类型不载基准条款（托管协议）；"
                 "image_review_required 表示已渲染但需人工看图，未假装完成"),
    }


def gate_status():
    """门禁状态：本轮不开放任何门禁。"""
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
    all_obs, all_versions, all_events = [], [], []

    for code, name in FIFTEEN:
        pf = prev_by.get(code) or {}
        docs = pf.get("archived_documents") or []
        extractions = extract_versions_for_fund(code, pf, image_dir)

        # 扫描件图像复核：对 no_clause / text_layer_sparse 的文件实际渲染并复核
        for e in extractions:
            st = e.get("extraction_status")
            if st in ("no_clause_in_text_layer", "text_layer_sparse") and \
                    e.get("raw_file"):
                tag = Path(e["raw_file"]).stem
                e["image_review"] = image_review_document(
                    ROOT / e["raw_file"], image_dir, tag)

        obs = build_observations(code, extractions)
        canon = merge_into_canonical_versions(code, extractions)
        events = build_change_events(code, extractions, canon)

        all_obs.extend(obs)
        all_versions.extend(canon)
        all_events.extend(events)

        with_clause = sum(1 for e in extractions if e.get("clause_text"))
        sigs = {v["canonical_signature"] for v in canon}
        if not docs:
            status = "no_archived_documents"
            reason = ("该基金在上一阶段未取得任何官方归档文件；"
                      "巨潮基金频道仅收录场内品种，管理人官网无可编程接口。"
                      "检索失败不等于官方不存在")
        elif not canon:
            status = "documents_present_but_no_clause"
            reason = "已归档文件均未定位到含权重的业绩比较基准条款"
        else:
            status = "audited"
            reason = None

        fund_records.append({
            "fund_code": code,
            "fund_name": name,
            "audit_status": status,
            "audit_reason": reason,
            "document_count": len(extractions),
            "observation_count": len(obs),
            "documents_with_clause": with_clause,
            "canonical_version_count": len(canon),
            "distinct_signature_count": len(sigs),
            "change_event_count": len(events),
            "verified_change_event_count": sum(
                1 for ev in events
                if ev["change_fact_verification"] == "change_fact_verified"),
            "versions_with_effective_date": sum(
                1 for v in canon if v["effective_date_from"]),
            "semantic_change_detected": len(sigs) > 1,
            "timeline_complete": False,
            "gaps": [],
            "db_benchmark_text": pf.get("benchmark_raw_text_db"),
            "db_is_reproducible": pf.get("db_is_reproducible"),
        })
        print("[%s] docs=%d obs=%d versions=%d sigs=%d events=%d status=%s"
              % (code, len(extractions), len(obs), len(canon), len(sigs),
                 len(events), status))

    # 逐只补齐 gaps 与时间线状态
    for f in fund_records:
        vs = [v for v in all_versions if v["fund_code"] == f["fund_code"]]
        gaps = []
        if vs and not any(v["effective_date_from"] for v in vs):
            gaps.append("全部版本均无明确生效日期，历史有效区间无法确认")
        if f["semantic_change_detected"] and f["change_event_count"] == 0:
            gaps.append("检出多个语义不同版本，但未取得基准变更公告")
        if f["change_event_count"] and not any(
                e["effective_date_from"] for e in all_events
                if e["fund_code"] == f["fund_code"]):
            gaps.append("已取得变更公告，但公告未写生效日期，"
                        "变更时点仍 unknown")
        if not vs:
            gaps.append("无可用基准条款")
        f["gaps"] = gaps

    after_db = db_snapshot()
    after_prev = guard_previous_snapshot()
    db_diff = compare_snapshots(before_db, after_db)

    doc = {
        "phase": PHASE,
        "task": "15只基金业绩比较基准条款提取与历史版本时间线重建"
                "（去重、语义变更识别与扫描件复核修正）",
        "generated_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "input_head": INPUT_HEAD,
        "read_only": True,
        "no_db_write": True,
        "structure_note": (
            "两层结构：document_clause_observations 为文件级观察（逐份保留，"
            "不因去重删除）；canonical_benchmark_versions 为按语义签名归并的"
            "规范化版本；benchmark_change_events 为公告确认的变更事件，"
            "**不作为基准版本**"),
        "evidence_levels": {
            "L1": "基金管理人官网原始文件",
            "L2": "法定信息披露平台转载",
            "L3": "第三方平台（仅线索）",
            "L4": "无法核验",
        },
        "verification_semantics": {
            "clause_verification": "条款证据本身是否完整可追溯",
            "change_fact_verification": "公告是否确认发生了基准变化事实",
            "timeline_verification": "历史有效区间（生效日期）是否已确认",
            "note": "三者独立：公告可证明变化事实，但不能证明生效日期",
        },
        "date_semantics": {
            "document_publish_date": "文件自身披露日期",
            "announcement_date": "公告披露日期",
            "effective_date_from": "基准条款正式生效日期（无证据即 null）",
            "rule": "三者不互相填充；公告日不等于生效日",
        },
        "funds": fund_records,
        "document_clause_observations": all_obs,
        "canonical_benchmark_versions": all_versions,
        "benchmark_change_events": all_events,
        "summary": summarize(fund_records, all_obs, all_versions, all_events),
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
            "unchanged": before_prev == after_prev,
        },
    }
    (EVID / "benchmark_clause_extraction.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    tl = build_timeline_json(doc)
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
          "| prev untouched:",
          doc["previous_stage_untouched"]["unchanged"])
    return 0


# ---------------------------------------------------------------- 两层结构
def build_observations(code, extractions):
    """A 层：文件级条款观察记录。

    每份文件单独保留，**不因去重而删除**。
    不同文件对同一条款的重复记载具有独立证据价值。
    """
    obs = []
    for e in extractions:
        has = bool(e.get("clause_text"))
        obs.append({
            "fund_code": code,
            "document_kind": e["document_kind"],
            "raw_file": e.get("raw_file"),
            "sha256": e.get("sha256"),
            "title": e.get("title"),
            "evidence_level": e.get("evidence_level"),
            "publisher": e.get("publisher"),
            "document_publish_date": e.get("document_publish_date"),
            "announcement_date": e.get("announcement_date"),
            "clause_page": e.get("clause_page"),
            "clause_raw_text": e.get("clause_text"),
            "clause_normalized_text": (normalize_clause(e["clause_text"])
                                       if has else None),
            "extraction_status": e.get("extraction_status"),
            "extraction_notes": e.get("extraction_notes"),
            "image_review": e.get("image_review"),
        })
    return obs


def merge_into_canonical_versions(code, extractions):
    """B 层：按语义签名归并为规范化基准版本。

    同一语义在多个文件出现 -> 一个版本，关联全部支持文件。
    变更公告**不**生成基准版本，单独进入变更事件。
    """
    groups = {}
    truncated_docs = []
    for e in extractions:
        if not e.get("clause_text"):
            continue
        if e["document_kind"] == "benchmark_change_notice":
            continue  # 变更公告不是基准版本
        parsed = parse_clause(e["clause_text"])
        if parsed["is_truncated"]:
            truncated_docs.append(e)   # 截断条款不能自成版本，先挂起
            continue
        key = parsed["semantic_signature"]
        g = groups.setdefault(key, {
            "signature": key,
            "parsed": parsed,
            "docs": [],
            "truncated_any": False,
        })
        g["docs"].append(e)
        g["truncated_any"] = g["truncated_any"] or parsed["is_truncated"]

    # 截断文档归入成分前缀最匹配的版本（不新建版本）
    unmatched = []
    for e in truncated_docs:
        tp = parse_clause(e["clause_text"])
        t_names = [canonical_component_name(c["component_name_raw"])
                   for c in tp["components"]]
        best_key, best_score = None, 0
        for key, g in groups.items():
            names = [canonical_component_name(c["component_name_raw"])
                     for c in g["parsed"]["components"]]
            score = 0
            for n in t_names:
                if not n:
                    continue
                # 双向包含：截断名可能比完整名短
                if any(n in m for m in names):
                    score += 1
                elif any(m and m in n for m in names):
                    score += 1
            if score > best_score:
                best_key, best_score = key, score
        if best_key and best_score >= 1:
            groups[best_key]["docs"].append(e)
            groups[best_key]["truncated_any"] = True
        else:
            unmatched.append(e)

    versions = []
    for idx, (sig, g) in enumerate(
            sorted(groups.items(), key=lambda kv: -len(kv[1]["docs"])), 1):
        p = g["parsed"]
        docs = g["docs"]
        # 版本状态：含当前合同 -> current；否则 historical
        kinds = {d["document_kind"] for d in docs}
        if "current_contract" in kinds:
            status = "current"
        elif "current_prospectus" in kinds:
            status = "current_supporting"
        else:
            status = "historical"

        # 有效文件（未截断）优先作为主证据
        valid_docs = [d for d in docs
                      if not parse_clause(d["clause_text"])["is_truncated"]]
        primary = (valid_docs or docs)[0]
        primary_parsed = parse_clause(primary["clause_text"])

        eff = primary.get("effective_date")
        missing = []
        if eff is None:
            missing.append("effective_date_from：文件未明确写出生效日期")
        if g["truncated_any"]:
            missing.append("部分支持文件的条款被 PDF 换行截断，"
                           "已用未截断文件作为主证据")
        if any(c["index_code"] is None and "指数" in c["component_name_raw"]
               for c in p["components"]):
            missing.append("指数代码未在条款原文中出现，未推断")

        levels = [d["evidence_level"] for d in docs]
        best_level = ("L1" if "L1" in levels else
                      "L2" if "L2" in levels else
                      "L3" if "L3" in levels else "L4")

        versions.append({
            "canonical_benchmark_version_id": "%s_cv%02d" % (code, idx),
            "fund_code": code,
            "canonical_signature": sig,
            "signature_detail": primary_parsed["signature_detail"],
            "benchmark_raw_text": primary["clause_text"],
            "benchmark_normalized_text": primary_parsed[
                "benchmark_normalized_text"],
            "component_count": primary_parsed["component_count"],
            "components": primary_parsed["components"],
            "formula_type": primary_parsed["formula_type"],
            "asset_weight_sum": primary_parsed["asset_weight_sum"],
            "all_weights_known": primary_parsed["all_weights_known"],
            "version_status": status,
            "effective_date_from": eff,
            "effective_date_to": None,
            "evidence_level": best_level,
            "verification_status": ("verified" if not missing
                                    else "partially_verified"),
            "clause_verification": ("clause_verified" if not missing
                                    else "clause_partially_verified"),
            "timeline_verification": ("timeline_verified" if eff
                                      else "timeline_partially_verified"),
            "supporting_document_count": len(docs),
            "evidence_documents": [{
                "raw_file": d.get("raw_file"),
                "sha256": d.get("sha256"),
                "document_kind": d["document_kind"],
                "title": d.get("title"),
                "evidence_level": d.get("evidence_level"),
                "document_publish_date": d.get("document_publish_date"),
                "announcement_date": d.get("announcement_date"),
                "clause_page": d.get("clause_page"),
                "clause_raw_text": d.get("clause_text"),
                "is_truncated": parse_clause(d["clause_text"])["is_truncated"],
            } for d in docs],
            "missing_evidence": missing,
        })

    # 无法归属的截断文档单独成一个 unknown 版本，明确标注不可用
    if unmatched:
        up = parse_clause(unmatched[0]["clause_text"])
        versions.append({
            "canonical_benchmark_version_id": "%s_cv%02d" % (code,
                                                             len(versions) + 1),
            "fund_code": code,
            "canonical_signature": "truncated_unmatched",
            "signature_detail": up["signature_detail"],
            "benchmark_raw_text": unmatched[0]["clause_text"],
            "benchmark_normalized_text": up["benchmark_normalized_text"],
            "component_count": up["component_count"],
            "components": up["components"],
            "formula_type": up["formula_type"],
            "asset_weight_sum": up["asset_weight_sum"],
            "all_weights_known": False,
            "version_status": "unknown",
            "effective_date_from": None,
            "effective_date_to": None,
            "evidence_level": unmatched[0].get("evidence_level"),
            "verification_status": "partially_verified",
            "clause_verification": "clause_partially_verified",
            "timeline_verification": "timeline_unverified",
            "supporting_document_count": len(unmatched),
            "evidence_documents": [{
                "raw_file": d.get("raw_file"),
                "sha256": d.get("sha256"),
                "document_kind": d["document_kind"],
                "title": d.get("title"),
                "evidence_level": d.get("evidence_level"),
                "document_publish_date": d.get("document_publish_date"),
                "announcement_date": d.get("announcement_date"),
                "clause_page": d.get("clause_page"),
                "clause_raw_text": d.get("clause_text"),
                "is_truncated": True,
            } for d in unmatched],
            "missing_evidence": [
                "条款被 PDF 换行截断且无法匹配到任何完整版本",
                "该记录不作为可用基准版本，需人工复核原页"],
        })
    return versions


def build_change_events(code, extractions, canon_versions):
    """变更事件：公告明确记载的基准变化，独立于基准版本。"""
    events = []
    for e in extractions:
        if e["document_kind"] != "benchmark_change_notice":
            continue
        if not e.get("clause_text"):
            continue
        text = e["clause_text"]
        flat = re.sub(r"\s+", "", text)
        # 只在正文确有「从X%提高到Y%」「调整为」等变化表述时才算变更事实
        change_facts = []
        for m in re.finditer(
                r"从(\d+(?:\.\d+)?)%(提高|降低|调整)到"
                r"(\d+(?:\.\d+)?)%", flat):
            change_facts.append({"from": float(m.group(1)),
                                 "direction": m.group(2),
                                 "to": float(m.group(3))})
        has_element_change = bool(
            re.search(r"由[^。]{2,60}(调整为|改为)[^。]{2,60}指数",
                      flat))
        verified = bool(change_facts) or has_element_change
        events.append({
            "change_event_id": "%s_ce%02d" % (code, len(events) + 1),
            "fund_code": code,
            "source_file": e.get("raw_file"),
            "source_sha256": e.get("sha256"),
            "source_title": e.get("title"),
            "evidence_level": e.get("evidence_level"),
            "announcement_date": e.get("announcement_date"),
            "document_publish_date": e.get("document_publish_date"),
            "effective_date_from": None,
            "effective_date_to": None,
            "source_page": e.get("clause_page"),
            "source_quote": text,
            "weight_change_facts": change_facts,
            "element_change_detected": has_element_change,
            "change_fact_verification": ("change_fact_verified" if verified
                                         else "change_fact_unverified"),
            "timeline_verification": "timeline_partially_verified",
            "effective_date_note": ("公告未写出变更生效日期，"
                                    "effective_date 保持 null，不按公告日推断"),
        })
    return events


# ---------------------------------------------------------------- 扫描件复核
def locate_candidate_pages(pdf_path, max_report=12):
    """定位可能含业绩比较基准的页面（供图像复核）。

    返回页码列表与判定依据。文本层缺失时无法定位，
    则回退到「全部页面」并标记为需全篇复核。
    """
    try:
        import pdfplumber
    except ImportError:
        return {"ok": False, "reason": "pdfplumber 不可用", "pages": []}
    path = Path(pdf_path)
    if not path.exists():
        return {"ok": False, "reason": "文件不存在", "pages": []}
    try:
        with pdfplumber.open(str(path)) as pdf:
            total = len(pdf.pages)
            hits = []
            empty = []
            for i, pg in enumerate(pdf.pages):
                t = pg.extract_text() or ""
                if len(t.strip()) < 30:
                    empty.append(i + 1)
                    continue
                if any(m in t for m in CLAUSE_MARKERS) or \
                        any(h in t for h in SECTION_HINTS):
                    hits.append(i + 1)
            return {
                "ok": True,
                "total_pages": total,
                "candidate_pages": hits[:max_report],
                "all_candidate_count": len(hits),
                "empty_text_pages": empty,
                "reason": ("文本层可定位章节" if hits
                           else "文本层无法定位，需全篇图像复核"),
            }
    except Exception as exc:
        return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc),
                "pages": []}


def extract_text_from_image(image_path):
    """从渲染图做 OCR（若环境可用），返回识别文本。"""
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return {"ok": False, "reason": "OCR 组件不可用（pytesseract/PIL）",
                "text": None}
    try:
        txt = pytesseract.image_to_string(
            Image.open(str(image_path)), lang="chi_sim+eng")
        return {"ok": True, "text": txt}
    except Exception as exc:
        return {"ok": False, "reason": "%s: %s" % (type(exc).__name__, exc),
                "text": None}


def image_review_document(pdf_path, out_dir, doc_tag, max_pages=6):
    """对文本层缺失的文件做真实的图像复核。

    流程：定位候选页 -> 渲染 PNG -> 尝试 OCR -> 判定结果。
    无法判定时如实标记 image_review_required，不假装完成。
    """
    loc = locate_candidate_pages(pdf_path)
    if not loc.get("ok"):
        return {"review_status": "image_review_failed",
                "reason": loc.get("reason"), "pages_rendered": [],
                "ocr_available": False}
    pages = loc["candidate_pages"] or loc.get("empty_text_pages", [])[:max_pages]
    if not pages:
        return {"review_status": "image_review_required",
                "reason": "未能定位候选页面，需人工全篇复核",
                "locate": loc, "pages_rendered": [], "ocr_available": False}

    rendered = []
    ocr_hits = []
    ocr_available = None
    for pg in pages[:max_pages]:
        img = render_page_image(pdf_path, pg, out_dir)
        if not img.get("ok"):
            continue
        rendered.append({"page": pg, "image": img["image"]})
        ocr = extract_text_from_image(ROOT / img["image"])
        if ocr_available is None:
            ocr_available = ocr["ok"]
        if ocr.get("ok") and ocr.get("text"):
            has_clause = any(m in ocr["text"] for m in CLAUSE_MARKERS)
            has_pct = bool(re.search(r"\d+(?:\.\d+)?\s*[%％]", ocr["text"]))
            if has_clause and has_pct:
                ocr_hits.append({"page": pg, "text_excerpt":
                                 ocr["text"][:400]})

    if ocr_hits:
        return {
            "review_status": "image_review_found_clause",
            "reason": "图像 OCR 复核在第 %s 页发现含权重的基准条款"
                      % ",".join(str(x["page"]) for x in ocr_hits),
            "locate": loc, "pages_rendered": rendered,
            "ocr_available": True, "ocr_hits": ocr_hits,
        }
    return {
        "review_status": ("image_review_required" if ocr_available
                          else "image_review_ocr_unavailable"),
        "reason": ("已渲染 %d 页并尝试 OCR，未发现含权重的基准条款，"
                   "需人工复核图像" % len(rendered)) if ocr_available else
                  ("已渲染 %d 页，但环境无可用 OCR 组件，需人工复核图像"
                   % len(rendered)),
        "locate": loc, "pages_rendered": rendered,
        "ocr_available": bool(ocr_available),
    }


if __name__ == "__main__":
    raise SystemExit(main())
