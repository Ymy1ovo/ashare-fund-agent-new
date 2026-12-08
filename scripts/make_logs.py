"""把 _raw/*.json 组装成两份正式日志。"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S6 = ROOT / "reports/evidence/phase3B6_2_3_4_6_0"
LOGS = S6 / "logs"
RAW = LOGS / "_raw"

NAMES = {"special": "pytest_special_output.txt",
         "related": "pytest_related_output.txt"}


def build(meta) -> str:
    out = meta["stdout"]
    counts = {}
    summary = ""
    for line in reversed(out.strip().splitlines()):
        if "passed" in line or "failed" in line:
            summary = line.strip()
            for n, k in re.findall(
                    r"(\d+)\s+(passed|failed|skipped|deselected|warnings?|errors?)",
                    summary):
                counts[k.rstrip("s")] = int(n)
            break
    m = re.search(r"collected (\d+) items", out)
    collected = ("collected %s items" % m.group(1) if m
                 else "collected %s items (derived)" % counts.get("passed", 0))

    L = ["=== COMMAND ===",
         "PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest "
         + " ".join(meta["args"]),
         "=== CWD ===", str(ROOT),
         "=== HEAD ===", meta["head_before"],
         "=== HEAD_BEFORE ===", meta["head_before"],
         "=== HEAD_AFTER ===", meta["head_after"],
         "=== HEAD_SHORT ===", meta["head_before"][:12],
         "=== SOURCE_SHA256_BEFORE ==="]
    for s, h in sorted(meta["source_sha256"].items()):
        L.append("  %s  %s" % (h, s))
    L += ["=== WORKTREE_DIFF_SHA256_BEFORE ===",
          "  " + meta["worktree_diff_sha256"],
          "=== WORKTREE_PORCELAIN_SHA256_BEFORE ===",
          "  " + meta["worktree_porcelain_sha256"],
          "=== WORKTREE_STATUS_BEFORE ===",
          ("  " + meta["worktree_status_before"].replace("\n", "\n  "))
          if meta["worktree_status_before"] else "  (clean)",
          "=== START ===", meta["start"],
          "=== END ===", meta["end"],
          "=== EXIT_CODE ===", str(meta["exit_code"]),
          "=== SUMMARY ===", summary,
          "=== COLLECTED ===", collected,
          "=== COUNTS ==="]
    for k in ("passed", "failed", "skipped", "deselected", "warning", "error"):
        L.append("  %-10s = %s" % (k, counts.get(k, 0)))
    L += ["=== TEST_SCOPE ===", "  " + " ".join(meta["args"]),
          "=== WORKTREE_STATUS_AFTER ===",
          ("  " + meta["worktree_status_after"].replace("\n", "\n  "))
          if meta["worktree_status_after"] else "  (clean)",
          "", "=== FULL OUTPUT ===", out]
    if meta.get("stderr"):
        L += ["=== STDERR ===", meta["stderr"]]
    return "\n".join(L)


def main():
    for tag, name in NAMES.items():
        p = RAW / ("%s.json" % tag)
        assert p.exists(), p
        meta = json.loads(p.read_text(encoding="utf-8"))
        (LOGS / name).write_text(build(meta), encoding="utf-8", newline="\n")
        print("%-32s exit=%d head=%s" % (
            name, meta["exit_code"], meta["head_before"][:12]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
