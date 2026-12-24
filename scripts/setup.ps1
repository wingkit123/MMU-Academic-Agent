param(
  [ValidateRange(1024,65535)]
  [int]$CdpPort = 9224
)
# First-time setup: checks, one-screen module selection, dedicated browser, sign-in,
# account binding, live-progress first sync, schedule setup, and summary.
# Works in Windows PowerShell 5.1 and PowerShell 7. Run from a normal PowerShell window:
#   .\mmu.cmd setup
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$agent = Join-Path $PSScriptRoot 'agent.ps1'
$python = Join-Path $repo '.venv\Scripts\python.exe'
$psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
$psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
$results = [ordered]@{}
$recoveryHints = New-Object System.Collections.Generic.List[string]
$hasPartialFailure = $false

function Write-Banner([string]$Title, [string]$Subtitle = '') {
  Write-Host ''
  Write-Host $Title -ForegroundColor Cyan
  if ($Subtitle) { Write-Host $Subtitle -ForegroundColor DarkGray }
  Write-Host ('─' * 58) -ForegroundColor DarkGray
}

function Write-Step([string]$Number, [string]$Text) {
  Write-Host ''
  Write-Host "== Step $Number  $Text" -ForegroundColor Cyan
}

function Read-YesNo([string]$Prompt, [bool]$DefaultYes) {
  $hint = if ($DefaultYes) { '[Y/n]' } else { '[y/N]' }
  while ($true) {
    $raw = Read-Host "$Prompt $hint"
    if ([string]::IsNullOrWhiteSpace($raw)) { return $DefaultYes }
    switch ($raw.Trim().ToLowerInvariant()) {
      'y' { return $true }
      'yes' { return $true }
      'n' { return $false }
      'no' { return $false }
      default { Write-Host 'Please enter y or n.' -ForegroundColor Yellow }
    }
  }
}

function Format-Elapsed([TimeSpan]$Span) {
  $totalMinutes = [int][Math]::Floor($Span.TotalMinutes)
  return ('{0:00}:{1:00}' -f $totalMinutes, $Span.Seconds)
}

function Invoke-AgentStep {
  param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Action,
    [hashtable]$Params = @{},
    [switch]$Quiet
  )
  # Same-process Hashtable splatting preserves [int] CdpPort and [switch]/[bool] types on PS 5.1 & 7.
  if ($Quiet) {
    $prevOutput = $env:MMU_OUTPUT
    $env:MMU_OUTPUT = 'json'
    try {
      $output = & $agent $Action @Params 2>&1
      $code = $LASTEXITCODE
    } finally {
      if ($null -eq $prevOutput) { Remove-Item Env:\MMU_OUTPUT -ErrorAction SilentlyContinue } else { $env:MMU_OUTPUT = $prevOutput }
    }
    $results[$Name] = if ($code -eq 0) { 'ok' } else { "failed (exit $code)" }
    return @{ ExitCode = $code; Output = @($output) }
  }
  & $agent $Action @Params | Out-Host
  $code = $LASTEXITCODE
  $results[$Name] = if ($code -eq 0) { 'ok' } else { "failed (exit $code)" }
  return $code
}

function Get-Doctor {
  $raw = & $python -I -m mmu_agent.doctor --json --cdp-url "http://127.0.0.1:$CdpPort"
  $line = @($raw) | Where-Object { $_ -match '^\{' } | Select-Object -Last 1
  if (-not $line) { throw 'doctor produced no JSON output.' }
  return $line | ConvertFrom-Json
}

function Get-Check($Report, [string]$Name) {
  return @($Report.checks) | Where-Object { $_.name -eq $Name } | Select-Object -First 1
}

function Stop-Setup([string]$Message) {
  Write-Host ''
  Write-Host "Setup stopped: $Message" -ForegroundColor Yellow
  Write-Host 'Fix that, then run setup again. Finished steps are safe to repeat.'
  exit 1
}

function Test-GcalOAuthConfigured([string]$RepoDir, [string]$RuntimeDir) {
  if ($env:MMU_GCAL_CLIENT_ID -and $env:MMU_GCAL_CLIENT_ID.Trim()) { return $true }
  if (Test-Path -LiteralPath (Join-Path $RuntimeDir 'gcal-client-secrets.json') -PathType Leaf) { return $true }
  if (Test-Path -LiteralPath (Join-Path $RepoDir 'gcal-client-secrets.json') -PathType Leaf) { return $true }
  return $false
}

function Load-ExistingPreferences([string]$Path) {
  $state = [ordered]@{
    clic_attendance     = $true
    clic_class_schedule = $true
    clic_examinations   = $true
    outlook             = $true
    teams               = $true
    schedule            = $true
    calendar_sync       = $false
    existing            = $false
  }
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $state }
  try {
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($null -eq $raw) { return $state }
    $state['existing'] = $true
    if ($raw.clic) {
      if ($null -ne $raw.clic.attendance) { $state['clic_attendance'] = [bool]$raw.clic.attendance }
      if ($null -ne $raw.clic.class_schedule) { $state['clic_class_schedule'] = [bool]$raw.clic.class_schedule }
      if ($null -ne $raw.clic.examinations) { $state['clic_examinations'] = [bool]$raw.clic.examinations }
    }
    if ($null -ne $raw.outlook) { $state['outlook'] = [bool]$raw.outlook }
    if ($null -ne $raw.teams) { $state['teams'] = [bool]$raw.teams }
    if ($null -ne $raw.schedule) { $state['schedule'] = [bool]$raw.schedule }
    # Existing calendar_sync=true from v1 is NOT auto-write authorization; keep off unless explicitly configured in v2.
    if ($raw.calendar -and $null -ne $raw.calendar.auto_write_authorized) {
      $state['calendar_sync'] = [bool]$raw.calendar.auto_write_authorized
    }
  } catch {}
  return $state
}

