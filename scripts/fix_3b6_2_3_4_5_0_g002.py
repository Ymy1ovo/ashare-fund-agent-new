"""阶段3B-6.2.3.4.5.0 G002 指数身份证据入账。

只更新 050002/G002 的指数身份相关字段与统计，不改其他基金。
收益口径保持 unknown，G002 不标记 resolved。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
S5 = ROOT / "reports/evidence/phase3B6_2_3_4_5_0"

PHASE = "3B-6.2.3.4.5.0"
INPUT_HEAD = "9f6322097ceb02c6ab57c4edee66a25948de9de2"
FUND = "050002"

IDENTITY_BASIS = (
    "中证指数有限公司官方接口逐码核验："
    "000300 官方全称「沪深300指数」（CSI 300 Index，2005-04-08 发布）；"
    "H00300 官方全称「沪深300全收益指数」（CSI 300 Total Return Index）；"
    "N00300 官方全称「沪深300净收益指数」（CSI 300 Net Total Return Index，"
    "2013-02-08 发布）。三者同基日 2004-12-31、同基点 1000，"
    "为同一批样本股的不同收益处理版本。"
)

CONTRACT_SILENT = (
    "050002 现行合同（2026-11-30）、现行招募说明书及 4 份历史招募说明书"
    "（合计 6 份，覆盖 2024-09 至 2026-11）原文**均未出现**任何指数代码"
    "（000300/H00300/N00300 检索计数均为 0），也**均未出现**"
    "「价格指数」「全收益」「净收益指数」等收益口径表述（计数均为 0）。"
    "基准表述六份完全一致：「95%的沪深300指数加5%的银行同业存款利率」。"
)


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def dump(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8", newline="\n")


def build_resolution(gaps):
    g2 = [g for g in gaps if g["gap_id"] == "G002"][0]
    # 保存更新前快照
    if "previous_fields_450" not in g2:
        g2["previous_fields_450"] = {
            "title": g2["title"],
            "detail": g2["detail"],
            "officially_solvable": g2["officially_solvable"],
            "solvable_basis_type": g2["solvable_basis_type"],
            "solvable_basis": g2.get("solvable_basis"),
            "benchmark_index_identity_known":
                g2.get("benchmark_index_identity_known"),
            "benchmark_return_type_known":
                g2.get("benchmark_return_type_known"),
            "status": g2.get("status"),
        }

    # 指数身份部分：已由官方证据解决（仅身份，不含合同指定）
    g2["title"] = "指数收益口径未知（指数身份已确认）"
    g2["detail"] = (
        "合同原文写作「95%的沪深300指数加5%的银行同业存款利率」，"
        "未出现指数代码，也未标明价格/全收益口径。"
        "**本轮已通过中证指数有限公司官方资料确认沪深300系列三个代码的身份**，"
        "但**基金合同是否指定其中某一代码、采用何种收益口径，仍未确认**。")
    g2["benchmark_index_identity_known"] = True
    g2["benchmark_return_type_known"] = False
    g2["index_identity_evidence"] = {
        "phase": PHASE,
        "source_org": "中证指数有限公司",
        "source_level": "L1（指数编制机构官方）",
        "tls_verified": True,
        "verify_false_used": False,
        "mapping": {
            "000300": {"name": "沪深300指数", "return_type": "price"},
            "H00300": {"name": "沪深300全收益指数",
                       "return_type": "total_return"},
            "N00300": {"name": "沪深300净收益指数",
                       "return_type": "net_total_return"},
        },
        "identity_basis": IDENTITY_BASIS,
        "contract_silence_evidence": CONTRACT_SILENT,
        "contract_specifies_code": False,
        "contract_specifies_return_type": False,
        "three_layer_note": (
            "指数身份（第1层）与指数自身收益类型（第2层）已确认；"
            "基金合同指定口径（第3层）未确认。三层不可互推。"),
    }
    # 仍然未解决
    g2["status"] = "unresolved"
    g2["missing_evidence"] = [
        "基金合同是否指定具体指数代码（000300/H00300/N00300）："
        "6 份官方文件原文均未出现代码",
        "基金合同是否指定价格/全收益/净收益口径："
        "6 份官方文件原文均未出现口径表述",
        "可据以推定合同口径的合规官方原文：目前不存在",
    ]
    g2["resolved_scope"] = (
        "已解决部分：沪深300系列三个指数的官方身份与各自收益类型；"
        "指数代码与名称的官方映射。")
    g2["unresolved_scope"] = (
        "未解决部分：基金合同实际指定哪一个代码、采用何种收益口径。"
        "**指数身份确认不等于合同指定确认。**")
    g2["officially_solvable"] = False
    g2["solvable_basis_type"] = "material_lacks_information"
    g2["solvable_basis"] = (
        "指数身份与收益类型已由官方资料确认（第1、2层）；"
        "但基金合同层面（第3层）无任何代码或口径表述，"
        "属于材料本身未载明，非获取路径问题。")
    g2["fields_updated_phase"] = PHASE
    g2["fields_updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    return g2


def update_matrix(funds):
    f = [x for x in funds if x["fund_code"] == FUND][0]
    if "previous_fields_450" not in f:
        f["previous_fields_450"] = {
            "benchmark_index_identity_known":
                f.get("benchmark_index_identity_known"),
            "benchmark_return_type_known":
                f.get("benchmark_return_type_known"),
            "evidence_status": f.get("evidence_status"),
            "unresolved_items": list(f.get("unresolved_items") or []),
            "official_documents_count": f.get("official_documents_count"),
        }
    # 指数身份已知：有官方映射
    f["benchmark_index_identity_known"] = True
    # 收益口径仍未知
    f["benchmark_return_type_known"] = False
    # 文件数与版本数不变
    f["index_identity_note"] = (
        "指数身份已由中证指数有限公司官方资料确认："
        "000300=沪深300指数（价格）、H00300=沪深300全收益指数、"
        "N00300=沪深300净收益指数。"
        "**但 050002 合同 6 份原文均未出现代码，也未指明收益口径，"
        "故 benchmark_return_type_known 仍为 false。**")
    f["index_identity_source_files"] = [
        "raw/csindex_000300_basic.json",
        "raw/csindex_H00300_basic.json",
        "raw/csindex_N00300_basic.json",
    ]
    f["contract_specifies_index_code"] = False
    f["contract_specifies_return_type"] = False
    f["unresolved_items"] = [
        "合同是否指定具体指数代码（000300/H00300/N00300）：6 份原文均未出现代码",
        "合同是否指定价格/全收益/净收益口径：6 份原文均未出现口径表述",
    ]
    f["ledger_updated_phase"] = PHASE
    return f


def recompute(mx, gp):
    """全局统计动态重算。"""
    funds = mx["funds"]
    s = mx["summary"]
    s["total_funds"] = len(funds)
    s["total_official_documents"] = sum(
        f["official_documents_count"] for f in funds)
    s["total_canonical_versions"] = sum(
        f["canonical_version_count"] for f in funds)
    s["funds_with_index_code_known"] = sum(
        1 for f in funds if f.get("benchmark_index_identity_known"))
    s["funds_with_return_type_known"] = sum(
        1 for f in funds if f.get("benchmark_return_type_known"))
    d = {}
    for f in funds:
        e = f.get("evidence_status")
        d[e] = d.get(e, 0) + 1
    s["evidence_status_distribution"] = d
    for k in ("complete_official_formula", "partial_official_formula",
              "no_official_evidence", "manual_review_required",
              "third_party_only", "official_doc_no_clause"):
        s["funds_" + k] = d.get(k, 0)
    s["total_unresolved_items"] = sum(
        len(f.get("unresolved_items") or []) for f in funds)
    gs = gp["summary"]
    for k in ("total_gaps", "resolved_gaps", "active_gaps",
              "priority_distribution", "active_priority_distribution",
              "active_p0_count", "active_p1_count", "active_p2_count",
              "active_p3_count"):
        s[k] = gs[k]
    s["gap_count"] = gs["total_gaps"]
    s["resolved_gap_count"] = gs["resolved_gaps"]
    s["active_gap_count"] = gs["active_gaps"]
    for k in ("P0", "P1", "P2", "P3"):
        s["%s_count" % k.lower()] = gs["priority_distribution"].get(k, 0)
    return s


def main():
    gp_path = EVID / "evidence_gap_register.json"
    gp = load(gp_path)
    gaps = gp["gaps"]
    assert len(gaps) == 14
    g2 = build_resolution(gaps)
    print("G002 status=%s index_known=%s return_known=%s"
          % (g2["status"], g2["benchmark_index_identity_known"],
             g2["benchmark_return_type_known"]))

    gp["phase"] = PHASE
    gp["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    gp["input_head"] = INPUT_HEAD
    gp["phase_note_450"] = (
        "阶段3B-6.2.3.4.5.0：核验 050002 沪深300指数身份与收益口径。"
        "指数身份（第1层）与指数自身收益类型（第2层）已由中证指数有限公司"
        "官方资料确认；基金合同指定口径（第3层）仍未确认。"
        "G002 保持 unresolved，收益口径保持 unknown。")

    mx_path = EVID / "fund_coverage_matrix.json"
    mx = load(mx_path)
    f = update_matrix(mx["funds"])
    print("050002 docs=%d index_known=%s return_known=%s"
          % (f["official_documents_count"],
             f["benchmark_index_identity_known"],
             f["benchmark_return_type_known"]))

    mx["phase"] = PHASE
    mx["generated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    mx["input_head"] = INPUT_HEAD
    s = recompute(mx, gp)
    print("统计: docs=%d index_known=%d return_known=%d"
          % (s["total_official_documents"], s["funds_with_index_code_known"],
             s["funds_with_return_type_known"]))

    dump(gp_path, gp)
    dump(mx_path, mx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
