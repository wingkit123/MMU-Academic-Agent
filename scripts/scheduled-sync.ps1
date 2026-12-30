param(
  [switch]$NotifyTest,
  [switch]$SkipCalendar,
  [switch]$IncludeOutlook,
  [switch]$IncludeTeams,
  [switch]$FastCheck
)
# Background sync run by Task Scheduler (see install-schedule.ps1).
# Every step writes one JSON line to %LOCALAPPDATA%\MMU-Academic-Agent\runtime\scheduled-sync.log
# with the same run_id, so `install-schedule.ps1 -RunNow` can show exactly which step passed or failed.
# Log lines hold status codes and counts only, never course content, IDs or URLs.

$ErrorActionPreference = 'Continue'
$env:MMU_OUTPUT = 'json'
$repoRoot = Split-Path $PSScriptRoot -Parent
$agentScript = Join-Path $PSScriptRoot 'agent.ps1'
$script:cdpUrl = if ($env:MMU_CDP_URL) { [string]$env:MMU_CDP_URL } else { 'http://127.0.0.1:9224' }
$runtimeDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
$logPath = Join-Path $runtimeDir 'scheduled-sync.log'
. (Join-Path $PSScriptRoot 'sync-log-view.ps1')
$runId = [guid]::NewGuid().ToString('N').Substring(0, 12)
New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null

# Notification language matches calendar_sync.calendar_language(): saved choice
# (.\mmu.cmd set-language -Language en|zh), else zh for existing calendar users, else the Windows display language.
$notifyLang = $null
try {
  $calendarConfig = Get-Content -LiteralPath (Join-Path $runtimeDir 'academic-calendar.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
  if ($calendarConfig.language -in 'zh','en') { $notifyLang = [string]$calendarConfig.language }
} catch {}
if (-not $notifyLang) {
  $notifyLang = if (Test-Path -LiteralPath (Join-Path $runtimeDir 'calendar-sync-state.json') -PathType Leaf) { 'zh' }
    elseif ((Get-UICulture).TwoLetterISOLanguageName -eq 'zh') { 'zh' } else { 'en' }
}
function L([string]$Zh, [string]$En) { if ($notifyLang -eq 'en') { $En } else { $Zh } }

# Read-only protocol helpers (Test-MmuToastProtocolCurrent). Dot-sourcing only defines functions.
$toastHandlerPath = if ($PSScriptRoot) { Join-Path $PSScriptRoot 'toast-action.ps1' } else { $null }
$toastProtocolScript = if ($PSScriptRoot) { Join-Path $PSScriptRoot 'toast-protocol.ps1' } else { $null }
if ($toastProtocolScript -and (Test-Path -LiteralPath $toastProtocolScript -PathType Leaf)) { try { . $toastProtocolScript } catch {} }

function Build-ToastXml {
  param([string]$Title, [string]$Body, [string]$Action = 'open-log', [bool]$Registered = $false)
  $labels = @{
    'open-ebwise' = L '打开专用浏览器登录 eBwise' 'Open eBwise Login'
    'start-browser' = L '启动专用浏览器' 'Start Dedicated Browser'
    'open-outlook' = L '打开 Outlook' 'Open Outlook'
    'open-teams' = L '打开 Teams' 'Open Teams'
    'open-clic' = L '打开 CLIC' 'Open CLIC'
    'open-log' = L '查看日志' 'View Log'
  }
  if (-not $Registered -or -not $labels.ContainsKey($Action)) { $Action = 'open-log' }
  $launch = if ($Registered) { "mmu-agent://action/$Action" } else {
    $viewPath = Join-Path (Split-Path -Parent $logPath) 'scheduled-sync-readable.txt'
    Write-MmuReadableSyncLog -LogPath $logPath -OutputPath $viewPath -Language $notifyLang | Out-Null
    ([uri]$viewPath).AbsoluteUri
  }
  $safeLaunch = [Security.SecurityElement]::Escape($launch)
  $safeTitle = [Security.SecurityElement]::Escape($Title)
  $safeBody = [Security.SecurityElement]::Escape($Body)
  $buttons = '<action activationType="protocol" content="{0}" arguments="{1}"/>' -f $labels[$Action],$safeLaunch
  if ($Action -ne 'open-log') {
    $buttons += '<action activationType="protocol" content="{0}" arguments="mmu-agent://action/open-log"/>' -f $labels['open-log']
  }
  return '<toast activationType="protocol" launch="{0}"><visual><binding template="ToastGeneric"><text>{1}</text><text>{2}</text></binding></visual><actions>{3}</actions></toast>' -f $safeLaunch,$safeTitle,$safeBody,$buttons
}

$toastGroup = 'mmu-academic-agent'

function Get-ToastTag {
  param([string]$Key)
  if (-not $Key) { return '' }
  $safe = ($Key -replace '[^A-Za-z0-9_.-]', '_')
  if ($safe.Length -gt 64) { $safe = $safe.Substring(0, 64) }
  return $safe
}

function Show-WindowsToastXml {
  # The only part that talks to Windows. Throws (or reports a non-zero child exit) when the toast is not shown.
  param([string]$ToastXml, [string]$Tag = '', [string]$Group = '', [int]$ExpireMinutes = 0)
  $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
  if ($PSVersionTable.PSEdition -eq 'Desktop') {
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
    if ($Tag) {
      try { [Windows.UI.Notifications.ToastNotificationManager]::History.Remove($Tag, $Group, $appId) } catch {}
    }
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml($ToastXml)
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    if ($Tag) {
      $toast.Tag = $Tag
      $toast.Group = $Group
    }
    if ($ExpireMinutes -gt 0) {
      $toast.ExpirationTime = [DateTimeOffset]::Now.AddMinutes($ExpireMinutes)
    }
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
    return
  }
  $safeTag = $Tag.Replace("'", "''")
  $safeGroup = $Group.Replace("'", "''")
  $safeXml = $ToastXml.Replace("'", "''")
  $toastScript = @"
`$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
`$appId = '$appId'
`$tag = '$safeTag'
`$group = '$safeGroup'
if (`$tag) {
  try { [Windows.UI.Notifications.ToastNotificationManager]::History.Remove(`$tag, `$group, `$appId) } catch {}
  }
`$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
`$xml.LoadXml('$safeXml')
`$toast = [Windows.UI.Notifications.ToastNotification]::new(`$xml)
if (`$tag) {
  `$toast.Tag = `$tag
  `$toast.Group = `$group
  }
if ($ExpireMinutes -gt 0) {
  `$toast.ExpirationTime = [DateTimeOffset]::Now.AddMinutes($ExpireMinutes)
  }
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier(`$appId).Show(`$toast)
"@
  $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($toastScript))
  $toastProc = Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', $encoded) -WindowStyle Hidden -Wait -PassThru
  if (-not $toastProc -or $toastProc.ExitCode -ne 0) { throw [InvalidOperationException]::new('toast_process_failed') }
}

function Remove-WindowsToast {
  param([string]$Key, [string]$Group = $toastGroup)
  $tag = Get-ToastTag -Key $Key
  if (-not $tag) { return }
  $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
  try {
    if ($PSVersionTable.PSEdition -eq 'Desktop') {
      [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
      [Windows.UI.Notifications.ToastNotificationManager]::History.Remove($tag, $Group, $appId)
      return
    }
    $safeTag = $tag.Replace("'", "''")
    $safeGroup = $Group.Replace("'", "''")
    $rmScript = @"
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.UI.Notifications.ToastNotificationManager]::History.Remove('$safeTag', '$safeGroup', '$appId')
"@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($rmScript))
    Start-Process -FilePath 'powershell.exe' -ArgumentList @('-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', $encoded) -WindowStyle Hidden -Wait | Out-Null
  } catch {}
}

