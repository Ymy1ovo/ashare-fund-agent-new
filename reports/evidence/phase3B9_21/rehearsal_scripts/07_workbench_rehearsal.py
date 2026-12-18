import json, sqlite3, sys, traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(r"D:\ymy\jj-agent")
sys.path.insert(0, str(ROOT))
COPY = ROOT / "logs" / "b921_rehearsal" / "rehearsal_copy.db"
EV = ROOT / "reports" / "evidence" / "phase3B9_21"

import app.config as config_module
import app.database.db as db_module
_s = SimpleNamespace(database_path=COPY, data_dir=COPY.parent, log_dir=COPY.parent, report_dir=COPY.parent)
config_module.settings = _s
db_module.settings = _s

from streamlit.testing.v1 import AppTest
from app.portfolio import store as PS
from app.portfolio import dashboard_service as DS

PAGE = ROOT / "dashboard" / "pages" / "5_组合分析.py"
result = {"steps": []}

def log(step_name, **kw):
    result["steps"].append({"step": step_name, **kw})
    print("STEP", step_name, json.dumps(kw, ensure_ascii=False))

def run(at, label):
    at.run()
    assert not at.exception, (label, [e.value for e in at.exception])
    return at

def text_of(at):
    parts = []
    for kind in ("title", "subheader", "markdown", "caption", "info", "warning", "error", "success", "metric"):
        for el in at.get(kind):
            v = getattr(el, "value", None)
            if v is None:
                v = getattr(el, "label", "")
            parts.append(str(v))
    return "\n".join(parts)

def frame_text(at):
    out = []
    for df in at.dataframe:
        v = getattr(df, "value", None)
        out.append(str(v))
    return "\n".join(out)

at = AppTest.from_file(str(PAGE), default_timeout=60).run()
assert not at.exception, [e.value for e in at.exception]
assert "还没有组合" in text_of(at)
log("initial_empty_state", portfolios=len(PS.list_portfolios(COPY)))

# 1. 创建测试组合
at.text_input(key="pf_create_name").set_value("3B-9.21 演练组合（模拟持仓）")
at.text_input(key="pf_create_currency").set_value("CNY")
at.button(key="pf_create_submit").click()
run(at, "create portfolio")
portfolios = PS.list_portfolios(COPY)
assert len(portfolios) == 1
pid = portfolios[0]["portfolio_id"]
log("create_portfolio", portfolio_id=pid, name=portfolios[0]["portfolio_name"], currency=portfolios[0]["currency"])

# 2. 页面表单添加 4 只不同类型真实基金（模拟持仓）
form_holdings = [
    ("110020", "110020", "21178.75", "35000", "30000", "1.4165", "2023-01-03", "0.005"),
    ("110022", "110022", "6644.52", "20000", "21000", "3.1607", "2023-01-03", "0.005"),
    ("000015", "000015", "12488.29", "20000", "19000", "1.5214", "2023-01-03", "0.005"),
    ("000001", "000001", "7142.86", "10000", "9500", "1.3300", "2023-01-03", "0.005"),
]
for code, share, shares, mv, cost, nav, pdate, fee in form_holdings:
    at.text_input(key="pf_h_fund_code").set_value(code)
    at.text_input(key="pf_h_fund_name").set_value("")
    at.text_input(key="pf_h_share_code").set_value(share)
    at.text_input(key="pf_h_shares").set_value(shares)
    at.text_input(key="pf_h_market_value").set_value(mv)
    at.text_input(key="pf_h_cost_amount").set_value(cost)
    at.text_input(key="pf_h_cost_nav").set_value(nav)
    at.text_input(key="pf_h_purchase_date").set_value(pdate)
    at.text_input(key="pf_h_redeem_fee_rate").set_value(fee)
    at.button(key="pf_add_holding_submit").click()
    run(at, f"add holding {code}")
rows = PS.list_holdings(pid, db_path=COPY)
log("form_add_holdings", count=len(rows), holdings=[(h["fund_code"], h["fund_name"], h["match_status"], h["shares"], h["market_value"]) for h in rows])
assert len(rows) == 4 and all(h["match_status"] == "matched" for h in rows)

