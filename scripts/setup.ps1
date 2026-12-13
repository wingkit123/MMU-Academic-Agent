param(
  [ValidateRange(1024,65535)]
  [int]$CdpPort = 9224
)
# First-time setup: checks, feature selection, dedicated browser, sign-in, account binding, first sync, summary.
# Works in Windows PowerShell 5.1 and PowerShell 7. Run it from a normal PowerShell window:
#   & 'D:\path\to\MMU-Academic-Agent\mmu.cmd' setup
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$agent = Join-Path $PSScriptRoot 'agent.ps1'
$python = Join-Path $repo '.venv\Scripts\python.exe'
$results = [ordered]@{}

function Write-Step([string]$Number, [string]$Text) {
  Write-Host ''
  Write-Host "== Step $Number $Text" -ForegroundColor Cyan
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

function Invoke-AgentStep([string]$Name, [string[]]$Arguments) {
  # Out-Host keeps the step's own output on screen and out of this function's return value.
  & $agent @Arguments | Out-Host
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

Set-Location -LiteralPath $repo
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
  Stop-Setup "Python environment missing. In $repo run: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -e "".[test,html,pdf]""; npm install --omit=dev"
}

Write-Step '1/7' 'Checking this computer'
$report = Get-Doctor
foreach ($name in 'python','node','browser','app_data','dpapi') {
  $check = Get-Check $report $name
  if ($check -and $check.status -eq 'fail') { Stop-Setup "$($check.detail). $($check.hint)" }
}
$results['checks'] = 'ok'
Write-Host 'Python, Node.js driver, Chrome/Edge, app data folder and DPAPI are ready.'

Write-Step '2/7' 'Choose modules (Default: all enabled)'
Write-Host 'Default setup enables all modules below:'
Write-Host '  [1] eBwise (Required)         - Courses, assignments, deadlines, slides, forums'
Write-Host '  [2] CLIC: Attendance          - Course attendance % & at-risk warnings'
Write-Host '  [3] CLIC: Class Timetable     - Weekly class schedule (skip if you track timetable in Notion/elsewhere)'
Write-Host '  [4] CLIC: Exam Timetable      - Final exam dates & venues'
Write-Host '  [5] Outlook Web               - MMU student email notices (skip if you check email yourself)'
Write-Host '  [6] Microsoft Teams Web       - Class channels/assignments (skip if lecturers only use eBwise)'
Write-Host '  [7] Daily Background Sync     - Auto-sync twice a day (09:00 & 21:00)'
Write-Host '  [8] Google Calendar Sync      - Write deadlines & notices to Google Calendar'
Write-Host ''

$useAllDefaults = Read-YesNo 'Use default (enable all)?' $true
$disabledIds = @{}
if (-not $useAllDefaults) {
  $rawDisable = Read-Host 'Enter numbers to DISABLE (comma-separated, e.g. 3,5,6), or press Enter to keep all'
  foreach ($token in ($rawDisable -split '[,;\s]+')) {
    $trimmed = $token.Trim()
    if ($trimmed -match '^[2-8]$') {
      $disabledIds[[int]$trimmed] = $true
    }
  }
}

$useClicAttendance = -not $disabledIds.ContainsKey(2)
$useClicTimetable  = -not $disabledIds.ContainsKey(3)
$useClicExams      = -not $disabledIds.ContainsKey(4)
$useClic           = $useClicAttendance -or $useClicTimetable -or $useClicExams
$useOutlook        = -not $disabledIds.ContainsKey(5)
$useTeams          = -not $disabledIds.ContainsKey(6)
$useSchedule       = -not $disabledIds.ContainsKey(7)
$useCalendar       = $useSchedule -and (-not $disabledIds.ContainsKey(8))

$runtimeDir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
$prefsPayload = [ordered]@{
  clic = [ordered]@{
    attendance     = $useClicAttendance
    class_schedule = $useClicTimetable
    examinations   = $useClicExams
  }
  outlook       = $useOutlook
  teams         = $useTeams
  schedule      = $useSchedule
  calendar_sync = $useCalendar
} | ConvertTo-Json -Depth 4
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $runtimeDir 'user-preferences.json'), $prefsPayload, $utf8NoBom)

