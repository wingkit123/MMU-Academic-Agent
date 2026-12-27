param(
  [ValidateSet('auto','chrome','edge')]
  [string]$PreferredBrowser = 'auto',
  [ValidateRange(1024,65535)]
  [int]$Port = 9224,
  [string]$ProfileDir = (Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\browser-profile'),
  [switch]$IncludeClic,
  [switch]$IncludeOutlook = $true,
  [switch]$NoOutlook,
  [switch]$IncludeTeams = $true,
  [switch]$NoTeams,
  [switch]$Status
)

$ErrorActionPreference = 'Stop'
$cdpUrl = "http://127.0.0.1:$Port"
$openOutlook = [bool]$IncludeOutlook -and -not [bool]$NoOutlook
$openTeams = [bool]$IncludeTeams -and -not [bool]$NoTeams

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

function Test-EbwiseSsoPendingUrl {
  # A Microsoft sign-in page that returns to eBwise's Microsoft 365 (OIDC) callback counts as the eBwise tab,
  # so no second eBwise sign-in tab is opened while the user finishes signing in there.
  param([string]$Url)
  try {
    $u = [Uri]$Url
    if ($u.Scheme -ne 'https' -or $u.UserInfo -or -not $u.IsDefaultPort -or
        $u.Host.ToLowerInvariant() -notin @('login.microsoftonline.com', 'login.microsoft.com')) { return $false }
    $found = @([regex]::Matches($u.Query, '(?:^|[?&])redirect_uri=([^&]*)'))
    if ($found.Count -ne 1) { return $false }
    $redirect = [Uri]::UnescapeDataString($found[0].Groups[1].Value.Replace('+', ' '))
    return $redirect.StartsWith('https://ebwise.mmu.edu.my/auth/oidc/', [StringComparison]::Ordinal)
  } catch {}
  return $false
}

function Test-PackagedTerminal {
  foreach ($name in @('ANTIGRAVITY_APP_DATA_DIR', 'ANTIGRAVITY_SESSION_ID', 'ELECTRON_RUN_AS_NODE', 'VSCODE_PID', 'CURSOR_TRACE_ID')) {
    if ([Environment]::GetEnvironmentVariable($name)) { return $true }
  }
  if ($env:TERM_PROGRAM -and $env:TERM_PROGRAM -match 'vscode|cursor|antigravity|electron') { return $true }
  return $false
}

function Show-DedicatedBrowserWindow {
  param([string]$BrowserExe, [int]$LaunchedPid = 0)
  try {
    if (-not ('MmuWin32Window' -as [type])) {
      Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class MmuWin32Window {
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
}
'@ -ErrorAction Stop
    }
    # Never activate another Chrome/Edge profile when the launched PID cannot be verified.
    if ($LaunchedPid -le 0 -or -not $BrowserExe) { return $false }
    $process = Get-Process -Id $LaunchedPid -ErrorAction Stop
    if ($process.Path -ne $BrowserExe) { return $false }
    $hwnd = $process.MainWindowHandle
    if ($hwnd -eq [IntPtr]::Zero) { return $false }
    [void][MmuWin32Window]::ShowWindowAsync($hwnd, 9)
    [void][MmuWin32Window]::SetForegroundWindow($hwnd)
    return [MmuWin32Window]::IsWindowVisible($hwnd) -and -not [MmuWin32Window]::IsIconic($hwnd)
  } catch {
    return $false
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
  $desired = @(
    @{ name = 'ebwise'; url = 'https://ebwise.mmu.edu.my'; origins = @('https://ebwise.mmu.edu.my') }
  )
  if ($IncludeClic) {
    $desired += @{ name = 'clic'; url = 'https://clic.mmu.edu.my'; origins = @('https://clic.mmu.edu.my') }
  }
  if ($openOutlook) {
    $desired += @{ name = 'outlook'; url = 'https://outlook.office.com/mail/'; origins = @('https://outlook.office.com', 'https://outlook.cloud.microsoft') }
  }
  if ($openTeams) {
    $desired += @{ name = 'teams'; url = 'https://teams.cloud.microsoft/'; origins = @('https://teams.cloud.microsoft', 'https://teams.microsoft.com') }
  }

  $targets = Get-CdpTargets -Endpoint $cdpUrl
  $openOrigins = @($targets | ForEach-Object { Get-OriginHost -Url ([string]$_.url) })
  $ebwiseCount = @($openOrigins | Where-Object { $_ -eq 'https://ebwise.mmu.edu.my' }).Count
  if (@($targets | Where-Object { Test-EbwiseSsoPendingUrl -Url ([string]$_.url) }).Count) {
    $openOrigins += 'https://ebwise.mmu.edu.my'
  }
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

  $windowVisible = $null
  $inPackaged = Test-PackagedTerminal
  $payload = [ordered]@{
    status = 'already_running'
    cdp_url = $cdpUrl
    browser = $existing.Browser
    profile_dir = $ProfileDir
    reused_tabs = $reusedTabs
    opened_tabs = $openedTabs
    ebwise_tab_count = $ebwiseCount
    window_visible = $windowVisible
  }
  if ($ebwiseCount -gt 1) {
    $payload['warning'] = "Multiple eBwise tabs ($ebwiseCount) are open in the dedicated window. Close extra eBwise tabs so exactly one stays open."
  }
  if (-not $windowVisible -or $inPackaged) {
    $payload['hint'] = 'If the dedicated browser window is not visible on your desktop, check the taskbar or run .\mmu.cmd start-browser in a normal Windows PowerShell window.'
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

function Set-DedicatedBrowserMemorySaver {
  param([string]$BrowserExe, [string]$UserProfileDir)
  try {
    if (-not $UserProfileDir) { return }
    $exeName = [IO.Path]::GetFileName($BrowserExe).ToLowerInvariant()
    if ($exeName -eq 'chrome.exe') {
      $localStatePath = Join-Path $UserProfileDir 'Local State'
      $stateObj = $null
      if (Test-Path -LiteralPath $localStatePath -PathType Leaf) {
        $raw = Get-Content -LiteralPath $localStatePath -Raw -Encoding UTF8 -ErrorAction Stop
        if ($raw -and $raw.Trim()) {
          $stateObj = $raw | ConvertFrom-Json -ErrorAction Stop
        }
      }
      if (-not $stateObj) {
        $stateObj = [pscustomobject]@{}
      }
      if (-not $stateObj.PSObject.Properties['performance_tuning'] -or -not $stateObj.performance_tuning) {
        $stateObj | Add-Member -NotePropertyName 'performance_tuning' -NotePropertyValue ([pscustomobject]@{}) -Force
      }
      $hem = [pscustomobject]@{
        state = 2
        aggressiveness = 2
      }
      $stateObj.performance_tuning | Add-Member -NotePropertyName 'high_efficiency_mode' -NotePropertyValue $hem -Force
      $json = $stateObj | ConvertTo-Json -Depth 16 -Compress
      [IO.File]::WriteAllText($localStatePath, $json, [System.Text.UTF8Encoding]::new($false))
    } elseif ($exeName -eq 'msedge.exe') {
      $defaultDir = Join-Path $UserProfileDir 'Default'
      $prefsPath = Join-Path $defaultDir 'Preferences'
      if (Test-Path -LiteralPath $prefsPath -PathType Leaf) {
        $raw = Get-Content -LiteralPath $prefsPath -Raw -Encoding UTF8 -ErrorAction Stop
        $prefsObj = if ($raw -and $raw.Trim()) { $raw | ConvertFrom-Json -ErrorAction Stop } else { [pscustomobject]@{} }
        if (-not $prefsObj.PSObject.Properties['browser'] -or -not $prefsObj.browser) {
          $prefsObj | Add-Member -NotePropertyName 'browser' -NotePropertyValue ([pscustomobject]@{}) -Force
        }
        $prefsObj.browser | Add-Member -NotePropertyName 'sleeping_tabs_enabled' -NotePropertyValue $true -Force
        $json = $prefsObj | ConvertTo-Json -Depth 16 -Compress
        [IO.File]::WriteAllText($prefsPath, $json, [System.Text.UTF8Encoding]::new($false))
      }
    }
  } catch {
    # Best-effort only: never block browser launch.
  }
}

New-Item -ItemType Directory -Path $ProfileDir -Force | Out-Null
Set-DedicatedBrowserMemorySaver -BrowserExe $exe -UserProfileDir $ProfileDir

$argList = @(
  "--remote-debugging-port=$Port",
  '--remote-debugging-address=127.0.0.1',
  '--new-window',
  '--no-first-run',
  '--no-default-browser-check',
  '--disable-background-networking',
  '--disable-sync',
  '--mute-audio',
  "--user-data-dir=`"$ProfileDir`"",
  'https://ebwise.mmu.edu.my'
)
if ($IncludeClic) {
  $argList += 'https://clic.mmu.edu.my'
}
if ($openOutlook) {
  $argList += 'https://outlook.office.com/mail/'
}
if ($openTeams) {
  $argList += 'https://teams.cloud.microsoft/'
}

$launchedProc = Start-Process -FilePath $exe -ArgumentList $argList -WindowStyle Normal -PassThru

$ready = $null
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Milliseconds 300
  $ready = Test-CdpReady -Endpoint $cdpUrl
  if ($ready) { break }
}

$launchedPid = if ($launchedProc) { $launchedProc.Id } else { 0 }
$windowVisible = Show-DedicatedBrowserWindow -BrowserExe $exe -LaunchedPid $launchedPid
$inPackaged = Test-PackagedTerminal

$resultPayload = [ordered]@{
  status = if ($ready) { 'started' } else { 'starting' }
  browser_exe = $exe
  browser = if ($ready) { $ready.Browser } else { $null }
  cdp_url = $cdpUrl
  profile_dir = $ProfileDir
  window_visible = [bool]$windowVisible
}
if (-not $windowVisible) {
  $resultPayload['warning'] = 'Dedicated browser started in the background, but no visible desktop window was detected (common inside packaged app terminals).'
  $resultPayload['hint'] = 'Check your Windows taskbar or run .\mmu.cmd start-browser in a normal Windows PowerShell window so Chrome/Edge pops up in the foreground.'
} elseif ($inPackaged) {
  $resultPayload['hint'] = 'Running inside a packaged app terminal. If the Chrome/Edge window stayed behind other windows, check the taskbar or run .\mmu.cmd start-browser in a normal Windows PowerShell window.'
}

Write-Output ($resultPayload | ConvertTo-Json -Compress)
exit 0
