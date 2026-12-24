"""阶段 3B-38：基金研究判断卡（只读研究沙盒，不依赖用户持仓）。

把 3B-5.5 实用报告中的数据质量、指标证据等级、同类可比性、费率证据与
缺口信息，收敛为一份可被 Agent 直接消费的结构化研究判断：

- 判断只基于历史数据完整性与证据等级，**不基于未来收益预测，不做正式排名**；
- 数据不足时明确输出 insufficient_evidence，不编造结论、不填 0；
- 不输出任何正式买卖指令或交易动作；
- 与用户持仓无关；持仓仅影响个性化风险预警，不影响本判断卡。
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from app import gates as gate_module
from app.database.db import readonly_db_mode
from app.fund.research.practical_report import (
    CONCLUSION_BOUNDARY, build_practical_report,
)
from app.fund.research.quality import (
    LEVEL_A, LEVEL_B, LEVEL_C, LEVEL_D, LEVEL_NA, LEVEL_MEANING,
)

PHASE = "3B-38"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
DECISION_NOTE = (
    "研究沙盒研究判断卡：仅基于历史数据、数据质量与证据等级给出研究判断，"
    "不预测未来收益，不构成任何正式投资建议、交易指令或正式排名依据。"
)

POSTURE_RESEARCH_READY = "research_ready"
POSTURE_CONDITIONAL = "conditional_research"
POSTURE_INSUFFICIENT = "insufficient_evidence"

POSTURE_LABELS = {
    POSTURE_RESEARCH_READY: "可进入常规研究",
    POSTURE_CONDITIONAL: "有条件研究（先核查限制）",
    POSTURE_INSUFFICIENT: "证据不足，暂不下判断",
}

INDICATOR_LABELS = {
    "ret_1m": "近1月收益",
    "ret_3m": "近3月收益",
    "ret_6m": "近6月收益",
    "ret_12m": "近1年收益",
    "ret_36m": "近3年收益",
    "annualized_return": "年化收益",
    "max_drawdown": "最大回撤",
    "daily_volatility": "日波动率",
    "annualized_volatility": "年化波动率",
    "sharpe": "Sharpe",
    "excess_return": "超额收益",
    "peer_comparison": "同类比较",
    "share_cost_comparison": "A/C份额成本比较",
}

# 判断卡展示的核心指标（完整指标仍在 practical_report 中）
CORE_KEYS = (
    "ret_12m", "ret_36m", "annualized_return", "max_drawdown",
    "annualized_volatility", "daily_volatility", "sharpe",
    "excess_return", "peer_comparison", "share_cost_comparison",
)
SUPPORTING_KEYS = (
    "ret_36m", "annualized_return", "sharpe", "excess_return",
    "peer_comparison", "share_cost_comparison",
)


def _fmt_pct(value: Any, digits: int = 2) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "N/A"
    f = float(value)
    if not math.isfinite(f):
        return "N/A"
    return f"{f * 100:.{digits}f}%"


def _cell_summary(key: str, cell: dict[str, Any] | None) -> dict[str, Any]:
    c = cell or {}
    value = c.get("value")
    return {
        "key": key,
        "label": INDICATOR_LABELS.get(key, key),
        "value": value,
        "value_display": _fmt_pct(value) if value is not None else "N/A",
        "status": c.get("status"),
        "quality_level": c.get("quality_level"),
        "evidence": c.get("evidence"),
        "limitation": c.get("limitation"),
        "reason": c.get("reason"),
    }


def _add_flag(flags: list[dict[str, Any]], code: str, severity: str,
              message: str, evidence: str | None = None) -> None:
    if any(f["code"] == code for f in flags):
        return
    flags.append({
        "code": code,
        "severity": severity,
        "message": message,
        "evidence": evidence,
    })


def _build_risk_flags(
    *,
    is_money: bool,
    quality: dict[str, Any],
    indicators: dict[str, dict[str, Any]],
    gaps: dict[str, Any],
    basic: dict[str, Any],
    money_section: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []
    qlevel = quality.get("overall_level")
    comps = quality.get("components") or {}
    series_cell = comps.get("series") or {}
    source_cell = comps.get("source") or {}
    series_level = series_cell.get("quality_level")
    source_level = source_cell.get("quality_level")
    if qlevel == LEVEL_D:
        _add_flag(flags, "data_quality_d", "high",
                  "数据质量总等级为 D，相关结论不应生成",
                  quality.get("level_meaning"))
    elif series_level == LEVEL_D:
        _add_flag(flags, "series_quality_d", "high",
                  "净值/收益序列质量为 D，相关结论不应生成",
                  series_cell.get("reason") or series_cell.get("evidence"))
    elif series_level == LEVEL_C:
        _add_flag(flags, "series_quality_c", "high",
                  "净值/收益序列质量为 C，存在结构性异常或历史过短",
                  series_cell.get("reason") or series_cell.get("evidence"))
    elif series_level == LEVEL_B:
        _add_flag(flags, "series_quality_b", "medium",
                  "净值/收益序列质量为 B，存在缺口或历史长度限制",
                  series_cell.get("reason") or series_cell.get("limitation"))
    if source_level == LEVEL_D:
        _add_flag(flags, "source_missing", "high",
                  "数据来源缺失，无法追溯出处",
                  source_cell.get("reason") or source_cell.get("evidence"))
    elif source_level == LEVEL_C:
        _add_flag(flags, "source_unverified", "medium",
                  "数据来源不属于已审计公开接口",
                  source_cell.get("reason") or source_cell.get("evidence"))
    elif source_level == LEVEL_B:
        _add_flag(flags, "source_third_party", "low",
                  "来源为第三方公开接口，非基金公司原始披露",
                  source_cell.get("limitation") or source_cell.get("evidence"))

    if not is_money:
        ret12 = indicators.get("ret_12m") or {}
        if ret12.get("status") != "ok":
            _add_flag(flags, "ret_12m_unavailable", "high",
                      "近1年收益不可计算，缺少常用研究窗口",
                      ret12.get("reason") or ret12.get("evidence"))
        ret36 = indicators.get("ret_36m") or {}
        if ret36.get("status") != "ok":
            _add_flag(flags, "ret_36m_unavailable", "medium",
                      "近3年收益不可计算，长期窗口证据不足",
                      ret36.get("reason") or ret36.get("evidence"))
        mdd = indicators.get("max_drawdown") or {}
        if mdd.get("status") == "degraded":
            _add_flag(flags, "max_drawdown_degraded", "medium",
                      "最大回撤仅覆盖可观测连续段，可能低估",
                      mdd.get("limitation") or mdd.get("reason"))
        elif mdd.get("status") != "ok":
            _add_flag(flags, "max_drawdown_unavailable", "high",
                      "全区间最大回撤不可计算",
                      mdd.get("reason") or mdd.get("evidence"))
        vol = indicators.get("annualized_volatility") or {}
        daily = indicators.get("daily_volatility") or {}
        if vol.get("status") != "ok":
            if daily.get("status") == "ok":
                _add_flag(flags, "annualized_volatility_blocked", "medium",
                          "年化波动率不可用，仅有日波动率可作有限参考",
                          vol.get("reason") or vol.get("limitation"))
            else:
                _add_flag(flags, "volatility_unavailable", "high",
                          "日波动率与年化波动率均不可计算",
                          vol.get("reason") or vol.get("evidence"))
    else:
        ms = money_section or {}
        s7 = ms.get("seven_day_annual") or {}
        p10 = ms.get("per_10k_yield") or {}
        if s7.get("status") != "ok":
            _add_flag(flags, "seven_day_annual_unavailable", "high",
                      "7日年化不可用，货币基金核心参考指标缺失",
                      s7.get("warning"))
        if p10.get("status") != "ok":
            _add_flag(flags, "per_10k_unavailable", "medium",
                      "每万份收益不可用，累计金额证据不足",
                      p10.get("warning"))

    if int(gaps.get("gap_count_over_threshold") or 0) > 0:
        _add_flag(flags, "nav_gaps", "medium",
                  f"存在 {gaps.get('gap_count_over_threshold')} 处超阈值缺口",
                  f"最大缺口 {gaps.get('max_gap_days')} 天，位置 {gaps.get('max_gap_at')}")
    if gaps.get("quality_flags"):
        _add_flag(flags, "quality_flags", "medium",
                  "数据质量检查存在显式异常标记",
                  str(gaps.get("quality_flags")))

    peer_cell = indicators.get("peer_comparison") or {}
    if peer_cell.get("quality_level") in (LEVEL_C, LEVEL_D):
        _add_flag(flags, "peer_comparison_limited", "low",
                  "同类比较证据不足，不能做有效同类对照（不影响单基金基础研究）",
                  peer_cell.get("reason") or peer_cell.get("evidence"))

    cost_cell = indicators.get("share_cost_comparison") or {}
    if cost_cell.get("quality_level") == LEVEL_D:
        _add_flag(flags, "fee_evidence_incomplete", "medium",
                  "A/C 份额成本证据不完整，不给出份额优劣判断",
                  cost_cell.get("reason") or cost_cell.get("evidence"))
    elif cost_cell.get("quality_level") == LEVEL_C:
        _add_flag(flags, "fee_evidence_partial", "low",
                  "份额成本仅有部分证据，只能条件性对照",
                  cost_cell.get("reason") or cost_cell.get("evidence"))

    if basic.get("lifecycle_status") == "terminated":
        _add_flag(flags, "terminated_fund", "medium",
                  "基金生命周期为 terminated，仅具备历史研究意义",
                  "不作为当前可申购标的分析")

    if quality.get("coverage", {}).get("continuity_verification") == "cannot_verify":
        _add_flag(flags, "continuity_cannot_verify", "low",
                  "无真实净值公布日历，连续性只能标 cannot_verify",
                  "缺口与空值不跨越、不插值")
    return flags


def _decide_posture(
    *, is_money: bool, quality: dict[str, Any],
    indicators: dict[str, dict[str, Any]],
    flags: list[dict[str, Any]], money_section: dict[str, Any] | None,
) -> tuple[str, str]:
    qlevel = quality.get("overall_level")
    if qlevel == LEVEL_D:
        return POSTURE_INSUFFICIENT, "数据质量总等级为 D，不应生成可靠研究结论"

    high = [f for f in flags if f.get("severity") == "high"]
    medium = [f for f in flags if f.get("severity") == "medium"]

    if not is_money:
        ret12 = (indicators.get("ret_12m") or {}).get("status")
        mdd = (indicators.get("max_drawdown") or {}).get("status")
        mdd_available = mdd in ("ok", "degraded")
        if ret12 != "ok" and not mdd_available:
            return (POSTURE_INSUFFICIENT,
                    "近1年收益与最大回撤均不可用，缺少核心研究判断证据")
    else:
        ms = money_section or {}
        s7 = (ms.get("seven_day_annual") or {}).get("status")
        p10 = (ms.get("per_10k_yield") or {}).get("status")
        if s7 != "ok" and p10 != "ok":
            return (POSTURE_INSUFFICIENT,
                    "每万份收益与7日年化均不可用，缺少货币基金核心判断证据")

    if high or medium:
        return (POSTURE_CONDITIONAL,
                f"存在 {len(high)} 项高优先级、{len(medium)} 项中优先级限制需先核查")
    return POSTURE_RESEARCH_READY, "数据质量与核心指标证据达到常规研究条件"


def _confidence(posture: str, quality: dict[str, Any],
                flags: list[dict[str, Any]]) -> tuple[str, str]:
    qlevel = quality.get("overall_level")
    high = [f for f in flags if f.get("severity") == "high"]
    if posture == POSTURE_RESEARCH_READY:
        if qlevel == LEVEL_A:
            return "high", "数据质量与核心指标证据均达到常规研究条件"
        return ("medium",
                f"核心证据齐备，但总体数据质量 {qlevel}"
                f"（{quality.get('level_meaning') or qlevel}）限制置信度上限")
    if posture == POSTURE_CONDITIONAL and qlevel in (LEVEL_A, LEVEL_B) and not high:
        return "medium", "数据质量可用但存在明确限制，判断置信度中等"
    return "low", "存在关键限制或核心证据不足，判断置信度低"


def _confidence_components(
    *, is_money: bool, quality: dict[str, Any],
    indicators: dict[str, dict[str, Any]], indicator_meta: dict[str, Any],
    flags: list[dict[str, Any]], money_section: dict[str, Any] | None,
) -> dict[str, Any]:
    comps = quality.get("components") or {}
    series = comps.get("series") or {}
    source = comps.get("source") or {}
    if is_money:
        ms = money_section or {}
        core_checks = {
            "seven_day_annual_ok":
                (ms.get("seven_day_annual") or {}).get("status") == "ok",
            "per_10k_yield_ok":
                (ms.get("per_10k_yield") or {}).get("status") == "ok",
        }
    else:
        core_checks = {
            "ret_12m_ok": (indicators.get("ret_12m") or {}).get("status") == "ok",
            "max_drawdown_available": (indicators.get("max_drawdown") or {}).get(
                "status") in ("ok", "degraded"),
            "annualized_volatility_ok":
                (indicators.get("annualized_volatility") or {}).get("status") == "ok",
        }
    return {
        "overall_quality_level": quality.get("overall_level"),
        "series_quality_level": series.get("quality_level"),
        "source_quality_level": source.get("quality_level"),
        "core_evidence_checks": core_checks,
        "core_evidence_all_ok": all(core_checks.values()),
        "high_severity_flag_count": sum(
            1 for f in flags if f.get("severity") == "high"),
        "medium_severity_flag_count": sum(
            1 for f in flags if f.get("severity") == "medium"),
        "computable_indicators": indicator_meta.get("computable_count"),
        "not_computable_indicators": indicator_meta.get("not_computable_count"),
        "not_applicable_indicators": indicator_meta.get("not_applicable_count"),
        "calibration_rule": (
            "high=总体数据质量 A 且无高/中优先级限制；"
            "medium=核心证据齐备但存在来源/数据限制；"
            "low=核心证据不足或存在高优先级限制"),
    }


def _key_reasons(
    *, is_money: bool, quality: dict[str, Any],
    indicators: dict[str, dict[str, Any]],
    peer: dict[str, Any], cost: dict[str, Any],
    basic: dict[str, Any], money_section: dict[str, Any] | None,
) -> list[str]:
    reasons: list[str] = []
    cov = quality.get("coverage") or {}
    qlevel = quality.get("overall_level")
    reasons.append(
        f"数据质量总等级 {qlevel}（{quality.get('level_meaning') or LEVEL_MEANING.get(qlevel)}）："
        f"{cov.get('rows', 0)} 条记录，覆盖 {cov.get('date_min')} ~ {cov.get('date_max')}，"
        f"超阈值缺口 {cov.get('gap_count_over_threshold', 0)} 处")

    if not is_money:
        for key in ("ret_12m", "ret_36m", "annualized_return",
                    "max_drawdown", "annualized_volatility", "daily_volatility"):
            cell = indicators.get(key) or {}
            if cell.get("status") == "ok" and cell.get("value") is not None:
                reasons.append(
                    f"{INDICATOR_LABELS.get(key, key)} {_fmt_pct(cell.get('value'))}"
                    f"（证据等级 {cell.get('quality_level')}，状态 ok；仅描述性历史观察）")
            elif cell.get("status") == "degraded":
                reasons.append(
                    f"{INDICATOR_LABELS.get(key, key)} {_fmt_pct(cell.get('value'))}"
                    f"（证据等级 {cell.get('quality_level')}，状态 degraded，可能低估）")
    else:
        ms = money_section or {}
        s7 = ms.get("seven_day_annual") or {}
        p10 = ms.get("per_10k_yield") or {}
        if s7.get("status") == "ok":
            reasons.append(
                f"7日年化最新 {s7.get('latest')}%（{s7.get('latest_date')}），"
                f"区间 {s7.get('min')}% ~ {s7.get('max')}%，属参考值不是已实现收益")
        if p10.get("status") == "ok":
            reasons.append(
                f"累计万份收益 {p10.get('cumulative_per_10k')} 元/万份，"
                "是金额累加，不是收益率")

    peer_cell = indicators.get("peer_comparison") or {}
    reasons.append(
        f"同类比较证据等级 {peer_cell.get('quality_level')}"
        f"（状态 {peer_cell.get('status')}）："
        f"{peer_cell.get('reason') or peer_cell.get('limitation') or '仅可作描述性对照'}")
    cost_cell = indicators.get("share_cost_comparison") or {}
    reasons.append(
        f"A/C 份额成本证据等级 {cost_cell.get('quality_level')}"
        f"（状态 {cost_cell.get('status')}）："
        f"{cost_cell.get('reason') or cost_cell.get('limitation') or '仅可作条件性费用对照'}")
    if basic.get("lifecycle_status") == "terminated":
        reasons.append("生命周期状态为 terminated，当前分析仅限历史研究")
    return reasons


def _what_would_change(
    *, is_money: bool, quality: dict[str, Any],
    indicators: dict[str, dict[str, Any]], flags: list[dict[str, Any]],
    money_section: dict[str, Any] | None,
) -> list[str]:
    out: list[str] = []
    codes = {f["code"] for f in flags}
    if "nav_gaps" in codes or "quality_flags" in codes:
        out.append("修复超阈值缺口、空值、重复或非正净值后重新评估质量等级与指标")
    if quality.get("overall_level") in (LEVEL_B, LEVEL_C, LEVEL_D):
        out.append("补充历史净值/收益记录、延长覆盖区间后重新计算数据质量总等级")
    if not is_money:
        if "ret_12m_unavailable" in codes:
            out.append("补齐近1年窗口净值数据后可形成常规收益观察")
        if "ret_36m_unavailable" in codes:
            out.append("补齐近3年窗口净值数据后可形成长期窗口观察")
        if "max_drawdown_degraded" in codes or "max_drawdown_unavailable" in codes:
            out.append("修复连续序列后可重新计算全区间最大回撤")
        if "annualized_volatility_blocked" in codes or "volatility_unavailable" in codes:
            out.append("补齐连续序列满足年化条件后可重新计算年化波动率")
    else:
        ms = money_section or {}
        if (ms.get("seven_day_annual") or {}).get("status") != "ok":
            out.append("补齐货币基金7日年化序列后可形成核心参考指标")
        if (ms.get("per_10k_yield") or {}).get("status") != "ok":
            out.append("补齐每万份收益记录后可形成累计金额证据")
    if "peer_comparison_limited" in codes:
        out.append("同类组达到至少 5 个可验证本体后，可补充描述性同类对照（仍不做正式排名）")
    if "fee_evidence_incomplete" in codes or "fee_evidence_partial" in codes:
        out.append("补齐申购/赎回阶梯、持有期口径与费率生效日后，可做条件性费用对照")
    if (indicators.get("excess_return") or {}).get("status") != "computable":
        out.append("补充可验证基准收益序列后可计算超额收益与信息比率")
    if (indicators.get("sharpe") or {}).get("status") != "ok":
        out.append("补充可靠无风险利率序列后可计算 Sharpe")
    out.append("如后续出现新的数据缺口、费率证据或官方合同/招募书披露，需重新运行判断")
    # 去重保序
    seen: set[str] = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def build_decision_brief(code: str, db_path: Path | None = None, *,
                         universe: list[dict] | None = None) -> dict[str, Any]:
    """生成单基金研究判断卡（只读；不依赖用户持仓）。"""
    gates = gate_module.report_gate_dict()
    base: dict[str, Any] = {
        "phase": PHASE,
        "query": code,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": DECISION_NOTE,
        "gates": gates,
    }
    if not isinstance(code, str) or not code.isdigit() or len(code) != 6:
        return {**base, "status": "invalid_code",
                "reason": "基金代码必须是六位数字", "decision": None}

    with readonly_db_mode():
        practical = build_practical_report(code, db_path, universe=universe)
    if practical.get("status") != "found":
        return {**base, "status": practical.get("status"),
                "reason": practical.get("reason"), "decision": None}

    basic = practical["1_basic_info"]
    classification = practical["2_product_classification"]
    quality = practical["4_data_quality_level"]
    indicators = practical["5_indicator_grades"]["indicators"]
    indicator_meta = practical["5_indicator_grades"]
    gaps = practical["6_gaps_and_anomalies"]
    peer = practical["8_peer_comparability"]
    cost = practical["9_share_cost_evidence"]
    not_comp = practical["10_not_computable"]
    conclusions = practical["11_conclusions"]
    limitations = practical["12_limitations"]
    is_money = bool(classification.get("is_money_fund"))
    money_section = practical["7_return_risk"] if is_money else None

    flags = _build_risk_flags(
        is_money=is_money, quality=quality, indicators=indicators,
        gaps=gaps, basic=basic, money_section=money_section)
    posture, posture_reason = _decide_posture(
        is_money=is_money, quality=quality, indicators=indicators,
        flags=flags, money_section=money_section)
    confidence, confidence_basis = _confidence(
        posture, quality, flags)
    confidence_components = _confidence_components(
        is_money=is_money, quality=quality, indicators=indicators,
        indicator_meta=indicator_meta, flags=flags, money_section=money_section)
    reasons = _key_reasons(
        is_money=is_money, quality=quality, indicators=indicators,
        peer=peer, cost=cost, basic=basic, money_section=money_section)
    changes = _what_would_change(
        is_money=is_money, quality=quality, indicators=indicators,
        flags=flags, money_section=money_section)

    missing_core: list[str] = []
    missing_supporting: list[str] = []
    for key, cell in indicators.items():
        if cell.get("quality_level") == LEVEL_NA or cell.get("value") is not None:
            continue
        if not is_money and key in ("ret_12m", "max_drawdown",
                                    "annualized_volatility", "daily_volatility"):
            missing_core.append(key)
        elif key in SUPPORTING_KEYS:
            missing_supporting.append(key)
    if is_money:
        ms = money_section or {}
        if (ms.get("seven_day_annual") or {}).get("status") != "ok":
            missing_core.append("seven_day_annual")
        if (ms.get("per_10k_yield") or {}).get("status") != "ok":
            missing_core.append("per_10k_yield")

    high_count = sum(1 for f in flags if f["severity"] == "high")
    medium_count = sum(1 for f in flags if f["severity"] == "medium")
    low_count = sum(1 for f in flags if f["severity"] == "low")
    verdict_templates = {
        POSTURE_RESEARCH_READY: (
            "当前数据质量与核心证据达到常规描述性研究条件；"
            "结论仅限历史数据与证据边界，不能推导未来收益或形成正式排名。"),
        POSTURE_CONDITIONAL: (
            "可以开展有条件研究，但存在需先核查的限制；"
            "限制解除前判断置信度受限，不能把描述性证据当作确定性结论。"),
        POSTURE_INSUFFICIENT: (
            "关键数据或核心指标不足，当前不适合形成可靠研究判断；"
            "应先补齐数据后重新评估。"),
    }

    core_metric_keys = (
        ("peer_comparison", "share_cost_comparison") if is_money else CORE_KEYS
    )
    core_metrics = {
        k: _cell_summary(k, indicators.get(k))
        for k in core_metric_keys if k in indicators
    }
    decision = {
        "posture": posture,
        "posture_label": POSTURE_LABELS[posture],
        "posture_reason": posture_reason,
        "verdict": verdict_templates[posture],
        "confidence": confidence,
        "confidence_basis": confidence_basis,
        "confidence_components": confidence_components,
        "key_reasons": reasons,
        "risk_flags": flags,
        "flag_counts": {
            "high": high_count, "medium": medium_count, "low": low_count,
        },
        "what_would_change_judgment": changes,
        "boundary": CONCLUSION_BOUNDARY,
    }

    return {
        **base,
        "status": "found",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "decision": decision,
        "basic_info": {
            "fund_code": basic.get("fund_code"),
            "fund_name": basic.get("fund_name"),
            "share_code": basic.get("share_code"),
            "share_name": basic.get("share_name"),
            "fund_company": basic.get("fund_company"),
            "established_date": basic.get("established_date"),
            "benchmark": basic.get("benchmark"),
            "tracking_index": basic.get("tracking_index"),
            "lifecycle_status": basic.get("lifecycle_status"),
            "product_class": classification.get("product_class"),
            "investment_subtype": classification.get("investment_subtype"),
            "is_money_fund": is_money,
            "peer_group": classification.get("peer_group"),
        },
        "data_quality": {
            "overall_level": quality.get("overall_level"),
            "level_meaning": quality.get("level_meaning"),
            "coverage": quality.get("coverage"),
            "weakest_indicator_level":
                practical["5_indicator_grades_summary"].get("weakest_indicator_level"),
            "level_counts": indicator_meta.get("level_counts"),
            "computable_count": indicator_meta.get("computable_count"),
            "not_applicable_count": indicator_meta.get("not_applicable_count"),
            "not_computable_count": indicator_meta.get("not_computable_count"),
        },
        "core_metrics": core_metrics,
        "money_metrics": money_section,
        "data_gaps": {
            "quality_flags": gaps.get("quality_flags"),
            "max_gap_days": gaps.get("max_gap_days"),
            "max_gap_at": gaps.get("max_gap_at"),
            "gap_count_over_threshold": gaps.get("gap_count_over_threshold"),
            "null_unit_nav": gaps.get("null_unit_nav"),
            "null_acc_nav": gaps.get("null_acc_nav"),
            "duplicate_dates": gaps.get("duplicate_dates"),
            "nonpositive_unit_nav": gaps.get("nonpositive_unit_nav"),
            "continuity_verification": gaps.get("continuity_verification"),
            "not_computable": {
                k: {"status": v.get("status"), "reason": v.get("reason")}
                for k, v in (not_comp.get("items") or {}).items()
            },
            "missing_core_indicators": missing_core,
            "missing_supporting_indicators": missing_supporting,
        },
        "peer_context": {
            "peer_group": peer.get("peer_group"),
            "grade": peer.get("grade"),
            "cross_group_comparison_allowed": False,
            "ranking_generated": False,
        },
        "share_cost": {
            "grade": cost.get("grade"),
            "reason": cost.get("reason"),
            "buy_sell_conclusion": None,
        },
        "facts": conclusions.get("facts_supported_by_data") or [],
        "conditional_judgements": conclusions.get("conditional_descriptive_judgements") or [],
        "cannot_prove_yet": conclusions.get("cannot_prove_yet") or [],
        "limitations": limitations.get("report_limitations") or [],
        "source_report_phase": practical.get("phase"),
    }


def render_decision_brief_markdown(doc: dict[str, Any]) -> str:
    """把研究判断卡渲染为 Markdown（字段与 JSON 一一对应）。"""
    if doc.get("status") != "found":
        return (
            f"# 基金研究判断卡 {doc.get('query')}\n\n"
            f"状态：`{doc.get('status')}`\n\n原因：{doc.get('reason')}\n\n"
            f"> {doc.get('notice')}\n")
    b = doc["basic_info"]
    d = doc["decision"]
    L: list[str] = []
    L.append(f"# 基金研究判断卡：{b.get('fund_name')}（{b.get('share_code')}）")
    L.append("")
    L.append(f"> 生成时间 {doc.get('generated_at')}　阶段 {doc.get('phase')}")
    L.append(f"> {doc.get('notice')}")
    L.append("")
    L.append("## 1. 研究判断")
    L.append("")
    L.append(f"- 判断：**{d.get('posture_label')}**（`{d.get('posture')}`）")
    L.append(f"- 置信度：**{d.get('confidence')}**（{d.get('confidence_basis')}）")
    L.append(f"- 说明：{d.get('verdict')}")
    L.append(f"- 限制数量：高 {d['flag_counts']['high']} / "
             f"中 {d['flag_counts']['medium']} / 低 {d['flag_counts']['low']}")
    L.append("")
    L.append("### 1.1 关键理由")
    L.append("")
    for x in d.get("key_reasons") or []:
        L.append(f"- {x}")
    L.append("")
    L.append("## 2. 风险与限制")
    L.append("")
    flags = d.get("risk_flags") or []
    if flags:
        L.append("| 级别 | 代码 | 说明 | 证据 |")
        L.append("| --- | --- | --- | --- |")
        for f in flags:
            L.append(f"| {f.get('severity')} | `{f.get('code')}` | "
                     f"{f.get('message')} | {f.get('evidence') or '—'} |")
    else:
        L.append("- 当前未触发额外风险标记。")
    L.append("")
    L.append("## 3. 核心指标证据")
    L.append("")
    L.append("| 指标 | 值 | 状态 | 证据等级 | 限制/原因 |")
    L.append("| --- | --- | --- | --- | --- |")
    for key, c in (doc.get("core_metrics") or {}).items():
        L.append(f"| {c.get('label')} | {c.get('value_display')} | "
                 f"`{c.get('status')}` | **{c.get('quality_level')}** | "
                 f"{c.get('limitation') or c.get('reason') or '—'} |")
    L.append("")
    if doc.get("money_metrics"):
        mm = doc["money_metrics"]
        L.append("**货币基金独立口径**")
        L.append("")
        L.append(f"- 每万份收益：状态 `{(mm.get('per_10k_yield') or {}).get('status')}`，"
                 f"累计 {(mm.get('per_10k_yield') or {}).get('cumulative_per_10k')} 元/万份")
        L.append(f"- 7日年化：最新 {(mm.get('seven_day_annual') or {}).get('latest')}%，"
                 f"日期 {(mm.get('seven_day_annual') or {}).get('latest_date')}")
        L.append("")
    L.append("## 4. 数据缺口与不可计算项")
    L.append("")
    g = doc.get("data_gaps") or {}
    L.append(f"- 超阈值缺口：{g.get('gap_count_over_threshold')} 处；"
             f"最大缺口 {g.get('max_gap_days')} 天（{g.get('max_gap_at')}）")
    L.append(f"- 空值：单位净值 {g.get('null_unit_nav')} / "
             f"累计净值 {g.get('null_acc_nav')}；重复日期 {g.get('duplicate_dates')}；"
             f"非正净值 {g.get('nonpositive_unit_nav')}")
    L.append(f"- 连续性验证：`{g.get('continuity_verification')}`")
    missing_core = g.get("missing_core_indicators") or []
    missing_sup = g.get("missing_supporting_indicators") or []
    L.append(f"- 缺失核心指标：{', '.join(missing_core) or '无'}")
    L.append(f"- 缺失辅助指标：{', '.join(missing_sup) or '无'}")
    for key, info in (g.get("not_computable") or {}).items():
        L.append(f"- `{key}`：状态 `{info.get('status')}`；原因 {info.get('reason') or '—'}")
    L.append("")
    L.append("## 5. 什么条件下判断会改变")
    L.append("")
    for x in d.get("what_would_change_judgment") or []:
        L.append(f"- {x}")
    L.append("")
    L.append("## 6. 结论边界")
    L.append("")
    bd = d.get("boundary") or {}
    L.append(f"- 可用于：{bd.get('can_be_used_as')}")
    for x in bd.get("cannot_be_used_as") or []:
        L.append(f"- 不可用于：{x}")
    L.append("")
    for x in doc.get("limitations") or []:
        L.append(f"- {x}")
    L.append("")
    return "\n".join(L)


def decision_to_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2, default=str)
