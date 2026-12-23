"""阶段 3B-24：场外基金研究只读 API（FastAPI，研究沙盒，不写数据库）。

端点全部只读（SQLite URI ?mode=ro）或纯内存计算；返回显式携带
research_only=True / is_formal_advice=False 与三门禁状态；不提供交易/下单接口。
"""
from __future__ import annotations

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
from app.fund_research_workbench.daily_report import build_daily_research_report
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
    ("POST", "/api/fund-research/compare", "同类组多基金描述性对比（不排名）"),
    ("GET", "/api/fund-research/data-gap-audit", "数据覆盖只读审计与缺口清单"),
    ("GET", "/api/fund-research/daily-report", "每日研究日报（可选前瞻观察）"),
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


@router.get("/daily-report")
def get_fund_research_daily_report(
    report_date: str = Query(..., description="报告日期 YYYY-MM-DD"),
    include_forward: bool = Query(False, description="是否读取前瞻观察目录"),
) -> dict[str, Any]:
    try:
        return build_daily_research_report(
            _db_path(), report_date=report_date,
            forward_root=_forward_root() if include_forward else None,
            require_forward=False)
    except WorkbenchDataError as exc:
        msg = str(exc)
        status = 400 if ("report_date" in msg or "日期" in msg) else 503
        raise HTTPException(status_code=status, detail=f"日报生成失败: {exc}") from exc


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
