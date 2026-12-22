"""阶段 3B-17：管理费/托管费显式核对（只读研究沙盒，非正式投资建议）。

场外基金净值通常已扣除管理费、托管费等年度费用，因此本模块只做
显式披露与一致性核对，**不从回测权益中重复扣减**：
- 只读 DB 加载 fund_fee_rules 中的 management / custody / sales_service 年度费率；
- 校验 is_annual=1、费率有限且在 [0, 0.10]、无重复规则、与 fund_share_classes
  费率列（若存在且非 NULL）一致；
- 缺失管理费/托管费时默认 fail-closed（不填 0）；允许调用方显式要求
  require_complete=False 时返回 incomplete 与 None，由展示层显示 N/A；
- 若传入回测结果，按权益曲线平均持仓市值估算年度费用金额，仅作披露核对，
  `already_embedded_in_nav=True`、`deducted_from_equity=False`。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.fund_backtest.adapter import _resolve_share_class, _ro_connect
from app.fund_backtest.engine import FundBacktestResult
from app.fund_backtest.models import FundBacktestError, FundRuleError

ANNUAL_FEE_TYPES = ("management", "custody", "sales_service")
REQUIRED_ANNUAL_FEE_TYPES = ("management", "custody")
ANNUAL_FEE_NOTE = (
    "管理费/托管费通常已在基金净值中扣除，本核对仅作显式披露，"
    "不重复扣减回测权益；缺失费率显示 N/A，不填 0。"
)


@dataclass(frozen=True)
class AnnualFeeRates:
    """单只基金的年度费率披露（缺失为 None，不填 0）。"""

    fund_code: str
    management_fee: float | None
    custody_fee: float | None
    sales_service_fee: float | None
    sources: dict[str, dict[str, Any]]
    missing: tuple[str, ...]
    complete: bool
    combined_management_custody_rate: float | None
    note: str = ANNUAL_FEE_NOTE
    research_only: bool = True
    is_formal_advice: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "fund_code": self.fund_code,
            "management_fee": self.management_fee,
            "custody_fee": self.custody_fee,
            "sales_service_fee": self.sales_service_fee,
            "sources": {k: dict(v) for k, v in self.sources.items()},
            "missing": list(self.missing),
            "complete": self.complete,
            "combined_management_custody_rate": self.combined_management_custody_rate,
            "note": self.note,
            "research_only": self.research_only,
            "is_formal_advice": self.is_formal_advice,
        }


def _require_rate(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FundRuleError(f"{label} 费率非数值: {value!r}")
    f = float(value)
    if not math.isfinite(f) or f < 0 or f > 0.10:
        raise FundRuleError(f"{label} 费率必须在 [0, 0.10] 内: {value!r}")
    return f


def load_annual_fee_rates(db_path, fund_code: str, *,
                          require_complete: bool = True) -> AnnualFeeRates:
    """只读加载并核对年度管理费/托管费/销售服务费率；缺失默认 fail-closed。"""
    if not isinstance(fund_code, str) or not fund_code.strip():
        raise FundRuleError(f"fund_code 非法: {fund_code!r}")
    conn = _ro_connect(db_path)
    try:
        share_id, _min_purchase = _resolve_share_class(conn, fund_code)
        fee_cols = {row[1] for row in conn.execute("PRAGMA table_info(fund_fee_rules)")}
        if not fee_cols:
            raise FundRuleError("fund_fee_rules 表缺失，无法核对年度费率（fail-closed）")
        if not {"fee_type", "rate"} <= fee_cols:
            raise FundRuleError("fund_fee_rules 缺少 fee_type/rate 列（fail-closed）")
        optional = [c for c in ("is_annual", "tier_order", "effective_from",
                                "effective_to", "source", "evidence_level",
                                "announcement_id") if c in fee_cols]
        select_cols = ["fee_type", "rate"] + optional
        rows = conn.execute(
            f"SELECT {', '.join(select_cols)} FROM fund_fee_rules "
            "WHERE share_class_id=? AND fee_type IN ('management','custody','sales_service') "
            "ORDER BY fee_type",
            (share_id,)).fetchall()
        rates: dict[str, float] = {}
        sources: dict[str, dict[str, Any]] = {}
        for row in rows:
            fee_type = str(row["fee_type"])
            if fee_type not in ANNUAL_FEE_TYPES:
                raise FundRuleError(f"未知年度费率类型: {fee_type!r}")
            if fee_type in rates:
                raise FundRuleError(
                    f"{fund_code} 存在重复 {fee_type} 年度费率规则（fail-closed）")
            if "is_annual" not in fee_cols:
                raise FundRuleError(
                    f"{fund_code} {fee_type} 规则存在但缺少 is_annual 列，"
                    "无法确认年度标记（fail-closed）")
            is_annual = row["is_annual"]
            if is_annual not in (1, True):
                raise FundRuleError(
                    f"{fund_code} {fee_type} is_annual 非 1: {is_annual!r}（fail-closed）")
            rate = _require_rate(row["rate"], f"{fund_code} {fee_type}")
            rates[fee_type] = rate
            sources[fee_type] = {
                "rate": rate,
                "source": str(row["source"] or "") if "source" in fee_cols else "",
                "evidence_level": (str(row["evidence_level"] or "")
                                   if "evidence_level" in fee_cols else ""),
                "effective_from": (str(row["effective_from"])
                                   if "effective_from" in fee_cols and row["effective_from"]
                                   else None),
                "effective_to": (str(row["effective_to"])
                                 if "effective_to" in fee_cols and row["effective_to"]
                                 else None),
                "announcement_id": (str(row["announcement_id"])
                                    if "announcement_id" in fee_cols
                                    and row["announcement_id"] else None),
            }
        # 与 fund_share_classes 年度费率列交叉核对（旧库无这些列则跳过）
        sc_cols = {row[1] for row in conn.execute("PRAGMA table_info(fund_share_classes)")}
        col_map = {"management_fee": "management", "custody_fee": "custody",
                   "sales_service_fee": "sales_service"}
        available_cols = [c for c in col_map if c in sc_cols]
        if available_cols:
            sc_row = conn.execute(
                f"SELECT {', '.join(available_cols)} FROM fund_share_classes "
                "WHERE share_class_id=?", (share_id,)).fetchone()
            if sc_row is not None:
                for col in available_cols:
                    raw = sc_row[col]
                    if raw is None:
                        continue
                    ftype = col_map[col]
                    col_rate = _require_rate(raw, f"{fund_code} {col}")
                    if ftype not in rates:
                        raise FundRuleError(
                            f"{fund_code} fund_share_classes.{col} 非空但 "
                            f"fund_fee_rules 缺 {ftype} 规则（fail-closed）")
                    if abs(col_rate - rates[ftype]) > 1e-9:
                        raise FundRuleError(
                            f"{fund_code} {col}={col_rate} 与 fund_fee_rules "
                            f"{ftype}={rates[ftype]} 不一致（fail-closed）")
    finally:
        conn.close()
    missing = tuple(t for t in REQUIRED_ANNUAL_FEE_TYPES if t not in rates)
    complete = not missing
    if require_complete and not complete:
        raise FundRuleError(
            f"{fund_code} 缺年度管理费/托管费规则: {list(missing)}（fail-closed，不填 0）")
    combined = None
    if "management" in rates and "custody" in rates:
        combined = rates["management"] + rates["custody"]
    return AnnualFeeRates(
        fund_code=fund_code,
        management_fee=rates.get("management"),
        custody_fee=rates.get("custody"),
        sales_service_fee=rates.get("sales_service"),
        sources=sources,
        missing=missing,
        complete=complete,
        combined_management_custody_rate=combined,
    )


def _validate_result_for_audit(result: Any) -> tuple[Any, ...]:
    if not isinstance(result, FundBacktestResult):
        raise FundRuleError(f"result 必须是 FundBacktestResult: {result!r}")
    curve = tuple(result.equity_curve or ())
    if not curve:
        raise FundBacktestError("equity_curve 为空，无法核对年度费用（fail-closed）")
    if not isinstance(result.final_reconcile, dict) \
            or result.final_reconcile.get("ok") is not True:
        raise FundBacktestError("最终对账未通过，无法核对年度费用（fail-closed）")
    for point in curve:
        if getattr(point, "reconcile_ok", None) is not True:
            raise FundBacktestError(
                f"{point.trade_date} 历史对账非 True，无法核对年度费用（fail-closed）")
        value = getattr(point, "holdings_market_value", None)
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(float(value)) or float(value) < 0:
            raise FundBacktestError(
                f"{point.trade_date} holdings_market_value 非法: {value!r}")
    return curve


def reconcile_annual_fees(db_path, fund_code: str, *,
                          result: FundBacktestResult | None = None,
                          require_complete: bool = True) -> dict[str, Any]:
    """显式核对管理费/托管费并输出披露字典（不重复扣减回测权益）。"""
    rates = load_annual_fee_rates(db_path, fund_code,
                                  require_complete=require_complete)
    avg_mv: float | None = None
    est_mgmt: float | None = None
    est_custody: float | None = None
    est_total: float | None = None
    if result is not None:
        curve = _validate_result_for_audit(result)
        avg_mv = sum(float(p.holdings_market_value) for p in curve) / len(curve)
        if rates.complete:
            assert rates.management_fee is not None
            assert rates.custody_fee is not None
            assert rates.combined_management_custody_rate is not None
            est_mgmt = avg_mv * rates.management_fee
            est_custody = avg_mv * rates.custody_fee
            est_total = avg_mv * rates.combined_management_custody_rate
    status = "ok" if rates.complete else "incomplete"
    return {
        "fund_code": fund_code,
        "annual_fees": rates.to_dict(),
        "management_fee": rates.management_fee,
        "custody_fee": rates.custody_fee,
        "sales_service_fee": rates.sales_service_fee,
        "combined_management_custody_rate": rates.combined_management_custody_rate,
        "complete": rates.complete,
        "missing": list(rates.missing),
        "status": status,
        "average_holdings_market_value": avg_mv,
        "estimated_annual_management_fee": est_mgmt,
        "estimated_annual_custody_fee": est_custody,
        "estimated_annual_management_custody_fee": est_total,
        "already_embedded_in_nav": True,
        "deducted_from_equity": False,
        "estimate_only": True,
        "note": ANNUAL_FEE_NOTE,
        "research_only": True,
        "is_formal_advice": False,
    }
