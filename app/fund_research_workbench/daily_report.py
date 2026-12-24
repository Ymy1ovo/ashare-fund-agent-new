"""阶段 3B-18：每日基金研究日报生成（只读研究沙盒，非正式投资建议）。

- 数据库只读（SQLite URI ?mode=ro + PRAGMA query_only=ON）；
- 前瞻观察目录只读（不修改 registry/响应归档/23:00 采集任务）；
- 生成 Markdown/JSON 日报，缺失数据显式 N/A/不可用，不填 0；
- 所有输出带 research_only=True / is_formal_advice=False 与门禁状态；
- 不输出任何正式买卖建议或申赎操作指引。
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from app import gates as gate_module
from app.fund_research_workbench.batch_decision import build_batch_decision_summary
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session, table_exists, valid_iso_date,
)
from app.fund_research_workbench.decision_brief import build_decision_brief
from app.fund_research_workbench.peer_group_decision import (
    build_peer_group_decision,
)

PHASE = "3B-18"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
DAILY_REPORT_NOTE = (
    "研究沙盒日报：仅用于历史数据与前瞻观察记录的研究汇总，"
    "不构成任何正式投资建议；三项业务门禁当前关闭。"
)
REQUIRED_TABLES = (
    "fund_master", "fund_share_classes", "fund_nav_daily",
    "fund_fee_rules", "fund_dividends",
)
_LIMITATIONS = (
    "本日报为研究沙盒汇总，不构成任何正式投资建议或申赎操作指引。",
    "前瞻观察仅反映已归档样本，不代表全市场；未提供数据以 N/A 或不可用标注，不填 0。",
    "三项业务门禁保持关闭；账本/统计自洽不代表可实盘交易。",
)


def _validate_report_date(report_date: Any) -> str:
    if not valid_iso_date(report_date):
        raise WorkbenchDataError(f"report_date 不是合法日期 YYYY-MM-DD: {report_date!r}")
    try:
        return date.fromisoformat(str(report_date).strip()[:10]).isoformat()
    except ValueError as exc:
        raise WorkbenchDataError(f"report_date 非法: {report_date!r}") from exc


def load_data_summary(db_path: Path | str, *, report_date: Any) -> dict[str, Any]:
    """只读汇总数据库数据规模、最新日期、费率/分红/质量记录（缺失不伪造）。"""
    day = _validate_report_date(report_date)
    with ro_session(db_path) as conn:
        missing = [t for t in REQUIRED_TABLES if not table_exists(conn, t)]
        if missing:
            raise WorkbenchDataError(f"数据库缺少必需表: {missing}（fail-closed）")
        master = query(conn, "SELECT COUNT(*) AS n FROM fund_master",
                       what="基金主数据计数")[0]["n"]
        shares = query(conn, "SELECT COUNT(*) AS n FROM fund_share_classes",
                       what="份额计数")[0]["n"]
        nav = query(conn,
                    "SELECT COUNT(*) AS n, MAX(nav_date) AS max_date FROM fund_nav_daily",
                    what="净值汇总")[0]
        nav_rows_report = query(
            conn, "SELECT COUNT(*) AS n FROM fund_nav_daily WHERE nav_date = ?",
            (day,), what="报告日净值计数")[0]["n"]
        latest_nav_date = str(nav["max_date"]) if nav["max_date"] is not None else None
        if latest_nav_date is not None and not valid_iso_date(latest_nav_date):
            raise WorkbenchDataError(f"fund_nav_daily 最新净值日期非法: {latest_nav_date!r}")
        latest_shares = None
        if latest_nav_date is not None:
            latest_shares = query(
                conn,
                "SELECT COUNT(DISTINCT share_class_id) AS n FROM fund_nav_daily "
                "WHERE nav_date = ?", (latest_nav_date,), what="最新净值日份额计数"
            )[0]["n"]
        fee_rows = query(
            conn, "SELECT fee_type, COUNT(*) AS n FROM fund_fee_rules "
            "GROUP BY fee_type ORDER BY fee_type", what="费率规则计数")
        fee_counts = {str(r["fee_type"]): int(r["n"]) for r in fee_rows}
        div = query(
            conn, "SELECT COUNT(*) AS n, MAX(ex_date) AS max_date FROM fund_dividends",
            what="分红汇总")[0]
        latest_div = str(div["max_date"]) if div["max_date"] is not None else None
        if latest_div is not None and not valid_iso_date(latest_div):
            raise WorkbenchDataError(f"fund_dividends 最新除息日非法: {latest_div!r}")
        quality_available = table_exists(conn, "fund_data_quality")
        quality_counts: dict[str, int] | None = None
        quality_non_ok: int | None = None
        if quality_available:
            qrows = query(
                conn, "SELECT status, COUNT(*) AS n FROM fund_data_quality "
                "GROUP BY status ORDER BY status", what="数据质量计数")
            quality_counts = {str(r["status"] or "unknown"): int(r["n"]) for r in qrows}
            quality_non_ok = sum(
                n for status, n in quality_counts.items()
                if status.lower() not in ("ok", "pass", "passed"))
    return {
        "fund_master_count": int(master),
        "share_class_count": int(shares),
        "nav_rows_count": int(nav["n"]),
        "latest_nav_date": latest_nav_date,
        "nav_rows_on_report_date": int(nav_rows_report),
        "share_classes_with_nav_on_latest_date": (
            int(latest_shares) if latest_shares is not None else None),
        "fee_rule_total": int(sum(fee_counts.values())),
        "fee_rule_counts": fee_counts,
        "dividend_count": int(div["n"]),
        "latest_dividend_ex_date": latest_div,
        "quality_available": quality_available,
        "quality_status_counts": quality_counts,
        "quality_non_ok_count": quality_non_ok,
    }


def load_forward_summary(forward_root: Path | str, *, report_date: Any) -> dict[str, Any]:
    """只读汇总前瞻观察 registry 与响应文件（不修改任何前瞻资产）。"""
    day = _validate_report_date(report_date)
    report_day = date.fromisoformat(day)
    root = Path(forward_root)
    registry_path = root / "registry.json"
    if not root.is_dir() or not registry_path.is_file():
        raise WorkbenchDataError(f"前瞻观察目录或 registry.json 不存在: {root}")
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise WorkbenchDataError(f"registry.json 解析失败: {exc}") from exc
    if not isinstance(registry, Mapping):
        raise WorkbenchDataError("registry.json 顶层必须是对象")
    schema_version = registry.get("schema_version")
    if schema_version != 1:
        raise WorkbenchDataError(f"不支持的 registry schema_version: {schema_version!r}")
    observations = registry.get("observations")
    if not isinstance(observations, Mapping):
        raise WorkbenchDataError("registry.json 缺少 observations 映射")
    classes: dict[str, int] = {}
    funds: set[str] = set()
    total = forward_count = eligible_count = future_count = 0
    latest_all: str | None = None
    latest_forward: str | None = None
    new_obs: list[dict[str, Any]] = []
    new_forward = 0
    for key, item in observations.items():
        if not isinstance(item, Mapping):
            raise WorkbenchDataError(f"registry 观察项非法: {key!r}")
        code = item.get("fund_code")
        nav_date = item.get("nav_date")
        cls = item.get("observation_class")
        first_seen = item.get("first_observed_at_utc")
        if not isinstance(code, str) or not code.strip():
            raise WorkbenchDataError(f"registry 观察项缺 fund_code: {key!r}")
        if not valid_iso_date(nav_date):
            raise WorkbenchDataError(f"registry 观察项 nav_date 非法: {key!r}")
        if not isinstance(cls, str) or not cls.strip():
            raise WorkbenchDataError(f"registry 观察项缺 observation_class: {key!r}")
        if not isinstance(first_seen, str) or not valid_iso_date(first_seen[:10]):
            raise WorkbenchDataError(f"registry 观察项 first_observed_at_utc 非法: {key!r}")
        eligible = item.get("forward_observation_eligible")
        if not isinstance(eligible, bool):
            raise WorkbenchDataError(
                f"registry 观察项 forward_observation_eligible 非布尔: {key!r}")
        total += 1
        classes[cls] = classes.get(cls, 0) + 1
        funds.add(code)
        nav_iso = str(nav_date)[:10]
        if cls == "FORWARD":
            forward_count += 1
        if eligible:
            eligible_count += 1
        if nav_iso > day:
            future_count += 1
        else:
            if latest_all is None or nav_iso > latest_all:
                latest_all = nav_iso
            if cls == "FORWARD" and (latest_forward is None or nav_iso > latest_forward):
                latest_forward = nav_iso
        if first_seen[:10] == day:
            new_obs.append({
                "fund_code": code, "nav_date": nav_iso,
                "observation_class": cls,
                "first_observed_at_utc": first_seen,
            })
            if cls == "FORWARD":
                new_forward += 1
    new_obs.sort(key=lambda x: (x["fund_code"], x["nav_date"], x["observation_class"]))
    lag_days = None
    if latest_forward is not None:
        lag_days = (report_day - date.fromisoformat(latest_forward)).days
    responses = root / "responses"
    response_files = 0
    response_dates: list[str] = []
    if responses.is_dir():
        for p in responses.rglob("*"):
            if p.is_file():
                response_files += 1
        response_dates = sorted(
            p.name for p in responses.iterdir() if p.is_dir() and valid_iso_date(p.name))
    return {
        "available": True,
        "schema_version": schema_version,
        "total_observations": total,
        "observation_classes": dict(sorted(classes.items())),
        "forward_observations": forward_count,
        "forward_eligible_observations": eligible_count,
        "forward_funds": sorted(funds),
        "latest_observation_nav_date": latest_all,
        "latest_forward_nav_date": latest_forward,
        "lag_days": lag_days,
        "future_nav_observations": future_count,
        "new_observations_on_report_date": len(new_obs),
        "new_forward_on_report_date": new_forward,
        "new_observations": new_obs,
        "response_files": response_files,
        "response_dates": response_dates,
    }


def _normalize_decision_codes(decision_codes: Any) -> list[str]:
    if decision_codes is None:
        return []
    if isinstance(decision_codes, str):
        raw = decision_codes.replace("，", " ").replace(",", " ").split()
    else:
        raw = []
        for item in decision_codes:
            raw.extend(str(item).replace("，", " ").replace(",", " ").split())
    return [str(x).strip() for x in raw if str(x).strip()]


def _build_decision_summary(
    db_path: Path | str,
    decision_codes: Any,
    decision_peer_key: Any = None,
) -> dict[str, Any] | None:
    codes = _normalize_decision_codes(decision_codes)
    peer_key = (str(decision_peer_key).strip()
                if decision_peer_key is not None else "")
    if codes and peer_key:
        raise WorkbenchDataError(
            "decision_codes 与 decision_peer_key 不能同时使用")
    if peer_key:
        doc = build_peer_group_decision(db_path, peer_key)
        return {
            "type": "peer_group",
            "status": doc.get("status"),
            "reason": doc.get("reason"),
            "result": doc,
        }
    if not codes:
        return None
    if len(codes) == 1:
        doc = build_decision_brief(codes[0], db_path)
        return {
            "type": "single",
            "status": doc.get("status"),
            "reason": doc.get("reason"),
            "result": doc,
        }
    doc = build_batch_decision_summary(db_path, codes)
    return {
        "type": "batch",
        "status": doc.get("status"),
        "reason": doc.get("reason"),
        "result": doc,
    }


def _decision_note(decision_summary: Mapping[str, Any]) -> str:
    typ = decision_summary.get("type")
    status = decision_summary.get("status")
    res = decision_summary.get("result") or {}
    if typ == "single" and status == "found":
        b = res.get("basic_info") or {}
        d = res.get("decision") or {}
        return (
            f"研究判断摘要：{b.get('fund_name')}（{b.get('share_code')}）→ "
            f"{d.get('posture_label')}（置信度 {d.get('confidence')}）。")
    if typ in ("batch", "peer_group") and status == "ok":
        pc = res.get("posture_counts") or {}
        label = "同类组整组研究判断" if typ == "peer_group" else "研究判断摘要"
        return (
            f"{label}：同类组 {res.get('peer_key')} 共 {res.get('count')} 只，"
            f"可进入常规研究 {pc.get('research_ready', 0)} / "
            f"有条件研究 {pc.get('conditional_research', 0)} / "
            f"证据不足 {pc.get('insufficient_evidence', 0)}。")
    return (
        f"研究判断摘要不可用：状态 {status}；"
        f"原因 {decision_summary.get('reason') or '未知'}")


def build_daily_research_report(
    db_path: Path | str,
    *,
    report_date: Any,
    forward_root: Path | str | None = None,
    require_forward: bool = False,
    decision_codes: Any = None,
    decision_peer_key: Any = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """构建每日研究日报 payload（只读 DB/前瞻目录，不写库）。"""
    day = _validate_report_date(report_date)
    data_summary = load_data_summary(db_path, report_date=day)
    if forward_root is None:
        forward_summary: dict[str, Any] = {
            "available": False, "reason": "未提供前瞻观察目录"}
    else:
        try:
            forward_summary = load_forward_summary(forward_root, report_date=day)
        except WorkbenchDataError as exc:
            if require_forward:
                raise
            forward_summary = {"available": False, "reason": str(exc)}
    gates = gate_module.report_gate_dict()
    ts = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    notes = [
        f"数据库共 {data_summary['fund_master_count']} 只基金、"
        f"{data_summary['share_class_count']} 个份额、"
        f"{data_summary['nav_rows_count']} 条净值记录；"
        f"最新净值日期 {data_summary['latest_nav_date'] or 'N/A'}，"
        f"报告日净值 {data_summary['nav_rows_on_report_date']} 条。",
    ]
    if forward_summary.get("available") is True:
        lag = forward_summary.get("lag_days")
        notes.append(
            f"前瞻观察共 {forward_summary['total_observations']} 条，其中前瞻观察 "
            f"{forward_summary['forward_observations']} 条；报告日新增 "
            f"{forward_summary['new_observations_on_report_date']} 条，"
            f"最新前瞻净值日期 {forward_summary['latest_forward_nav_date'] or 'N/A'}，"
            f"滞后 {lag if lag is not None else 'N/A'} 天。")
    else:
        notes.append(f"前瞻观察不可用：{forward_summary.get('reason', '未知原因')}")
    if data_summary["quality_available"]:
        non_ok = data_summary["quality_non_ok_count"]
        if non_ok:
            notes.append(f"数据质量存在 {non_ok} 条非 ok 记录（详见数据质量计数）。")
        else:
            notes.append("数据质量记录均为 ok 或无记录。")
    else:
        notes.append("数据质量表不可用（不填 0）。")
    decision_summary = _build_decision_summary(
        db_path, decision_codes, decision_peer_key)
    if decision_summary is not None:
        notes.append(_decision_note(decision_summary))
    return {
        "phase": PHASE,
        "report_date": day,
        "generated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": DAILY_REPORT_NOTE,
        "gates": gates,
        "data_summary": data_summary,
        "forward_summary": forward_summary,
        "decision_summary": decision_summary,
        "key_notes": notes,
        "limitations": list(_LIMITATIONS),
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return "N/A" if not math.isfinite(value) else f"{value:.6f}"
    return str(value)


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = [
        "| " + " | ".join(_md_cell(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_md_cell(c) for c in row) + " |")
    return "\n".join(lines)


def _gate_word(value: bool) -> str:
    return "开启 (True)" if value else "关闭 (False)"


def _render_decision_summary_markdown(
    decision_summary: Mapping[str, Any],
) -> list[str]:
    lines: list[str] = ["## 研究判断摘要", ""]
    typ = decision_summary.get("type")
    status = decision_summary.get("status")
    result = decision_summary.get("result") or {}
    if typ == "single":
        if status != "found":
            lines.append(
                f"研究判断摘要不可用：`{status}` —— {_fmt(decision_summary.get('reason'))}")
            lines.append("")
            return lines
        b = result.get("basic_info") or {}
        d = result.get("decision") or {}
        lines.append(f"- 基金：{b.get('fund_name')}（{b.get('share_code')}）")
        lines.append(
            f"- 判断：**{d.get('posture_label')}**（`{d.get('posture')}`），"
            f"置信度 {d.get('confidence')}")
        lines.append("- 关键理由：")
        for item in (d.get("key_reasons") or [])[:4]:
            lines.append(f"  - {_fmt(item)}")
        flags = d.get("risk_flags") or []
        if flags:
            lines.append(
                "- 风险标记：" + "；".join(
                    f"[{f.get('severity')}] `{f.get('code')}` {f.get('message')}"
                    for f in flags))
        lines.append("- 判断改变条件：")
        for item in (d.get("what_would_change_judgment") or [])[:3]:
            lines.append(f"  - {_fmt(item)}")
        lines.append("")
        return lines
    if typ in ("batch", "peer_group"):
        if status != "ok":
            label = ("整组研究判断摘要不可用" if typ == "peer_group"
                     else "批量研究判断摘要不可用")
            lines.append(f"{label}：`{status}` —— {_fmt(decision_summary.get('reason'))}")
            lines.append("")
            return lines
        pc = result.get("posture_counts") or {}
        ordering = (result.get("selection_note")
                    or "按输入代码顺序，不按收益/评分排序，不生成正式排名")
        lines.append(
            f"- 同类组：`{result.get('peer_key')}`；数量：{_fmt(result.get('count'))}；"
            f"可进入常规研究 {_fmt(pc.get('research_ready'))} / "
            f"有条件研究 {_fmt(pc.get('conditional_research'))} / "
            f"证据不足 {_fmt(pc.get('insufficient_evidence'))}")
        lines.append(f"- 展示顺序：{ordering}")
        lines.append("")
        rows = []
        for f in result.get("funds") or []:
            fc = f.get("flag_counts") or {}
            rows.append((
                f.get("requested_code"), f.get("fund_name"), f.get("share_code"),
                f.get("posture_label"), f.get("confidence"),
                f"{fc.get('high', 0)}/{fc.get('medium', 0)}/{fc.get('low', 0)}",
            ))
        lines.append(_md_table(
            ["代码", "基金", "份额", "判断", "置信度", "限制(高/中/低)"], rows))
        gs = result.get("group_summary") or {}
        checks = gs.get("next_checks") or []
        if checks:
            lines.append("")
            lines.append("- 组内下一步核查：")
            for item in checks[:4]:
                lines.append(f"  - {_fmt(item)}")
        lines.append("")
        return lines
    lines.append(
        f"- 状态：`{status}`；原因：{_fmt(decision_summary.get('reason'))}")
    lines.append("")
    return lines


def render_daily_report_markdown(payload: Mapping[str, Any]) -> str:
    """渲染每日研究日报 Markdown；研究标识/门禁/字段非法一律 fail-closed。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    if payload.get("research_only") is not True \
            or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("日报研究沙盒标识非法（research_only/is_formal_advice）")
    day = _validate_report_date(payload.get("report_date"))
    gates = payload.get("gates")
    if not isinstance(gates, Mapping) or any(
            not isinstance(gates.get(k), bool) for k in gate_module.GATE_KEYS):
        raise WorkbenchDataError("日报门禁字段缺失或非布尔（fail-closed）")
    data = payload.get("data_summary")
    fwd = payload.get("forward_summary")
    if not isinstance(data, Mapping) or not isinstance(fwd, Mapping):
        raise WorkbenchDataError("日报缺少 data_summary/forward_summary")
    lines: list[str] = [
        f"# 场外基金每日研究日报（{day}）",
        "",
        f"> {payload.get('notice') or DAILY_REPORT_NOTE}",
        "",
        f"- research_only: {_fmt(payload.get('research_only'))}",
        f"- is_formal_advice: {_fmt(payload.get('is_formal_advice'))}",
        f"- generated_at: {_fmt(payload.get('generated_at'))}",
        "",
        "## 门禁状态",
        "",
        _md_table(["门禁", "状态"],
                  [(k, _gate_word(gates[k])) for k in gate_module.GATE_KEYS]),
        "",
        f"- gate_source: {_fmt(gates.get('source'))}",
        f"- gate_version: {_fmt(gates.get('gate_version'))}",
        "",
        "## 数据摘要",
        "",
    ]
    fee_counts = data.get("fee_rule_counts")
    fee_text = ("N/A" if fee_counts is None else
                "，".join(f"{k}={_fmt(v)}" for k, v in sorted(dict(fee_counts).items())))
    quality_text = ("不可用" if data.get("quality_available") is not True else
                    "，".join(f"{k}={_fmt(v)}" for k, v in sorted(
                        dict(data.get("quality_status_counts") or {}).items()))
                    or "无记录")
    lines.extend([
        _md_table(["指标", "值"], [
            ("基金主数据（只）", _fmt(data.get("fund_master_count"))),
            ("份额类别（个）", _fmt(data.get("share_class_count"))),
            ("净值条数", _fmt(data.get("nav_rows_count"))),
            ("最新净值日期", _fmt(data.get("latest_nav_date"))),
            ("报告日净值条数", _fmt(data.get("nav_rows_on_report_date"))),
            ("最新净值日份额数", _fmt(data.get("share_classes_with_nav_on_latest_date"))),
            ("费率规则总数", _fmt(data.get("fee_rule_total"))),
            ("费率规则分布", fee_text),
            ("分红条数", _fmt(data.get("dividend_count"))),
            ("最新分红除息日", _fmt(data.get("latest_dividend_ex_date"))),
            ("数据质量计数", quality_text),
        ]),
        "",
        "## 前瞻观察",
        "",
    ])
    if fwd.get("available") is True:
        lines.extend([
            _md_table(["指标", "值"], [
                ("观察记录总数", _fmt(fwd.get("total_observations"))),
                ("前瞻观察数", _fmt(fwd.get("forward_observations"))),
                ("前瞻合格观察数", _fmt(fwd.get("forward_eligible_observations"))),
                ("前瞻基金", "、".join(fwd.get("forward_funds") or []) or "N/A"),
                ("报告日新增观察", _fmt(fwd.get("new_observations_on_report_date"))),
                ("报告日新增前瞻观察", _fmt(fwd.get("new_forward_on_report_date"))),
                ("最新观察净值日期", _fmt(fwd.get("latest_observation_nav_date"))),
                ("最新前瞻净值日期", _fmt(fwd.get("latest_forward_nav_date"))),
                ("滞后天数", _fmt(fwd.get("lag_days"))),
                ("未来净值观察数", _fmt(fwd.get("future_nav_observations"))),
                ("响应文件数", _fmt(fwd.get("response_files"))),
                ("响应日期", "、".join(fwd.get("response_dates") or []) or "N/A"),
            ]),
            "",
        ])
        new_obs = fwd.get("new_observations") or []
        if new_obs:
            lines.extend([
                "### 报告日新增观察",
                "",
                _md_table(["基金代码", "净值日期", "观察类别", "首次观察时间"],
                          [(x.get("fund_code"), x.get("nav_date"),
                            x.get("observation_class"),
                            x.get("first_observed_at_utc"))
                           for x in new_obs]),
                "",
            ])
    else:
        lines.extend([
            f"前瞻观察不可用：{_fmt(fwd.get('reason'))}",
            "",
        ])
    decision_summary = payload.get("decision_summary")
    if isinstance(decision_summary, Mapping):
        lines.extend(_render_decision_summary_markdown(decision_summary))
    lines.extend(["## 关键提醒", ""])
    for note in payload.get("key_notes") or []:
        lines.append(f"- {_fmt(note)}")
    lines.extend(["", "## 限制", ""])
    for item in payload.get("limitations") or _LIMITATIONS:
        lines.append(f"- {_fmt(item)}")
    lines.append("")
    return "\n".join(lines)


