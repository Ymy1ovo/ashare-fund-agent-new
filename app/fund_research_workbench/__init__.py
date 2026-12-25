"""阶段 3B-13：场外基金筛选、详情与多基金对比工作台（只读研究沙盒）。"""
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, database_path, ro_connect, ro_session,
)
from app.fund_research_workbench.service import (
    BOUNDARY, IS_FORMAL_ADVICE, PHASE, RESEARCH_ONLY, SANDBOX_NOTICE,
    apply_screening, build_comparison, build_fund_detail,
    build_screening_workspace, load_research_snapshot,
)
from app.fund_research_workbench.daily_report import (
    DAILY_REPORT_NOTE, build_daily_research_report, export_daily_report,
    load_data_summary, load_forward_summary, render_daily_report_markdown,
)
from app.fund_research_workbench.daily_report_history import (
    HISTORY_NOTE, HISTORY_PREFIX, archive_daily_report, compare_daily_reports,
    list_daily_reports, load_daily_report,
)
from app.fund_research_workbench.risk_alerts import (
    RISK_ALERT_NOTE, RiskAlertConfig, evaluate_portfolio_risk_alerts,
    export_risk_alerts, list_portfolios_ro, load_portfolio_holdings_ro,
    render_risk_alert_markdown, validate_holdings,
)
from app.fund_research_workbench.user_config import (
    USER_CONFIG_NOTE, VALID_RISK_PREFERENCES, UserConfig, list_config_history,
    load_user_config, save_user_config, validate_user_config,
)
from app.fund_research_workbench.data_gap_audit import (
    DATA_GAP_NOTE, audit_data_coverage, export_data_gap_audit,
    render_data_gap_audit_markdown,
)
from app.fund_research_workbench.decision_brief import (
    DECISION_NOTE, POSTURE_CONDITIONAL, POSTURE_INSUFFICIENT,
    POSTURE_LABELS, POSTURE_RESEARCH_READY, build_decision_brief,
    decision_to_json, render_decision_brief_markdown,
)
from app.fund_research_workbench.batch_decision import (
    BATCH_NOTE, MAX_BATCH_CODES, batch_decision_to_json,
    build_batch_decision_summary, render_batch_decision_markdown,
)
from app.fund_research_workbench.peer_group_decision import (
    PEER_GROUP_NOTE, build_peer_group_decision, list_peer_groups,
)
from app.fund_research_workbench.decision_history import (
    SNAPSHOT_NOTE, SNAPSHOT_PREFIX, archive_decision_snapshot,
    compare_decision_snapshots, list_decision_snapshots,
    load_decision_snapshot, make_snapshot_payload,
)
from app.fund_research_workbench.decision_validation import (
    DEFAULT_WINDOWS, VALIDATION_NOTE, validate_snapshot_against_nav,
    validate_snapshot_multi_window,
)
from app.fund_research_workbench.decision_stability import (
    STABILITY_NOTE, summarize_decision_stability,
)
from app.fund_research_workbench.data_completeness_priority import (
    COMPLETENESS_NOTE, build_data_completeness_priorities,
    render_completeness_priorities_markdown,
)
from app.fund_research_workbench.formal_readiness import (
    FORMAL_READINESS_NOTE, build_formal_readiness,
    render_formal_readiness_markdown,
)
from app.fund_research_workbench.backfill_prep import (
    ALLOWED_EVIDENCE_LEVELS, ALLOWED_FEE_TYPES, BACKFILL_NOTE,
    build_backfill_gap_manifest, export_backfill_manifest, plan_backfill,
    render_backfill_manifest_markdown, render_backfill_template_csv,
    validate_backfill_manifest,
)
from app.fund_research_workbench.f10_fee_backfill import (
    ANNUAL_COLUMN_MAP, F10_ANNUAL_TYPES, F10_DISCLAIMER, F10_EVIDENCE_LEVEL,
    F10_SOURCE, apply_annual_fee_columns, apply_backfill,
    collect_f10_fee_evidence, parse_f10_jjfl_page, plan_annual_fee_columns,
)
from app.fund_research_workbench.f10_tier_backfill import (
    TIER_FEE_TYPES, apply_tier_backfill, collect_f10_tier_evidence,
    list_tier_gap_codes, parse_f10_jjfl_tiers, plan_tier_backfill,
    validate_tier_manifest,
)

