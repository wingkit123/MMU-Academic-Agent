[CmdletBinding()]
param(
  [Alias('DryRun')][switch]$CheckOnly,
  [switch]$Yes,
  [switch]$SkipInstall,
  [switch]$SkipSetup,
  [switch]$ForceReinstall
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$venv = Join-Path $PWD '.venv\Scripts\python.exe'
$driver = Join-Path $PWD 'node_modules\playwright-core\package.json'
$redirectHint = 'App data redirection (WinError 17). Open a normal PowerShell window outside the packaged app and run .\bootstrap.cmd again.'

function Test-MmuAppData {
  if (-not $env:LOCALAPPDATA -or $env:LOCALAPPDATA -match '\\Packages\\.*\\LocalCache(?:\\|$)') { throw $redirectHint }
  if ($CheckOnly) { return }
  $dir = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime'
  [IO.Directory]::CreateDirectory($dir) | Out-Null
  $probe = Join-Path $dir ([IO.Path]::GetRandomFileName())
  $target = "$probe.new"
  function Show-MmuNextSteps {
  Write-Host ''
  Write-Host '=== Setup complete! Quick tips (no PowerShell needed) ===' -ForegroundColor Cyan
  Write-Host '  - Double-click Check-Status.cmd  : check sync health any time'
  Write-Host '  - Double-click Update-Agent.cmd  : install the latest release'
  Write-Host '  - Optional Chrome side panel     : load unpacked extension from silent-extension\extension (see silent-extension\README.md)'
  Write-Host '  - Feedback / bugs (no passwords) : https://forms.gle/JXTtbiwBb6zJVbfc9'
}

try {
    [IO.File]::WriteAllText($probe, 'probe')
    [IO.File]::Move($probe, $target)
    if ([IO.File]::ReadAllText($target) -ne 'probe') { throw $redirectHint }
  } catch {
    throw "Cannot replace files in local app data. $redirectHint"
  } finally {
    foreach ($item in @($probe, $target)) {
      if ([IO.File]::Exists($item)) { [IO.File]::Delete($item) }
    }
  }
}

function Find-MmuPython {
  foreach ($candidate in @('py.exe','python.exe')) {
    foreach ($cmd in @(Get-Command $candidate -All -CommandType Application -ErrorAction SilentlyContinue)) {
      if ($cmd.Source -match '\\Microsoft\\WindowsApps\\python.exe$') { continue }
      $prefix = @()
      if ($candidate -eq 'py.exe') { $prefix = @('-3') }
      function Show-MmuNextSteps {
  Write-Host ''
  Write-Host '=== Setup complete! Quick tips (no PowerShell needed) ===' -ForegroundColor Cyan
  Write-Host '  - Double-click Check-Status.cmd  : check sync health any time'
  Write-Host '  - Double-click Update-Agent.cmd  : install the latest release'
  Write-Host '  - Optional Chrome side panel     : load unpacked extension from silent-extension\extension (see silent-extension\README.md)'
  Write-Host '  - Feedback / bugs (no passwords) : https://forms.gle/JXTtbiwBb6zJVbfc9'
}

try {
        $path = & $cmd.Source @prefix -I -c 'import sys; print(sys.executable if sys.version_info >= (3,11) else 0)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $path -and [IO.File]::Exists([string]$path)) { return [string]$path }
      } catch { continue }
    }
  }
}

function Get-MmuTools {
  $python = Find-MmuPython
  $node = Get-Command node.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  $nodeOk = $false
  if ($node -and (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    $version = & $node.Source --version
    $nodeOk = $LASTEXITCODE -eq 0 -and $version -match '^v(\d+)\.' -and [int]$Matches[1] -ge 20
  }
  $missing = @()
  if (-not $python) { $missing += 'Python.Python.3.12' }
  if (-not $nodeOk) { $missing += 'OpenJS.NodeJS.LTS' }
  if (-not (Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue)) { $missing += 'Git.Git' }
  return @{ Python=$python; Missing=$missing }
}

function Invoke-MmuInstaller([string]$File, [string[]]$Arguments, [int]$Retries = 1) {
  for ($attempt = 1; $attempt -le $Retries; $attempt++) {
    & $File @Arguments
    if ($LASTEXITCODE -eq 0) { return }
    if ($attempt -lt $Retries) {
      Write-Warning "Step failed ($LASTEXITCODE). Retrying ($($attempt + 1)/$Retries)..."
      Start-Sleep -Seconds 3
    }
  }
  throw "Installer failed ($LASTEXITCODE). Fix the error and rerun .\bootstrap.cmd."
}

function Show-MmuNextSteps {
  Write-Host ''
  Write-Host '=== Setup complete! Quick tips (no PowerShell needed) ===' -ForegroundColor Cyan
  Write-Host '  - Double-click Check-Status.cmd  : check sync health any time'
  Write-Host '  - Double-click Update-Agent.cmd  : install the latest release'
  Write-Host '  - Optional Chrome side panel     : load unpacked extension from silent-extension\extension (see silent-extension\README.md)'
  Write-Host '  - Feedback / bugs (no passwords) : https://forms.gle/JXTtbiwBb6zJVbfc9'
}

try {
  Test-MmuAppData
  $env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'
  Remove-Item Env:PYLAUNCHER_ALLOW_INSTALL -ErrorAction SilentlyContinue
  $portable = Join-Path $PWD 'portable'
  if (Test-Path -LiteralPath $portable -PathType Container) {
    $exe = Join-Path $portable 'python.exe'
    $node = Join-Path $portable 'node.exe'
    Invoke-MmuInstaller $exe @('-I','-B','-c','import mmu_agent.server, win32crypt, pypdf, scrapling')
    Invoke-MmuInstaller $node @('-e',"require('playwright-core')")
    Write-Host 'Portable Windows x64 runtime ready. No Python, Node or Git installation needed.'
    if ($CheckOnly -or $SkipSetup) { exit 0 }
    & .\mmu.cmd setup
    $setupCode = $LASTEXITCODE
    if ($setupCode -eq 0) { Show-MmuNextSteps }
    exit $setupCode
  }
  $tools = Get-MmuTools
  $needNode = $ForceReinstall -or -not (Test-Path -LiteralPath $driver -PathType Leaf)
  Write-Host 'Step 1/4 - Python 3.11+, Node 20+ with npm, Git'
  if ($tools.Missing.Count) { Write-Host "Missing: $($tools.Missing -join ', ')" }
  else { Write-Host 'System tools ready.' }
  if ($CheckOnly) {
    Write-Host "Check only. No changes. Create venv: $(-not [IO.File]::Exists($venv)). Install Python packages: $(-not $SkipInstall). Install Node driver: $($needNode -and -not $SkipInstall)."
    Write-Host "Next: doctor. Run setup: $(-not $SkipSetup). Write access is tested only during installation."
    exit 0
  }
  if ($tools.Missing.Count) {
    if ($SkipInstall -or -not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
      throw 'Install the missing tools manually (see README), then run .\bootstrap.cmd.'
    }
    if (-not $Yes -and (Read-Host 'Install the missing tools with winget and accept package/source agreements? [Y/n]') -notmatch '^(y|yes)?$') {
      throw 'Installation declined. You can resume with .\bootstrap.cmd.'
    }
    foreach ($id in $tools.Missing) {
      Invoke-MmuInstaller 'winget.exe' @('install','--id',$id,'--exact','--accept-package-agreements','--accept-source-agreements')
    }
    $env:PATH = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:PATH
    $tools = Get-MmuTools
    if ($tools.Missing.Count) { throw "Still missing: $($tools.Missing -join ', '). Check PATH and rerun .\bootstrap.cmd." }
  }
  Write-Host 'Step 2/4 - Python environment'
  if (-not [IO.File]::Exists($venv)) { Invoke-MmuInstaller $tools.Python @('-m','venv','.venv') }
  Invoke-MmuInstaller $venv @('-I','-c','import sys; sys.exit(sys.version_info < (3,11))')
  if (-not $SkipInstall) {
    Write-Host 'Installing Python packages (first run may take several minutes on slow connections)...' -ForegroundColor Gray
    Invoke-MmuInstaller $venv @('-m','pip','install','-e','.[test,html,pdf]')
  }
  Write-Host 'Step 3/4 - Browser driver'
  if ($needNode -and -not $SkipInstall) { Invoke-MmuInstaller 'npm.cmd' @('install','--omit=dev') 3 }
  Write-Host 'Step 4/4 - Diagnostics and setup'
  & .\mmu.cmd doctor
  if ($LASTEXITCODE) { Write-Warning 'Review the doctor report. First-time setup may resolve these checks.' }
  if (-not $SkipSetup) {
    & .\mmu.cmd setup
    $setupCode = $LASTEXITCODE
    if ($setupCode -eq 0) { Show-MmuNextSteps }
    exit $setupCode
  }
  exit 0
} catch {
  [Console]::Error.WriteLine($_.Exception.Message)
  [Console]::Error.WriteLine('Need help? Share only sanitized error codes (never passwords or IDs): https://forms.gle/JXTtbiwBb6zJVbfc9')
  exit 1
}
