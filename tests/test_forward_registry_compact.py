"""前瞻观察 registry 存储瘦身（历史基线重复观察去重）专项测试。"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.forward_observation import store as S  # noqa: E402
from app.fund.forward_observation.parse import ParsedNav  # noqa: E402


def _hist(value, ts, oid, *, parser="0.2.0", source="src", ev="L4",
          extra=None):
    return {
        "nav_value": value, "extra": dict(extra or {}),
        "observed_at_utc": ts, "observation_id": oid,
        "source_name": source, "evidence_level": ev,
        "parser_version": parser,
    }


def _seed_bloated_registry(root: Path) -> tuple[bytes, Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    t0 = "2026-12-20T00:00:00+00:00"
    base_hist = [
        _hist(1.0, t0, "o1"),
        _hist(1.0, "2026-12-21T00:00:00+00:00", "o2"),
        _hist(1.0, "2026-12-22T00:00:00+00:00", "o3"),
        _hist(1.1, "2026-12-23T00:00:00+00:00", "o4"),
        _hist(1.1, "2026-12-24T00:00:00+00:00", "o5"),
        _hist(1.1, "2026-12-25T00:00:00+00:00", "o6", parser="0.2.1"),
    ]
    fwd_hist = [
        _hist(1.5, "2026-12-20T00:00:00+00:00", "f1"),
        _hist(1.5, "2026-12-21T00:00:00+00:00", "f2"),
        _hist(1.5, "2026-12-22T00:00:00+00:00", "f3"),
    ]
    reg = {
        "schema_version": 1,
        "observations": {
            "T1|2026-12-10|net_value": {
                "fund_code": "T1", "nav_date": "2026-12-10",
                "nav_type": "net_value",
                "first_observed_at_utc": t0,
                "source_name": "src", "evidence_level": "L4",
                "observation_class": "HISTORICAL_BASELINE",
                "forward_observation_eligible": False,
                "date_interpretation": "asia_shanghai_calendar_day",
                "parser_version": "0.2.0",
                "baseline_imported_at_utc": t0,
                "baseline_first_seen_at_utc": t0,
                "history": base_hist,
            },
            "T1|2026-12-20|net_value": {
                "fund_code": "T1", "nav_date": "2026-12-20",
                "nav_type": "net_value",
                "first_observed_at_utc": "2026-12-20T00:00:00+00:00",
                "source_name": "src", "evidence_level": "L4",
                "observation_class": "FORWARD",
                "forward_observation_eligible": True,
                "date_interpretation": "asia_shanghai_calendar_day",
                "parser_version": "0.2.0",
                "history": fwd_hist,
            },
        },
    }
    S.save_registry(root, reg)
    rp = root / "registry.json"
    resp = root / "responses" / "2026-12-25" / "T1" / "x.bin"
    resp.parent.mkdir(parents=True, exist_ok=True)
    resp.write_bytes(b"raw-response-bytes")
    return hashlib.sha256(rp.read_bytes()).hexdigest(), rp, resp


def test_record_observations_dedupes_baseline_and_keeps_forward(tmp_path):
    root = tmp_path / "fwd"
    base = [ParsedNav(nav_date="2026-12-10", nav_value=1.0,
                      nav_type="net_value")]
    r1 = S.record_observations(
        root, "T1", "net_value", "src", "L4", base,
        "2026-12-20T00:00:00+00:00", "obs1")
    assert r1["new_first"] == 1 and r1["new_baseline"] == 1
    r2 = S.record_observations(
        root, "T1", "net_value", "src", "L4", base,
        "2026-12-21T00:00:00+00:00", "obs2")
    assert r2["repeated"] == 1
    reg = S.load_registry(root)
    e = reg["observations"]["T1|2026-12-10|net_value"]
    assert len(e["history"]) == 1
    assert e["first_observed_at_utc"] == "2026-12-20T00:00:00+00:00"
    assert e["forward_observation_eligible"] is False

    changed = [ParsedNav(nav_date="2026-12-10", nav_value=1.1,
                         nav_type="net_value")]
    S.record_observations(
        root, "T1", "net_value", "src", "L4", changed,
        "2026-12-22T00:00:00+00:00", "obs3")
    S.record_observations(
        root, "T1", "net_value", "src", "L4", changed,
        "2026-12-23T00:00:00+00:00", "obs4")
    e = S.load_registry(root)["observations"]["T1|2026-12-10|net_value"]
    assert [h["nav_value"] for h in e["history"]] == [1.0, 1.1]

    fwd = [ParsedNav(nav_date="2026-12-20", nav_value=1.5,
                     nav_type="net_value")]
    S.record_observations(
        root, "T1", "net_value", "src", "L4", fwd,
        "2026-12-20T00:00:00+00:00", "f1")
    S.record_observations(
        root, "T1", "net_value", "src", "L4", fwd,
        "2026-12-21T00:00:00+00:00", "f2")
    fe = S.load_registry(root)["observations"]["T1|2026-12-20|net_value"]
    assert fe["forward_observation_eligible"] is True
    assert len(fe["history"]) == 2


def test_compact_registry_dry_run_idempotent_and_preserves(tmp_path):
    root = tmp_path / "fwd"
    before_sha, rp, resp = _seed_bloated_registry(root)
    before_bytes = rp.stat().st_size
    resp_sha = hashlib.sha256(resp.read_bytes()).hexdigest()

    dry = S.compact_registry(root, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["dropped_history_items"] == 3
    assert dry["history_items_before"] == 9
    assert dry["history_items_after"] == 6
    assert dry["registry_bytes_before"] == before_bytes
    assert dry["registry_bytes_after"] == before_bytes
    assert hashlib.sha256(rp.read_bytes()).hexdigest() == before_sha

    out = S.compact_registry(root)
    assert out["dry_run"] is False
    assert out["total_entries"] == 2
    assert out["baseline_entries"] == 1 and out["forward_entries"] == 1
    assert out["entries_changed"] == 1
    assert out["dropped_history_items"] == 3
    assert out["registry_bytes_after"] < out["registry_bytes_before"]
    reg = S.load_registry(root)
    assert set(reg["observations"]) == {
        "T1|2026-12-10|net_value", "T1|2026-12-20|net_value"}
    base = reg["observations"]["T1|2026-12-10|net_value"]
    assert [h["nav_value"] for h in base["history"]] == [1.0, 1.1, 1.1]
    assert [h["observation_id"] for h in base["history"]] == ["o1", "o4", "o6"]
    assert base["first_observed_at_utc"] == "2026-12-20T00:00:00+00:00"
    assert base["baseline_first_seen_at_utc"] == base["first_observed_at_utc"]
    fwd = reg["observations"]["T1|2026-12-20|net_value"]
    assert [h["observation_id"] for h in fwd["history"]] == ["f1", "f2", "f3"]
    assert hashlib.sha256(resp.read_bytes()).hexdigest() == resp_sha

    after_sha = hashlib.sha256(rp.read_bytes()).hexdigest()
    again = S.compact_registry(root)
    assert again["dropped_history_items"] == 0
    assert again["entries_changed"] == 0
    assert hashlib.sha256(rp.read_bytes()).hexdigest() == after_sha


def test_compact_registry_cli(tmp_path, capsys):
    root = tmp_path / "fwd"
    before_sha, rp, _ = _seed_bloated_registry(root)
    from scripts.compact_forward_registry import main as cli_main  # noqa: PLC0415

    assert cli_main(["--root", str(root), "--dry-run"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True and dry["dropped_history_items"] == 3
    assert hashlib.sha256(rp.read_bytes()).hexdigest() == before_sha
    assert cli_main(["--root", str(root)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] is False and out["dropped_history_items"] == 3
    assert out["registry_bytes_after"] < out["registry_bytes_before"]
    assert cli_main(["--root", str(root)]) == 0
    again = json.loads(capsys.readouterr().out)
    assert again["dropped_history_items"] == 0

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "registry.json").write_text("{broken", encoding="utf-8")
    assert cli_main(["--root", str(bad)]) == 1
