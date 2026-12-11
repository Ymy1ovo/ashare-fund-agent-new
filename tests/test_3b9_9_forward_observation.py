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


# 4 后续重复观察不覆盖首次观察时间
def test_04_repeat_does_not_overwrite_first(tmp_path):
    t = _fake_ok(PING_BODY)
    R.run_once(_fund(), tmp_path, transport=t)
    first = S.load_registry(tmp_path)["observations"]
    first_ts = {k: v["first_observed_at_utc"] for k, v in first.items()}
    R.run_once(_fund(), tmp_path, transport=t)
    second = S.load_registry(tmp_path)["observations"]
    assert {k: v["first_observed_at_utc"] for k, v in second.items()} == first_ts
    assert all(len(v["history"]) == 2 for v in second.values())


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
