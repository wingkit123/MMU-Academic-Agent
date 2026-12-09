param(
  [switch]$NotifyTest,
  [switch]$SkipCalendar
)

$ErrorActionPreference = 'Continue'
$repoRoot = Split-Path $PSScriptRoot -Parent
$agentScript = Join-Path $PSScriptRoot 'agent.ps1'
$runtimeDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
$logPath = Join-Path $runtimeDir 'scheduled-sync.log'
New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null

function Send-WindowsToast {
  param(
    [Parameter(Mandatory = $true)][string]$Title,
    [Parameter(Mandatory = $true)][string]$Body
  )
  try {
    $safeTitle = [System.Security.SecurityElement]::Escape($Title)
    $safeBody = [System.Security.SecurityElement]::Escape($Body)
    $toastScript = @"
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
`$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
`$xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text>$safeTitle</text><text>$safeBody</text></binding></visual></toast>')
`$toast = [Windows.UI.Notifications.ToastNotification]::new(`$xml)
`$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier(`$appId).Show(`$toast)
"@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($toastScript))
    Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', $encoded) -WindowStyle Hidden -Wait | Out-Null
  } catch {
    # Notification failure must never abort sync logging.
  }
}

function Write-SyncLog {
  param([hashtable]$Entry)
  $Entry['timestamp'] = (Get-Date).ToString('o')
  $line = ($Entry | ConvertTo-Json -Compress -Depth 6)
  Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function Invoke-AgentStep {
  param([string]$Action)
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  $raw = (& $psExe -NoProfile -ExecutionPolicy Bypass -File $agentScript $Action 2>&1 | Out-String).Trim()
  $code = $LASTEXITCODE
  $parsed = $null
  foreach ($line in ($raw -split "`r?`n")) {
    $t = $line.Trim()
    if ($t.StartsWith('{') -and $t.EndsWith('}')) {
      try { $parsed = $t | ConvertFrom-Json -ErrorAction Stop } catch {}
    }
  }
  return @{
    exit_code = $code
    parsed = $parsed
    raw = if ($raw.Length -gt 600) { $raw.Substring(0, 600) } else { $raw }
  }
}

if ($NotifyTest) {
  Send-WindowsToast -Title 'MMU Academic Agent' -Body 'Windows 后台定时同步通知测试成功（0 AGY 额度）。'
  Write-Output '{"status":"ok","notify_test":true}'
  exit 0
}

Set-Location -LiteralPath $repoRoot

# 1. Refresh encrypted DPAPI snapshot from dedicated browser (Chrome/Edge CDP or Ego)
$refresh = Invoke-AgentStep -Action 'refresh'
if ($refresh.exit_code -ne 0) {
  $errCode = if ($refresh.parsed -and $refresh.parsed.error) { [string]$refresh.parsed.error } else { 'refresh_failed' }
  Write-SyncLog @{ step = 'refresh'; status = 'error'; error = $errCode }
  if ($errCode -eq 'login_required') {
    Send-WindowsToast -Title 'MMU eBwise 登录已过期' -Body '请打开专用浏览器窗口（Chrome/Edge 独立配置或 Ego Space）重新完成 MMU SSO 登录，随后恢复自动同步。'
  } elseif ($errCode -eq 'user_control') {
    Send-WindowsToast -Title 'MMU 自动同步已暂停' -Body 'Ego Space 当前为你手动占用，用完归还后将自动恢复同步。'
  } elseif ($errCode -eq 'cdp_unavailable') {
    Send-WindowsToast -Title 'MMU 专用浏览器未启动' -Body '无法连接 Chrome/Edge CDP (127.0.0.1:9224)，请先运行 agent.ps1 start-browser。'
  } else {
    Send-WindowsToast -Title 'MMU 自动同步异常' -Body "快照刷新失败 ($errCode)，请检查专用浏览器与网络状态。"
  }
  exit 1
}

# 2. Deep-sync active course forums/announcements and assignments
$deep = Invoke-AgentStep -Action 'deep-sync'
if ($deep.exit_code -ne 0) {
  $errCode = if ($deep.parsed -and $deep.parsed.error) { [string]$deep.parsed.error } else { 'deep_sync_failed' }
  Write-SyncLog @{ step = 'deep-sync'; status = 'error'; error = $errCode }
  if ($errCode -eq 'login_required') {
    Send-WindowsToast -Title 'MMU eBwise 登录已过期' -Body '公告抓取时检测到会话过期，请在专用浏览器窗口重新登录。'
  } else {
    Send-WindowsToast -Title 'MMU 公告抓取异常' -Body "deep-sync 失败 ($errCode)，稍后将自动重试。"
  }
  exit 1
}

if ($SkipCalendar) {
  Write-SyncLog @{
    step = 'complete'
    status = 'ok'
    calendar_skipped = $true
    discussions_cached = if ($deep.parsed) { $deep.parsed.discussions_cached } else { $null }
  }
  exit 0
}

# 3. Idempotent sync of deadlines + parsed announcement notices to Google Calendar
$cal = Invoke-AgentStep -Action 'calendar-sync'
if ($cal.exit_code -ne 0) {
  $errCode = if ($cal.parsed -and $cal.parsed.error) { [string]$cal.parsed.error } else { '' }
  $errMsg = if ($cal.parsed -and $cal.parsed.message) { [string]$cal.parsed.message } else { $cal.raw }
  if ($errCode -eq 'gcalendar_unavailable' -or $errMsg -match 'gcalendar CLI was not found') {
    Write-SyncLog @{ step = 'calendar-sync'; status = 'skipped'; reason = 'gcalendar_unavailable' }
    exit 0
  }
  Write-SyncLog @{ step = 'calendar-sync'; status = 'error'; message = $errMsg }
  if ($errMsg -match 'no credentials found|auth login|unauthorized|invalid_grant') {
    Send-WindowsToast -Title 'Google Calendar 需独立授权' -Body '请在 PowerShell 运行一次 gcalendar auth login 以启用 0 额度后台同步。'
  } else {
    Send-WindowsToast -Title 'MMU 日历同步失败' -Body 'Google Calendar 同步出错，详见 scheduled-sync.log。'
  }
  exit 1
}

$created = if ($cal.parsed) { [int]$cal.parsed.created_count } else { 0 }
$updated = if ($cal.parsed) { [int]$cal.parsed.updated_count } else { 0 }
$skipped = if ($cal.parsed) { [int]$cal.parsed.skipped_count } else { 0 }

Write-SyncLog @{
  step = 'complete'
  status = 'ok'
  discussions_cached = if ($deep.parsed) { $deep.parsed.discussions_cached } else { $null }
  calendar_created = $created
  calendar_updated = $updated
  calendar_skipped = $skipped
}

# Only notify on new/updated calendar events (keep unchanged runs completely silent)
if ($created -gt 0 -or $updated -gt 0) {
  Send-WindowsToast -Title 'MMU 手机日历已更新' -Body "本次新增 $created 条、更新 $updated 条提醒，已同步至 Google Calendar。"
}
exit 0
