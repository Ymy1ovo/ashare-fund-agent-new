"""阶段 3B-9.20：组合分析工作台页面与交互专项测试（Streamlit AppTest）。

全部使用 tmp_path 临时 SQLite，并将 app.database.db.settings / app.config.settings
monkeypatch 为临时测试库（不连接、不写入真实正式数据库）。
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import os
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app.config as config_module  # noqa: E402
import app.database.db as db_module  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.portfolio import dashboard_service as DS  # noqa: E402
from app.portfolio import migration as PM  # noqa: E402
from app.portfolio import store as PS  # noqa: E402

PAGE_PATH = ROOT / "dashboard" / "pages" / "5_组合分析.py"


@pytest.fixture(autouse=True)
def _restore_main_module():
    """AppTest.from_file 会把 sys.modules['__main__'] 换成页面模块且不恢复；
    后续 multiprocessing spawn 测试会把页面当作主脚本重跑。每个用例后还原。"""
    original = sys.modules.get("__main__")
    try:
        yield
    finally:
        if original is not None:
            sys.modules["__main__"] = original


def _seed_funds(db: Path) -> None:
    con = sqlite3.connect(db)
    try:
        for fid, code, name, l1, l2, idx, track, bench, sid, share in (
            (1, "100001", "测试股票基金", "股票型-普通", "股票型-普通", None, None, None, 1, "100001"),
            (2, "100002", "测试沪深300ETF联接", "股票型-标准指数", "股票型-标准指数", 1,
             "沪深300", "沪深300指数", 2, "100002"),
            (3, "100003", "测试纯债基金", "债券型-普通债券", "债券型-普通债券", None, None, None, 3, "100003"),
        ):
            con.execute(
                "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
                "fund_type_l1, fund_type_l2, is_index_fund, tracking_index, benchmark, "
                "lifecycle_status, source, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (fid, code, name, l1, l2, idx, track, bench, "unknown", "test",
                 "2026-01-01T00:00:00+00:00"))
            con.execute(
                "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
                "share_class_name, is_primary, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                (sid, fid, share, name + "A", 1, "test", "2026-01-01T00:00:00+00:00"))
        con.execute(
            "INSERT INTO fund_share_classes (share_class_id, fund_id, share_class_code, "
            "share_class_name, is_primary, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
            (4, 1, "100011", "测试股票基金C", 0, "test", "2026-01-01T00:00:00+00:00"))
        d0 = date(2022, 1, 3)
        d = d0
        i = 0
        levels = {1: 1.0, 4: 1.0, 2: 1.0, 3: 1.0}
        while i < 800:
            if d.weekday() >= 5:
                d += timedelta(days=1)
                continue
            factor = 0.006 * math.sin(i * 0.37) + 0.002 * math.cos(i * 0.11)
            levels[1] *= 1 + 0.00025 + factor + 0.0005 * math.sin(i * 0.8)
            levels[4] *= 1 + 0.00025 + factor + 0.0005 * math.sin(i * 0.8)
            levels[2] *= 1 + 0.00022 + 0.97 * factor + 0.0004 * math.sin(i * 0.8)
            levels[3] *= 1 + 0.00010 - 0.35 * factor + 0.0002 * math.cos(i * 0.9)
            for sid in (1, 4, 2, 3):
                con.execute(
                    "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                    "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                    (sid, d.isoformat(), "net_value", round(levels[sid], 8),
                     round(levels[sid], 8), "test", "2026-01-01T00:00:00+00:00"))
            d += timedelta(days=1)
            i += 1
        con.commit()
    finally:
        con.close()


def _db(tmp_path: Path, *, with_portfolio_tables: bool = True,
        with_funds: bool = True) -> Path:
    db = tmp_path / "dash_portfolio.db"
    ensure_fund_schema(db)
    if with_portfolio_tables:
        PM.ensure_portfolio_schema(db)
    if with_funds:
        _seed_funds(db)
    return db


def _fp(path: Path) -> dict:
    st = path.stat()
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _patch_settings(monkeypatch, db: Path):
    sentinel = SimpleNamespace(database_path=db, data_dir=db.parent,
                               log_dir=db.parent, report_dir=db.parent)
    monkeypatch.setattr(db_module, "settings", sentinel)
    monkeypatch.setattr(config_module, "settings", sentinel)
    return sentinel


def _app() -> AppTest:
    at = AppTest.from_file(str(PAGE_PATH), default_timeout=30)
    at.run()
    return at


def _text(at: AppTest) -> str:
    parts = []
    for kind in ("title", "header", "subheader", "markdown", "caption", "info",
                 "warning", "error", "success", "metric", "text"):
        for el in at.get(kind):
            value = getattr(el, "value", None)
            if value is None:
                value = getattr(el, "label", "")
            parts.append(str(value))
    for kind in ("warning", "error", "info", "success"):
        for el in at.get(kind):
            body = getattr(el, "value", None)
            if body:
                parts.append(str(body))
    return "\n".join(parts)


def _metric_values(at: AppTest) -> dict:
    out = {}
    for m in at.metric:
        out[m.label] = m.value
    return out


def _add_sample_portfolio(db: Path, name: str = "工作台测试组合") -> int:
    p = PS.create_portfolio({"portfolio_name": name, "currency": "CNY"}, db_path=db)
    PS.import_holdings(p["portfolio_id"], [
        {"fund_code": "100001", "market_value": 6000.0, "shares": 1000.0},
        {"fund_code": "100002", "market_value": 3000.0, "shares": 500.0},
        {"fund_code": "100003", "market_value": 1000.0, "shares": 100.0},
    ], db_path=db)
    return p["portfolio_id"]


# ================================================================ 1. 导入与空状态
def test_page_imports_and_empty_state_without_portfolio(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "场外基金组合分析工作台" in text
    assert "还没有组合" in text
    assert "投资研究辅助" in text
    assert "不接入支付宝" in text
    # 没有组合时不显示分析结果，只显示创建引导
    assert not any("组合收益曲线" in x for x in text)


def test_page_importable_as_module():
    spec = importlib.util.spec_from_file_location("portfolio_dashboard_page", PAGE_PATH)
    assert spec is not None and spec.origin and Path(spec.origin).name == "5_组合分析.py"
    src = PAGE_PATH.read_text(encoding="utf-8")
    assert "init_db(" not in src
    assert "migration_cli" in src and "--apply" in src
    assert "not 真实" not in src


# ================================================================ 2. 无组合表安全提示
def test_missing_portfolio_tables_shows_safe_message_and_no_migration(tmp_path, monkeypatch):
    db = _db(tmp_path, with_portfolio_tables=False)
    _patch_settings(monkeypatch, db)
    before = _fp(db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "组合数据库表尚未初始化" in text
    assert "独立授权" in text
    assert "migration_cli" in text
    assert _fp(db) == before
    con = sqlite3.connect(f"file:{db.resolve().as_posix()}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        con.close()
    assert not ({"portfolio", "portfolio_holding"} & tables)


# ================================================================ 3. 组合 CRUD（页面）
def test_page_create_portfolio_and_no_duplicate_on_rerun(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    at = _app()
    at.text_input(key="pf_create_name").set_value("我的研究组合")
    at.text_input(key="pf_create_currency").set_value("CNY")
    at.button(key="pf_create_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    portfolios = PS.list_portfolios(db)
    assert len(portfolios) == 1
    assert portfolios[0]["portfolio_name"] == "我的研究组合"
    pid = portfolios[0]["portfolio_id"]
    # 普通 rerun（不点提交）不会重复创建组合
    at.run()
    at.run()
    assert len(PS.list_portfolios(db)) == 1
    text = _text(at)
    assert "我的研究组合" in text
    # 修改组合名称和币种
    at.text_input(key="pf_update_name").set_value("改名后的组合")
    at.text_input(key="pf_update_currency").set_value("USD")
    at.button(key="pf_update_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    updated = PS.get_portfolio(pid, db_path=db)
    assert updated["portfolio_name"] == "改名后的组合"
    assert updated["currency"] == "USD"
    assert len(PS.list_portfolios(db)) == 1


def test_page_delete_portfolio_requires_second_confirmation(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    at = _app()
    assert "工作台测试组合" in _text(at)
    # 第一次点击只进入确认状态，不删除
    at.button(key="pf_ask_delete_portfolio").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert PS.list_portfolios(db)
    assert "确认删除组合" in _text(at)
    # 取消后仍保留
    at.button(key="pf_confirm_delete_portfolio_no").click()
    at.run()
    assert PS.list_portfolios(db)
    assert "确认删除组合" not in _text(at)
    # 再次请求并确认才删除
    at.button(key="pf_ask_delete_portfolio").click()
    at.run()
    at.button(key="pf_confirm_delete_portfolio_yes").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert PS.list_portfolios(db) == []
    assert "还没有组合" in _text(at)


# ================================================================ 4. 持仓表单增改删
def test_page_add_edit_delete_holding_with_validation(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    at = _app()
    # 非法：负数金额
    at.text_input(key="pf_h_fund_code").set_value("100001")
    at.text_input(key="pf_h_market_value").set_value("-5")
    at.button(key="pf_add_holding_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert "不能为负数" in _text(at)
    assert len(PS.list_holdings(pid, db_path=db)) == 3
    # 合法添加未匹配基金（保留并标记）
    at.text_input(key="pf_h_fund_code").set_value("999999")
    at.text_input(key="pf_h_fund_name").set_value("手工命名基金")
    at.text_input(key="pf_h_market_value").set_value("500")
    at.text_input(key="pf_h_shares").set_value("100")
    at.button(key="pf_add_holding_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    rows = PS.list_holdings(pid, db_path=db)
    assert len(rows) == 4
    unmatched = [h for h in rows if h["fund_code"] == "999999"]
    assert unmatched and unmatched[0]["match_status"] == "unmatched_fund_code"
    assert "未完全匹配" in _text(at) or "未匹配" in _text(at)
    # 编辑第一条持仓（修改市值）——使用该持仓ID的动态 key
    hid = rows[0]["holding_id"]
    at.text_input(key=f"pf_edit_mv_{hid}").set_value("6500")
    at.button(key=f"pf_edit_submit_{hid}").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert PS.get_holding(pid, hid, db_path=db)["market_value"] == 6500
    # 删除需要二次确认
    at.button(key=f"pf_ask_delete_holding_{hid}").click()
    at.run()
    assert len(PS.list_holdings(pid, db_path=db)) == 4
    at.button(key=f"pf_confirm_delete_holding_yes_{hid}").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(PS.list_holdings(pid, db_path=db)) == 3


# ================================================================ 5-7. CSV 模板/校验/原子导入
def test_csv_template_and_helper_validation():
    template = DS.csv_template_text()
    header = template.lstrip("\ufeff").strip().split(",")
    assert header == list(DS.CSV_COLUMNS)
    assert "fund_code" in header and "market_value" in header
    assert DS.csv_template_bytes().startswith(b"\xef\xbb\xbf")


def test_csv_parse_detects_errors_and_does_not_silently_ignore(tmp_path):
    db = _db(tmp_path)
    ok = DS.parse_holdings_csv(
        "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,"
        "purchase_date,redeem_fee_rate,recorded_at\n"
        "100001,测试股票基金,100001,1000,6000,5000,5.0,2023-01-03,0.005,2024-01-01T00:00:00+00:00\n",
        db)
    assert ok["errors"] == [] and len(ok["rows"]) == 1
    assert ok["rows"][0]["fund_code"] == "100001"
    assert ok["rows"][0]["fund_id"] == 1
    bad = DS.parse_holdings_csv(
        "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,"
        "purchase_date,redeem_fee_rate,recorded_at\n"
        "100001,测试,100001,1000,6000,5000,5.0,2023-01-03,0.005,\n"
        "BAD,坏代码,100001,10,100,100,1.0,2023-01-03,0.005,\n"
        "100002,负市值,100002,10,-100,100,1.0,2023-01-03,0.005,\n", db)
    assert len(bad["errors"]) >= 2
    assert any("fund_code" in e["message"] for e in bad["errors"])
    assert any("不能为负数" in e["message"] for e in bad["errors"])
    header_bad = DS.parse_holdings_csv("fund_code,unknown_col\n100001,1\n", db)
    assert header_bad["header_error"] and "未知列" in header_bad["header_error"]
    missing_header = DS.parse_holdings_csv("fund_name\nfoo\n", db)
    assert missing_header["header_error"] and "缺少必填列" in missing_header["header_error"]


def test_page_csv_upload_preview_error_and_atomic_import(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    at = _app()
    bad_csv = (
        "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,"
        "purchase_date,redeem_fee_rate,recorded_at\n"
        "100001,测试股票,100001,1000,6000,5000,5.0,2023-01-03,0.005,\n"
        "BAD,坏代码,100001,10,100,100,1.0,2023-01-03,0.005,\n"
    ).encode("utf-8")
    at.file_uploader(key="pf_csv_uploader").set_value(("bad.csv", bad_csv, "text/csv"))
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "发现" in text and "错误" in text
    assert "确认导入" not in text
    assert len(PS.list_holdings(pid, db_path=db)) == 3
    # 合法 CSV：先预览，未确认不写入
    good_csv = (
        "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,"
        "purchase_date,redeem_fee_rate,recorded_at\n"
        "100001,测试股票基金,100011,1000,6000,5000,5.0,2023-01-03,0.005,\n"
        "100002,测试沪深300ETF联接,100002,500,3000,2500,5.0,2023-01-03,0.005,\n"
    ).encode("utf-8")
    at.file_uploader(key="pf_csv_uploader").set_value(("good.csv", good_csv, "text/csv"))
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "待导入预览" in text
    confirm_buttons = [b for b in at.button if b.key == "pf_csv_confirm_import"]
    assert confirm_buttons and "确认导入 2 条" in confirm_buttons[0].label
    assert len(PS.list_holdings(pid, db_path=db)) == 3  # 未确认，不写入
    at.button(key="pf_csv_confirm_import").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    rows = PS.list_holdings(pid, db_path=db)
    assert len(rows) == 5
    assert any(h["fund_code"] == "100001" and h["share_code"] == "100011" for h in rows)


def test_csv_atomic_import_store_does_not_partially_write(tmp_path):
    db = _db(tmp_path)
    pid = _add_sample_portfolio(db)
    before = len(PS.list_holdings(pid, db_path=db))
    with pytest.raises(PS.PortfolioValidationError):
        PS.import_holdings(pid, [
            {"fund_code": "100001", "market_value": 100.0},
            {"fund_code": "BAD", "market_value": 100.0},
        ], db_path=db)
    assert len(PS.list_holdings(pid, db_path=db)) == before


# ================================================================ 8-16. 分析展示
def test_page_analysis_sections_static_backfill_and_disclosures(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "静态权重回溯，不代表真实账户历史收益。" in text
    assert "收益相关性不等于底层股票持仓重叠" in text
    assert "压力测试是静态假设情景，不是收益预测。" in text
    assert "acc_nav" in text
    assert "不代表底层股票持仓穿透" in text or "不代表底层股票持仓" in text
    metrics = _metric_values(at)
    assert metrics.get("组合总市值（元）") == "10,000.00"
    assert metrics.get("最大单只持仓权重") == "60.00%"
    assert metrics.get("前三大持仓集中度") == "100.00%"
    assert metrics.get("持仓数量") == "3"
    assert metrics.get("近1个月") not in (None, "", "数据不足")
    assert metrics.get("年化波动率（可计算时）") not in (None, "", "数据不足")
    assert metrics.get("最大回撤") not in (None, "", "数据不足")
    assert "年化收益（可计算时）" in metrics
    # 图表：收益曲线与权重条形图至少存在
    assert len(at.get("arrow_vega_lite_chart")) >= 1 or len(at.get("vega_lite_chart")) >= 1
    assert len(at.dataframe) >= 5
    # 相关性矩阵、高相关对、压力情景、快照区域标题
    assert "基金两两收益相关系数矩阵" in text
    assert "高相关基金组合" in text
    assert "单只基金下跌 5% / 10% / 20% 的组合影响" in text
    assert "股票型/指数型基金同步下跌 10% 的组合影响" in text
    assert "历史快照" in text


def test_page_missing_market_value_does_not_pretend_complete(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    first = PS.list_holdings(pid, db_path=db)[0]
    PS.update_holding(pid, first["holding_id"], {"market_value": None}, db_path=db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "持仓市值不完整" in text
    assert "不能假装组合总市值/权重完整" in text
    assert "数据不足" in text
    metrics = _metric_values(at)
    assert metrics.get("组合总市值（元）") == "数据不足"
    assert metrics.get("最大单只持仓权重") == "数据不足"
    assert metrics.get("前三大持仓集中度") == "数据不足"


def test_page_unmatched_fund_display(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    p = PS.create_portfolio({"portfolio_name": "未匹配展示"}, db_path=db)
    PS.add_holding(p["portfolio_id"], {"fund_code": "999999",
                                       "fund_name": "手工未匹配", "market_value": 500.0}, db_path=db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "未完全匹配" in text or "未匹配" in text
    assert "999999" in text
    assert "数据不足" in text or "数据不足" in text or "组合收益/风险数据不足" in text


def test_page_insufficient_data_and_correlation_insufficient_display(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    p = PS.create_portfolio({"portfolio_name": "数据不足组合"}, db_path=db)
    PS.add_holding(p["portfolio_id"], {"fund_code": "999999", "market_value": 100.0}, db_path=db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "少于 2 条持仓" in text or "没有可展示的基金对" in text or "数据不足" in text
    assert "数据不足" in text
    # 无持仓/不足时不显示虚构的数值 0 风险
    assert "近1个月" in _metric_values(at)
    assert _metric_values(at).get("最大回撤") == "数据不足"


def test_page_snapshot_create_list_view_and_compare(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    pid = _add_sample_portfolio(db)
    at = _app()
    # 创建第一个快照
    at.text_input(key="pf_snap_date").set_value("2024-01-31")
    at.text_input(key="pf_snap_note").set_value("第一次快照")
    at.button(key="pf_snapshot_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    snaps = PS.list_snapshots(pid, db_path=db)
    assert len(snaps) == 1 and snaps[0]["snapshot_date"] == "2024-01-31"
    # 修改当前持仓后再创建第二个快照
    h = PS.list_holdings(pid, db_path=db)[0]
    PS.update_holding(pid, h["holding_id"], {"market_value": 9000.0}, db_path=db)
    at.run()
    at.text_input(key="pf_snap_date").set_value("2024-02-29")
    at.text_input(key="pf_snap_note").set_value("第二次快照")
    at.button(key="pf_snapshot_submit").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    snaps = PS.list_snapshots(pid, db_path=db)
    assert len(snaps) == 2
    # 旧快照仍保留旧市值，不被当前修改污染
    old = PS.get_snapshot(snaps[0]["snapshot_id"], db_path=db)
    assert old["holdings"][0]["market_value"] == 6000.0
    text = _text(at)
    assert "快照ID" in text or "历史快照" in text
    assert "比较两个历史快照的持仓变化" in text
    table_text = "\n".join(
        str(getattr(df, "value", df)) for df in at.dataframe)
    assert "第一次快照" in table_text or "第二次快照" in table_text
    # 查看快照结构分析区域
    assert "历史快照" in text and "的持仓明细" in text


def test_page_no_migration_or_implicit_db_init_calls(tmp_path, monkeypatch):
    db = _db(tmp_path, with_portfolio_tables=True)
    _patch_settings(monkeypatch, db)
    _add_sample_portfolio(db)
    before = _fp(db)
    # 页面执行时不得调用 ensure_portfolio_schema/迁移 CLI
    def forbidden(*args, **kwargs):
        raise AssertionError("页面不得调用迁移函数")
    monkeypatch.setattr(PM, "ensure_portfolio_schema", forbidden)
    monkeypatch.setattr(db_module, "init_db", forbidden)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    assert _fp(db) == before


def test_page_schema_missing_does_not_create_tables_on_any_rerun(tmp_path, monkeypatch):
    db = _db(tmp_path, with_portfolio_tables=False)
    _patch_settings(monkeypatch, db)
    before = _fp(db)
    at = _app()
    at.run()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert _fp(db) == before
    con = sqlite3.connect(f"file:{db.resolve().as_posix()}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        con.close()
    assert not ({"portfolio", "portfolio_holding"} & tables)


# ================================================================ 辅助矩阵/差异
def test_dashboard_service_matrix_and_snapshot_diff(tmp_path):
    pairs = [
        {"holding_id_a": 1, "holding_id_b": 2, "fund_code_a": "A", "fund_code_b": "B",
         "status": "ok", "correlation": 0.9, "common_sample_count": 100,
         "high_positive_correlation": True, "same_fund_different_share": False},
        {"holding_id_a": 1, "holding_id_b": 3, "fund_code_a": "A", "fund_code_b": "C",
         "status": "insufficient_data", "correlation": None, "common_sample_count": 10,
         "high_positive_correlation": False, "same_fund_different_share": False},
    ]
    holdings = [{"holding_id": 1, "fund_code": "A", "fund_name": "基金A"},
                {"holding_id": 2, "fund_code": "B", "fund_name": "基金B"},
                {"holding_id": 3, "fund_code": "C", "fund_name": "基金C"}]
    corr, samples = DS.correlation_matrix({"pairs": pairs}, holdings)
    assert corr.shape == (3, 3)
    assert corr.iloc[0, 1] == pytest.approx(0.9) and corr.iloc[1, 0] == pytest.approx(0.9)
    assert math.isnan(corr.iloc[0, 2])  # 不足不填0
    assert samples.iloc[0, 2] == 10
    a = {"holdings": [{"fund_code": "A", "share_code": "A1", "fund_name": "A",
                       "shares": 100, "market_value": 1000},
                      {"fund_code": "B", "share_code": "B1", "fund_name": "B",
                       "shares": 50, "market_value": 500}]}
    b = {"holdings": [{"fund_code": "A", "share_code": "A1", "fund_name": "A",
                       "shares": 200, "market_value": 1200},
                      {"fund_code": "C", "share_code": "C1", "fund_name": "C",
                       "shares": 20, "market_value": 300}]}
    diff = DS.snapshot_diff(a, b)
    status = dict(zip(diff["基金代码"], diff["状态"]))
    assert status["A"] == "变更" and status["B"] == "移除" and status["C"] == "新增"
    row_a = diff[diff["基金代码"] == "A"].iloc[0]
    assert row_a["份额变化"] == 100 and row_a["市值变化"] == 200


def test_page_no_positive_rank_or_auto_trade_wording(tmp_path, monkeypatch):
    db = _db(tmp_path)
    _patch_settings(monkeypatch, db)
    _add_sample_portfolio(db)
    at = _app()
    assert not at.exception, [e.value for e in at.exception]
    text = _text(at)
    assert "不是自动投资系统" in text
    assert "正式排名" in text or "不构成投资建议" in text
