"""阶段 3B-24：场外基金研究只读 API（FastAPI，研究沙盒，不写数据库）。

端点全部只读（SQLite URI ?mode=ro）或纯内存计算；返回显式携带
research_only=True / is_formal_advice=False 与三门禁状态；不提供交易/下单接口。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from app import gates as gate_module
from app.database import db as db_module
from app.fund_backtest.adapter import list_funds_for_backtest
from app.fund_backtest.models import FundBacktestError, FundRuleError
from app.fund.research.practical_report import (
    build_practical_report, report_to_markdown,
)
from app.fund_research_workbench.daily_report import (
    build_daily_research_report, render_daily_report_markdown,
)
from app.fund_research_workbench.daily_report_history import (
    HISTORY_PREFIX, compare_daily_reports, list_daily_reports,
    load_daily_report,
)
from app.fund_research_workbench.decision_brief import (
    build_decision_brief, render_decision_brief_markdown,
)
from app.fund_research_workbench.batch_decision import (
    build_batch_decision_summary, render_batch_decision_markdown,
)
from app.fund_research_workbench.peer_group_decision import (
    build_peer_group_decision, list_peer_groups,
)
from app.fund_research_workbench.decision_history import (
    compare_decision_snapshots, list_decision_snapshots,
    load_decision_snapshot, snapshot_file_exists, validate_snapshot_id,
)
from app.fund_research_workbench.decision_validation import (
    validate_snapshot_against_nav, validate_snapshot_multi_window,
)
from app.fund_research_workbench.decision_stability import (
    summarize_decision_stability,
)
from app.fund_research_workbench.data_completeness_priority import (
    build_data_completeness_priorities,
)
from app.fund_research_workbench.formal_readiness import (
    build_formal_readiness,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError, ro_session
from app.fund_research_workbench.data_gap_audit import audit_data_coverage
from app.fund_research_workbench.risk_alerts import (
    RiskAlertConfig, evaluate_portfolio_risk_alerts,
)
from app.fund_research_workbench.service import build_comparison, build_fund_detail

router = APIRouter(prefix="/api/fund-research", tags=["fund-research"])

_CODE_RE = re.compile(r"^[0-9]{6}$")

RESEARCH_NOTICE = (
    "研究沙盒只读接口：仅用于历史数据与前瞻观察研究，不构成任何正式投资建议；"
    "三项业务门禁当前关闭，不提供交易或申赎指令。"
)

API_ENDPOINTS = (
    ("GET", "/api/fund-research/gates", "三项业务门禁状态与研究沙盒标识"),
    ("GET", "/api/fund-research/funds", "只读基金列表与元数据"),
    ("GET", "/api/fund-research/funds/{code}", "单基金详情（可选 share_code）"),
    ("GET", "/api/fund-research/funds/{code}/report", "单基金实用报告摘要（可选 Markdown）"),
    ("GET", "/api/fund-research/funds/{code}/decision", "单基金研究判断卡（可选 Markdown，不依赖持仓）"),
    ("POST", "/api/fund-research/decisions/batch", "同类组多基金批量研究判断摘要（不排名，不依赖持仓）"),
    ("GET", "/api/fund-research/peer-groups", "只读同类组发现列表（不排名）"),
    ("POST", "/api/fund-research/peer-groups/decision", "按 peer_key 自动生成整组研究判断摘要（不排名，不依赖持仓）"),
    ("POST", "/api/fund-research/compare", "同类组多基金描述性对比（不排名）"),
    ("GET", "/api/fund-research/data-gap-audit", "数据覆盖只读审计与缺口清单"),
    ("GET", "/api/fund-research/data-completeness-priorities", "数据完整性与验证样本优先级只读审计"),
    ("GET", "/api/fund-research/formal-readiness", "正式决策就绪度只读审计（不打开门禁）"),
    ("GET", "/api/fund-research/daily-report", "每日研究日报（可选前瞻观察/研究判断/同类组整组判断）"),
    ("GET", "/api/fund-research/daily-report/history", "每日研究日报历史列表（只读目录）"),
    ("GET", "/api/fund-research/daily-report/history/compare", "两份历史研究日报摘要对比"),
    ("GET", "/api/fund-research/daily-report/history/{report_date}", "指定日期历史研究日报（可选 Markdown）"),
    ("GET", "/api/fund-research/decision-snapshots", "研究判断历史快照列表（只读目录）"),
    ("GET", "/api/fund-research/decision-snapshots/compare", "两份历史研究判断快照稳定性/变化对比"),
    ("GET", "/api/fund-research/decision-snapshots/stability", "历史研究判断快照稳定性汇总（按类型/key 分组，只读）"),
    ("GET", "/api/fund-research/decision-snapshots/{snapshot_id}", "指定历史研究判断快照（可选后续净值验证）"),
    ("POST", "/api/fund-research/risk-alerts/evaluate", "纯内存持仓偏离与风险预警评估"),
    ("GET", "/api/fund-research/endpoints", "只读 API 端点发现列表"),
    ("GET", "/api/fund-research/health", "只读数据库健康检查（?mode=ro）"),
)


def _flags() -> dict[str, Any]:
    return {
        "research_only": True,
        "is_formal_advice": False,
        "notice": RESEARCH_NOTICE,
        "gates": gate_module.report_gate_dict(),
    }


def _db_path() -> Path:
    return Path(db_module.settings.database_path)


def _forward_root() -> Path:
    return _db_path().parent / "forward_observation"


def _daily_history_dir() -> Path:
    report_dir = getattr(db_module.settings, "report_dir", None)
    if report_dir is None:
        report_dir = _db_path().parent.parent / "reports"
    return Path(report_dir) / "daily_research"


def _decision_history_dir() -> Path:
    report_dir = getattr(db_module.settings, "report_dir", None)
    if report_dir is None:
        report_dir = _db_path().parent.parent / "reports"
    return Path(report_dir) / "decision_snapshots"


def _validate_date_param(value: str, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise HTTPException(status_code=400, detail=f"{label} 非法: {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label} 非法: {value!r}") from exc
    return value


def _history_entry_payload(entry: dict[str, Any]) -> dict[str, Any]:
    out = dict(entry)
    for key in ("json_path", "markdown_path"):
        value = out.get(key)
        if isinstance(value, Path):
            out[key] = value.name
    return out


def _check_history_dir(history_dir: Path) -> None:
    if history_dir.exists() and not history_dir.is_dir():
        raise HTTPException(
            status_code=503, detail=f"历史日报路径不是目录: {history_dir.name}")


def _validate_snapshot_id_param(value: str, label: str = "snapshot_id") -> str:
    try:
        return validate_snapshot_id(value)
    except WorkbenchDataError as exc:
        raise HTTPException(
            status_code=400, detail=f"{label} 非法: {value!r}") from exc


class RiskAlertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holdings: list[dict[str, Any]]
    metrics_by_fund: dict[str, Any] | None = None
    target_weights: dict[str, Any] | None = None
    config: dict[str, Any] | None = None
    as_of_date: str | None = None


class FundCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codes: list[str]
    start_date: str | None = None
    end_date: str | None = None


class DecisionBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codes: list[str]
    include_markdown: bool = False


class PeerGroupDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    peer_key: str
    include_markdown: bool = False


@router.get("/gates")
def get_fund_research_gates() -> dict[str, Any]:
    return _flags()


@router.get("/endpoints")
def get_fund_research_endpoints() -> dict[str, Any]:
    endpoints = [
        {"method": method, "path": path, "description": desc,
         "read_only": True, "writes_database": False}
        for method, path, desc in API_ENDPOINTS
    ]
    return {
        **_flags(),
        "api_prefix": "/api/fund-research",
        "count": len(endpoints),
        "endpoints": endpoints,
    }


@router.get("/health")
def get_fund_research_health() -> dict[str, Any]:
    db_path = _db_path()
    try:
        with ro_session(db_path) as conn:
            row = conn.execute("SELECT 1").fetchone()
    except (WorkbenchDataError, sqlite3.Error) as exc:
        raise HTTPException(
            status_code=503, detail=f"只读数据库健康检查失败: {exc}") from exc
    return {
        **_flags(),
        "status": "ok",
        "read_only": True,
        "database_file": db_path.name,
        "probe_ok": bool(row and row[0] == 1),
    }


@router.get("/funds")
def get_fund_research_funds() -> dict[str, Any]:
    try:
        funds = list_funds_for_backtest(_db_path())
    except (FundRuleError, FundBacktestError) as exc:
        raise HTTPException(status_code=503, detail=f"基金列表读取失败: {exc}") from exc
    return {**_flags(), "count": len(funds), "funds": funds}


@router.get("/funds/{code}")
def get_fund_research_fund_detail(
    code: str,
    share_code: str | None = Query(
        None, description="可选指定份额代码（6 位数字）"),
) -> dict[str, Any]:
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="基金代码必须是六位数字")
    if share_code is not None and not _CODE_RE.match(share_code):
        raise HTTPException(status_code=400, detail="份额代码必须是六位数字")
    try:
        detail = build_fund_detail(_db_path(), code, share_code=share_code)
    except WorkbenchDataError as exc:
        raise HTTPException(status_code=503, detail=f"基金详情读取失败: {exc}") from exc
    status = detail.get("status")
    if status == "invalid_code":
        raise HTTPException(
            status_code=400, detail=str(detail.get("reason") or "基金代码非法"))
    if status == "not_found":
        raise HTTPException(
            status_code=404, detail=str(detail.get("reason") or "基金不存在"))
    return {**detail, **_flags()}


@router.get("/funds/{code}/report")
def get_fund_research_report(
    code: str,
    include_markdown: bool = Query(
        False, description="是否同时返回 Markdown 报告文本"),
) -> dict[str, Any]:
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="基金代码必须是六位数字")
    db_path = _db_path()
    if not db_path.is_file():
        raise HTTPException(
            status_code=503, detail="基金报告读取失败: 数据库文件不存在")
    try:
        with db_module.readonly_db_mode():
            doc = build_practical_report(code, db_path)
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"基金报告读取失败: {exc}") from exc
    status = doc.get("status")
    if status == "invalid_code":
        raise HTTPException(
            status_code=400, detail=str(doc.get("reason") or "基金代码非法"))
    if status == "not_found":
        raise HTTPException(
            status_code=404, detail=str(doc.get("reason") or "基金不存在"))
    payload = {**doc, **_flags()}
    if include_markdown:
        payload["markdown"] = report_to_markdown(doc)
    return payload


@router.get("/funds/{code}/decision")
def get_fund_research_decision(
    code: str,
    include_markdown: bool = Query(
        False, description="是否同时返回 Markdown 判断卡文本"),
) -> dict[str, Any]:
    if not _CODE_RE.match(code):
        raise HTTPException(status_code=400, detail="基金代码必须是六位数字")
    db_path = _db_path()
    if not db_path.is_file():
        raise HTTPException(
            status_code=503, detail="基金判断卡读取失败: 数据库文件不存在")
    try:
        doc = build_decision_brief(code, db_path)
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"基金判断卡读取失败: {exc}") from exc
    status = doc.get("status")
    if status == "invalid_code":
        raise HTTPException(
            status_code=400, detail=str(doc.get("reason") or "基金代码非法"))
    if status == "not_found":
        raise HTTPException(
            status_code=404, detail=str(doc.get("reason") or "基金不存在"))
    payload = {**doc, **_flags()}
    if include_markdown:
        payload["markdown"] = render_decision_brief_markdown(doc)
    return payload


@router.post("/decisions/batch")
def post_fund_research_decisions_batch(
    req: DecisionBatchRequest,
) -> dict[str, Any]:
    try:
        payload = build_batch_decision_summary(_db_path(), req.codes)
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"批量研究判断摘要读取失败: {exc}") from exc
    status = payload.get("status")
    if status in ("invalid_request", "invalid_code", "not_comparable"):
        raise HTTPException(
            status_code=400, detail=str(payload.get("reason") or "批量请求非法"))
    if status == "not_found":
        raise HTTPException(
            status_code=404, detail=str(payload.get("reason") or "基金不存在"))
    out = {**payload, **_flags()}
    if req.include_markdown:
        out["markdown"] = render_batch_decision_markdown(payload)
    return out


@router.get("/peer-groups")
def get_fund_research_peer_groups() -> dict[str, Any]:
    try:
        payload = list_peer_groups(_db_path())
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"同类组列表读取失败: {exc}") from exc
    return {**payload, **_flags()}


@router.post("/peer-groups/decision")
def post_fund_research_peer_group_decision(
    req: PeerGroupDecisionRequest,
) -> dict[str, Any]:
    try:
        payload = build_peer_group_decision(_db_path(), req.peer_key)
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"整组研究判断读取失败: {exc}") from exc
    status = payload.get("status")
    if status in ("invalid_request", "invalid_code", "not_comparable"):
        raise HTTPException(
            status_code=400, detail=str(payload.get("reason") or "同类组请求非法"))
    if status == "not_found":
        raise HTTPException(
            status_code=404, detail=str(payload.get("reason") or "同类组不存在"))
    out = {**payload, **_flags()}
    if req.include_markdown:
        out["markdown"] = render_batch_decision_markdown(payload)
    return out


@router.post("/compare")
def post_fund_research_compare(req: FundCompareRequest) -> dict[str, Any]:
    try:
        payload = build_comparison(
            _db_path(), req.codes,
            start_date=req.start_date, end_date=req.end_date)
    except WorkbenchDataError as exc:
        raise HTTPException(status_code=503, detail=f"基金对比读取失败: {exc}") from exc
    status = payload.get("status")
    if status in ("invalid_request", "invalid_code"):
        raise HTTPException(
            status_code=400, detail=str(payload.get("reason") or "对比请求非法"))
    return {**payload, **_flags()}


@router.get("/data-gap-audit")
def get_fund_research_data_gap_audit() -> dict[str, Any]:
    try:
        return {**audit_data_coverage(_db_path()), **_flags()}
    except WorkbenchDataError as exc:
        raise HTTPException(status_code=503, detail=f"数据覆盖审计失败: {exc}") from exc


@router.get("/data-completeness-priorities")
def get_fund_research_data_completeness_priorities() -> dict[str, Any]:
    try:
        payload = build_data_completeness_priorities(
            _db_path(), history_dir=_decision_history_dir())
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"数据完整性优先级读取失败: {exc}") from exc
    return {**payload, **_flags()}


@router.get("/formal-readiness")
def get_fund_research_formal_readiness() -> dict[str, Any]:
    try:
        payload = build_formal_readiness(
            _db_path(), _decision_history_dir())
    except (WorkbenchDataError, sqlite3.Error, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail=f"正式决策就绪度审计失败: {exc}") from exc
    return {**payload, **_flags()}


@router.get("/daily-report")
def get_fund_research_daily_report(
    report_date: str = Query(..., description="报告日期 YYYY-MM-DD"),
    include_forward: bool = Query(False, description="是否读取前瞻观察目录"),
    decision_codes: str | None = Query(
        None, description="可选：研究判断代码，1 只单基金或 2-10 只同组（逗号分隔）"),
    decision_peer_key: str | None = Query(
        None, description="可选：同类组 peer_key，自动生成整组研究判断摘要"),
) -> dict[str, Any]:
    try:
        payload = build_daily_research_report(
            _db_path(), report_date=report_date,
            forward_root=_forward_root() if include_forward else None,
            require_forward=False, decision_codes=decision_codes,
            decision_peer_key=decision_peer_key)
    except WorkbenchDataError as exc:
        msg = str(exc)
        status = 400 if (
            "report_date" in msg or "日期" in msg or "decision" in msg) else 503
        raise HTTPException(status_code=status, detail=f"日报生成失败: {exc}") from exc
    ds = payload.get("decision_summary")
    if isinstance(ds, dict):
        ds_status = ds.get("status")
        if ds_status in ("invalid_request", "invalid_code", "not_comparable"):
            raise HTTPException(
                status_code=400,
                detail=f"研究判断摘要参数非法: {ds.get('reason')}")
        if ds_status == "not_found":
            raise HTTPException(
                status_code=404,
                detail=f"研究判断摘要基金不存在: {ds.get('reason')}")
    return payload


@router.get("/daily-report/history")
def get_fund_research_daily_report_history() -> dict[str, Any]:
    history_dir = _daily_history_dir()
    try:
        entries = list_daily_reports(history_dir, allow_missing=True)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史日报列表读取失败: {exc}") from exc
    reports = [_history_entry_payload(e) for e in entries]
    return {
        **_flags(),
        "directory_exists": history_dir.is_dir(),
        "count": len(reports),
        "reports": reports,
    }


@router.get("/daily-report/history/compare")
def get_fund_research_daily_report_history_compare(
    date_a: str = Query(..., description="对比日期 A（YYYY-MM-DD）"),
    date_b: str = Query(..., description="对比日期 B（YYYY-MM-DD）"),
) -> dict[str, Any]:
    day_a = _validate_date_param(date_a, "date_a")
    day_b = _validate_date_param(date_b, "date_b")
    if day_a == day_b:
        raise HTTPException(status_code=400, detail="对比日期不能相同")
    history_dir = _daily_history_dir()
    _check_history_dir(history_dir)
    for day in (day_a, day_b):
        path = history_dir / f"{HISTORY_PREFIX}{day}.json"
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"历史日报不存在: {day}")
    try:
        cmp = compare_daily_reports(history_dir, day_a, day_b)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史日报对比失败: {exc}") from exc
    return {**cmp, **_flags()}


@router.get("/daily-report/history/{report_date}")
def get_fund_research_daily_report_history_detail(
    report_date: str,
    include_markdown: bool = Query(
        False, description="是否同时返回 Markdown 日报文本"),
) -> dict[str, Any]:
    day = _validate_date_param(report_date, "report_date")
    history_dir = _daily_history_dir()
    _check_history_dir(history_dir)
    path = history_dir / f"{HISTORY_PREFIX}{day}.json"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"历史日报不存在: {day}")
    try:
        payload = load_daily_report(history_dir, day)
        result = {**payload, **_flags()}
        if include_markdown:
            result["markdown"] = render_daily_report_markdown(payload)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史日报读取失败: {exc}") from exc
    return result


@router.get("/decision-snapshots")
def get_fund_research_decision_snapshots() -> dict[str, Any]:
    history_dir = _decision_history_dir()
    _check_history_dir(history_dir)
    try:
        entries = list_decision_snapshots(history_dir, allow_missing=True)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史判断快照列表读取失败: {exc}") from exc
    return {
        **_flags(),
        "directory_exists": history_dir.is_dir(),
        "count": len(entries),
        "snapshots": entries,
    }


@router.get("/decision-snapshots/compare")
def get_fund_research_decision_snapshots_compare(
    left_id: str = Query(..., description="左侧历史判断快照 ID"),
    right_id: str = Query(..., description="右侧历史判断快照 ID"),
) -> dict[str, Any]:
    left = _validate_snapshot_id_param(left_id, "left_id")
    right = _validate_snapshot_id_param(right_id, "right_id")
    history_dir = _decision_history_dir()
    _check_history_dir(history_dir)
    for sid in (left, right):
        if not snapshot_file_exists(history_dir, sid):
            raise HTTPException(
                status_code=404, detail=f"历史判断快照不存在: {sid}")
    try:
        cmp = compare_decision_snapshots(history_dir, left, right)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史判断快照对比失败: {exc}") from exc
    if cmp.get("status") in ("invalid_request", "not_comparable"):
        raise HTTPException(
            status_code=400,
            detail=str(cmp.get("reason") or "历史判断快照不可对比"))
    return {**cmp, **_flags()}


@router.get("/decision-snapshots/stability")
def get_fund_research_decision_snapshots_stability() -> dict[str, Any]:
    history_dir = _decision_history_dir()
    _check_history_dir(history_dir)
    try:
        payload = summarize_decision_stability(history_dir, allow_missing=True)
    except (WorkbenchDataError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史判断快照稳定性汇总失败: {exc}") from exc
    return {**payload, **_flags()}


@router.get("/decision-snapshots/{snapshot_id}")
def get_fund_research_decision_snapshot_detail(
    snapshot_id: str,
    include_validation: bool = Query(
        False, description="是否只读校验快照日期之后实际净值变化"),
) -> dict[str, Any]:
    sid = _validate_snapshot_id_param(snapshot_id)
    history_dir = _decision_history_dir()
    _check_history_dir(history_dir)
    if not snapshot_file_exists(history_dir, sid):
        raise HTTPException(
            status_code=404, detail=f"历史判断快照不存在: {sid}")
    try:
        payload = load_decision_snapshot(history_dir, sid)
    except (WorkbenchDataError, OSError) as exc:
        raise HTTPException(
            status_code=503, detail=f"历史判断快照读取失败: {exc}") from exc
    result = {**payload, **_flags()}
    if include_validation:
        try:
            result["nav_validation"] = validate_snapshot_against_nav(
                payload, _db_path())
            result["nav_validation_windows"] = validate_snapshot_multi_window(
                payload, _db_path())
        except (WorkbenchDataError, sqlite3.Error, OSError) as exc:
            raise HTTPException(
                status_code=503, detail=f"后续净值验证读取失败: {exc}") from exc
    return result


@router.post("/risk-alerts/evaluate")
def post_fund_research_risk_alerts(req: RiskAlertRequest) -> dict[str, Any]:
    try:
        cfg = RiskAlertConfig(**(req.config or {}))
    except TypeError as exc:
        raise HTTPException(status_code=400, detail=f"阈值配置含未知键: {exc}") from exc
    except WorkbenchDataError as exc:
        raise HTTPException(status_code=400, detail=f"阈值配置非法: {exc}") from exc
    try:
        return {**evaluate_portfolio_risk_alerts(
            req.holdings, metrics_by_fund=req.metrics_by_fund, config=cfg,
            target_weights=req.target_weights, as_of_date=req.as_of_date), **_flags()}
    except WorkbenchDataError as exc:
        raise HTTPException(status_code=400, detail=f"风险预警评估失败: {exc}") from exc
