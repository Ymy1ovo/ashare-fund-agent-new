"""阶段 3B-22：用户参数配置（独立文件存储，只读研究沙盒）。

- 配置只写入调用方指定的用户配置目录（current.json + 只追加 history.jsonl），
  不写入正式数据库 data/fund_agent.db；
- 所有参数构造期校验，未知键/非法值/损坏文件一律 fail-closed；
- 所有输出显式携带 research_only=True / is_formal_advice=False。
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from app.fund_research_workbench.data_access_ro import WorkbenchDataError

PHASE = "3B-22"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
VALID_RISK_PREFERENCES = ("conservative", "balanced", "aggressive")
USER_CONFIG_NOTE = (
    "用户参数配置仅用于研究沙盒中的筛选/风险预警默认阈值，不构成任何正式投资建议；"
    "配置独立存储，不写入正式数据库。"
)
_CODE_RE = re.compile(r"^[0-9]{6}$")
_FIELDS = (
    "risk_preference", "investment_horizon_years", "max_acceptable_drawdown",
    "watchlist", "max_single_fund_weight", "max_top3_weight", "max_cash_weight",
    "max_drawdown_warn", "max_volatility_warn", "max_stale_days",
    "deviation_tolerance", "note",
)


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        raise WorkbenchDataError(f"{label} 必须为有限数值: {value!r}")
    return float(value)


def _normalize_watchlist(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise WorkbenchDataError(f"watchlist 必须是基金代码列表: {value!r}")
    out: list[str] = []
    for raw in value:
        if not isinstance(raw, str) or not _CODE_RE.match(raw.strip()):
            raise WorkbenchDataError(f"watchlist 含非法 6 位基金代码: {raw!r}")
        code = raw.strip()
        if code in out:
            raise WorkbenchDataError(f"watchlist 含重复基金代码: {code}")
        out.append(code)
    return tuple(out)


@dataclass(frozen=True)
class UserConfig:
    """用户研究参数（默认值为研究假设，全部显式校验）。"""

    risk_preference: str = "balanced"
    investment_horizon_years: float = 3.0
    max_acceptable_drawdown: float = 0.20
    watchlist: tuple[str, ...] = ()
    max_single_fund_weight: float = 0.40
    max_top3_weight: float = 0.70
    max_cash_weight: float = 1.0
    max_drawdown_warn: float = 0.20
    max_volatility_warn: float = 0.30
    max_stale_days: int = 7
    deviation_tolerance: float = 0.05
    note: str = ""
    research_only: bool = RESEARCH_ONLY
    is_formal_advice: bool = IS_FORMAL_ADVICE

    def __post_init__(self) -> None:
        if self.risk_preference not in VALID_RISK_PREFERENCES:
            raise WorkbenchDataError(
                f"risk_preference 仅支持 {VALID_RISK_PREFERENCES}: {self.risk_preference!r}")
        horizon = _finite(self.investment_horizon_years, "investment_horizon_years")
        if horizon <= 0 or horizon > 50:
            raise WorkbenchDataError(
                f"investment_horizon_years 必须在 (0, 50] 内: {self.investment_horizon_years!r}")
        for name, value, lo, hi in (
                ("max_acceptable_drawdown", self.max_acceptable_drawdown, 0.0, 1.0),
                ("max_single_fund_weight", self.max_single_fund_weight, 0.0, 1.0),
                ("max_top3_weight", self.max_top3_weight, 0.0, 1.0),
                ("max_cash_weight", self.max_cash_weight, -1e-9, 1.0),
                ("max_drawdown_warn", self.max_drawdown_warn, 0.0, 1.0),
                ("max_volatility_warn", self.max_volatility_warn, 0.0, 2.0),
                ("deviation_tolerance", self.deviation_tolerance, 0.0, 1.0)):
            v = _finite(value, name)
            if v <= lo or v > hi:
                raise WorkbenchDataError(f"{name} 必须在 ({lo}, {hi}] 内: {value!r}")
        if isinstance(self.max_stale_days, bool) or not isinstance(self.max_stale_days, int) \
                or self.max_stale_days < 0:
            raise WorkbenchDataError(
                f"max_stale_days 必须是非负整数: {self.max_stale_days!r}")
        if self.research_only is not True or self.is_formal_advice is not False:
            raise WorkbenchDataError("用户配置研究沙盒标识非法（research_only/is_formal_advice）")
        if not isinstance(self.note, str):
            raise WorkbenchDataError(f"note 必须是字符串: {self.note!r}")
        object.__setattr__(self, "investment_horizon_years", horizon)
        object.__setattr__(self, "watchlist", _normalize_watchlist(self.watchlist))

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk_preference": self.risk_preference,
            "investment_horizon_years": self.investment_horizon_years,
            "max_acceptable_drawdown": self.max_acceptable_drawdown,
            "watchlist": list(self.watchlist),
            "max_single_fund_weight": self.max_single_fund_weight,
            "max_top3_weight": self.max_top3_weight,
            "max_cash_weight": self.max_cash_weight,
            "max_drawdown_warn": self.max_drawdown_warn,
            "max_volatility_warn": self.max_volatility_warn,
            "max_stale_days": self.max_stale_days,
            "deviation_tolerance": self.deviation_tolerance,
            "note": self.note,
            "research_only": self.research_only,
            "is_formal_advice": self.is_formal_advice,
        }


def validate_user_config(config: UserConfig | Mapping[str, Any]) -> dict[str, Any]:
    """校验用户配置；接受 UserConfig 或 Mapping，未知键/非法值 fail-closed。"""
    if isinstance(config, UserConfig):
        return config.to_dict()
    if not isinstance(config, Mapping):
        raise WorkbenchDataError(f"用户配置必须是 UserConfig 或 Mapping: {config!r}")
    allowed = set(_FIELDS) | {"research_only", "is_formal_advice"}
    unknown = set(config) - allowed
    if unknown:
        raise WorkbenchDataError(f"用户配置含未知键: {sorted(unknown)}")
    kwargs = {k: v for k, v in config.items() if k in _FIELDS}
    if "research_only" in config and config["research_only"] is not True:
        raise WorkbenchDataError("research_only 必须为 True")
    if "is_formal_advice" in config and config["is_formal_advice"] is not False:
        raise WorkbenchDataError("is_formal_advice 必须为 False")
    try:
        cfg = UserConfig(**kwargs)
    except TypeError as exc:
        raise WorkbenchDataError(f"用户配置构造失败: {exc}") from exc
    return cfg.to_dict()


def _base_dir(base_dir: Path | str) -> Path:
    if not isinstance(base_dir, (str, Path)) or not str(base_dir).strip():
        raise WorkbenchDataError(f"配置目录非法: {base_dir!r}")
    base = Path(base_dir)
    if base.exists() and not base.is_dir():
        raise WorkbenchDataError(f"配置路径不是目录: {base}")
    return base


def save_user_config(base_dir: Path | str, config: UserConfig | Mapping[str, Any], *,
                     saved_at: str | None = None, note: str = "") -> dict[str, Any]:
    """保存用户配置：current.json 原子更新 + history.jsonl 只追加。"""
    base = _base_dir(base_dir)
    cfg_dict = validate_user_config(config)
    ts = saved_at or datetime.now().astimezone().isoformat(timespec="seconds")
    if not isinstance(ts, str) or not ts.strip():
        raise WorkbenchDataError(f"saved_at 非法: {saved_at!r}")
    if not isinstance(note, str):
        raise WorkbenchDataError(f"note 必须是字符串: {note!r}")
    entry = {
        "saved_at": ts.strip(),
        "config": cfg_dict,
        "note": note,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
    try:
        line = json.dumps(entry, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise WorkbenchDataError(f"用户配置 JSON 序列化失败: {exc}") from exc
    base.mkdir(parents=True, exist_ok=True)
    history = base / "history.jsonl"
    with history.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")
    current = base / "current.json"
    tmp = base / "current.json.tmp"
    tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=2,
                              allow_nan=False) + "\n", encoding="utf-8")
    os.replace(tmp, current)
    return entry


def load_user_config(base_dir: Path | str) -> dict[str, Any] | None:
    """读取当前用户配置；不存在返回 None，损坏/非法 fail-closed。"""
    base = _base_dir(base_dir)
    if not base.exists():
        return None
    current = base / "current.json"
    if not current.is_file():
        return None
    try:
        data = json.loads(current.read_text(encoding="utf-8"))
    except Exception as exc:
        raise WorkbenchDataError(f"current.json 读取失败: {exc}") from exc
    if not isinstance(data, Mapping) or "config" not in data:
        raise WorkbenchDataError("current.json 结构非法（缺 config）")
    cfg = validate_user_config(data["config"])
    saved_at = data.get("saved_at")
    if not isinstance(saved_at, str) or not saved_at.strip():
        raise WorkbenchDataError("current.json 缺合法 saved_at")
    note = data.get("note", "")
    if not isinstance(note, str):
        raise WorkbenchDataError("current.json note 非法")
    return {"saved_at": saved_at, "config": cfg, "note": note,
            "research_only": RESEARCH_ONLY, "is_formal_advice": IS_FORMAL_ADVICE}


def list_config_history(base_dir: Path | str) -> list[dict[str, Any]]:
    """读取只追加配置历史；不存在返回 []，损坏行 fail-closed。"""
    base = _base_dir(base_dir)
    if not base.exists():
        return []
    history = base / "history.jsonl"
    if not history.is_file():
        return []
    out: list[dict[str, Any]] = []
    for lineno, line in enumerate(history.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except Exception as exc:
            raise WorkbenchDataError(
                f"history.jsonl 第 {lineno} 行 JSON 损坏: {exc}") from exc
        if not isinstance(data, Mapping) or "config" not in data:
            raise WorkbenchDataError(f"history.jsonl 第 {lineno} 行结构非法")
        cfg = validate_user_config(data["config"])
        saved_at = data.get("saved_at")
        if not isinstance(saved_at, str) or not saved_at.strip():
            raise WorkbenchDataError(f"history.jsonl 第 {lineno} 行缺 saved_at")
        note = data.get("note", "")
        if not isinstance(note, str):
            raise WorkbenchDataError(f"history.jsonl 第 {lineno} 行 note 非法")
        out.append({"saved_at": saved_at, "config": cfg, "note": note,
                    "research_only": RESEARCH_ONLY, "is_formal_advice": IS_FORMAL_ADVICE})
    return out
