"""阶段 3B-33：终止份额 F10 jbgk 回退解析专项测试（临时/假传输，不写正式库）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.backfill_prep import validate_backfill_manifest  # noqa: E402
from app.fund_research_workbench.f10_fee_backfill import (  # noqa: E402
    collect_f10_fee_evidence, parse_f10_jjfl_page,
)


def _fee_html(mgmt="0.60", cust="0.20", sales="---"):
    def cell(label, val):
        text = f"{val}%（每年）" if val != "---" else "---"
        return f'<td class="th">{label}</td><td class="w135">{text}</td>'
    return (
        "<html><body><table><tr>"
        + cell("管理费率", mgmt) + cell("托管费率", cust) + cell("销售服务费率", sales)
        + "</tr></table></body></html>"
    )


def test_parse_jbgk_like_html():
    p = parse_f10_jjfl_page(_fee_html("0.60", "0.20", "0.00"), "000007")
    assert p["management"] == 0.006
    assert p["custody"] == 0.002
    assert p["sales_service"] == 0.0
    p2 = parse_f10_jjfl_page(_fee_html("0.60", "0.20", "---"), "000007")
    assert p2["sales_service"] is None


def test_collect_falls_back_to_jbgk_when_jjfl_empty_or_error():
    jjfl_empty = "<html><body>(000007)基金费率 暂无数据</body></html>".encode("utf-8")
    jbgk = _fee_html("0.60", "0.20", "0.00").encode("utf-8")

    def transport(url, timeout):
        if "jjfl_000007" in url:
            return jjfl_empty, 200
        if "jbgk_000007" in url:
            return jbgk, 200
        if "jjfl_000008" in url:
            return b"", 502
        if "jbgk_000008" in url:
            return _fee_html("0.30", "0.10", "---").encode("utf-8"), 200
        return b"", 404

    ev = collect_f10_fee_evidence(["000007", "000008"], transport=transport)
    assert len(ev["errors"]) == 0
    by_key = {(i["share_code"], i["fee_type"]): i for i in ev["items"]}
    assert set(by_key) == {
        ("000007", "management"), ("000007", "custody"), ("000007", "sales_service"),
        ("000008", "management"), ("000008", "custody"),
    }
    assert by_key[("000007", "management")]["rate"] == 0.006
    assert "jbgk_000007.html" in by_key[("000007", "management")]["source_url"]
    assert by_key[("000007", "management")]["page_type"] == "jbgk"
    assert by_key[("000007", "sales_service")]["zero_fee_evidence"]
    assert "jbgk_000008.html" in by_key[("000008", "management")]["source_url"]
    assert by_key[("000008", "management")]["rate"] == 0.003
    assert validate_backfill_manifest(ev)["valid"] is True
    # 两页都无数据时仍保留 error，不填 0
    ev2 = collect_f10_fee_evidence(["000009"], transport=lambda u, t: (jjfl_empty, 200))
    assert ev2["items"] == [] and ev2["errors"]
