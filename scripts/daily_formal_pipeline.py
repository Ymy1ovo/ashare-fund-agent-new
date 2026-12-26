"""每日收盘数据与判断快照流水线（Windows 定时任务入口，可手动运行）。

步骤（交易日执行，非交易日跳过并退出 0）：
1. 正式库增量刷新：备份 + 对研究池份额调用 UserFundIngestor（默认非终止份额，
   --include-terminated 可包含全部 149 份额），保留历史值；
2. 前瞻观察采集：5 只样本基金（若该逻辑日 21:00 后已采集则跳过）；
3. 历史判断快照归档：默认 001938 / 000509 + active_equity|中证800（只追加不覆盖）；
4. 正式决策就绪度复检（只读）；
5. 写日志与 summary JSON；默认仅对 data/forward_observation、reports/decision_snapshots、
   reports/daily_pipeline 自动提交并尽力推送（--no-git 可关闭）。

定时任务建议传 `--previous-day`：09:00 运行时逻辑日为前一天；若前一天是交易日则
处理其收盘数据（净值、前瞻、快照、就绪度），前一日为非交易日则自动跳过并退出 0。
不修改 app/gates.py，不伪造数据、不填 0；失败按代码记录并在 summary 中显式统计。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.forward_observation.runner import run_all as run_forward_all  # noqa: E402
from app.fund.forward_observation.sources import SAMPLE_FUNDS  # noqa: E402
from app.fund.ingest_user_funds._impl import (  # noqa: E402
    UserFundIngestor, backup_database,
)
from app.fund_research_workbench.decision_brief import build_decision_brief  # noqa: E402
from app.fund_research_workbench.decision_history import archive_decision_snapshot  # noqa: E402
from app.fund_research_workbench.formal_readiness import build_formal_readiness  # noqa: E402
from app.fund_research_workbench.peer_group_decision import build_peer_group_decision  # noqa: E402

LOG_PATH = ROOT / "logs" / "daily_pipeline.log"
SUMMARY_DIR = ROOT / "reports" / "daily_pipeline"
KEEP_DAILY_BACKUPS = 3
DEFAULT_SNAPSHOT_CODES = ("001938", "000509")
DEFAULT_SNAPSHOT_PEERS = ("active_equity|中证800",)


def resolve_pipeline_day(date_arg: str | None, previous_day: bool,
                         today: date | None = None) -> str:
    """解析流水线逻辑日：显式 --date 优先；--previous-day 取 today-1；默认 today。"""
    if date_arg:
        return date.fromisoformat(str(date_arg)).isoformat()
    base = today or date.today()
    if previous_day:
        base = base - timedelta(days=1)
    return base.isoformat()


def _log(msg: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='seconds')}] {msg}"
    try:
        print(line, flush=True)
    except Exception:  # noqa: BLE001 - 无控制台/编码异常不阻断流水线
        pass
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _trading_day_status(db_path: Path, day: str) -> tuple[bool, str]:
    import sqlite3
    c = sqlite3.connect("file:" + Path(db_path).as_posix() + "?mode=ro", uri=True)
    try:
        cnt = c.execute(
            "SELECT COUNT(*) FROM trade_calendar WHERE trade_date=?", (day,)
        ).fetchone()[0]
        if int(cnt) > 0:
            return True, "trade_calendar"
        rng = c.execute(
            "SELECT MIN(trade_date), MAX(trade_date) FROM trade_calendar"
        ).fetchone()
        if rng and rng[1] and day > str(rng[1]):
            return date.fromisoformat(day).weekday() < 5, "weekday_fallback"
        return False, "trade_calendar_not_trading"
    finally:
        c.close()


def _share_codes(db_path: Path, include_terminated: bool,
                 only_codes: list[str] | None, limit: int = 0) -> list[str]:
    import sqlite3
    c = sqlite3.connect("file:" + Path(db_path).as_posix() + "?mode=ro", uri=True)
    try:
        rows = c.execute(
            """SELECT sc.share_class_code, COALESCE(m.lifecycle_status,'unknown')
               FROM fund_share_classes sc
               JOIN fund_master m ON m.fund_id=sc.fund_id
               ORDER BY sc.share_class_code""").fetchall()
    finally:
        c.close()
    codes = [str(r[0]) for r in rows
             if include_terminated or str(r[1]) != "terminated"]
    if only_codes:
        wanted = set(only_codes)
        codes = [c for c in codes if c in wanted]
    if limit and limit > 0:
        codes = codes[:limit]
    return codes


def _prune_daily_backups(db_path: Path) -> list[str]:
    backups = sorted(
        (Path(db_path).parent / "backups").glob(
            "fund_agent_before_daily_pipeline_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True)
    removed: list[str] = []
    for old in backups[KEEP_DAILY_BACKUPS:]:
        try:
            old.unlink()
            removed.append(old.name)
        except OSError:
            pass
    return removed


def _refresh_formal_nav(db_path: Path, codes: list[str]) -> dict[str, Any]:
    ing = UserFundIngestor(db_path, skip_fingerprint=True)
    results: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    inserted_total = 0
    for i, code in enumerate(codes, 1):
        try:
            res = ing.ingest_one(code)
            d = res.as_dict()
        except Exception as exc:  # noqa: BLE001
            d = {"code": code, "status": "failed",
                 "reason": f"{type(exc).__name__}: {exc}", "refresh": {}}
        status_counts[d["status"]] = status_counts.get(d["status"], 0) + 1
        refresh = d.get("refresh") or {}
        inserted = int(refresh.get("inserted") or 0)
        updated = int(refresh.get("updated") or 0)
        inserted_total += inserted + updated
        results.append({
            "code": code,
            "status": d["status"],
            "reason": str(d.get("reason") or "")[:200],
            "inserted": inserted,
            "updated": updated,
            "unchanged": int(refresh.get("unchanged") or 0),
            "rejected": int(refresh.get("rejected") or 0),
            "date_max": d.get("date_max"),
        })
        if i % 10 == 0 or i == len(codes):
            _log(f"refresh progress {i}/{len(codes)} status={status_counts}")
    return {
        "requested": len(codes),
        "status_counts": status_counts,
        "rows_inserted_or_updated": inserted_total,
        "results": results,
    }


def _forward_done_for_evening(day: str) -> bool:
    root = ROOT / "data" / "forward_observation"
    cutoff = f"{day}T13:00:00+00:00"
    for fund in SAMPLE_FUNDS:
        code = fund["fund_code"]
        d = root / "responses" / day / code
        ok = False
        for p in sorted(d.glob("*.meta.json")) if d.is_dir() else []:
            try:
                m = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if str(m.get("request_started_at_utc") or "") >= cutoff:
                ok = True
                break
        if not ok:
            return False
    return True


def _run_forward(day: str, skip: bool) -> dict[str, Any]:
    if skip:
        return {"skipped": True, "reason": "flag --skip-forward"}
    if _forward_done_for_evening(day):
        return {"skipped": True, "reason": "already collected after 21:00 CST"}
    try:
        rep = run_forward_all(ROOT / "data" / "forward_observation")
        results = rep.get("results") or []
        counts: dict[str, int] = {}
        new_forward = 0
        for r in results:
            st = str(r.get("status") or "unknown")
            counts[st] = counts.get(st, 0) + 1
            new_forward += int(
                (r.get("first_observed_summary") or {}).get("new_forward") or 0)
        return {"skipped": False, "status_counts": counts,
                "new_forward": new_forward, "results": results}
    except Exception as exc:  # noqa: BLE001
        _log(f"forward observation error: {type(exc).__name__}: {exc}")
        return {"skipped": False, "error": f"{type(exc).__name__}: {exc}"}


def _archive_snapshots(db_path: Path, snap_dir: Path, day: str,
                       codes: list[str], peers: list[str]) -> dict[str, Any]:
    out: list[dict[str, Any]] = []
    for code in codes:
        try:
            doc = build_decision_brief(code, db_path)
            if doc.get("status") != "found":
                out.append({"type": "single", "key": code, "status": "error",
                            "reason": f"decision status={doc.get('status')}"})
                continue
            try:
                saved = archive_decision_snapshot(doc, snap_dir, "single", day)
                out.append({"type": "single", "key": code, "status": "archived",
                            "snapshot_id": saved["snapshot_id"]})
            except FileExistsError:
                out.append({"type": "single", "key": code,
                            "status": "skipped_exists"})
        except Exception as exc:  # noqa: BLE001
            out.append({"type": "single", "key": code, "status": "error",
                        "reason": f"{type(exc).__name__}: {exc}"})
    for pk in peers:
        try:
            doc = build_peer_group_decision(db_path, pk)
            if doc.get("status") != "ok":
                out.append({"type": "peer_group", "key": pk, "status": "error",
                            "reason": f"decision status={doc.get('status')}"})
                continue
            try:
                saved = archive_decision_snapshot(doc, snap_dir, "peer_group", day)
                out.append({"type": "peer_group", "key": pk, "status": "archived",
                            "snapshot_id": saved["snapshot_id"]})
            except FileExistsError:
                out.append({"type": "peer_group", "key": pk,
                            "status": "skipped_exists"})
        except Exception as exc:  # noqa: BLE001
            out.append({"type": "peer_group", "key": pk, "status": "error",
                        "reason": f"{type(exc).__name__}: {exc}"})
    return {"results": out,
            "archived": sum(1 for x in out if x["status"] == "archived"),
            "skipped": sum(1 for x in out if x["status"] == "skipped_exists"),
            "errors": sum(1 for x in out if x["status"] == "error")}


def _git_autocommit_push(day: str) -> dict[str, Any]:
    paths = ["data/forward_observation", "reports/decision_snapshots",
             "reports/daily_pipeline"]
    existing = [p for p in paths if (ROOT / p).exists()]
    if not existing:
        return {"committed": False, "reason": "no data paths"}
    r = subprocess.run(["git", "add", "-A", "--", *existing], cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    if r.returncode != 0:
        return {"committed": False, "error": (r.stderr or r.stdout)[-300:]}
    q = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=str(ROOT))
    if q.returncode == 0:
        return {"committed": False, "reason": "no changes"}
    c = subprocess.run(
        ["git", "commit", "-m", f"chore(daily_pipeline): {day} daily refresh and snapshots",
         "--", *existing],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    if c.returncode != 0:
        return {"committed": False, "error": (c.stderr or c.stdout)[-300:]}
    pushes: dict[str, Any] = {}
    for remote, extra in (
        ("origin", []),
        ("github", ["-c", "http.postBuffer=524288000",
                    "-c", "http.sslBackend=openssl",
                    "-c", "http.proxy=http://127.0.0.1:7897"]),
    ):
        try:
            p = subprocess.run(
                ["git", *extra, "push", remote, "main"], cwd=str(ROOT),
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=300)
            pushes[remote] = {"ok": p.returncode == 0,
                              "detail": (p.stdout or p.stderr)[-200:]}
        except Exception as exc:  # noqa: BLE001
            pushes[remote] = {"ok": False,
                              "detail": f"{type(exc).__name__}: {exc}"}
    return {"committed": True, "pushes": pushes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="每日收盘数据与判断快照流水线")
    day_group = ap.add_mutually_exclusive_group()
    day_group.add_argument("--date", default=None,
                           help="显式逻辑日 YYYY-MM-DD（默认今天）")
    day_group.add_argument("--previous-day", action="store_true",
                           help="逻辑日取今天-1（09:00 定时任务跑前一天收盘数据）")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--snapshot-dir", default=str(ROOT / "reports" / "decision_snapshots"))
    ap.add_argument("--include-terminated", action="store_true")
    ap.add_argument("--only-codes", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-refresh", action="store_true")
    ap.add_argument("--skip-forward", action="store_true")
    ap.add_argument("--skip-snapshots", action="store_true")
    ap.add_argument("--skip-readiness", action="store_true")
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--snapshot-code", action="append", default=None)
    ap.add_argument("--snapshot-peer", action="append", default=None)
    args = ap.parse_args(argv)
    day = resolve_pipeline_day(args.date, args.previous_day)
    db_path = Path(args.db)
    snap_dir = Path(args.snapshot_dir)
    only_codes = ([c.strip() for c in args.only_codes.split(",") if c.strip()]
                  if args.only_codes else None)
    summary: dict[str, Any] = {
        "pipeline": "daily_formal_pipeline",
        "date": day,
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "running",
        "db": str(db_path),
    }
    _log(f"pipeline start date={day} db={db_path}")
    try:
        if not db_path.is_file():
            summary["status"] = "failed"
            summary["error"] = "database file missing"
            summary["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            _write_summary(summary)
            _log(summary["error"])
            return 1
        trading, basis = _trading_day_status(db_path, day)
        summary["trading_day"] = trading
        summary["trading_day_basis"] = basis
        if not trading:
            summary["status"] = "skipped_non_trading_day"
            summary["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            _write_summary(summary)
            _log(f"skip non-trading day ({basis})")
            return 0
        sha_before = _file_sha(db_path)
        summary["db_sha256_before"] = sha_before

        backup_path = None
        if not args.skip_refresh and not args.no_backup:
            backup_path = backup_database(db_path, tag="daily_pipeline")
            removed = _prune_daily_backups(db_path)
            summary["backup_path"] = str(backup_path)
            summary["backups_pruned"] = removed
            _log(f"backup -> {backup_path.name} pruned={removed}")

        refresh_summary: dict[str, Any] = {"skipped": True}
        if not args.skip_refresh:
            codes = _share_codes(db_path, args.include_terminated, only_codes,
                                 args.limit)
            summary["refresh_codes"] = len(codes)
            refresh_summary = _refresh_formal_nav(db_path, codes)
            _log(f"refresh done requested={refresh_summary['requested']} "
                 f"status={refresh_summary['status_counts']} "
                 f"rows_written={refresh_summary['rows_inserted_or_updated']}")
        else:
            refresh_summary["reason"] = "flag --skip-refresh"
        summary["refresh"] = refresh_summary

        import sqlite3
        c = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True)
        try:
            max_nav, nav_rows = c.execute(
                "SELECT MAX(nav_date), COUNT(*) FROM fund_nav_daily").fetchone()
        finally:
            c.close()
        summary["db_after"] = {
            "sha256": _file_sha(db_path),
            "latest_nav_date": max_nav,
            "nav_rows": nav_rows,
        }
        _log(f"db after: latest_nav={max_nav} rows={nav_rows}")

        summary["forward"] = _run_forward(day, args.skip_forward)
        _log(f"forward: { {k: v for k, v in summary['forward'].items() if k != 'results'} }")

        if args.skip_snapshots:
            summary["snapshots"] = {"skipped": True, "reason": "flag --skip-snapshots"}
        else:
            codes = args.snapshot_code or list(DEFAULT_SNAPSHOT_CODES)
            peers = args.snapshot_peer or list(DEFAULT_SNAPSHOT_PEERS)
            summary["snapshots"] = _archive_snapshots(
                db_path, snap_dir, day, codes, peers)
            _log(f"snapshots: archived={summary['snapshots']['archived']} "
                 f"skipped={summary['snapshots']['skipped']} "
                 f"errors={summary['snapshots']['errors']}")

        if not args.skip_readiness:
            try:
                rd = build_formal_readiness(db_path, snap_dir, as_of_date=day)
                summary["readiness"] = {
                    "status": rd.get("status"),
                    "ready_for_formal_investment": rd.get("ready_for_formal_investment"),
                    "blocking_reason_count": rd.get("blocking_reason_count"),
                    "blocking_keys": [
                        str(c.get("key")) for c in rd.get("checks") or []
                        if not c.get("passed")],
                    "summary": rd.get("summary"),
                }
                _log(f"readiness: {summary['readiness']['status']} "
                     f"blocking={summary['readiness']['blocking_reason_count']}")
            except Exception as exc:  # noqa: BLE001
                summary["readiness"] = {
                    "error": f"{type(exc).__name__}: {exc}"}
                _log(f"readiness error: {summary['readiness']['error']}")

        summary["status"] = "ok"
        summary["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        _write_summary(summary)
        if not args.no_git:
            try:
                git_res = _git_autocommit_push(day)
                summary["git"] = git_res
                _log(f"git: committed={git_res.get('committed')} "
                     f"pushes={git_res.get('pushes')}")
            except Exception as exc:  # noqa: BLE001
                summary["git"] = {"error": f"{type(exc).__name__}: {exc}"}
                _log(f"git error: {summary['git']['error']}")
            _write_summary(summary)
        return 0
    except Exception as exc:  # noqa: BLE001
        summary["status"] = "failed"
        summary["error"] = f"{type(exc).__name__}: {exc}"
        summary["traceback"] = traceback.format_exc()[-2000:]
        summary["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        _write_summary(summary)
        _log(f"pipeline failed: {summary['error']}")
        return 1


def _write_summary(summary: dict[str, Any]) -> None:
    try:
        SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
        text = json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n"
        (SUMMARY_DIR / f"daily_pipeline_{summary['date']}.json").write_text(
            text, encoding="utf-8", newline="\n")
        (SUMMARY_DIR / "latest.json").write_text(
            text, encoding="utf-8", newline="\n")
    except OSError:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