function Render-ModuleSelection($State) {
  $mark = { param([bool]$On) if ($On) { '✓' } else { ' ' } }
  $header = if ($State['existing']) {
    'Choose what you want to sync (✓ = enabled)'
  } else {
    'Choose what you want to sync (✓ = enabled, default: all on)'
  }
  Write-Host ''
  Write-Host $header -ForegroundColor White
  Write-Host ''
  Write-Host ' [1] ✓ eBwise                    Courses, assignments, deadlines & slides (Required)' -ForegroundColor Green
  Write-Host (" [2] {0} CLiC Attendance           Attendance percentage & class records" -f (& $mark $State['clic_attendance']))
  Write-Host (" [3] {0} CLiC Class Timetable      Weekly class schedule & room locations" -f (& $mark $State['clic_class_schedule']))
  Write-Host (" [4] {0} CLiC Exam Timetable       Final exam dates, times & venues" -f (& $mark $State['clic_examinations']))
  Write-Host (" [5] {0} Outlook Academic Emails   MMU announcements & lecturer emails (read-only)" -f (& $mark $State['outlook']))
  Write-Host (" [6] {0} Microsoft Teams           Course channels & class updates (read-only)" -f (& $mark $State['teams']))
  Write-Host (" [7] {0} Daily Background Sync     Auto-sync at 09:00 & 21:00 locally" -f (& $mark $State['schedule']))
  Write-Host ''
}

function Render-SyncBoard($Steps, [TimeSpan]$TotalElapsed, [bool]$Interactive, [int]$LineCount) {
  if ($Interactive -and $LineCount -gt 0) {
    try {
      $pos = $Host.UI.RawUI.CursorPosition
      $top = [Math]::Max(0, $pos.Y - $LineCount)
      $Host.UI.RawUI.CursorPosition = New-Object System.Management.Automation.Host.Coordinates(0, $top)
    } catch {}
  }
  $total = $Steps.Count
  for ($i = 0; $i -lt $total; $i++) {
    $s = $Steps[$i]
    $idx = "[{0}/{1}]" -f ($i + 1), $total
    $elapsedText = if ($s.Status -in @('Running', 'Completed', 'Failed')) { Format-Elapsed $s.Elapsed } else { '' }
    $color = switch ($s.Status) {
      'Completed' { 'Green' }
      'Running'   { 'Cyan' }
      'Failed'    { 'Red' }
      'Skipped'   { 'DarkYellow' }
      default     { 'DarkGray' }
    }
    $line = (' {0} {1,-22} {2,-11} {3,-8}' -f $idx, $s.Label, $s.Status, $elapsedText)
    Write-Host $line -ForegroundColor $color
  }
  Write-Host ''
  Write-Host (' Total elapsed: {0,-10}' -f (Format-Elapsed $TotalElapsed)) -ForegroundColor Gray
  return ($total + 2)
}

function Invoke-LiveSyncStep($Step, $Steps, [System.Diagnostics.Stopwatch]$TotalWatch, [bool]$Interactive, [ref]$BoardLines) {
  $Step.Status = 'Running'
  $stepWatch = [System.Diagnostics.Stopwatch]::StartNew()
  $outFile = [System.IO.Path]::GetTempFileName()
  $errFile = [System.IO.Path]::GetTempFileName()
  try {
    $quotedAgent = '"' + $agent.Replace('"', '\"') + '"'
    $childArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $quotedAgent, $Step.Action, '-CdpPort', "$CdpPort")
    $proc = Start-Process -FilePath $psExe -ArgumentList $childArgs -NoNewWindow -PassThru `
      -RedirectStandardOutput $outFile -RedirectStandardError $errFile
    # Windows PowerShell 5.1 leaves Process.ExitCode as $null after Start-Process -PassThru unless Handle is cached.
    $null = $proc.Handle

    $lastDraw = -1
    while (-not $proc.HasExited) {
      $Step.Elapsed = $stepWatch.Elapsed
      $sec = [int][Math]::Floor($stepWatch.Elapsed.TotalSeconds)
      if ($Interactive -and $sec -ne $lastDraw) {
        $BoardLines.Value = Render-SyncBoard -Steps $Steps -TotalElapsed $TotalWatch.Elapsed -Interactive $true -LineCount $BoardLines.Value
        $lastDraw = $sec
      }
      Start-Sleep -Milliseconds 250
    }
    $proc.WaitForExit()
    $proc.Refresh()
    $stepWatch.Stop()
    $exitCode = if ($null -ne $proc.ExitCode) { [int]$proc.ExitCode } else { 1 }
    $Step.Elapsed = $stepWatch.Elapsed
    $Step.ExitCode = $exitCode
    $stdoutText = if (Test-Path -LiteralPath $outFile) { (Get-Content -LiteralPath $outFile -Raw -ErrorAction SilentlyContinue) } else { '' }
    $stderrText = if (Test-Path -LiteralPath $errFile) { (Get-Content -LiteralPath $errFile -Raw -ErrorAction SilentlyContinue) } else { '' }
    $Step.Output = ($stdoutText + "`n" + $stderrText).Trim()
    $Step.Status = if ($exitCode -eq 0) { 'Completed' } else { 'Failed' }
    $results[$Step.Key] = if ($exitCode -eq 0) { "ok ($(Format-Elapsed $Step.Elapsed))" } else { "failed (exit $exitCode)" }
    $BoardLines.Value = Render-SyncBoard -Steps $Steps -TotalElapsed $TotalWatch.Elapsed -Interactive $Interactive -LineCount $BoardLines.Value
    return $exitCode
  } finally {
    Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue
  }
}

