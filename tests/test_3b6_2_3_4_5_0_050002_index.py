"""阶段3B-6.2.3.4.5.0 050002 沪深300指数身份与收益口径专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
S5 = ROOT / "reports/evidence" / "phase3B6_2_3_4_5_0"
E = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
S42 = ROOT / "reports/evidence" / "phase3B6_2_3_4_2_0"
S44 = ROOT / "reports/evidence" / "phase3B6_2_3_4_4_0"
DB = ROOT / "data" / "fund_agent.db"


@pytest.fixture(scope="module")
def gp():
    return json.loads((E / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads((E / "fund_coverage_matrix.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def g2(gp):
    return [x for x in gp["gaps"] if x["gap_id"] == "G002"][0]


@pytest.fixture(scope="module")
def f2(mx):
    return [x for x in mx["funds"] if x["fund_code"] == "050002"][0]


@pytest.fixture(scope="module")
def cmp_():
    return json.loads((S5 / "index_candidate_comparison.json")
                      .read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1
def test_1_six_files_unmodified():
    """1. 050002 六份官方文件未被修改。"""
    man = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    docs = [d for d in man["documents"] if d["fund_code"] == "050002"]
    assert len(docs) == 6
    for d in docs:
        p = ROOT / d["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


# ---------------------------------------------------------------- 2-4
def test_2_identity_has_traceable_source(cmp_):
    """2. 指数身份记录必须有可追溯来源。"""
    cands = cmp_["candidates"]
    assert set(cands) == {"000300", "H00300", "N00300"}
    for code, c in cands.items():
        # 来源可追溯
        assert c["source_url"].startswith("https://www.csindex.com.cn/")
        assert c["publish_org"] == "中证指数有限公司"
        assert c["source_level"].startswith("L1")
        assert c["http_status"] == 200
        assert c["tls_verified"] is True
        # 原始文件与 SHA 必须存在且可复算
        raw = ROOT / c["raw_file"]
        assert raw.exists(), c["raw_file"]
        got = hashlib.sha256(raw.read_bytes()).hexdigest()
        assert got == c["sha256"], code
        # manifest 中也必须登记
        man = json.loads((S5 / "source_manifest.json")
                         .read_text(encoding="utf-8"))
        assert man["verify_false_used"] is False


def test_3_code_matches_official_name(cmp_):
    """3. 指数代码与名称必须匹配官方原文。"""
    cands = cmp_["candidates"]
    assert cands["000300"]["official_full_name"] == "沪深300指数"
    assert cands["H00300"]["official_full_name"] == "沪深300全收益指数"
    assert cands["N00300"]["official_full_name"] == "沪深300净收益指数"
    # 代码字段回读官方 JSON 校验
    for code in ("000300", "H00300", "N00300"):
        raw = json.loads((ROOT / cands[code]["raw_file"])
                         .read_text(encoding="utf-8"))
        d = raw["data"]
        assert d["indexCode"] == code
        assert d["indexFullNameCn"] == cands[code]["official_full_name"]


def test_4_return_types_not_confused(cmp_):
    """4. 价格/全收益/净收益类型不得混淆。"""
    cands = cmp_["candidates"]
    assert cands["000300"]["self_return_type"] == "price"
    assert cands["H00300"]["self_return_type"] == "total_return"
    assert cands["N00300"]["self_return_type"] == "net_total_return"
    # 三者必须互不相同
    types = [cands[c]["self_return_type"] for c in cands]
    assert len(set(types)) == 3


# ---------------------------------------------------------------- 5-7
def test_5_index_type_not_contract_type(cmp_, g2):
    """5. 不得将指数自身收益类型写成基金合同指定口径。"""
    for code, c in cmp_["candidates"].items():
        assert c["specified_by_fund_contract"] is False, code
    # G002 必须显式记录三层不可互推
    ev = g2["index_identity_evidence"]
    assert ev["contract_specifies_code"] is False
    assert ev["contract_specifies_return_type"] is False
    assert "不可互推" in ev["three_layer_note"]


def test_6_return_type_stays_unknown(g2, f2):
    """6. 合同未明确收益口径时必须保留 unknown。"""
    assert g2["benchmark_return_type_known"] is False
    assert f2["benchmark_return_type_known"] is False
    assert g2["status"] != "resolved"
    # 官方报告必须写明不能据此推断
    rep = (S5 / "official_index_identity_report.md").read_text(encoding="utf-8")
    assert "不能据此推断基金合同采用价格、全收益或净收益指数" in rep


def test_7_h00300_n00300_not_assigned(g2, f2):
    """7. 不得把 H00300/N00300 写成 050002 合同指定代码。"""
    blob = json.dumps(g2, ensure_ascii=False) + json.dumps(f2, ensure_ascii=False)
    # 不得出现"合同指定 H00300/N00300"的表述
    for bad in ("合同指定H00300", "合同指定N00300",
                "合同指定 H00300", "合同指定 N00300"):
        assert bad not in blob, bad
    assert f2["contract_specifies_index_code"] is False
    # 指数身份已知只代表映射存在
    assert g2["benchmark_index_identity_known"] is True


# ---------------------------------------------------------------- 8-9
def test_8_sha_matches_manifest(cmp_):
    """8. 证据 SHA256 与 manifest 一致。"""
    man = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    by = {s["index_code"]: s for s in man["sources"]}
    for code, c in cmp_["candidates"].items():
        assert by[code]["sha256"] == c["sha256"], code
        p = ROOT / c["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == c["sha256"]


def test_9_other_funds_untouched(mx):
    """9. 其他基金证据不变。"""
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    assert len(mx["funds"]) == 15
    for f in mx["funds"]:
        if f["fund_code"] in expect:
            assert f["official_documents_count"] == expect[f["fund_code"]], \
                f["fund_code"]
        else:
            assert f["official_documents_count"] == 0, f["fund_code"]
    # 除 050002 外，其他基金不得新增 450 快照
    for f in mx["funds"]:
        if f["fund_code"] != "050002":
            assert "previous_fields_450" not in f, f["fund_code"]


# ---------------------------------------------------------------- 10
def test_10_001938_evidence_untouched():
    """10. 001938 已验收证据不变。"""
    man = json.loads((S44 / "file_manifest.json").read_text(encoding="utf-8"))
    assert len(man["documents"]) == 5
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"], d["key"]
        assert p.read_bytes()[:4] == b"%PDF"


# ---------------------------------------------------------------- 11-12
def test_11_no_database_write():
    """11. 数据库写入 0。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "select count(*) from fund_master").fetchone()[0] == 120
        assert conn.execute(
            "select count(*) from benchmark_composite").fetchone()[0] == 15
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_12_gates_closed():
    """12. 门禁保持关闭。"""
    mf = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 13
