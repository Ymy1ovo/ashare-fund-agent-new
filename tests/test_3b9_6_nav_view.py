"""阶段 3B-9.6 描述性净值分析视图专项测试。

只读：不联网、不写正式库、不改 fund_nav_daily。
需要可控数据的用例自建临时 SQLite。
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research import nav_view as nv  # noqa: E402
from app.fund.research.data_access import MAX_GAP_DAYS_FOR_RETURN  # noqa: E402

PROD_DB = ROOT / "data" / "fund_agent.db"


# ------------------------------------------------------------------ 临时库构造
def _mkdb(path: Path, rows, *, code="999999", name="测试份额",
          nav_kind="net_value", money=False) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER,
            share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER, nav_date TEXT, nav_kind TEXT,
            unit_nav REAL, acc_nav REAL, per_10k_yield REAL,
            seven_day_annual REAL, daily_return REAL);
        """
    )
    conn.execute("INSERT INTO fund_master VALUES (1, ?)", (code,))
    conn.execute("INSERT INTO fund_share_classes VALUES (1, 1, ?, ?)", (code, name))
    for r in rows:
        conn.execute(
            "INSERT INTO fund_nav_daily VALUES (1,?,?,?,?,?,?,NULL)",
            (r["d"], nav_kind, r.get("u"), r.get("a"),
             r.get("p10k"), r.get("ann")))
    conn.commit()
    conn.close()
    return path


def _n(d, a, u=None):
    return {"d": d, "a": a, "u": u if u is not None else a}


# ------------------------------------------------------------------ 1 正常相邻
def test_01_normal_adjacent_rate(tmp_path):
    db = _mkdb(tmp_path / "a.db", [_n("2024-01-02", 1.00), _n("2024-01-03", 1.10)])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert len(obs) == 1
    o = obs[0]
    assert o.calculation_status == nv.STATUS_OK
    assert o.observation_days == 1
    assert o.previous_nav_date == "2024-01-02"
    assert o.current_nav_date == "2024-01-03"
    assert abs(o.cumulative_nav_change_rate - 0.10) < 1e-12
    d = o.as_dict()
    assert nv.RATE_FIELD_NAME in d
    for forbidden in nv.FORBIDDEN_NAMES:
        assert forbidden not in d