Write-Host ('Selected: eBwise=ON, CLIC(att={0}, timetable={1}, exams={2}), Outlook={3}, Teams={4}, Schedule={5}, Calendar={6}' -f `
  $useClicAttendance, $useClicTimetable, $useClicExams, $useOutlook, $useTeams, $useSchedule, $useCalendar) -ForegroundColor Gray

Write-Step '3/7' 'Opening the dedicated Chrome/Edge window'
Write-Host 'IMPORTANT: Keep this dedicated Chrome/Edge window open (minimized in the background is fine)' -ForegroundColor Yellow
Write-Host 'whenever you use the MCP assistant or background sync. Closing it stops live MMU access.' -ForegroundColor Yellow
$window = Get-Check $report 'dedicated_window'
if ($window.status -ne 'ok') {
  $browserArgs = @('start-browser', '-CdpPort', "$CdpPort")
  if ($useClic) { $browserArgs += '-IncludeClic' }
  if ($useOutlook) { $browserArgs += '-IncludeOutlook' }
  if ($useTeams) { $browserArgs += '-IncludeTeams' }
  if ((Invoke-AgentStep 'browser' $browserArgs) -ne 0) { Stop-Setup 'The dedicated browser did not start.' }
} else {
  $results['browser'] = 'ok (already running)'
  Write-Host 'Already running.'
}

Write-Step '4/7' 'Sign in (you do this part)'
Write-Host 'In the dedicated window that just opened (NOT your normal Chrome):'
Write-Host '  1. eBwise tab: sign in until you see My courses.'
$stepNum = 2
if ($useClic) { Write-Host "  $stepNum. CLIC tab:   sign in until you see the student homepage."; $stepNum++ }
if ($useOutlook) { Write-Host "  $stepNum. Outlook tab: sign in until you see your Inbox."; $stepNum++ }
if ($useTeams) { Write-Host "  $stepNum. Teams tab:   sign in until you see your Teams/Channels."; $stepNum++ }
Write-Host 'Keep exactly one eBwise tab open. Extra CLIC/Outlook/Teams tabs can be closed after sign-in — future syncs open and close them on demand to save memory.' -ForegroundColor Gray
[void](Read-Host 'Press Enter when sign-in is complete')
$report = Get-Doctor
foreach ($name in 'ebwise_tab') {
  $check = Get-Check $report $name
  if ($check -and $check.status -ne 'ok') { Write-Host "Note: $($check.detail). $($check.hint)" -ForegroundColor Yellow }
}
if ($useClic) {
  $check = Get-Check $report 'clic_tab'
  if ($check -and $check.status -ne 'ok') { Write-Host "Note: $($check.detail). $($check.hint)" -ForegroundColor Yellow }
}

Write-Step '5/7' 'Binding your eBwise account (one time)'
$account = Get-Check $report 'account'
if ($account.status -ne 'ok') {
  # Interactive: run directly on the console so the input prompt shows immediately.
  & $agent enroll -CdpPort $CdpPort
  if ($LASTEXITCODE -ne 0) { $results['enroll'] = "failed (exit $LASTEXITCODE)"; Stop-Setup 'Account binding did not finish (see the message above).' }
  $results['enroll'] = 'ok'
} else {
  $results['enroll'] = 'ok (already bound)'
  Write-Host 'An account is already bound.'
}
if ((Invoke-AgentStep 'verify-account' @('verify-account', '-CdpPort', "$CdpPort")) -ne 0) {
  Stop-Setup 'The browser is not signed in to the bound account. Reload eBwise in the dedicated window and run setup again.'
}

Write-Step '6/7' 'First sync'
if ((Invoke-AgentStep 'refresh' @('refresh', '-CdpPort', "$CdpPort")) -ne 0) { Stop-Setup 'refresh failed (see the JSON above for the error code).' }
[void](Invoke-AgentStep 'deep-sync' @('deep-sync', '-CdpPort', "$CdpPort"))
if ($useClic) {
  [void](Invoke-AgentStep 'clic-sync' @('clic-sync', '-CdpPort', "$CdpPort"))
  if ($results['clic-sync'] -ne 'ok') {
    Write-Host 'CLIC logs out after a few idle minutes. Sign in to CLIC again, then run: .\mmu.cmd clic-sync' -ForegroundColor Yellow
  }
}
if ($useOutlook) {
  [void](Invoke-AgentStep 'outlook-sync' @('outlook-sync', '-CdpPort', "$CdpPort"))
}
if ($useTeams) {
  [void](Invoke-AgentStep 'teams-sync' @('teams-sync', '-CdpPort', "$CdpPort"))
}
if ($useSchedule) {
  $schedArgs = @(
    'schedule',
    "-IncludeOutlook:$useOutlook",
    "-IncludeTeams:$useTeams",
    "-SkipCalendar:$(-not $useCalendar)"
  )
  [void](Invoke-AgentStep 'schedule' $schedArgs)
}

Write-Step '7/7' 'Summary'
foreach ($key in $results.Keys) { Write-Host ('  {0,-15} {1}' -f $key, $results[$key]) }
& $python -I -m mmu_agent.doctor --cdp-url "http://127.0.0.1:$CdpPort"
Write-Host ''
Write-Host 'Next steps:'
Write-Host '  1. Connect your AI assistant (Antigravity, Claude Code, Codex, Kiro, Cursor):'
Write-Host '     See .mcp.json.example / config.example.toml and point command to:'
Write-Host "       $python"
Write-Host '     Then ask: "What is due this week?"'
if (-not $useCalendar) {
  Write-Host '  2. Optional calendar sync: .\mmu.cmd export-ics  OR  .\mmu.cmd calendar-sync -Preview'
} else {
  Write-Host '  2. Connect Google Calendar if not done yet: .\mmu.cmd calendar-auth'
}
if (-not $useSchedule) {
  Write-Host '  3. Optional daily background sync (09:00 & 21:00): .\mmu.cmd schedule -RunNow'
}
Write-Host ''
Write-Host 'IMPORTANT: Keep this dedicated Chrome/Edge window open (minimized in the background is fine)' -ForegroundColor Yellow
Write-Host 'whenever you use the MCP assistant or daily background sync (.\mmu.cmd schedule) — if closed, the MCP cannot run.' -ForegroundColor Yellow
Write-Host 'You can close extra CLIC/Outlook/Teams tabs after sign-in; future syncs open and close them on demand.' -ForegroundColor Gray
exit 0
