function Invoke-PortalGroup {
  param(
    [ValidateSet('clic-sync','outlook-sync','teams-sync')][string[]]$Actions,
    [string]$AgentPath, [string]$ShellPath, [int]$Port = 0,
    [scriptblock]$ProgressCallback
  )
  $pending = @{}
  $completed = @{}
  try {
    foreach ($action in ($Actions | Select-Object -Unique)) {
      $info = New-Object System.Diagnostics.ProcessStartInfo
      $info.FileName = $ShellPath
      $info.Arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + $AgentPath + '" ' + $action
      if ($Port) { $info.Arguments += " -CdpPort $Port" }
      $info.UseShellExecute = $false
      $info.CreateNoWindow = $true
      $info.RedirectStandardOutput = $true
      $info.RedirectStandardError = $true
      $info.EnvironmentVariables['MMU_PORTAL_GROUP'] = '1'
      $info.EnvironmentVariables['MMU_OUTPUT'] = 'json'
      $watch = [Diagnostics.Stopwatch]::StartNew()
      try {
        $proc = [Diagnostics.Process]::Start($info)
        $pending[$action] = @{ Process=$proc; Watch=$watch; Out=$proc.StandardOutput.ReadToEndAsync(); Err=$proc.StandardError.ReadToEndAsync() }
      } catch {
        $completed[$action] = @{ exit_code=1; parsed=$null; elapsed=$watch.Elapsed }
      }
    }
    while ($pending.Count) {
      foreach ($action in @($pending.Keys)) {
        $job = $pending[$action]
        if (-not $job.Process.HasExited) { continue }
        $job.Process.WaitForExit()
        $job.Watch.Stop()
        $parsed = $null
        foreach ($line in ($job.Out.Result -split "`r?`n")) {
          if ($line.Trim().StartsWith('{')) {
            try { $parsed = $line | ConvertFrom-Json -ErrorAction Stop } catch {}
          }
        }
        $null = $job.Err.Result
        $completed[$action] = @{ exit_code=$job.Process.ExitCode; parsed=$parsed; elapsed=$job.Watch.Elapsed }
        $job.Process.Dispose()
        $pending.Remove($action)
      }
      if ($ProgressCallback) { & $ProgressCallback $pending $completed }
      if ($pending.Count) { Start-Sleep -Milliseconds 250 }
    }
    return $completed
  } finally {
    foreach ($job in $pending.Values) {
      $job.Process.WaitForExit()
      $job.Process.Dispose()
    }
  }
}
