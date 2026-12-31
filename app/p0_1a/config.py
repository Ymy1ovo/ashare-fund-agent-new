"""Rule configuration loader and validation for P0-1A Stage 1 / Stage 2A.

All quality thresholds, sample scope, source policy and request limits are
loaded from versioned JSON configs. Stage 2A only extends the sample whitelist
to 50 authorized active ETFs; quality thresholds and rule_version are unchanged.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.p0_1a.models import Sample, Thresholds

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "p0_1a_stage1_rules.json"
DEFAULT_STAGE2A_CONFIG_PATH = PROJECT_ROOT / "configs" / "p0_1a_stage2a_50_rules.json"
DEFAULT_STAGE2B_CONFIG_PATH = PROJECT_ROOT / "configs" / "p0_1a_stage2b_100_rules.json"

STAGE1_SAMPLE_POLICY = "stage1_active_etf_12"
STAGE2A_SAMPLE_POLICY = "stage2a_active_etf_50"
STAGE2B_SAMPLE_POLICY = "stage2b_active_etf_100"

AUTHORIZED_STAGE1_CODES = (
    "510300", "510500", "159915", "512480", "512880", "515030",
    "513100", "513050", "518880", "159934", "511010", "511260",
)

AUTHORIZED_STAGE2A_CODES = (
    "510300", "510500", "159915", "512480", "512880", "515030", "513100", "513050", "518880", "159934",
    "511010", "511260", "159819", "159852", "159901", "159920", "159928", "159929", "159936", "159937",
    "159941", "159972", "159992", "159995", "510050", "510150", "510880", "511030", "511220", "511360",
    "511380", "512010", "512100", "512170", "512290", "512690", "512890", "513030", "513180", "513500",
    "513520", "515070", "515230", "515880", "516010", "518800", "588000", "588200", "159980", "159985",
)

AUTHORIZED_STAGE2B_NEW_CODES = (
    "510310", "510330", "159919", "512500", "159922", "159845", "563300", "510180", "588080", "512050",
    "512000", "512800", "512070", "512660", "512400", "515220", "515790", "516160", "159865", "159869",
    "512720", "512980", "515050", "515000", "159938", "159996", "515170", "512200",
    "513330", "513130", "513010", "513660", "510900", "513060", "513300", "159632", "513650", "159866",
    "518850", "518660", "159812",
    "511090", "511130", "511020", "511060", "511270", "511520", "511580", "511180",
    "159981",
)

AUTHORIZED_STAGE2B_CODES = AUTHORIZED_STAGE2A_CODES + AUTHORIZED_STAGE2B_NEW_CODES


class ConfigError(ValueError):
    """Raised when the rule configuration is invalid or violates scope."""


@dataclass(frozen=True)
class RequestSettings:
    serial: bool
    min_interval_seconds: float
    timeout_seconds: float
    max_transient_retries: int
    transient_retry_backoff_seconds: float
    stop_source_on_rate_limit: bool
    rate_limit_patterns: tuple[str, ...]


@dataclass(frozen=True)
class CutoffSettings:
    market_close_time: str
    timezone: str
    reject_trade_date_gt_cutoff: bool
    reject_cutoff_date_before_close: bool


@dataclass(frozen=True)
class RuleConfig:
    config_version: str
    rule_version: str
    stage: str
    samples: tuple[Sample, ...]
    thresholds: Thresholds
    threshold_notes: dict[str, Any]
    sources: dict[str, Any]
    quality: dict[str, Any]
    history_start_date: str
    cutoff: CutoffSettings
    request: RequestSettings
    scope: dict[str, Any]
    raw: dict[str, Any]

    def metadata(self) -> dict[str, Any]:
        return {
            "config_version": self.config_version,
            "rule_version": self.rule_version,
            "stage": self.stage,
            "scope": {k: v for k, v in self.scope.items() if k != "samples"},
            "sample_codes": [s.code for s in self.samples],
            "thresholds": self.thresholds.as_dict(),
            "threshold_notes": self.threshold_notes,
            "history_start_date": self.history_start_date,
            "cutoff": {
                "market_close_time": self.cutoff.market_close_time,
                "timezone": self.cutoff.timezone,
                "reject_trade_date_gt_cutoff": self.cutoff.reject_trade_date_gt_cutoff,
                "reject_cutoff_date_before_close": self.cutoff.reject_cutoff_date_before_close,
            },
            "request": {
                "serial": self.request.serial,
                "min_interval_seconds": self.request.min_interval_seconds,
                "timeout_seconds": self.request.timeout_seconds,
                "max_transient_retries": self.request.max_transient_retries,
                "transient_retry_backoff_seconds": self.request.transient_retry_backoff_seconds,
                "stop_source_on_rate_limit": self.request.stop_source_on_rate_limit,
            },
            "sources": self.sources,
            "quality": self.quality,
        }


def _require_decimal(raw: dict[str, Any], key: str) -> Decimal:
    if key not in raw:
        raise ConfigError(f"缺少阈值配置: thresholds.{key}")
    try:
        value = Decimal(str(raw[key]))
    except Exception as exc:
        raise ConfigError(f"阈值不是合法数字: thresholds.{key}={raw[key]!r}") from exc
    if value <= 0:
        raise ConfigError(f"阈值必须大于 0: thresholds.{key}={value}")
    return value


def load_rule_config(path: Path | str | None = None) -> RuleConfig:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise ConfigError(f"规则配置文件不存在: {config_path}")
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"规则配置 JSON 解析失败: {exc}") from exc

    for key in ("config_version", "rule_version", "scope", "sources", "history", "cutoff", "request", "thresholds", "threshold_notes", "quality"):
        if key not in raw:
            raise ConfigError(f"规则配置缺少顶层字段: {key}")

    scope = raw["scope"]
    samples_raw = scope.get("samples")
    if not isinstance(samples_raw, list) or not samples_raw:
        raise ConfigError("scope.samples 不能为空")
    samples = tuple(
        Sample(
            code=str(item["code"]).strip(),
            exchange=str(item["exchange"]).strip().upper(),
            name=str(item["name"]).strip(),
            category=str(item["category"]).strip(),
        )
        for item in samples_raw
    )
    codes = [s.code for s in samples]
    if len(set(codes)) != len(codes):
        raise ConfigError("scope.samples 存在重复代码")
    sample_policy = str(scope.get("sample_policy") or STAGE1_SAMPLE_POLICY)
    if sample_policy == STAGE1_SAMPLE_POLICY:
        expected_codes = AUTHORIZED_STAGE1_CODES
        policy_label = "P0-1A Stage 1 仅允许已授权的 12 只存续 ETF 样本；禁止扩池/混入退市 ETF"
    elif sample_policy == STAGE2A_SAMPLE_POLICY:
        expected_codes = AUTHORIZED_STAGE2A_CODES
        policy_label = (
            "P0-1A Stage 2A 仅允许已授权的 50 只存续 ETF 样本（必须保留 Stage 1 12 只）；"
            "禁止扩池/混入退市 ETF"
        )
    elif sample_policy == STAGE2B_SAMPLE_POLICY:
        expected_codes = AUTHORIZED_STAGE2B_CODES
        policy_label = (
            "P0-1A Stage 2B 仅允许已授权的 100 只存续 ETF 样本（前 50 只必须与 Stage 2A 50 只完全一致且顺序保留，"
            "后 50 只为新增样本）；禁止替换/删除原样本、混入退市 ETF 或全市场采集"
        )
    else:
        raise ConfigError(f"未知 sample_policy: {sample_policy!r}")
    if sample_policy == STAGE1_SAMPLE_POLICY:
        mismatch = tuple(codes) != expected_codes
    elif sample_policy == STAGE2A_SAMPLE_POLICY:
        mismatch = len(codes) != len(expected_codes) or set(codes) != set(expected_codes)
    else:
        mismatch = tuple(codes) != expected_codes
    if mismatch:
        raise ConfigError(f"{policy_label}: 实际={codes}")
    if sample_policy == STAGE2A_SAMPLE_POLICY and not set(AUTHORIZED_STAGE1_CODES).issubset(codes):
        raise ConfigError("Stage 2A 必须保留 Stage 1 的 12 只 ETF 样本")
    if sample_policy == STAGE2B_SAMPLE_POLICY and tuple(codes[:50]) != AUTHORIZED_STAGE2A_CODES:
        raise ConfigError("Stage 2B 必须完整保留 Stage 2A 的 50 只样本")
    for sample in samples:
        if sample.exchange not in {"SSE", "SZSE"}:
            raise ConfigError(f"未知交易所: {sample.exchange}")
        if not sample.code.isdigit() or len(sample.code) != 6:
            raise ConfigError(f"非法 ETF 代码: {sample.code}")

    for flag in ("active_only", "allow_delisted", "allow_full_market", "allow_eastmoney_push2", "allow_tushare", "collect_baostock_aux_adjusted"):
        if flag not in scope:
            raise ConfigError(f"scope 缺少字段: {flag}")
    if not scope["active_only"] or scope["allow_delisted"] or scope["allow_full_market"]:
        raise ConfigError("只允许存续 ETF 样本，禁止退市样本和全市场采集")
    if scope["allow_eastmoney_push2"] or scope["allow_tushare"] or scope["collect_baostock_aux_adjusted"]:
        raise ConfigError("禁止东方财富 push2、Tushare，且不采集 qfq/hfq")

    sources = raw["sources"]
    if sources.get("eastmoney_push2", {}).get("enabled") is not False:
        raise ConfigError("eastmoney_push2 必须显式禁用")
    if sources.get("tushare", {}).get("enabled") is not False:
        raise ConfigError("tushare 必须显式禁用")
    if sources.get("baostock", {}).get("enabled") is not True or sources.get("sina", {}).get("enabled") is not True:
        raise ConfigError("baostock 与 sina 必须启用")
    if sources.get("baostock", {}).get("adjustflag_core") != "3":
        raise ConfigError("Baostock 核心行情必须使用不复权 adjustflag=3")
    if sources.get("baostock", {}).get("interface") != "query_history_k_data_plus":
        raise ConfigError("Baostock 接口必须为 query_history_k_data_plus")
    if sources.get("sina", {}).get("interface") != "fund_etf_hist_sina":
        raise ConfigError("Sina 接口必须为 fund_etf_hist_sina")

    hist = raw["history"]
    start_date = str(hist.get("start_date", "")).strip()
    if len(start_date) != 10 or start_date.count("-") != 2:
        raise ConfigError(f"history.start_date 非法: {start_date!r}")
    if hist.get("end_date_policy") != "cutoff_only":
        raise ConfigError("history.end_date_policy 必须为 cutoff_only")

    cutoff_raw = raw["cutoff"]
    close_time = str(cutoff_raw.get("market_close_time", "")).strip()
    parts = close_time.split(":")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ConfigError(f"cutoff.market_close_time 非法: {close_time!r}")
    cutoff = CutoffSettings(
        market_close_time=close_time,
        timezone=str(cutoff_raw.get("timezone", "Asia/Shanghai")),
        reject_trade_date_gt_cutoff=bool(cutoff_raw.get("reject_trade_date_gt_cutoff", True)),
        reject_cutoff_date_before_close=bool(cutoff_raw.get("reject_cutoff_date_before_close", True)),
    )
    if not cutoff.reject_trade_date_gt_cutoff or not cutoff.reject_cutoff_date_before_close:
        raise ConfigError("CUT-01 盘中/未来日期拒绝必须启用")

    req_raw = raw["request"]
    interval = float(req_raw.get("min_interval_seconds", 0))
    if not (0.3 <= interval <= 0.5):
        raise ConfigError(f"request.min_interval_seconds 必须在 0.3~0.5 秒内，实际={interval}")
    if req_raw.get("serial") is not True or req_raw.get("stop_source_on_rate_limit") is not True:
        raise ConfigError("必须启用串行请求与限流立即停止来源")
    patterns = tuple(str(p) for p in req_raw.get("rate_limit_patterns", []))
    if not patterns:
        raise ConfigError("rate_limit_patterns 不能为空")
    request_settings = RequestSettings(
        serial=True,
        min_interval_seconds=interval,
        timeout_seconds=float(req_raw.get("timeout_seconds", 45)),
        max_transient_retries=int(req_raw.get("max_transient_retries", 1)),
        transient_retry_backoff_seconds=float(req_raw.get("transient_retry_backoff_seconds", 1.0)),
        stop_source_on_rate_limit=True,
        rate_limit_patterns=patterns,
    )
    if request_settings.timeout_seconds <= 0 or request_settings.max_transient_retries < 0:
        raise ConfigError("request 超时/重试配置非法")

    th = raw["thresholds"]
    thresholds = Thresholds(
        price_abs_yuan=_require_decimal(th, "price_abs_yuan"),
        price_rel_pct=_require_decimal(th, "price_rel_pct"),
        volume_abs_floor_shares=_require_decimal(th, "volume_abs_floor_shares"),
        volume_rel_pct=_require_decimal(th, "volume_rel_pct"),
        amount_abs_floor_yuan=_require_decimal(th, "amount_abs_floor_yuan"),
        amount_rel_pct=_require_decimal(th, "amount_rel_pct"),
    )

    quality = raw["quality"]
    for flag in ("no_forward_fill", "no_silent_zero_imputation", "no_silent_source_selection"):
        if quality.get(flag) is not True:
            raise ConfigError(f"quality.{flag} 必须为 true")
    if quality.get("canonical_policy") != "dual_source_pair_preserved_no_implicit_selection":
        raise ConfigError("必须保留双源成对值且禁止隐式选源")

    return RuleConfig(
        config_version=str(raw["config_version"]),
        rule_version=str(raw["rule_version"]),
        stage=str(scope.get("stage", "")),
        samples=samples,
        thresholds=thresholds,
        threshold_notes=dict(raw["threshold_notes"]),
        sources=dict(sources),
        quality=dict(quality),
        history_start_date=start_date,
        cutoff=cutoff,
        request=request_settings,
        scope=dict(scope),
        raw=raw,
    )


def load_stage2a_config(path: Path | str | None = None) -> RuleConfig:
    cfg = load_rule_config(path or DEFAULT_STAGE2A_CONFIG_PATH)
    if cfg.scope.get("sample_policy") != STAGE2A_SAMPLE_POLICY:
        raise ConfigError("配置不是 Stage 2A 50-ETF 样本策略")
    return cfg


def load_stage2b_config(path: Path | str | None = None) -> RuleConfig:
    cfg = load_rule_config(path or DEFAULT_STAGE2B_CONFIG_PATH)
    if cfg.scope.get("sample_policy") != STAGE2B_SAMPLE_POLICY:
        raise ConfigError("配置不是 Stage 2B 100-ETF 样本策略")
    if len(cfg.samples) != 100:
        raise ConfigError("Stage 2B 配置必须包含 100 只样本")
    if tuple(s.code for s in cfg.samples[:50]) != AUTHORIZED_STAGE2A_CODES:
        raise ConfigError("Stage 2B 必须保留 Stage 2A 全部 50 只样本且顺序一致")
    if not set(AUTHORIZED_STAGE2A_CODES).isdisjoint(AUTHORIZED_STAGE2B_NEW_CODES):
        raise ConfigError("Stage 2B 新增样本不得与 Stage 2A 样本重叠")
    return cfg
