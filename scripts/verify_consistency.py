"""独立最终一致性验证：逐项比较审计报告第二节与两份正式日志。

本程序**不依赖 pytest**，可在测试之外单独运行，
用于证明「报告与日志逐字段精确一致」，
并把验证结果归档到最终验证记录中。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S6 = ROOT / "reports/evidence/phase3B6_2_3_4_6_0"
LOGS = S6 / "logs"
GIT = r"D:\software\Git\Git\cmd\git.exe"
COUNT_KEYS = ["passed", "failed", "skipped", "deselected", "error"]


def git(*a):
    return subprocess.run([GIT] + list(a), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def parse_log(p):
    txt = Path(p).read_text(encoding="utf-8")
    d = {}
    for m in re.finditer(r"^=== (.+?) ===$", txt, re.M):
        k = m.group(1)
        s = m.end()
        n = re.search(r"^=== .+? ===$", txt[s:], re.M)
        d[k] = txt[s:s + n.start()].strip() if n else txt[s:].strip()
    return d


def log_counts(d):
    out = {}
    for ln in (d.get("COUNTS") or "").splitlines():
        m = re.match(r"\s*(\w+)\s*=\s*(\d+)", ln)
        if m and m.group(1) in COUNT_KEYS:
            out[m.group(1)] = int(m.group(2))
    return out


def section22():
    a = (S6 / "statistics_consistency_audit.md").read_text(encoding="utf-8")
    i = a.find("## 二、")
    j = a.find("## 三、")
    assert i > 0 and j > i, "报告第二节结构异常"
    sec2 = a[i:j]
    i2 = sec2.find("### 2.2")
    assert i2 > 0, "报告缺少 2.2 小节"
    return sec2[i2:]


def report_value(sec22, label, col):
    for ln in sec22.splitlines():
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if not cells:
            continue
        name = cells[0].replace("*", "").replace("`", "").strip()
        if name != label:
            continue
        idx = 1 + col
        if idx >= len(cells):
            return None
        return cells[idx].replace("*", "").replace("`", "").strip()
    return None


def main():
    ds = parse_log(LOGS / "pytest_special_output.txt")
    dr = parse_log(LOGS / "pytest_related_output.txt")
    cs, cr = log_counts(ds), log_counts(dr)
    sec = section22()

    check = []
    for col, (d, c, tag) in enumerate(
            ((ds, cs, "special"), (dr, cr, "related"))):
        for k in ("HEAD", "EXIT_CODE", "COLLECTED", "START", "END"):
            got = report_value(sec, k, col)
            ok = got == d[k]
            check.append({"field": k, "scope": tag, "report": got,
                          "log": d[k], "pass": ok})
        for k in COUNT_KEYS:
            got = report_value(sec, k, col)
            ok = got == str(c[k])
            check.append({"field": k, "scope": tag, "report": got,
                          "log": str(c[k]), "pass": ok})

    allpass = all(x["pass"] for x in check)
    rec = {
        "phase": "3B-6.2.3.4.6.0.8.3",
        "verified_at": datetime.now().isoformat(),
        "script": "scripts/verify_consistency.py",
        "script_sha256": sha(Path(__file__)),
        "verifier_note": (
            "本验证**独立于 pytest**，单独读取磁盘上的两份正式日志与审计报告，"
            "逐字段精确比较。被验证的是**最终提交前的实际文件**，"
            "其 SHA256 记录在下。"),
        "files_verified": {
            "audit_report": {
                "path": "reports/evidence/phase3B6_2_3_4_6_0/"
                        "statistics_consistency_audit.md",
                "sha256": sha(S6 / "statistics_consistency_audit.md"),
            },
            "log_special": {
                "path": "reports/evidence/phase3B6_2_3_4_6_0/logs/"
                        "pytest_special_output.txt",
                "sha256": sha(LOGS / "pytest_special_output.txt"),
            },
            "log_related": {
                "path": "reports/evidence/phase3B6_2_3_4_6_0/logs/"
                        "pytest_related_output.txt",
                "sha256": sha(LOGS / "pytest_related_output.txt"),
            },
        },
        "git_head": git("rev-parse", "HEAD"),
        "git_status": git("status", "--porcelain"),
        "checks": check,
        "total_checks": len(check),
        "passed_checks": sum(1 for x in check if x["pass"]),
        "failed_checks": sum(1 for x in check if not x["pass"]),
        "all_pass": allpass,
    }
    out = S6 / "final_consistency_verification.json"
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8", newline="\n")
    print("逐字段校验: %d/%d 通过" % (
        rec["passed_checks"], rec["total_checks"]))
    print("all_pass:", allpass)
    if not allpass:
        for x in check:
            if not x["pass"]:
                print("  FAIL", x)
    return 0 if allpass else 1


if __name__ == "__main__":
    raise SystemExit(main())
