[CmdletBinding()]
param(
  [Parameter(Position=0)][AllowEmptyString()][string]$Uri,
  [switch]$ValidateOnly
)
$ErrorActionPreference = 'Stop'
if ($Uri -cnotmatch '\Ammu-agent://action/(open-ebwise|open-clic|open-outlook|open-teams|start-browser|open-log)/?\z') {
  [Console]::Error.WriteLine('Unsupported MMU notification action.')
  exit 2
}
$action = $Matches[1]
if ($ValidateOnly) { Write-Output $action; exit 0 }
if ($action -eq 'open-log') {
  $log = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime\scheduled-sync.log'
  . (Join-Path $PSScriptRoot 'sync-log-view.ps1')
  $view = Join-Path (Split-Path -Parent $log) 'scheduled-sync-readable.txt'
  Write-MmuReadableSyncLog -LogPath $log -OutputPath $view | Out-Null
  Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\notepad.exe') -ArgumentList ('"' + $view + '"')
  exit 0
}

function Test-EbwiseSsoPendingTabUrl([string]$Url) {
  # Same rule as launch-browser.ps1 Test-EbwiseSsoPendingUrl: a Microsoft sign-in page returning to eBwise OIDC.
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

$targets = @{
  'open-ebwise' = 'https://ebwise.mmu.edu.my/login/index.php'
  'open-clic' = 'https://clic.mmu.edu.my'
  'open-outlook' = 'https://outlook.office.com/mail/'
  'open-teams' = 'https://teams.cloud.microsoft/'
}
$endpoint = 'http://127.0.0.1:9224'
$launcher = Join-Path $PSScriptRoot 'launch-browser.ps1'
$include = $action -eq 'open-outlook'
$includeTeams = $action -eq 'open-teams'
& $launcher -IncludeOutlook:$include -IncludeTeams:$includeTeams | Out-Null
if ($LASTEXITCODE) { exit 1 }

# A different browser can occupy the port. Only operate on our own profile and listener.
$profile = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\browser-profile'
$listener = Get-NetTCPConnection -LocalAddress '127.0.0.1' -LocalPort 9224 -State Listen | Select-Object -First 1
if (-not $listener) { exit 1 }
$browser = Get-CimInstance Win32_Process -Filter ("ProcessId = " + [int]$listener.OwningProcess)
if ($browser.Name -notin 'chrome.exe','msedge.exe' -or
    $browser.CommandLine -notmatch ('(?:^|\s)--user-data-dir="?' + [regex]::Escape($profile) + '"?(?:\s|$)')) { exit 1 }
if ($targets.ContainsKey($action)) {
  $target = $targets[$action]
  $origin = ([uri]$target).GetLeftPart([UriPartial]::Authority)
  try {
    $pages = Invoke-RestMethod -Uri "$endpoint/json/list" -TimeoutSec 3 -MaximumRedirection 0
    $tab = $pages | Where-Object {
      $_.type -eq 'page' -and $_.id -match '^[A-Za-z0-9_-]+$' -and
        $_.url.StartsWith("$origin/", [StringComparison]::OrdinalIgnoreCase)
    } | Select-Object -First 1
    if (-not $tab -and $action -eq 'open-ebwise') {
      # The automatic Microsoft 365 sign-in may have left the eBwise tab on a Microsoft page that returns to
      # eBwise; bring that tab forward instead of opening a second sign-in tab.
      $tab = $pages | Where-Object {
        $_.type -eq 'page' -and $_.id -match '^[A-Za-z0-9_-]+$' -and (Test-EbwiseSsoPendingTabUrl ([string]$_.url))
      } | Select-Object -First 1
    }
    if ($tab) {
      Invoke-RestMethod -Uri "$endpoint/json/activate/$($tab.id)" -TimeoutSec 3 -MaximumRedirection 0 | Out-Null
    } else {
      Invoke-RestMethod -Method Put -Uri "$endpoint/json/new?$([Uri]::EscapeDataString($target))" -TimeoutSec 3 -MaximumRedirection 0 | Out-Null
    }
  } catch {
    & $launcher -IncludeOutlook:$include -IncludeTeams:$includeTeams | Out-Null
  }
}
$window = (Get-Process -Id $browser.ProcessId).MainWindowHandle
if ($window) {
  Add-Type -Namespace MMU -Name Window -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsIconic(System.IntPtr h);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool ShowWindowAsync(System.IntPtr h, int cmd);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h);
"@
  if ([MMU.Window]::IsIconic($window)) { [MMU.Window]::ShowWindowAsync($window, 9) | Out-Null }
  [MMU.Window]::SetForegroundWindow($window) | Out-Null
}
