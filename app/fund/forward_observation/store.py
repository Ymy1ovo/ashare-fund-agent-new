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


def record_observations(root: Path, fund_code: str, nav_type: str,
                        source_name: str, evidence_level: str,
                        records: list, observed_at_utc: str,
                        observation_id_: str) -> dict:
    """登记一批净值观察。返回 {new_first: n, repeated: n}。

    同一 (fund, nav_date, nav_type) 首次出现才写入 first_observed_at_utc，
    后续重复只追加历史，不改写首次时间；净值变化保留逐次记录。
    """
    reg = load_registry(root)
    obs = reg.setdefault("observations", {})
    new_first = 0
    repeated = 0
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
            obs[key] = {
                "fund_code": fund_code,
                "nav_date": r.nav_date,
                "nav_type": nav_type,
                "first_observed_at_utc": observed_at_utc,
                "source_name": source_name,
                "evidence_level": evidence_level,
                "history": [hist_item],
            }
            new_first += 1
        else:
            entry["history"].append(hist_item)
            repeated += 1
    save_registry(root, reg)
    return {"new_first": new_first, "repeated": repeated}
