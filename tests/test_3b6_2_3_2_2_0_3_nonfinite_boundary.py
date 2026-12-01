"""阶段3B-6.2.3.2.2.0.3 起点填充数值比较非有限值边界修复专项测试。

验证 ``_numeric()`` 对 NaN / 正无穷 / 负无穷 / 溢出整数的处理：
全部归为「无法解析」，进而在 7 字段判定中产生 ``insufficient_fields``，
绝不因为「两侧都是非有限值」而被判成 ``confirmed_start_padding``。
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit_3b6_2_3_2_2_0_publication as au  # noqa: E402

REPORTS = ROOT / "reports"
EV = REPORTS / "evidence" / "phase3B6_2_3_2_2_0"
OLD_JSON = REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.json"
NEW_JSON = REPORTS / "phase3B6_2_3_2_2_0_1_publication_semantics_audit.json"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")

TASK_BASELINE = "d29507b85657bbcabe08a26ea0bcc0c4411b19d3"

FIELDS = ("open", "high", "low", "close", "change", "changePct", "tradingVol")


def _row(**kw) -> dict:
    base = {"tradeDate": "20240101", "open": 1.0, "high": 2.0, "low": 0.5,
            "close": 1.5, "change": 0.1, "changePct": 1.0,
            "tradingVol": 100.0}
    base.update(kw)
    return base


# ============================================================ 1. _numeric 非有限值
@pytest.mark.parametrize("raw", [
    "inf", "-inf", "Inf", "-Inf", "INF", "-INF", "+inf",
    "infinity", "-infinity", "Infinity", "-Infinity",
    "nan", "NaN", "NAN", "-nan", "+nan",
    "1e400", "-1e400", "1e1000",
])
def test_nonfinite_string_is_unparseable(raw):
    """1-3. 正/负无穷与 NaN 的字符串形式全部视为无法解析。"""
    assert au._numeric(raw) is au._UNPARSEABLE


@pytest.mark.parametrize("raw", [
    float("inf"), float("-inf"), float("nan"),
])
def test_nonfinite_float_is_unparseable(raw):
    """3. 正负无穷与 NaN 的浮点数形式全部视为无法解析。"""
    assert au._numeric(raw) is au._UNPARSEABLE


def test_overflow_int_is_unparseable():
    """超大整数转 float 溢出 → 不得视为有效数值。"""
    with pytest.raises(OverflowError):
        float(10 ** 400)
    assert au._numeric(10 ** 400) is au._UNPARSEABLE
    assert au._numeric(-(10 ** 400)) is au._UNPARSEABLE


def test_float_max_still_finite():
    """有限极值仍是有效数值，不得被误杀。"""
    assert au._numeric(float("1.7976931348623157e308")) == \
        float("1.7976931348623157e308")
    assert au._numeric(1e308) == 1e308


def test_bool_still_unparseable():
    """bool 仍按类型异常处理（未因本次修复而放松）。"""
    assert au._numeric(True) is au._UNPARSEABLE
    assert au._numeric(False) is au._UNPARSEABLE


def test_non_numeric_types_still_unparseable():
    for bad in ([], {}, (), object(), None):
        if bad is None:
            continue
        assert au._numeric(bad) is au._UNPARSEABLE


# ============================================================ 2. 有限数值规则不变
@pytest.mark.parametrize("a,b,expect_equal", [
    (1, 1, True),
    (1, 1.0, True),
    (1.5, 1.5, True),
    ("1.5", 1.5, True),
    (" 2 ", 2, True),
    ("-3", -3.0, True),
    ("1e3", 1000, True),
    (0.1 + 0.2, 0.30000000000000004, True),
    (1, 2, False),
    (1.5, 1.5000001, False),
    ("-0", 0, True),
])
def test_finite_comparison_rules_unchanged(a, b, expect_equal):
    """4. 正常有限数值的比较规则不得改变。"""
    na, nb = au._numeric(a), au._numeric(b)
    assert na is not au._UNPARSEABLE
    assert nb is not au._UNPARSEABLE
    assert (na == nb) is expect_equal


def test_finite_values_compare_through_field_comparator():
    assert au._compare_field({"close": 1.5}, {"close": "1.5"}, "close")[0] \
        == "equal"
    assert au._compare_field({"close": 1}, {"close": 2}, "close")[0] \
        == "different"


# ============================================================ 3. 七字段判定 → insufficient
@pytest.mark.parametrize("bad", [
    "inf", "-inf", float("inf"), float("-inf"), float("nan"), "nan",
    10 ** 400,
])
def test_nonfinite_field_yields_insufficient_fields(bad):
    """非有限值出现在任一关键字段 → insufficient_fields。"""
    rows = [_row(), _row(tradeDate="20240102", close=bad)]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False
    assert info["padding_date"] is None
    assert info["copied_from"] is None
    assert "close" in info["unparseable_fields"]


def test_nonfinite_on_both_sides_still_insufficient():
    """两侧同为 inf 也不得判 confirmed——这正是本次修复的核心。"""
    rows = [_row(close=float("inf")),
            _row(tradeDate="20240102", close=float("inf"))]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False
    assert "close" in info["unparseable_fields"]
    assert "close" not in info["equal_fields"]


def test_both_nan_still_insufficient():
    rows = [_row(close=float("nan")),
            _row(tradeDate="20240102", close=float("nan"))]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False


def test_all_seven_nonfinite_is_insufficient():
    bad = {f: float("inf") for f in FIELDS}
    rows = [_row(**bad), _row(tradeDate="20240102", **bad)]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False
    assert set(info["unparseable_fields"]) == set(FIELDS)
    assert info["equal_fields"] == []


def test_overflow_int_field_not_confirmed():
    """超大整数溢出 → 不得判为 confirmed_start_padding。"""
    rows = [_row(tradingVol=10 ** 400),
            _row(tradeDate="20240102", tradingVol=10 ** 400)]
    info = au.detect_start_padding(rows)
    assert info["status"] != "confirmed_start_padding"
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False


def test_finite_padding_still_confirmed():
    """有限数值全部一致时仍判 confirmed，未因本次修复而收紧过度。"""
    rows = [_row(), _row(tradeDate="20240102")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"
    assert set(info["equal_fields"]) == set(FIELDS)


def test_nonfinite_vs_finite_is_not_confirmed():
    """一侧 inf 一侧有限值 → 无法解析（不是 different），仍是 insufficient。"""
    rows = [_row(close=float("inf")),
            _row(tradeDate="20240102", close=1.5)]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False


# ============================================================ 4. strip_padding 不变
def test_strip_padding_keeps_insufficient_nonfinite():
    rows = [_row(close=float("inf")),
            _row(tradeDate="20240102", close=float("inf")),
            _row(tradeDate="20240103")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert len(au.strip_padding(rows, info)) == 3


def test_strip_padding_still_removes_confirmed():
    rows = [_row(), _row(tradeDate="20240102"), _row(tradeDate="20240103")]
    assert len(au.strip_padding(rows)) == 2


# ============================================================ 5. 真实证据结果不变
@pytest.mark.parametrize("tag,pad_date,copied_from", [
    ("fill_start_holiday", "20050101", "20050104"),
    ("fill_2024_newyear", "20240101", "20240102"),
    ("fill_weekend_sat", "20240302", "20240304"),
])
def test_verified_cases_unchanged(tag, pad_date, copied_from):
    rows = au.load_raw(tag)["data"]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"
    assert info["padding_date"] == pad_date
    assert info["copied_from"] == copied_from


def test_real_workday_still_not_confirmed():
    rows = au.load_raw("fill_2024_workday")["data"]
    assert au.detect_start_padding(rows)["status"] == "not_confirmed"


def test_twelve_candidates_unchanged():
    """12 只候选的起点填充结果与上一轮完全一致。"""
    doc = json.loads(NEW_JSON.read_text(encoding="utf-8"))
    recorded = {c["tr_code"]: c
                for c in doc["start_padding_recheck"]["candidates"]}
    total_stripped = 0
    for code in au.CANDIDATES:
        rows = au.load_raw(f"full_{code}")["data"]
        info = au.detect_start_padding(rows)
        assert info["status"] == "confirmed_start_padding"
        assert info["padding_date"] == "20040101"
        rec = recorded[code]
        assert rec["status"] == info["status"]
        assert rec["detected"] == info["detected"]
        assert rec["padding_date"] == info["padding_date"]
        assert rec["copied_from"] == info["copied_from"]
        assert rec["stripped_rows"] == 1
        total_stripped += 1
    assert total_stripped == 12


def test_no_nonfinite_in_real_evidence():
    """真实原始响应中不得出现非有限值（修复不应影响真实数据）。"""
    bad = []
    for code in au.CANDIDATES:
        rows = au.load_raw(f"full_{code}")["data"]
        for r in rows:
            for f in FIELDS:
                v = r.get(f)
                if isinstance(v, float) and not math.isfinite(v):
                    bad.append((code, r.get("tradeDate"), f, v))
    assert not bad, f"真实证据出现非有限值：{bad[:5]}"


# ============================================================ 6. 语义门禁不变
def test_all_status_still_unknown():
    for path in (OLD_JSON, NEW_JSON):
        doc = json.loads(path.read_text(encoding="utf-8"))
        states = {c["actual_publication_status"]["state"]
                  for c in doc["candidates"]}
        assert states == {"unknown"}


def test_t4_t5_zero_and_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    t = m["summary"]["tier_distribution"]
    assert sum(v for k, v in t.items() if k.startswith("T4")) == 0
    assert sum(v for k, v in t.items() if k.startswith("T5")) == 0
    assert m["summary"]["formal_admitted"] == 0
    assert m["summary"]["backtest_admitted"] == 0
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 7. 数据与证据保护
def test_evidence_sha_unchanged():
    man = json.loads((EV / "request_manifest.json").read_text(encoding="utf-8"))
    assert len(man["requests"]) == 56
    assert len(list((EV / "raw").glob("*.json"))) == 56
    bad = []
    for rec in man["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(f"{rec['tag']}: missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(f"{rec['tag']}: sha mismatch")
    assert not bad, f"SHA 不一致: {bad[:5]}"


def test_database_protection():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute("select count(*) from market_calendar_day"
                         ).fetchone()[0] == 9130
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SSE'").fetchone()[0] == 1096
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SZSE'").fetchone()[0] == 8034
        assert c.execute("select count(*) from cal_source"
                         ).fetchone()[0] == 7
        assert c.execute("select count(*) from index_publication_calendar"
                         ).fetchone()[0] == 0
        assert c.execute("select count(*) from tr_index_daily_raw"
                         ).fetchone()[0] == 55942
        assert c.execute("select count(*) from index_daily"
                         ).fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        assert c.execute("select close from tr_index_daily_raw "
                         "where tr_code='H20184' and trade_date='20130628'"
                         ).fetchone()[0] == 0.0
    finally:
        c.close()


def test_index_daily_fingerprint():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        rows = c.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}\n".encode())
        assert h.hexdigest() == \
            "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6"
    finally:
        c.close()


def test_szse_and_original_evidence_sha_unchanged():
    e1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((e1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    assert len(idx["months"]) == 264
    bad = [m for m, info in idx["months"].items()
           if hashlib.sha256((e1 / "szse_monthly" / f"{m}.json").read_bytes()
                             ).hexdigest() != info["sha256"]]
    assert not bad


def test_34_original_evidence_unchanged():
    with sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True) as c:
        rows = c.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    assert len(rows) == 34
    for rel, sha in rows:
        f = ROOT / rel
        assert f.exists(), rel
        assert hashlib.sha256(f.read_bytes()).hexdigest() == sha


# ============================================================ 8. 本轮修复确实生效
def test_isfinite_used_not_only_nan_check():
    """回归：旧实现的 NaN-only 判定必须已被 math.isfinite 取代。"""
    src = (ROOT / "scripts" / "audit_3b6_2_3_2_2_0_publication.py").read_text(
        encoding="utf-8")
    assert "math.isfinite" in src
    assert "f != f" not in src, "旧的 NaN-only 判定残留"
    assert "OverflowError" in src
    assert "TypeError" in src

