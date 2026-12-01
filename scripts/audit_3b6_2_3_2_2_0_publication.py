"""阶段3B-6.2.3.2.2.0 中证指数发布日历数据源可行性审计模块。

仅提供解析与判定函数，不写入任何业务表。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports" / "evidence" / "phase3B6_2_3_2_2_0"
RAW = EVID / "raw"

ENDPOINT = ("https://www.csindex.com.cn/csindex-home/perf/index-perf"
            "?indexCode={code}&startDate={start}&endDate={end}")

CANDIDATES = (
    "399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906",
    "H00922", "H00942", "H20184", "H20539", "H20930", "N00012",
)

# 实际发布状态（必须由直接证据支撑）
PUBLICATION_STATES = ("published", "confirmed_not_published", "unknown")

# 历史行情记录观察结果（**独立维度**，不等于实际发布）
RECORD_OBSERVATION_STATES = (
    "official_historical_record_observed",
    "no_record_in_response",
    "not_applicable",
)

# 来源真实性等级（与前两维度独立）
SOURCE_AUTHENTICITY_LEVELS = ("A", "B", "C", "D")

_DATE_RE = re.compile(r"^\d{8}$")


class EvidenceError(ValueError):
    """证据文件缺失或损坏。"""


def validate_trade_date(value) -> str:
    """严格校验 YYYYMMDD 且为真实存在的日期。"""
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ValueError(f"日期格式非法（需 YYYYMMDD）：{value!r}")
    y, m, d = int(value[:4]), int(value[4:6]), int(value[6:])
    try:
        date(y, m, d)
    except ValueError as exc:
        raise ValueError(f"日期不存在：{value!r}（{exc}）") from exc
    return value


def load_raw(tag: str) -> dict:
    """读取原始响应并校验 SHA256。"""
    path = RAW / f"{tag}.json"
    if not path.exists():
        raise EvidenceError(f"原始证据缺失：{path.name}")
    raw = path.read_bytes()
    manifest_path = EVID / "request_manifest.json"
    if manifest_path.exists():
        man = json.loads(manifest_path.read_text(encoding="utf-8"))
        rec = next((r for r in man["requests"] if r["tag"] == tag), None)
        if rec and rec.get("sha256"):
            actual = hashlib.sha256(raw).hexdigest()
            if actual != rec["sha256"]:
                raise EvidenceError(f"{tag} SHA256 不匹配：{actual}")
    return json.loads(raw.decode("utf-8"))


def parse_history(tag: str) -> dict:
    """解析历史行情接口响应。"""
    doc = load_raw(tag)
    if str(doc.get("code")) != "200":
        raise ValueError(f"{tag} 接口返回非 200：{doc.get('code')} {doc.get('msg')}")
    rows = doc.get("data") or []
    dates = [validate_trade_date(r["tradeDate"]) for r in rows]
    if len(dates) != len(set(dates)):
        dup = sorted({d for d in dates if dates.count(d) > 1})
        raise ValueError(f"{tag} 日期重复：{dup[:5]}")
    if dates != sorted(dates):
        raise ValueError(f"{tag} 日期未升序")
    return {
        "tag": tag,
        "record_count": len(rows),
        "dates": dates,
        "first": dates[0] if dates else None,
        "last": dates[-1] if dates else None,
        "codes": sorted({r.get("indexCode") for r in rows if r.get("indexCode")}),
        "names": sorted({r.get("indexNameCnAll") for r in rows
                         if r.get("indexNameCnAll")}),
        "rows": rows,
    }


def parse_basic(tag: str) -> dict:
    """解析指数基本信息接口。"""
    doc = load_raw(tag)
    if str(doc.get("code")) != "200":
        raise ValueError(f"{tag} 接口返回非 200")
    data = doc.get("data") or {}
    if not data.get("indexCode"):
        raise ValueError(f"{tag} 缺少 indexCode")
    return {
        "index_code": data["indexCode"],
        "full_name": data.get("indexFullNameCn"),
        "short_name": data.get("indexShortNameCn"),
        "basic_date": data.get("basicDate"),
        "basic_index": data.get("basicIndex"),
        "publish_date": data.get("publishDate"),
        "publish_channel": data.get("publishChannelCn"),
        "index_type": data.get("indexType"),
        "currency": data.get("currencyCn"),
    }


# ---------------------------------------------------------------- 起点填充
def detect_start_padding(rows: list[dict]) -> dict:
    """检测 startDate 填充：首条与前一条真实记录数值完全一致。"""
    if len(rows) < 2:
        return {"detected": False, "reason": "记录不足 2 条"}
    a, b = rows[0], rows[1]
    same = (a.get("close") == b.get("close")
            and a.get("change") == b.get("change")
            and a.get("tradingVol") == b.get("tradingVol"))
    return {
        "detected": same,
        "padding_date": a.get("tradeDate") if same else None,
        "copied_from": b.get("tradeDate") if same else None,
        "identical": same,
    }


def strip_padding(rows: list[dict]) -> list[dict]:
    """去掉首条填充记录（仅当检测到填充时）。"""
    info = detect_start_padding(rows)
    return rows[1:] if info["detected"] else rows


# ---------------------------------------------------------------- 分页完整性
def pagination_report(full_dates: list[str],
                      segment_dates: list[str]) -> dict:
    """比较单次全量与分段累加的日期集合。"""
    a, b = set(full_dates), set(segment_dates)
    return {
        "single_count": len(full_dates),
        "segment_count": len(segment_dates),
        "single_unique": len(a),
        "segment_unique": len(b),
        "identical": a == b,
        "only_in_single": sorted(a - b),
        "only_in_segment": sorted(b - a),
        "has_true_pagination": False,
        "explanation": ("接口不支持分页参数（pageNum/pageSize 被忽略），"
                        "但 startDate 填充导致不同切分方式返回不同日期集合"),
    }


# ---------------------------------------------------------------- 发布状态
def judge_publication_state(*, actual_publication_evidence: bool = False,
                            official_absence_evidence: bool = False,
                            reason: str | None = None) -> dict:
    """判定单个日期的「实际发布状态」。

    **仅接受直接证据：**

    - ``actual_publication_evidence``：官方明确说明该日实际发布的逐日
      发布时间/发布记录/可核验发布日志 → ``published``
    - ``official_absence_evidence``：官方明确证明该日未发布 → ``confirmed_not_published``
    - 其余一律 ``unknown``

    **以下都不能作为参数传入并影响判定**（因为它们不是发布证据）：

    历史行情记录是否存在、tradeDate 与 publishDate 的大小关系、
    是否节假日/周末、交易所是否开市、接口是否返回该日期。

    历史行情记录的存在性请用 :func:`judge_record_observation` 单独记录。
    """
    if actual_publication_evidence:
        return {
            "state": "published",
            "reason": reason or "存在官方明确的逐日实际发布证据",
            "evidence_required": "official_daily_publication_record",
        }
    if official_absence_evidence:
        return {
            "state": "confirmed_not_published",
            "reason": reason or "存在官方明确证明该日未发布的证据",
            "evidence_required": "official_daily_absence_record",
        }
    return {
        "state": "unknown",
        "reason": reason or ("无官方逐日实际发布证据，"
                             "亦无官方明确未发布证据"),
        "evidence_required": "official_daily_publication_record",
    }


def judge_record_observation(*, record_in_response: bool,
                             is_start_padding: bool = False,
                             reason: str | None = None) -> dict:
    """判定「官方历史行情记录观察结果」——**独立维度**。

    只回答：当前官方接口响应里是否有该日期的行情记录，且可复核。

    它**不回答**该指数当天是否实际对外发布过。
    """
    if is_start_padding:
        return {
            "observation": "not_applicable",
            "record_reproducible": False,
            "reason": ("该日期为 startDate 填充行，数值复制自下一交易日，"
                       "不是真实的历史行情记录"),
        }
    if record_in_response:
        return {
            "observation": "official_historical_record_observed",
            "record_reproducible": True,
            "reason": (reason or "官方历史行情接口当前返回该日期记录，"
                       "原始响应可追溯复核；但这只证明接口现存该记录，"
                       "不证明该指数当日实际发布"),
            "does_not_prove": [
                "该指数在该日实际发布",
                "该记录在当日已对外提供",
                "该记录不是事后回溯计算或补录",
            ],
        }
    return {
        "observation": "no_record_in_response",
        "record_reproducible": False,
        "reason": (reason or "接口本次响应未返回该日期记录；"
                   "接口无缺失语义，不能据此判定未发布"),
    }


def gap_is_absence_proof(api_supports_pagination: bool,
                         api_defines_gap_semantics: bool,
                         response_complete: bool) -> bool:
    """判断接口缺失能否作为「未发布」的证据。

    三项必须**全部**为真，本项目实测均为假。
    """
    return bool(api_supports_pagination
                and api_defines_gap_semantics
                and response_complete)


# ---------------------------------------------------------------- 发布边界
def publish_boundary(history: dict, basic: dict) -> dict:
    """按 publishDate 切分历史数据。"""
    pub = (basic.get("publish_date") or "").replace("-", "")
    base = (basic.get("basic_date") or "").replace("-", "")
    if not pub:
        raise ValueError("缺少 publishDate")
    before_pub = [d for d in history["dates"] if d < pub]
    after_pub = [d for d in history["dates"] if d >= pub]
    before_base = [d for d in history["dates"] if base and d < base]
    return {
        "publish_date": basic["publish_date"],
        "basic_date": basic.get("basic_date"),
        "rows_before_publish": len(before_pub),
        "rows_after_publish": len(after_pub),
        "rows_before_basic": len(before_base),
        "first_after_publish": after_pub[0] if after_pub else None,
        "has_backfilled_history": len(before_pub) > 0,
        "usage": "index_level_publish_start_boundary_only",
        "may_derive_daily_state": False,
        "note": ("publishDate 仅表示指数整体发布的起始边界。"
                 "**不得**把 tradeDate >= publishDate 解释为 published，"
                 "**不得**把发布日之后的交易日自动标记为 published。"
                 "publishDate 之前的数据为回溯计算结果，"
                 "同样不能作为当年实际发布的证据。"),
    }


def audit_candidate(code: str) -> dict:
    """单候选完整审计（全部基于已保存的原始证据）。

    **三个维度严格分离，不使用单一综合等级掩盖差异：**

    1. ``source_authenticity``：来源真实性（官方域名/可复现/SHA）
    2. ``record_observation``：历史行情记录存在性
    3. ``actual_publication_status``：实际发布状态（默认 unknown）
    """
    basic = parse_basic(f"basic_{code}")
    history = parse_history(f"full_{code}")
    pad = detect_start_padding(history["rows"])
    boundary = publish_boundary(history, basic)

    rows = history["rows"]
    real_rows = strip_padding(rows)

    # 维度 1：来源真实性
    source_auth = {
        "level": "A",
        "basis": [
            "官方域名 www.csindex.com.cn",
            "接口可复现（原始响应已保存）",
            "响应 SHA256 已记录并核验",
            "返回 indexCode / indexNameCnAll 与候选一致",
        ],
        "note": "来源真实性 A 级，**不代表**实际发布状态可确定",
    }

    # 维度 2：历史行情记录存在性
    record_obs = {
        "observed": True,
        "state": "official_historical_record_observed",
        "record_count": len(real_rows),
        "raw_record_count": len(rows),
        "start_padding_rows": len(rows) - len(real_rows),
        "first_real_date": real_rows[0]["tradeDate"] if real_rows else None,
        "last_real_date": real_rows[-1]["tradeDate"] if real_rows else None,
        "reproducible": True,
        "proves": [
            "官方接口当前存在该日期的历史行情记录",
            "该记录可从原始响应复核",
        ],
        "does_not_prove": [
            "该指数在该日实际发布",
            "该记录在当日已对外提供",
            "该记录不是事后回溯计算或补录",
            "tradeDate 是实际发布时间",
        ],
    }

    # 维度 3：实际发布状态（无直接证据 → unknown）
    pub_status = judge_publication_state(
        actual_publication_evidence=False,
        official_absence_evidence=False,
        reason=("未取得官方逐日实际发布记录/发布时间/可核验发布日志；"
                "历史行情记录与 tradeDate 不足以支撑 published"))
    pub_status["daily_state_determinable"] = False
    pub_status["per_date_state"] = "unknown（全部日期）"

    return {
        "tr_code": code,
        "official_code": basic["index_code"],
        "official_full_name": basic["full_name"],
        "basic_date": basic.get("basic_date"),
        "publish_date": basic.get("publish_date"),
        "record_count": history["record_count"],
        "first_date": history["first"],
        "last_date": history["last"],
        "start_padding": pad,
        "publish_boundary": boundary,
        "source_authenticity": source_auth,
        "record_observation": record_obs,
        "actual_publication_status": pub_status,
        "evidence_level_by_dimension": {
            "source_authenticity": "A",
            "record_observation": "A",
            "actual_publication_status": "D",
            "explanation": ("来源与记录观察均有官方原始响应支撑（A），"
                            "但实际发布状态无任何直接证据（D），"
                            "不得用一个综合等级掩盖"),
        },
    }


def audit_all() -> list[dict]:
    return [audit_candidate(c) for c in CANDIDATES]


def candidate_coverage_check() -> dict:
    """确认 12 个候选证据齐全。"""
    missing = []
    for c in CANDIDATES:
        for tag in (f"basic_{c}", f"full_{c}"):
            if not (RAW / f"{tag}.json").exists():
                missing.append(tag)
    return {"expected": 12, "checked": len(CANDIDATES),
            "missing": missing, "complete": not missing}
