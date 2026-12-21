"""阶段 3B-13：场外基金筛选、详情与多基金对比工作台（只读研究沙盒）。"""
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, database_path, ro_connect, ro_session,
)
from app.fund_research_workbench.service import (
    BOUNDARY, IS_FORMAL_ADVICE, PHASE, RESEARCH_ONLY, SANDBOX_NOTICE,
    apply_screening, build_comparison, build_fund_detail,
    build_screening_workspace, load_research_snapshot,
)

__all__ = [
    "BOUNDARY", "IS_FORMAL_ADVICE", "PHASE", "RESEARCH_ONLY",
    "SANDBOX_NOTICE", "WorkbenchDataError", "apply_screening",
    "build_comparison", "build_fund_detail", "build_screening_workspace",
    "database_path", "load_research_snapshot", "ro_connect", "ro_session",
]