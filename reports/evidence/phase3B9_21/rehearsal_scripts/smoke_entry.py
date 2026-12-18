"""隔离冒烟入口：把数据库指向演练副本（迁移后）；用于验证页面入口。"""
import runpy, sys
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(r"D:\ymy\jj-agent")
sys.path.insert(0, str(ROOT))
DB = ROOT / "logs" / "b921_rehearsal" / "rehearsal_copy.db"
import app.config as config_module
import app.database.db as db_module
_s = SimpleNamespace(database_path=DB, data_dir=DB.parent, log_dir=DB.parent, report_dir=DB.parent)
config_module.settings = _s
db_module.settings = _s
mode = sys.argv[1] if len(sys.argv) > 1 else "direct"
if mode == "direct":
    runpy.run_path(str(ROOT / "dashboard" / "pages" / "5_组合分析.py"), run_name="__main__")
else:
    runpy.run_path(str(ROOT / "dashboard" / "app.py"), run_name="__main__")
