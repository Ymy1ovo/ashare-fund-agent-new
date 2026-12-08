"""分阶段执行：跑测试→存临时输出→生成正式日志→返回统计。

不直接写 === 日志 ===，而是把 pytest 原始 stdout 存到临时文件，
再由 make_logs.py 统一组装，避免先后运行互相覆盖证据。
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / "reports/evidence/phase3B6_2_3_4_6_0/logs/_raw"
PY = str(ROOT / ".venv/Scripts/python.exe")
GIT = r"D:\software\Git\Git\cmd\git.exe"


def git(*a):
    return subprocess.run([GIT] + list(a), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def run(args, tag):
    TMP.mkdir(parents=True, exist_ok=True)
    hb = git("rev-parse", "HEAD")
    srcs = [a for a in args if a.endswith(".py")]
    src = {s: hashlib.sha256((ROOT / s).read_bytes()).hexdigest()
           for s in srcs if (ROOT / s).is_file()}
    ws = git("status", "--porcelain")
    diff = git("diff")
    st = datetime.now().isoformat()

    p = subprocess.run([PY, "-m", "pytest"] + args, cwd=str(ROOT),
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    en = datetime.now().isoformat()
    ha = git("rev-parse", "HEAD")
    ws_a = git("status", "--porcelain")

    meta = {
        "tag": tag,
        "args": args,
        "head_before": hb,
        "head_after": ha,
        "source_sha256": src,
        "worktree_status_before": ws,
        "worktree_status_after": ws_a,
        "worktree_diff_sha256": hashlib.sha256(
            diff.encode("utf-8")).hexdigest(),
        "worktree_porcelain_sha256": hashlib.sha256(
            ws.encode("utf-8")).hexdigest(),
        "start": st,
        "end": en,
        "exit_code": p.returncode,
        "stdout": p.stdout,
        "stderr": p.stderr,
    }
    import json
    (TMP / ("%s.json" % tag)).write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("%-10s exit=%d" % (tag, p.returncode))
    return meta


REL = [
 "tests/test_3b6_2_3_4_6_0_g004.py",
 "tests/test_3b6_2_3_4_5_0_2_evidence.py",
 "tests/test_3b6_2_3_4_5_0_1_stats.py",
 "tests/test_3b6_2_3_4_5_0_050002_index.py",
 "tests/test_3b6_2_3_4_4_0_4_1_title.py",
 "tests/test_3b6_2_3_4_4_0_4_cleanup.py",
 "tests/test_3b6_2_3_4_4_0_3_ledger.py",
 "tests/test_3b6_2_3_4_4_0_2_report.py",
 "tests/test_3b6_2_3_4_4_0_1_timeline.py",
 "tests/test_3b6_2_3_4_4_0_001938.py",
 "tests/test_3b6_2_3_4_3_0_7_delivery.py",
 "tests/test_3b6_2_3_4_3_0_6_defs.py",
 "tests/test_3b6_2_3_4_3_0_5_path_semantics.py",
 "tests/test_3b6_2_3_4_3_0_4_metadata.py",
 "tests/test_3b6_2_3_4_3_0_3_manual_path.py",
 "tests/test_3b6_2_3_4_3_0_2_solvable.py",
 "tests/test_3b6_2_3_4_3_0_1_gap_semantics.py",
 "tests/test_3b6_2_3_4_3_0_coverage.py",
 "tests/test_3b6_2_3_4_2_0_2_partial_change.py",
 "tests/test_3b6_2_3_4_2_0_1_benchmark_fix.py",
 "tests/test_3b6_2_3_4_1_0_benchmark_clause.py",
 "tests/test_3b6_2_3_4_0_contract_evidence.py",
]


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "special"
    if tag == "special":
        run(["tests/test_3b6_2_3_4_6_0_g004.py", "-v"], "special")
    else:
        run(REL, "related")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
