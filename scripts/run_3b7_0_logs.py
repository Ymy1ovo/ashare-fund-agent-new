"""生成 3B-7.0 真实测试日志（专项 + 相关历史）。"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/evidence/phase3B7_0_1/logs"
PY = str(ROOT / ".venv/Scripts/python.exe")
GIT = r"D:\software\Git\Git\cmd\git.exe"

SPECIAL = ["tests/test_3b7_0_benchmark_engine.py"]

RELATED = [
    "tests/test_3b7_0_benchmark_engine.py",
    "tests/test_3b6_0_1_benchmark_audit.py",
    "tests/test_3b6_0_1_1_index_verify.py",
    "tests/test_3b6_0_2_index_layer.py",
    "tests/test_3b6_1_2_benchmark_audit.py",
    "tests/test_3b6_2_1_benchmark_taxonomy.py",
    "tests/test_3b6_2_2_fund_benchmark_mapping.py",
    "tests/test_3b6_2_3_4_1_0_benchmark_clause.py",
    "tests/test_3b6_2_3_4_1_0_1_benchmark_dedup.py",
    "tests/test_3b6_2_3_4_2_0_1_benchmark_fix.py",
    "tests/test_3b6_2_3_4_6_0_g004.py",
    "tests/test_3b6_0_1_benchmark_audit.py",
    "tests/test_3b6_2_3_4_1_0_benchmark_clause.py",
    "tests/test_3b6_2_3_4_2_0_2_partial_change.py",
    "tests/test_3b6_2_3_4_5_0_1_stats.py",
    "tests/test_3b6_2_3_4_5_0_2_evidence.py",
    "tests/test_3b6_2_3_4_3_0_coverage.py",
]


def git(*a):
    return subprocess.run([GIT] + list(a), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def run(args, name):
    hb = git("rev-parse", "HEAD")
    src = {a: hashlib.sha256((ROOT / a).read_bytes()).hexdigest()
           for a in args if a.endswith(".py") and (ROOT / a).is_file()}
    ws = git("status", "--porcelain")
    diff_sha = hashlib.sha256(git("diff").encode("utf-8")).hexdigest()
    ws_sha = hashlib.sha256(ws.encode("utf-8")).hexdigest()
    cmd = "PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest " + " ".join(args)
    st = datetime.now().isoformat()
    p = subprocess.run([PY, "-m", "pytest"] + args, cwd=str(ROOT),
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    en = datetime.now().isoformat()
    ha = git("rev-parse", "HEAD")
    ws_a = git("status", "--porcelain")

    counts = {}
    summary = ""
    for line in reversed(p.stdout.strip().splitlines()):
        if "passed" in line or "failed" in line:
            summary = line.strip()
            for n, k in re.findall(
                    r"(\d+)\s+(passed|failed|skipped|deselected|warnings?|errors?)",
                    summary):
                counts[k.rstrip("s")] = int(n)
            break
    m = re.search(r"collected (\d+) items", p.stdout)
    collected = ("collected %s items" % m.group(1) if m
                 else "collected %s items (derived)" % counts.get("passed", 0))

    L = ["=== COMMAND ===", cmd, "=== CWD ===", str(ROOT),
         "=== HEAD ===", hb, "=== HEAD_BEFORE ===", hb,
         "=== HEAD_AFTER ===", ha, "=== HEAD_SHORT ===", hb[:12],
         "=== SOURCE_SHA256_BEFORE ==="]
    for s, h in sorted(src.items()):
        L.append("  %s  %s" % (h, s))
    L += ["=== WORKTREE_DIFF_SHA256_BEFORE ===", "  " + diff_sha,
          "=== WORKTREE_PORCELAIN_SHA256_BEFORE ===", "  " + ws_sha,
          "=== WORKTREE_STATUS_BEFORE ===",
          ("  " + ws.replace("\n", "\n  ")) if ws else "  (clean)",
          "=== START ===", st, "=== END ===", en,
          "=== EXIT_CODE ===", str(p.returncode),
          "=== SUMMARY ===", summary,
          "=== COLLECTED ===", collected, "=== COUNTS ==="]
    for k in ("passed", "failed", "skipped", "deselected", "warning", "error"):
        L.append("  %-10s = %s" % (k, counts.get(k, 0)))
    L += ["=== TEST_SCOPE ===", "  " + " ".join(args),
          "=== WORKTREE_STATUS_AFTER ===",
          ("  " + ws_a.replace("\n", "\n  ")) if ws_a else "  (clean)",
          "", "=== FULL OUTPUT ===", p.stdout]
    if p.stderr:
        L += ["=== STDERR ===", p.stderr]
    (OUT / name).write_text("\n".join(L), encoding="utf-8", newline="\n")
    print("%-32s exit=%d  %s" % (name, p.returncode, summary))
    return p.returncode


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rc1 = run(SPECIAL + ["-v"], "pytest_special_output.txt")
    rc2 = run(RELATED, "pytest_related_output.txt")
    return 0 if (rc1 == 0 and rc2 == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
