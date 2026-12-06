function Invoke-FastAcceptance {
  Assert-CodexClosed
  $runId = [guid]::NewGuid()
  $task = "MMU-Academic-Acceptance-$runId"
  $directory = Join-Path $env:LOCALAPPDATA "MMU-Academic-Agent\runtime\acceptance-$runId"
  $receipt = Join-Path $directory 'receipt.json'
  $worker = Join-Path $PSScriptRoot 'acceptance-worker.ps1'
  $pwsh = (Get-Process -Id $PID).Path
  $principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
  $action = New-ScheduledTaskAction -Execute $pwsh -Argument "-NoProfile -WindowStyle Hidden -File `"$worker`" -RunId $runId" -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
  $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 8) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  New-Item -ItemType Directory -Path $directory | Out-Null
  $registered = $false
  try {
    Register-ScheduledTask -TaskName $task -Action $action -Principal $principal -Settings $settings | Out-Null
    $registered = $true
    $requestedAt = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    Start-ScheduledTask -TaskName $task
    $end = [DateTimeOffset]::UtcNow.AddMinutes(9)
    $codexReopened = $false
    while (-not (Test-Path -LiteralPath $receipt -PathType Leaf)) {
      if (@(Get-CodexBlockers).Count) { $codexReopened = $true }
      if ([DateTimeOffset]::UtcNow -ge $end) {
        $info = Get-ScheduledTaskInfo -TaskName $task
        throw "standalone_sync_unverified: scheduler result $($info.LastTaskResult), no receipt."
      }
      Start-Sleep -Seconds 2
    }
    if ($codexReopened) { throw 'codex_running: Codex reopened while the task was running.' }
    $result = Get-Content -LiteralPath $receipt -Raw | ConvertFrom-Json
    if ($result.run_id -ne $runId.ToString() -or $result.started_at -lt $requestedAt -or $result.worker_pid -eq $PID) {
      throw 'standalone_sync_unverified: result does not match this background run.'
    }
    if ($result.status -ne 'ok') { throw "standalone_sync_unverified: $($result.status)." }
    return $result
  } finally {
    if ($registered) { Unregister-ScheduledTask -TaskName $task -Confirm:$false }
    foreach ($file in @($receipt, (Join-Path $directory 'pending.json'))) {
      if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file }
    }
    if (Test-Path -LiteralPath $directory -PathType Container) { [IO.Directory]::Delete($directory) }
  }
}
