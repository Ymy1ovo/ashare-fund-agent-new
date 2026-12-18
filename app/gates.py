"""业务门禁唯一事实来源与运行时强制执行（3B-9.23）。

三项业务门禁只能从这里读取：
- ``ready_for_backtest``
- ``ready_for_formal_ranking``
- ``benchmark_fully_reproducible``

默认（无注入 provider）为已知关闭状态。门禁读取失败、缺字段或非布尔值
一律 fail closed（状态 ``unknown``、全部按 False 处理），绝不把未知解释为 True。
测试/受控调用可通过 ``gate_provider_override`` 注入 provider；生产入口默认
不注入。本模块不打开任何门禁——打开必须通过修改此处明确的静态策略并审计。
"""
from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

GATE_KEYS = (
    "ready_for_backtest",
    "ready_for_formal_ranking",
    "benchmark_fully_reproducible",
)
GATE_VERSION = "3B-9.23.v1"

_PROVIDER_LOCK = threading.Lock()
_PROVIDER: Any = None


class GateBlockedError(RuntimeError):
    """门禁未开放（含未知/读取失败）时阻断正式执行。"""

    def __init__(self, message: str, *, gate_state: dict,
                 blocked_gates: list[str], required_gates: list[str],
                 purpose: str = "") -> None:
        super().__init__(message)
        self.gate_state = dict(gate_state)
        self.blocked_gates = list(blocked_gates)
        self.required_gates = list(required_gates)
        self.purpose = purpose

    def as_dict(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "blocked_gates": list(self.blocked_gates),
            "required_gates": list(self.required_gates),
            "purpose": self.purpose,
            "gate_state": dict(self.gate_state),
        }


def _static_closed_provider() -> dict[str, bool]:
    return {key: False for key in GATE_KEYS}


def set_gate_provider(provider: Any):
    """设置进程级门禁 provider（测试/受控注入）；返回旧值 token 供恢复。

    使用模块级存储而非 ContextVar：验证锁测试会在子线程中进入公开入口，
    ContextVar 不会跨线程传播，会导致显式注入失效。默认 None = 静态关闭。
    """
    global _PROVIDER
    with _PROVIDER_LOCK:
        previous = _PROVIDER
        _PROVIDER = provider
        return previous


def reset_gate_provider(token) -> None:
    global _PROVIDER
    with _PROVIDER_LOCK:
        _PROVIDER = token


def _current_provider() -> Any:
    with _PROVIDER_LOCK:
        return _PROVIDER


@contextmanager
def gate_provider_override(provider: Any):
    token = set_gate_provider(provider)
    try:
        yield
    finally:
        reset_gate_provider(token)


def _fail_closed(source: str, error: str | None = None,
                 incomplete: list[str] | None = None) -> dict[str, Any]:
    return {
        "ready_for_backtest": False,
        "ready_for_formal_ranking": False,
        "benchmark_fully_reproducible": False,
        "status": "unknown",
        "source": source,
        "gate_version": GATE_VERSION,
        "incomplete_keys": list(incomplete or []),
        "error": error,
    }


def get_gate_state(provider: Any = None) -> dict[str, Any]:
    """读取当前门禁状态（唯一事实入口）；未知/失败时 fail closed。"""
    chosen = provider if provider is not None else _current_provider()
    source = "injected_provider" if chosen is not None else "static_closed"
    if chosen is None:
        raw: Any = _static_closed_provider()
    else:
        try:
            raw = chosen() if callable(chosen) else chosen
        except Exception as exc:  # noqa: BLE001 - 门禁读取失败必须 fail closed
            return _fail_closed(source, error=f"{type(exc).__name__}: {exc}",
                                incomplete=list(GATE_KEYS))
    if not isinstance(raw, Mapping):
        return _fail_closed(source, error="gate_provider_returned_non_mapping",
                            incomplete=list(GATE_KEYS))
    incomplete = [key for key in GATE_KEYS
                  if key not in raw or not isinstance(raw.get(key), bool)]
    if incomplete:
        # 任一必需门禁缺失/非布尔都视为状态未知：全部按 False 处理，
        # 不保留局部 True，避免被误读为“部分已知即开放”。
        return _fail_closed(source, error="incomplete_or_non_boolean_gate_state",
                            incomplete=incomplete)
    state: dict[str, Any] = {key: raw.get(key) is True for key in GATE_KEYS}
    state.update({
        "status": "ok" if not incomplete else "unknown",
        "source": source,
        "gate_version": GATE_VERSION,
        "incomplete_keys": incomplete,
        "error": None if not incomplete else "incomplete_or_non_boolean_gate_state",
    })
    return state


