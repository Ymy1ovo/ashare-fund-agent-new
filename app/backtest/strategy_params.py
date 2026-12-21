"""策略参数快照与指纹（3B-9.25）。

参数必须从实际策略对象提取并进入 input_hash；无法提取/保持的策略标记为
不可证明（unprovable），不得默认空字典冒充完整。治理字段（execution_mode、
门禁状态）不属于经济参数，不进入参数哈希（沿用 3B-9.23 独立记录原则）。
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

STRATEGY_PARAMS_SCHEMA_VERSION = "strategy-params-v1"
SUPPORTED_STRATEGY_PARAMS_SCHEMAS = {STRATEGY_PARAMS_SCHEMA_VERSION}
PROOF_PROVEN = "proven"
PROOF_UNPROVABLE = "unprovable"


def canonical_params_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)


def strategy_params_hash(snapshot: dict) -> str:
    payload = {
        "strategy_name": snapshot.get("strategy_name"),
        "strategy_version": snapshot.get("strategy_version"),
        "schema_version": snapshot.get("schema_version"),
        "params": snapshot.get("params") or {},
    }
    return hashlib.sha256(canonical_params_json(payload).encode("utf-8")).hexdigest()


def strategy_parameter_snapshot(strategy) -> dict:
    """从实际策略对象提取规范化参数快照（不读手动填写的 config.strategy_params）。"""
    name = getattr(strategy, "name", None)
    version = getattr(strategy, "version", None)
    params: dict[str, Any] = {}
    missing: list[str] = []
    proof = PROOF_PROVEN
    if name == "ma_trend":
        try:
            ma_window = int(getattr(strategy, "ma_window"))
            if ma_window < 2:
                raise ValueError("ma_window 必须 >= 2")
            codes = getattr(strategy, "codes", None)
            params = {
                "ma_window": ma_window,
                "codes": sorted(str(c) for c in codes) if codes is not None else None,
            }
        except Exception:
            proof = PROOF_UNPROVABLE
            missing.append("ma_window")
            params = {}
    elif name == "buy_and_hold":
        weights = getattr(strategy, "weights", None)
        if isinstance(weights, dict) and all(
                isinstance(v, (int, float)) and math.isfinite(float(v)) and float(v) >= 0
                for v in weights.values()):
            params = {"weights": {str(k): float(weights[k])
                                  for k in sorted(weights, key=lambda x: str(x))}}
        else:
            proof = PROOF_UNPROVABLE
            missing.append("weights")
            params = {}
    else:
        # 未知策略不提取任意对象属性：运行期可变状态（如调用记录）会破坏
        # 哈希确定性，且无法证明其完整性。只标记不可证明，参数留空。
        proof = PROOF_UNPROVABLE
        missing.append("strategy_params_extraction")
        params = {}
    return {
        "strategy_name": name,
        "strategy_version": version,
        "schema_version": STRATEGY_PARAMS_SCHEMA_VERSION,
        "params": params,
        "proof_status": proof,
        "missing_params": missing,
    }


def verify_strategy_snapshot(snapshot, expected_hash=None,
                             ) -> tuple[bool, list[str]]:
    """校验快照 schema/可证明性/哈希；返回 (ok, 原因列表)。

    3B-9.25.1：存储哈希必须存在且为非空字符串并与重算结果一致；
    缺失（None/空/非字符串）与不匹配（值错误）分别报告，绝不跳过比较。
    """
    reasons: list[str] = []
    if not isinstance(snapshot, dict) or not snapshot:
        return False, ["strategy_params_snapshot missing"]
    schema = snapshot.get("schema_version")
    if schema not in SUPPORTED_STRATEGY_PARAMS_SCHEMAS:
        reasons.append(f"unsupported strategy params schema: {schema!r}")
    if snapshot.get("proof_status") != PROOF_PROVEN:
        reasons.append(
            f"strategy params unprovable: missing={snapshot.get('missing_params')}")
    if not isinstance(expected_hash, str) or not expected_hash.strip():
        reasons.append("strategy params hash missing")
    elif strategy_params_hash(snapshot) != expected_hash:
        reasons.append("strategy params hash mismatch")
    return (not reasons), reasons
