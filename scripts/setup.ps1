param(
  [ValidateRange(1024,65535)]
  [int]$CdpPort = 9224
)
# First-time setup: checks, dedicated browser, sign-in, account binding, first sync, summary.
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

Write-Step '1/6' 'Checking this computer'
$report = Get-Doctor
foreach ($name in 'python','node','browser','app_data','dpapi') {
  $check = Get-Check $report $name
  if ($check -and $check.status -eq 'fail') { Stop-Setup "$($check.detail). $($check.hint)" }
}
$results['checks'] = 'ok'
Write-Host 'Python, Node.js driver, Chrome/Edge, app data folder and DPAPI are ready.'

Write-Step '2/6' 'Opening the dedicated Chrome/Edge window'
$window = Get-Check $report 'dedicated_window'
if ($window.status -ne 'ok') {
  if ((Invoke-AgentStep 'browser' @('start-browser', '-CdpPort', "$CdpPort")) -ne 0) { Stop-Setup 'The dedicated browser did not start.' }
} else {
  $results['browser'] = 'ok (already running)'
  Write-Host 'Already running.'
}

Write-Step '3/6' 'Sign in (you do this part)'
Write-Host 'In the dedicated window that just opened (NOT your normal Chrome):'
Write-Host '  1. eBwise tab: sign in until you see My courses.'
Write-Host '  2. CLIC tab:   sign in until you see the student homepage.'
Write-Host 'Keep exactly one eBwise tab and one CLIC tab open (CLIC links may open extra tabs; close extras).'
[void](Read-Host 'Press Enter when both are signed in')
$report = Get-Doctor
foreach ($name in 'ebwise_tab','clic_tab') {
  $check = Get-Check $report $name
  if ($check.status -ne 'ok') { Write-Host "Note: $($check.detail). $($check.hint)" -ForegroundColor Yellow }
}

Write-Step '4/6' 'Binding your eBwise account (one time)'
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

Write-Step '5/6' 'First sync'
if ((Invoke-AgentStep 'refresh' @('refresh', '-CdpPort', "$CdpPort")) -ne 0) { Stop-Setup 'refresh failed (see the JSON above for the error code).' }
[void](Invoke-AgentStep 'deep-sync' @('deep-sync', '-CdpPort', "$CdpPort"))
[void](Invoke-AgentStep 'clic-sync' @('clic-sync', '-CdpPort', "$CdpPort"))
if ($results['clic-sync'] -ne 'ok') {
  Write-Host 'CLIC logs out after a few idle minutes. Sign in to CLIC again, then run: mmu.cmd clic-sync' -ForegroundColor Yellow
}

Write-Step '6/6' 'Summary'
foreach ($key in $results.Keys) { Write-Host ('  {0,-15} {1}' -f $key, $results[$key]) }
& $python -I -m mmu_agent.doctor --cdp-url "http://127.0.0.1:$CdpPort"
Write-Host ''
Write-Host 'Next steps:'
Write-Host '  1. Connect your AI assistant (Antigravity, Claude Code, Codex, Kiro, Cursor):'
Write-Host '     See .mcp.json.example / config.example.toml and point command to:'
Write-Host "       $python"
Write-Host '     Then ask: "What is due this week?"'
Write-Host '  2. Optional calendar sync: .\mmu.cmd export-ics  OR  .\mmu.cmd calendar-sync -Preview'
Write-Host '  3. Optional daily background sync (09:00 & 21:00): .\mmu.cmd schedule -RunNow'
Write-Host ''
Write-Host 'Browser tip: keep the dedicated window open (minimized in the background is fine) if you enable'
Write-Host 'daily background sync (.\mmu.cmd schedule). If you only sync manually, you can close it when done.'
exit 0