def gate_snapshot(provider: Any = None) -> dict[str, Any]:
    """带检查时间的门禁快照（用于执行结果/审计追溯）。"""
    state = get_gate_state(provider)
    state = dict(state)
    state["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return state


def _blocked_reasons(state: Mapping[str, Any], required: Iterable[str]) -> list[str]:
    reasons = []
    for key in required:
        if state.get("status") != "ok":
            reasons.append(f"{key}: gate_state_unknown")
        elif state.get(key) is not True:
            reasons.append(f"{key}: gate_closed")
    return reasons


def require_gate(key: str, *, purpose: str = "",
                 provider: Any = None) -> dict[str, Any]:
    """要求单个门禁已开放；未开放/未知时抛 GateBlockedError。"""
    return require_gates([key], purpose=purpose, provider=provider)


def require_gates(keys: Iterable[str], *, purpose: str = "",
                 provider: Any = None) -> dict[str, Any]:
    required = list(keys)
    for key in required:
        if key not in GATE_KEYS:
            raise ValueError(f"未知门禁键：{key}")
    state = get_gate_state(provider)
    blocked = [key for key in required
               if state.get("status") != "ok" or state.get(key) is not True]
    if blocked:
        reasons = _blocked_reasons(state, blocked)
        label = purpose or "正式执行"
        raise GateBlockedError(
            f"{label}被业务门禁阻断（{'; '.join(reasons)}）；"
            "当前只能作为明确标记的研究沙盒结果，不得输出正式回测/估值/排名结论。",
            gate_state=state, blocked_gates=blocked,
            required_gates=required, purpose=purpose)
    return state


def gate_block_payload(state: Mapping[str, Any],
                       required_gates: Iterable[str]) -> dict[str, Any]:
    required = list(required_gates)
    blocked = [key for key in required
               if state.get("status") != "ok" or state.get(key) is not True]
    return {
        "blocked_gates": blocked,
        "required_gates": required,
        "block_reasons": _blocked_reasons(state, blocked),
        "gate_state": dict(state),
    }


def assess_historical_run(summary: Mapping[str, Any] | None, *,
                          provider: Any = None,
                          required_gates: Iterable[str] = ("ready_for_backtest",),
                          ) -> dict[str, Any]:
    """历史兼容评估：保留旧会计字段，但当前正式有效性必须重新按门禁判断。

    历史正式口径按既有严格双字段规则（accounting_basis=formal_receivable
    且 formal_valuation 为 True/可由正式口径证明）识别；当前有效还必须
    当前门禁全部开放。历史字段缺失一律不可正式。
    """
    if not isinstance(summary, Mapping):
        summary = {}
    basis_raw = summary.get("accounting_basis")
    basis = basis_raw if isinstance(basis_raw, str) and basis_raw else "unknown_legacy"
    formal_raw = summary.get("formal_valuation")
    # 与历史 API 兼容字段一致：显式 bool 优先，否则由正式会计口径证明。
    historical_formal = formal_raw if isinstance(formal_raw, bool) else (
        basis == "formal_receivable")
    historical_is_formal = bool(
        basis == "formal_receivable" and historical_formal is True)
    state = get_gate_state(provider)
    required = list(required_gates)
    block = gate_block_payload(state, required)
    current_valid = bool(historical_is_formal and not block["blocked_gates"])
    if current_valid:
        formal_status = "current_formal_valid"
    elif historical_is_formal:
        formal_status = "historical_formal_but_current_gate_closed"
    else:
        formal_status = "not_formal"
    return {
        "historical_accounting_basis": basis,
        "historical_formal_valuation": historical_formal,
        "historical_is_formal_run": historical_is_formal,
        "current_gates": state,
        "current_formal_valid": current_valid,
        "effective_formal_valuation": current_valid,
        "formal_status": formal_status,
        "required_gates": required,
        "blocked_gates": block["blocked_gates"],
        "block_reasons": block["block_reasons"],
        "formal_block_reasons": block["blocked_gates"],
    }


def gate_state_json(state: Mapping[str, Any]) -> str:
    return json.dumps(dict(state), ensure_ascii=False, sort_keys=True, default=str)


def report_gate_dict(extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """报告/序列化用的当前门禁字典（唯一来源 + 状态元信息）。

    每次调用都重新读取当前状态，不在模块导入时冻结。
    """
    state = get_gate_state()
    out: dict[str, Any] = {key: state[key] for key in GATE_KEYS}
    out.update({
        "status": state["status"],
        "source": state["source"],
        "gate_version": state["gate_version"],
        "incomplete_keys": list(state["incomplete_keys"]),
    })
    if extra:
        out.update(dict(extra))
    return out