function Test-ToastProtocolRegistered {
  # Read-only: the mmu-agent:// buttons work only when this checkout's toast-action.ps1 owns the protocol AND the
  # registered command really runs it (shared check in toast-protocol.ps1). Without that helper: not registered.
  if (-not (Get-Command Test-MmuToastProtocolCurrent -CommandType Function -ErrorAction SilentlyContinue)) { return $false }
  return [bool](Test-MmuToastProtocolCurrent -Handler $toastHandlerPath)
}

function Resolve-ToastAction {
  # Same rule Build-ToastXml applies: without a matching protocol handler every button falls back to the log.
  param([string]$Action, [bool]$Registered)
  if ($Registered -and $Action -in @('open-ebwise', 'start-browser', 'open-outlook', 'open-teams', 'open-clic', 'open-log')) { return $Action }
  return 'open-log'
}

function Get-ToastManualHint {
  # Concrete commands for when the action button is not available (protocol not registered for this checkout).
  param([string]$Action)
  switch ($Action) {
    'open-ebwise' { return @{ cmd = '.\mmu.cmd start-browser'; text = (L '手动恢复：在 PowerShell 运行 .\mmu.cmd start-browser，然后在专用窗口登录 eBwise。' 'Manual fix: in PowerShell run .\mmu.cmd start-browser, then sign in to eBwise in that window.') } }
    'start-browser' { return @{ cmd = '.\mmu.cmd start-browser'; text = (L '手动恢复：在 PowerShell 运行 .\mmu.cmd start-browser' 'Manual fix: in PowerShell run .\mmu.cmd start-browser') } }
    'open-clic' { return @{ cmd = '.\mmu.cmd start-browser -IncludeClic'; text = (L '手动恢复：在 PowerShell 运行 .\mmu.cmd start-browser -IncludeClic，然后在专用窗口登录 CLiC。' 'Manual fix: in PowerShell run .\mmu.cmd start-browser -IncludeClic, then sign in to CLiC in that window.') } }
    'open-outlook' { return @{ cmd = '.\mmu.cmd start-browser -IncludeOutlook'; text = (L '手动恢复：在 PowerShell 运行 .\mmu.cmd start-browser -IncludeOutlook，然后在专用窗口登录 Outlook。' 'Manual fix: in PowerShell run .\mmu.cmd start-browser -IncludeOutlook, then sign in to Outlook in that window.') } }
    'open-teams' { return @{ cmd = '.\mmu.cmd start-browser -IncludeTeams'; text = (L '手动恢复：在 PowerShell 运行 .\mmu.cmd start-browser -IncludeTeams，然后在专用窗口登录 Teams。' 'Manual fix: in PowerShell run .\mmu.cmd start-browser -IncludeTeams, then sign in to Teams in that window.') } }
  }
  return $null
}

function Send-WindowsToast {
  param([string]$Title, [string]$Body, [string]$Action = 'open-log', [string]$Key = '', [int]$ExpireMinutes = 0)
  # Sets $script:lastToastOk and logs one 'notify' line (action/key/error type only). 'submitted' means
  # Windows accepted the toast; it does not prove the user saw it.
  $script:lastToastOk = $false
  $toastFailure = $null
  $registered = $false
  try { $registered = Test-ToastProtocolRegistered } catch { $registered = $false }
  $effectiveAction = Resolve-ToastAction -Action $Action -Registered $registered
  $toastBody = $Body
  if ($effectiveAction -ne $Action) {
    $hint = Get-ToastManualHint -Action $Action
    if ($hint -and -not $Body.Contains($hint.cmd)) { $toastBody = "$Body $($hint.text)" }
  }
  $toastTag = Get-ToastTag -Key $Key
  try {
    $toastXml = Build-ToastXml -Title $Title -Body $toastBody -Action $effectiveAction -Registered $registered
    if ($toastTag) {
      Show-WindowsToastXml -ToastXml $toastXml -Tag $toastTag -Group $toastGroup -ExpireMinutes $ExpireMinutes
    } else {
      Show-WindowsToastXml -ToastXml $toastXml
    }
  } catch {
    # Notification failure must never abort sync logging.
    $toastFailure = if ($_.Exception.Message -eq 'toast_process_failed') { 'toast_process_failed' } else { $_.Exception.GetType().Name }
  }
  $script:lastToastOk = -not $toastFailure
  $notifyEntry = @{ step = 'notify'; status = if ($toastFailure) { 'failed' } else { 'submitted' }; action = $effectiveAction; protocol_registered = [bool]$registered }
  if ($effectiveAction -ne $Action) { $notifyEntry['requested_action'] = $Action; $notifyEntry['fallback'] = $true }
  if ($Key) { $notifyEntry['key'] = $Key }
  if ($toastFailure) { $notifyEntry['error'] = $toastFailure }
  try { Write-SyncLog $notifyEntry } catch {}
}

# Default 14 min (~0.233h) aligns with the 15-min FastCheck schedule so minor execution drift
# never skips a run and doubles the interval to 30 min. Each re-send replaces the old toast by Tag/Group.
$toastCooldownHours = 14.0 / 60.0
$toastExpireMinutes = 15
if ($env:MMU_TOAST_COOLDOWN_HOURS) {
  $parsedCooldown = 0.0
  if ([double]::TryParse($env:MMU_TOAST_COOLDOWN_HOURS, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$parsedCooldown) -and $parsedCooldown -ge 0) {
    $toastCooldownHours = $parsedCooldown
  }
}
# CLiC sessions expire quickly and are only needed for occasional timetable/exam checks,
# so throttle CLiC reminders to once every 7 days separately from eBwise, Outlook, and Teams.
$clicToastCooldownHours = 168.0
if ($env:MMU_CLIC_TOAST_COOLDOWN_HOURS) {
  $parsedClicCooldown = 0.0
  if ([double]::TryParse($env:MMU_CLIC_TOAST_COOLDOWN_HOURS, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$parsedClicCooldown) -and $parsedClicCooldown -ge 0) {
    $clicToastCooldownHours = $parsedClicCooldown
  }
}

function Get-ToastCooldownPath {
  param([string]$Key)
  $safeKey = ($Key -replace '[^A-Za-z0-9_.-]', '_')
  return (Join-Path $runtimeDir "toast-cooldown-$safeKey.txt")
}

function Test-ToastCooldown {
  param([string]$Key, [double]$Hours = $toastCooldownHours)
  if ($Hours -le 0) { return $false }
  $path = Get-ToastCooldownPath -Key $Key
  if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $false }
  try {
    $raw = (Get-Content -LiteralPath $path -Raw -Encoding UTF8).Trim()
    $last = [DateTimeOffset]::Parse($raw, [Globalization.CultureInfo]::InvariantCulture)
    return (([DateTimeOffset]::Now - $last).TotalHours -lt $Hours)
  } catch {
    return $false
  }
}

function Set-ToastCooldown {
  param([string]$Key)
  try {
    $path = Get-ToastCooldownPath -Key $Key
    Set-Content -LiteralPath $path -Value ([DateTimeOffset]::Now.ToString('o')) -Encoding UTF8 -NoNewline
  } catch {}
}

function Clear-ToastCooldown {
  param([string]$Key)
  try {
    $path = Get-ToastCooldownPath -Key $Key
    if (Test-Path -LiteralPath $path -PathType Leaf) {
      Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    }
  } catch {}
  try { Remove-WindowsToast -Key $Key } catch {}
}

