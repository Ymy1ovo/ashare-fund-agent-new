"""阶段 3B-27：场外基金研究入口与使用指南页面专项测试（只读静态页）。"""
from __future__ import annotations

import py_compile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PAGE13 = ROOT / "dashboard" / "pages" / "13_研究入口与使用指南.py"
GUIDE = ROOT / "reports" / "non_technical_user_guide.md"
FORBIDDEN = ("建议买入", "建议卖出", "推荐买入", "推荐卖出",
             "立即买入", "立即卖出", "应当申购", "应当赎回")


def test_page13_static_content_and_apptest_render():
    assert PAGE13.is_file()
    py_compile.compile(str(PAGE13), doraise=True)
    text = PAGE13.read_text(encoding="utf-8")
    for needed in (
        "场外基金研究入口与使用指南", "研究沙盒", "不构成任何正式投资建议",
        "research_only", "is_formal_advice", "report_gate_dict",
        "场外基金回测", "基金筛选与对比", "多基金组合定投回测",
        "每日研究日报", "历史研究日报",
        "持仓偏离与风险预警", "用户配置",
        "/api/fund-research/gates", "/api/fund-research/funds/{code}",
        "/api/fund-research/compare", "/api/fund-research/risk-alerts/evaluate",
        "23:00", "不提供写入/交易接口",
    ):
        assert needed in text, needed
    for word in ("init_db", *FORBIDDEN):
        assert word not in text, word

    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(PAGE13), default_timeout=60)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not at.error, [str(e.value) for e in at.error]
    texts = "\n".join(str(getattr(el, "value", "")) for kind in (
        "title", "markdown", "caption", "warning", "info", "error", "success")
        for el in at.get(kind))
    texts += "\n" + "\n".join(str(m.label) for m in at.metric)
    assert "场外基金研究入口与使用指南" in texts
    assert "研究沙盒" in texts
    assert "页面 6 场外基金回测" in texts
    assert "/api/fund-research/funds/{code}" in texts
    assert "回测执行门禁" in texts
    metric_values = [str(m.value) for m in at.metric]
    assert metric_values.count("关闭") >= 3


def test_non_technical_guide_mentions_entry_page_and_pages_exist():
    text = GUIDE.read_text(encoding="utf-8")
    assert "阶段 3B-27" in text
    assert "页面 13 研究入口与使用指南" in text
    assert "页面 6～13" in text
    for word in FORBIDDEN:
        assert word not in text, word
    for p in range(6, 14):
        assert list((ROOT / "dashboard" / "pages").glob(f"{p}_*.py")), p
