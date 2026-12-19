function Get-MmuToastProtocolCommand {
  # The exact command Set-MmuToastProtocol registers for a handler path.
  param([string]$Handler)
  $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  return ('"{0}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{1}" -Uri "%1"' -f $shell,$Handler)
}

function Test-MmuToastHandlerShape {
  # An MMU handler marker is an absolute local path ending in \scripts\toast-action.ps1 with no . or .. segments.
  param([AllowNull()][object]$Handler)
  if ($Handler -isnot [string]) { return $false }
  if ($Handler -notmatch '\A[A-Za-z]:\\(?:[^\\/:*?"<>|\r\n]+\\)*scripts\\toast-action\.ps1\z') { return $false }
  return ($Handler -notmatch '\\\.{1,2}\\')
}

function Test-MmuToastOrphanHandler {
  # Pure: may a registration owned by $Owner be repaired for this checkout? Only when $Owner is an old MMU
  # handler whose file no longer exists and $Command is exactly what this installer wrote for that handler.
  param([AllowNull()][object]$Owner, [AllowNull()][object]$Command, [bool]$HandlerExists)
  if ($HandlerExists -or $Command -isnot [string] -or -not (Test-MmuToastHandlerShape $Owner)) { return $false }
  return [string]::Equals($Command, (Get-MmuToastProtocolCommand -Handler $Owner), [StringComparison]::OrdinalIgnoreCase)
}

function Get-MmuToastRegistration {
  # Read-only. $null when the protocol key is absent; throws when it exists but cannot be read.
  param([string]$Base = 'HKCU:\Software\Classes\mmu-agent')
  if (-not (Test-Path -LiteralPath $Base)) { return $null }
  $owner = (Get-Item -LiteralPath $Base -ErrorAction Stop).GetValue('MMUHandler')
  $command = $null
  $key = "$Base\shell\open\command"
  if (Test-Path -LiteralPath $key) { $command = (Get-Item -LiteralPath $key -ErrorAction Stop).GetValue('') }
  return [pscustomobject]@{ Owner = $owner; Command = $command }
}

function Test-MmuToastProtocolCurrent {
  # Read-only: true only when $Handler owns mmu-agent:// AND the registered command really runs it.
  param([string]$Base = 'HKCU:\Software\Classes\mmu-agent', [string]$Handler = (Join-Path $PSScriptRoot 'toast-action.ps1'))
  try { $reg = Get-MmuToastRegistration -Base $Base } catch { return $false }
  if (-not $reg -or $reg.Owner -isnot [string] -or $reg.Command -isnot [string]) { return $false }
  if (-not [string]::Equals($reg.Owner, $Handler, [StringComparison]::OrdinalIgnoreCase)) { return $false }
  return [string]::Equals($reg.Command, (Get-MmuToastProtocolCommand -Handler $Handler), [StringComparison]::OrdinalIgnoreCase)
}

function Set-MmuToastProtocol {
  param([switch]$Remove, [string]$Base = 'HKCU:\Software\Classes\mmu-agent')
  $handler = Join-Path $PSScriptRoot 'toast-action.ps1'
  $command = Get-MmuToastProtocolCommand -Handler $handler
  $key = "$Base\shell\open\command"
  try {
    if (Test-Path -LiteralPath $Base) {
      $owner = Get-ItemPropertyValue -LiteralPath $Base -Name 'MMUHandler' -ErrorAction Stop
      if ($owner -ne $handler) {
        # Uninstall never removes a registration it does not own, stale or not.
        if ($Remove) { throw 'Protocol belongs to another installation.' }
        # Install repairs only an orphaned MMU registration: the old handler file is gone and the command is
        # exactly the one this installer wrote for it. Live installations and anything else stay untouched.
        $oldCommand = $null
        if (Test-Path -LiteralPath $key) { $oldCommand = (Get-Item -LiteralPath $key -ErrorAction Stop).GetValue('') }
        $ownerExists = $true
        if (Test-MmuToastHandlerShape $owner) { $ownerExists = [bool](Test-Path -LiteralPath $owner) }
        if (-not (Test-MmuToastOrphanHandler -Owner $owner -Command $oldCommand -HandlerExists $ownerExists)) {
          throw 'Protocol belongs to another installation.'
        }
        New-ItemProperty -LiteralPath $Base -Name MMUHandler -Value $handler -PropertyType String -Force | Out-Null
      }
      if ($Remove) {
        Remove-Item -LiteralPath $Base -Recurse -Force -ErrorAction Stop
        return
      }
    } elseif ($Remove) { return }
    else {
      New-Item -Path $Base -Force | Out-Null
      New-ItemProperty -LiteralPath $Base -Name MMUHandler -Value $handler -PropertyType String -Force | Out-Null
    }
    Set-Item -LiteralPath $Base -Value 'URL:MMU Academic Agent'
    New-ItemProperty -LiteralPath $Base -Name 'URL Protocol' -Value '' -PropertyType String -Force | Out-Null
    if (-not (Test-Path -LiteralPath $key)) { New-Item -Path $key -Force | Out-Null }
    Set-Item -LiteralPath $key -Value $command
  } catch {
    Write-Warning 'Could not update MMU notification actions. Scheduling is unaffected.'
  }
}