function Send-CooldownToast {
  param([string]$Key, [string]$Title, [string]$Body, [string]$Action = 'open-log', [double]$Hours = $toastCooldownHours, [int]$ExpireMinutes = $toastExpireMinutes)
  if (Test-ToastCooldown -Key $Key -Hours $Hours) {
    Write-SyncLog @{ step = 'notify'; status = 'suppressed'; reason = 'cooldown'; key = $Key; action = $Action }
    return $false
  }
  Send-WindowsToast -Title $Title -Body $Body -Action $Action -Key $Key -ExpireMinutes $ExpireMinutes
  # Start the cooldown only after Windows accepted the toast, so a failed attempt is retried next run.
  if (-not $script:lastToastOk) { return $false }
  Set-ToastCooldown -Key $Key
  return $true
}

# Only confirmed codes reach here: login_required means eBwise rejected the session, cdp_unavailable
# means the dedicated browser endpoint did not answer. A stale snapshot age alone never triggers either.
function Send-EbwiseRecoveryToast {
  param([string]$ErrCode, [string]$Recovery = '')
  if ($ErrCode -eq 'login_required' -and $Recovery) {
    $title = L 'MMU eBwise 登录需要检查' 'MMU eBwise sign-in needs attention'
    $body = L '自动登录没有完成。请检查专用 Chrome/Edge 窗口中的 eBwise 登录页；完成登录后后台同步会自动恢复。' 'Automatic sign-in did not finish. Check the eBwise sign-in page in the dedicated Chrome/Edge window; background sync resumes after sign-in.'
    if ($Recovery -eq 'user_action') {
      $title = L 'MMU eBwise 需要完成 Microsoft 登录' 'MMU eBwise: finish Microsoft sign-in'
      $body = L 'eBwise 自动登录需要你操作：请在专用 Chrome/Edge 窗口中完成 Microsoft 登录（登录页已在该窗口打开），之后后台同步会自动恢复。' 'Automatic eBwise sign-in needs you: finish the Microsoft sign-in in the dedicated Chrome/Edge window, where the sign-in page is open. Background sync then resumes.'
    } elseif ($Recovery -eq 'account_mismatch') {
      $title = L 'MMU eBwise 账号不匹配' 'MMU eBwise account mismatch'
      $body = L '专用浏览器当前登录的账号与已绑定账号不同。自动同步已停止；请先确认并切换到正确的 MMU 账号。' 'The account in the dedicated browser differs from the locally bound account. Automatic sync stopped; confirm and switch to the correct MMU account first.'
    } elseif ($Recovery -eq 'ambiguous_tabs') {
      $body = L '专用浏览器里有无法确认归属的 Microsoft 登录页，自动登录没有操作任何页面。请检查该窗口，再运行同步。' 'The dedicated browser has an unidentified Microsoft sign-in page. No page was changed; check that window, then retry sync.'
    } elseif ($Recovery -eq 'account_not_pinned') {
      $body = L '本机还没有确认绑定的 eBwise 账号。请先运行 .\mmu.cmd setup。' 'No eBwise account is bound on this computer yet. Run .\mmu.cmd setup first.'
    } elseif ($Recovery -eq 'verification_inconclusive') {
      $title = L 'MMU eBwise 登录状态无法确认' 'MMU eBwise sign-in could not be verified'
      $body = L '当前页面无法确认是否登录了已绑定的 MMU 账号，因此没有重试同步。请检查专用 Chrome/Edge 窗口；确认登录后后台会继续检查。' 'The current page could not be verified against the bound MMU account, so sync was not retried. Check the dedicated Chrome/Edge window; after sign-in, background checks continue.'
    }
    Send-CooldownToast -Key 'ebwise-login_required' -Action 'open-ebwise' -Title $title -Body $body | Out-Null
    return $true
  }
  if ($ErrCode -eq 'login_required') {
    Send-CooldownToast -Key 'ebwise-login_required' -Action 'open-ebwise' -Title (L 'MMU eBwise 登录已过期' 'MMU eBwise sign-in expired') -Body (L '请在专用浏览器窗口重新登录 eBwise，之后自动同步会恢复。' 'Sign in to eBwise again in the dedicated browser window; background sync then resumes.') | Out-Null
    return $true
  }
  if ($ErrCode -eq 'cdp_unavailable') {
    Send-CooldownToast -Key 'ebwise-cdp_unavailable' -Action 'start-browser' -Title (L 'MMU 专用浏览器连接不可用' 'MMU dedicated browser connection unavailable') -Body (L '无法连接专用 Chrome/Edge 浏览器的调试端口 (127.0.0.1:9224)，浏览器可能已关闭或端口无响应。请在 PowerShell 运行：.\mmu.cmd start-browser' 'The connection to the dedicated Chrome/Edge browser (127.0.0.1:9224) is unavailable; it may be closed or its debugging port is not answering. In PowerShell run: .\mmu.cmd start-browser') | Out-Null
    return $true
  }
  return $false
}

# ---- one automatic eBwise Microsoft 365 sign-in attempt -------------------------------------------
# Runs only after eBwise itself confirmed login_required. At most one browser attempt per run, and none
# while an earlier attempt is waiting for the user (pending marker), so the scheduler never loops or
# stacks sign-in tabs. Logs carry the state word only.
$ebwiseSsoPendingPath = Join-Path $runtimeDir 'ebwise-sso-pending.txt'
$script:ebwiseSsoAttempted = $false
$ebwiseSsoStates = @('signed_in', 'user_action_required', 'user_action_pending', 'ambiguous_tabs', 'account_mismatch', 'verification_inconclusive', 'sso_failed', 'cdp_unavailable', 'browser_dependency_missing', 'account_not_pinned')

function Test-DedicatedBrowserListener {
  # Read-only guard: every listener must be loopback and owned by the one browser process launched with
  # this exact profile, port and address. The Python helper repeats this check after taking browser_lock.
  try {
    $endpoint = [Uri]$script:cdpUrl
    if (-not $endpoint.IsAbsoluteUri -or $endpoint.Scheme -cne 'http' -or $endpoint.Host -cne '127.0.0.1' -or
        $endpoint.Port -lt 1024 -or $endpoint.UserInfo -or $endpoint.Query -or $endpoint.Fragment -or $endpoint.AbsolutePath -notin @('/', '')) { return $false }
    $port = $endpoint.Port
    $profileDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\browser-profile'
    $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop)
    if (-not $listeners.Count -or @($listeners | Where-Object { $_.LocalAddress -cne '127.0.0.1' }).Count) { return $false }
    $owners = @($listeners | ForEach-Object { [int]$_.OwningProcess } | Select-Object -Unique)
    if ($owners.Count -ne 1 -or $owners[0] -le 0) { return $false }
    $proc = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $owners[0]) -ErrorAction Stop
    if (-not $proc -or [string]$proc.Name -notin @('chrome.exe', 'msedge.exe')) { return $false }
    $cmd = [string]$proc.CommandLine
    $profilePattern = '(?<!\S)--user-data-dir="' + [regex]::Escape($profileDir) + '"(?=\s|$)'
    $portPattern = '(?<!\S)--remote-debugging-port=' + $port + '(?=\s|$)'
    $addressPattern = '(?<!\S)--remote-debugging-address=127\.0\.0\.1(?=\s|$)'
    return ([regex]::Matches($cmd, $profilePattern).Count -eq 1 -and
      [regex]::Matches($cmd, $portPattern).Count -eq 1 -and
      [regex]::Matches($cmd, $addressPattern).Count -eq 1)
  } catch {
    return $false
  }
}

