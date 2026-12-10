param(
  [switch]$NotifyTest,
  [switch]$SkipCalendar,
  [switch]$IncludeOutlook
)
# Background sync run by Task Scheduler (see install-schedule.ps1).
# Every step writes one JSON line to %LOCALAPPDATA%\MMU-Academic-Agent\runtime\scheduled-sync.log
# with the same run_id, so `install-schedule.ps1 -RunNow` can show exactly which step passed or failed.
# Log lines hold status codes and counts only, never course content, IDs or URLs.

$ErrorActionPreference = 'Continue'
$repoRoot = Split-Path $PSScriptRoot -Parent
$agentScript = Join-Path $PSScriptRoot 'agent.ps1'
$runtimeDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
$logPath = Join-Path $runtimeDir 'scheduled-sync.log'
$outlookStatePath = Join-Path $runtimeDir 'outlook-notify-state.json'
$runId = [guid]::NewGuid().ToString('N').Substring(0, 12)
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
  $Entry['run_id'] = $runId
  $Entry['timestamp'] = (Get-Date).ToString('o')
  $line = ($Entry | ConvertTo-Json -Compress -Depth 6)
  try {
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    # Keep the log bounded (last 2000 lines).
    $lines = @(Get-Content -LiteralPath $logPath -Encoding UTF8)
    if ($lines.Count -gt 2000) { Set-Content -LiteralPath $logPath -Value $lines[-2000..-1] -Encoding UTF8 }
  } catch {}
}

function Invoke-AgentStep {
  param([string[]]$Arguments)
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  $raw = (& $psExe -NoProfile -ExecutionPolicy Bypass -File $agentScript @Arguments 2>&1 | Out-String).Trim()
  $code = $LASTEXITCODE
  $parsed = $null
  foreach ($line in ($raw -split "`r?`n")) {
    $t = $line.Trim()
    if ($t.StartsWith('{') -and $t.EndsWith('}')) {
      try { $parsed = $t | ConvertFrom-Json -ErrorAction Stop } catch {}
    }
  }
  return @{ exit_code = $code; parsed = $parsed; raw = $raw }
}

function Get-ErrorCode($Result, [string]$Fallback) {
  if ($Result.parsed -and $Result.parsed.error) { return [string]$Result.parsed.error }
  return $Fallback
}

if ($NotifyTest) {
  Send-WindowsToast -Title 'MMU Academic Agent' -Body 'Windows 后台定时同步通知测试成功。'
  Write-Output '{"status":"ok","notify_test":true}'
  exit 0
}

Set-Location -LiteralPath $repoRoot
Write-SyncLog @{ step = 'start'; status = 'running'; include_outlook = [bool]$IncludeOutlook; skip_calendar = [bool]$SkipCalendar }

# 1. Refresh encrypted DPAPI snapshot from the dedicated browser (Chrome/Edge CDP or Ego)
$refresh = Invoke-AgentStep @('refresh')
if ($refresh.exit_code -ne 0) {
  $errCode = Get-ErrorCode $refresh 'refresh_failed'
  Write-SyncLog @{ step = 'refresh'; status = 'error'; error = $errCode }
  if ($errCode -eq 'login_required') {
    Send-WindowsToast -Title 'MMU eBwise 登录已过期' -Body '请在专用浏览器窗口重新登录 eBwise，之后自动同步会恢复。'
  } elseif ($errCode -eq 'user_control') {
    Send-WindowsToast -Title 'MMU 自动同步已暂停' -Body 'Ego Space 当前由你手动占用，用完归还后会自动恢复同步。'
  } elseif ($errCode -eq 'cdp_unavailable') {
    Send-WindowsToast -Title 'MMU 专用浏览器未启动' -Body '无法连接 Chrome/Edge (127.0.0.1:9224)，请先运行 mmu.cmd start-browser。'
  } elseif ($errCode -eq 'app_data_redirected') {
    Send-WindowsToast -Title 'MMU 同步无法写入本地数据' -Body '应用数据目录被重定向 (WinError 17)。请从普通 PowerShell 或计划任务运行同步。'
  } else {
    Send-WindowsToast -Title 'MMU 自动同步异常' -Body "快照刷新失败 ($errCode)，请运行 mmu.cmd doctor 查看原因。"
  }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'refresh' }
  exit 1
}
Write-SyncLog @{ step = 'refresh'; status = 'ok' }

# 2. Deep-sync active course announcements and assignments
$deep = Invoke-AgentStep @('deep-sync')
if ($deep.exit_code -ne 0) {
  $errCode = Get-ErrorCode $deep 'deep_sync_failed'
  Write-SyncLog @{ step = 'deep-sync'; status = 'error'; error = $errCode }
  if ($errCode -eq 'login_required') {
    Send-WindowsToast -Title 'MMU eBwise 登录已过期' -Body '抓取公告时会话已过期，请在专用浏览器窗口重新登录。'
  } else {
    Send-WindowsToast -Title 'MMU 公告抓取异常' -Body "deep-sync 失败 ($errCode)，下次计划运行会自动重试。"
  }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'deep-sync' }
  exit 1
}
Write-SyncLog @{ step = 'deep-sync'; status = 'ok'; discussions_cached = if ($deep.parsed) { $deep.parsed.discussions_cached } else { $null } }

