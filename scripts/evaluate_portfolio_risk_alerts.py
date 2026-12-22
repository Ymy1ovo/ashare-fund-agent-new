"""阶段 3B-20：持仓偏离与风险预警 CLI（只读输入文件，写出指定输出目录）。"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.risk_alerts import (  # noqa: E402
    RiskAlertConfig, evaluate_portfolio_risk_alerts, export_risk_alerts,
)


def _read_json(path: str | None) -> object:
    if path is None:
        return None
    p = Path(path)
    if not p.is_file():
        raise WorkbenchDataError(f"输入文件不存在: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise WorkbenchDataError(f"JSON 读取失败: {p}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="持仓偏离与风险预警（研究沙盒）")
    parser.add_argument("--holdings-json", required=True,
                        help="持仓 JSON 文件（fund_code + weight 或 market_value）")
    parser.add_argument("--metrics-json", default=None,
                        help="可选基金指标 JSON（max_drawdown/annualized_volatility/latest_nav_date）")
    parser.add_argument("--target-weights-json", default=None,
                        help="可选目标权重 JSON（fund_code -> weight）")
    parser.add_argument("--config-json", default=None,
                        help="可选阈值配置 JSON")
    parser.add_argument("--as-of-date", default=date.today().isoformat())
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "risk_alerts"))
    parser.add_argument("--prefix", default=None)
    args = parser.parse_args(argv)
    try:
        holdings = _read_json(args.holdings_json)
        metrics = _read_json(args.metrics_json)
        targets = _read_json(args.target_weights_json)
        cfg_raw = _read_json(args.config_json)
        if cfg_raw is None:
            config = RiskAlertConfig()
        elif isinstance(cfg_raw, dict):
            try:
                config = RiskAlertConfig(**cfg_raw)
            except TypeError as exc:
                raise WorkbenchDataError(f"阈值配置含未知键: {exc}") from exc
        else:
            raise WorkbenchDataError("config JSON 必须是对象")
        payload = evaluate_portfolio_risk_alerts(
            holdings, metrics_by_fund=metrics, config=config,
            target_weights=targets, as_of_date=args.as_of_date)
        paths = export_risk_alerts(payload, Path(args.out_dir), prefix=args.prefix)
    except (WorkbenchDataError, FileExistsError, OSError, ValueError, TypeError) as exc:
        print(f"风险预警失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for key, path in paths.items():
        print(f"{key}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
