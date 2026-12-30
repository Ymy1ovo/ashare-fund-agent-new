# W26 全市场基金历史与决策系统：Windows 每日定时任务注册脚本（可选，不自动执行）
# 用法：在项目根目录以管理员/当前用户运行 PowerShell：
#   powershell -ExecutionPolicy Bypass -File scripts\register_market_agent_task.ps1
# 说明：仅注册每日增量任务（不启动常驻服务）；如已有 9:00 正式流水线，会在 09:15 运行市场 Agent 增量。
param(
    [string]$TaskName = "JjAgentMarketAgentDaily",
    [string]$RunTime = "09:15",
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot)
)

$python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$script = Join-Path $ProjectRoot "scripts\run_market_agent.py"
if (-not (Test-Path $python)) { throw "Python 解释器不存在: $python" }
if (-not (Test-Path $script)) { throw "脚本不存在: $script" }

$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`" daily --market-db `"$ProjectRoot\data\market_agent.db`" --formal-db `"$ProjectRoot\data\fund_agent.db`" --output-dir `"$ProjectRoot\reports\market_agent`"" -WorkingDirectory $ProjectRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $RunTime
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopOnIdleEnd -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "A股基金量化 Agent：全市场快照 + 历史增量 + 指标 + 简报/决策（研究沙盒）" -Force | Out-Null
Write-Host "已注册每日任务 $TaskName（每日 $RunTime 运行 scripts\run_market_agent.py daily）"
