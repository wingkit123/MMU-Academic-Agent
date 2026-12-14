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

function Get-CdpTargets {
  param([string]$Endpoint)
  try {
    $list = Invoke-RestMethod -Uri "$Endpoint/json/list" -TimeoutSec 2 -ErrorAction Stop
    return @($list | Where-Object { $_.type -eq 'page' })
  } catch {
    return @()
  }
}

function Open-CdpTab {
  param([string]$Endpoint, [string]$Url)
  $encoded = [Uri]::EscapeDataString($Url)
  $targetUri = "$Endpoint/json/new?$encoded"
  try {
    Invoke-RestMethod -Method Put -Uri $targetUri -TimeoutSec 3 -ErrorAction Stop | Out-Null
    return $true
  } catch {
    try {
      Invoke-RestMethod -Method Get -Uri $targetUri -TimeoutSec 3 -ErrorAction Stop | Out-Null
      return $true
    } catch {
      return $false
    }
  }
}

function Get-OriginHost {
  param([string]$Url)
  try {
    $u = [Uri]$Url
    if ($u.Scheme -in @('http','https') -and $u.Host) {
      return ($u.Scheme.ToLowerInvariant() + '://' + $u.Host.ToLowerInvariant())
    }
  } catch {}
  return ''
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
  $desired = @(
    @{ name = 'ebwise'; url = 'https://ebwise.mmu.edu.my'; origins = @('https://ebwise.mmu.edu.my') }
  )
  if ($IncludeClic) {
    $desired += @{ name = 'clic'; url = 'https://clic.mmu.edu.my'; origins = @('https://clic.mmu.edu.my') }
  }
  if ($IncludeOutlook) {
    $desired += @{ name = 'outlook'; url = 'https://outlook.office.com/mail/'; origins = @('https://outlook.office.com', 'https://outlook.cloud.microsoft') }
  }
  if ($IncludeTeams) {
    $desired += @{ name = 'teams'; url = 'https://teams.cloud.microsoft/'; origins = @('https://teams.cloud.microsoft', 'https://teams.microsoft.com') }
  }

  $targets = Get-CdpTargets -Endpoint $cdpUrl
  $openOrigins = @($targets | ForEach-Object { Get-OriginHost -Url ([string]$_.url) })
  $ebwiseCount = @($openOrigins | Where-Object { $_ -eq 'https://ebwise.mmu.edu.my' }).Count
  $openedTabs = @()
  $reusedTabs = @()

  foreach ($svc in $desired) {
    $matched = $false
    foreach ($o in $svc.origins) {
      if ($openOrigins -contains $o) { $matched = $true; break }
    }
    if ($matched) {
      $reusedTabs += $svc.name
    } else {
      if (Open-CdpTab -Endpoint $cdpUrl -Url $svc.url) {
        $openedTabs += $svc.name
        if ($svc.name -eq 'ebwise') { $ebwiseCount += 1 }
      }
    }
  }

  $payload = [ordered]@{
    status = 'already_running'
    cdp_url = $cdpUrl
    browser = $existing.Browser
    profile_dir = $ProfileDir
    reused_tabs = $reusedTabs
    opened_tabs = $openedTabs
    ebwise_tab_count = $ebwiseCount
  }
  if ($ebwiseCount -gt 1) {
    $payload['warning'] = "Multiple eBwise tabs ($ebwiseCount) are open in the dedicated window. Close extra eBwise tabs so exactly one stays open."
  }
  Write-Output ($payload | ConvertTo-Json -Compress)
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