Set-Location -LiteralPath $repo
$portable = Join-Path (Split-Path $PSScriptRoot -Parent) 'portable'
if (Test-Path -LiteralPath (Join-Path $portable 'python.exe') -PathType Leaf) {
  $python = Join-Path $portable 'python.exe'
  $env:PATH = "$portable;$env:PATH"
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
  Stop-Setup "Python environment missing. In $repo run: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e "".[test,html,pdf]""; npm.cmd install --omit=dev"
}

Write-Banner 'MMU Academic Agent — Setup' 'Read-only local setup for eBwise, CLiC, Outlook, and Teams'

Write-Step '1/7' 'Checking this computer'
$report = Get-Doctor
foreach ($name in 'python','node','browser','app_data','dpapi') {
  $check = Get-Check $report $name
  if ($check -and $check.status -eq 'fail') { Stop-Setup "$($check.detail). $($check.hint)" }
}
$results['checks'] = 'ok'
Write-Host 'Python, Node.js driver, Chrome/Edge, app data folder and DPAPI are ready.' -ForegroundColor Green

Write-Step '2/7' 'Choose what you want to sync'
$runtimeDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
$prefsPath = Join-Path $runtimeDir 'user-preferences.json'
$prefsState = Load-ExistingPreferences -Path $prefsPath

if ($prefsState['existing']) {
  Write-Host 'Loaded your saved preferences. Enter numbers to toggle on/off.' -ForegroundColor Gray
} else {
  Write-Host 'All modules are enabled by default. Enter numbers to turn off any you do not need.' -ForegroundColor Gray
}
Render-ModuleSelection -State $prefsState

$keyMap = @{
  2 = 'clic_attendance'
  3 = 'clic_class_schedule'
  4 = 'clic_examinations'
  5 = 'outlook'
  6 = 'teams'
  7 = 'schedule'
}

$hasToggled = $false
while ($true) {
  $promptLabel = if ($hasToggled) {
    'Enter numbers to toggle more (2-7), or press Enter to confirm'
  } elseif ($prefsState['existing']) {
    'Enter numbers to toggle on/off (2-7, e.g. 3,5), or press Enter to keep'
  } else {
    'Enter numbers to turn off (2-7, e.g. 3,5), or press Enter to keep all'
  }
  $rawInput = Read-Host $promptLabel
  if ([string]::IsNullOrWhiteSpace($rawInput)) { break }

  $tokens = @($rawInput -split '[,;\s]+' | Where-Object { $_ -ne '' })
  $invalid = @()
  $validIds = New-Object System.Collections.Generic.HashSet[int]
  foreach ($tok in $tokens) {
    if ($tok -match '^[2-7]$') {
      [void]$validIds.Add([int]$tok)
    } elseif ($tok -eq '1') {
      $invalid += '1 (eBwise is required and cannot be turned off)'
    } else {
      $invalid += $tok
    }
  }
  if ($invalid.Count -gt 0) {
    Write-Host ("Invalid selection: {0}. Please enter numbers between 2 and 7, or press Enter." -f ($invalid -join ', ')) -ForegroundColor Yellow
    continue
  }
  foreach ($id in $validIds) {
    $k = $keyMap[$id]
    $prefsState[$k] = -not [bool]$prefsState[$k]
  }
  $hasToggled = $true
  Render-ModuleSelection -State $prefsState
}

$useClicAttendance = [bool]$prefsState['clic_attendance']
$useClicTimetable  = [bool]$prefsState['clic_class_schedule']
$useClicExams      = [bool]$prefsState['clic_examinations']
$useClic           = $useClicAttendance -or $useClicTimetable -or $useClicExams
$useOutlook        = [bool]$prefsState['outlook']
$useTeams          = [bool]$prefsState['teams']
$useSchedule       = [bool]$prefsState['schedule']

