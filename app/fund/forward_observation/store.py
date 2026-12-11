"""隔离存储层（3B-9.9）。

- 根目录默认 data/forward_observation/（与正式数据库完全隔离）。
- 原始响应按日期/基金分目录归档，同一次响应绝不覆盖（observation_id 唯一）。
- registry.json 只追加、不改写 first_observed_at、不删除历史观察。
- 本模块绝不触碰 data/fund_agent.db。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import EVIDENCE_SCHEMA_VERSION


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
# nav_date >= 此日的记录才有资格进入前瞻统计；此前日期一律为历史基线，
# 即使是基线日之后才首次发现，也不得伪装成前瞻新净值。
BASELINE_START_DATE = "2026-12-11"

CLASS_HISTORICAL_BASELINE = "HISTORICAL_BASELINE"
CLASS_FORWARD = "FORWARD"


def _classify(nav_date: str, baseline_start: str = BASELINE_START_DATE) -> tuple[str, bool]:
    """返回 (observation_class, forward_observation_eligible)。"""
    if nav_date >= baseline_start:
        return CLASS_FORWARD, True
    return CLASS_HISTORICAL_BASELINE, False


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


def record_observations(root: Path, fund_code: str, nav_type: str,
                        source_name: str, evidence_level: str,
                        records: list, observed_at_utc: str,
                        observation_id_: str,
                        baseline_start: str = BASELINE_START_DATE) -> dict:
    """登记一批净值观察。返回 {new_first, repeated, new_forward, new_baseline}。

    同一 (fund, nav_date, nav_type) 首次出现才写入 first_observed_at_utc，
    后续重复只追加历史，不改写首次时间；净值变化保留逐次记录。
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
