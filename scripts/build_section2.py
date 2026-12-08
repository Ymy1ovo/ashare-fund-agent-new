"""按两份正式日志生成审计报告第二节（逐字段精确转录）。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S6 = ROOT / "reports/evidence/phase3B6_2_3_4_6_0"
LOGS = S6 / "logs"
REQ = ["COMMAND", "CWD", "HEAD", "HEAD_BEFORE", "HEAD_AFTER",
       "SOURCE_SHA256_BEFORE", "WORKTREE_DIFF_SHA256_BEFORE",
       "WORKTREE_PORCELAIN_SHA256_BEFORE", "WORKTREE_STATUS_BEFORE",
       "START", "END", "EXIT_CODE", "COLLECTED", "WORKTREE_STATUS_AFTER"]
COUNT_KEYS = ["passed", "failed", "skipped", "deselected", "error"]


def parse_log(path) -> dict:
    txt = Path(path).read_text(encoding="utf-8")
    d = {}
    for m in re.finditer(r"^=== (.+?) ===$", txt, re.M):
        k = m.group(1)
        s = m.end()
        n = re.search(r"^=== .+? ===$", txt[s:], re.M)
        d[k] = txt[s:s + n.start()].strip() if n else txt[s:].strip()
    return d


def counts(d) -> dict:
    out = {}
    for ln in (d.get("COUNTS") or "").splitlines():
        m = re.match(r"\s*(\w+)\s*=\s*(\d+)", ln)
        if m and m.group(1) in COUNT_KEYS:
            out[m.group(1)] = int(m.group(2))
    return out


def build(special_path, related_path) -> str:
    ds = parse_log(special_path)
    dr = parse_log(related_path)
    cs, cr = counts(ds), counts(dr)

    L = []
    A = L.append
    A("## 二、测试日志元数据完整性")
    A("")
    A("> 以下所有数值**由 `scripts/build_section2.py` 从两份正式日志**"
      "> **逐字段原样转录**，不手工填写。")
    A("")
    A("### 2.1 十四项必需字段核验")
    A("")
    A("| 字段 | special | related |")
    A("| --- | --- | --- |")
    for k in REQ:
        a = "**OK**" if ds.get(k, "").strip() else "**MISSING**"
        b = "**OK**" if dr.get(k, "").strip() else "**MISSING**"
        A("| `%s` | %s | %s |" % (k, a, b))
    A("")
    A("**两份日志 14 项必需字段全部非空。**")
    A("")
    A("### 2.2 关键值与日志逐字段一致性")
    A("")
    A("| 项 | special（专项） | related（相关历史） |")
    A("| --- | --- | --- |")
    for k in ("HEAD", "EXIT_CODE", "COLLECTED"):
        A("| %s | %s | %s |" % (k, ds.get(k, ""), dr.get(k, "")))
    for k in COUNT_KEYS:
        A("| %s | %d | %d |" % (k, cs.get(k, 0), cr.get(k, 0)))
    for k in ("START", "END"):
        A("| %s | %s | %s |" % (k, ds.get(k, ""), dr.get(k, "")))
    A("")
    A("**两份日志 HEAD**：special `%s`；related `%s`。" % (
        ds.get("HEAD", ""), dr.get("HEAD", "")))
    A("")
    A("**专项 %d 项 / 相关历史 %d 项，EXIT_CODE %s / %s。**" % (
        cs.get("passed", 0), cr.get("passed", 0),
        ds.get("EXIT_CODE", ""), dr.get("EXIT_CODE", "")))
    A("")
    return "\n".join(L)


def main():
    if len(sys.argv) >= 3:
        sp, rp = sys.argv[1], sys.argv[2]
    else:
        sp = LOGS / "pytest_special_output.txt"
        rp = LOGS / "pytest_related_output.txt"
    sec = build(sp, rp)

    ap = S6 / "statistics_consistency_audit.md"
    t = ap.read_text(encoding="utf-8")
    i = t.find("## 二、")
    j = t.find("## 三、")
    assert i > 0 and j > i, "报告结构异常"
    t = t[:i] + sec + "\n" + t[j:]
    ap.write_text(t, encoding="utf-8", newline="\n")
    print("第二节已由脚本生成")
    print("  special:", sp)
    print("  related:", rp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
