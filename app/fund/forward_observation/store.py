"""隔离存储层（3B-9.9）。

- 根目录默认 data/forward_observation/（与正式数据库完全隔离）。
- 原始响应按日期/基金分目录归档，同一次响应绝不覆盖（observation_id 唯一）。
- registry.json 保留首次观察时间与历史版本；前瞻记录保留全部重复观察历史，
  历史基线记录仅保留首次与发生数值/来源/解析版本变化的版本，避免每天重复
  写入相同历史基线观察导致 registry 持续膨胀。原始响应字节仍是完整审计证据。
- 本模块绝不触碰 data/fund_agent.db。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import EVIDENCE_SCHEMA_VERSION, PARSER_VERSION


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def evidence_root(base: Path | None = None) -> Path:
    if base is not None:
        return Path(base)
    here = Path(__file__).resolve()
    repo = here.parents[3]  # app/fund/forward_observation -> repo root
    return repo / "data" / "forward_observation"


def observation_id(fund_code: str, started_utc: str, body_sha: str) -> str:
    stamp = started_utc.replace(":", "").replace("+", "Z")
    return f"{fund_code}_{stamp}_{body_sha[:12]}"


def archive_response(root: Path, fund_code: str, day: str, obs_id: str,
                     body: bytes, meta: dict) -> tuple[Path, Path]:
    """归档原始响应字节 + 元数据。文件已存在则拒绝覆盖并报错。"""
    d = root / "responses" / day / fund_code
    d.mkdir(parents=True, exist_ok=True)
    bin_path = d / f"{obs_id}.bin"
    meta_path = d / f"{obs_id}.meta.json"
    if bin_path.exists() or meta_path.exists():
        raise FileExistsError(f"refuse to overwrite: {bin_path}")
    bin_path.write_bytes(body)
    actual = hashlib.sha256(body).hexdigest()
    if actual != meta.get("response_sha256"):
        bin_path.unlink(missing_ok=True)
        raise ValueError("sha256 mismatch: computed != recorded")
    meta = dict(meta)
    meta["evidence_schema_version"] = EVIDENCE_SCHEMA_VERSION
    meta["archived_at_utc"] = utcnow()
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return bin_path, meta_path


def _registry_path(root: Path) -> Path:
    return root / "registry.json"


def load_registry(root: Path) -> dict:
    p = _registry_path(root)
    if not p.exists():
        return {"schema_version": EVIDENCE_SCHEMA_VERSION, "observations": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def save_registry(root: Path, reg: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    _registry_path(root).write_text(
        json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


# 观察系统基线启动日：2026-12-11（首次手动运行日）。
# 只有 nav_date 严格晚于此日的记录才有资格进入前瞻统计；
# nav_date <= 基线启动日的记录一律为历史基线（含启动日当天取得的历史全量），
# 即使是基线日之后才首次发现，也不得伪装成前瞻新净值。
BASELINE_START_DATE = "2026-12-11"

CLASS_HISTORICAL_BASELINE = "HISTORICAL_BASELINE"
CLASS_FORWARD = "FORWARD"

# 日期解释口径（3B-9.9.2）：新旧解析器产生的日期含义不同，必须显式区分，
# 不得无差别混用。
DATE_INTERP_UTC = "utc_calendar_day"            # 0.1.0 旧解析器：UTC 取整
DATE_INTERP_SOURCE_STRING = "source_string_date"  # 货币 FSRQ 字符串：源站原样
DATE_INTERP_SHANGHAI = "asia_shanghai_calendar_day"  # >=0.2.0：按北京时间取整


def _classify(nav_date: str, baseline_start: str = BASELINE_START_DATE) -> tuple[str, bool]:
    """返回 (observation_class, forward_observation_eligible)。

    严格大于基线启动日才算 FORWARD；启动日当天及之前均为历史基线。
    """
    if nav_date > baseline_start:
        return CLASS_FORWARD, True
    return CLASS_HISTORICAL_BASELINE, False


def _date_interpretation(nav_type: str) -> str:
    """当前解析器版本下新记录的日期解释口径。"""
    if nav_type == "money_yield":
        return DATE_INTERP_SOURCE_STRING
    return DATE_INTERP_SHANGHAI


def migrate_registry_to_classified(root: Path,
                                   baseline_start: str = BASELINE_START_DATE,
                                   migrated_at_utc: str | None = None) -> dict:
    """将旧注册表迁移为带分类的新格式。幂等：已有 observation_class 的条目跳过。

    对每条未分类记录：原 first_observed_at_utc 原样保留并复制为
    baseline_first_seen_at_utc（历史审计信息），设置 observation_class、
    forward_observation_eligible、baseline_imported_at_utc。
    """
    reg = load_registry(root)
    obs = reg.setdefault("observations", {})
    if migrated_at_utc is None:
        migrated_at_utc = utcnow()
    migrated = 0
    skipped = 0
    for key, e in obs.items():
        if "observation_class" in e:
            skipped += 1
            continue
        cls, eligible = _classify(e["nav_date"], baseline_start)
        e["observation_class"] = cls
        e["forward_observation_eligible"] = eligible
        e["baseline_imported_at_utc"] = migrated_at_utc
        if "first_observed_at_utc" in e:
            e.setdefault("baseline_first_seen_at_utc", e["first_observed_at_utc"])
        migrated += 1
    save_registry(root, reg)
    return {"migrated": migrated, "skipped": skipped, "total": len(obs)}


# 旧解析器版本号（3B-9.9 首轮运行，UTC 取整口径；代码与行为证据见 git 历史）。
LEGACY_PARSER_VERSION = "0.1.0"


def stamp_legacy_interpretation(root: Path) -> dict:
    """给缺少日期解释标记的旧记录补标记。幂等，只填空缺字段。

    - money_yield：source_string_date（FSRQ 字符串，UTC 偏移不适用）
    - net_value：utc_calendar_day（旧解析器 UTC 取整口径）
    不触碰 first_observed_at、净值数值、历史版本、SHA；只增标，不改值。
    """
    reg = load_registry(root)
    obs = reg.get("observations", {})
    stamped = 0
    skipped = 0
    for e in obs.values():
        if "date_interpretation" in e:
            skipped += 1
            continue
        if e.get("nav_type") == "money_yield":
            e["date_interpretation"] = DATE_INTERP_SOURCE_STRING
        else:
            e["date_interpretation"] = DATE_INTERP_UTC
        e.setdefault("parser_version", LEGACY_PARSER_VERSION)
        for h in e.get("history", []):
            h.setdefault("parser_version", LEGACY_PARSER_VERSION)
        stamped += 1
    save_registry(root, reg)
    return {"stamped": stamped, "skipped": skipped, "total": len(obs)}


def reclassify_baseline_boundary(root: Path,
                                 baseline_start: str = BASELINE_START_DATE) -> dict:
    """将基线启动日当天及之前却被标为 FORWARD 的记录纠正为历史基线。

    只降级、不删除、不重键；first_observed_at 原样保留并确保
    baseline_first_seen_at_utc 存在。幂等。
    """
    reg = load_registry(root)
    obs = reg.get("observations", {})
    fixed = 0
    already = 0
    for e in obs.values():
        if e.get("observation_class") != CLASS_FORWARD:
            continue
        if e.get("nav_date", "") > baseline_start:
            already += 1  # 真正晚于启动日：保持 FORWARD
            continue
        e["observation_class"] = CLASS_HISTORICAL_BASELINE
        e["forward_observation_eligible"] = False
        e.setdefault("baseline_imported_at_utc", e.get("first_observed_at_utc"))
        e.setdefault("baseline_first_seen_at_utc", e.get("first_observed_at_utc"))
        fixed += 1
    save_registry(root, reg)
    return {"fixed": fixed, "kept_forward": already, "total": len(obs)}


def _history_signature(item: dict) -> tuple:
    """历史观察去重签名：忽略仅时间/观察 ID 不同的完全重复记录。"""
    if not isinstance(item, dict):
        return (repr(item),)
    extra = item.get("extra")
    try:
        extra_key = json.dumps(extra, sort_keys=True, ensure_ascii=False,
                               default=str)
    except (TypeError, ValueError):
        extra_key = repr(extra)
    return (
        item.get("nav_value"),
        extra_key,
        item.get("source_name"),
        item.get("evidence_level"),
        item.get("parser_version"),
    )


def _should_append_history(entry: dict, hist_item: dict) -> bool:
    hist = entry.get("history") or []
    if not hist:
        return True
    return _history_signature(hist[-1]) != _history_signature(hist_item)


def compact_registry(root: Path, *, dry_run: bool = False,
                     baseline_start: str = BASELINE_START_DATE) -> dict:
    """对历史基线重复观察做幂等存储瘦身；前瞻记录与首次观察时间不变。

    只压缩 HISTORICAL_BASELINE 条目中签名完全相同的重复 history 项；
    发生 nav_value/extra/来源/证据等级/解析版本变化的版本全部保留。
    不修改 observations 键集合、first_observed_at_utc、forward 条目历史、
    任何 responses 原始响应文件。
    """
    root = Path(root)
    reg = load_registry(root)
    obs = reg.get("observations", {})
    path = _registry_path(root)
    before_bytes = path.stat().st_size if path.exists() else 0
    total = len(obs)
    baseline_n = forward_n = entries_changed = 0
    before_items = after_items = 0
    for e in obs.values():
        if not isinstance(e, dict):
            continue
        hist = e.get("history")
        if not isinstance(hist, list):
            continue
        before_items += len(hist)
        eligible = e.get("forward_observation_eligible")
        if not isinstance(eligible, bool):
            _, eligible = _classify(str(e.get("nav_date") or ""), baseline_start)
        if eligible:
            forward_n += 1
            after_items += len(hist)
            continue
        baseline_n += 1
        kept: list = []
        last_sig = None
        for item in hist:
            sig = _history_signature(item)
            if not kept or sig != last_sig:
                kept.append(item)
                last_sig = sig
        if len(kept) != len(hist):
            e["history"] = kept
            entries_changed += 1
        after_items += len(kept)
    dropped = before_items - after_items
    if not dry_run and dropped > 0:
        save_registry(root, reg)
    after_bytes = path.stat().st_size if path.exists() else 0
    return {
        "dry_run": bool(dry_run),
        "root": str(root),
        "total_entries": total,
        "baseline_entries": baseline_n,
        "forward_entries": forward_n,
        "entries_changed": entries_changed,
        "history_items_before": before_items,
        "history_items_after": after_items,
        "dropped_history_items": dropped,
        "registry_bytes_before": before_bytes,
        "registry_bytes_after": after_bytes,
    }


def record_observations(root: Path, fund_code: str, nav_type: str,
                        source_name: str, evidence_level: str,
                        records: list, observed_at_utc: str,
                        observation_id_: str,
                        baseline_start: str = BASELINE_START_DATE) -> dict:
    """登记一批净值观察。返回 {new_first, repeated, new_forward, new_baseline}。

    同一 (fund, nav_date, nav_type) 首次出现才写入 first_observed_at_utc，
    后续重复不改写首次时间；前瞻记录保留逐次历史，历史基线仅在
    nav_value/extra/来源/证据等级/解析版本变化时追加历史，避免存储膨胀。
    新键按 nav_date 与基线启动日划分 HISTORICAL_BASELINE / FORWARD。
    """
    reg = load_registry(root)
    obs = reg.setdefault("observations", {})
    new_first = 0
    repeated = 0
    new_forward = 0
    new_baseline = 0
    for r in records:
        key = f"{fund_code}|{r.nav_date}|{nav_type}"
        entry = obs.get(key)
        hist_item = {
            "nav_value": r.nav_value,
            "extra": dict(r.extra),
            "observed_at_utc": observed_at_utc,
            "observation_id": observation_id_,
            "source_name": source_name,
            "evidence_level": evidence_level,
            "parser_version": PARSER_VERSION,
        }
        if entry is None:
            cls, eligible = _classify(r.nav_date, baseline_start)
            obs[key] = {
                "fund_code": fund_code,
                "nav_date": r.nav_date,
                "nav_type": nav_type,
                "first_observed_at_utc": observed_at_utc,
                "source_name": source_name,
                "evidence_level": evidence_level,
                "observation_class": cls,
                "forward_observation_eligible": eligible,
                "date_interpretation": _date_interpretation(nav_type),
                "parser_version": PARSER_VERSION,
                "history": [hist_item],
            }
            if cls == CLASS_FORWARD:
                new_forward += 1
            else:
                obs[key]["baseline_imported_at_utc"] = observed_at_utc
                obs[key]["baseline_first_seen_at_utc"] = observed_at_utc
                new_baseline += 1
            new_first += 1
        else:
            eligible = entry.get("forward_observation_eligible")
            if not isinstance(eligible, bool):
                _, eligible = _classify(str(entry.get("nav_date") or ""),
                                        baseline_start)
            if eligible or _should_append_history(entry, hist_item):
                entry["history"].append(hist_item)
            repeated += 1
    save_registry(root, reg)
    return {"new_first": new_first, "repeated": repeated,
            "new_forward": new_forward, "new_baseline": new_baseline}


def forward_stats(root: Path) -> dict:
    """前瞻统计：只计 forward_observation_eligible=true 且有首次时间的键。"""
    reg = load_registry(root)
    obs = reg.get("observations", {})
    fwd = [e for e in obs.values()
           if e.get("forward_observation_eligible") and e.get("first_observed_at_utc")]
    base = [e for e in obs.values() if e.get("observation_class") == CLASS_HISTORICAL_BASELINE]
    return {
        "total_keys": len(obs),
        "historical_baseline_keys": len(base),
        "forward_keys": len(fwd),
        "forward_by_fund": sorted(set(e["fund_code"] for e in fwd)),
        "forward_date_range": ([min(e["nav_date"] for e in fwd),
                                max(e["nav_date"] for e in fwd)] if fwd else [None, None]),
    }
