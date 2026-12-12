function Set-MmuToastProtocol {
  param([switch]$Remove, [string]$Base = 'HKCU:\Software\Classes\mmu-agent')
  $handler = Join-Path $PSScriptRoot 'toast-action.ps1'
  $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $command = '"{0}" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{1}" -Uri "%1"' -f $shell,$handler
  $key = "$Base\shell\open\command"
  try {
    if (Test-Path -LiteralPath $Base) {
      $owner = Get-ItemPropertyValue -LiteralPath $Base -Name 'MMUHandler' -ErrorAction Stop
      if ($owner -ne $handler) { throw 'Protocol belongs to another installation.' }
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
