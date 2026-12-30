"""W26 市场分析与决策 Agent 只读 API（FastAPI，研究沙盒）。

所有端点只读独立市场库 data/market_agent.db（默认路径可用环境变量覆盖），
不写正式库、不写市场库、不接交易接口；返回均携带 research_only / is_formal_advice。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.market_agent.agent import (
    answer_question,
    compare_funds_answer,
    lookup_fund,
    render_holdings_markdown,
)
from app.market_agent.analytics import (
    get_full_market_overview,
    get_metrics_status,
    screen_funds,
)
from app.market_agent.decision import build_decision, render_decision_markdown
from app.market_agent.store import get_market_db_status
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    normalize_code,
)

router = APIRouter(prefix="/api/market-agent", tags=["market-agent"])


class AskRequest(BaseModel):
    question: str = ""
    holdings: Any = None


@router.get("/status")
def market_agent_status() -> dict[str, Any]:
    status = get_market_db_status()
    metrics = get_metrics_status()
    return {
        "market_db": status,
        "metrics": metrics,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


@router.get("/fund/{code}")
def market_agent_fund(code: str) -> dict[str, Any]:
    normalized = normalize_code(code)
    if normalized is None:
        raise HTTPException(status_code=400, detail="基金代码必须是 6 位数字")
    res = lookup_fund(normalized)
    if not res.get("found"):
        raise HTTPException(status_code=404, detail=f"未找到基金 {normalized}")
    return res


@router.get("/compare")
def market_agent_compare(
    codes: str = Query(..., description="逗号分隔的 6 位基金代码，2-5 只"),
) -> dict[str, Any]:
    raw_codes = [c.strip() for c in codes.split(",") if c.strip()]
    if len(raw_codes) < 2:
        raise HTTPException(status_code=400, detail="至少提供 2 只基金代码")
    res = compare_funds_answer(raw_codes)
    return {**res, "research_only": RESEARCH_ONLY, "is_formal_advice": IS_FORMAL_ADVICE}


@router.get("/screen")
def market_agent_screen(
    fund_type: str | None = None,
    name: str | None = None,
    period: str = "return_1y",
    order_by: str | None = None,
    limit: int = 20,
    max_drawdown: float | None = None,
    max_drawdown_period: str = "max_drawdown_3y",
    min_sharpe: float | None = None,
) -> dict[str, Any]:
    rows = screen_funds(
        fund_type_keyword=fund_type,
        name_keyword=name,
        period=period,
        order_by=order_by or period,
        limit=limit,
        max_drawdown_limit=max_drawdown,
        max_drawdown_period=max_drawdown_period,
        min_sharpe=min_sharpe,
    )
    return {
        "count": len(rows),
        "rows": rows,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


@router.get("/market")
def market_agent_market() -> dict[str, Any]:
    return get_full_market_overview()


@router.get("/decision")
def market_agent_decision() -> dict[str, Any]:
    dec = build_decision()
    return {**dec, "markdown": render_decision_markdown(dec)}


@router.post("/ask")
def market_agent_ask(payload: AskRequest) -> dict[str, Any]:
    res = answer_question(payload.question, holdings=payload.holdings)
    if res.get("intent") == "holdings_diagnosis" and isinstance(res.get("data"), dict):
        res = dict(res)
        res["holdings_markdown"] = render_holdings_markdown(res["data"])
    return res