function Invoke-EbwiseSsoStep {
  # mmu_agent.ebwise_sso clicks eBwise's own Microsoft 365 link in the single dedicated eBwise tab. It never
  # types into or reads Microsoft pages and prints one state word (no URLs, cookies or tokens).
  $py = Get-MmuPython
  if (-not $py) { return 'browser_dependency_missing' }
  try {
    $raw = (& $py -I -m mmu_agent.ebwise_sso --cdp-url $script:cdpUrl 2>$null | Out-String).Trim()
    $result = Parse-StepOutput -Raw $raw -ExitCode $LASTEXITCODE
    if ($result.exit_code -eq 0 -and $result.parsed -and [string]$result.parsed.sso_state -in $ebwiseSsoStates) {
      return [string]$result.parsed.sso_state
    }
  } catch {}
  return 'sso_failed'
}

function Test-EbwiseSsoPending {
  # A user-action marker persists until a successful eBwise check clears it; time alone must never
  # launch another Microsoft prompt while the existing tab may still be waiting for MFA/consent.
  return (Test-Path -LiteralPath $ebwiseSsoPendingPath -PathType Leaf)
}

function Clear-EbwiseLoginState {
  # Called only after eBwise was verified (fast-check result, refresh or deep-sync success).
  Clear-ToastCooldown -Key 'ebwise-login_required'
  try { Remove-Item -LiteralPath $ebwiseSsoPendingPath -Force -ErrorAction SilentlyContinue } catch {}
}

function Invoke-EbwiseSsoRecovery {
  # Returns the state word. Only 'signed_in' allows the caller to retry its failed step, once.
  param([string]$FailedStep)
  if ($script:ebwiseSsoAttempted) {
    Write-SyncLog @{ step = 'ebwise-sso'; status = 'skipped'; reason = 'already_attempted'; failed_step = $FailedStep }
    return 'already_attempted'
  }
  $script:ebwiseSsoAttempted = $true
  $reason = $null
  if ($env:MMU_BROWSER_BACKEND -eq 'ego') {
    $state = 'not_attempted'; $reason = 'backend_not_cdp'
  } elseif (Test-EbwiseSsoPending) {
    $state = 'user_action_pending'; $reason = 'pending_user_action'
  } elseif (-not (Test-DedicatedBrowserListener)) {
    $state = 'not_attempted'; $reason = 'dedicated_profile_unverified'
  } else {
    $state = Invoke-EbwiseSsoStep
    if ($state -notin $ebwiseSsoStates) { $state = 'sso_failed' }
  }
  if ($state -in @('user_action_required', 'user_action_pending') -and $reason -ne 'pending_user_action') {
    try { Set-Content -LiteralPath $ebwiseSsoPendingPath -Value ([DateTimeOffset]::Now.ToString('o')) -Encoding UTF8 -NoNewline } catch {}
  }
  $entry = @{ step = 'ebwise-sso'; status = $state; failed_step = $FailedStep }
  if ($reason) { $entry['reason'] = $reason }
  Write-SyncLog $entry
  return $state
}

