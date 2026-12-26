# Register JjAgentDailyPipeline: run daily 09:00 with --previous-day (previous day's close; python.exe exit code tracked).
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root 'scripts\daily_formal_pipeline.py'))) { $root = 'D:\ymy\jj-agent' }
$py = Join-Path $root '.venv\Scripts\python.exe'
$script = Join-Path $root 'scripts\daily_formal_pipeline.py'
$tr = '"' + $py + '" "' + $script + '" --previous-day'
schtasks /Create /TN 'JjAgentDailyPipeline' /TR $tr /SC DAILY /ST 09:00 /F /RL LIMITED
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
Set-ScheduledTask -TaskName 'JjAgentDailyPipeline' -Settings $settings | Out-Null
Write-Output 'REGISTERED_JjAgentDailyPipeline'