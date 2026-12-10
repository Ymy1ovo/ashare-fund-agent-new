# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.0 run log: gen, verify checks-only, verify full.
import hashlib
import re
import subprocess
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "evidence" / "phase3B8_2_2_0"
LOG = OUT / "phase3B8_2_2_0_verification_log.txt"
def run_step(label, args):
    r = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    return label, args, r.returncode, (r.stdout or "") + (r.stderr or "")
def main():
    py = sys.executable
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    steps = [
        ("gen_3822", [py, "scripts/audit_8_2_2_0/gen_3822.py"]),
        ("verify_3822_checks_only", [py, "scripts/audit_8_2_2_0/verify_3822.py", "--checks-only"]),
        ("verify_3822_full", [py, "scripts/audit_8_2_2_0/verify_3822.py"]),
    ]
    done = []
    for label, args in steps:
        done.append(run_step(label, args))
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    lines.append("phase3B8_2_2_0 verification log")
    lines.append("input_head=" + (head.stdout or "").strip())
    dbp = ROOT / "data" / "fund_agent.db"
    h = hashlib.sha256()
    with open(dbp, "rb") as f:
        while True:
            b = f.read(1048576)
            if not b:
                break
            h.update(b)
    lines.append("db_sha_readonly=" + h.hexdigest())
    svc = (ROOT / "app" / "fund" / "benchmark_engine" / "service.py").read_text(encoding="utf-8")
    gates = []
    for k in ["ready_for_backtest", "ready_for_formal_ranking", "benchmark_fully_reproducible"]:
        mm = re.search(re.escape(k) + r"[^A-Za-z_]{0,4}:\s*(True|False)", svc)
        gates.append(k + "=" + (mm.group(1) if mm else "?"))
    lines.append("gates_readonly=" + " ".join(gates))
    for label, args, rc, out in done:
        lines.append("")
        lines.append("===== " + label + " rc=" + str(rc) + " =====")
        lines.append("$ " + " ".join(args))
        lines.append(out.rstrip())
    total_ok = all(rc == 0 for _, _, rc, _ in done)
    lines.append("")
    lines.append("FINAL: " + ("PASS" if total_ok else "FAIL"))
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("FINAL: " + ("PASS" if total_ok else "FAIL"))
    for label, _, rc, _ in done:
        print(label + " rc=" + str(rc))
    print("log=" + str(LOG))
    sys.exit(0 if total_ok else 1)
if __name__ == "__main__":
    main()