# 3. CSV 模板存在 + 合法 CSV 导入 000051（第5只，指数型）
dl = [b for b in at.get("download_button")]
log("csv_template_download_button", labels=[getattr(b, "label", None) for b in dl])
assert any("下载 CSV 模板" in str(getattr(b, "label", "")) for b in dl)
legal_csv = (
    "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,purchase_date,redeem_fee_rate,recorded_at\n"
    "000051,华夏沪深300ETF联接,000051,16231.66,25000,22000,1.5390,2023-01-03,0.005,2026-12-18T00:00:00+00:00\n"
).encode("utf-8")
at.file_uploader(key="pf_csv_uploader").set_value(("legal_holdings.csv", legal_csv, "text/csv"))
run(at, "upload legal csv")
assert any(b.key == "pf_csv_confirm_import" for b in at.button)
assert "待导入预览" in text_of(at)
log("legal_csv_preview", holdings_before_confirm=len(PS.list_holdings(pid, db_path=COPY)))
assert len(PS.list_holdings(pid, db_path=COPY)) == 4
at.button(key="pf_csv_confirm_import").click()
run(at, "confirm legal csv import")
rows = PS.list_holdings(pid, db_path=COPY)
log("legal_csv_imported", count=len(rows), codes=[h["fund_code"] for h in rows])
assert len(rows) == 5 and any(h["fund_code"] == "000051" for h in rows)

# 4. 含错误行 CSV：整批拦截
bad_csv = (
    "fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,purchase_date,redeem_fee_rate,recorded_at\n"
    "000198,天弘余额宝货币,000198,1000,10000,10000,1.0,2023-01-03,0.0,\n"
    "BAD,坏代码,000001,100,100,100,1.0,2023-01-03,0.005,\n"
).encode("utf-8")
at.file_uploader(key="pf_csv_uploader").set_value(("bad_holdings.csv", bad_csv, "text/csv"))
run(at, "upload bad csv")
assert not any(b.key == "pf_csv_confirm_import" for b in at.button)
assert "错误" in text_of(at)
assert "BAD" not in [h["fund_code"] for h in PS.list_holdings(pid, db_path=COPY)]
assert len(PS.list_holdings(pid, db_path=COPY)) == 5
log("bad_csv_blocked_atomic", holdings_count=len(PS.list_holdings(pid, db_path=COPY)), has_confirm_button=False)

# 5. 修改组合名称和币种
at.text_input(key="pf_update_name").set_value("3B-9.21 演练组合（模拟持仓·已更新）")
at.text_input(key="pf_update_currency").set_value("USD")
at.button(key="pf_update_submit").click()
run(at, "update portfolio")
pf = PS.get_portfolio(pid, db_path=COPY, include_holdings=False)
log("update_portfolio", name=pf["portfolio_name"], currency=pf["currency"])
assert pf["portfolio_name"].endswith("已更新）") and pf["currency"] == "USD"

# 6. 创建快照 A（修改前）
at.text_input(key="pf_snap_date").set_value("2026-11-18")
at.text_input(key="pf_snap_note").set_value("演练快照A（修改前）")
at.button(key="pf_snapshot_submit").click()
run(at, "create snapshot A")
snaps = PS.list_snapshots(pid, db_path=COPY)
log("snapshot_A_created", snapshots=[(s["snapshot_id"], s["snapshot_date"], s["note"], s["holding_count"]) for s in snaps])
assert len(snaps) == 1

# 7. 修改一条持仓（110020 市值 35000 -> 38000）
rows = PS.list_holdings(pid, db_path=COPY)
h110020 = next(h for h in rows if h["fund_code"] == "110020")
at.text_input(key=f"pf_edit_mv_{h110020['holding_id']}").set_value("38000")
at.button(key=f"pf_edit_submit_{h110020['holding_id']}").click()
run(at, "edit holding 110020")
assert PS.get_holding(pid, h110020["holding_id"], db_path=COPY)["market_value"] == 38000
log("edit_holding", holding_id=h110020["holding_id"], old_market_value=35000, new_market_value=38000)

