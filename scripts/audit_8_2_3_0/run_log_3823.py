# -*- coding: utf-8 -*-
# run_log_3823 part1
import subprocess, sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "reports" / "evidence" / "phase3B8_2_3_0"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=str(ROOT))
    return p.returncode, p.stdout + p.stderr
def main():
    logs = []
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    logs.append("run_log_3823 start " + now)
    try:
        o = subprocess.run(["git","rev-parse","HEAD"],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
        logs.append("HEAD=" + o.stdout.strip())
    except Exception as e:
        logs.append("HEAD fail")
    import hashlib
    h = hashlib.sha256()
    f = open(ROOT / "data" / "fund_agent.db","rb")
    while True:
        b = f.read(2097152)
        if not b:
            break
        h.update(b)
    f.close()
    logs.append("DB_SHA=" + h.hexdigest())
    o = subprocess.run(["git","status","--porcelain"],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
    logs.append("GIT_STATUS_BEGIN")
    logs.append(o.stdout.strip()[:2000])
    logs.append("GIT_STATUS_END")
    rc1, out1 = run([PY, "scripts/audit_8_2_3_0/gen_3823.py"])
    logs.append("GEN rc=" + str(rc1))
    logs.append(out1[:3000])
# part2
    rc2, out2 = run([PY, "scripts/audit_8_2_3_0/verify_3823.py", "--checks-only"])
    logs.append("VERIFY_CHECKS_ONLY rc=" + str(rc2))
    logs.append(out2[:6000])
    rc3, out3 = run([PY, "scripts/audit_8_2_3_0/verify_3823.py"])
    logs.append("VERIFY_FULL rc=" + str(rc3))
    logs.append(out3[:8000])
    ok = (rc1==0 and rc2==0 and rc3==0)
    logs.append("FINAL:" + ("PASS" if ok else "FAIL"))
    f = open(EV / "verification_log.txt","w",encoding="utf-8")
    f.write("\n".join(logs) + "\n")
    f.close()
    print("FINAL:" + ("PASS" if ok else "FAIL"))
    print("gen rc=" + str(rc1) + " checks rc=" + str(rc2) + " full rc=" + str(rc3))
    sys.exit(0 if ok else 1)
if __name__=="__main__":
    main()