function Get-EbwiseSsoToastMode([string]$State) {
  if ($State -in @('user_action_required', 'user_action_pending')) { return 'user_action' }
  if ($State -in @('account_mismatch', 'verification_inconclusive', 'ambiguous_tabs', 'account_not_pinned')) { return $State }
  return ''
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

function Get-MmuPython {
  $py = Join-Path $repoRoot 'portable\python.exe'
  if (Test-Path -LiteralPath $py -PathType Leaf) { return $py }
  $py = Join-Path $repoRoot '.venv\Scripts\python.exe'
  if (Test-Path -LiteralPath $py -PathType Leaf) { return $py }
  return $null
}

function Parse-StepOutput([string]$Raw, [int]$ExitCode) {
  $parsed = $null
  foreach ($line in ($Raw -split "`r?`n")) {
    $t = $line.Trim()
    if ($t.StartsWith('{') -and $t.EndsWith('}')) {
      try { $parsed = $t | ConvertFrom-Json -ErrorAction Stop } catch {}
    }
  }
  return @{ exit_code = $ExitCode; parsed = $parsed; raw = $Raw }
}

function Invoke-AgentStep {
  param([string[]]$Arguments)
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  $raw = (& $psExe -NoProfile -ExecutionPolicy Bypass -File $agentScript @Arguments 2>&1 | Out-String).Trim()
  return (Parse-StepOutput -Raw $raw -ExitCode $LASTEXITCODE)
}

function Invoke-FastCheckStep {
  param([string]$FastReceipt = '')
  $py = Get-MmuPython
  if ($py -and $env:MMU_FORCE_AGENT_PS1 -ne '1') {
    $fcArgs = @('-I', '-m', 'mmu_agent.fast_check', '--cdp-url', $script:cdpUrl)
    if ($FastReceipt) { $fcArgs += @('--ack', $FastReceipt) }
    $raw = (& $py @fcArgs 2>&1 | Out-String).Trim()
    return (Parse-StepOutput -Raw $raw -ExitCode $LASTEXITCODE)
  }
  $agentArgs = @('fast-check')
  if ($FastReceipt) { $agentArgs += @('-FastReceipt', $FastReceipt) }
  return (Invoke-AgentStep $agentArgs)
}

function Get-ErrorCode($Result, [string]$Fallback) {
  if ($Result.parsed -and $Result.parsed.error) { return [string]$Result.parsed.error }
  return $Fallback
}

function Test-AgentStepSuccess($Result) {
  return ($Result.exit_code -eq 0 -and $Result.parsed -and [string]$Result.parsed.status -ceq 'ok')
}

function Get-FastCheckResultKind($Parsed) {
  # Accept only the result shapes mmu_agent.fast_check emits on exit 0. Anything else returns $null.
  if (-not $Parsed -or $Parsed -isnot [psobject]) { return $null }
  $names = @($Parsed.PSObject.Properties.Name)
  if ($names -contains 'error' -or $names -notcontains 'status' -or $names -notcontains 'changed') { return $null }
  $status = $Parsed.status
  $changed = $Parsed.changed
  if ($status -isnot [string] -or $changed -isnot [bool]) { return $null }
  switch -CaseSensitive ($status) {
    'baseline' { if (-not $changed) { return 'baseline' } }
    'unchanged' { if (-not $changed) { return 'unchanged' } }
    'changed' { if ($changed) { return 'changed' } }
    'skipped' { if (-not $changed -and $Parsed.reason -is [string] -and $Parsed.reason -cin @('browser_not_running', 'snapshot_paused')) { return 'skipped' } }
  }
  return $null
}

function Get-AcademicChangeNotice($Parsed) {
  # Toast text for a verified fast-check change. Titles were sanitized and bounded by fast_check.py and
  # are XML-escaped by Build-ToastXml; they never go into scheduled-sync.log. Without usable titles the
  # notice gives a truthful count and points to weekly-digest.
  if (-not $Parsed -or $Parsed -isnot [psobject]) { return $null }
  $discussions = 0; $deadlines = 0
  try { $discussions = [int]$Parsed.new_discussions; $deadlines = [int]$Parsed.deadline_changes } catch { return $null }
  if ($discussions -lt 0 -or $deadlines -lt 0) { return $null }
  $total = $discussions + $deadlines
  if ($total -le 0) { return $null }
  $titles = @()
  foreach ($item in @($Parsed.changes)) {
    if ($titles.Count -ge 3) { break }
    if (-not $item -or $item -isnot [psobject] -or $item.title -isnot [string]) { continue }
    $title = ($item.title -replace '\s+', ' ').Trim()
    if (-not $title) { continue }
    if ($title.Length -gt 80) { $title = $title.Substring(0, 77) + '...' }
    $course = if ($item.course -is [string]) { ($item.course -replace '\s+', ' ').Trim() } else { '' }
    if ($course.Length -gt 24) { $course = $course.Substring(0, 24) }
    $label = if ($course) { '{0}: {1}' -f $course, $title } else { $title }
    if ($item.kind -eq 'deadline') { $label += (L '（截止日期）' ' (deadline)') }
    $titles += $label
  }
  $more = $total - $titles.Count
  if ($titles.Count) {
    $body = if ($notifyLang -eq 'en') {
      $text = "$total eBwise change(s): " + ($titles -join '; ')
      if ($more -gt 0) { $text += " and $more more" }
      $text + '. Details: .\mmu.cmd weekly-digest'
    } else {
      $text = "eBwise 有 $total 项更新：" + ($titles -join '；')
      if ($more -gt 0) { $text += "，另有 $more 项" }
      $text + '。详情：.\mmu.cmd weekly-digest'
    }
  } else {
    $body = L "发现 $total 项 eBwise 更新（公告 $discussions 项，截止日期 $deadlines 项）。运行 .\mmu.cmd weekly-digest 查看详情。" "$total eBwise change(s) found ($discussions announcement, $deadlines deadline). Run .\mmu.cmd weekly-digest for details."
  }
  return @{ title = (L 'MMU eBwise 有更新' 'MMU eBwise updated'); body = $body }
}

function Invoke-ClicTabStateStep {
  # Passive: reads only the local CDP tab list and preferences (mmu_agent.clic_tab_state). It never
  # contacts CLiC, navigates, launches a browser or syncs. Returns a state word only.
  $py = Get-MmuPython
  if (-not $py) { return 'unknown' }
  try {
    $raw = (& $py -I -m mmu_agent.clic_tab_state --cdp-url $script:cdpUrl 2>$null | Out-String).Trim()
    $result = Parse-StepOutput -Raw $raw -ExitCode $LASTEXITCODE
    if ($result.exit_code -eq 0 -and $result.parsed -and [string]$result.parsed.clic_tab_state -in @('expired', 'not_expired', 'absent', 'disabled', 'unknown')) {
      return [string]$result.parsed.clic_tab_state
    }
  } catch {}
  return 'unknown'
}

function Invoke-ClicTabNotice {
  $state = Invoke-ClicTabStateStep
  Write-SyncLog @{ step = 'clic-tab-check'; status = $state }
  if ($state -eq 'expired') {
    Send-CooldownToast -Key 'clic-session_expired' -Action 'open-clic' -Hours $clicToastCooldownHours -ExpireMinutes 0 -Title (L 'MMU CLiC 登录已过期' 'MMU CLiC sign-in expired') -Body (L '专用浏览器中的 CLiC 标签页显示登录页。需要更新课表或考试时间表时再重新登录并运行 .\mmu.cmd clic-sync。' 'The CLiC tab in the dedicated browser shows the sign-in page. Sign in and run .\mmu.cmd clic-sync only when you need to refresh timetable or exam data.') | Out-Null
  } elseif ($state -eq 'not_expired') {
    Clear-ToastCooldown -Key 'clic-session_expired'
  }
  # absent / disabled / unknown: nothing confirmed, so no notification and the cooldown is kept.
}

function Invoke-RefreshStep {
  # Refreshes only the encrypted eBwise snapshot. Returns $true on success; on failure logs the error
  # code and sends the matching recovery notification (with cooldown).
  $refresh = Invoke-AgentStep @('refresh')
  $ssoState = ''
  if ($refresh.exit_code -ne 0 -and (Get-ErrorCode $refresh 'refresh_failed') -eq 'login_required') {
    # Confirmed signed out: one automatic Microsoft 365 attempt, then at most one retry of this refresh.
    Write-SyncLog @{ step = 'refresh'; status = 'error'; error = 'login_required' }
    $ssoState = Invoke-EbwiseSsoRecovery -FailedStep 'refresh'
    if ($ssoState -eq 'signed_in') {
      $refresh = Invoke-AgentStep @('refresh')
      if (Test-AgentStepSuccess $refresh) {
        Write-SyncLog @{ step = 'ebwise-sso'; status = 'recovered'; failed_step = 'refresh' }
        $ssoState = ''
      } else {
        $ssoState = 'retry_failed'
        Write-SyncLog @{ step = 'refresh'; status = 'error'; error = (Get-ErrorCode $refresh 'refresh_invalid_result') }
      }
    }
  }
  if (-not (Test-AgentStepSuccess $refresh)) {
    $errCode = Get-ErrorCode $refresh 'refresh_invalid_result'
    if (-not $ssoState) { Write-SyncLog @{ step = 'refresh'; status = 'error'; error = $errCode } }
    if (-not (Send-EbwiseRecoveryToast -ErrCode $errCode -Recovery (Get-EbwiseSsoToastMode $ssoState))) {
      if ($errCode -eq 'user_control') {
        Send-CooldownToast -Key 'refresh-user_control' -Title (L 'MMU 自动同步已暂停' 'MMU background sync paused') -Body (L 'Ego Space 当前由你手动占用，用完归还后会自动恢复同步。' 'You are using the Ego Space; sync resumes after you hand it back.') | Out-Null
      } elseif ($errCode -eq 'app_data_redirected') {
        Send-CooldownToast -Key 'refresh-app_data_redirected' -Title (L 'MMU 同步无法写入本地数据' 'MMU sync cannot save local data') -Body (L '应用数据目录被重定向 (WinError 17)。请从普通 PowerShell 或计划任务运行同步。' 'App data folder is redirected (WinError 17). Run sync from a normal PowerShell window or the scheduled task.') | Out-Null
      } else {
        Send-CooldownToast -Key "refresh-$errCode" -Title (L 'MMU 自动同步异常' 'MMU background sync failed') -Body (L "快照刷新失败 ($errCode)。请在 PowerShell 运行：.\mmu.cmd doctor" "Snapshot refresh failed ($errCode). In PowerShell run: .\mmu.cmd doctor") | Out-Null
      }
    }
    return $false
  }
  Clear-EbwiseLoginState
  Clear-ToastCooldown -Key 'ebwise-cdp_unavailable'
  Write-SyncLog @{ step = 'refresh'; status = 'ok' }
  return $true
}

function Invoke-DedicatedBrowserMemoryTrim {
  try {
    $profileDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\browser-profile'
    if (-not (Test-Path -LiteralPath $profileDir -PathType Container)) { return }
    $procs = @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe' OR Name='msedge.exe'" -ErrorAction SilentlyContinue | Where-Object {
      $_.CommandLine -and $_.CommandLine.IndexOf($profileDir, [StringComparison]::OrdinalIgnoreCase) -ge 0
    })
    if (-not $procs.Count) { return }
    if (-not ('MmuMemTrimWin32' -as [type])) {
      Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class MmuMemTrimWin32 {
  [DllImport("psapi.dll", SetLastError = true)] public static extern bool EmptyWorkingSet(IntPtr hProcess);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
}
'@ -ErrorAction Stop
    }
    $procObjects = @()
    foreach ($p in $procs) {
      $gp = Get-Process -Id ([int]$p.ProcessId) -ErrorAction SilentlyContinue
      if (-not $gp) { continue }
      $hwnd = $gp.MainWindowHandle
      if ($hwnd -ne [IntPtr]::Zero -and [MmuMemTrimWin32]::IsWindowVisible($hwnd) -and -not [MmuMemTrimWin32]::IsIconic($hwnd)) {
        # Skip trimming while the dedicated browser window is actively open (not minimized).
        return
      }
      $procObjects += $gp
    }
    foreach ($gp in $procObjects) {
      try { [void][MmuMemTrimWin32]::EmptyWorkingSet($gp.Handle) } catch {}
    }
  } catch {
    # Best-effort only: never fail background sync.
  }
}

