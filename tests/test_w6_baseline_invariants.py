"""W6 追加式指纹/行数不变量测试。"""
from __future__ import annotations

from tests._db_baseline_invariants import (
    CORE_FUND_TABLES, MIN_NAV_ROWS, assert_fingerprint_append_only,
)


def _fake_fp(nav_rows: int = MIN_NAV_ROWS):
    rc = {k: 1 for k in CORE_FUND_TABLES}
    rc.update({"fund_master": 120, "fund_share_classes": 149, "fund_nav_daily": nav_rows})
    dig = {k: {"rows": rc[k], "sha256": "a" * 64} for k in CORE_FUND_TABLES}
    return {"algorithm": "sha256(stable_serialized_rows)", "sha256": "b" * 64,
            "row_counts": rc, "table_digests": dig}


def test_append_only_fingerprint_accepts_nav_growth_and_rejects_shrink():
    assert_fingerprint_append_only(_fake_fp(MIN_NAV_ROWS))
    assert_fingerprint_append_only(_fake_fp(MIN_NAV_ROWS + 62))
    import pytest
    with pytest.raises(AssertionError):
        assert_fingerprint_append_only(_fake_fp(MIN_NAV_ROWS - 1))
    bad = _fake_fp(MIN_NAV_ROWS)
    bad["table_digests"]["fund_nav_daily"]["rows"] = 1
    with pytest.raises(AssertionError):
        assert_fingerprint_append_only(bad)
