"""阶段 3B-9.19 场外基金组合/持仓/快照/分析 API（研究风险辅助，不含交易）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.portfolio.analysis import (
    analyze_correlations, analyze_performance, analyze_structure,
    analyze_stress_test, build_portfolio_report,
)
from app.portfolio.migration import PortfolioSchemaMissingError
from app.portfolio.store import (
    PortfolioNotFoundError, PortfolioValidationError,
    add_holding, create_portfolio, create_snapshot, delete_holding,
    delete_portfolio, get_holding, get_portfolio, get_snapshot,
    import_holdings, list_holdings, list_portfolios, list_snapshots,
    update_holding, update_portfolio,
)

router = APIRouter(prefix="/api/portfolios", tags=["portfolios"])


class PortfolioIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_name: str
    currency: str = "CNY"


class PortfolioUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    portfolio_name: str | None = None
    currency: str | None = None


class HoldingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fund_code: str
    fund_name: str | None = None
    share_code: str | None = None
    shares: float | None = None
    market_value: float | None = None
    cost_amount: float | None = None
    cost_nav: float | None = None
    purchase_date: str | None = None
    redeem_fee_rate: float | None = None
    recorded_at: str | None = None


class HoldingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fund_code: str | None = None
    fund_name: str | None = None
    share_code: str | None = None
    shares: float | None = None
    market_value: float | None = None
    cost_amount: float | None = None
    cost_nav: float | None = None
    purchase_date: str | None = None
    redeem_fee_rate: float | None = None
    recorded_at: str | None = None


class ImportHoldingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holdings: list[HoldingIn]


class SnapshotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_date: str | None = None
    note: str | None = None


def _run(fn, *args, **kwargs) -> Any:
    try:
        return fn(*args, **kwargs)
    except PortfolioValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PortfolioNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PortfolioSchemaMissingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("")
def api_create_portfolio(payload: PortfolioIn) -> dict:
    return _run(create_portfolio, payload.model_dump())


@router.get("")
def api_list_portfolios() -> list[dict]:
    return _run(list_portfolios)


@router.get("/{portfolio_id}")
def api_get_portfolio(portfolio_id: int) -> dict:
    return _run(get_portfolio, portfolio_id)


@router.put("/{portfolio_id}")
@router.patch("/{portfolio_id}")
def api_update_portfolio(portfolio_id: int, payload: PortfolioUpdate) -> dict:
    data = payload.model_dump(exclude_unset=True)
    return _run(update_portfolio, portfolio_id, data)


@router.delete("/{portfolio_id}")
def api_delete_portfolio(portfolio_id: int) -> dict:
    return _run(delete_portfolio, portfolio_id)


@router.get("/{portfolio_id}/holdings")
def api_list_holdings(portfolio_id: int) -> list[dict]:
    return _run(list_holdings, portfolio_id)


@router.get("/{portfolio_id}/holdings/{holding_id}")
def api_get_holding(portfolio_id: int, holding_id: int) -> dict:
    return _run(get_holding, portfolio_id, holding_id)


@router.post("/{portfolio_id}/holdings")
def api_add_holding(portfolio_id: int, payload: HoldingIn) -> dict:
    return _run(add_holding, portfolio_id, payload.model_dump())


@router.put("/{portfolio_id}/holdings/{holding_id}")
@router.patch("/{portfolio_id}/holdings/{holding_id}")
def api_update_holding(portfolio_id: int, holding_id: int,
                       payload: HoldingUpdate) -> dict:
    data = payload.model_dump(exclude_unset=True)
    return _run(update_holding, portfolio_id, holding_id, data)


@router.delete("/{portfolio_id}/holdings/{holding_id}")
def api_delete_holding(portfolio_id: int, holding_id: int) -> dict:
    return _run(delete_holding, portfolio_id, holding_id)


@router.post("/{portfolio_id}/holdings/import")
def api_import_holdings(portfolio_id: int, payload: ImportHoldingsIn) -> dict:
    return _run(import_holdings, portfolio_id,
                [h.model_dump() for h in payload.holdings])


@router.post("/{portfolio_id}/snapshots")
def api_create_snapshot(portfolio_id: int, payload: SnapshotIn | None = None) -> dict:
    return _run(create_snapshot, portfolio_id,
                payload.model_dump(exclude_unset=True) if payload else {})


@router.get("/{portfolio_id}/snapshots")
def api_list_snapshots(portfolio_id: int) -> list[dict]:
    return _run(list_snapshots, portfolio_id)


@router.get("/{portfolio_id}/snapshots/{snapshot_id}")
def api_get_snapshot(portfolio_id: int, snapshot_id: int) -> dict:
    snap = _run(get_snapshot, snapshot_id)
    if int(snap["portfolio_id"]) != int(portfolio_id):
        raise HTTPException(status_code=404, detail="snapshot 不属于该 portfolio")
    return snap


@router.get("/{portfolio_id}/structure")
def api_structure(portfolio_id: int, snapshot_id: int | None = None) -> dict:
    doc = _run(analyze_structure, portfolio_id, snapshot_id=snapshot_id)
    return {"portfolio_id": portfolio_id, **doc}


@router.get("/{portfolio_id}/performance")
def api_performance(portfolio_id: int, snapshot_id: int | None = None) -> dict:
    doc = _run(analyze_performance, portfolio_id, snapshot_id=snapshot_id)
    return {"portfolio_id": portfolio_id, **doc}


@router.get("/{portfolio_id}/correlations")
def api_correlations(portfolio_id: int, snapshot_id: int | None = None) -> dict:
    doc = _run(analyze_correlations, portfolio_id, snapshot_id=snapshot_id)
    return {"portfolio_id": portfolio_id, **doc}


@router.get("/{portfolio_id}/stress-test")
def api_stress_test(portfolio_id: int, snapshot_id: int | None = None) -> dict:
    doc = _run(analyze_stress_test, portfolio_id, snapshot_id=snapshot_id)
    return {"portfolio_id": portfolio_id, **doc}


@router.get("/{portfolio_id}/report")
def api_report(portfolio_id: int, snapshot_id: int | None = None) -> dict:
    doc = _run(build_portfolio_report, portfolio_id, snapshot_id=snapshot_id)
    return {"portfolio_id": portfolio_id, **doc}