if ($NotifyTest) {
  Send-WindowsToast -Title 'MMU Academic Agent' -Body (L 'Windows 后台定时同步通知测试成功。' 'Background sync notification test succeeded.')
  # Truthful result: 'submitted' means Windows accepted the toast, not that anyone saw it.
  if ($script:lastToastOk) {
    Write-Output '{"status":"ok","notify_test":true,"notification":"submitted","note":"Windows accepted the notification; this does not confirm it was displayed or seen."}'
    exit 0
  }
  Write-Output '{"status":"error","notify_test":true,"notification":"failed","error":"notification_submit_failed","hint":"See the notify entry in scheduled-sync.log."}'
  exit 1
}

Set-Location -LiteralPath $repoRoot
# The two tasks share a process-lifetime lock. Only one scheduled pipeline may run at a time.
try {
  $syncLock = [IO.File]::Open((Join-Path $runtimeDir 'scheduled-sync.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch [IO.IOException] {
  Write-SyncLog @{ step = 'complete'; status = 'skipped'; reason = 'sync_busy' }
  exit 0
}
try {
Write-SyncLog @{ step = 'start'; status = 'running'; mode = if ($FastCheck) { 'fast-check' } else { 'full' }; include_outlook = [bool]$IncludeOutlook; include_teams = [bool]$IncludeTeams; skip_calendar = [bool]$SkipCalendar }

# 0. Two-tier fast path: lightweight HTTP-only check (no browser launch). Skip full sync if unchanged.
if ($FastCheck) {
  $fc = Invoke-FastCheckStep
  $fcSsoState = ''
  if ($fc.exit_code -ne 0 -and (Get-ErrorCode $fc 'fast_check_failed') -eq 'login_required') {
    # Confirmed signed out: one automatic Microsoft 365 attempt, then at most one retry of this check.
    Write-SyncLog @{ step = 'fast-check'; status = 'error'; error = 'login_required' }
    $fcSsoState = Invoke-EbwiseSsoRecovery -FailedStep 'fast-check'
    if ($fcSsoState -eq 'signed_in') {
      $fc = Invoke-FastCheckStep
      if ($fc.exit_code -eq 0 -and (Get-FastCheckResultKind $fc.parsed)) {
        Write-SyncLog @{ step = 'ebwise-sso'; status = 'recovered'; failed_step = 'fast-check' }
        $fcSsoState = ''
      } elseif ($fc.exit_code -ne 0) {
        Write-SyncLog @{ step = 'fast-check'; status = 'error'; error = (Get-ErrorCode $fc 'fast_check_failed') }
        $fcSsoState = 'retry_failed'
      }
    }
  }
  if ($fc.exit_code -ne 0) {
    $errCode = Get-ErrorCode $fc 'fast_check_failed'
    if (-not $fcSsoState) { Write-SyncLog @{ step = 'fast-check'; status = 'error'; error = $errCode } }
    Send-EbwiseRecoveryToast -ErrCode $errCode -Recovery (Get-EbwiseSsoToastMode $fcSsoState) | Out-Null
    # Keep passive CLiC expiry check running even when eBwise is signed out.
    if ($errCode -eq 'login_required') { Invoke-ClicTabNotice }
    Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'fast-check' }
    exit 1
  }
  $fcKind = Get-FastCheckResultKind $fc.parsed
  if (-not $fcKind) {
    # Exit 0 without a real fast_check result shape is not evidence that eBwise was verified: keep every
    # cooldown, send no sign-in notification and do not start a full sync.
    Write-SyncLog @{ step = 'fast-check'; status = 'error'; error = 'fast_check_invalid_result' }
    Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'fast-check' }
    exit 1
  }
  $fcStatus = [string]$fc.parsed.status
  $fcReason = if ($fc.parsed.reason) { [string]$fc.parsed.reason } else { '' }
  if ($fcKind -eq 'skipped') {
    # Nothing was verified, so keep any pending recovery cooldowns.
    if ($fcReason -eq 'browser_not_running') {
      # fast_check exits 0 when the CDP endpoint is closed. Treating that as "unchanged" hid a closed
      # dedicated browser: no notification, and the snapshot silently went stale.
      Write-SyncLog @{ step = 'fast-check'; status = 'error'; error = 'cdp_unavailable'; reason = $fcReason }
      Send-EbwiseRecoveryToast -ErrCode 'cdp_unavailable' | Out-Null
      Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'fast-check' }
      exit 1
    }
    Write-SyncLog @{ step = 'fast-check'; status = 'skipped'; reason = $fcReason }
    Write-SyncLog @{ step = 'complete'; status = 'ok'; skipped_full_sync = $true }
    exit 0
  }
  # baseline / unchanged / changed: the eBwise session and account were verified over HTTP.
  Clear-EbwiseLoginState
  Clear-ToastCooldown -Key 'ebwise-cdp_unavailable'
  $fcChanged = $fcKind -eq 'changed'
  Write-SyncLog @{
    step = 'fast-check'
    status = $fcStatus
    changed = $fcChanged
    new_discussions = if ($fc.parsed) { $fc.parsed.new_discussions } else { $null }
    deadline_changes = if ($fc.parsed) { $fc.parsed.deadline_changes } else { $null }
    elapsed_ms = if ($fc.parsed) { $fc.parsed.elapsed_ms } else { $null }
  }
  # CLiC stays on demand. This only looks at the local tab list for an explicit expired-session URL.
  Invoke-ClicTabNotice
  if (-not $fcChanged) {
    # Read-only local snapshot status. Stale means "old", not "signed out": fast-check just verified
    # eBwise. A stale snapshot gets an eBwise-only refresh, never deep-sync, CLiC or calendar sync.
    $snap = Invoke-AgentStep @('snapshot-status')
    $snapState = if ($snap.exit_code -ne 0 -or -not $snap.parsed) { 'unknown' }
      elseif ($snap.parsed.paused -eq $true) { 'paused' }
      elseif ($snap.parsed.freshness) { [string]$snap.parsed.freshness } else { 'unknown' }
    if ($snapState -ne 'stale') {
      Write-SyncLog @{ step = 'snapshot-status'; status = $snapState }
      Write-SyncLog @{ step = 'complete'; status = 'ok'; skipped_full_sync = $true }
      exit 0
    }
    Write-SyncLog @{
      step = 'snapshot-status'; status = 'stale'
      last_error = if ($snap.parsed.last_error) { [string]$snap.parsed.last_error } else { $null }
      age_seconds = $snap.parsed.age_seconds
    }
    if (-not (Invoke-RefreshStep)) {
      Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'refresh'; stale_refresh = $true }
      exit 1
    }
    Write-SyncLog @{ step = 'complete'; status = 'ok'; skipped_full_sync = $true; stale_refresh = $true }
    exit 0
  }
}