# 8. 删除一条持仓并验证二次确认（000051）
rows = PS.list_holdings(pid, db_path=COPY)
h000051 = next(h for h in rows if h["fund_code"] == "000051")
at.button(key=f"pf_ask_delete_holding_{h000051['holding_id']}").click()
run(at, "ask delete holding 000051")
assert len(PS.list_holdings(pid, db_path=COPY)) == 5  # 未确认不删除
assert "确认删除持仓" in text_of(at)
log("delete_holding_second_confirm", after_first_click_count=5, confirm_prompt=True)
at.button(key=f"pf_confirm_delete_holding_yes_{h000051['holding_id']}").click()
run(at, "confirm delete holding 000051")
rows = PS.list_holdings(pid, db_path=COPY)
log("delete_holding_confirmed", count=len(rows), codes=[h["fund_code"] for h in rows])
assert len(rows) == 4 and not any(h["fund_code"] == "000051" for h in rows)

# 9. 创建快照 B（修改后）
at.text_input(key="pf_snap_date").set_value("2026-12-18")
at.text_input(key="pf_snap_note").set_value("演练快照B（修改后）")
at.button(key="pf_snapshot_submit").click()
run(at, "create snapshot B")
snaps = PS.list_snapshots(pid, db_path=COPY)
log("snapshot_B_created", snapshots=[(s["snapshot_id"], s["snapshot_date"], s["note"], s["holding_count"]) for s in snaps])
assert len(snaps) == 2
snapA = PS.get_snapshot(snaps[0]["snapshot_id"], db_path=COPY)
snapB = PS.get_snapshot(snaps[1]["snapshot_id"], db_path=COPY)
diff = DS.snapshot_diff(snapA, snapB)
diff_status = dict(zip(diff["基金代码"], diff["状态"]))
log("snapshot_diff", status=diff_status, has_compare_section="比较两个历史快照的持仓变化" in text_of(at))
assert diff_status.get("110020") == "变更" and diff_status.get("000051") == "移除"
assert "比较两个历史快照的持仓变化" in text_of(at)
assert "变更" in frame_text(at) and "移除" in frame_text(at)

# 10. 再次修改当前持仓，验证历史快照不被污染
at.text_input(key=f"pf_edit_mv_{h110020['holding_id']}").set_value("40000")
at.button(key=f"pf_edit_submit_{h110020['holding_id']}").click()
run(at, "edit holding again after snapshots")
snapA2 = PS.get_snapshot(snaps[0]["snapshot_id"], db_path=COPY)
snapB2 = PS.get_snapshot(snaps[1]["snapshot_id"], db_path=COPY)
mvA = next(h["market_value"] for h in snapA2["holdings"] if h["fund_code"] == "110020")
mvB = next(h["market_value"] for h in snapB2["holdings"] if h["fund_code"] == "110020")
cur_mv = PS.get_holding(pid, h110020["holding_id"], db_path=COPY)["market_value"]
log("snapshot_immutable_after_current_edit", snapshot_A_mv=mvA, snapshot_B_mv=mvB, current_mv=cur_mv)
assert mvA == 35000 and mvB == 38000 and cur_mv == 40000

# 11. 分析展示检查
final_text = text_of(at)
metrics = {m.label: m.value for m in at.metric}
result["final_page_text"] = final_text
checks = {
    "static_weight_warning": "静态权重回溯，不代表真实账户历史收益。" in final_text,
    "correlation_disclaimer": "收益相关性不等于底层股票持仓重叠" in final_text,
    "stress_disclaimer": "压力测试是静态假设情景，不是收益预测。" in final_text,
    "correlation_matrix": "基金两两收益相关系数矩阵" in final_text,
    "stress_single": "单只基金下跌 5% / 10% / 20% 的组合影响" in final_text,
    "stress_group": "股票型/指数型基金同步下跌 10% 的组合影响" in final_text,
    "snapshot_section": "历史快照" in final_text,
    "structure_total_value": metrics.get("组合总市值（元）") == "90,000.00",
}
result["metrics"] = metrics
result["checks"] = checks
log("analysis_checks", checks=checks, metrics=metrics)
assert all(checks.values()), checks
assert not at.exception
final_rows = PS.list_holdings(pid, db_path=COPY)
log("final_state", holdings=[(h["fund_code"], h["fund_name"], h["market_value"], h["match_status"]) for h in final_rows], snapshot_count=len(PS.list_snapshots(pid, db_path=COPY)))
result["portfolio_id"] = pid
result["final_holdings"] = [(h["fund_code"], h["fund_name"], h["shares"], h["market_value"], h["match_status"]) for h in final_rows]
(EV / "workbench_rehearsal_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("ALL_STEPS_OK")
