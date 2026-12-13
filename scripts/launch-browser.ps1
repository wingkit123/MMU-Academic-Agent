param(
  [ValidateSet('auto','chrome','edge')]
  [string]$PreferredBrowser = 'auto',
  [ValidateRange(1024,65535)]
  [int]$Port = 9224,
  [string]$ProfileDir = (Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\browser-profile'),
  [switch]$IncludeClic,
  [switch]$IncludeOutlook,
  [switch]$IncludeTeams,
  [switch]$Status
)

$ErrorActionPreference = 'Stop'
$cdpUrl = "http://127.0.0.1:$Port"

function Test-CdpReady {
  param([string]$Endpoint)
  try {
    $resp = Invoke-RestMethod -Uri "$Endpoint/json/version" -TimeoutSec 2 -ErrorAction Stop
    return $resp
  } catch {
    return $null
  }
}

$existing = Test-CdpReady -Endpoint $cdpUrl
if ($Status) {
  if ($existing) {
    Write-Output (@{
      status = 'ready'
      cdp_url = $cdpUrl
      browser = $existing.Browser
      profile_dir = $ProfileDir
    } | ConvertTo-Json -Compress)
    exit 0
  }
  Write-Output (@{
    status = 'not_running'
    cdp_url = $cdpUrl
    profile_dir = $ProfileDir
  } | ConvertTo-Json -Compress)
  exit 1
}

if ($existing) {
  Write-Output (@{
    status = 'already_running'
    cdp_url = $cdpUrl
    browser = $existing.Browser
    profile_dir = $ProfileDir
  } | ConvertTo-Json -Compress)
  exit 0
}

$chromeCandidates = @(
  (Join-Path $env:ProgramFiles 'Google\Chrome\Application\chrome.exe'),
  $(if (${env:ProgramFiles(x86)}) { Join-Path ${env:ProgramFiles(x86)} 'Google\Chrome\Application\chrome.exe' }),
  (Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe')
)
$edgeCandidates = @(
  $(if (${env:ProgramFiles(x86)}) { Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe' }),
  (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe')
)

$candidates = switch ($PreferredBrowser) {
  'chrome' { $chromeCandidates }
  'edge' { $edgeCandidates }
  default { $chromeCandidates + $edgeCandidates }
}

$exe = $candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -First 1
if (-not $exe) {
  throw "No compatible Google Chrome or Microsoft Edge binary found (PreferredBrowser=$PreferredBrowser)."
}

New-Item -ItemType Directory -Path $ProfileDir -Force | Out-Null

$argList = @(
  "--remote-debugging-port=$Port",
  '--remote-debugging-address=127.0.0.1',
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-extensions',
  '--disable-background-networking',
  '--disable-sync',
  '--mute-audio',
  "--user-data-dir=`"$ProfileDir`"",
  'https://ebwise.mmu.edu.my'
)
if ($IncludeClic) {
  $argList += 'https://clic.mmu.edu.my'
}
if ($IncludeOutlook) {
  $argList += 'https://outlook.office.com/mail/'
}
if ($IncludeTeams) {
  $argList += 'https://teams.cloud.microsoft/'
}

Start-Process -FilePath $exe -ArgumentList $argList | Out-Null

$ready = $null
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Milliseconds 300
  $ready = Test-CdpReady -Endpoint $cdpUrl
  if ($ready) { break }
}

Write-Output (@{
  status = if ($ready) { 'started' } else { 'starting' }
  browser_exe = $exe
  browser = if ($ready) { $ready.Browser } else { $null }
  cdp_url = $cdpUrl
  profile_dir = $ProfileDir
} | ConvertTo-Json -Compress)
exit 0
