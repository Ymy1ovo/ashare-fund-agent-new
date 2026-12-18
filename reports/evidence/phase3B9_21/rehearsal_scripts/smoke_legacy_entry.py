import dataclasses, runpy, sys
from pathlib import Path
ROOT = Path(r"D:\ymy\jj-agent")
sys.path.insert(0, str(ROOT))
DB = ROOT / "logs" / "b921_rehearsal" / "rehearsal_copy.db"
import app.config as config_module
import app.database.db as db_module
config_module.settings = dataclasses.replace(config_module.settings, database_path=DB)
db_module.settings = config_module.settings
RUN_APP = ROOT / "logs" / "b921_rehearsal" / "legacy_run" / "app.py"
runpy.run_path(str(RUN_APP), run_name="__main__")
