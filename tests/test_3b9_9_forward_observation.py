"""阶段 3B-9.9 前瞻净值观察原型专项测试。

只读正式库：本模块绝不触碰 data/fund_agent.db，
所有用例使用 tmp_path 隔离证据目录 + 可注入的假传输层。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.forward_observation import runner as R  # noqa: E402
from app.fund.forward_observation import store as S  # noqa: E402
from app.fund.forward_observation.fetch import build_request  # noqa: E402
from app.fund.forward_observation.parse import (  # noqa: E402
    parse_money_lsjz, parse_pingzhong,
)
from app.fund.forward_observation.sources import SAMPLE_FUNDS  # noqa: E402

PROD_DB = ROOT / "data" / "fund_agent.db"


def _fake_ok(records_body: bytes, ctype="application/javascript"):
    def _t(url, headers, timeout):
        return records_body, 200, ctype
    return _t


PING_BODY = (
    b'var Data_netWorthTrend = [{"x":1700000000000,"y":1.234},{"x":1700086400000,"y":1.240}];'
    b'var Data_ACWorthTrend = [{"x":1700000000000,"y":1.5}];'
)
MONEY_BODY = json.dumps({
    "TotalCount": 2,
    "Data": {"LSJZList": [
        {"FSRQ": "2026-12-10", "DWJZ": "0.6234", "LJJZ": "1.234"},
        {"FSRQ": "2026-12-11", "DWJZ": "0.6300", "LJJZ": "1.300"},
    ]},
}).encode()


def _fund(code="999999", nav_type="net_value"):
    return {"fund_code": code, "fund_name": "测试", "category": "测试",
            "nav_type": nav_type,
            "source": next(f["source"] for f in SAMPLE_FUNDS if f["nav_type"] == nav_type)}


# 1 首次成功创建 first_observed_at
def test_01_first_success_creates_first_observed(tmp_path):
    r = R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    assert r["status"] == "SUCCESS_WITH_NAV"
    reg = S.load_registry(tmp_path)
    assert len(reg["observations"]) == 2
    for e in reg["observations"].values():
        assert e["first_observed_at_utc"]
        assert len(e["history"]) == 1


# 2 请求失败不产生 first_observed_at
def test_02_request_failed_no_first_observed(tmp_path):
    def _t(url, headers, timeout):
        raise TimeoutError("boom")
    # TimeoutError 被 fetch 捕获为 timeout 状态
    r = R.run_once(_fund(), tmp_path, transport=_t)
    assert r["status"] == "REQUEST_FAILED"
    assert S.load_registry(tmp_path)["observations"] == {}


# 3 成功但无净值不产生 first_observed_at
def test_03_success_no_nav_no_first_observed(tmp_path):
    r = R.run_once(_fund(), tmp_path,
                   transport=_fake_ok(b"var Data_netWorthTrend = [];"))
    assert r["status"] == "SUCCESS_NO_NAV"
    assert S.load_registry(tmp_path)["observations"] == {}


# 4 后续重复观察不覆盖首次观察时间（历史基线重复相同值不重复追加 history）
def test_04_repeat_does_not_overwrite_first(tmp_path):
    t = _fake_ok(PING_BODY)
    R.run_once(_fund(), tmp_path, transport=t)
    first = S.load_registry(tmp_path)["observations"]
    first_ts = {k: v["first_observed_at_utc"] for k, v in first.items()}
    R.run_once(_fund(), tmp_path, transport=t)
    second = S.load_registry(tmp_path)["observations"]
    assert {k: v["first_observed_at_utc"] for k, v in second.items()} == first_ts
    assert all(len(v["history"]) == 1 for v in second.values())
    assert all(v["history"][0]["observed_at_utc"] == v["first_observed_at_utc"]
               for v in second.values())


# 5 同一净值变化时保留历史观察
def test_05_value_change_keeps_history(tmp_path):
    b1 = b'var Data_netWorthTrend = [{"x":1700000000000,"y":1.0}];'
    b2 = b'var Data_netWorthTrend = [{"x":1700000000000,"y":1.1}];'
    R.run_once(_fund(), tmp_path, transport=_fake_ok(b1))
    R.run_once(_fund(), tmp_path, transport=_fake_ok(b2))
    reg = S.load_registry(tmp_path)
    assert len(reg["observations"]) == 1
    e = next(iter(reg["observations"].values()))
    assert len(e["history"]) == 2
    assert [h["nav_value"] for h in e["history"]] == [1.0, 1.1]


# 6 原始响应 SHA256 与实际文件一致
def test_06_sha_matches_archived_bytes(tmp_path):
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    for p in (tmp_path / "responses").rglob("*.bin"):
        meta = json.loads(p.with_suffix(".meta.json").read_text(encoding="utf-8"))
        assert meta["response_sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()


# 7 原始响应文件不被覆盖
def test_07_response_files_never_overwritten(tmp_path):
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    before = sorted((tmp_path / "responses").rglob("*.bin"))
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    after = sorted((tmp_path / "responses").rglob("*.bin"))
    for p in before:
        assert p in after and p.read_bytes() == PING_BODY


# 8 同一批次部分成功部分失败
def test_08_partial_success_batch(tmp_path):
    def _t(url, headers, timeout):
        if "000001" in url:
            return PING_BODY, 200, "application/javascript"
        raise ConnectionError("dns fail")
    funds = [_fund("000001"), _fund("999998")]
    out = [R.run_once(f, tmp_path, transport=_t) for f in funds]
    assert out[0]["status"] == "SUCCESS_WITH_NAV"
    assert out[1]["status"] == "REQUEST_FAILED"
    assert len(S.load_registry(tmp_path)["observations"]) == 2


# 9 解析失败与无净值严格区分
def test_09_parse_failed_vs_no_nav(tmp_path):
    r1 = R.run_once(_fund(), tmp_path, transport=_fake_ok(b"not json at all {{{"))
    r2 = R.run_once(_fund(), tmp_path, transport=_fake_ok(b"var Data_netWorthTrend = [];"))
    assert r1["status"] == "PARSE_FAILED"
    assert r2["status"] == "SUCCESS_NO_NAV"
    assert r1["status"] != r2["status"]


# 10 第三方数据不得伪装成官方数据
def test_10_third_party_never_labeled_official(tmp_path):
    r = R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    assert r["source_kind"] == "third_party"
    assert r["evidence_level"] == "L4_third_party_structured"
    reg = S.load_registry(tmp_path)
    for e in reg["observations"].values():
        assert e["source_name"] != "harvest_official_fundnav"
        assert e["evidence_level"] == "L4_third_party_structured"


# 11 UTC 时间戳可解析且带时区
def test_11_utc_timestamps_parseable(tmp_path):
    from datetime import datetime
    r = R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    reg = S.load_registry(tmp_path)
    for e in reg["observations"].values():
        dt = datetime.fromisoformat(e["first_observed_at_utc"])
        assert dt.tzinfo is not None


# 12 dry-run 不产生正式证据文件
def test_12_dry_run_writes_nothing(tmp_path):
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY), dry_run=True)
    assert not (tmp_path / "responses").exists()
    assert not (tmp_path / "registry.json").exists()


# 13 正式数据库始终只读
def test_13_prod_db_untouched():
    before = (PROD_DB.stat().st_mtime_ns, PROD_DB.stat().st_size)
    R.run_once(_fund(), Path("/tmp") / "x-never", transport=_fake_ok(PING_BODY),
               dry_run=True)
    after = (PROD_DB.stat().st_mtime_ns, PROD_DB.stat().st_size)
    assert before == after


# 14 不创建正式收益字段（证据目录无 DB 文件）
def test_14_no_db_files_in_evidence(tmp_path):
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    dbs = [p for p in tmp_path.rglob("*") if p.suffix in (".db", ".sqlite", ".sqlite3")]
    assert dbs == []


# 15 描述性口径：变化率字段名护栏（复用 3B-9.6 命名约束）
def test_15_no_adjusted_return_fields(tmp_path):
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    reg = S.load_registry(tmp_path)
    blob = json.dumps(reg, ensure_ascii=False)
    for bad in ("daily_return", "total_return", "adjusted_return", "分红再投资"):
        assert bad not in blob


# ---- 负向测试 ----
def test_neg_01_error_mid_batch_keeps_others(tmp_path):
    def _t(url, headers, timeout):
        raise RuntimeError("mid-batch boom")
    r = R.run_once(_fund(), tmp_path, transport=_t)
    assert r["status"] == "REQUEST_FAILED"
    assert "first_observed" not in json.dumps(S.load_registry(tmp_path))


def test_neg_02_http_non200_is_failure_not_empty(tmp_path):
    def _t(url, headers, timeout):
        return b"", 503, "text/plain"
    r = R.run_once(_fund(), tmp_path, transport=_t)
    assert r["status"] == "REQUEST_FAILED"
    assert r["status"] != "SUCCESS_NO_NAV"


def test_neg_03_overwrite_refused(tmp_path):
    from app.fund.forward_observation.store import archive_response
    meta = {"response_sha256": hashlib.sha256(b"a").hexdigest()}
    archive_response(tmp_path, "F", "2026-01-01", "OID1", b"a", meta)
    with pytest.raises(FileExistsError):
        archive_response(tmp_path, "F", "2026-01-01", "OID1", b"b",
                         {"response_sha256": hashlib.sha256(b"b").hexdigest()})


def test_neg_04_sha_mismatch_rejected(tmp_path):
    from app.fund.forward_observation.store import archive_response
    with pytest.raises(ValueError):
        archive_response(tmp_path, "F", "2026-01-01", "OIDX", b"a",
                         {"response_sha256": "0" * 64})


def test_neg_05_money_never_in_net_value_path(tmp_path):
    r = R.run_once(_fund("000198", "money_yield"), tmp_path,
                   transport=_fake_ok(MONEY_BODY, "application/json"))
    assert r["status"] == "SUCCESS_WITH_NAV"
    assert r["nav_type"] == "money_yield"
    reg = S.load_registry(tmp_path)
    assert all(v["nav_type"] == "money_yield" for v in reg["observations"].values())


def test_neg_06_build_request_has_no_auth(tmp_path):
    url, headers = build_request("000001", "net_value")
    assert "?" not in url or "sign" not in url.lower()
    assert not any(k.lower() in ("cookie", "authorization", "token") for k in headers)


# ==================================================================
# 阶段 3B-9.9.1 日期时区与历史基线分类专项测试
# ==================================================================
def _mkobs(dates_vals, nav_type="net_value"):
    from app.fund.forward_observation.parse import ParsedNav
    return [ParsedNav(nav_date=d, nav_value=v, nav_type=nav_type) for d, v in dates_vals]


def test_20_shanghai_midnight_boundary():
    """时间戳 1008604800000（UTC 2001-12-17 16:00）必须解析为 2001-12-18。"""
    from app.fund.forward_observation.parse import timestamp_ms_to_nav_date
    assert timestamp_ms_to_nav_date(1008604800000) == "2001-12-18"
    assert timestamp_ms_to_nav_date("1008604800000") == "2001-12-18"


def test_21_shanghai_recent_date():
    """时间戳 1794326400000 必须解析为 2026-11-11（中国日期优先）。"""
    from app.fund.forward_observation.parse import timestamp_ms_to_nav_date
    assert timestamp_ms_to_nav_date(1794326400000) == "2026-11-11"


def test_22_utc_china_cross_day_keeps_china():
    """UTC 日期与中国日期跨日时保留中国日期（非简单 +1 天）。"""
    from app.fund.forward_observation.parse import parse_pingzhong
    import json
    # 2001-12-17 16:00:01 UTC == 2001-12-18 00:00:01 CST
    body = b'var Data_netWorthTrend = [{"x":1008604801000,"y":1.0}];'
    out = parse_pingzhong(body)
    assert out.status == "SUCCESS_WITH_NAV"
    assert out.records[0].nav_date == "2001-12-18"
    # 反例：若按 UTC 取整会得到 2001-12-17 —— 显式断言不是它
    assert out.records[0].nav_date != "2001-12-17"
    # 同一 UTC 日内、非跨零点的时间戳不受影响
    body2 = b'var Data_netWorthTrend = [{"x":1700000000000,"y":1.0}];'
    out2 = parse_pingzhong(body2)
    assert out2.records[0].nav_date == "2023-11-15"


def test_23_valid_date_strings_pass():
    from app.fund.forward_observation.parse import _valid_date
    assert _valid_date("2026-01-15") is True
    assert _valid_date("2026-12-31") is True
    assert _valid_date("2024-02-29") is True  # 闰年


def test_24_invalid_calendar_dates_rejected():
    """2026-02-30、2026-13-01 必须判 DATA_INVALID，不得静默修正。"""
    from app.fund.forward_observation.parse import parse_money_lsjz
    bad1 = json.dumps({"Data": {"LSJZList": [{"FSRQ": "2026-02-30", "DWJZ": "1.0", "LJJZ": "2.0"}]}}).encode()
    bad2 = json.dumps({"Data": {"LSJZList": [{"FSRQ": "2026-13-01", "DWJZ": "1.0", "LJJZ": "2.0"}]}}).encode()
    assert parse_money_lsjz(bad1).status == "DATA_INVALID"
    assert parse_money_lsjz(bad2).status == "DATA_INVALID"
    # 原始响应字节不得被改写（解析器只读入、不写回）
    assert b"2026-02-30" in bad1


def test_25_migration_classifies_baseline(tmp_path):
    """旧注册表迁移：历史日期 → HISTORICAL_BASELINE，保留首次时间。"""
    from app.fund.forward_observation import store as S2
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    # 模拟 3B-9.9 旧格式：剥离分类字段
    import json as _json
    rp = tmp_path / "registry.json"
    _reg = _json.loads(rp.read_text(encoding="utf-8"))
    for _v in _reg["observations"].values():
        for _k in ("observation_class", "forward_observation_eligible",
                   "baseline_imported_at_utc", "baseline_first_seen_at_utc"):
            _v.pop(_k, None)
    rp.write_text(_json.dumps(_reg, ensure_ascii=False, indent=2), encoding="utf-8")
    reg_before = S2.load_registry(tmp_path)
    firsts = {k: v["first_observed_at_utc"] for k, v in reg_before["observations"].items()}
    assert all("observation_class" not in v for v in reg_before["observations"].values())
    stat = S2.migrate_registry_to_classified(tmp_path, baseline_start="2026-12-11")
    assert stat["migrated"] == len(firsts) and stat["skipped"] == 0
    reg_after = S2.load_registry(tmp_path)
    for k, v in reg_after["observations"].items():
        assert v["observation_class"] == "HISTORICAL_BASELINE"
        assert v["forward_observation_eligible"] is False
        assert v["baseline_first_seen_at_utc"] == firsts[k]
        assert v["first_observed_at_utc"] == firsts[k]
        assert "baseline_imported_at_utc" in v


def test_26_baseline_excluded_from_forward_stats(tmp_path):
    """历史基线不进入前瞻统计。"""
    from app.fund.forward_observation import store as S2
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    S2.migrate_registry_to_classified(tmp_path, baseline_start="2026-12-11")
    st = S2.forward_stats(tmp_path)
    assert st["historical_baseline_keys"] == 2
    assert st["forward_keys"] == 0
    assert st["forward_by_fund"] == []


def test_27_new_date_enters_forward_stats(tmp_path):
    """基线启动日及之后的日期进入前瞻统计。"""
    from app.fund.forward_observation import store as S2
    new_body = (b'var Data_netWorthTrend = [{"x":1762819200000,"y":1.5}];')  # 2026-11-11
    R.run_once(_fund(), tmp_path, transport=_fake_ok(new_body))
    st = S2.forward_stats(tmp_path)
    # 2026-11-11 < 2026-12-11 → 仍是基线
    assert st["forward_keys"] == 0
    # 用基线启动日之后的日期
    from app.fund.forward_observation.parse import timestamp_ms_to_nav_date
    import datetime
    future_ms = int(datetime.datetime(2026, 12, 20, 0, 0,
                      tzinfo=datetime.timezone.utc).timestamp() * 1000)
    assert timestamp_ms_to_nav_date(future_ms) == "2026-12-20"
    fb = ('var Data_netWorthTrend = [{"x":%d,"y":1.6}];' % future_ms).encode()
    R.run_once(_fund(), tmp_path, transport=_fake_ok(fb))
    st2 = S2.forward_stats(tmp_path)
    assert st2["forward_keys"] == 1
    assert st2["forward_by_fund"] == ["999999"]


def test_28_late_discovered_history_not_forward(tmp_path):
    """基线启动日之后才发现的历史日期，仍不得计入前瞻统计。"""
    from app.fund.forward_observation import store as S2
    old_body = b'var Data_netWorthTrend = [{"x":1700000000000,"y":1.0}];'  # 2023-11-15
    R.run_once(_fund(), tmp_path, transport=_fake_ok(old_body))
    st = S2.forward_stats(tmp_path)
    assert st["forward_keys"] == 0
    assert st["historical_baseline_keys"] == 1
    reg = S2.load_registry(tmp_path)
    e = next(iter(reg["observations"].values()))
    assert e["observation_class"] == "HISTORICAL_BASELINE"
    assert e["forward_observation_eligible"] is False


def test_29_migration_idempotent(tmp_path):
    """迁移重复执行幂等：第二次全跳过，内容不变。"""
    from app.fund.forward_observation import store as S2
    import hashlib
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    import json as _json2
    _rp = tmp_path / "registry.json"
    _rg = _json2.loads(_rp.read_text(encoding="utf-8"))
    for _v in _rg["observations"].values():
        for _k in ("observation_class", "forward_observation_eligible",
                   "baseline_imported_at_utc", "baseline_first_seen_at_utc"):
            _v.pop(_k, None)
    _rp.write_text(_json2.dumps(_rg, ensure_ascii=False, indent=2), encoding="utf-8")
    r1 = S2.migrate_registry_to_classified(tmp_path, baseline_start="2026-12-11")
    snap = (tmp_path / "registry.json").read_bytes()
    h1 = hashlib.sha256(snap).hexdigest()
    r2 = S2.migrate_registry_to_classified(tmp_path, baseline_start="2026-12-11")
    h2 = hashlib.sha256((tmp_path / "registry.json").read_bytes()).hexdigest()
    assert r1["migrated"] == 2 and r2 == {"migrated": 0, "skipped": 2, "total": 2}
    assert h1 == h2


def test_30_forward_first_observed_not_overwritten(tmp_path):
    """前瞻首次时间不被覆盖；原始响应 SHA 不变。"""
    from app.fund.forward_observation import store as S2
    import datetime
    future_ms = int(datetime.datetime(2026, 12, 20, 0, 0,
                      tzinfo=datetime.timezone.utc).timestamp() * 1000)
    fb = ('var Data_netWorthTrend = [{"x":%d,"y":1.6}];' % future_ms).encode()
    r1 = R.run_once(_fund(), tmp_path, transport=_fake_ok(fb))
    sha1 = r1["response_sha256"]
    R.run_once(_fund(), tmp_path, transport=_fake_ok(fb))
    reg = S2.load_registry(tmp_path)
    e = next(iter(reg["observations"].values()))
    assert len(e["history"]) == 2
    assert e["first_observed_at_utc"] == e["history"][0]["observed_at_utc"]
    assert sha1 == hashlib.sha256(fb).hexdigest()


# ==================================================================
# 阶段 3B-9.9.2 基线启动日边界与日期解释口径专项测试
# ==================================================================
def test_31_baseline_day_is_not_forward(tmp_path):
    """基线启动日当天（2026-12-11）的记录必须归入历史基线，不得进入前瞻统计。"""
    from app.fund.forward_observation import store as S2
    day_ms = 1796918400000  # 2026-12-11 00:00:00 +08:00 == 2026-12-10 16:00:00Z
    from app.fund.forward_observation.parse import timestamp_ms_to_nav_date
    assert timestamp_ms_to_nav_date(day_ms) == "2026-12-11"
    body = ('var Data_netWorthTrend = [{"x":%d,"y":1.5}];' % day_ms).encode()
    r = R.run_once(_fund(), tmp_path, transport=_fake_ok(body))
    assert r["status"] == "SUCCESS_WITH_NAV"
    reg = S2.load_registry(tmp_path)
    assert len(reg["observations"]) == 1
    e = next(iter(reg["observations"].values()))
    assert e["nav_date"] == "2026-12-11"
    assert e["observation_class"] == "HISTORICAL_BASELINE"
    assert e["forward_observation_eligible"] is False
    st = S2.forward_stats(tmp_path)
    assert st["forward_keys"] == 0
    assert st["historical_baseline_keys"] == 1


def _strip_to_legacy_format(tmp_path):
    """剥离新分类字段，模拟 3B-9.9.0 旧注册表（UTC 解析器、无解释口径）。"""
    import json as _js
    rp = tmp_path / "registry.json"
    reg = _js.loads(rp.read_text(encoding="utf-8"))
    for v in reg["observations"].values():
        for k in ("observation_class", "forward_observation_eligible",
                  "baseline_imported_at_utc", "baseline_first_seen_at_utc",
                  "date_interpretation", "parser_version"):
            v.pop(k, None)
        for h in v.get("history", []):
            h.pop("parser_version", None)
    rp.write_text(_js.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def test_32_legacy_pingzhong_marked_utc_interpretation(tmp_path):
    """旧 pingzhong 记录标记为 utc_calendar_day 旧口径，parser 0.1.0。"""
    from app.fund.forward_observation import store as S2
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    _strip_to_legacy_format(tmp_path)
    S2.stamp_legacy_interpretation(tmp_path)
    reg = S2.load_registry(tmp_path)
    for e in reg["observations"].values():
        assert e["date_interpretation"] == "utc_calendar_day"
        assert e["parser_version"] == "0.1.0"
        for h in e["history"]:
            assert h["parser_version"] == "0.1.0"


def test_33_money_not_marked_utc_offset(tmp_path):
    """货币基金 FSRQ 字符串记录标记为 source_string_date，不得误标 UTC 偏移。"""
    from app.fund.forward_observation import store as S2
    R.run_once(_fund("000198", "money_yield"), tmp_path, transport=_fake_ok(MONEY_BODY))
    _strip_to_legacy_format(tmp_path)
    S2.stamp_legacy_interpretation(tmp_path)
    reg = S2.load_registry(tmp_path)
    assert len(reg["observations"]) == 2
    for e in reg["observations"].values():
        assert e["date_interpretation"] == "source_string_date"
        assert e["date_interpretation"] != "utc_calendar_day"
        assert e["parser_version"] == "0.1.0"


def test_34_new_records_use_current_parser_version(tmp_path):
    """新记录使用当前解析器版本与 Asia/Shanghai 口径。"""
    from app.fund.forward_observation import store as S2
    from app.fund.forward_observation import PARSER_VERSION
    assert PARSER_VERSION == "0.2.0"
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    reg = S2.load_registry(tmp_path)
    for e in reg["observations"].values():
        assert e["date_interpretation"] == "asia_shanghai_calendar_day"
        assert e["parser_version"] == "0.2.0"
        for h in e["history"]:
            assert h["parser_version"] == "0.2.0"


def test_35_repeat_keeps_first_and_version_history(tmp_path):
    """前瞻记录重复观察不覆盖首次时间；各次历史保留各自解析器版本。"""
    from app.fund.forward_observation import store as S2
    import datetime
    future_ms = int(datetime.datetime(2026, 12, 20, 0, 0,
                      tzinfo=datetime.timezone.utc).timestamp() * 1000)
    body = ('var Data_netWorthTrend = [{"x":%d,"y":1.6}];' % future_ms).encode()
    R.run_once(_fund(), tmp_path, transport=_fake_ok(body))
    first = S2.load_registry(tmp_path)
    k = next(iter(first["observations"]))
    t0 = first["observations"][k]["first_observed_at_utc"]
    R.run_once(_fund(), tmp_path, transport=_fake_ok(body))
    reg = S2.load_registry(tmp_path)
    e = reg["observations"][k]
    assert e["first_observed_at_utc"] == t0
    assert len(e["history"]) == 2
    assert all(h["parser_version"] == "0.2.0" for h in e["history"])


def test_36_stamp_and_reclassify_idempotent(tmp_path):
    """stamp 与 reclassify 重复执行幂等；reclassify 只降级不删除。"""
    from app.fund.forward_observation import store as S2
    import hashlib as _hl
    R.run_once(_fund(), tmp_path, transport=_fake_ok(PING_BODY))
    _strip_to_legacy_format(tmp_path)
    s1 = S2.stamp_legacy_interpretation(tmp_path)
    assert s1["stamped"] == 2 and s1["skipped"] == 0
    s2 = S2.stamp_legacy_interpretation(tmp_path)
    assert s2 == {"stamped": 0, "skipped": 2, "total": 2}
    h1 = _hl.sha256((tmp_path / "registry.json").read_bytes()).hexdigest()
    r1 = S2.reclassify_baseline_boundary(tmp_path)
    # PING_BODY 日期 2023 年 → 已是基线，无需纠正
    assert r1["fixed"] == 0
    h2 = _hl.sha256((tmp_path / "registry.json").read_bytes()).hexdigest()
    assert h1 == h2


def test_37_reclassify_fixes_boundary_day(tmp_path):
    """基线启动日当天被误标 FORWARD 的记录可被纠正，且保留首次时间。"""
    from app.fund.forward_observation import store as S2
    import json as _js
    day_ms = 1796918400000  # 2026-12-11 00:00:00 +08:00
    body = ('var Data_netWorthTrend = [{"x":%d,"y":1.5}];' % day_ms).encode()
    R.run_once(_fund(), tmp_path, transport=_fake_ok(body))
    # 人为模拟旧规则（>=）下的误标
    rp = tmp_path / "registry.json"
    reg = _js.loads(rp.read_text(encoding="utf-8"))
    for e in reg["observations"].values():
        e["observation_class"] = "FORWARD"
        e["forward_observation_eligible"] = True
    rp.write_text(_js.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")
    r = S2.reclassify_baseline_boundary(tmp_path, baseline_start="2026-12-11")
    assert r == {"fixed": 1, "kept_forward": 0, "total": 1}
    reg2 = S2.load_registry(tmp_path)
    e = next(iter(reg2["observations"].values()))
    assert e["observation_class"] == "HISTORICAL_BASELINE"
    assert e["forward_observation_eligible"] is False
    assert "first_observed_at_utc" in e and "baseline_first_seen_at_utc" in e
    st = S2.forward_stats(tmp_path)
    assert st["forward_keys"] == 0 and st["historical_baseline_keys"] == 1
