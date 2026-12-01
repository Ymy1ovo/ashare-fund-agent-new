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

PUBLICATION_STATES = ("published", "confirmed_not_published", "unknown")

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
def judge_publication_state(*, has_official_record: bool,
                            has_absence_proof: bool,
                            gap_reason: str | None = None) -> dict:
    """判定单个日期的发布研究状态。

    **缺失记录绝不自动作成 confirmed_not_published。**
    """
    if has_official_record:
        return {"state": "published",
                "reason": "存在官方行情记录"}
    if has_absence_proof:
        return {"state": "confirmed_not_published",
                "reason": "官方明确证据证明未发布"}
    return {"state": "unknown",
            "reason": gap_reason or "官方接口无缺失语义，无法判定"}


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
        "note": ("publishDate 之前的数据是回溯计算结果，"
                 "不能作为当年实际发布的证据"),
    }


def audit_candidate(code: str) -> dict:
    """单候选完整审计（全部基于已保存的原始证据）。"""
    basic = parse_basic(f"basic_{code}")
    history = parse_history(f"full_{code}")
    pad = detect_start_padding(history["rows"])
    boundary = publish_boundary(history, basic)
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
        "evidence_level": "B",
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
