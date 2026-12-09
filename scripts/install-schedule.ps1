param(
  [string]$TaskName = 'MMU-eBwise-Academic-Sync',
  [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

if ($Uninstall) {
  if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output (@{ status = 'uninstalled'; task_name = $TaskName } | ConvertTo-Json -Compress)
  } else {
    Write-Output (@{ status = 'not_found'; task_name = $TaskName } | ConvertTo-Json -Compress)
  }
  exit 0
}

$psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
if (-not $psCmd) {
  $psCmd = Get-Command powershell.exe -ErrorAction Stop
}
$pwshPath = $psCmd.Source
$syncScript = Join-Path $PSScriptRoot 'scheduled-sync.ps1'
if (-not (Test-Path -LiteralPath $syncScript -PathType Leaf)) {
  throw "Missing script: $syncScript"
}

$action = New-ScheduledTaskAction `
  -Execute $pwshPath `
  -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$syncScript`"" `
  -WorkingDirectory (Split-Path $PSScriptRoot -Parent)

# Weekly on Sunday, Wednesday, Friday at 21:00 local time (MYT)
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday, Wednesday, Friday -At 21:00

$settings = New-ScheduledTaskSettingsSet `
  -StartWhenAvailable `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
  -MultipleInstances IgnoreNew

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Principal $principal `
  -Description 'Zero-LLM-quota MMU eBwise snapshot + announcement deep-sync + Google Calendar sync (Wed/Fri/Sun 21:00 MYT, auto catch-up if PC was off).' `
  -Force | Out-Null

$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Output (@{
  status = 'registered'
  task_name = $TaskName
  schedule = 'Wed/Fri/Sun 21:00 MYT (StartWhenAvailable)'
  next_run_time = if ($info.NextRunTime) { $info.NextRunTime.ToString('o') } else { $null }
  shell = $pwshPath
  pwsh = $pwshPath
  script = $syncScript
} | ConvertTo-Json -Compress)