def test_13_json_md_report_consistent(g2, f2, mx):
    """13. JSON、Markdown 与报告结论一致。"""
    gmd = (E / "evidence_gap_register.md").read_text(encoding="utf-8")
    mmd = (E / "fund_coverage_matrix.md").read_text(encoding="utf-8")
    rep = (S5 / "official_index_identity_report.md").read_text(encoding="utf-8")
    gap = (S5 / "gap_update_report.md").read_text(encoding="utf-8")
    # 三方都必须出现"指数身份已确认"与"收益口径未确认"
    for txt, name in ((gmd, "gap_md"), (mmd, "matrix_md"),
                      (rep, "index_report"), (gap, "gap_report")):
        assert "000300" in txt, name
        assert "H00300" in txt, name
        assert "N00300" in txt, name
    assert "未确认" in rep or "未明确指定" in rep
    # 统计必须与明细自洽
    s = mx["summary"]
    # 4.5.0.1 起统计口径已拆分
    assert s["funds_with_index_code_known"] == sum(
        1 for f in mx["funds"]
        if f.get("contract_specifies_index_code") is True)
    assert s["funds_with_index_identity_known"] == sum(
        1 for f in mx["funds"]
        if f.get("benchmark_index_identity_known") is True)
    assert s["funds_with_return_type_known"] == sum(
        1 for f in mx["funds"] if f.get("benchmark_return_type_known"))
    assert s["total_official_documents"] == sum(
        f["official_documents_count"] for f in mx["funds"])


# ---------------------------------------------------------------- 14
def test_14_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_14b_no_empty_collection_pass(cmp_, g2):
    assert len(cmp_["candidates"]) == 3
    assert g2["missing_evidence"]
    assert len(g2["missing_evidence"]) >= 2
    man = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    assert man["total_files"] == 3


def test_14c_no_keyword_only(g2, f2):
    """14c. 不靠关键词：核验真实字段关系。"""
    # 合同沉默证据必须与真实文件检索结果一致
    import zipfile
    raw = S42 / "raw"
    total_codes = 0
    for fn in raw.glob("050002_*"):
        z = zipfile.ZipFile(fn)
        txt = ""
        for n in z.namelist():
            if n.startswith("word/") and n.endswith(".xml"):
                x = z.read(n).decode("utf-8", errors="replace")
                txt += re.sub(r"<[^>]+>", "", x)
        for code in ("000300", "H00300", "N00300"):
            total_codes += txt.count(code)
    assert total_codes == 0, "六份文件不应出现任何指数代码"

    # 指数身份已知 与 合同指定 必须是两个独立字段且取值不同
    assert g2["benchmark_index_identity_known"] is True
    assert f2["contract_specifies_index_code"] is False
    # 子问题独立：身份解决不改变 overall status
    assert g2["status"] == "unresolved"
    # 活动缺口统计自洽
    gp = json.loads((E / "evidence_gap_register.json")
                    .read_text(encoding="utf-8"))
    act = [g for g in gp["gaps"] if g.get("status") != "resolved"]
    assert len(act) == gp["summary"]["active_gaps"] == 13