# Update notice: at most one GitHub request a day and one toast per new version. Never blocks the sync.
try {
  $upPy = Get-MmuPython
  if ($upPy) {
    $upLine = @(& $upPy -I -m mmu_agent.app_update notify-check 2>$null) | Select-Object -Last 1
    $up = $upLine | ConvertFrom-Json -ErrorAction Stop
    if ($up.notify) {
      Write-SyncLog @{ step = 'update-check'; status = 'update_available'; latest = [string]$up.latest; current = [string]$up.current }
      # Release notes are untrusted GitHub text, already sanitized and bounded by app_update.py;
      # Build-ToastXml XML-escapes them. Old caches without notes keep the short notice.
      $notes = @(@($up.release_notes) | Where-Object { $_ -is [string] -and $_.Trim() } | Select-Object -First 2 | ForEach-Object {
        $n = ($_ -replace '\s+', ' ').Trim(); if ($n.Length -gt 120) { $n.Substring(0, 117) + '...' } else { $n }
      })
      $notesText = if ($notes.Count) { ' ' + (L '更新内容：' "What's new: ") + ($notes -join '; ') } else { '' }
      Send-WindowsToast -Key "app-update-$($up.latest)" -Title (L "MMU Academic Agent 有新版本 $($up.latest)" "MMU Academic Agent $($up.latest) is available") -Body ((L "当前是 $($up.current)。在 PowerShell 运行 .\mmu.cmd update 即可更新。" "You have $($up.current). Run .\mmu.cmd update in PowerShell to update.") + $notesText)
      if ($script:lastToastOk) {
        # A failed notification remains pending for the next scheduled run.
        $null = & $upPy -I -m mmu_agent.app_update notify-ack --version ([string]$up.latest) 2>$null
        if ($LASTEXITCODE -ne 0) { Write-SyncLog @{ step = 'update-check'; status = 'notice_ack_failed' } }
      }
    }
  }
} catch {}

# 1. Refresh encrypted DPAPI snapshot from the dedicated browser (Chrome/Edge CDP or Ego)
# Failure notifications are cooldown-throttled: a pending fast-check receipt can retry every 15 minutes.
if (-not (Invoke-RefreshStep)) {
  if (-not $FastCheck) { Invoke-ClicTabNotice }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'refresh' }
  exit 1
}
# Full-only schedules (fast-check off) still get the passive CLiC tab notice once per run.
# The fast-check path already ran it above. This never runs clic-sync.
if (-not $FastCheck) { Invoke-ClicTabNotice }

# 2. Deep-sync active course announcements and assignments
$deep = Invoke-AgentStep @('deep-sync')
$deepSsoState = ''
if ($deep.exit_code -ne 0 -and (Get-ErrorCode $deep 'deep_sync_failed') -eq 'login_required') {
  # Confirmed signed out: one automatic Microsoft 365 attempt (unless this run already made one), then at
  # most one retry of deep-sync.
  Write-SyncLog @{ step = 'deep-sync'; status = 'error'; error = 'login_required' }
  $deepSsoState = Invoke-EbwiseSsoRecovery -FailedStep 'deep-sync'
  if ($deepSsoState -eq 'signed_in') {
    $deep = Invoke-AgentStep @('deep-sync')
    if (Test-AgentStepSuccess $deep) {
      Write-SyncLog @{ step = 'ebwise-sso'; status = 'recovered'; failed_step = 'deep-sync' }
      Clear-EbwiseLoginState
      $deepSsoState = ''
    } else {
      Write-SyncLog @{ step = 'deep-sync'; status = 'error'; error = (Get-ErrorCode $deep 'deep_sync_invalid_result') }
      $deepSsoState = 'retry_failed'
    }
  }
}
if (-not (Test-AgentStepSuccess $deep)) {
  $errCode = Get-ErrorCode $deep 'deep_sync_invalid_result'
  if (-not $deepSsoState) { Write-SyncLog @{ step = 'deep-sync'; status = 'error'; error = $errCode } }
  if (-not (Send-EbwiseRecoveryToast -ErrCode $errCode -Recovery (Get-EbwiseSsoToastMode $deepSsoState))) {
    Send-CooldownToast -Key "deep-sync-$errCode" -Title (L 'MMU 公告抓取异常' 'MMU announcement sync failed') -Body (L "deep-sync 失败 ($errCode)，下次计划运行会自动重试。" "deep-sync failed ($errCode); the next scheduled run retries automatically.") | Out-Null
  }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'deep-sync' }
  exit 1
}
Write-SyncLog @{ step = 'deep-sync'; status = 'ok'; discussions_cached = if ($deep.parsed) { $deep.parsed.discussions_cached } else { $null } }

if ($FastCheck -and $fc.parsed.receipt) {
  $changeNotice = Get-AcademicChangeNotice $fc.parsed
  if ($changeNotice) {
    Send-WindowsToast -Key 'ebwise-changes' -Action 'open-ebwise' -Title $changeNotice.title -Body $changeNotice.body
  }
  if ($changeNotice -and $script:lastToastOk) {
    $ack = Invoke-FastCheckStep -FastReceipt ([string]$fc.parsed.receipt)
    if ($ack.exit_code -ne 0 -or -not $ack.parsed -or [string]$ack.parsed.status -ne 'acknowledged') {
      Write-SyncLog @{ step = 'fast-check-ack'; status = 'error' }
    }
  } else {
    # Keep the previous baseline so an unsubmitted notice is retried on the next check.
    Write-SyncLog @{ step = 'fast-check-ack'; status = 'pending_notice' }
  }
}
$portalResults = $null
if ($IncludeOutlook -and $IncludeTeams -and $env:MMU_BROWSER_BACKEND -ne 'ego' -and $env:MMU_PARALLEL_PORTALS -ne '0') {
  . (Join-Path $PSScriptRoot 'portal-group.ps1')
  $shellCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $portalShell = if ($shellCmd) { $shellCmd.Source } else { 'powershell.exe' }
  $portalResults = Invoke-PortalGroup -Actions @('outlook-sync','teams-sync') -AgentPath $agentScript -ShellPath $portalShell
}

# 3. Optional: Outlook Web unread academic mail -> desktop notification (counts only)
if ($IncludeOutlook) {
  $outlook = if ($portalResults) { $portalResults['outlook-sync'] } else { Invoke-AgentStep @('outlook-sync') }
  if ($outlook.exit_code -ne 0) {
    $errCode = Get-ErrorCode $outlook 'outlook_sync_failed'
    Write-SyncLog @{ step = 'outlook-sync'; status = 'error'; error = $errCode }
    if ($errCode -in @('login_required', 'outlook_login_required', 'outlook_tab_not_found')) {
      Send-CooldownToast -Key 'outlook-login_required' -Action 'open-outlook' -Title (L 'MMU Outlook 登录已过期' 'MMU Outlook sign-in expired') -Body (L '请在专用浏览器窗口重新登录 Outlook，之后自动同步会恢复。' 'Sign in to Outlook again in the dedicated browser window; background sync then resumes.') | Out-Null
    }
  } else {
    Clear-ToastCooldown -Key 'outlook-login_required'
    $unread = if ($outlook.parsed) { [int]$outlook.parsed.unread_count } else { 0 }
    $academic = if ($outlook.parsed) { [int]$outlook.parsed.academic_count } else { 0 }
    Write-SyncLog @{ step = 'outlook-sync'; status = 'ok'; unread_count = $unread; academic_count = $academic }
    $newAcademic = if ($outlook.parsed) { [int]$outlook.parsed.new_academic_count } else { 0 }
    if ($newAcademic -gt 0) {
      Send-WindowsToast -Action 'open-outlook' -Title (L 'MMU Outlook 有新的学术邮件' 'MMU new academic emails in Outlook') -Body (L "发现 $newAcademic 封新的学术相关邮件（未读 $unread 封），请打开 Outlook 查看。" "$newAcademic new academic emails ($unread unread). Open Outlook to read them.")
    }
  }
}

