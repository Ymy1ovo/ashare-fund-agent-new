# Register JjAgentDailyPipeline: run daily 09:00 with --previous-day (previous day's close; python.exe exit code tracked).
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root 'scripts\daily_formal_pipeline.py'))) { $root = 'D:\ymy\jj-agent' }
$py = Join-Path $root '.venv\Scripts\python.exe'
$script = Join-Path $root 'scripts\daily_formal_pipeline.py'
$tr = '"' + $py + '" "' + $script + '" --previous-day'
schtasks /Create /TN 'JjAgentDailyPipeline' /TR $tr /SC DAILY /ST 09:00 /F /RL LIMITED
# Avoid a "missed run" record if the script is run after 09:00: start trigger at the next 09:00.
$now = Get-Date
$next9 = if ($now.TimeOfDay -lt [TimeSpan]::FromHours(9)) { $now.Date.AddHours(9) } else { $now.Date.AddDays(1).AddHours(9) }
$trigger = New-ScheduledTaskTrigger -Daily -At 09:00
$trigger.StartBoundary = $next9.ToString('yyyy-MM-ddTHH:mm:ss')
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
Set-ScheduledTask -TaskName 'JjAgentDailyPipeline' -Settings $settings -Trigger $trigger | Out-Null
Write-Output 'REGISTERED_JjAgentDailyPipeline'
