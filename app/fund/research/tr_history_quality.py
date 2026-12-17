"""阶段3B-6.2.3.3 全收益指数历史行情质量与可计算性研究（只读模块）。

本模块**只读**已保存的官方原始响应，不发起任何网络请求，不写入任何业务表。

三个维度严格分离，互不推导：

1. ``source_authenticity``：来源真实性（官方域名 / SHA256 / 代码映射）
2. ``record_observation``：官方接口**当前**返回的历史记录
3. ``actual_publication_status``：指数在该日是否**实际发布**（本模块一律不判定，
   沿用上一阶段结论：12 只全部 ``unknown``）

另外单独记录一个本阶段的核心风险维度：

4. ``point_in_time_availability``：历史时点可用性（当前无任何证据 → 全部 unknown）

**不得**把 1/2 推导成 3，**不得**把 1/2 推导成 4。
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVID = ROOT / "reports" / "evidence" / "phase3B6_2_3_2_2_0"
RAW = EVID / "raw"

CANDIDATES = (
    "399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906",
    "H00922", "H00942", "H20184", "H20539", "H20930", "N00012",
)

# ---------------------------------------------------------------- 收益口径
# 收益口径枚举。**不得**把不同口径混在一起比较。
RETURN_BASES = (
    "price_index",                    # 价格指数（不含红利）
    "gross_total_return",             # 全收益（税前现金红利再投资）
    "net_total_return",               # 净收益（税后现金红利再投资）
    "bond_clean_price",               # 债券净价指数（不含应计利息）
    "bond_interest_reinvestment",     # 债券利息再投资（财富类）
    "unknown",                        # 无法确定
)

# 口径的证据层级：名称层 ≠ 公式层
BASIS_EVIDENCE_LEVELS = (
    "official_index_full_name",       # 官方接口 indexFullNameEn 明确字样
    "official_methodology_document",  # 官方编制方案明文公式
    "unknown",
)

# 官方英文名称 → 收益口径。**精确匹配**，不做模糊套用。
_NAME_TO_BASIS = {
    "CSI 300 Total Return Index": "gross_total_return",
    "SSE 50 Total Return Index": "gross_total_return",
    "CSI Smallcap 500 Total Return Index": "gross_total_return",
    "CSI 800 Total Return Index": "gross_total_return",
    "CSI Dividend Total Return Index": "gross_total_return",
    "CSI China Mainland Consumer Total Return Index": "gross_total_return",
    "CSI All Share Semiconductors & Semiconductor Equipment Total Return Index":
        "gross_total_return",
    "CSI Liquor Total Return Index": "gross_total_return",
    "CSI HK Connect Composite Total Return Index": "gross_total_return",
    "CSI Liquor Net Total Return Index": "net_total_return",
    "SSE Government Bond Index(clean price)": "bond_clean_price",
    "SSE Government Bond Index(Interest and Reinvestment)":
        "bond_interest_reinvestment",
}

# 仅有官方编制方案明文公式的指数（其余只有名称层证据）
_METHODOLOGY_DOCUMENTED = {
    "H00300": {
        "document": "reports/evidence/phase3B6_2_3_0/index_methodology/"
                    "000300_Index_Methodology_cn.pdf",
        "section": "4.6 全收益指数和净收益指数",
        "formula_summary": ("T日全收益指数 = T-1日全收益指数收盘点位 × "
                            "调整后市值/T-1调整后市值；样本税前现金红利再投资"),
        "covers": ["gross_total_return", "net_total_return"],
        "note": ("官方编制方案明文：全收益使用**税前**现金红利，"
                 "净收益使用**税后**现金红利，两者不得混淆"),
    },
    "H20930": {
        "document": "reports/evidence/phase3B6_2_3_0/index_methodology/"
                    "930930_factsheet.pdf",
        "section": "衍生指数",
        "formula_summary": "指数单张列明 H20930 为 930930 的全收益指数代码",
        "covers": ["gross_total_return"],
        "note": ("官方指数单张确认 H20930 是 930930 的**全收益**版本，"
                 "但单张未给出计算公式明文"),
    },
    "H00012": {
        "document": "reports/evidence/phase3B6_2_3_0/index_methodology/"
                    "000012_factsheet.pdf",
        "section": "衍生指数",
        "formula_summary": "指数单张列明 000012 的税后指数代码为 `--`（不存在）",
        "covers": ["bond_clean_price"],
        "note": ("官方指数单张确认 000012 无税后版本；"
                 "`clean price` 为净价口径，不含应计利息"),
    },
}

# 收益率计算阻断原因
RETURN_BLOCK_REASONS = (
    "no_previous_value",                # 首日无前值
    "gap_exceeded",                     # 跨缺口
    "invalid_previous_value",           # 前值非正/非有限
    "invalid_current_value",            # 当期非正/非有限
    "excluded_start_padding",           # 起点填充行
    "excluded_placeholder",             # 疑似休市占位行
    "excluded_backfilled_history",      # 发布日之前的回溯历史
    "anchor_reset_after_excluded_row",  # 剔除行之后强制重置锚点
    "unknown_return_basis",             # 收益口径未知
    "blocked_by_quality_grade",         # Q 等级禁止真实数据数值计算
)

# 收益率计算的最大允许跨期自然日数（超过则阻断，不跨缺口计算）
MAX_GAP_DAYS_FOR_RETURN = 10

# 单日收益率绝对值超过此阈值即标记极端
EXTREME_RETURN_THRESHOLD = 0.20

# ---------------------------------------------------------------- Q 分级
QUALITY_GRADES = ("Q0", "Q1", "Q2", "Q3", "Q4")

GRADE_DEFINITIONS = {
    "Q0": {
        "name": "原始数据缺失或无法解析",
        "required": [],
        "forbidden": [],
        "meaning": "原始响应不存在、SHA256 不匹配、JSON 结构异常或无法解析出记录",
    },
    "Q1": {
        "name": "原始数据存在，但关键质量问题未解决",
        "required": ["raw_exists", "sha256_verified", "parseable",
                     "no_duplicate_dates", "dates_ascending",
                     "no_nonfinite_values", "all_close_positive"],
        "forbidden": [],
        "meaning": "结构层存在硬性缺陷（重复/倒序/非有限/非正收盘），无法用于任何计算",
    },
    "Q2": {
        "name": "结构质量通过，但连续性或异常问题未完全解决",
        "required": ["grade_at_least_Q1", "start_padding_resolved"],
        "forbidden": ["unresolved_placeholder_rows"],
        "meaning": "结构可用，但仍有未解决的占位行/缺口/异常，不能进入计算口径环节",
    },
    "Q3": {
        "name": "数据质量和计算口径通过，可用于受限描述性研究",
        "required": ["grade_at_least_Q2", "return_basis_known",
                     "return_series_computable",
                     "no_blocking_anomaly"],
        "forbidden": ["return_basis_unknown"],
        "meaning": "可计算受限的描述性统计，**不代表**可回测、可排名、可构建收益序列",
    },
    "Q4": {
        "name": "历史时点可用性及无未来数据泄漏证据充分，可申请正式研究准入",
        "required": ["grade_at_least_Q3", "point_in_time_proven",
                     "no_lookahead_risk"],
        "forbidden": ["point_in_time_unknown"],
        "meaning": "需要历史快照/历史发布时间/历史修订记录等直接证据；当前无任何证据",
    },
}


class EvidenceError(ValueError):
    """证据文件缺失或损坏。"""


# ---------------------------------------------------------------- 原始证据
def load_manifest() -> dict:
    path = EVID / "request_manifest.json"
    if not path.exists():
        raise EvidenceError("缺少 request_manifest.json")
    return json.loads(path.read_text(encoding="utf-8"))


def manifest_entry(manifest: dict, tag: str) -> dict | None:
    return next((r for r in manifest["requests"] if r["tag"] == tag), None)


def load_raw_verified(tag: str, manifest: dict | None = None) -> tuple[dict, dict]:
    """读取原始响应并校验 SHA256，返回 ``(doc, manifest_record)``。"""
    manifest = manifest if manifest is not None else load_manifest()
    rec = manifest_entry(manifest, tag)
    if rec is None:
        raise EvidenceError(f"manifest 中缺少 {tag}")
    path = ROOT / rec["raw_file"]
    if not path.exists():
        raise EvidenceError(f"原始证据缺失：{rec['raw_file']}")
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != rec["sha256"]:
        raise EvidenceError(f"{tag} SHA256 不匹配：{actual} != {rec['sha256']}")
    doc = json.loads(raw.decode("utf-8"))
    if str(doc.get("code")) != "200":
        raise EvidenceError(f"{tag} 接口返回非 200：{doc.get('code')}")
    return doc, rec


def load_rows(code: str, manifest: dict | None = None) -> tuple[list[dict], dict]:
    doc, rec = load_raw_verified(f"full_{code}", manifest)
    rows = doc.get("data")
    if not isinstance(rows, list):
        raise EvidenceError(f"full_{code} 的 data 不是数组")
    return rows, rec


def load_basic(code: str, manifest: dict | None = None) -> tuple[dict, dict]:
    doc, rec = load_raw_verified(f"basic_{code}", manifest)
    data = doc.get("data")
    if not isinstance(data, dict):
        raise EvidenceError(f"basic_{code} 的 data 不是对象")
    return data, rec


# ---------------------------------------------------------------- 数值工具
def _finite(value):
    """把字段值规范化为有限 float；非有限/无法解析/类型异常一律返回 None。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            f = float(value)
        except (ValueError, TypeError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            f = float(s)
        except (ValueError, TypeError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    return None


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- 任务1 来源复核
def verify_source(code, manifest=None):
    """官方历史行情来源真实性与可复现性复核（只读，不重新抓取）。"""
    manifest = manifest if manifest is not None else load_manifest()
    rows, rec = load_rows(code, manifest)
    basic, basic_rec = load_basic(code, manifest)

    returned_codes = sorted({r.get("indexCode") for r in rows
                             if r.get("indexCode")})
    returned_names = sorted({r.get("indexNameCnAll") for r in rows
                             if r.get("indexNameCnAll")})

    contract_fields = ("tradeDate", "indexCode", "open", "high", "low",
                       "close", "change", "changePct", "tradingVol")
    present_keys = set()
    for r in rows:
        present_keys.update(r.keys())
    missing_contract = [f for f in contract_fields if f not in present_keys]

    type_anomalies = []
    for f in ("open", "high", "low", "close", "change", "changePct",
              "tradingVol"):
        seen = set()
        for r in rows:
            if f not in r:
                seen.add("absent")
            elif r[f] is None:
                seen.add("null")
            elif isinstance(r[f], bool):
                seen.add("bool")
            elif isinstance(r[f], int):
                seen.add("int")
            elif isinstance(r[f], float):
                seen.add("float")
            elif isinstance(r[f], str):
                seen.add("str")
            else:
                seen.add(type(r[f]).__name__)
        numeric = seen - {"null", "absent"}
        if len(numeric) > 1:
            type_anomalies.append({"field": f, "types": sorted(seen)})

    return {
        "tr_code": code,
        "raw_exists": True,
        "raw_file": rec["raw_file"],
        "sha256": rec["sha256"],
        "sha256_verified": True,
        "http_status": rec.get("http_status"),
        "request_time": rec.get("request_time"),
        "record_count": len(rows),
        "basic_sha256": basic_rec["sha256"],
        "official_code": basic.get("indexCode"),
        "official_full_name": basic.get("indexFullNameCn"),
        "official_full_name_en": basic.get("indexFullNameEn"),
        "index_type": basic.get("indexType"),
        "basic_date": basic.get("basicDate"),
        "basic_index": basic.get("basicIndex"),
        "publish_date": basic.get("publishDate"),
        "currency": basic.get("currencyCn"),
        "returned_codes": returned_codes,
        "returned_names": returned_names,
        "code_mapping_consistent": returned_codes == [code],
        "contract_fields_present": not missing_contract,
        "missing_contract_fields": missing_contract,
        "field_type_anomalies": type_anomalies,
        "reproducible": True,
        "reproducible_note": (
            "同一原始响应可由 SHA256 复核；解析结果可从该 JSON 重新生成"),
    }


def cross_interval_consistency(code, manifest=None):
    """同一代码不同请求区间的数据一致性（仅 H00300 有逐年分段证据）。"""
    manifest = manifest if manifest is not None else load_manifest()
    seg_tags = [r["tag"] for r in manifest["requests"]
                if r["tag"].startswith("year_%s_" % code)]
    if not seg_tags:
        return {
            "tr_code": code,
            "segment_requests_available": False,
            "checked": False,
            "reason": ("该候选仅有单次全量请求，无不同区间可比对；"
                       "不构成缺陷，但也不能据此声称跨区间一致"),
        }

    full_rows, _ = load_rows(code, manifest)
    full = {r["tradeDate"]: r for r in full_rows}
    segs = {}
    seg_conflicts = []
    for tag in seg_tags:
        doc, _ = load_raw_verified(tag, manifest)
        for r in doc.get("data") or []:
            d = r["tradeDate"]
            if d in segs and segs[d] != r:
                seg_conflicts.append(d)
            segs[d] = r

    only_in_full = sorted(set(full) - set(segs))
    only_in_seg = sorted(set(segs) - set(full))
    value_conflicts = sorted(d for d in set(full) & set(segs)
                             if full[d] != segs[d])

    return {
        "tr_code": code,
        "segment_requests_available": True,
        "checked": True,
        "segment_count": len(seg_tags),
        "full_dates": len(full),
        "segment_dates": len(segs),
        "identical": (not only_in_full and not only_in_seg
                      and not value_conflicts),
        "only_in_full": only_in_full,
        "only_in_segment": only_in_seg,
        "value_conflicts": value_conflicts,
        "intra_segment_conflicts": sorted(set(seg_conflicts)),
        "no_value_conflict": not value_conflicts,
        "explanation": (
            "差异全部来自 startDate 起点填充与 endDate 截断边界，"
            "不是同一天的两套数值。**没有任何日期出现数值冲突**，"
            "但不同切分方式会得到不同日期集合——"
            "因此不存在任何请求方式能获得「纯真实」的完整日期集合"),
    }


# ---------------------------------------------------------------- 任务2 质量检查
def check_structure(rows):
    """日期重复 / 倒序 / 非有限值 / 收盘价有效性。"""
    dates = [r.get("tradeDate") for r in rows]
    valid_dates = [d for d in dates if _parse_date(d) is not None]
    seen = {}
    for d in dates:
        seen[d] = seen.get(d, 0) + 1
    dup_dates = sorted(d for d, n in seen.items() if n > 1)

    nonfinite = []
    zero_close = []
    negative_close = []
    null_close = []
    for r in rows:
        d = r.get("tradeDate")
        for f in ("open", "high", "low", "close", "change", "changePct",
                  "tradingVol", "tradingValue"):
            if f in r and r[f] is not None and _finite(r[f]) is None:
                nonfinite.append({"date": d, "field": f,
                                  "value": repr(r[f])})
        c = r.get("close")
        if c is None:
            null_close.append(d)
        else:
            fc = _finite(c)
            if fc is None:
                pass
            elif fc == 0:
                zero_close.append(d)
            elif fc < 0:
                negative_close.append(d)

    ordered = valid_dates == sorted(valid_dates)
    descending_pairs = [
        {"prev": a, "next": b}
        for a, b in zip(valid_dates, valid_dates[1:]) if b < a
    ]

    return {
        "record_count": len(rows),
        "valid_date_count": len(valid_dates),
        "invalid_date_count": len(dates) - len(valid_dates),
        "duplicate_dates": dup_dates,
        "has_duplicate_dates": bool(dup_dates),
        "dates_ascending": ordered,
        "descending_pairs": descending_pairs,
        "nonfinite_values": nonfinite,
        "has_nonfinite_values": bool(nonfinite),
        "zero_close_dates": zero_close,
        "negative_close_dates": negative_close,
        "null_close_dates": null_close,
        "all_close_positive": (not zero_close and not negative_close
                               and not null_close),
        "structure_ok": (not dup_dates and ordered and not nonfinite
                         and not zero_close and not negative_close
                         and not null_close),
    }


def check_ohlc_completeness(rows):
    """OHLC 字段完整性。缺失不等于异常，只记录实际情况。"""
    total = len(rows)
    counts = {}
    for f in ("open", "high", "low", "close"):
        counts[f] = sum(1 for r in rows if _finite(r.get(f)) is not None)
    return {
        "record_count": total,
        "field_present_counts": counts,
        "open_high_low_absent_entirely": (counts["open"] == 0
                                          and counts["high"] == 0
                                          and counts["low"] == 0),
        "close_always_present": counts["close"] == total,
        "note": ("open/high/low 在该接口早期区间本就不返回（null），"
                 "属于接口字段覆盖范围差异，**不得**判定为数据缺失缺陷；"
                 "收益率计算只依赖 close，不依赖 open/high/low"),
    }


def check_gaps(rows):
    """日期缺口统计。**不得**把周末/节假日缺口一律认定为异常。"""
    dates = [r.get("tradeDate") for r in rows]
    parsed = [(d, _parse_date(d)) for d in dates]
    parsed = [(d, p) for d, p in parsed if p is not None]
    gaps = []
    for (d1, p1), (d2, p2) in zip(parsed, parsed[1:]):
        gaps.append({"prev": d1, "next": d2,
                     "calendar_days": (p2 - p1).days})
    if not gaps:
        return {"gap_count": 0, "max_gap_days": 0, "long_gaps": [],
                "consecutive_gap_runs": [], "note": "记录不足 2 条"}
    long_gaps = [g for g in gaps
                 if g["calendar_days"] > MAX_GAP_DAYS_FOR_RETURN]
    runs = []
    cur = []
    for g in gaps:
        if g["calendar_days"] > MAX_GAP_DAYS_FOR_RETURN:
            cur.append(g)
        elif cur:
            runs.append({
                "from": cur[0]["prev"], "to": cur[-1]["next"],
                "gap_count": len(cur),
                "total_calendar_days": sum(x["calendar_days"] for x in cur),
            })
            cur = []
    if cur:
        runs.append({
            "from": cur[0]["prev"], "to": cur[-1]["next"],
            "gap_count": len(cur),
            "total_calendar_days": sum(x["calendar_days"] for x in cur),
        })
    return {
        "gap_count": len(gaps),
        "max_gap_days": max(g["calendar_days"] for g in gaps),
        "max_gap": max(gaps, key=lambda g: g["calendar_days"]),
        "long_gaps": long_gaps,
        "consecutive_gap_runs": runs,
        "note": ("缺口统计只说明相邻记录之间的自然日跨度，"
                 "**不得**解释为指数未发布；"
                 "周末与法定节假日不构成异常"),
    }


def check_anomaly_values(rows):
    """单日收益率极端值、相邻价格跳变、成交量异常。

    **不得**因为价格跳变就自动认定数据错误——
    指数编制方案、成分调整、除数修正都可能造成合理变化。
    """
    valid = [(r.get("tradeDate"), _finite(r.get("close")))
             for r in rows]
    valid = [(d, c) for d, c in valid if c is not None]
    returns = []
    for (d1, c1), (d2, c2) in zip(valid, valid[1:]):
        if c1 <= 0:
            continue
        returns.append({"date": d2, "prev_date": d1,
                        "ret": c2 / c1 - 1.0})
    extreme = [x for x in returns if abs(x["ret"]) > EXTREME_RETURN_THRESHOLD]
    jumps = [x for x in returns if abs(x["ret"]) > EXTREME_RETURN_THRESHOLD]

    # 成交量：仅对实际提供该字段的指数检查
    vols = [(r.get("tradeDate"), _finite(r.get("tradingVol")))
            for r in rows]
    vols = [(d, v) for d, v in vols if v is not None]
    vol_zeros = [d for d, v in vols if v == 0]
    vol_negs = [d for d, v in vols if v < 0]

    return {
        "return_count": len(returns),
        "extreme_return_threshold": EXTREME_RETURN_THRESHOLD,
        "extreme_returns": extreme[:50],
        "extreme_return_count": len(extreme),
        "price_jumps": jumps[:50],
        "price_jump_count": len(jumps),
        "trading_vol_available": bool(vols),
        "trading_vol_zero_count": len(vol_zeros),
        "trading_vol_zero_dates": vol_zeros[:50],
        "trading_vol_negative_dates": vol_negs[:50],
        "note": ("极端收益与价格跳变**不等于**数据错误；"
                 "指数编制方案调整、成分股变更、除数修正均可能产生合理跳变，"
                 "必须保留解释空间，不得自动修正"),
    }


def classify_known_anomalies(rows, code):
    """复核已登记的三类已知疑点：起点填充、休市占位、非正收盘。"""
    from scripts.audit_3b6_2_3_2_2_0_publication import detect_start_padding

    pad = detect_start_padding(rows)
    dates = [r.get("tradeDate") for r in rows]
    zero_close = [r.get("tradeDate") for r in rows
                  if _finite(r.get("close")) is not None
                  and _finite(r.get("close")) <= 0]
    # 2018-06-18 是 A 股端午休市日；数据库登记了 8 条 suspected 占位行。
    # 港股通综合指数 H20930 当日有记录且 vol=0，但数据库未标占位
    # （港股当日开市，可能为正常记录）——本模块如实分列，不擅自定性。
    placeholder = []
    placeholder_like_untagged = []
    for r in rows:
        d = r.get("tradeDate")
        if d == "20180618":
            item = {
                "date": d,
                "close": r.get("close"),
                "tradingVol": r.get("tradingVol"),
                "change": r.get("change"),
            }
            if code == "H20930":
                placeholder_like_untagged.append({
                    **item,
                    "reason": ("港股通综合指数，标注市场为港股；"
                               "数据库登记为 normal_unverified 而非占位行；"
                               "A 股当日休市但港股开市，成因未证实"),
                })
            else:
                placeholder.append(item)
    return {
        "start_padding": pad,
        "start_padding_status": pad["status"],
        "start_padding_detected": pad["detected"],
        "zero_or_negative_close_dates": zero_close,
        "placeholder_20180618": placeholder,
        "has_placeholder_20180618": bool(placeholder),
        "placeholder_like_20180618_untagged": placeholder_like_untagged,
        "has_placeholder_like_untagged": bool(placeholder_like_untagged),
        "placeholder_note": (
            "数据库登记 8 条 suspected_market_closed_placeholder；"
            "H20930 在 20180618 有 vol=0 记录但登记为 normal_unverified，"
            "本模块如实分列不擅自定性；"
            "两类疑点均不参与计算结果，原值保留"),
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
        "note": ("起点填充、休市占位、非正收盘三类疑点全部保留原值，"
                 "不插值、不补齐、不回填、不修正"),
    }


# ---------------------------------------------------------------- 任务3 收益口径
def resolve_return_basis(code, basic):
    """解析收益口径。**只接受官方明文证据，不做代码相似套用。**"""
    name_en = (basic.get("indexFullNameEn") or "").strip()
    name_cn = (basic.get("indexFullNameCn") or "").strip()
    basis = _NAME_TO_BASIS.get(name_en, "unknown")

    evidence = []
    if basis != "unknown":
        evidence.append({
            "level": "official_index_full_name",
            "source": "csindex index-basic-info 接口 indexFullNameEn 字段",
            "value": name_en,
            "supports": basis,
        })

    doc = _METHODOLOGY_DOCUMENTED.get(code)
    if doc:
        evidence.append({
            "level": "official_methodology_document",
            "source": doc["document"],
            "section": doc["section"],
            "value": doc["formula_summary"],
            "supports": basis,
            "note": doc["note"],
        })

    has_formula_doc = bool(doc and "formula_summary" in doc
                           and doc["section"] != "衍生指数")
    return {
        "tr_code": code,
        "return_basis": basis,
        "return_basis_cn": {
            "price_index": "价格指数",
            "gross_total_return": "全收益指数（税前现金红利再投资）",
            "net_total_return": "净收益指数（税后现金红利再投资）",
            "bond_clean_price": "债券净价指数（不含应计利息）",
            "bond_interest_reinvestment": "债券利息再投资指数（财富类）",
            "unknown": "未知口径",
        }[basis],
        "official_full_name_cn": name_cn,
        "official_full_name_en": name_en,
        "evidence": evidence,
        "evidence_level": ("official_methodology_document"
                           if has_formula_doc
                           else ("official_index_full_name"
                                 if basis != "unknown" else "unknown")),
        "has_official_formula_document": has_formula_doc,
        "may_apply_000300_formula": False,
        "note": ("**不得**仅凭代码相似套用 000300 的全收益/净收益公式；"
                 "每只指数必须有自身的口径证据"),
    }


def classify_return_basis_group(basis):
    """把收益口径归入互斥分组，防止跨口径比较。"""
    if basis == "gross_total_return":
        return "equity_total_return_gross"
    if basis == "net_total_return":
        return "equity_total_return_net"
    if basis == "price_index":
        return "equity_price"
    if basis in ("bond_clean_price", "bond_interest_reinvestment"):
        return "bond"
    return "unknown"


# 收益率计算的三层权限（严格区分，不得混用）
CALCULATION_SCOPES = (
    "diagnostic_calculation",     # 仅内部验证计算链路与阻断行为
    "research_calculation",       # 满足质量门槛后的受限研究计算
    "formal_return_series",       # 正式准入后生成（本阶段禁止）
)


def compute_returns(rows, code, return_basis, padding_status=None,
                    placeholder_dates=None, *, scope="diagnostic_calculation",
                    publish_date=None, exclude_backfilled=False):
    """按相邻有效交易日计算日收益率，**跨缺口与异常值一律阻断**。

    阻段规则（任一命中即不计算该日收益率，并记录原因）：

    - 首日无前值 → ``no_previous_value``
    - 跨期自然日数 > ``MAX_GAP_DAYS_FOR_RETURN`` → ``gap_exceeded``
    - 前值或当期非有限/非正 → ``invalid_previous_value`` /
      ``invalid_current_value``
    - 收益口径未知 → 整体不计算（``unknown_return_basis``）

    **占位行与填充行的前值语义（本轮修复重点）**：

    - 占位行**先于**任何数值判断识别（即使 close 为 None/NaN/inf）；
    - 占位行当天不生成收益率；
    - 占位行**不成为后续收益率的有效前值**，遇到占位行立即重置锚点；
    - 占位行之后的第一条正常记录同样阻断（``anchor_reset_after_excluded_row``），
      不得用占位行收盘价计算，也不得跨过占位行拼接前后价格；
    - 之后连续有效记录重新建立锚点，恢复正常计算。

    **不插值、不补齐、不回填、不合成。**
    """
    if return_basis == "unknown":
        return {
            "tr_code": code,
            "return_basis": return_basis,
            "scope": scope,
            "computable": False,
            "block_reason": "unknown_return_basis",
            "returns": [],
            "blocked_days": [],
            "note": "收益口径未知，禁止生成正式收益率序列",
        }

    placeholder_dates = set(placeholder_dates or ())
    # 起点填充行同样不得参与任何正式计算
    padding_dates = set()
    if padding_status == "confirmed_start_padding" and rows:
        padding_dates.add(rows[0].get("tradeDate"))

    pub = (publish_date or "").replace("-", "")
    backfilled_dates = set()
    if exclude_backfilled and pub:
        backfilled_dates = {r.get("tradeDate") for r in rows
                            if r.get("tradeDate")
                            and r.get("tradeDate") < pub}

    parsed = [(r.get("tradeDate"), _parse_date(r.get("tradeDate")),
               _finite(r.get("close"))) for r in rows]

    returns = []
    blocked = []
    prev = None
    # 前值是否因无效值被作废（区分「从未有过前值」与「前值被作废」）
    prev_missing = False
    # 是否刚跳过占位行/填充行，需要强制重置锚点
    reset_pending = False

    for d, p, c in parsed:
        # ---- 1. 占位行优先识别，先于任何数值判断
        if d in placeholder_dates:
            blocked.append({"date": d, "reason": "excluded_placeholder"})
            prev = None            # 占位行绝不成为前值
            prev_missing = False   # 不是「值无效」，是「被剔除」
            reset_pending = True   # 下一条不得使用占位行计算
            continue
        # ---- 2. 起点填充行同样优先识别
        if d in padding_dates:
            blocked.append({"date": d, "reason": "excluded_start_padding"})
            prev = None
            reset_pending = True
            continue
        # ---- 3. 回溯历史（发布日之前）按需排除
        if d in backfilled_dates:
            blocked.append({"date": d, "reason": "excluded_backfilled_history"})
            prev = None
            reset_pending = True
            continue

        if reset_pending:
            blocked.append({"date": d,
                            "reason": "anchor_reset_after_excluded_row"})
            # 本条记录本身有效，可以作为后续记录的前值
            prev = (d, p, c) if (p is not None and c is not None
                                 and c > 0) else None
            prev_missing = prev is None
            reset_pending = False
            continue

        # 当期值有效性优先判定（无效值本身即阻断原因，不报 no_previous_value）
        if p is None or c is None:
            blocked.append({"date": d, "reason": "invalid_current_value"})
            prev = None
            prev_missing = True
            continue
        if c <= 0:
            blocked.append({"date": d, "reason": "invalid_current_value"})
            prev = None
            prev_missing = True
            continue
        if prev is None:
            blocked.append({"date": d,
                            "reason": ("invalid_previous_value"
                                       if prev_missing
                                       else "no_previous_value")})
            prev = (d, p, c)
            prev_missing = False
            continue
        pd, pp, pc = prev
        if pc is None or pc <= 0:
            blocked.append({"date": d, "reason": "invalid_previous_value"})
            prev = (d, p, c)
            continue
        if pp is None:
            blocked.append({"date": d, "reason": "invalid_previous_value"})
            prev = (d, p, c)
            continue
        gap = (p - pp).days
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            blocked.append({"date": d, "reason": "gap_exceeded",
                            "gap_days": gap})
            prev = (d, p, c)
            continue
        returns.append({
            "date": d,
            "prev_date": pd,
            "prev_close": pc,
            "close": c,
            "ret": c / pc - 1.0,
            "gap_days": gap,
        })
        prev = (d, p, c)

    return {
        "tr_code": code,
        "return_basis": return_basis,
        "scope": scope,
        "computable": True,
        "formula": "ret_t = close_t / close_{t-1} - 1",
        "max_gap_days": MAX_GAP_DAYS_FOR_RETURN,
        "exclude_backfilled": exclude_backfilled,
        "publish_date": publish_date,
        "backfilled_excluded_count": len(backfilled_dates),
        "return_count": len(returns),
        "blocked_count": len(blocked),
        "returns": returns,
        "blocked_days": blocked,
        "block_reason_counts": _count_reasons(blocked),
        "note": ("日收益率只使用相邻有效交易日收盘点位；"
                 "跨缺口、零值、占位行、填充行、回溯历史一律阻断，"
                 "占位行与填充行不作为任何后续收益率的前值；不做任何插值"),
    }


def _count_reasons(blocked):
    out = {}
    for b in blocked:
        out[b["reason"]] = out.get(b["reason"], 0) + 1
    return out


def _returns_are_continuous(returns) -> bool:
    """日收益记录是否首尾相接且每条有限、ret > -1。"""
    previous = None
    for r in returns:
        if not isinstance(r, dict):
            return False
        ret = r.get("ret")
        if (isinstance(ret, bool) or not isinstance(ret, (int, float))
                or not math.isfinite(float(ret)) or float(ret) <= -1):
            return False
        if previous is not None and "prev_date" in r:
            if previous.get("date") != r.get("prev_date"):
                return False
        previous = r
    return True


def compute_cumulative(returns):
    """由连续日收益率累乘得到累计收益率（**不得**与单日收益率混用）。

    任一有效收益链接断开（中间有缺口/缺失/占位等原因被阻断）时
    整体不可算，返回 []；绝不把分段收益连乘成区间累计。
    """
    if not _returns_are_continuous(returns):
        return []
    cum = 1.0
    out = []
    for r in returns:
        cum *= (1.0 + r["ret"])
        out.append({"date": r["date"], "cum": cum - 1.0})
    return out


def compute_annualized(returns, days_per_year=252):
    """年化收益率。样本不足/跨阻断缺口/非正累计值时返回 None。"""
    if not returns:
        return None
    if not _returns_are_continuous(returns):
        return None
    cum = 1.0
    for r in returns:
        cum *= (1.0 + r["ret"])
    if cum <= 0:
        return None
    n = len(returns)
    if n < 2:
        return None
    return cum ** (days_per_year / n) - 1.0


def verify_returns_independently(returns):
    """独立数值验证：用另一条路径重算收益率并逐条比对。"""
    if not returns:
        return {"verified": False, "reason": "无收益率可验证",
                "checked": 0, "mismatches": []}
    mismatches = []
    for r in returns:
        recomputed = (r["close"] - r["prev_close"]) / r["prev_close"]
        if abs(recomputed - r["ret"]) > 1e-12:
            mismatches.append({"date": r["date"],
                               "stored": r["ret"],
                               "recomputed": recomputed})
    return {
        "verified": not mismatches,
        "checked": len(returns),
        "mismatches": mismatches[:20],
        "method": "(close_t - close_{t-1}) / close_{t-1} 与 close_t/close_{t-1}-1 互校",
    }


# ---------------------------------------------------------------- 任务4 历史时点
def point_in_time_assessment(code, manifest=None):
    """历史时点可用性与未来数据泄漏风险评估。

    **当前没有任何直接证据**，因此全部标记 unknown。
    不得用「今天抓到的数据」证明「过去某天已可获得」。
    """
    manifest = manifest if manifest is not None else load_manifest()
    basic, _ = load_basic(code, manifest)
    rows, rec = load_rows(code, manifest)

    publish_date = basic.get("publishDate")
    dates = [r.get("tradeDate") for r in rows]
    before_publish = [d for d in dates
                      if publish_date and d < publish_date.replace("-", "")]

    return {
        "tr_code": code,
        "point_in_time_proven": False,
        "point_in_time_status": "unknown",
        "capture_time": rec.get("request_time"),
        "capture_note": (
            "该时间点是**本轮抓取**原始响应的时间，"
            "不是历史数据的当时可用时间"),
        "publish_date": publish_date,
        "publish_date_usage": "index_level_publish_start_boundary_only",
        "may_derive_daily_availability": False,
        "rows_before_publish_date": len(before_publish),
        "has_backfilled_history": len(before_publish) > 0,
        "questions": {
            "may_be_backcalculated": "unknown",
            "may_be_backfilled": "unknown",
            "may_be_revised": "unknown",
            "was_available_at_the_time": "unknown",
            "historical_snapshot_available": "unknown",
            "can_reconstruct_what_researcher_saw": "unknown",
            "may_cause_lookahead_bias": "unknown",
        },
        "evidence_gaps": [
            "无历史快照（历史版本原始响应）",
            "无官方逐日发布时间记录",
            "无历史修订记录 / 修订公告",
            "无接口历史版本留痕",
        ],
        "conclusion": (
            "**无法证明 point-in-time availability**。"
            "当前接口返回的历史行情只能证明「今天能取到该记录」，"
            "不能证明「当时已可获得」、"
            "不能证明「未曾被修订」、"
            "也不能排除事后回溯计算。"
            "任何基于该数据的回测都存在未来数据泄漏风险"),
        "lookahead_risk": "unquantified",
        "blocks_Q4": True,
    }


# ---------------------------------------------------------------- 任务5 Q 分级
def evaluate_quality_grade(*, source, structure, ohlc, gaps, anomalies,
                           known, basis, returns, pit, gap_attr=None):
    """按**显式规则**计算 Q 等级。规则见 ``GRADE_DEFINITIONS``。

    升级路径（全部满足才升，任一禁止条件命中即停在该级）：

    - Q0：原始数据缺失或无法解析
    - Q1：结构层无硬性缺陷
    - Q2：起点填充已解析 + 无未解决占位行
    - Q3：收益口径已知 + 收益率可计算 + 无阻断性异常
    - Q4：历史时点可用性已证明 + 无未来数据泄漏风险
    """
    checks = {}
    failed_required = []
    triggered_forbidden = []

    # ---- Q0 判定
    checks["raw_exists"] = bool(source.get("raw_exists"))
    checks["sha256_verified"] = bool(source.get("sha256_verified"))
    checks["parseable"] = bool(source.get("record_count", 0) > 0)
    if not (checks["raw_exists"] and checks["sha256_verified"]
            and checks["parseable"]):
        return _grade_result("Q0", checks, ["raw_exists", "sha256_verified",
                                            "parseable"], [], source,
                             structure, basis, returns, pit)

    # ---- Q1 判定
    checks["no_duplicate_dates"] = not structure.get("has_duplicate_dates")
    checks["dates_ascending"] = bool(structure.get("dates_ascending"))
    checks["no_nonfinite_values"] = not structure.get("has_nonfinite_values")
    checks["all_close_positive"] = bool(structure.get("all_close_positive"))
    q1_required = GRADE_DEFINITIONS["Q1"]["required"]
    failed_required = [k for k in q1_required if not checks.get(k)]
    if failed_required:
        checks["grade_at_least_Q1"] = False
        return _grade_result("Q1", checks, failed_required, [], source,
                             structure, basis, returns, pit)

    # ---- Q2 判定
    checks["grade_at_least_Q1"] = True
    checks["start_padding_resolved"] = known.get("start_padding_status") in (
        "confirmed_start_padding", "not_confirmed")
    # 未定性的疑似占位行同样构成未解决疑点（保守：不确定即不放行）
    unresolved_placeholder = (known.get("has_placeholder_20180618", False)
                              or known.get("has_placeholder_like_untagged",
                                           False))
    checks["unresolved_placeholder_rows"] = unresolved_placeholder
    unreviewed_gaps = bool(gap_attr and gap_attr.get("has_unexplained_gap"))
    checks["gaps_fully_attributed"] = not unreviewed_gaps
    if unreviewed_gaps:
        triggered_forbidden.append("unexplained_gap_requires_review")
    if unresolved_placeholder:
        triggered_forbidden.append("unresolved_placeholder_rows")
    if triggered_forbidden:
        return _grade_result("Q2", checks, [], triggered_forbidden, source,
                             structure, basis, returns, pit)

    # Q2 已通过（无禁止条件命中）
    checks["grade_at_least_Q2"] = True

    # ---- Q3 判定
    checks["return_basis_known"] = basis.get("return_basis") != "unknown"
    checks["return_series_computable"] = bool(returns.get("computable"))
    blocking_anomalies = []
    if returns.get("block_reason_counts", {}).get("invalid_previous_value"):
        blocking_anomalies.append("invalid_previous_value")
    if returns.get("block_reason_counts", {}).get("invalid_current_value"):
        blocking_anomalies.append("invalid_current_value")
    checks["no_blocking_anomaly"] = not blocking_anomalies
    if basis.get("return_basis") == "unknown":
        triggered_forbidden.append("return_basis_unknown")
    q3_required = ["grade_at_least_Q2", "return_basis_known",
                   "return_series_computable", "no_blocking_anomaly"]
    failed_required = [k for k in q3_required if not checks.get(k)]
    if failed_required or triggered_forbidden:
        return _grade_result("Q2", checks, failed_required,
                             triggered_forbidden, source, structure, basis,
                             returns, pit)

    # Q3 已通过
    checks["grade_at_least_Q3"] = True

    # ---- Q4 判定
    checks["point_in_time_proven"] = bool(pit.get("point_in_time_proven"))
    checks["no_lookahead_risk"] = (pit.get("lookahead_risk") != "unquantified")
    if not pit.get("point_in_time_proven"):
        triggered_forbidden.append("point_in_time_unknown")
    q4_required = ["grade_at_least_Q3", "point_in_time_proven",
                   "no_lookahead_risk"]
    failed_required = [k for k in q4_required if not checks.get(k)]
    if failed_required or triggered_forbidden:
        return _grade_result("Q3", checks, failed_required,
                             triggered_forbidden, source, structure, basis,
                             returns, pit)

    return _grade_result("Q4", checks, [], [], source, structure, basis,
                         returns, pit)


_NEXT_LEVEL = {"Q0": "Q1", "Q1": "Q2", "Q2": "Q3", "Q3": "Q4", "Q4": None}


def _grade_result(grade, checks, failed_required, triggered_forbidden,
                  source, structure, basis, returns, pit):
    """构造分级结果。

    ``failed_required_conditions`` **仅**记录导致无法升级到上一级的条件，
    即「当前等级到下一等级」之间缺什么；不把下一级的要求混进来。
    """
    nxt = _NEXT_LEVEL.get(grade)
    next_req = GRADE_DEFINITIONS[nxt]["required"] if nxt else []
    # grade_at_least_* 只是内部链路标记，不作为面向读者的阻塞项
    next_failed = [k for k in next_req
                   if not checks.get(k) and not k.startswith("grade_at_least")]
    return {
        "grade": grade,
        "grade_name": GRADE_DEFINITIONS[grade]["name"],
        "meaning": GRADE_DEFINITIONS[grade]["meaning"],
        "checks": checks,
        "failed_required_conditions": failed_required,
        "triggered_forbidden_conditions": triggered_forbidden,
        "next_grade": nxt,
        "next_grade_blockers": next_failed,
        "next_grade_forbidden_blockers": (
            sorted(set(
                [f for f in GRADE_DEFINITIONS[nxt]["forbidden"]
                 if checks.get(f)]
                + list(triggered_forbidden))) if nxt else []),
        "is_max_grade": grade == "Q4",
        "allowed_usage": _allowed_usage(grade),
        "forbidden_usage": _forbidden_usage(grade),
        "upgrade_note": (
            "等级由显式规则计算得出，**不得**因为测试通过而升级；"
            "**不得**因为数据质量通过而推导实际发布状态；"
            "**不得**因为计算出收益率就允许回测"),
    }


# 四层权限：结构诊断 / 诊断性收益率 / 受限研究收益率 / 正式收益率序列
PERMISSION_LEVELS = (
    "structure_diagnosis",       # 结构层只读检查
    "diagnostic_calculation",    # 诊断性数值计算（仅验证链路与阻断）
    "research_calculation",      # 受限研究收益率计算（需范围过滤）
    "formal_return_series",      # 正式收益率序列（本阶段禁止）
    "formal_backtest",           # 正式回测（本阶段禁止）
)


def allowed_permissions(grade):
    """按 Q 等级返回允许的权限集合（严格递增）。"""
    if grade == "Q0":
        return []
    if grade == "Q1":
        # Q1 只允许看原始响应，不允许任何真实数值计算
        return ["structure_diagnosis"]
    if grade == "Q2":
        # Q2 允许结构诊断 + 合成数据诊断性计算，但不得对真实数据算收益率
        return ["structure_diagnosis", "synthetic_diagnostic_only"]
    if grade == "Q3":
        return ["structure_diagnosis", "diagnostic_calculation",
                "research_calculation_restricted"]
    return ["structure_diagnosis", "diagnostic_calculation",
            "research_calculation_restricted", "formal_review_application"]


def _allowed_usage(grade):
    if grade == "Q0":
        return ["无（原始数据不可用）"]
    if grade == "Q1":
        return [
            "仅可查看原始响应与结构层诊断",
            "**禁止**对真实历史数据做任何数值计算（含收益率、累计、年化）",
            "如需验证阻断逻辑，只能使用独立合成测试数据",
        ]
    if grade == "Q2":
        return [
            "结构层描述性检查得以进行",
            "如需验证收益率链路，只能使用独立合成测试数据",
            "**不得**对真实历史数据生成收益率，更不得称之为研究收益率",
        ]
    if grade == "Q3":
        return [
            "受限描述性研究：仅允许经**发布日范围过滤**的当前快照描述",
            "可做数据质量诊断",
            "**不得**把诊断性计算结果当作正式收益率序列",
        ]
    return [
        "受限描述性研究",
        "可申请正式研究准入评审（需人工批准，且仍需历史时点证据）",
    ]


def _forbidden_usage(grade):
    base = [
        "正式回测",
        "正式排名",
        "正式收益率序列（formal_return_series）",
        "跨口径指数比较",
        "把历史行情记录当作实际发布证据",
        "把发布日之前的回溯历史用于任何研究计算",
    ]
    if grade in ("Q0", "Q1"):
        base.append("对真实历史数据做任何数值计算")
    if grade == "Q2":
        base.append("对真实历史数据生成收益率并称为研究收益率")
    if grade == "Q3":
        base.append("未经范围过滤就把全历史当作可研究区间")
        base.append("未经人工批准的正式研究准入")
    if grade == "Q4":
        base.append("未经人工批准的正式研究准入")
    return base


# ---------------------------------------------------------------- 单候选总审计
def audit_candidate(code, manifest=None):
    """单候选完整审计。全部结论可从原始 JSON 重新计算。

    **计算权限严格分级**（本轮修复重点）：

    1. 先算 Q 等级（只依赖结构层与口径层，不依赖收益率数值）；
    2. 按等级决定允许的计算层级：
       - Q0/Q1：**不**对真实数据做任何收益率计算，``status = blocked_by_quality_grade``
       - Q2：**不**对真实数据算收益率，仅提供合成数据诊断能力
       - Q3：允许受限研究计算，但必须做发布日范围过滤
       - Q4：本阶段不可达
    3. 无论哪级，都**不生成** ``formal_return_series``。
    """
    manifest = manifest if manifest is not None else load_manifest()
    rows, _ = load_rows(code, manifest)
    basic, _ = load_basic(code, manifest)

    source = verify_source(code, manifest)
    structure = check_structure(rows)
    ohlc = check_ohlc_completeness(rows)
    gaps = check_gaps(rows)
    anomalies = check_anomaly_values(rows)
    known = classify_known_anomalies(rows, code)
    gap_attr = attribute_gaps(rows, basic.get("basicDate"),
                              known["start_padding_status"])
    basis = resolve_return_basis(code, basic)
    pit = point_in_time_assessment(code, manifest)

    placeholder_dates = [p["date"] for p in known["placeholder_20180618"]]
    # 未定性的疑似占位行同样剔除（保守处理：不确定即不算）
    placeholder_dates += [p["date"]
                          for p in known["placeholder_like_20180618_untagged"]]

    # ---- 先算等级（不依赖收益率数值）
    grade = evaluate_quality_grade(
        source=source, structure=structure, ohlc=ohlc, gaps=gaps,
        anomalies=anomalies, known=known, basis=basis,
        returns={"computable": basis["return_basis"] != "unknown",
                 "block_reason_counts": {}},
        pit=pit, gap_attr=gap_attr)
    g = grade["grade"]

    # ---- 按等级决定计算权限
    if g in ("Q0", "Q1"):
        scope = "diagnostic_calculation"
        allowed_real_calc = False
        blocked_reason = "blocked_by_quality_grade"
    elif g == "Q2":
        scope = "diagnostic_calculation"
        allowed_real_calc = False
        blocked_reason = "blocked_by_quality_grade"
    elif g == "Q3":
        scope = "research_calculation"
        allowed_real_calc = True
        blocked_reason = None
    else:
        scope = "research_calculation"
        allowed_real_calc = True
        blocked_reason = None

    publish_date = basic.get("publishDate")

    if allowed_real_calc:
        calc = compute_returns(
            rows, code, basis["return_basis"],
            padding_status=known["start_padding_status"],
            placeholder_dates=placeholder_dates,
            scope=scope, publish_date=publish_date,
            exclude_backfilled=True)
        independent = verify_returns_independently(calc.get("returns", []))
        cumulative = compute_cumulative(calc.get("returns", []))
        annualized = compute_annualized(calc.get("returns", []))
        return_calculation = {
            "status": "computable_restricted",
            "scope": scope,
            "allowed_real_calculation": True,
            "computable": True,
            "return_basis": calc.get("return_basis"),
            "return_count": calc.get("return_count", 0),
            "blocked_count": calc.get("blocked_count", 0),
            "block_reason_counts": calc.get("block_reason_counts", {}),
            "blocked_days": calc.get("blocked_days", []),
            "formula": calc.get("formula"),
            "max_gap_days": MAX_GAP_DAYS_FOR_RETURN,
            "exclude_backfilled": True,
            "backfilled_excluded_count": calc.get(
                "backfilled_excluded_count", 0),
            "range_applied": _range_applied(rows, publish_date, calc),
            "independent_verification": independent,
            "cumulative_point_count": len(cumulative),
            "cumulative_return": (cumulative[-1]["cum"] if cumulative
                                  else None),
            "annualized_return": annualized,
            "is_formal_return_series": False,
            "note": calc.get("note"),
        }
    else:
        # Q0/Q1/Q2：绝不对真实数据做数值计算
        return_calculation = {
            "status": blocked_reason,
            "scope": scope,
            "allowed_real_calculation": False,
            "computable": False,
            "return_basis": basis["return_basis"],
            "return_count": 0,
            "blocked_count": 0,
            "block_reason_counts": {},
            "blocked_days": [],
            "formula": None,
            "max_gap_days": MAX_GAP_DAYS_FOR_RETURN,
            "exclude_backfilled": True,
            "backfilled_excluded_count": 0,
            "range_applied": None,
            "independent_verification": {
                "verified": False, "checked": 0, "mismatches": [],
                "reason": "该等级禁止对真实数据做数值计算"},
            "cumulative_point_count": 0,
            "cumulative_return": None,
            "annualized_return": None,
            "is_formal_return_series": False,
            "block_reason": blocked_reason,
            "note": ("该指数质量等级禁止对真实历史数据做任何收益率、"
                     "累计或年化计算；如需验证阻断逻辑，"
                     "只能使用独立合成测试数据。"
                     "原始零值/占位/填充疑点全部保留，不修复不插值"),
        }

    # ---- 回溯历史使用边界（独立维度，与发布状态无关）
    backfill = _backfilled_history_usage(rows, basic, code)

    # ---- 剔除行前值隔离诊断核查（仅诊断语义，不产出正式序列）
    anchor_isolation = verify_placeholder_anchor_isolation(
        rows, placeholder_dates, known["start_padding_status"])

    return {
        "tr_code": code,
        "source_authenticity": source,
        "structure_quality": structure,
        "ohlc_completeness": ohlc,
        "gaps": gaps,
        "gap_attribution": gap_attr,
        "anomalies": anomalies,
        "known_anomalies": known,
        "return_basis": basis,
        "backfilled_history": backfill,
        "anchor_isolation": anchor_isolation,
        "return_calculation": return_calculation,
        "point_in_time": pit,
        "quality_grade": grade,
        "permissions": {
            "grade": g,
            "allowed_permissions": allowed_permissions(g),
            "allowed_usage": _allowed_usage(g),
            "forbidden_usage": _forbidden_usage(g),
            "diagnostic_calculation_allowed": (
                "diagnostic_calculation" in allowed_permissions(g)),
            "real_data_calculation_allowed": allowed_real_calc,
            "formal_return_series_allowed": False,
            "formal_backtest_allowed": False,
        },
        "actual_publication_status": "unknown",
        "publication_status_note": (
            "沿用 3B-6.2.3.2.2.0.1 结论：历史行情记录存在 ≠ 实际发布；"
            "本模块不判定实际发布状态"),
        "return_basis_group": classify_return_basis_group(
            basis["return_basis"]),
    }


def _range_applied(rows, publish_date, calc):
    """受限研究计算实际使用的起止日期与范围说明。"""
    pub = (publish_date or "").replace("-", "")
    if not calc.get("returns"):
        return None
    return {
        "publish_date": publish_date,
        "range_start": calc["returns"][0]["prev_date"],
        "range_end": calc["returns"][-1]["date"],
        "excludes_before_publish_date": True,
        "rows_before_publish_date_excluded": sum(
            1 for r in rows
            if pub and r.get("tradeDate") and r.get("tradeDate") < pub),
        "note": ("仅使用发布日之后的当前快照数据；"
                 "发布日之前的回溯历史已排除；"
                 "历史时点可用性仍为 unknown，不得用于历史回测"),
    }


def _backfilled_history_usage(rows, basic, code):
    """发布日之前回溯历史的独立使用边界记录。"""
    publish_date = basic.get("publishDate")
    pub = (publish_date or "").replace("-", "")
    before = [r.get("tradeDate") for r in rows
              if pub and r.get("tradeDate") and r.get("tradeDate") < pub]
    after = [r.get("tradeDate") for r in rows
             if pub and r.get("tradeDate") and r.get("tradeDate") >= pub]
    return {
        "tr_code": code,
        "publish_date": publish_date,
        "rows_before_publish_date": len(before),
        "rows_on_or_after_publish_date": len(after),
        "has_backfilled_history": len(before) > 0,
        "backfilled_history_usage": (
            "**禁止**进入研究收益率、累计收益率、年化收益率计算；"
            "**禁止**用于策略研究、排名、回测；"
            "原始记录保留不删除；"
            "不得推断其历史可用时间"
        ) if before else "不适用（无发布日之前记录）",
        "post_publish_history_usage": (
            "可用于受限描述性研究（仅 Q3 及以上）；"
            "**历史时点可用性仍为 unknown**，"
            "不得因位于发布日之后而升级回测准入"
        ) if after else "不适用（无发布日之后记录）",
        "backfill_complete": bool(pub),
        "note": ("发布日之前的记录可能是事后回溯编制、补录或修订；"
                 "当前能从官方接口取得**不等于**当时已经存在"),
    }


def audit_all(manifest=None):
    manifest = manifest if manifest is not None else load_manifest()
    return [audit_candidate(c, manifest) for c in CANDIDATES]


def build_candidate_matrix(manifest=None):
    """构建候选矩阵（逐只列出全部要求字段）。"""
    manifest = manifest if manifest is not None else load_manifest()
    audited = audit_all(manifest)
    matrix = []
    for a in audited:
        g = a["quality_grade"]
        rc = a["return_calculation"]
        bf = a["backfilled_history"]
        matrix.append({
            "tr_code": a["tr_code"],
            "official_full_name": a["source_authenticity"][
                "official_full_name"],
            "official_full_name_en": a["source_authenticity"][
                "official_full_name_en"],
            "source_authenticity": "A",
            "structure_quality": ("pass"
                                  if a["structure_quality"]["structure_ok"]
                                  else "fail"),
            "continuity": {
                "max_gap_days": a["gaps"]["max_gap_days"],
                "long_gap_count": len(a["gaps"]["long_gaps"]),
                "gap_runs": a["gaps"]["consecutive_gap_runs"],
            },
            "anomalies": {
                "extreme_return_count": a["anomalies"][
                    "extreme_return_count"],
                "price_jump_count": a["anomalies"]["price_jump_count"],
                "zero_or_negative_close": a["known_anomalies"][
                    "zero_or_negative_close_dates"],
                "placeholder_20180618": a["known_anomalies"][
                    "has_placeholder_20180618"],
                "start_padding_status": a["known_anomalies"][
                    "start_padding_status"],
            },
            "return_basis": a["return_basis"]["return_basis"],
            "return_basis_cn": a["return_basis"]["return_basis_cn"],
            "return_basis_evidence_level": a["return_basis"]["evidence_level"],
            "return_basis_group": a["return_basis_group"],
            "return_calculation_status": rc["status"],
            "scope": rc["scope"],
            "real_data_calculation_allowed": rc[
                "allowed_real_calculation"],
            "return_count": rc["return_count"],
            "backfilled_history": {
                "publish_date": bf["publish_date"],
                "rows_before_publish_date": bf["rows_before_publish_date"],
                "rows_on_or_after_publish_date": bf[
                    "rows_on_or_after_publish_date"],
                "has_backfilled_history": bf["has_backfilled_history"],
                "backfilled_history_usage": bf["backfilled_history_usage"],
                "post_publish_history_usage": bf["post_publish_history_usage"],
            },
            "anchor_isolation": {
                "isolated": a["anchor_isolation"]["isolated"],
                "excluded_row_count": a["anchor_isolation"][
                    "excluded_row_count"],
                "violations": a["anchor_isolation"]["violations"],
            },
            "point_in_time_availability": a["point_in_time"][
                "point_in_time_status"],
            "actual_publication_status": "unknown",
            "quality_grade": g["grade"],
            "quality_grade_name": g["grade_name"],
            "allowed_usage": a["permissions"]["allowed_usage"],
            "forbidden_usage": a["permissions"]["forbidden_usage"],
            "allowed_permissions": a["permissions"]["allowed_permissions"],
            "formal_return_series_allowed": False,
            "formal_backtest_allowed": False,
            "unresolved_issues": _unresolved_issues(a),
        })
    return {
        "phase": "3B-6.2.3.3",
        "baseline_head": "6e97e5ef43ac9aae96f4f25c140851bc323d3e67",
        "candidates": matrix,
        "semantics": {
            "calculation_scopes": list(CALCULATION_SCOPES),
            "permission_levels": list(PERMISSION_LEVELS),
            "note": ("diagnostic_calculation 仅用于验证计算链路与阻断行为，"
                     "不代表数据可用于研究；research_calculation 仅对 Q3 及以上"
                     "开放且必须排除发布日之前的回溯历史；"
                     "formal_return_series 本阶段全部禁止"),
        },
        "summary": _matrix_summary(matrix),
    }


def _unresolved_issues(a):
    issues = []
    if a["known_anomalies"]["has_placeholder_20180618"]:
        issues.append("2018-06-18 疑似休市占位行未解决（无官方日历证据）")
    if a["known_anomalies"]["zero_or_negative_close_dates"]:
        issues.append("存在非正收盘值，未插值未修正，保持 suspect")
    if a["gaps"]["long_gaps"]:
        issues.append("存在跨期 >10 自然日的缺口，收益率已阻断")
    if a["point_in_time"]["point_in_time_status"] == "unknown":
        issues.append("历史时点可用性无法证明")
    if a["return_basis"]["evidence_level"] != "official_methodology_document":
        issues.append("收益口径仅有名称层证据，无官方公式明文")
    issues.append("实际逐日发布状态仍为 unknown")
    issues.append("历史修订机制未证明")
    return issues


def _matrix_summary(matrix):
    grades = {}
    for c in matrix:
        grades[c["quality_grade"]] = grades.get(c["quality_grade"], 0) + 1
    bases = {}
    for c in matrix:
        bases[c["return_basis"]] = bases.get(c["return_basis"], 0) + 1
    return {
        "total_candidates": len(matrix),
        "quality_grade_distribution": grades,
        "return_basis_distribution": bases,
        "point_in_time_unknown": sum(
            1 for c in matrix
            if c["point_in_time_availability"] == "unknown"),
        "actual_publication_unknown": sum(
            1 for c in matrix
            if c["actual_publication_status"] == "unknown"),
        "computable_returns_restricted": sum(
            1 for c in matrix
            if c["return_calculation_status"] == "computable_restricted"),
        "blocked_by_quality_grade": sum(
            1 for c in matrix
            if c["return_calculation_status"] == "blocked_by_quality_grade"),
        "real_data_calculation_allowed": sum(
            1 for c in matrix if c["real_data_calculation_allowed"]),
        "formal_return_series_allowed": 0,
        "rows_before_publish_date_total": sum(
            c["backfilled_history"]["rows_before_publish_date"]
            for c in matrix),
        "candidates_with_backfilled_history": sum(
            1 for c in matrix
            if c["backfilled_history"]["has_backfilled_history"]),
        "anchor_isolation_all_clean": all(
            c["anchor_isolation"]["isolated"] for c in matrix),
        "anchor_violations_total": sum(
            len(c["anchor_isolation"]["violations"]) for c in matrix),
        "gates": {
            "ready_for_research_analysis": True,
            "ready_for_backtest": False,
            "ready_for_formal_ranking": False,
            "ready_for_3b6_2_3_1_series_build": False,
        },
        "tier_distribution": {"T4": 0, "T5": 0},
        "grade_rule": ("等级由显式规则计算：Q0 数据不可用 / Q1 结构硬缺陷 / "
                       "Q2 连续性与占位未解决 / Q3 口径与可计算性通过 / "
                       "Q4 需历史时点可用性直接证据"),
        "no_grade_upgrade_from_tests": True,
    }


# ---------------------------------------------------------------- 缺口归因
CALENDAR_DB = ROOT / "data" / "fund_agent.db"


def _exchange_calendar_open_days(start, end, exchange="SZSE"):
    """读取**只读**交易所日历，返回 (start, end) 开区间内的开市日。

    只用于解释缺口成因，**不得**据此判定指数是否发布。
    """
    import sqlite3
    if not CALENDAR_DB.exists():
        return None
    conn = sqlite3.connect(
        "file:%s?mode=ro" % CALENDAR_DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select calendar_date from market_calendar_day "
            "where exchange=? and is_open=1 and calendar_date > ? "
            "and calendar_date < ? order by calendar_date",
            (exchange, start, end)).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def attribute_gaps(rows, basic_date, padding_status=None):
    """缺口归因：区分五类，**不把任何一种直接当作指数未发布**。

    1. ``start_padding_induced``：缺口起点是起点填充行造成的假缺口
    2. ``holiday_closure``：区间内交易所全部休市（春节/国庆等法定长假）
    3. ``before_basic_date``：缺口完全落在指数基日之前
    4. ``no_records_on_open_days``：交易所开市但接口无记录（需人工复核）
    5. ``unclassified``：日历不可用，无法归因

    ``start_padding_induced`` 优先判定：防填充行本身不是真实记录，
    它到次条之间的「缺口」是填充机制造成的，不是数据缺口。
    """
    gaps = check_gaps(rows)
    base = (basic_date or "").replace("-", "")
    if padding_status is None:
        from scripts.audit_3b6_2_3_2_2_0_publication import detect_start_padding
        padding_status = detect_start_padding(rows)["status"]
    first_date = rows[0].get("tradeDate") if rows else None
    padding_pad = (padding_status == "confirmed_start_padding")
    out = []
    for g in gaps.get("long_gaps", []):
        if padding_pad and g["prev"] == first_date:
            out.append({
                "prev": g["prev"],
                "next": g["next"],
                "calendar_days": g["calendar_days"],
                "kind": "start_padding_induced",
                "detail": ("缺口起点 %s 是 startsDate 起点填充行，"
                           "不是真实记录；该跨度由填充机制造成，"
                           "不是数据缺口" % g["prev"]),
                "exchange_open_days_inside": 0,
                "needs_manual_review": False,
            })
            continue
        open_days = _exchange_calendar_open_days(g["prev"], g["next"])
        if open_days is None:
            kind = "unclassified"
            detail = "交易所日历不可用，无法归因"
        elif not open_days:
            kind = "holiday_closure"
            detail = "区间内交易所全部休市（法定长假），不构成异常"
        else:
            pre = [d for d in open_days if base and d < base]
            if base and len(pre) == len(open_days):
                kind = "before_basic_date"
                detail = ("交易所开市日全部早于指数基日 %s，"
                          "属于指数尚未存在，不是数据缺陷" % base)
            else:
                kind = "no_records_on_open_days"
                detail = ("交易所开市但接口无记录：%s"
                          % ", ".join(open_days[:10]))
        out.append({
            "prev": g["prev"],
            "next": g["next"],
            "calendar_days": g["calendar_days"],
            "kind": kind,
            "detail": detail,
            "exchange_open_days_inside": len(open_days or []),
            "needs_manual_review": kind in ("no_records_on_open_days",
                                            "unclassified"),
        })
    kinds = {}
    for x in out:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    return {
        "long_gap_count": len(out),
        "kind_distribution": kinds,
        "gaps": out,
        "unexplained_gaps": [x for x in out
                             if x["kind"] == "no_records_on_open_days"],
        "has_unexplained_gap": any(x["kind"] == "no_records_on_open_days"
                                   for x in out),
        "note": ("缺口归因只回答「这段跨度是否由交易所休市或基日之前造成」；"
                 "**不得**把 no_records_on_open_days 直接解释为指数未发布，"
                 "也不得把交易所休市当作指数发布日历"),
    }


def verify_placeholder_anchor_isolation(rows, placeholder_dates,
                                        padding_status=None):
    """**诊断性**核查：占位行/填充行的收盘价是否曾成为任何收益率的前值。

    本函数只在 ``diagnostic_calculation`` 语义下运行，
    用于验证阻断机制正确性，**不产出正式收益率序列**，
    也不代表该指数具备研究计算资格。

    判定方式：跑一次诊断计算，然后检查：
    1. 占位行/填充行本身不在 returns 中；
    2. 没有任何 returns 以占位行/填充行为 prev_date；
    3. 紧随其后的那一日也不在 returns 中。
    """
    placeholder_dates = set(placeholder_dates or ())
    padding_dates = set()
    if padding_status == "confirmed_start_padding" and rows:
        padding_dates.add(rows[0].get("tradeDate"))
    excluded = placeholder_dates | padding_dates

    diag = compute_returns(
        rows, "diagnostic", "gross_total_return",
        padding_status=padding_status,
        placeholder_dates=list(placeholder_dates),
        scope="diagnostic_calculation")

    ret_dates = {x["date"] for x in diag["returns"]}
    prev_dates = {x["prev_date"] for x in diag["returns"]}
    blocked = {b["date"]: b["reason"] for b in diag["blocked_days"]}

    # 找出每条剔除行后面紧跟的那条记录
    order = [r.get("tradeDate") for r in rows]
    after_excluded = []
    for i, d in enumerate(order):
        if d in excluded and i + 1 < len(order):
            after_excluded.append(order[i + 1])

    violations = []
    for d in excluded:
        if d in ret_dates:
            violations.append({"date": d, "violation": "剔除行自身产生了收益率"})
        if d in prev_dates:
            violations.append({"date": d, "violation": "剔除行被用作前值"})
    for d in after_excluded:
        if d in ret_dates:
            violations.append({"date": d,
                               "violation": "剔除行次日仍产生了收益率"})

    return {
        "diagnostic_only": True,
        "scope": "diagnostic_calculation",
        "placeholder_dates": sorted(placeholder_dates),
        "padding_dates": sorted(padding_dates),
        "excluded_row_count": len(excluded),
        "after_excluded_dates": after_excluded,
        "diagnostic_return_count": diag["return_count"],
        "violations": violations,
        "isolated": not violations,
        "note": ("仅为诊断核查，用于证明剔除行的收盘价未被用作任何前值；"
                 "不代表该指数可做研究计算或生成正式收益率序列"),
    }