# 4. Optional: Microsoft Teams Web course channel posts / assignments / meetings -> desktop notification (counts only)
if ($IncludeTeams) {
  $teams = if ($portalResults) { $portalResults['teams-sync'] } else { Invoke-AgentStep @('teams-sync') }
  if ($teams.exit_code -ne 0) {
    $errCode = Get-ErrorCode $teams 'teams_sync_failed'
    Write-SyncLog @{ step = 'teams-sync'; status = 'error'; error = $errCode }
    if ($errCode -in @('login_required', 'teams_login_required', 'teams_tab_not_found')) {
      Send-CooldownToast -Key 'teams-login_required' -Action 'open-teams' -Title (L 'MMU Teams 登录已过期' 'MMU Teams sign-in expired') -Body (L '请在专用浏览器窗口重新登录 Teams，之后自动同步会恢复。' 'Sign in to Teams again in the dedicated browser window; background sync then resumes.') | Out-Null
    }
  } else {
    Clear-ToastCooldown -Key 'teams-login_required'
    $items = if ($teams.parsed) { [int]$teams.parsed.items_count } else { 0 }
    $academic = if ($teams.parsed) { [int]$teams.parsed.academic_count } else { 0 }
    $newAcademic = if ($teams.parsed) { [int]$teams.parsed.new_academic_count } else { 0 }
    Write-SyncLog @{ step = 'teams-sync'; status = 'ok'; items_count = $items; academic_count = $academic; new_academic_count = $newAcademic }
    if ($newAcademic -gt 0) {
      Send-WindowsToast -Action 'open-teams' -Title (L 'MMU Teams 有新的课程动态' 'MMU new academic updates in Teams') -Body (L "发现 $newAcademic 条新的课程相关 Teams 更新（共抓取 $items 条），请打开 Teams 查看。" "$newAcademic new academic Teams update(s) ($items synced). Open Teams to review.")
    }
  }
}

if ($SkipCalendar) {
  Write-SyncLog @{ step = 'calendar-write'; status = 'skipped'; reason = 'skip_calendar' }
  Write-SyncLog @{ step = 'complete'; status = 'ok' }
  exit 0
}

# 4. Idempotent sync of deadlines + announcement/syllabus notices to Google Calendar
$prevScheduledRun = $env:MMU_SCHEDULED_RUN
$env:MMU_SCHEDULED_RUN = '1'
try {
  $cal = Invoke-AgentStep @('calendar-sync')
} finally {
  if ($null -eq $prevScheduledRun) { Remove-Item Env:\MMU_SCHEDULED_RUN -ErrorAction SilentlyContinue } else { $env:MMU_SCHEDULED_RUN = $prevScheduledRun }
}
$calStatus = if ($cal.parsed -and $cal.parsed.status) { [string]$cal.parsed.status } else { '' }
if ($cal.exit_code -ne 0) {
  $errCode = Get-ErrorCode $cal 'calendar_sync_failed'
  $errMsg = if ($cal.parsed -and $cal.parsed.message) { [string]$cal.parsed.message } else { '' }
  if ($errCode -eq 'gcalendar_unavailable' -and $calStatus -ne 'partial_failure' -and $calStatus -ne 'blocked') {
    Write-SyncLog @{ step = 'calendar-write'; status = 'skipped'; reason = 'gcalendar_unavailable' }
    Write-SyncLog @{ step = 'complete'; status = 'ok' }
    exit 0
  }
  if ($calStatus -eq 'blocked') {
    $reason = [string]$cal.parsed.reason
    Write-SyncLog @{ step = 'calendar-write'; status = 'blocked'; reason = $reason; writes_performed = 0 }
    Send-WindowsToast -Title (L 'MMU 日历同步已暂停' 'MMU calendar sync blocked') -Body (L "日历同步已阻止 ($reason)，没有写入日历。请在 PowerShell 运行：.\mmu.cmd calendar-sync" "Calendar sync was blocked ($reason); nothing was written. In PowerShell run: .\mmu.cmd calendar-sync")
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
    Send-WindowsToast -Title (L 'MMU 日历同步未完成' 'MMU calendar sync incomplete') -Body (L '部分事件可能已经写入日历。重试前请先检查日历，再运行：.\mmu.cmd calendar-sync' 'Some events may already be in your calendar. Check it, then run: .\mmu.cmd calendar-sync')
    Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = $loggedStage }
    exit 1
  }
  Write-SyncLog @{ step = 'calendar-write'; status = 'error'; error = $errCode }
  if ($errCode -eq 'gcalendar_auth_required' -or $errMsg -match 'no credentials found|auth login|unauthorized|invalid_grant') {
    Send-WindowsToast -Title (L 'Google Calendar 需要授权' 'Google Calendar needs sign-in') -Body (L '请在 PowerShell 运行一次 .\mmu.cmd calendar-sync，之后后台同步才能写入日历。' 'Run .\mmu.cmd calendar-sync once in PowerShell so background sync can write to your calendar.')
  } else {
    Send-WindowsToast -Title (L 'MMU 日历同步失败' 'MMU calendar sync failed') -Body (L "Google Calendar 同步出错 ($errCode)。点击通知查看同步记录。" "Google Calendar sync failed ($errCode). Click to view the sync log.")
  }
  Write-SyncLog @{ step = 'complete'; status = 'error'; failed_step = 'calendar-write' }
  exit 1
}

$created = if ($cal.parsed) { [int]$cal.parsed.created_count } else { 0 }
$updated = if ($cal.parsed) { [int]$cal.parsed.updated_count } else { 0 }
$skipped = if ($cal.parsed) { [int]$cal.parsed.skipped_count } else { 0 }
$timeChanges = if ($cal.parsed -and $cal.parsed.time_changes) { @($cal.parsed.time_changes) } else { @() }
Write-SyncLog @{ step = 'calendar-write'; status = 'ok'; created_count = $created; updated_count = $updated; skipped_count = $skipped; time_changes_count = $timeChanges.Count }
Write-SyncLog @{ step = 'state-save'; status = 'ok' }
Write-SyncLog @{ step = 'complete'; status = 'ok' }

# Only notify on new/updated calendar events (unchanged runs stay silent)
if ($created -gt 0 -or $updated -gt 0) {
  $changeLines = @()
  foreach ($tc in ($timeChanges | Select-Object -First 3)) {
    if (-not $tc -or -not $tc.summary -or -not $tc.old_label -or -not $tc.new_label) { continue }
    $name = ([string]$tc.summary -replace '\s+', ' ').Trim()
    if ($name.Length -gt 60) { $name = $name.Substring(0, 57) + '...' }
    $dirTag = if ($tc.direction -eq 'earlier') { L '提前' 'earlier' } else { L '延期' 'later' }
    $changeLines += "$name ($($tc.old_label) -> $($tc.new_label), $dirTag)"
  }
  if ($changeLines.Count -gt 0) {
    $more = $timeChanges.Count - $changeLines.Count
    $detail = $changeLines -join (L '；' '; ')
    if ($more -gt 0) { $detail += (L "，另有 $more 项时间变动" "; and $more more time change(s)") }
    $toastTitle = L 'MMU 截止/日程时间有变动' 'MMU deadline/schedule changed'
    $toastBody = L "已同步改期：$detail。本次共新增 $created 条、更新 $updated 条提醒。" "Rescheduled: $detail. Total: $created new, $updated updated."
  } else {
    $toastTitle = L 'MMU 日历已更新' 'MMU calendar updated'
    $toastBody = L "本次新增 $created 条、更新 $updated 条提醒，已同步到 Google Calendar。" "$created new and $updated updated reminders synced to Google Calendar."
  }
  Send-WindowsToast -Title $toastTitle -Body $toastBody
}
exit 0
} finally {
  try { Invoke-DedicatedBrowserMemoryTrim } catch {}
  $syncLock.Dispose()
}