__all__ = [
    "BOUNDARY", "IS_FORMAL_ADVICE", "PHASE", "RESEARCH_ONLY",
    "SANDBOX_NOTICE", "WorkbenchDataError", "apply_screening",
    "build_comparison", "build_fund_detail", "build_screening_workspace",
    "database_path", "load_research_snapshot", "ro_connect", "ro_session",
    "DAILY_REPORT_NOTE", "build_daily_research_report", "export_daily_report",
    "load_data_summary", "load_forward_summary", "render_daily_report_markdown",
    "HISTORY_NOTE", "HISTORY_PREFIX", "archive_daily_report",
    "compare_daily_reports", "list_daily_reports", "load_daily_report",
    "RISK_ALERT_NOTE", "RiskAlertConfig", "evaluate_portfolio_risk_alerts",
    "export_risk_alerts", "load_portfolio_holdings_ro",
    "render_risk_alert_markdown", "validate_holdings", "list_portfolios_ro",
    "USER_CONFIG_NOTE", "VALID_RISK_PREFERENCES", "UserConfig",
    "list_config_history", "load_user_config", "save_user_config",
    "validate_user_config",
    "DATA_GAP_NOTE", "audit_data_coverage", "export_data_gap_audit",
    "render_data_gap_audit_markdown",
    "DECISION_NOTE", "POSTURE_CONDITIONAL", "POSTURE_INSUFFICIENT",
    "POSTURE_LABELS", "POSTURE_RESEARCH_READY", "build_decision_brief",
    "decision_to_json", "render_decision_brief_markdown",
    "BATCH_NOTE", "MAX_BATCH_CODES", "batch_decision_to_json",
    "build_batch_decision_summary", "render_batch_decision_markdown",
    "PEER_GROUP_NOTE", "build_peer_group_decision", "list_peer_groups",
    "SNAPSHOT_NOTE", "SNAPSHOT_PREFIX", "archive_decision_snapshot",
    "compare_decision_snapshots", "list_decision_snapshots",
    "load_decision_snapshot", "make_snapshot_payload",
    "VALIDATION_NOTE", "validate_snapshot_against_nav",
    "validate_snapshot_multi_window", "DEFAULT_WINDOWS",
    "STABILITY_NOTE", "summarize_decision_stability",
    "COMPLETENESS_NOTE", "build_data_completeness_priorities",
    "render_completeness_priorities_markdown",
    "FORMAL_READINESS_NOTE", "build_formal_readiness",
    "render_formal_readiness_markdown",
    "ALLOWED_EVIDENCE_LEVELS", "ALLOWED_FEE_TYPES", "BACKFILL_NOTE",
    "build_backfill_gap_manifest", "export_backfill_manifest",
    "plan_backfill", "render_backfill_manifest_markdown",
    "render_backfill_template_csv", "validate_backfill_manifest",
    "F10_ANNUAL_TYPES", "F10_DISCLAIMER", "F10_EVIDENCE_LEVEL", "F10_SOURCE",
    "apply_backfill", "collect_f10_fee_evidence", "parse_f10_jjfl_page",
    "ANNUAL_COLUMN_MAP", "apply_annual_fee_columns", "plan_annual_fee_columns",
    "TIER_FEE_TYPES", "apply_tier_backfill", "collect_f10_tier_evidence",
    "list_tier_gap_codes", "parse_f10_jjfl_tiers", "plan_tier_backfill",
    "validate_tier_manifest",
]