# ------------------------------------------------------------------ 2 不同份额不串联
def test_02_no_cross_share_linking(tmp_path):
    db = tmp_path / "b.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE fund_master (fund_id INTEGER PRIMARY KEY, fund_code_primary TEXT);
        CREATE TABLE fund_share_classes (
            share_class_id INTEGER PRIMARY KEY, fund_id INTEGER,
            share_class_code TEXT, share_class_name TEXT);
        CREATE TABLE fund_nav_daily (
            share_class_id INTEGER, nav_date TEXT, nav_kind TEXT,
            unit_nav REAL, acc_nav REAL, per_10k_yield REAL,
            seven_day_annual REAL, daily_return REAL);
        INSERT INTO fund_master VALUES (1,'AAA'),(2,'BBB');
        INSERT INTO fund_share_classes VALUES (1,1,'AAA','A'),(2,2,'BBB','B');
        INSERT INTO fund_nav_daily VALUES (1,'2024-01-02','net_value',1.0,1.0,NULL,NULL,NULL);
        INSERT INTO fund_nav_daily VALUES (2,'2024-01-03','net_value',9.0,9.0,NULL,NULL,NULL);
        """
    )
    conn.commit(); conn.close()
    assert nv.build_change_rate_series(db_path=db, code="AAA") == []
    assert nv.build_change_rate_series(db_path=db, code="BBB") == []


# ------------------------------------------------------------------ 3 acc_nav 为空阻断
def test_03_null_acc_blocks(tmp_path):
    db = _mkdb(tmp_path / "c.db", [{"d": "2024-01-02", "a": 1.0, "u": 1.0},
                                   {"d": "2024-01-03", "a": None, "u": 1.05}])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert obs[0].calculation_status == nv.STATUS_BLOCKED_NULL_ACC
    assert obs[0].cumulative_nav_change_rate is None
    assert "null_acc_nav" in obs[0].data_quality_flags


# ------------------------------------------------------------------ 4 acc_nav 非正阻断
def test_04_nonpositive_acc_blocks(tmp_path):
    db = _mkdb(tmp_path / "d.db", [_n("2024-01-02", 1.0), _n("2024-01-03", 0.0)])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert obs[0].calculation_status == nv.STATUS_BLOCKED_NONPOSITIVE
    assert obs[0].cumulative_nav_change_rate is None


# ------------------------------------------------------------------ 5 折算日前后阻断
@pytest.mark.parametrize("code,conv", [
    ("161725", "2017-09-26"), ("161725", "2019-07-02"),
    ("161725", "2020-08-26"), ("000030", "2016-05-17"),
    ("000053", "2018-12-18"),
])
def test_05_confirmed_conversion_blocks(code, conv):
    """真实库：5 次确证折算的前后一对必须被阻断。"""
    obs = nv.build_change_rate_series(db_path=PROD_DB, code=code)
    hit = [o for o in obs if o.current_nav_date == conv]
    assert hit, f"{code} {conv} 未找到相邻观察对"
    assert hit[0].calculation_status == nv.STATUS_BLOCKED_CONVERSION
    assert hit[0].cumulative_nav_change_rate is None


# ------------------------------------------------------------------ 6 分红异常标记
@pytest.mark.parametrize("code,d", [
    ("161005", "2007-01-05"), ("161005", "2016-02-23"),
    ("000001", "2007-01-12"), ("000001", "2010-09-07"),
    ("000011", "2012-05-15"), ("000021", "2010-09-13"),
    ("000021", "2011-12-28"), ("000067", "2015-02-10"),
    ("000613", "2016-12-09"),
])
def test_06_dividend_anomaly_marked(code, d):
    obs = nv.build_change_rate_series(db_path=PROD_DB, code=code)
    hit = [o for o in obs if o.current_nav_date == d]
    assert hit, f"{code} {d} 未找到"
    assert hit[0].calculation_status == nv.STATUS_BLOCKED_DIVIDEND_ANOMALY
    assert hit[0].cumulative_nav_change_rate is None


# ------------------------------------------------------------------ 7 050002 复合事件
def test_07_050002_composite_event():
    obs = nv.build_change_rate_series(db_path=PROD_DB, code="050002")
    hit = [o for o in obs if o.current_nav_date == "2007-05-11"]
    assert hit
    o = hit[0]
    assert o.calculation_status == nv.STATUS_BLOCKED_DIVIDEND_ANOMALY
    # 必须是复合事件标记，不能是 confirmed_conversion
    assert "dividend_conversion_suspected" in o.data_quality_flags
    assert "confirmed_conversion" not in o.data_quality_flags
    # 且不允许出现在「5 次确证折算」清单里
    assert ("050002", "2007-05-11") not in nv.CONFIRMED_CONVERSIONS
    assert ("050002", "2007-05-11") in nv.DIVIDEND_CONVERSION_SUSPECTED


# ------------------------------------------------------------------ 8 2498 天断裂
def test_08_historical_break_000037():
    obs = nv.build_change_rate_series(db_path=PROD_DB, code="000037")
    hit = [o for o in obs if o.current_nav_date == "2020-04-22"]
    assert hit, "未找到 2013-06-20 -> 2020-04-22 这一对"
    o = hit[0]
    assert o.observation_days == 2498
    assert o.calculation_status == nv.STATUS_BLOCKED_BREAK
    assert o.cumulative_nav_change_rate is None
    # 全序列中不得出现跨该断裂的有效变化率
    assert all(not (x.previous_nav_date == "2013-06-20"
                    and x.current_nav_date == "2020-04-22" and x.is_valid)
               for x in obs)


# ------------------------------------------------------------------ 9 缺失日期不插值
def test_09_no_interpolation(tmp_path):
    # 中间缺 2024-01-03，只有 01-02 与 01-04
    db = _mkdb(tmp_path / "e.db", [_n("2024-01-02", 1.0), _n("2024-01-04", 1.2)])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert len(obs) == 1, "不得为缺失日生成额外观察点"
    o = obs[0]
    assert o.observation_days == 2
    assert o.previous_nav_date == "2024-01-02"
    assert o.current_nav_date == "2024-01-04"
    # 端点未命中必须拒绝
    r = nv.cumulative_change_between(db_path=db, code="999999",
                                     start="2024-01-03", end="2024-01-04")
    assert r.calculation_status == "endpoint_not_observed"
    assert r.cumulative_nav_change is None


# ------------------------------------------------------------------ 10 不跨不可比区间
def test_10_no_crossing_incomparable(tmp_path):
    rows = [_n("2024-01-02", 1.0), _n("2024-01-03", 1.5)]
    # 追加一个超过阈值的远端点
    rows.append(_n("2024-06-01", 2.0))
    db = _mkdb(tmp_path / "f.db", rows)
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    big = [o for o in obs if o.observation_days > MAX_GAP_DAYS_FOR_RETURN]
    assert big and big[0].calculation_status == nv.STATUS_BLOCKED_GAP
    assert big[0].cumulative_nav_change_rate is None


# ------------------------------------------------------------------ 11 货币基金不进入普通计算
def test_11_money_fund_isolated():
    # 真实库：000198 是货币基金
    assert nv.build_change_rate_series(db_path=PROD_DB, code="000198") == []
    r = nv.cumulative_change_between(db_path=PROD_DB, code="000198",
                                     start="2020-01-02", end="2020-02-03")
    assert r.calculation_status == "not_applicable"
    m = nv.build_money_fund_view(db_path=PROD_DB, code="000198")
    assert m.rows > 0
    assert m.mean_per_10k_yield is not None
    assert "不是单位净值日收益" in m.note


# ------------------------------------------------------------------ 12 daily_return 仍为空
def test_12_daily_return_still_null():
    conn = sqlite3.connect(f"file:{PROD_DB}?mode=ro", uri=True)
    try:
        n = conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily WHERE daily_return IS NOT NULL"
        ).fetchone()[0]
    finally:
        conn.close()
    assert n == 0


# ------------------------------------------------------------------ 13 不写正式库
def test_13_no_write_to_prod_db():
    before = (PROD_DB.stat().st_mtime_ns, PROD_DB.stat().st_size)
    nv.build_change_rate_series(db_path=PROD_DB, code="161005")
    nv.descriptive_risk(db_path=PROD_DB, code="161005")
    nv.coverage_summary(db_path=PROD_DB, code="161005")
    nv.build_money_fund_view(db_path=PROD_DB, code="000198")
    after = (PROD_DB.stat().st_mtime_ns, PROD_DB.stat().st_size)
    assert before == after


# ------------------------------------------------------------------ 14 不生成正式复权字段
def test_14_no_formal_adjusted_fields(tmp_path):
    db = _mkdb(tmp_path / "g.db", [_n("2024-01-02", 1.0), _n("2024-01-03", 1.1)])
    nv.build_change_rate_series(db_path=db, code="999999")
    conn = sqlite3.connect(db)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")]
    conn.close()
    for bad in ("total_return", "adjusted_return", "adjusted_nav", "reinvest_nav_factor"):
        assert bad not in cols
    # 返回结构里也不得出现禁用名
    o = nv.build_change_rate_series(db_path=db, code="999999")[0].as_dict()
    for bad in nv.FORBIDDEN_NAMES:
        assert bad not in o


# ------------------------------------------------------------------ 15 波动/回撤口径
def test_15_descriptive_risk_basis(tmp_path):
    rows = [_n("2024-01-02", 1.00), _n("2024-01-03", 1.10),
            _n("2024-01-04", 0.99), _n("2024-01-05", 1.05)]
    db = _mkdb(tmp_path / "h.db", rows)
    r = nv.descriptive_risk(db_path=db, code="999999")
    assert r.calculation_status == "ok"
    assert r.n_observations == 3
    # 最大回撤：1.10 -> 0.99 = -10%
    assert abs(r.max_drawdown - (0.99 / 1.10 - 1.0)) < 1e-12
    # 口径声明必须写明不是严格复权收益风险指标
    assert "不含分红再投资收益" in r.basis
    assert "不得作为严格复权收益风险指标" in r.basis
    d = r.as_dict()
    for bad in nv.FORBIDDEN_NAMES:
        assert bad not in d


# ------------------------------------------------------------------ 16 排除后可追溯
def test_16_exclusions_traceable():
    cov = nv.coverage_summary(db_path=PROD_DB, code="161725")
    assert cov.blocked_observations >= 3
    assert cov.unusable_ranges
    for item in cov.unusable_ranges:
        assert item["status"] and item["count"] > 0 and item["example"]
    # 阻断原因必须能在逐条观察中找到
    obs = nv.build_change_rate_series(db_path=PROD_DB, code="161725")
    blocked = [o for o in obs if not o.is_valid]
    assert len(blocked) == cov.blocked_observations
    assert all(o.exclusion_reason for o in blocked)


# ------------------------------------------------------------------ 负向测试
def test_neg_01_wrong_input_gets_no_fake_return(tmp_path):
    """acc_nav 全空时，绝不能输出任何非空变化率。"""
    db = _mkdb(tmp_path / "n1.db", [{"d": "2024-01-02", "a": None},
                                    {"d": "2024-01-03", "a": None}])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert all(o.cumulative_nav_change_rate is None for o in obs)
    r = nv.descriptive_risk(db_path=db, code="999999")
    assert r.calculation_status == "insufficient_data"


def test_neg_02_crossing_gap_yields_no_rate(tmp_path):
    db = _mkdb(tmp_path / "n2.db", [_n("2024-01-02", 1.0), _n("2024-12-31", 3.0)])
    obs = nv.build_change_rate_series(db_path=db, code="999999")
    assert obs[0].cumulative_nav_change_rate is None
    assert obs[0].calculation_status != nv.STATUS_OK


def test_neg_03_rate_name_guard():
    """名称护栏：禁用名不得成为模块级字段名。"""
    for bad in nv.FORBIDDEN_NAMES:
        assert bad not in nv.RATE_FIELD_NAME
    assert nv.RATE_FIELD_NAME == "cumulative_nav_change_rate"
    assert nv.RATE_FIELD_NAME_CN == "累计净值变化率"


def test_neg_04_conversion_not_silently_computed():
    """折算日前后若被放宽成 ok，测试必须失败（此处验证当前不放宽）。"""
    obs = nv.build_change_rate_series(db_path=PROD_DB, code="161725")
    conv_dates = {d for c, d in nv.CONFIRMED_CONVERSIONS if c == "161725"}
    for o in obs:
        if o.current_nav_date in conv_dates:
            assert o.calculation_status == nv.STATUS_BLOCKED_CONVERSION
            assert o.cumulative_nav_change_rate is None


def test_neg_05_money_never_in_net_value_path():
    """货币基金即使被误当净值型，也不得产出变化率。"""
    assert nv.build_change_rate_series(db_path=PROD_DB, code="000198") == []
    risk = nv.descriptive_risk(db_path=PROD_DB, code="000198")
    assert risk.calculation_status == "insufficient_data"
    assert risk.annualized_volatility_estimate is None


# ==================================================================
# 阶段 3B-9.6.1 区间计算安全边界专项测试
# ==================================================================
def _mkdb_code(path: Path, code: str, rows, *, name="边界测试") -> Path:
    """构造指定 code 的临时库（沿用 v0.2 的 3 列净值表结构）。"""
    return _mkdb(path, rows, code=code, name=name)


def test_17_range_blocks_on_inner_null_acc(tmp_path):
    """区间两端正常，但中间一条 acc_nav=NULL -> 整段必须阻断。"""
    rows = [_n("2024-01-02", 1.00),
            {"d": "2024-01-03", "a": None, "u": 1.05},
            _n("2024-01-04", 1.10)]
    db = _mkdb(tmp_path / "r1.db", rows)
    r = nv.cumulative_change_between(db_path=db, code="999999",
                                     start="2024-01-02", end="2024-01-04")
    assert r.calculation_status == nv.STATUS_BLOCKED_NULL_ACC
    assert r.cumulative_nav_change is None
    assert "2024-01-03" in r.reason
    assert "null_acc_nav" in r.data_quality_flags


def test_18_range_blocks_on_inner_gap(tmp_path):
    """区间两端正常，但中间间隔 >15 天 -> 整段必须阻断。"""
    rows = [_n("2024-01-02", 1.00),
            _n("2024-01-03", 1.05),
            _n("2024-03-01", 1.10)]      # 01-03 -> 03-01 间隔 58 天
    db = _mkdb(tmp_path / "r2.db", rows)
    r = nv.cumulative_change_between(db_path=db, code="999999",
                                     start="2024-01-02", end="2024-03-01")
    assert r.calculation_status == nv.STATUS_BLOCKED_GAP
    assert r.cumulative_nav_change is None
    assert "gap_over_threshold" in r.data_quality_flags


def test_19_range_blocks_on_inner_conversion(tmp_path):
    """区间跨越确证折算事件 -> 整段必须阻断（含端点都在事件之外的情形）。"""
    # 161725 的 2017-09-26 为确证折算；构造前后端点在事件之外
    db = _mkdb_code(tmp_path / "r3.db", "161725",
                    [_n("2017-09-25", 1.50), _n("2017-09-26", 1.00),
                     _n("2017-09-27", 1.01)])
    r = nv.cumulative_change_between(db_path=db, code="161725",
                                     start="2017-09-25", end="2017-09-27")
    assert r.calculation_status == nv.STATUS_BLOCKED_CONVERSION
    assert r.cumulative_nav_change is None
    assert "confirmed_conversion" in r.data_quality_flags


def test_20_range_blocks_on_inner_dividend_anomaly(tmp_path):
    """区间跨越分红异常观察点 -> 整段必须阻断。"""
    db = _mkdb_code(tmp_path / "r4.db", "161005",
                    [_n("2007-01-04", 1.55), _n("2007-01-05", 1.03),
                     _n("2007-01-08", 1.05)])
    r = nv.cumulative_change_between(db_path=db, code="161005",
                                     start="2007-01-04", end="2007-01-08")
    assert r.calculation_status == nv.STATUS_BLOCKED_DIVIDEND_ANOMALY
    assert r.cumulative_nav_change is None
    assert "dividend_anomaly" in r.data_quality_flags


def test_21_break_before_to_inside(tmp_path):
    """000037：从断裂起点之前开始、在断裂区间内部结束 -> 必须阻断。"""
    db = _mkdb_code(tmp_path / "r5.db", "000037",
                    [_n("2013-01-04", 1.00), _n("2013-06-20", 1.01),
                     _n("2015-01-05", 1.02)])
    r = nv.cumulative_change_between(db_path=db, code="000037",
                                     start="2013-01-04", end="2015-01-05")
    assert r.calculation_status == nv.STATUS_BLOCKED_BREAK
    assert r.cumulative_nav_change is None
    assert "2013-06-20" in r.reason and "2020-04-22" in r.reason


def test_22_break_entirely_inside(tmp_path):
    """000037：区间完全位于历史断裂区间内部 -> 必须阻断。"""
    db = _mkdb_code(tmp_path / "r6.db", "000037",
                    [_n("2015-01-05", 1.00), _n("2017-06-01", 1.02),
                     _n("2019-12-31", 1.05)])
    r = nv.cumulative_change_between(db_path=db, code="000037",
                                     start="2015-01-05", end="2019-12-31")
    assert r.calculation_status == nv.STATUS_BLOCKED_BREAK
    assert r.cumulative_nav_change is None


def test_23_break_inside_to_after(tmp_path):
    """000037：从断裂内部开始、在断裂终点之后结束 -> 必须阻断。"""
    db = _mkdb_code(tmp_path / "r7.db", "000037",
                    [_n("2019-12-31", 1.00), _n("2020-04-22", 1.01),
                     _n("2021-01-04", 1.03)])
    r = nv.cumulative_change_between(db_path=db, code="000037",
                                     start="2019-12-31", end="2021-01-04")
    assert r.calculation_status == nv.STATUS_BLOCKED_BREAK
    assert r.cumulative_nav_change is None


def test_24_break_after_range_allowed(tmp_path):
    """000037：区间完全位于断裂之后 -> 应允许正常计算。"""
    db = _mkdb_code(tmp_path / "r8.db", "000037",
                    [_n("2020-04-22", 1.00), _n("2021-01-04", 1.05),
                     _n("2021-01-05", 1.06), _n("2021-01-06", 1.10)])
    r = nv.cumulative_change_between(db_path=db, code="000037",
                                     start="2021-01-04", end="2021-01-06")
    assert r.calculation_status == nv.STATUS_OK, r.reason
    assert r.start_acc_nav == 1.05 and r.end_acc_nav == 1.10
    assert abs(r.cumulative_nav_change - (1.10 / 1.05 - 1.0)) < 1e-12


def test_25_break_before_range_allowed(tmp_path):
    """000037：区间完全位于断裂之前 -> 不应被误阻断。"""
    db = _mkdb_code(tmp_path / "r9.db", "000037",
                    [_n("2013-01-04", 1.00), _n("2013-01-07", 1.05),
                     _n("2013-01-08", 1.10)])
    r = nv.cumulative_change_between(db_path=db, code="000037",
                                     start="2013-01-04", end="2013-01-08")
    assert r.calculation_status == nv.STATUS_OK, r.reason
    assert abs(r.cumulative_nav_change - (1.10 / 1.00 - 1.0)) < 1e-12


def test_26_clean_range_computes_value(tmp_path):
    """区间无任何阻断问题时，必须正确算出 cumulative_nav_change。"""
    rows = [_n("2024-01-02", 1.00), _n("2024-01-03", 1.02),
            _n("2024-01-04", 1.05), _n("2024-01-05", 1.11)]
    db = _mkdb(tmp_path / "r10.db", rows)
    r = nv.cumulative_change_between(db_path=db, code="999999",
                                     start="2024-01-02", end="2024-01-05")
    assert r.calculation_status == nv.STATUS_OK
    assert r.observation_days == 3
    assert abs(r.cumulative_nav_change - 0.11) < 1e-12
    # 中间子区间同样可算
    r2 = nv.cumulative_change_between(db_path=db, code="999999",
                                      start="2024-01-03", end="2024-01-04")
    assert r2.calculation_status == nv.STATUS_OK
    assert abs(r2.cumulative_nav_change - (1.05 / 1.02 - 1.0)) < 1e-12


def test_27_break_rule_consistency_pair_vs_range(tmp_path):
    """逐对判定与区间判定必须使用一致的断裂规则。"""
    db = _mkdb_code(tmp_path / "r11.db", "000037",
                    [_n("2013-01-04", 1.00), _n("2013-06-20", 1.01),
                     _n("2015-01-05", 1.02)])
    # 逐对：2013-06-20 -> 2015-01-05 落在断裂内部，必须阻断
    pair = [o for o in nv.build_change_rate_series(db_path=db, code="000037")
            if o.current_nav_date == "2015-01-05"]
    assert pair and pair[0].calculation_status == nv.STATUS_BLOCKED_BREAK
    # 区间：跨越同一断裂，必须阻断
    rng = nv.cumulative_change_between(db_path=db, code="000037",
                                       start="2013-01-04", end="2015-01-05")
    assert rng.calculation_status == nv.STATUS_BLOCKED_BREAK


def test_28_range_endpoint_must_hit_exactly(tmp_path):
    """区间端点未命中真实记录时必须拒绝，不向前后找值。"""
    rows = [_n("2024-01-02", 1.00), _n("2024-01-04", 1.05)]
    db = _mkdb(tmp_path / "r12.db", rows)
    r = nv.cumulative_change_between(db_path=db, code="999999",
                                     start="2024-01-03", end="2024-01-04")
    assert r.calculation_status == "endpoint_not_observed"
    assert r.cumulative_nav_change is None
    assert "2024-01-03" in r.reason
