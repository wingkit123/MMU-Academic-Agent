param(
  [Parameter(Mandatory)]
  [guid]$RunId
)
$ErrorActionPreference = 'Stop'
$env:MMU_OUTPUT = 'json'
. (Join-Path $PSScriptRoot 'codex-processes.ps1')
$directory = Join-Path $env:LOCALAPPDATA "MMU-Academic-Agent\runtime\acceptance-$RunId"
if (-not (Test-Path -LiteralPath $directory -PathType Container)) { exit 2 }
$started = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$retryDeadline = [DateTimeOffset]::UtcNow.AddMinutes(1)
$busyRetries = 0
$result = @{ status = 'worker_failed' }
try {
  do {
    if (@(Get-CodexBlockers).Count) {
      $result = @{ status = 'codex_running' }
      break
    }
    if ($result.status -eq 'sync_busy') { $busyRetries++ }
    $result = @{ status = 'worker_failed' }
    $output = & (Join-Path $PSScriptRoot 'agent.ps1') refresh
    $code = $LASTEXITCODE
    $reply = $output | ConvertFrom-Json
    if (@(Get-CodexBlockers).Count) {
      $result = @{ status = 'codex_running' }
    } elseif ($code -eq 0 -and $reply.status -eq 'ok' -and $reply.last_successful_sync -ge $started) {
      $result = @{ status = 'ok'; last_successful_sync = $reply.last_successful_sync }
    } elseif ($reply.error -match '^[a-z_]+$') {
      $result = @{ status = $reply.error }
    }
    if ($code -eq 0 -or $result.status -ne 'sync_busy' -or [DateTimeOffset]::UtcNow -ge $retryDeadline) { break }
    # sync_busy is returned before acquisition, so retries cannot duplicate a Moodle refresh.
    Start-Sleep -Seconds 5
  } while ([DateTimeOffset]::UtcNow -lt $retryDeadline)
} finally {
  $result.run_id = $RunId.ToString()
  $result.started_at = $started
  $result.worker_pid = $PID
  $result.busy_retries = $busyRetries
  $result | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $directory 'pending.json') -Encoding utf8
  Move-Item -LiteralPath (Join-Path $directory 'pending.json') -Destination (Join-Path $directory 'receipt.json')
}
