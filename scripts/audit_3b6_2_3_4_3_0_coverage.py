"""阶段3B-6.2.3.4.3.0 15只目标基金官方基准证据覆盖总审计与缺口优先级。

全量只读盘点：整合 4.1.0 与 4.2.0 已有证据，不重新抓取，不改任何历史产物。
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_3_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "04d093aef574585c4365dc6eeb6421d667639cef"
PHASE = "3B-6.2.3.4.3.0"

E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E400 = REPORTS / "evidence" / "phase3B6_2_3_4_0"

TARGETS = [
    ("000051", "华夏沪深300ETF联接", "华夏基金管理有限公司"),
    ("110020", "易方达沪深300ETF联接", "易方达基金管理有限公司"),
    ("161725", "招商中证白酒指数(LOF)", "招商基金管理有限公司"),
    ("007300", "国联安中证半导体ETF联接", "国联安基金管理有限公司"),
    ("000478", "建信中证500指数增强", "建信基金管理有限责任公司"),
    ("000961", "天弘沪深300ETF联接", "天弘基金管理有限公司"),
    ("050002", "博时裕富沪深300指数", "博时基金管理有限公司"),
    ("001052", "华夏中证500ETF联接", "华夏基金管理有限公司"),
    ("001548", "天弘上证50ETF联接", "天弘基金管理有限公司"),
    ("110022", "易方达消费行业股票", "易方达基金管理有限公司"),
    ("161005", "富国天惠成长混合(LOF)", "富国基金管理有限公司"),
    ("001938", "中欧时代先锋", "中欧基金管理公司"),
    ("012346", "易方达港股通成长混合", "易方达基金管理有限公司"),
    ("012344", "嘉实领先优势混合", "嘉实基金管理有限公司"),
    ("519066", "汇添富蓝筹稳健混合", "汇添富基金公司"),
]

# 证据状态枚举（严格互斥，按优先级从高到低判定）
EVIDENCE_STATUS = {
    "complete_official_formula":
        "完整官方基准公式：全部成分与权重齐备，来源为官方文件",
    "partial_official_formula":
        "部分官方公式：只有部分成分、或仅有局部变更要素",
    "official_document_without_extractable_clause":
        "有官方文件但尚未提取到可靠条款",
    "manual_review_required":
        "存在扫描件/图片/归属不清等人工复核问题",
    "third_party_only": "只有第三方信息（本轮为 0）",
    "no_official_evidence": "目前没有取得官方文件",
}

PRIORITY_DEF = {
    "P0": "不解决就无法正确复现核心基准",
    "P1": "影响历史时间线和收益评价",
    "P2": "影响数据完整性但可暂时保留 unknown",
    "P3": "低优先级或当前无法通过合理成本解决",
}

PROTECTED_TABLES = (
    "benchmark_composite", "benchmark_composite_component", "fund_master",
    "index_daily", "tr_index_daily_raw", "market_calendar_day",
    "index_publication_calendar",
)


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 证据整合
def load_evidence():
    """整合三个阶段的证据，全部只读。"""
    e410 = load(E410 / "benchmark_clause_extraction.json")
    e420_mf = load(E420 / "manifest.json")
    e420_cl = load(E420 / "benchmark_clauses.json")
    e420_vr = load(E420 / "benchmark_versions.json")
    e420_ev = load(E420 / "benchmark_change_events.json")
    e400_mf = load(REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
    e410_mf = load(E410 / "benchmark_evidence_manifest.json")
    return {
        "410_doc": e410,
        "410_obs": e410["document_clause_observations"],
        "410_versions": e410["canonical_benchmark_versions"],
        "410_events": e410["benchmark_change_events"],
        "410_files": e410_mf["files"],
        "420_manifest": e420_mf,
        "420_clauses": e420_cl["clauses"],
        "420_versions": e420_vr["versions"],
        "420_events": e420_ev["events"],
        "420_docs": e420_mf["documents"],
        "400_files": e400_mf["files"],
    }


def build_matrix(ev):
    """逐基金建立证据覆盖矩阵。所有字段可追溯到具体文件。"""
    rows = []
    for code, name, manager in TARGETS:
        # --- 4.1.0 文件级观察
        obs = [o for o in ev["410_obs"] if o["fund_code"] == code]
        obs_with_clause = [o for o in obs if o.get("clause_raw_text")]
        v410 = [v for v in ev["410_versions"] if v["fund_code"] == code]
        ev410 = [e for e in ev["410_events"] if e["fund_code"] == code]

        # --- 4.2.0 文件与条款
        docs = [d for d in ev["420_docs"] if d["fund_code"] == code]
        cl = [c for c in ev["420_clauses"] if c["fund_code"] == code]
        v420 = [v for v in ev["420_versions"] if v["fund_code"] == code]
        ev420 = [e for e in ev["420_events"] if e["fund_code"] == code]

        # 构造统一文档列表：先放 4.1.0 观察，再放 4.2.0 文档；
        # 保留各自原有的 image_review 等字段，不做键覆盖
        all_docs = []
        for o in obs:
            item = dict(o)
            item["source"] = "4.1.0"
            all_docs.append(item)
        for d in docs:
            item = dict(d)
            item["source"] = "4.2.0"
            all_docs.append(item)
        total_docs = len(all_docs)

        # 文档类型可用性
        kinds = {}
        for o in obs:
            k = o["document_kind"]
            kinds[k] = kinds.get(k, 0) + 1
        for d in docs:
            k = d["document_kind"]
            kinds[k] = kinds.get(k, 0) + 1

        has_contract = kinds.get("current_contract", 0) > 0
        has_prospectus = (kinds.get("current_prospectus", 0) > 0)
        has_hist = (kinds.get("history_contract", 0) +
                    kinds.get("historical_prospectus", 0) +
                    kinds.get("prospectus_version", 0)) > 0

        # 条款是否可得（任意来源）
        clause_records = obs_with_clause + cl
        has_clause = bool(clause_records)
        # 局部变更型条款不计为完整公式
        element_change_only = bool(
            cl and all(c.get("clause_evidence_type") ==
                       "element_change_in_official_notice" for c in cl))

        # 完整版本数（规范化版本；不按文件数算）
        versions = v410 + v420
        formula_complete = any(
            v.get("all_weights_known") and v.get("component_count")
            and not v.get("is_truncated") for v in versions
            if "all_weights_known" in v) or any(
            all(c["weight"] is not None or c["component_type"] == "fixed_rate"
                for c in v.get("components", []))
            and v.get("components") for v in versions)

        # 权重完整
        weights_complete = bool(versions) and all(
            all(c["weight"] is not None or c["component_type"] == "fixed_rate"
                for c in v.get("components", []))
            for v in versions) if versions else False

        # 指数代码是否已知
        comps = [c for v in versions for c in v.get("components", [])] + \
                [c for c in cl for c in c.get("components", [])]
        code_known = any(c.get("index_code") for c in comps) if comps else None
        # 收益口径是否已知（全部明确才算 known）
        rts = [c.get("return_type") for c in comps]
        rt_known = (all(r not in (None, "unknown") for r in rts)
                    if rts else None)
        # 现金成分语义
        cash = [c for c in comps if c.get("component_type") == "cash_rate"]
        cash_known = (None if not cash else
                      all(c.get("cash_rate_label") for c in cash))

        # 变更公告
        notices = [d for d in all_docs
                   if d.get("document_kind") == "benchmark_change_notice"]
        # 生效日期
        eff_docs = [d for d in all_docs if d.get("effective_date")]
        eff_versions = [v for v in versions if v.get("effective_date_from")]
        eff_known = bool(eff_docs or eff_versions)
        # 历史结束日期
        end_versions = [v for v in versions if v.get("effective_date_to")]
        end_known = bool(end_versions)

        # 页码验证
        page_verified = any(
            c.get("page_locator_status") == "verified" for c in cl) or \
            any(o.get("clause_page") for o in obs_with_clause)
        # 图像人工复核
        def _img_status(d):
            return str((d.get("image_review") or {}).get("review_status")
                       or d.get("image_review_status") or "")

        img_review = [d for d in all_docs if _img_status(d)]
        # review_required 与 ocr_unavailable 都意味着需人工看图
        NEED = ("review_required", "ocr_unavailable")
        img_required = [d for d in img_review
                        if any(k in _img_status(d) for k in NEED)]
        img_pending = list(img_required)

        # 证据等级
        levels = [d.get("evidence_level") for d in all_docs
                  if d.get("evidence_level")]
        level = min(levels) if levels else None

        # 状态判定
        # 主状态按"基准公式可得性"确定；人工看图是独立的附加标记，
        # 不因存在待复核文件就把已有完整公式降级。
        if formula_complete and has_clause and not element_change_only:
            status = "complete_official_formula"
        elif has_clause:
            status = "partial_official_formula"
        elif total_docs > 0:
            status = ("manual_review_required" if img_required
                      else "official_document_without_extractable_clause")
        else:
            status = "no_official_evidence"
        # 附加标记：存在待人工看图文件
        needs_manual_review = bool(img_required)

        # 未决项
        unresolved = []
        if not has_contract:
            unresolved.append("缺少现行基金合同")
        if not has_prospectus:
            unresolved.append("缺少现行招募说明书")
        if not formula_complete:
            unresolved.append("基准公式不完整")
        if code_known is False or (comps and not code_known):
            unresolved.append("指数代码未在原文中出现")
        if rt_known is False:
            unresolved.append("收益口径未标明")
        if not eff_known:
            unresolved.append("无明确基准生效日期")
        if versions and not end_known and len(versions) > 1:
            unresolved.append("多版本但旧版本结束日期未知")
        if img_required:
            unresolved.append("存在需人工看图的扫描件")

        rows.append({
            "fund_code": code,
            "fund_name": name,
            "manager": manager,
            "official_documents_count": total_docs,
            "current_contract_available": has_contract,
            "current_prospectus_available": has_prospectus,
            "historical_prospectus_available": has_hist,
            "benchmark_clause_available": has_clause,
            "benchmark_formula_complete": bool(formula_complete),
            "component_weights_complete": bool(weights_complete),
            "benchmark_index_identity_known":
                code_known if comps else None,
            "benchmark_return_type_known": rt_known if comps else None,
            "cash_component_semantics_known": cash_known,
            "official_change_notice_available": bool(notices),
            "historical_versions_count": max(0, len(versions) - 1)
                if versions else 0,
            "canonical_version_count": len(versions),
            "effective_date_known": eff_known,
            "historical_end_date_known": end_known,
            "clause_page_verified": bool(page_verified),
            "image_manual_review_required": bool(img_required),
            "needs_manual_review": needs_manual_review,
            "image_manual_review_count": len(img_required),
            "image_manual_review_pending": len(img_pending),
            "image_review_file_ids": [
                Path(x.get("raw_file", "")).name for x in img_required
                if x.get("raw_file")],
            "evidence_level": level,
            "evidence_status": status,
            "unresolved_items": unresolved,
            "source_file_ids": sorted(
                {Path(x.get("raw_file", "")).name
                 for x in all_docs if x.get("raw_file")}),
            "source_file_count": len(
                {x.get("raw_file") for x in all_docs if x.get("raw_file")}),
            "document_kinds": kinds,
            "clause_record_count": len(clause_records),
            "element_change_only": element_change_only,
        })
    return rows


# ---------------------------------------------------------------- 缺口登记
def build_gaps(matrix, ev):
    """逐项登记缺口并给出优先级与依据。优先级不得为提高进度而虚高。"""
    gaps = []

    def add(gid, code, title, detail, priority, basis, source, impact,
            solvable, cost, risk):
        gaps.append({
            "gap_id": gid,
            "fund_code": code,
            "title": title,
            "detail": detail,
            "priority": priority,
            "priority_definition": PRIORITY_DEF[priority],
            "priority_basis": basis,
            "impact_on_reproduction": impact,
            "official_source_available": source,
            "officially_solvable": solvable,
            "estimated_cost": cost,
            "bias_risk": risk,
        })

    # 1) 001938 完整新旧公式缺失
    add("G001", "001938", "完整新旧基准公式缺失",
        "官方公告仅记载 A股股票部分基准要素由中证500更换为中证800，"
        "未给出变更前后的完整基准公式与全部权重。",
        "P0",
        "基准公式是复现基准收益的必要输入；缺少完整公式则该基金基准"
        "无法计算，直接影响核心复现。",
        "无法计算该基金基准收益序列",
        "中欧基金官网产品页与公告页可访问，理论上可取得完整合同/招募书",
        False,
        "需重新检索中欧官网法律文件页并下载完整合同 PDF",
        "该基金为 2016 年后成立，历史文件可得性较好，幸存者偏差风险低")

    # 2) 050002 指数代码与收益口径未知
    add("G002", "050002", "指数代码与收益口径未知",
        "合同原文写作「95%的沪深300指数加5%的银行同业存款利率」，"
        "未出现指数代码，也未标明价格/全收益口径。",
        "P1",
        "沪深300 指数代码市场通用（000300），但收益口径（价格/全收益）"
        "会显著影响长期收益差；缺少口径则基准收益可能有系统性偏差。",
        "基准收益口径偏差会传导至超额收益评价",
        "指数编制机构官方文件可确认口径，但合同原文未写明",
        False,
        "需外部指数编制方案佐证，且不得将外部资料升级为合同原文",
        "指数口径存在历史调整可能，需注意时点可得性")

    # 3) 519066 旧版本结束日期未知
    add("G003", "519066", "旧基准版本结束日期未知",
        "公告写明新基准自 2026-07-27 起生效，但未写旧基准的结束日期；"
        "已按规则保持 null，未推断为 2026-07-26。",
        "P1",
        "历史时间线需要明确的分段边界才能正确归属收益计算区间；"
        "结束日期缺失会导致边界附近样本归属不确定。",
        "变更前后区间划分在边界处不确定",
        "公告未写，其他官方文件大概率也未写",
        False,
        "成本高且收益有限：即使补齐，也只是把边界从推测变为确认",
        "无")

    # 4) 161005 历史变更生效日期未知
    add("G004", "161005", "历史基准变更生效日期未知",
        "2026-10-31 变更公告记载了权重 70%→90%、25%→5% 与债券指数更换，"
        "但未写出变更生效日期；effective_date_from 保持 null。",
        "P1",
        "该基金是唯一有完整双版本 + 公告证实的基金，只差生效日期；"
        "补齐后即可建立完整时间线，价值最高。",
        "无法确定新旧版本适用区间",
        "富国官网可能有其他公告或合同修订说明含生效日",
        True,
        "需检索富国基金官网公告区，确认是否有含生效日的文件",
        "无")

    # 5) 161725 现金利率表述等价性未知
    add("G005", "161725", "现金利率表述是否等价未知",
        "数据库文本为「活期存款利率(税后)」，合同原文为"
        "「金融机构人民币活期存款基准利率（税后）」；未判定等价。",
        "P2",
        "两者在多数年份收益接近，但基准利率市场化后可能出现差异；"
        "不影响基准公式结构，只影响 5% 部分的精确值。",
        "影响 5% 现金部分的精确定价",
        "需央行或管理人明确两者定义关系",
        False,
        "成本高：需要权威定义文件，且未必存在",
        "无")

    # 6) 191 份历史文件中需人工看图者是否完成复核
    NEED = ("review_required", "ocr_unavailable")

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    img_files = [o for o in ev["410_obs"] if _st(o)]
    pending = [o for o in img_files if any(k in _st(o) for k in NEED)]
    pending_codes = sorted({o["fund_code"] for o in pending})
    add("G006", None, "扫描件人工看图复核未完成",
        "4.1.0 中 %d 份文件需人工看图（环境无 OCR 组件，文本层无法定位），"
        "涉及基金：%s。这些文件均为历史一般修订公告。"
        % (len(pending), "、".join(pending_codes)),
        "P2",
        "这些文件是历史招募说明书与一般修订公告，不含当前基准公式；"
        "不影响当前基准复现，但影响历史版本完整性判断。",
        "不影响当前基准，影响历史时点证据完整性",
        "需人工逐页看图，无法自动化",
        False,
        "成本高：需人工逐页核对 %d 份文件" % len(pending),
        "无")

    # 7) 4.1.0 十五只中缺生效日期或历史版本者
    no_eff = [r for r in matrix if r["canonical_version_count"] > 0
              and not r["effective_date_known"]]
    add("G007", None, "多只基金缺少基准生效日期与历史版本",
        "有基准版本的基金中，%d 只完全没有生效日期；"
        "代码：%s。"
        % (len(no_eff), "、".join(r["fund_code"] for r in no_eff)),
        "P1",
        "生效日期是历史时间线的必要锚点；缺失则无法确定版本适用区间。",
        "无法建立历史时间线",
        "部分管理人官网可能提供含生效日的公告",
        False,
        "逐只检索成本高，且多数合同正文不写生效日",
        "早期基金的历史公告可能已下线，存在幸存者偏差")

    # 8) 7 只未取得官方文件的基金
    missing = [r for r in matrix if r["official_documents_count"] == 0]
    for r in missing:
        add("G%03d" % (100 + len(gaps)), r["fund_code"],
            "未取得任何官方文件",
            "已尝试管理人官网与官方披露平台，未取得可归档的官方合同/"
            "招募说明书。检索失败不等于官方不存在。",
            "P3",
            "管理人官网为动态渲染或未开放可编程接口，"
            "在不使用第三方转载的前提下无法自动化获取；"
            "强行推进只会降低证据标准。",
            "该基金基准无法复现",
            "文件客观存在，但获取路径受限",
            False,
            "成本极高：需要人工逐站下载或浏览器交互",
            "场外基金官方文件长期可追溯，幸存者偏差风险低")
    return gaps


def summarize(matrix, gaps):
    def cnt(seq, fn):
        return sum(1 for x in seq if fn(x))

    status_dist = {}
    for r in matrix:
        status_dist[r["evidence_status"]] = \
            status_dist.get(r["evidence_status"], 0) + 1
    prio_dist = {}
    for g in gaps:
        prio_dist[g["priority"]] = prio_dist.get(g["priority"], 0) + 1

    return {
        "statistic_objects": {
            "official_documents_count": "可归档官方文件数（含历史版本）",
            "canonical_version_count": "按语义签名归并的基准版本数",
            "official_documents_count_is_not_version_count":
                "文件数不等于版本数，禁止混用",
            "gap_count": "登记的证据缺口条目数（同一基金可有多项）",
        },
        "total_funds": len(matrix),
        "funds_with_official_documents": cnt(
            matrix, lambda r: r["official_documents_count"] > 0),
        "funds_without_official_documents": cnt(
            matrix, lambda r: r["official_documents_count"] == 0),
        "funds_complete_official_formula": status_dist.get(
            "complete_official_formula", 0),
        "funds_partial_official_formula": status_dist.get(
            "partial_official_formula", 0),
        "funds_official_doc_no_clause": status_dist.get(
            "official_document_without_extractable_clause", 0),
        "funds_manual_review_required": status_dist.get(
            "manual_review_required", 0),
        "funds_third_party_only": status_dist.get("third_party_only", 0),
        "funds_no_official_evidence": status_dist.get(
            "no_official_evidence", 0),
        "evidence_status_distribution": status_dist,
        "total_official_documents": sum(
            r["official_documents_count"] for r in matrix),
        "total_canonical_versions": sum(
            r["canonical_version_count"] for r in matrix),
        "funds_with_effective_date": cnt(
            matrix, lambda r: r["effective_date_known"]),
        "funds_with_historical_end_date": cnt(
            matrix, lambda r: r["historical_end_date_known"]),
        "funds_with_index_code_known": cnt(
            matrix, lambda r: r["benchmark_index_identity_known"] is True),
        "funds_with_return_type_known": cnt(
            matrix, lambda r: r["benchmark_return_type_known"] is True),
        "funds_with_change_notice": cnt(
            matrix, lambda r: r["official_change_notice_available"]),
        "funds_requiring_manual_image_review": cnt(
            matrix, lambda r: r["image_manual_review_required"]),
        "files_requiring_manual_image_review": sum(
            r["image_manual_review_count"] for r in matrix),
        "files_manual_image_review_pending": sum(
            r["image_manual_review_pending"] for r in matrix),
        "total_unresolved_items": sum(
            len(r["unresolved_items"]) for r in matrix),
        "gap_count": len(gaps),
        "gap_priority_distribution": prio_dist,
        "p0_count": prio_dist.get("P0", 0),
        "p1_count": prio_dist.get("P1", 0),
        "p2_count": prio_dist.get("P2", 0),
        "p3_count": prio_dist.get("P3", 0),
        "consistency_note":
            "所有统计由 matrix / gaps 明细动态计算，文件数与版本数严格分开",
    }


# ---------------------------------------------------------------- 来源尝试
def build_source_attempts(ev, matrix):
    """汇总 4.2.0 已记录的来源尝试，避免重复无效检索。"""
    log = load(E420 / "source_search_log.json")
    by_code = {f["fund_code"]: f for f in log["funds"]}
    out = []
    for r in matrix:
        src = by_code.get(r["fund_code"], {})
        attempts = []
        detail = src.get("detail") or ""
        portal = src.get("portal")
        result = src.get("result")
        # 已取得文件的基金，记录成功渠道
        if r["official_documents_count"] > 0:
            attempts.append({
                "channel": "amc_official",
                "portal": portal,
                "outcome": "success",
                "note": "已取得 %d 份官方文件"
                        % r["official_documents_count"],
            })
        else:
            channel = "amc_official"
            if "iframe" in detail:
                reason = "公告内容在 iframe 内动态加载，无可编程下载接口"
            elif "接口未开放" in detail or "未开放" in detail:
                reason = "法律文件接口未开放"
            elif "404" in detail:
                reason = "产品页需内部 ID，按基金代码构造返回 404"
            elif "占位页" in detail:
                reason = "首页仅占位页"
            elif "连接失败" in detail or "ConnectionError" in detail:
                reason = "站点连接失败"
            else:
                reason = detail or "未取得可归档文件"
            attempts.append({
                "channel": channel,
                "portal": portal,
                "outcome": result or "failed",
                "failure_reason": reason,
            })
        # 公共渠道评估（全批通用）
        attempts.append({
            "channel": "cninfo",
            "outcome": "not_applicable",
            "failure_reason": "巨潮基金频道不收录场外开放式基金"
                              "（110020 亦为 0 条）",
        })
        attempts.append({
            "channel": "eid.csrc.gov.cn",
            "outcome": "not_applicable",
            "failure_reason": "接口按内部 fundId 索引，按基金代码查询"
                              "会返回其他基金，不可用",
        })
        out.append({
            "fund_code": r["fund_code"],
            "fund_name": r["fund_name"],
            "manager": r["manager"],
            "documents_obtained": r["official_documents_count"],
            "attempts": attempts,
            "avoid_repeat_note": (
                "本基金不应再重复上述已失败渠道；如要推进需人工介入"
                if r["official_documents_count"] == 0 else
                "已成功渠道可继续使用"),
        })
    return {
        "phase": PHASE,
        "input_head": INPUT_HEAD,
        "channels_evaluated": {
            "amc_official": "管理人官网；3 家成功（博时/中欧/汇添富），"
                            "5 家受限",
            "cninfo": "基金频道不收录场外基金",
            "eid.csrc.gov.cn": "按内部 fundId 索引，代码查询不可用",
        },
        "funds": out,
    }


# ---------------------------------------------------------------- 数据保护
def _fp(conn, table):
    cols = [r[1] for r in conn.execute("pragma table_info(%s)" % table)]
    order = ", ".join(cols)
    h = hashlib.sha256()
    n = 0
    for row in conn.execute("select %s from %s order by %s"
                            % (order, table, order)):
        h.update(("%s\n" % "|".join("" if v is None else str(v)
                                   for v in row)).encode())
        n += 1
    return {"row_count": n, "content_sha256": h.hexdigest()}


def db_snapshot():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        out = {"tables": {}}
        for t in PROTECTED_TABLES:
            out["tables"][t] = _fp(conn, t)
        out["integrity_check"] = conn.execute(
            "pragma integrity_check").fetchone()[0]
        out["foreign_key_check"] = len(
            conn.execute("pragma foreign_key_check").fetchall())
        return out
    finally:
        conn.close()


def guard_protected():
    out = {"prev_raw_count": None, "prev_raw_aggregate_sha256": None,
           "phase12": {}, "prev41": {}, "phase420_json": {}}
    prev = E400 / "raw"
    files = sorted(x for x in prev.glob("*") if x.is_file())
    out["prev_raw_count"] = len(files)
    h = hashlib.sha256()
    for f in files:
        h.update(("%s|%s\n" % (f.name, sha256_file(f))).encode())
    out["prev_raw_aggregate_sha256"] = h.hexdigest()
    for f in sorted((E420 / "raw").glob("*")):
        if f.is_file():
            out["phase12"][f.name] = sha256_file(f)
    for name in ("benchmark_clause_extraction.json",
                 "benchmark_version_timeline.json",
                 "benchmark_evidence_manifest.json"):
        p = E410 / name
        out["prev41"][name] = sha256_file(p) if p.exists() else None
    for name in ("benchmark_versions.json", "benchmark_change_events.json",
                 "benchmark_clauses.json"):
        p = E420 / name
        out["phase420_json"][name] = sha256_file(p) if p.exists() else None
    return out


# ---------------------------------------------------------------- Markdown
def write_matrix_md(matrix, summary):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0 15只基金官方基准证据覆盖矩阵\n")
    A("**输入 HEAD**：`%s`" % INPUT_HEAD)
    A("**生成时间**：%s\n" % datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    A("> 本阶段为全量只读盘点，不重新抓取文件。\n")
    A("---\n")
    A("## 1. 证据状态分布\n")
    A("| 证据状态 | 含义 | 基金数 |")
    A("| --- | --- | ---: |")
    for k, v in EVIDENCE_STATUS.items():
        A("| `%s` | %s | **%d** |"
          % (k, v, summary["evidence_status_distribution"].get(k, 0)))
    A("")
    A("| 汇总项 | 值 |")
    A("| --- | ---: |")
    for k in ("total_funds", "funds_with_official_documents",
              "funds_without_official_documents",
              "funds_complete_official_formula",
              "funds_partial_official_formula",
              "funds_official_doc_no_clause", "funds_no_official_evidence",
              "total_official_documents", "total_canonical_versions",
              "funds_with_effective_date", "funds_with_index_code_known",
              "funds_with_return_type_known", "funds_with_change_notice",
              "funds_requiring_manual_image_review",
              "total_unresolved_items"):
        A("| `%s` | **%s** |" % (k, summary[k]))
    A("")
    A("> **文件数不等于版本数**：官方文件 %d 份，规范化版本仅 %d 个。\n"
      % (summary["total_official_documents"],
         summary["total_canonical_versions"]))
    A("---\n")
    A("## 2. 逐只基金覆盖矩阵\n")
    A("| 代码 | 名称 | 状态 | 文件 | 版本 | 合同 | 招募书 | 历史 | 公式完整 | 权重完整 | 代码已知 | 口径已知 | 变更公告 | 生效日 | 结束日 | 页码验证 | 需看图 |")
    A("| --- | --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    def yn(v):
        return "✅" if v is True else ("❌" if v is False else "—")
    for r in matrix:
        A("| `%s` | %s | `%s` | %d | %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
          % (r["fund_code"], r["fund_name"][:16], r["evidence_status"],
             r["official_documents_count"], r["canonical_version_count"],
             yn(r["current_contract_available"]),
             yn(r["current_prospectus_available"]),
             yn(r["historical_prospectus_available"]),
             yn(r["benchmark_formula_complete"]),
             yn(r["component_weights_complete"]),
             yn(r["benchmark_index_identity_known"]),
             yn(r["benchmark_return_type_known"]),
             yn(r["official_change_notice_available"]),
             yn(r["effective_date_known"]),
             yn(r["historical_end_date_known"]),
             yn(r["clause_page_verified"]),
             yn(r["image_manual_review_required"])))
    A("")
    A("---\n")
    A("## 3. 逐基金未决项\n")
    for r in matrix:
        if not r["unresolved_items"]:
            continue
        A("### %s %s（%s）\n" % (r["fund_code"], r["fund_name"],
                                 r["evidence_status"]))
        for it in r["unresolved_items"]:
            A("- %s" % it)
        A("")
        if r["source_file_ids"]:
            A("来源文件：%s\n" % "、".join(
                "`%s`" % x for x in r["source_file_ids"][:6]))
    A("---\n")
    A("## 4. 门禁\n")
    A("| 门禁 | 值 |")
    A("| --- | --- |")
    g = load(E420 / "manifest.json")["gates"]
    for k, v in g.items():
        if k == "note":
            continue
        A("| `%s` | **%s** |" % (k, str(v).lower()))
    A("")
    (EVID / "fund_coverage_matrix.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_gap_md(gaps, summary):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0 证据缺口登记册\n")
    A("**输入 HEAD**：`%s`\n" % INPUT_HEAD)
    A("---\n")
    A("## 1. 优先级定义\n")
    A("| 优先级 | 定义 | 数量 |")
    A("| --- | --- | ---: |")
    for k, v in PRIORITY_DEF.items():
        A("| **%s** | %s | **%d** |"
          % (k, v, summary["gap_priority_distribution"].get(k, 0)))
    A("")
    A("| 缺口总数 | %d |" % summary["gap_count"])
    A("| --- | ---: |")
    A("")
    A("---\n")
    A("## 2. 缺口明细\n")
    A("| ID | 基金 | 标题 | 优先级 | 可官方解决 | 成本 |")
    A("| --- | --- | --- | --- | --- | --- |")
    for g in gaps:
        A("| `%s` | %s | %s | **%s** | %s | %s |"
          % (g["gap_id"], g["fund_code"] or "全批", g["title"],
             g["priority"],
             "是" if g["officially_solvable"] else "否",
             g["estimated_cost"][:26]))
    A("")
    A("---\n")
    A("## 3. 逐项依据\n")
    for g in gaps:
        A("### %s %s\n" % (g["gap_id"], g["title"]))
        A("- **基金**：`%s`" % (g["fund_code"] or "全批"))
        A("- **优先级**：**%s**（%s）"
          % (g["priority"], g["priority_definition"]))
        A("- **现状**：%s" % g["detail"])
        A("- **优先级依据**：%s" % g["priority_basis"])
        A("- **对复现的影响**：%s" % g["impact_on_reproduction"])
        A("- **是否有官方来源**：%s" % g["official_source_available"])
        A("- **能否官方解决**：%s" % ("是" if g["officially_solvable"] else "否"))
        A("- **获取成本**：%s" % g["estimated_cost"])
        A("- **偏差风险**：%s" % g["bias_risk"])
        A("")
    (EVID / "evidence_gap_register.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_priority_md(gaps, matrix, summary):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0 下一步优先级建议\n")
    A("**输入 HEAD**：`%s`\n" % INPUT_HEAD)
    A("---\n")
    A("## 1. 优先级分布\n")
    A("| 优先级 | 数量 |")
    A("| --- | ---: |")
    for k in ("P0", "P1", "P2", "P3"):
        A("| **%s** | %d |" % (k, summary["gap_priority_distribution"].get(k, 0)))
    A("")
    A("---\n")
    A("## 2. 下一阶段最优先解决的 3 个问题\n")
    top = [g for g in gaps if g["priority"] == "P0"][:1] + \
          [g for g in gaps if g["priority"] == "P1"][:2]
    for i, g in enumerate(top, 1):
        A("### %d. %s（%s，%s）\n" % (i, g["title"], g["fund_code"] or "全批",
                                     g["priority"]))
        A("- **为什么最优先**：%s" % g["priority_basis"])
        A("- **具体动作**：%s" % g["estimated_cost"])
        A("- **可解决性**：%s"
          % ("有官方来源可补齐" if g["officially_solvable"]
             else "官方来源可达但无自动化接口，需人工介入"))
        A("- **风险**：%s" % g["bias_risk"])
        A("")
    A("---\n")
    A("## 3. 不建议继续投入的方向\n")
    A("| 缺口 | 原因 |")
    A("| --- | --- |")
    for g in gaps:
        if g["priority"] == "P3":
            A("| %s（%s） | %s |" % (g["fund_code"] or "全批", g["title"],
                                     g["priority_basis"][:60]))
    A("")
    A("> 这些方向并非无价值，而是**在不使用第三方转载、不降低证据标准**")
    A("> 的前提下，当前无法通过合理成本解决。\n")
    A("---\n")
    A("## 4. 边界声明\n")
    A("- 本阶段只做盘点与优先级决策，**未开始任何新一轮数据抓取**。")
    A("- **没有**把第三方资料升级为官方证据。")
    A("- **没有**把文件发布日期当作基准生效日期。")
    A("- **没有**把局部变更要素当作完整基准版本。")
    A("- **没有**把相同公式的多份文件重复计为多个版本。")
    A("")
    (EVID / "priority_recommendation.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


def write_protection_md(prot, summary):
    L = []
    A = L.append
    A("# 阶段3B-6.2.3.4.3.0 数据保护报告\n")
    A("**输入 HEAD**：`%s`\n" % INPUT_HEAD)
    A("---\n")
    A("## 1. 数据库保护表（只读快照）\n")
    A("| 表 | 行数 | 内容指纹（前24） |")
    A("| --- | ---: | --- |")
    for t, v in prot["db"]["tables"].items():
        A("| `%s` | %d | `%s` |"
          % (t, v["row_count"], v["content_sha256"][:24]))
    A("")
    A("| 检查项 | 值 |")
    A("| --- | --- |")
    A("| `integrity_check` | %s |" % prot["db"]["integrity_check"])
    A("| `foreign_key_check` | %d |" % prot["db"]["foreign_key_check"])
    A("| 数据库写入 | **0** |")
    A("")
    A("---\n")
    A("## 2. 历史证据未被修改\n")
    A("| 项 | 值 |")
    A("| --- | --- |")
    A("| 3B-6.2.3.4.0 原始文件数 | %d |"
      % prot["guard"]["prev_raw_count"])
    A("| 原始文件聚合 SHA256 | `%s` |"
      % prot["guard"]["prev_raw_aggregate_sha256"][:48])
    A("| 3B-6.2.3.4.2.0 的 12 份文件 | %s |"
      % ("全部一致" if prot["phase12_unchanged"] else "**有变化**"))
    A("| 4.1.0 封板 JSON | %s |"
      % ("全部一致" if prot["prev41_unchanged"] else "**有变化**"))
    A("| 4.2.0 版本/事件/条款 JSON | %s |"
      % ("全部一致" if prot["phase420_unchanged"] else "**有变化**"))
    A("")
    A("---\n")
    A("## 3. 本阶段写入范围\n")
    A("| 操作 | 次数 |")
    A("| --- | ---: |")
    A("| 外部网络请求 | **0** |")
    A("| 数据库写入 | **0** |")
    A("| 修改历史原始文件 | **0** |")
    A("| 修改封板报告 | **0** |")
    A("| 修改业务代码 | **0** |")
    A("| 新增文件 | 全部位于 `phase3B6_2_3_4_3_0/` |")
    A("")
    (EVID / "data_protection_report.md").write_text(
        "\n".join(L) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 主流程
def main():
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "logs").mkdir(exist_ok=True)

    before_db = db_snapshot()
    before_guard = guard_protected()

    ev = load_evidence()
    matrix = build_matrix(ev)
    gaps = build_gaps(matrix, ev)
    summary = summarize(matrix, gaps)
    attempts = build_source_attempts(ev, matrix)

    after_db = db_snapshot()
    after_guard = guard_protected()
    diffs = [t for t in PROTECTED_TABLES
             if before_db["tables"][t] != after_db["tables"][t]]
    prot = {
        "db": after_db,
        "db_unchanged": not diffs and after_db["integrity_check"] == "ok",
        "db_differences": diffs,
        "db_write_count": 0,
        "guard": after_guard,
        "phase12_unchanged":
            before_guard["phase12"] == after_guard["phase12"],
        "prev41_unchanged":
            before_guard["prev41"] == after_guard["prev41"],
        "phase420_unchanged":
            before_guard["phase420_json"] == after_guard["phase420_json"],
        "network_requests": 0,
        "gate_status_source": "沿用 4.2.0 manifest 门禁，本阶段未修改",
    }

    now_s = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

    # 1) 覆盖矩阵 JSON
    (EVID / "fund_coverage_matrix.json").write_text(
        json.dumps({
            "phase": PHASE,
            "input_head": INPUT_HEAD,
            "generated_at": now_s,
            "note": ("全量只读盘点；所有字段可追溯到具体文件、SHA 或页码。"
                     "无证据者保持 null/unknown，不推断。"),
            "evidence_status_enum": EVIDENCE_STATUS,
            "summary": summary,
            "funds": matrix,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # 2) 缺口登记 JSON
    (EVID / "evidence_gap_register.json").write_text(
        json.dumps({
            "phase": PHASE,
            "input_head": INPUT_HEAD,
            "generated_at": now_s,
            "priority_definition": PRIORITY_DEF,
            "note": "优先级依据逐项写明，不为提高进度虚高",
            "summary": summary,
            "gaps": gaps,
        }, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # 3) 来源尝试汇总
    (EVID / "source_attempt_summary.json").write_text(
        json.dumps(attempts, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8", newline="\n")

    # 4) Markdown
    write_matrix_md(matrix, summary)
    write_gap_md(gaps, summary)
    write_priority_md(gaps, matrix, summary)
    write_protection_md(prot, summary)

    print(json.dumps({
        "total_funds": summary["total_funds"],
        "complete": summary["funds_complete_official_formula"],
        "partial": summary["funds_partial_official_formula"],
        "no_evidence": summary["funds_no_official_evidence"],
        "manual_review": summary["funds_manual_review_required"],
        "gap_count": summary["gap_count"],
        "P0": summary["p0_count"], "P1": summary["p1_count"],
        "P2": summary["p2_count"], "P3": summary["p3_count"],
    }, ensure_ascii=False, indent=1))
    print("db unchanged:", prot["db_unchanged"],
          "| phase12 unchanged:", prot["phase12_unchanged"],
          "| prev41 unchanged:", prot["prev41_unchanged"],
          "| 420 json unchanged:", prot["phase420_unchanged"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