# 3. Optional: Outlook Web unread academic mail -> desktop notification (counts only)
if ($IncludeOutlook) {
  $outlook = Invoke-AgentStep @('outlook-sync')
  if ($outlook.exit_code -ne 0) {
    Write-SyncLog @{ step = 'outlook-sync'; status = 'error'; error = (Get-ErrorCode $outlook 'outlook_sync_failed') }
  } else {
    $unread = if ($outlook.parsed) { [int]$outlook.parsed.unread_count } else { 0 }
    $academic = if ($outlook.parsed) { [int]$outlook.parsed.academic_count } else { 0 }
    Write-SyncLog @{ step = 'outlook-sync'; status = 'ok'; unread_count = $unread; academic_count = $academic }
    $previous = 0
    try { $previous = [int]((Get-Content -LiteralPath $outlookStatePath -Raw -Encoding UTF8 | ConvertFrom-Json).academic_count) } catch {}
    if ($academic -gt $previous) {
      Send-WindowsToast -Title 'MMU Outlook 有新的学术邮件' -Body "收件箱有 $academic 封学术相关邮件（未读 $unread 封），请打开 Outlook 查看。"
    }
    try { (@{ academic_count = $academic; unread_count = $unread } | ConvertTo-Json -Compress) | Set-Content -LiteralPath $outlookStatePath -Encoding UTF8 } catch {}
  }
}

if ($SkipCalendar) {
  Write-SyncLog @{ step = 'calendar-write'; status = 'skipped'; reason = 'skip_calendar' }
  Write-SyncLog @{ step = 'complete'; status = 'ok' }
  exit 0
}

# 4. Idempotent sync of deadlines + announcement/syllabus notices to Google Calendar
$cal = Invoke-AgentStep @('calendar-sync')
$calStatus = if ($cal.parsed -and $cal.parsed.status) { [string]$cal.parsed.status } else { '' }
if ($cal.exit_code -ne 0) {
  $errCode = Get-ErrorCode $cal 'calendar_sync_failed'
  $errMsg = if ($cal.parsed -and $cal.parsed.message) { [string]$cal.parsed.message } else { '' }
  if ($errCode -eq 'gcalendar_unavailable') {
    Write-SyncLog @{ step = 'calendar-write'; status = 'skipped'; reason = 'gcalendar_unavailable' }
    Write-SyncLog @{ step = 'complete'; status = 'ok' }
    exit 0
  }
  if ($calStatus -eq 'blocked') {
    $reason = [string]$cal.parsed.reason
    Write-SyncLog @{ step = 'calendar-write'; status = 'blocked'; reason = $reason; writes_performed = 0 }
    Send-WindowsToast -Title 'MMU 日历同步已暂停' -Body "本地数据不可靠 ($reason)，没有写入日历。请重新登录并运行 mmu.cmd refresh。"
    Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'calendar-write' }
    exit 1
  }
  if ($calStatus -eq 'partial_failure') {
    $stage = [string]$cal.parsed.failed_stage
    $loggedStage = if ($stage -eq 'state-save') { 'state-save' } else { 'calendar-write' }
    Write-SyncLog @{
      step = $loggedStage; status = 'error'; error = $errCode
      created_count = $cal.parsed.created_count; updated_count = $cal.parsed.updated_count
      events_may_exist_in_calendar = $cal.parsed.events_may_exist_in_calendar
    }
    Send-WindowsToast -Title 'MMU 日历同步未完成' -Body '部分事件可能已经写入日历。再运行一次 calendar-sync 是安全的，不会重复创建。'
    Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = $loggedStage }
    exit 1
  }
  Write-SyncLog @{ step = 'calendar-write'; status = 'error'; error = $errCode }
  if ($errMsg -match 'no credentials found|auth login|unauthorized|invalid_grant') {
    Send-WindowsToast -Title 'Google Calendar 需要授权' -Body '请在 PowerShell 运行一次 gcalendar auth login，之后后台同步才能写入日历。'
  } else {
    Send-WindowsToast -Title 'MMU 日历同步失败' -Body "Google Calendar 同步出错 ($errCode)，详见 scheduled-sync.log。"
  }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'calendar-write' }
  exit 1
}

$created = if ($cal.parsed) { [int]$cal.parsed.created_count } else { 0 }
$updated = if ($cal.parsed) { [int]$cal.parsed.updated_count } else { 0 }
$skipped = if ($cal.parsed) { [int]$cal.parsed.skipped_count } else { 0 }
Write-SyncLog @{ step = 'calendar-write'; status = 'ok'; created_count = $created; updated_count = $updated; skipped_count = $skipped }
Write-SyncLog @{ step = 'state-save'; status = 'ok' }
Write-SyncLog @{ step = 'complete'; status = 'ok' }

# Only notify on new/updated calendar events (unchanged runs stay silent)
if ($created -gt 0 -or $updated -gt 0) {
  Send-WindowsToast -Title 'MMU 日历已更新' -Body "本次新增 $created 条、更新 $updated 条提醒，已同步到 Google Calendar。"
}
exit 0
