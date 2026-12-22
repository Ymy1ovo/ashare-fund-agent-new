"""阶段 3B-19：每日研究日报历史归档、列表与对比（只读目录，研究沙盒）。

- 日报归档采用目录内确定性文件名（daily_research_report_YYYY-MM-DD.md/.json），
  通过 export_daily_report 只追加写入、拒绝覆盖既有文件；
- 列表/查看/对比只读扫描指定目录，不写数据库、不修改既有日报；
- 损坏或非法日报显式标记 invalid 或 fail-closed，不静默跳过；
- 所有输出带 research_only=True / is_formal_advice=False。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from app.fund_research_workbench.daily_report import (
    DAILY_REPORT_NOTE, export_daily_report, render_daily_report_markdown,
)
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, valid_iso_date,
)

PHASE = "3B-19"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
HISTORY_PREFIX = "daily_research_report_"
HISTORY_NOTE = (
    "研究沙盒历史日报归档：只追加不覆盖；缺失/损坏文件显式标记，不填 0。"
)
_NAME_RE = re.compile(r"^daily_research_report_(\d{4}-\d{2}-\d{2})\.(json|md)$")

_DATA_FIELDS = (
    "fund_master_count", "share_class_count", "nav_rows_count",
    "latest_nav_date", "nav_rows_on_report_date",
    "share_classes_with_nav_on_latest_date", "fee_rule_total",
    "dividend_count", "latest_dividend_ex_date", "quality_non_ok_count",
)
_FORWARD_FIELDS = (
    "available", "total_observations", "forward_observations",
    "new_observations_on_report_date", "latest_observation_nav_date",
    "latest_forward_nav_date", "lag_days", "response_files",
)


def _validate_date(value: Any, label: str = "report_date") -> str:
    if not valid_iso_date(value):
        raise WorkbenchDataError(f"{label} 非法: {value!r}")
    return str(value).strip()[:10]


def _read_payload(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise WorkbenchDataError(f"日报 JSON 读取失败: {path.name}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise WorkbenchDataError(f"日报 JSON 顶层非对象: {path.name}")
    # 复用 daily_report 渲染校验（研究标识/门禁/摘要/报告日期）
    render_daily_report_markdown(data)
    return dict(data)


def archive_daily_report(payload: Mapping[str, Any], history_dir: Path | str, *,
                         prefix: str | None = None) -> dict[str, Path]:
    """只追加归档一份日报（复用 export_daily_report，拒绝覆盖既有文件）。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    return export_daily_report(payload, history_dir, prefix=prefix)


def list_daily_reports(history_dir: Path | str, *,
                       allow_missing: bool = False) -> list[dict[str, Any]]:
    """只读扫描历史日报目录，按报告日期倒序返回条目；损坏项标记 valid=False。"""
    if not isinstance(history_dir, (str, Path)) or not str(history_dir).strip():
        raise WorkbenchDataError(f"history_dir 非法: {history_dir!r}")
    root = Path(history_dir)
    if not root.exists():
        if allow_missing:
            return []
        raise WorkbenchDataError(f"历史日报目录不存在: {root}")
    if not root.is_dir():
        raise WorkbenchDataError(f"历史日报路径不是目录: {root}")
    by_date: dict[str, dict[str, Path]] = {}
    for p in sorted(root.iterdir()):
        if not p.is_file() or not p.name.startswith(HISTORY_PREFIX):
            continue
        m = _NAME_RE.match(p.name)
        if not m:
            raise WorkbenchDataError(f"历史日报文件名非法: {p.name}（fail-closed）")
        day, ext = m.group(1), m.group(2)
        if not valid_iso_date(day):
            raise WorkbenchDataError(f"历史日报日期非法: {p.name}（fail-closed）")
        by_date.setdefault(day, {})[ext] = p
    entries: list[dict[str, Any]] = []
    for day in sorted(by_date, reverse=True):
        files = by_date[day]
        json_path = files.get("json")
        md_path = files.get("md")
        entry: dict[str, Any] = {
            "report_date": day,
            "json_path": json_path,
            "markdown_path": md_path,
            "has_markdown": md_path is not None,
            "valid": False,
            "error": None,
            "generated_at": None,
            "research_only": None,
            "is_formal_advice": None,
            "data_summary": None,
            "forward_summary": None,
        }
        if json_path is None:
            entry["error"] = "缺少 JSON 文件"
            entries.append(entry)
            continue
        try:
            payload = _read_payload(json_path)
            if payload.get("report_date") != day:
                raise WorkbenchDataError(
                    f"日报 report_date={payload.get('report_date')!r} 与文件名日期 {day} 不一致")
        except WorkbenchDataError as exc:
            entry["error"] = str(exc)
            entries.append(entry)
            continue
        data = payload.get("data_summary") or {}
        fwd = payload.get("forward_summary") or {}
        entry.update({
            "valid": True,
            "generated_at": payload.get("generated_at"),
            "research_only": payload.get("research_only"),
            "is_formal_advice": payload.get("is_formal_advice"),
            "data_summary": {k: data.get(k) for k in _DATA_FIELDS},
            "forward_summary": {k: fwd.get(k) for k in _FORWARD_FIELDS},
        })
        entries.append(entry)
    return entries


def load_daily_report(history_dir: Path | str, report_date: Any) -> dict[str, Any]:
    """只读加载指定日期历史日报 payload；缺失/损坏 fail-closed。"""
    day = _validate_date(report_date)
    root = Path(history_dir)
    path = root / f"{HISTORY_PREFIX}{day}.json"
    if not path.is_file():
        raise WorkbenchDataError(f"历史日报不存在: {day}（{path}）")
    payload = _read_payload(path)
    if payload.get("report_date") != day:
        raise WorkbenchDataError(
            f"日报 report_date={payload.get('report_date')!r} 与请求日期 {day} 不一致")
    return payload


def _change(a: Any, b: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"a": a, "b": b}
    if isinstance(a, (int, float)) and not isinstance(a, bool) \
            and isinstance(b, (int, float)) and not isinstance(b, bool):
        out["delta"] = b - a
    return out


def compare_daily_reports(history_dir: Path | str, date_a: Any,
                          date_b: Any) -> dict[str, Any]:
    """只读对比两份历史日报的数据摘要与前瞻摘要变化（缺失为 None，不填 0）。"""
    day_a = _validate_date(date_a, "date_a")
    day_b = _validate_date(date_b, "date_b")
    if day_a == day_b:
        raise WorkbenchDataError("对比日期不能相同")
    pa = load_daily_report(history_dir, day_a)
    pb = load_daily_report(history_dir, day_b)
    da, db = pa.get("data_summary") or {}, pb.get("data_summary") or {}
    fa, fb = pa.get("forward_summary") or {}, pb.get("forward_summary") or {}
    return {
        "phase": PHASE,
        "date_a": day_a,
        "date_b": day_b,
        "data_changes": {k: _change(da.get(k), db.get(k)) for k in _DATA_FIELDS},
        "forward_changes": {k: _change(fa.get(k), fb.get(k)) for k in _FORWARD_FIELDS},
        "note": DAILY_REPORT_NOTE,
        "archive_note": HISTORY_NOTE,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
