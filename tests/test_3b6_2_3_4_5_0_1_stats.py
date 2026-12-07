"""阶段3B-6.2.3.4.5.0.1 指数身份统计口径拆分专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
S5 = ROOT / "reports/evidence" / "phase3B6_2_3_4_5_0"
S42 = ROOT / "reports/evidence" / "phase3B6_2_3_4_2_0"
S44 = ROOT / "reports/evidence" / "phase3B6_2_3_4_4_0"
DB = ROOT / "data" / "fund_agent.db"
CHANGELOG = ROOT / "CHANGELOG.md"
PHASE = "3B-6.2.3.4.5.0.1"


@pytest.fixture(scope="module")
def mx():
    return json.loads((E / "fund_coverage_matrix.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def gp():
    return json.loads((E / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def s(mx):
    return mx["summary"]


def f(mx, code):
    return [x for x in mx["funds"] if x["fund_code"] == code][0]


# ---------------------------------------------------------------- 1-3 三项统计
def test_1_identity_known_is_2(s):
    """1. funds_with_index_identity_known 必须为 2。"""
    assert s["funds_with_index_identity_known"] == 2


def test_2_index_code_known_is_1(s):
    """2. funds_with_index_code_known 必须为 1。"""
    assert s["funds_with_index_code_known"] == 1


def test_3_return_type_known_is_0(s):
    """3. funds_with_return_type_known 必须为 0。"""
    assert s["funds_with_return_type_known"] == 0


def test_3b_monotonic(s):
    """三项统计必须满足 身份 >= 合同代码 >= 收益口径。"""
    assert (s["funds_with_index_identity_known"]
            >= s["funds_with_index_code_known"]
            >= s["funds_with_return_type_known"])


# ---------------------------------------------------------------- 4-6 050002
def test_4_050002_identity_true(mx):
    """4. 050002 身份映射为 true。"""
    assert f(mx, "050002")["benchmark_index_identity_known"] is True


def test_5_050002_contract_code_false(mx):
    """5. 050002 contract_specifies_index_code 为 false。"""
    assert f(mx, "050002")["contract_specifies_index_code"] is False


def test_6_050002_contract_return_false(mx):
    """6. 050002 contract_specifies_return_type 为 false。"""
    assert f(mx, "050002")["contract_specifies_return_type"] is False
    assert f(mx, "050002")["benchmark_return_type_known"] is False


# ---------------------------------------------------------------- 7-8 001938
def test_7_001938_counted_as_contract_code(mx, s):
    """7. 001938 仍计入合同明确指定指数代码基金数。"""
    r = f(mx, "001938")
    assert r["contract_specifies_index_code"] is True
    # 依据必须可追溯到合同原文
    src = r["contract_specifies_index_code_source"]
    assert src["evidence_file"] == "001938_contract_20261130.pdf"
    assert src["evidence_page"] == 52
    assert src["source_level"].startswith("L1")
    # 统计上确实只有它一个计入
    counted = [x["fund_code"] for x in mx["funds"]
               if x.get("contract_specifies_index_code") is True]
    assert counted == ["001938"], counted
    assert s["funds_with_index_code_known"] == len(counted)


def test_8_not_computed_from_identity(mx, s):
    """8. 不得用 benchmark_index_identity_known 直接计算合同代码数量。"""
    identity = [x["fund_code"] for x in mx["funds"]
                if x.get("benchmark_index_identity_known") is True]
    contract = [x["fund_code"] for x in mx["funds"]
                if x.get("contract_specifies_index_code") is True]
    assert set(identity) == {"001938", "050002"}
    assert contract == ["001938"]
    # 若仍按 identity 计算，会得到 2；实际必须是 1
    assert s["funds_with_index_code_known"] == len(contract) == 1
    assert s["funds_with_index_code_known"] != len(identity)
    # 定义必须写明不得串用
    defs = s["index_statistics_definitions"]
    assert "不得仅因" in defs["funds_with_index_code_known"]


# ---------------------------------------------------------------- 9-10 文档一致
def test_9_json_md_three_stats(s, mx):
    """9. JSON 与 Markdown 三项统计完全一致。"""
    md = (E / "fund_coverage_matrix.md").read_text(encoding="utf-8")
    for label, key in (
        ("指数身份映射已知基金数", "funds_with_index_identity_known"),
        ("合同明确指定指数代码基金数", "funds_with_index_code_known"),
        ("收益口径已知基金数", "funds_with_return_type_known"),
    ):
        m = re.search(r"\|\s*\*\*%s\*\*\s*\|\s*\*\*(\d+)\*\*\s*\|" % label, md)
        assert m, ("MD 缺少该统计行", label)
        assert int(m.group(1)) == s[key], (label, m.group(1), s[key])
    # 不得再把前两项合并成一个指标
    assert md.count("指数身份映射已知基金数") == 1
    assert md.count("合同明确指定指数代码基金数") == 1


def test_10_changelog_three_stats(s):
    """10. CHANGELOG 本阶段三项统计完全一致。"""
    text = CHANGELOG.read_text(encoding="utf-8")
    m = re.search(r"^## .*?%s.*$" % re.escape(PHASE), text, re.M)
    assert m, "CHANGELOG 必须有本阶段区块"
    nxt = re.search(r"^## ", text[m.end():], re.M)
    block = text[m.start(): m.end() + nxt.start() if nxt else len(text)]

    for key, want in (
        ("funds_with_index_identity_known",
         s["funds_with_index_identity_known"]),
        ("funds_with_index_code_known", s["funds_with_index_code_known"]),
        ("funds_with_return_type_known",
         s["funds_with_return_type_known"]),
    ):
        mm = re.search(
            r"\|\s*`%s`\s*\|[^|]*\|\s*\*\*(\d+)" % re.escape(key), block)
        assert mm, ("CHANGELOG 缺少该统计行", key)
        assert int(mm.group(1)) == want, (key, mm.group(1), want)


# ---------------------------------------------------------------- 11-14
def test_11_g002_still_unresolved(gp):
    """11. G002 仍 unresolved、P1。"""
    g2 = [x for x in gp["gaps"] if x["gap_id"] == "G002"][0]
    assert g2["status"] == "unresolved"
    assert g2["priority"] == "P1"


def test_12_g002_return_unknown(gp, mx):
    """12. G002 收益口径仍 unknown。"""
    g2 = [x for x in gp["gaps"] if x["gap_id"] == "G002"][0]
    assert g2["benchmark_return_type_known"] is False
    assert f(mx, "050002")["benchmark_return_type_known"] is False
    # 不得把指数自身收益类型写成合同指定
    assert g2["index_identity_evidence"]["contract_specifies_return_type"] is False


def test_13_g004_still_p1_unresolved(gp):
    """13. G004 仍 P1、unresolved，未被改动。"""
    g4 = [x for x in gp["gaps"] if x["gap_id"] == "G004"][0]
    assert g4["priority"] == "P1"
    assert g4.get("status") != "resolved"
    assert g4["fund_code"] == "161005"


def test_14_priority_next_is_g004(gp):
    """14. 优先级报告的下一项实际工作为 G004。"""
    t = (E / "priority_recommendation.md").read_text(encoding="utf-8")
    assert "下一项实际可执行的证据获取任务" in t
    i = t.find("下一项实际可执行的证据获取任务")
    seg = t[i:i + 500]
    assert "G004" in seg, seg[:200]
    assert "161005" in seg
    # G002 描述必须含禁止推定表述
    assert "不能将指数身份映射推定为基金合同指定" in t
    # G002 与 G004 均须仍为 P1
    by = {g["gap_id"]: g for g in gp["gaps"]}
    assert by["G002"]["priority"] == "P1"
    assert by["G004"]["priority"] == "P1"


# ---------------------------------------------------------------- 15-18 保护
def test_15_other_funds_untouched(mx):
    """15. 其他基金数据未修改。"""
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    assert len(mx["funds"]) == 15
    for r in mx["funds"]:
        if r["fund_code"] in expect:
            assert r["official_documents_count"] == expect[r["fund_code"]], \
                r["fund_code"]
        else:
            assert r["official_documents_count"] == 0, r["fund_code"]
    # 不得给其他基金虚构 contract 字段
    for r in mx["funds"]:
        if r["fund_code"] not in ("001938", "050002"):
            assert "contract_specifies_index_code" not in r, r["fund_code"]
    assert mx["summary"]["total_official_documents"] == 208
    assert mx["summary"]["total_canonical_versions"] == 10


def test_16_no_database_write():
    """16. 数据库未写入。"""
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


def test_17_raw_sha_unchanged():
    """17. 原始文件 SHA 未改变。"""
    # 050002 六份 docx
    man = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    d6 = [d for d in man["documents"] if d["fund_code"] == "050002"]
    assert len(d6) == 6
    for d in d6:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]
    # 中证指数三份 JSON（未重新请求）
    m5 = json.loads((S5 / "source_manifest.json").read_text(encoding="utf-8"))
    assert m5["total_files"] == 3
    for src in m5["sources"]:
        p = ROOT / src["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == src["sha256"], \
            src["index_code"]
    # 001938 五份
    m44 = json.loads((S44 / "file_manifest.json").read_text(encoding="utf-8"))
    for d in m44["documents"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]


def test_18_gates_closed():
    """18. 门禁继续关闭。"""
    mf = json.loads((S42 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 19 反假
def test_19_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            e = node.test
            if isinstance(e, ast.Constant) and e.value is True:
                raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_19b_no_empty_collection(s, mx, gp):
    assert len(mx["funds"]) == 15
    assert len(gp["gaps"]) == 14
    assert s["index_statistics_definitions"]
    assert len(s["index_statistics_definitions"]) == 3


def test_19c_no_keyword_only(mx, gp):
    """19c. 不靠关键词：核验真实字段关系。"""
    # 三项统计必须与明细逐项可复算
    s = mx["summary"]
    assert s["funds_with_index_identity_known"] == sum(
        1 for r in mx["funds"]
        if r.get("benchmark_index_identity_known") is True)
    assert s["funds_with_index_code_known"] == sum(
        1 for r in mx["funds"]
        if r.get("contract_specifies_index_code") is True)
    assert s["funds_with_return_type_known"] == sum(
        1 for r in mx["funds"]
        if r.get("benchmark_return_type_known") is True)
    # 三者不得相等（否则说明口径没拆开）
    assert len({s["funds_with_index_identity_known"],
                s["funds_with_index_code_known"],
                s["funds_with_return_type_known"]}) == 3
    # 050002 的合同代码证据必须为空（无原文）
    r5 = [r for r in mx["funds"] if r["fund_code"] == "050002"][0]
    assert r5["contract_specifies_index_code_source"]["evidence_file"] is None
    # 001938 必须有原文页码
    r1 = [r for r in mx["funds"] if r["fund_code"] == "001938"][0]
    assert r1["contract_specifies_index_code_source"]["evidence_page"] == 52
