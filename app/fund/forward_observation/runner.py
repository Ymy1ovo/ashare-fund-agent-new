"""手动触发入口（3B-9.9）。

- 一次执行只处理指定的 5 只样本基金，每只默认只请求一次。
- 单只失败不影响其他基金；无自动重试、无后台调度。
- dry_run=True 时只抓取+解析，不写任何证据文件。
- python -m app.fund.forward_observation.runner [--dry-run] [--fund CODE]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import PROTOTYPE_VERSION
from .fetch import build_request, fetch_once
from .parse import parse_money_lsjz, parse_pingzhong
from .sources import SAMPLE_FUNDS, SOURCE_STATUS_BLOCKED, SOURCE_STATUS_UNSUPPORTED
from .store import archive_response, evidence_root, record_observations, utcnow


def _parse(nav_type: str, body: bytes):
    if nav_type == "money_yield":
        return parse_money_lsjz(body)
    return parse_pingzhong(body)


def run_once(fund: dict, root: Path, dry_run: bool = False,
             transport=None, timeout: int = 30) -> dict:
    """处理单只基金。返回含状态分类的结果字典。"""
    code = fund["fund_code"]
    nav_type = fund["nav_type"]
    src = fund["source"]
    out: dict = {
        "fund_code": code,
        "fund_name": fund["fund_name"],
        "category": fund["category"],
        "nav_type": nav_type,
        "source_name": src.name,
        "source_kind": src.kind,
        "evidence_level": src.evidence_level,
        "status": "",
        "detail": "",
        "observation_id": "",
        "first_observed_at_utc": "",
        "response_sha256": "",
        "n_records": 0,
    }
    if src.blocked_reason:
        out["status"] = SOURCE_STATUS_BLOCKED
        out["detail"] = src.blocked_reason
        return out
    res = fetch_once(code, nav_type, src.name, transport=transport, timeout=timeout)
    out["response_sha256"] = res.response_sha256
    if res.request_status != "ok" or res.http_status != 200:
        out["status"] = "REQUEST_FAILED"
        out["detail"] = f"{res.request_status}: {res.error_message} (http={res.http_status})"
        return out
    if not res.response_bytes:
        out["status"] = "SUCCESS_NO_NAV"
        out["detail"] = "empty response body"
        return out
    parsed = _parse(nav_type, res.response_bytes)
    if parsed.status == "PARSE_FAILED":
        out["status"] = "PARSE_FAILED"
        out["detail"] = parsed.detail
        return out
    if parsed.status == "DATA_INVALID":
        out["status"] = "DATA_INVALID"
        out["detail"] = parsed.detail
        return out
    if parsed.status == "SUCCESS_NO_NAV" or not parsed.records:
        out["status"] = "SUCCESS_NO_NAV"
        out["detail"] = parsed.detail or "no nav records"
        return out
    # SUCCESS_WITH_NAV
    out["status"] = "SUCCESS_WITH_NAV"
    out["detail"] = parsed.detail
    out["n_records"] = len(parsed.records)
    today = date.today().isoformat()
    obs_id = (
        f"{code}_{res.request_started_at_utc}".replace(":", "").replace("+", "Z")
        + f"_{res.response_sha256[:12]}"
    )
    out["observation_id"] = obs_id
    if dry_run:
        out["detail"] += " [dry-run: nothing written]"
        return out
    meta = {
        "observation_id": obs_id,
        "fund_code": code,
        "source_name": src.name,
        "source_kind": src.kind,
        "evidence_level": src.evidence_level,
        "request_url": res.request_url,
        "request_method": res.request_method,
        "request_started_at_utc": res.request_started_at_utc,
        "request_finished_at_utc": res.request_finished_at_utc,
        "request_status": res.request_status,
        "http_status": res.http_status,
        "response_content_type": res.response_content_type,
        "response_sha256": res.response_sha256,
        "prototype_version": PROTOTYPE_VERSION,
        "parse_status": parsed.status,
        "parse_detail": parsed.detail,
    }
    import hashlib as _hl
    try:
        archive_response(root, code, today, obs_id, res.response_bytes, meta)
    except FileExistsError:
        # 同一秒内重跑导致 observation_id 相同：校验已归档字节一致则复用，
        # 不一致则视为异常（sha 已嵌入 id，正常情况下不可能发生）。
        day_dir = root / "responses" / today / code
        existing = (day_dir / f"{obs_id}.bin").read_bytes()
        if _hl.sha256(existing).hexdigest() != res.response_sha256:
            out["status"] = "DATA_INVALID"
            out["detail"] = "observation_id collision with different bytes"
            return out
        out["detail"] += " [idempotent re-archive]"
    stat = record_observations(
        root, code, nav_type, src.name, src.evidence_level,
        parsed.records, res.request_finished_at_utc, obs_id)
    out["first_observed_summary"] = stat
    return out


def run_all(root: Path | None = None, dry_run: bool = False,
            only: str | None = None, transport=None,
            timeout: int = 30) -> dict:
    """手动执行一批（默认 5 只）。每只独立 try/except。"""
    root = evidence_root(root)
    results = []
    for fund in SAMPLE_FUNDS:
        if only and fund["fund_code"] != only:
            continue
        try:
            results.append(run_once(fund, root, dry_run=dry_run,
                                    transport=transport, timeout=timeout))
        except Exception as e:  # noqa: BLE001 - 单只失败不得丢失其他结果
            results.append({
                "fund_code": fund["fund_code"], "fund_name": fund["fund_name"],
                "category": fund["category"], "nav_type": fund["nav_type"],
                "source_name": fund["source"].name,
                "source_kind": fund["source"].kind,
                "evidence_level": fund["source"].evidence_level,
                "status": "REQUEST_FAILED",
                "detail": f"runner exception: {type(e).__name__}: {e}"[:300],
            })
    return {
        "prototype_version": PROTOTYPE_VERSION,
        "dry_run": dry_run,
        "ran_at_utc": utcnow(),
        "results": results,
    }


def status_summary(root: Path | None = None) -> dict:
    """只读状态汇总：注册表盘点，不触发任何网络请求。"""
    from .store import load_registry
    root = evidence_root(root)
    reg = load_registry(root)
    obs = reg.get("observations", {})
    by_fund: dict = {}
    for key, e in obs.items():
        by_fund.setdefault(e["fund_code"], {"keys": 0, "history": 0})
        by_fund[e["fund_code"]]["keys"] += 1
        by_fund[e["fund_code"]]["history"] += len(e.get("history", []))
    return {
        "prototype_version": PROTOTYPE_VERSION,
        "registry_keys": len(obs),
        "by_fund": by_fund,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="3B-9.9 forward observation prototype (manual only)")
    ap.add_argument("--dry-run", action="store_true", help="fetch+parse only, write nothing")
    ap.add_argument("--fund", default=None, help="run single fund code only")
    ap.add_argument("--status", action="store_true", help="read-only registry summary")
    ap.add_argument("--out", default=None, help="evidence root override (tests)")
    args = ap.parse_args(argv)
    root = Path(args.out) if args.out else None
    if args.status:
        print(json.dumps(status_summary(root), ensure_ascii=False, indent=2))
        return 0
    rep = run_all(root, dry_run=args.dry_run, only=args.fund)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
