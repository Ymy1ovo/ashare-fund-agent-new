# W26 全市场基金研究与决策系统 · 使用指南

> 本系统为研究沙盒：仅用于公开基金数据研究、历史回测与学习，不构成任何正式投资建议或收益承诺，不提供交易或申赎指令。全部输出携带 `research_only=True`、`is_formal_advice=False`。三项业务门禁保持关闭。

## 一、系统组成

| 层 | 位置 | 作用 |
| --- | --- | --- |
| 数据层（独立市场库） | `data/market_agent.db`（被 gitignore 忽略） | 全市场清单/最新快照 + 全市场历史净值/货币收益 + 抓取状态 + 指标 + 历史宽度 + 类型轮动 + 决策/简报缓存 |
| 数据抓取与增量 | `app/market_agent/store.py`、`history_ingest.py`、`schema_w26.py` | AKShare 全市场快照；东方财富 pingzhongdata 全量历史（断点续跑/礼貌限速）；每日快照追加历史（无需 2 万次请求） |
| 分析层 | `analytics.py` | 单基 1月/3月/6月/1年/3年/5年收益、年化波动/回撤/夏普/Calmar/趋势/综合评分；全市场历史宽度与复合指数；类型轮动；筛选排行；中期状态 |
| 策略与决策层 | `strategy.py`、`decision.py`、`backtest_universe.py` | 8% 固定 6 基金趋势回测；全市场分桶选基目标组合；组合风险/VaR/压力测试；全市场逐月选基回测 |
| Agent | `agent.py` | 基金查询、多基金对比、全市场筛选、类型轮动、市场分析、全市场决策、持仓偏离诊断 |
| 接口 | `scripts/run_market_agent.py`、`app/api/market_agent.py`、`dashboard/pages/14_市场分析与决策Agent.py` | CLI / 只读 FastAPI / Streamlit 页面（页面需自行启动，默认不常驻） |
| 调度 | `scripts/register_market_agent_task.ps1`（可选） | 注册每日 09:15 增量任务；不自动执行 |

正式库 `data/fund_agent.db` 全程只读，不重建、不覆盖。

## 二、首次初始化（全市场历史全量抓取）

```powershell
# 1) 全量抓取全市场基金历史（约 3 万只，礼貌限速 10 请求/秒，可断点续跑）
$env:PYTHONUTF8="1"
.venv\Scripts\python.exe scripts\run_market_agent.py ingest-history --scope universe --workers 4 --rate 10

# 2) 把最新全市场快照追加到历史表（补齐 QDII 等最新净值日；幂等）
.venv\Scripts\python.exe scripts\run_market_agent.py refresh-universe
.venv\Scripts\python.exe scripts\run_market_agent.py append-history

# 3) 计算全市场单基指标、历史宽度、类型轮动（流式扫描，约数分钟）
.venv\Scripts\python.exe scripts\run_market_agent.py compute-metrics

# 4) 生成全市场决策与每日简报
.venv\Scripts\python.exe scripts\run_market_agent.py decision
.venv\Scripts\python.exe scripts\run_market_agent.py brief

# 5) 全市场历史动态选基回测（可选，研究参考）
.venv\Scripts\python.exe scripts\run_market_agent.py backtest-universe
```

## 三、每日增量更新

```powershell
$env:PYTHONUTF8="1"
.venv\Scripts\python.exe scripts\run_market_agent.py daily
```

`daily` 依次执行：抓取全市场最新快照 → 追加最新净值到历史表 → 重算全市场指标/宽度/类型轮动 → 更新 8% 策略参考回测 → 生成每日简报、全市场决策与 Markdown/JSON 到 `reports/market_agent/`。

可选注册每日 09:15 定时任务（不与常驻服务冲突）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_market_agent_task.ps1
```

## 四、查询与决策示例

```powershell
# 基金查询（含全市场历史指标、同类型排名）
.venv\Scripts\python.exe scripts\run_market_agent.py ask "查一下 000015"

# 多基金对比
.venv\Scripts\python.exe scripts\run_market_agent.py ask "对比 110020 和 000015"

# 全市场筛选
.venv\Scripts\python.exe scripts\run_market_agent.py ask "近3年收益最高的股票基金前10"
.venv\Scripts\python.exe scripts\run_market_agent.py ask "最大回撤不超过20%的指数基金排名"
.venv\Scripts\python.exe scripts\run_market_agent.py ask "夏普大于1的债券基金前10"

# 类型轮动 / 市场状态 / 全市场决策
.venv\Scripts\python.exe scripts\run_market_agent.py ask "全市场类型轮动情况"
.venv\Scripts\python.exe scripts\run_market_agent.py ask "今天市场什么状态？"
.venv\Scripts\python.exe scripts\run_market_agent.py ask "现在全市场决策方案是什么？"

# 持仓偏离诊断
.venv\Scripts\python.exe scripts\run_market_agent.py holdings-check "{\"110020\":0.5,\"000015\":0.5}"
```

## 五、只读 API（需启动 FastAPI 服务时可用）

- `GET /api/market-agent/status`
- `GET /api/market-agent/fund/{code}`
- `GET /api/market-agent/compare?codes=110020,000015`
- `GET /api/market-agent/screen?fund_type=股票&period=return_3y&limit=20`
- `GET /api/market-agent/market`
- `GET /api/market-agent/decision`
- `POST /api/market-agent/ask` （JSON：`{"question": "...", "holdings": {...}}`）

全部端点只读，不写正式库/市场库，不提供交易接口。

## 六、看板页面（可选，不常驻）

如需看板，手动启动：

```powershell
.venv\Scripts\python.exe -m streamlit run dashboard\app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

页面 14「市场分析与决策 Agent（研究沙盒）」展示全市场快照、历史覆盖、中长期状态与类型轮动、8% 策略与全市场选基决策、Agent 问答/持仓诊断与简报下载。

## 七、数据口径与局限

- 全市场历史净值来自东方财富 `pingzhongdata`：`Data_netWorthTrend` 的单位净值与 `equityReturn`（含现金分红再投的日增长率），货币基金使用每万份收益/7 日年化；分红日总收益已体现在日增长率中。
- 每日增量以全市场最新快照追加净值（一次请求覆盖 2 万+基金）；不在快照中的场内 ETF/封闭基金需单独全量刷新。
- 全市场筛选/回测基于当前存续基金列表，存在幸存者偏差；历史份额类型/名称按当前信息归类。
- 8% 是研究目标而非保证；策略高度依赖 2016-2026 美股与黄金历史风格；当前全市场决策选基组合与固定 6 只代表基金参考回测不完全相同。
- 未接入支付宝/券商账户 API；持仓诊断通过手工 JSON/后续 CSV 导入。费率仅使用最新快照手续费与正式库已入库规则，未逐一模拟申购费折扣、赎回费、确认日、QDII 额度与滑点。