Write-Host 'Final selection:' -ForegroundColor White
Write-Host ("  eBwise=ON | CLiC(Attendance={0}, Timetable={1}, Exams={2}) | Outlook={3} | Teams={4} | Daily Sync={5}" -f `
  $(if ($useClicAttendance) {'ON'} else {'OFF'}),
  $(if ($useClicTimetable) {'ON'} else {'OFF'}),
  $(if ($useClicExams) {'ON'} else {'OFF'}),
  $(if ($useOutlook) {'ON'} else {'OFF'}),
  $(if ($useTeams) {'ON'} else {'OFF'}),
  $(if ($useSchedule) {'ON'} else {'OFF'})) -ForegroundColor Gray

# Load existing calendar metadata before prompting so we know if Google Calendar is already connected.
$existingJson = $null
if (Test-Path -LiteralPath $prefsPath -PathType Leaf) {
  try { $existingJson = Get-Content -LiteralPath $prefsPath -Raw -Encoding UTF8 | ConvertFrom-Json } catch {}
}
$calAutoWrite = $false
$calManual = $false
$calRequested = $false
$calConnected = $false
$useFastCheck = $false
if ($existingJson -and $existingJson.calendar) {
  if ($null -ne $existingJson.calendar.connected) { $calConnected = [bool]$existingJson.calendar.connected }
  $calManual = $calConnected -and ($existingJson.calendar.manual_write_confirmed -is [bool]) -and $existingJson.calendar.manual_write_confirmed
  $calAutoWrite = $calManual -and ($existingJson.calendar.auto_write_authorized -is [bool]) -and $existingJson.calendar.auto_write_authorized
}
if ($existingJson -and $null -ne $existingJson.fast_check) {
  $useFastCheck = [bool]$existingJson.fast_check
}
if ($useSchedule) {
  Write-Host ''
  Write-Host 'Optional: Two-tier fast check (urgent announcements)' -ForegroundColor White
  Write-Host '  - Runs a lightweight HTTP-only check every 15 minutes (no browser launch, minimal RAM).' -ForegroundColor Gray
  Write-Host '  - Triggers a full sync immediately only when a new announcement or deadline change is detected.' -ForegroundColor DarkGray
  $useFastCheck = Read-YesNo 'Enable 15-minute HTTP-only fast check?' $useFastCheck
}

$calConfigPath = Join-Path $runtimeDir 'academic-calendar.json'
$savedLang = $null
if (Test-Path -LiteralPath $calConfigPath -PathType Leaf) {
  try { $savedLang = (Get-Content -LiteralPath $calConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json).language } catch {}
}
$defaultLang = if ($savedLang -in 'zh','en') { [string]$savedLang }
  elseif (Test-Path -LiteralPath (Join-Path $runtimeDir 'calendar-sync-state.json') -PathType Leaf) { 'zh' }
  elseif ((Get-UICulture).TwoLetterISOLanguageName -eq 'zh') { 'zh' } else { 'en' }
Write-Host ''
Write-Host 'Language for calendar events and Windows notifications' -ForegroundColor White
Write-Host ('  [1] English   [2] {0} (Simplified Chinese)' -f [string]::new([char[]]@(0x4E2D, 0x6587))) -ForegroundColor Gray
$defaultChoice = if ($defaultLang -eq 'zh') { '2' } else { '1' }
while ($true) {
  $rawLang = Read-Host "Choose 1 or 2 (Enter = $defaultChoice)"
  if ([string]::IsNullOrWhiteSpace($rawLang)) { $rawLang = $defaultChoice }
  if ($rawLang.Trim() -in '1','2') { break }
  Write-Host 'Please enter 1 or 2.' -ForegroundColor Yellow
}
$chosenLang = if ($rawLang.Trim() -eq '2') { 'zh' } else { 'en' }
if ($chosenLang -ne $savedLang) {
  & $agent set-language -Language $chosenLang | Out-Null
  $results['language'] = if ($LASTEXITCODE -eq 0) { "ok ($chosenLang)" } else { "failed (exit $LASTEXITCODE)" }
} else {
  $results['language'] = "ok ($chosenLang)"
}

Write-Host ''
Write-Host 'Optional: Google Calendar sync' -ForegroundColor White
$hasGcalConfig = $calConnected -or (Test-GcalOAuthConfigured -RepoDir $repo -RuntimeDir $runtimeDir)
if (-not $hasGcalConfig) {
  $wantsCalendar = $false
  $results['calendar-auth'] = 'skipped (source clone)'
  Write-Host '  - Skipped during setup: this source checkout does not bundle Google Calendar OAuth secrets.' -ForegroundColor DarkGray
  Write-Host '  - Use the Windows Release ZIP for 1-click Google Calendar sign-in, or export anytime with .\mmu.cmd export-ics.' -ForegroundColor Gray
  Write-Host '  - Custom OAuth setup guide: docs\CALENDAR.md' -ForegroundColor DarkGray
} else {
  Write-Host '  - Puts your deadlines and notices in your own Google Calendar. You confirm before anything is written.' -ForegroundColor Gray
  Write-Host '  - The AI assistant can only read. It will never authorize or trigger Calendar writes for you.' -ForegroundColor Gray
  Write-Host '  - Any time later, one command connects (if needed) and syncs: .\mmu.cmd calendar-sync' -ForegroundColor Gray
  Write-Host '  - Weekly CLiC classes: .\mmu.cmd calendar-sync -Timetable' -ForegroundColor DarkGray
  Write-Host ''
  $wantsCalendar = Read-YesNo 'Connect Google Calendar?' $false
  if ($wantsCalendar) {
    Write-Host ''
    if ($calConnected) {
      Write-Host '  Google Calendar is already connected.' -ForegroundColor Green
      $results['calendar-auth'] = 'ok (already connected)'
    } else {
      Write-Host '  Starting Google Calendar sign-in (OAuth only — no events will be written during setup)...' -ForegroundColor Cyan
      & $agent calendar-auth
      if ($LASTEXITCODE -eq 0) {
        $calConnected = $true
        $results['calendar-auth'] = 'ok'
        Write-Host '  Google Calendar connected.' -ForegroundColor Green
      } else {
        $results['calendar-auth'] = 'skipped (optional)'
        Write-Host '  Google Calendar sign-in was not completed now — continuing setup.' -ForegroundColor Yellow
        Write-Host '  Connect and sync any time later with: .\mmu.cmd calendar-sync' -ForegroundColor Gray
      }
    }
    if ($calConnected) {
      Write-Host ''
      Write-Host '  Automatic updates' -ForegroundColor White
      Write-Host '  - After each background sync, new or changed deadlines go to Google Calendar by themselves.' -ForegroundColor Gray
      Write-Host '  - Unclear date changes are never written automatically. Change this later: .\mmu.cmd configure' -ForegroundColor DarkGray
      if (-not $calManual) { Write-Host '  The first time, you see the changes and confirm them after the first sync.' -ForegroundColor DarkGray }
      $calRequested = Read-YesNo 'Turn on automatic updates?' $calAutoWrite
    }
  }
}
$calAutoWrite = $calRequested -and $calManual
$calPayload = [ordered]@{
  enabled               = $wantsCalendar -or $calConnected
  connected             = $calConnected
  manual_write_confirmed = $calManual
  auto_write_authorized = $calAutoWrite
}
# Keep saved calendar choices that setup does not ask about (target, reminder profile, event notifications).
# Without them a re-run fell back to the primary calendar while keeping the write confirmation.
if ($existingJson -and $existingJson.calendar) {
  foreach ($calKey in 'calendar_id','reminder_profile','event_reminders') {
    $calProp = $existingJson.calendar.PSObject.Properties[$calKey]
    if ($calProp -and $null -ne $calProp.Value) {
      # Copy arrays into a plain array: Windows PowerShell 5.1 can serialize a wrapped one as {"value":..., "Count":...}.
      $calPayload[$calKey] = if ($calProp.Value -is [array]) { [object[]]@($calProp.Value | ForEach-Object { $_ }) } else { $calProp.Value }
    }
  }
}
$prefsPayload = [ordered]@{
  version = 2
  clic = [ordered]@{
    attendance     = $useClicAttendance
    class_schedule = $useClicTimetable
    examinations   = $useClicExams
  }
  outlook       = $useOutlook
  teams         = $useTeams
  schedule      = $useSchedule
  fast_check    = $useFastCheck
  calendar_sync = $calAutoWrite
  calendar      = $calPayload
} | ConvertTo-Json -Depth 5
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($prefsPath, $prefsPayload, $utf8NoBom)
if ($wantsCalendar -or $calConnected) {
  # Saved locally only; nothing is written to Google Calendar here. Enter keeps the current choice.
  & $python -I -m mmu_agent.configure --choose-event-reminders
  $results['event-notifications'] = if ($LASTEXITCODE -eq 0) { 'ok' } else { "failed (exit $LASTEXITCODE)" }
}

Write-Step '3/7' 'Opening the dedicated Chrome/Edge window'
Write-Host 'IMPORTANT: Keep this dedicated Chrome/Edge window open (minimized in the background is fine)' -ForegroundColor Yellow
Write-Host 'whenever you use the MCP assistant or background sync. Closing it stops live MMU access.' -ForegroundColor Yellow
$browserParams = @{ CdpPort = $CdpPort }
if ($useClic) { $browserParams['IncludeClic'] = $true }
if ($useOutlook) { $browserParams['IncludeOutlook'] = $true }
if ($useTeams) { $browserParams['IncludeTeams'] = $true }
$browserStep = Invoke-AgentStep -Name 'browser' -Action 'start-browser' -Params $browserParams -Quiet
if ($browserStep.ExitCode -ne 0) {
  if ($browserStep.Output) { $browserStep.Output | Out-Host }
  Stop-Setup 'The dedicated browser did not start.'
}
$browserJsonLine = @($browserStep.Output | ForEach-Object { [string]$_ } | Where-Object { $_ -match '^\{' }) | Select-Object -Last 1
if ($browserJsonLine) {
  try {
    $b = $browserJsonLine | ConvertFrom-Json
    $browserName = if ($b.browser) { ($b.browser -split '/')[0] } else { 'Chrome/Edge' }
    if ($b.warning) { Write-Host $b.warning -ForegroundColor Yellow }
    if ($b.hint) { Write-Host $b.hint -ForegroundColor Yellow }
    if (-not $b.window_visible) {
      Write-Host "Dedicated $browserName visibility could not be confirmed. Check the taskbar before signing in." -ForegroundColor Yellow
    } elseif ($b.status -eq 'already_running') {
      Write-Host "Dedicated $browserName window is already open and ready." -ForegroundColor Green
    } else {
      Write-Host "Dedicated $browserName window opened." -ForegroundColor Green
    }
    $tabs = @()
    if ($b.reused_tabs) { $tabs += @($b.reused_tabs) }
    if ($b.opened_tabs) { $tabs += @($b.opened_tabs) }
    if ($tabs.Count -gt 0) {
      Write-Host ("Tabs ready: {0}" -f ($tabs -join ', ')) -ForegroundColor Gray
    }
    Write-Host 'Isolated local profile — your personal browser bookmarks, history, and passwords stay untouched.' -ForegroundColor Gray
  } catch {
    $browserStep.Output | Out-Host
  }
} else {
  $browserStep.Output | Out-Host
}

Write-Step '4/7' 'Sign in (you do this part)'
Write-Host 'In the dedicated window that just opened (NOT your normal Chrome):'
Write-Host '  1. eBwise tab:  sign in until you see My courses.'
$stepNum = 2
if ($useClic) { Write-Host "  $stepNum. CLiC tab:    sign in until you see the student homepage."; $stepNum++ }
if ($useOutlook) { Write-Host "  $stepNum. Outlook tab: sign in until you see your Inbox."; $stepNum++ }
if ($useTeams) { Write-Host "  $stepNum. Teams tab:   sign in until you see your Teams/Channels."; $stepNum++ }
Write-Host 'Keep exactly one eBwise tab open. Extra CLiC/Outlook/Teams tabs can be closed after sign-in — future syncs open and close them on demand.' -ForegroundColor Gray
[void](Read-Host 'Press Enter when sign-in is complete')
$report = Get-Doctor
$ebCheck = Get-Check $report 'ebwise_tab'
if ($ebCheck -and $ebCheck.status -ne 'ok') { Write-Host "Note: $($ebCheck.detail). $($ebCheck.hint)" -ForegroundColor Yellow }
if ($useClic) {
  $clicCheck = Get-Check $report 'clic_tab'
  if ($clicCheck -and $clicCheck.status -ne 'ok') { Write-Host "Note: $($clicCheck.detail). $($clicCheck.hint)" -ForegroundColor Yellow }
}

Write-Step '5/7' 'Binding your eBwise account (one time)'
$account = Get-Check $report 'account'
if ($account.status -ne 'ok') {
  & $agent enroll -CdpPort $CdpPort
  if ($LASTEXITCODE -ne 0) {
    $results['enroll'] = "failed (exit $LASTEXITCODE)"
    Stop-Setup 'Account binding did not finish (see the message above).'
  }
  $results['enroll'] = 'ok'
} else {
  $results['enroll'] = 'ok (already bound)'
  Write-Host 'An account is already bound.' -ForegroundColor Green
}
$recoveryMarker = Join-Path $runtimeDir 'recovery-required'
$sharedIntent = Join-Path $runtimeDir 'shared-archive-intent.json'
if ((Test-Path -LiteralPath $recoveryMarker -PathType Leaf) -and -not (Test-Path -LiteralPath $sharedIntent -PathType Leaf)) {
  $markerText = ''
  try { $markerText = (Get-Content -LiteralPath $recoveryMarker -Raw -Encoding UTF8).Trim() } catch {}
  if ($markerText -eq 'Dedicated read-only Ego operation in progress or interrupted.') {
    Remove-Item -LiteralPath $recoveryMarker -Force -ErrorAction SilentlyContinue
    Write-Host 'Cleared stale interrupted read-only sync marker.' -ForegroundColor Gray
  }
}
$verifyRes = Invoke-AgentStep -Name 'verify-account' -Action 'verify-account' -Params @{ CdpPort = $CdpPort } -Quiet
if ($verifyRes.ExitCode -ne 0) {
  $verifyOut = ($verifyRes.Output | ForEach-Object { "$_".Trim() } | Where-Object { $_ }) -join ' '
  if ($verifyOut -match 'recovery_required') {
    Stop-Setup "A previous browser operation did not finish cleanly ($recoveryMarker). Inspect the dedicated browser, remove that marker if idle, and run setup again."
  }
  if ($verifyOut) { Write-Host "  $verifyOut" -ForegroundColor DarkGray }
  Stop-Setup 'The browser is not signed in to the bound account. Reload eBwise in the dedicated window and run setup again.'
}

Write-Step '6/7' 'First sync'
Write-Host 'First sync may take several minutes.' -ForegroundColor Gray
Write-Host 'Keep the dedicated browser open.' -ForegroundColor Gray
Write-Host ''

$syncSteps = New-Object System.Collections.Generic.List[object]
$syncSteps.Add([pscustomobject]@{ Key='refresh';   Label='eBwise Refresh';   Action='refresh';      Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$true;  Retry='.\mmu.cmd refresh' })
$syncSteps.Add([pscustomobject]@{ Key='deep-sync'; Label='Course Deep Sync'; Action='deep-sync';    Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$false; Retry='.\mmu.cmd deep-sync' })
if ($useClic)    { $syncSteps.Add([pscustomobject]@{ Key='clic-sync';    Label='CLiC';    Action='clic-sync';    Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$false; Retry='.\mmu.cmd clic-sync' }) }
if ($useOutlook) { $syncSteps.Add([pscustomobject]@{ Key='outlook-sync'; Label='Outlook'; Action='outlook-sync'; Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$false; Retry='.\mmu.cmd outlook-sync' }) }
if ($useTeams)   { $syncSteps.Add([pscustomobject]@{ Key='teams-sync';   Label='Teams';   Action='teams-sync';   Status='Waiting'; Elapsed=[TimeSpan]::Zero; ExitCode=$null; Output=''; Required=$false; Retry='.\mmu.cmd teams-sync' }) }

$interactiveTty = $false
try { $interactiveTty = -not [Console]::IsOutputRedirected } catch {}
$totalWatch = [System.Diagnostics.Stopwatch]::StartNew()
$boardLines = 0
$boardLines = Render-SyncBoard -Steps $syncSteps -TotalElapsed $totalWatch.Elapsed -Interactive $false -LineCount 0

$coreFailed = $false
$portalSteps = @($syncSteps | Where-Object { $_.Action -in 'clic-sync','outlook-sync','teams-sync' })
$parallelPortals = $portalSteps.Count -gt 1 -and $env:MMU_BROWSER_BACKEND -ne 'ego' -and $env:MMU_PARALLEL_PORTALS -ne '0'
foreach ($s in $syncSteps) {
  if ($coreFailed) {
    $s.Status = 'Skipped'
    $results[$s.Key] = 'skipped (refresh failed)'
    $boardLines = Render-SyncBoard -Steps $syncSteps -TotalElapsed $totalWatch.Elapsed -Interactive $interactiveTty -LineCount $boardLines
    continue
  }
  if ($parallelPortals -and $portalSteps -contains $s) { continue }
  $code = Invoke-LiveSyncStep -Step $s -Steps $syncSteps -TotalWatch $totalWatch -Interactive $interactiveTty -BoardLines ([ref]$boardLines)
  if ($code -ne 0) {
    if ($s.Required) {
      $coreFailed = $true
    } else {
      $hasPartialFailure = $true
      $recoveryHints.Add("Retry $($s.Label): $($s.Retry)")
    }
  }
}
if ($parallelPortals -and -not $coreFailed) {
  . (Join-Path $PSScriptRoot 'portal-group.ps1')
  $boardRef = [ref]$boardLines
  $portalResults = Invoke-PortalGroup -Actions $portalSteps.Action -AgentPath $agent -ShellPath $psExe -Port $CdpPort -ProgressCallback {
    param($running, $done)
    foreach ($step in $portalSteps) {
      if ($running.ContainsKey($step.Action)) {
        $step.Status = 'Running'
        $step.Elapsed = $running[$step.Action].Watch.Elapsed
      } else {
        $result = $done[$step.Action]
        $step.Elapsed = $result.elapsed
        $step.ExitCode = $result.exit_code
        $step.Status = if ($step.ExitCode -eq 0) { 'Completed' } else { 'Failed' }
      }
    }
    if ($interactiveTty -or -not $running.Count) {
      $boardRef.Value = Render-SyncBoard -Steps $syncSteps -TotalElapsed $totalWatch.Elapsed -Interactive $interactiveTty -LineCount $boardRef.Value
    }
  }
  foreach ($step in $portalSteps) {
    $firstFail = $portalResults[$step.Action].parsed
    $needsPerson = $firstFail -and $firstFail.error -and ("$($firstFail.error)" -like '*login_required' -or "$($firstFail.error)" -eq 'module_disabled')
    if ($portalResults[$step.Action].exit_code -ne 0 -and -not $needsPerson) {
      # Portals right after sign-in can still be loading while three syncs share the browser.
      # One quiet retry on its own usually succeeds, as a manual re-run does.
      $step.Status = 'Waiting'
      $null = Invoke-LiveSyncStep -Step $step -Steps $syncSteps -TotalWatch $totalWatch -Interactive $interactiveTty -BoardLines ([ref]$boardLines)
      $portalResults[$step.Action] = @{ exit_code = $step.ExitCode; parsed = $null; elapsed = $step.Elapsed }
      if ($step.ExitCode -ne 0 -and $step.Output) {
        foreach ($line in ("$($step.Output)" -split "`r?`n")) {
          $t = $line.Trim()
          if ($t.StartsWith('{') -and $t.EndsWith('}')) { try { $portalResults[$step.Action].parsed = $t | ConvertFrom-Json } catch {} }
        }
      }
    }
    if ($portalResults[$step.Action].exit_code -eq 0) {
      $results[$step.Key] = "ok ($(Format-Elapsed $step.Elapsed))"
    } else {
      $parsedFail = $portalResults[$step.Action].parsed
      $why = if ($parsedFail -and $parsedFail.error) { [string]$parsedFail.error } else { "exit $($step.ExitCode)" }
      $results[$step.Key] = "failed ($why)"
      $hasPartialFailure = $true
      $recoveryHints.Add("Retry $($step.Label): $($step.Retry)")
    }
  }
}
$totalWatch.Stop()

if ($coreFailed) {
  $refreshStep = $syncSteps | Where-Object { $_.Key -eq 'refresh' } | Select-Object -First 1
  if ($refreshStep -and $refreshStep.Output) { Write-Host $refreshStep.Output -ForegroundColor DarkGray }
  Stop-Setup 'eBwise Refresh failed. Sign in to eBwise in the dedicated browser and run setup again.'
}

if ($calConnected -and $calRequested -and $syncSteps[1].ExitCode -ne 0) {
  $results['calendar-sync'] = 'skipped (deep-sync failed)'
} elseif ($calConnected -and $calRequested -and -not $calManual) {
  Write-Host ''
  Write-Host 'First Google Calendar sync. Saying no leaves automatic updates off.' -ForegroundColor Cyan
  $prevAutoAnswer = $env:MMU_CALENDAR_AUTO_ANSWER
  $env:MMU_CALENDAR_AUTO_ANSWER = 'y'
  try {
    & $agent calendar-sync
    $calExit = $LASTEXITCODE
  } finally {
    if ($null -eq $prevAutoAnswer) { Remove-Item Env:\MMU_CALENDAR_AUTO_ANSWER -ErrorAction SilentlyContinue } else { $env:MMU_CALENDAR_AUTO_ANSWER = $prevAutoAnswer }
  }
  $results['calendar-sync'] = if ($calExit -eq 0) { 'ok' } else { "failed (exit $calExit)" }
  $savedCalendar = (Get-Content -LiteralPath $prefsPath -Raw -Encoding UTF8 | ConvertFrom-Json).calendar
  $calAutoWrite = ($calExit -eq 0) -and $savedCalendar.manual_write_confirmed -and $savedCalendar.auto_write_authorized
  if (-not $calAutoWrite) { Write-Host 'Automatic updates remain off. Run .\mmu.cmd calendar-sync to review later.' }
} elseif ($calConnected -and $calAutoWrite) {
  Write-Host ''
  Write-Host 'Auto-syncing new/updated events to Google Calendar (skipped if review_required)...' -ForegroundColor Cyan
  $prevSchedEnv = $env:MMU_SCHEDULED_RUN
  $env:MMU_SCHEDULED_RUN = '1'
  try {
    $calStep = Invoke-AgentStep -Name 'calendar-sync' -Action 'calendar-sync' -Params @{} -Quiet
  } finally {
    if ($null -eq $prevSchedEnv) { Remove-Item Env:\MMU_SCHEDULED_RUN -ErrorAction SilentlyContinue } else { $env:MMU_SCHEDULED_RUN = $prevSchedEnv }
  }
  if ($calStep.ExitCode -eq 0) {
    Write-Host '  Google Calendar synced.' -ForegroundColor Green
  } else {
    Write-Host '  Google Calendar was not updated (something needs your review). Run .\mmu.cmd calendar-sync to see it.' -ForegroundColor Yellow
  }
}

if ($useSchedule) {
  Write-Host ''
  Write-Host $(if ($useFastCheck) { 'Installing two-tier background sync (15m HTTP fast-check + 09:00 & 21:00 full sync)...' } else { 'Installing daily background sync (09:00 & 21:00)...' }) -ForegroundColor Cyan
  $schedParams = @{
    IncludeOutlook = $useOutlook
    IncludeTeams   = $useTeams
    SkipCalendar   = (-not $calAutoWrite)
    FastCheck      = $useFastCheck
    ReplaceOptions = $true
  }
  $schedRes = Invoke-AgentStep -Name 'schedule' -Action 'schedule' -Params $schedParams -Quiet
  if ($schedRes.ExitCode -ne 0) {
    foreach ($line in $schedRes.Output) {
      if ("$line".Trim()) { Write-Host "  $line" -ForegroundColor DarkGray }
    }
    $hasPartialFailure = $true
    $recoveryHints.Add('Retry daily background sync setup: .\mmu.cmd schedule')
  } else {
    $schedJsonLine = $schedRes.Output | ForEach-Object { "$_".Trim() } | Where-Object { $_ -match '^\{.*\}$' } | Select-Object -Last 1
    $schedInfo = $null
    if ($schedJsonLine) {
      try { $schedInfo = $schedJsonLine | ConvertFrom-Json } catch {}
    }
    if ($schedInfo) {
      Write-Host '  Background sync scheduled (daily at 09:00 and 21:00).' -ForegroundColor Green
      if ($schedInfo.next_run_time) {
        $nextRunText = "$($schedInfo.next_run_time)"
        try {
          $dt = [datetimeoffset]::Parse($nextRunText)
          $nextRunText = $dt.ToString('yyyy-MM-dd HH:mm')
        } catch {}
        Write-Host "  Next run: $nextRunText" -ForegroundColor Gray
      }
      Write-Host '  Runs locally via Windows Task Scheduler (keep the dedicated browser open or minimized).' -ForegroundColor DarkGray
    } else {
      foreach ($line in $schedRes.Output) {
        if ("$line".Trim()) { Write-Host "  $line" -ForegroundColor Gray }
      }
    }
  }
}

$calAutoScheduled = $calAutoWrite -and $useSchedule -and ($results['schedule'] -like 'ok*')
if ($calAutoScheduled -and $results['calendar-sync'] -eq 'ok') {
  $results['calendar-sync'] = 'ok (auto 09:00 & 21:00)'
}

Write-Step '7/7' 'Summary'
foreach ($key in $results.Keys) {
  $val = $results[$key]
  $color = if ($val -like 'ok*') { 'Green' } elseif ($val -like 'failed*') { 'Red' } else { 'Yellow' }
  Write-Host ('  {0,-16} {1}' -f $key, $val) -ForegroundColor $color
}
Write-Host ''
& $python -I -m mmu_agent.doctor --cdp-url "http://127.0.0.1:$CdpPort"

if ($hasPartialFailure) {
  Write-Host ''
  Write-Host 'Setup finished with partial success — some optional steps failed:' -ForegroundColor Yellow
  foreach ($hint in $recoveryHints) {
    Write-Host "  -> $hint" -ForegroundColor Yellow
  }
}

Write-Host ''
Write-Host 'Next steps:' -ForegroundColor Cyan
# Calendar status goes first when the student still has to act, so it is not lost below the MCP block.
$calLines = @()
$calColor = 'Yellow'
if ($results['calendar-sync'] -eq 'skipped (deep-sync failed)' -and $results['calendar-auth'] -like 'ok*') {
  $calLines = @('Google Calendar is NOT synced yet. After retrying deep-sync, run:',
                '   1. .\mmu.cmd deep-sync',
                '   2. .\mmu.cmd calendar-sync')
} elseif ($calAutoScheduled -and $results['calendar-sync'] -like 'ok*') {
  $calLines = @('Google Calendar: auto-sync is ON (synced now, then daily at 09:00 & 21:00). Nothing to do.')
  $calColor = 'Green'
} elseif ($calAutoWrite -and $results['calendar-sync'] -like 'ok*') {
  $calLines = @('Google Calendar synced now, but it will not update by itself without background sync.',
                'Turn on background sync: .\mmu.cmd schedule -RunNow')
} elseif ($calConnected -and $results['calendar-sync'] -like 'failed*') {
  $calLines = @('Google Calendar was NOT updated. See what needs review: .\mmu.cmd calendar-sync')
} elseif ($calConnected -and -not $calAutoWrite) {
  $calLines = @('Google Calendar is connected, but auto-sync is OFF.',
                'Turn it on: .\mmu.cmd configure   (or sync once now: .\mmu.cmd calendar-sync)')
} elseif ($wantsCalendar) {
  $calLines = @('Google Calendar is NOT connected yet. Connect and sync with one command: .\mmu.cmd calendar-sync')
} else {
  $calLines = @('Optional: put deadlines in Google Calendar: .\mmu.cmd configure   (or export a file: .\mmu.cmd export-ics)')
  $calColor = 'Gray'
}
$calFirst = $calColor -eq 'Yellow'
$stepNo = 1
$writeCalendarStep = {
  Write-Host ("  {0}. {1}" -f $stepNo, $calLines[0]) -ForegroundColor $calColor
  foreach ($extra in ($calLines | Select-Object -Skip 1)) { Write-Host "     $extra" -ForegroundColor $calColor }
  $stepNo++
}
if ($calFirst) { . $writeCalendarStep }
Write-Host "  $stepNo. Connect your AI assistant (Antigravity, Claude Code, Codex, Kiro, Cursor):"
Write-Host '     See .mcp.json.example / config.example.toml and point command to:'
Write-Host "       $python"
Write-Host '     Then ask: "What is due this week?"'
$stepNo++
if (-not $calFirst) { . $writeCalendarStep }
Write-Host "  $stepNo. Change modules any time without re-running setup: .\mmu.cmd configure"
$stepNo++
if (-not $useSchedule) {
  Write-Host "  $stepNo. Optional daily background sync (09:00 & 21:00): .\mmu.cmd schedule -RunNow"
}
Write-Host ''
Write-Host 'IMPORTANT: Keep this dedicated Chrome/Edge window open (minimized in the background is fine)' -ForegroundColor Yellow
Write-Host 'whenever you use the MCP assistant or daily background sync (.\mmu.cmd schedule) — if closed, the MCP cannot run.' -ForegroundColor Yellow
Write-Host 'You can close extra CLiC/Outlook/Teams tabs after sign-in; future syncs open and close them on demand.' -ForegroundColor Gray

if ($hasPartialFailure) { exit 1 }
exit 0