def export_daily_report(payload: Mapping[str, Any], out_dir: Path | str, *,
                        prefix: str | None = None) -> dict[str, Path]:
    """写出 Markdown/JSON 日报（仅写指定目录，不触碰数据库；拒绝覆盖）。"""
    md_text = render_daily_report_markdown(payload)
    day = _validate_report_date(payload.get("report_date"))
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise WorkbenchDataError(f"out_dir 非法: {out_dir!r}")
    if prefix is None:
        prefix = f"daily_research_report_{day}"
    if not isinstance(prefix, str) or not prefix.strip() \
            or "/" in prefix or "\\" in prefix or ".." in prefix:
        raise WorkbenchDataError(f"prefix 非法: {prefix!r}")
    try:
        json_text = json.dumps(dict(payload), ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n"
    except (TypeError, ValueError) as exc:
        raise WorkbenchDataError(f"日报 JSON 序列化失败: {exc}") from exc
    out = Path(out_dir)
    if out.exists() and not out.is_dir():
        raise WorkbenchDataError(f"out_dir 不是目录: {out}")
    targets = {
        "markdown": out / f"{prefix}.md",
        "json": out / f"{prefix}.json",
    }
    existing = [str(p) for p in targets.values() if p.exists()]
    if existing:
        raise FileExistsError(f"拒绝覆盖既有日报文件: {existing}")
    out.mkdir(parents=True, exist_ok=True)
    targets["markdown"].write_text(md_text, encoding="utf-8")
    targets["json"].write_text(json_text, encoding="utf-8")
    return targets
