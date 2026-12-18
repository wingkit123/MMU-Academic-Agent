param(
  [string]$TaskName = 'MMU-eBwise-Academic-Sync',
  [switch]$Uninstall,
  [switch]$IncludeOutlook,
  [switch]$NoOutlook,
  [switch]$IncludeTeams,
  [switch]$NoTeams,
  [switch]$SkipCalendar,
  [switch]$EnableCalendar,
  [switch]$FastCheck,
  [switch]$NoFastCheck,
  [ValidateRange(10,60)]
  [int]$FastCheckIntervalMinutes = 15,
  [switch]$ReplaceOptions,
  # Start the registered task now, wait for it to finish, and report each step from its log.
  [switch]$RunNow,
  [ValidateRange(1,30)]
  [int]$TimeoutMinutes = 12
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toast-protocol.ps1')

function Write-Json($Value) { Write-Output ($Value | ConvertTo-Json -Compress -Depth 6) }

function Get-MmuRuntimeDir {
  $localApp = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { [Environment]::GetFolderPath('LocalApplicationData') }
  return (Join-Path $localApp 'MMU-Academic-Agent\runtime')
}

function Get-SafeWrapperStem([string]$Name) {
  return ($Name -replace '[^A-Za-z0-9_.-]', '_')
}

function Write-WindowlessWrapper {
  param([string]$WrapperPath, [string]$ShellPath, [string]$Arguments)
  $dir = Split-Path $WrapperPath -Parent
  New-Item -ItemType Directory -Path $dir -Force | Out-Null
  $escapedShell = $ShellPath.Replace('"', '""')
  $escapedArgs = $Arguments.Replace('"', '""')
  $cmdLine = '""' + $escapedShell + '"" ' + $escapedArgs
  $vbs = @(
    'Option Explicit',
    'Dim shell, exitCode',
    'Set shell = CreateObject("Wscript.Shell")',
    ('exitCode = shell.Run("{0}", 0, True)' -f $cmdLine),
    'WScript.Quit exitCode'
  ) -join "`r`n"
  Set-Content -LiteralPath $WrapperPath -Value $vbs -Encoding ASCII
}

function Get-ExistingTaskConfigText($Task) {
  if (-not $Task -or -not $Task.Actions) { return '' }
  $argText = [string]$Task.Actions[0].Arguments
  $combined = $argText
  if ($argText -match '"([^"]+\.vbs)"') {
    $vbsFile = $Matches[1]
    if (Test-Path -LiteralPath $vbsFile -PathType Leaf) {
      try { $combined += "`n" + (Get-Content -LiteralPath $vbsFile -Raw -Encoding ASCII) } catch {}
    }
  }
  return $combined
}

$fastTaskName = "$TaskName-FastCheck"
$runtimeDir = Get-MmuRuntimeDir
$wrapperPath = Join-Path $runtimeDir ("$(Get-SafeWrapperStem $TaskName).vbs")
$fastWrapperPath = Join-Path $runtimeDir ("$(Get-SafeWrapperStem $fastTaskName).vbs")
$wscriptPath = Join-Path $env:SystemRoot 'System32\wscript.exe'

if ($Uninstall) {
  Set-MmuToastProtocol -Remove
  $removed = @()
  foreach ($tn in @($TaskName, $fastTaskName)) {
    if (Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue) {
      Unregister-ScheduledTask -TaskName $tn -Confirm:$false
      $removed += $tn
    }
  }
  $removedWrappers = @()
  foreach ($wp in @($wrapperPath, $fastWrapperPath)) {
    if (Test-Path -LiteralPath $wp -PathType Leaf) {
      Remove-Item -LiteralPath $wp -Force -ErrorAction SilentlyContinue
      $removedWrappers += $wp
    }
  }
  if ($removed.Count -gt 0 -or $removedWrappers.Count -gt 0) {
    Write-Json @{ status = 'uninstalled'; task_name = $TaskName; removed_tasks = $removed; removed_wrappers = $removedWrappers }
  } else {
    Write-Json @{ status = 'not_found'; task_name = $TaskName }
  }
  exit 0
}

if ($RunNow) {
  $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
  if (-not $task) {
    Write-Json @{ status = 'not_found'; task_name = $TaskName; hint = 'Install it first: .\mmu.cmd schedule' }
    exit 1
  }
  if ([string]$task.State -in @('Running', 'Queued')) {
    Write-Json @{ status = 'already_running'; task_name = $TaskName; hint = 'Wait for the existing run to finish before starting another.' }
    exit 1
  }
  $logPath = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime\scheduled-sync.log'
  $before = @()
  if (Test-Path -LiteralPath $logPath) {
    foreach ($line in @(Get-Content -LiteralPath $logPath -Encoding UTF8)) {
      try { $entry = $line | ConvertFrom-Json; if ($entry.run_id) { $before += $entry.run_id } } catch {}
    }
  }
  Start-ScheduledTask -TaskName $TaskName
  $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
  $steps = @()
  $complete = $null
  $finishedPolls = 0
  do {
    Start-Sleep -Seconds 3
    $entries = @()
    if (Test-Path -LiteralPath $logPath) {
      foreach ($line in @(Get-Content -LiteralPath $logPath -Encoding UTF8)) {
        try { $entries += ($line | ConvertFrom-Json) } catch {}
      }
    }
    $start = $entries | Where-Object { $_.step -eq 'start' -and $_.run_id -and $_.run_id -notin $before } | Select-Object -Last 1
    if ($start) {
      $steps = @($entries | Where-Object { $_.run_id -eq $start.run_id })
      $complete = $steps | Where-Object { $_.step -eq 'complete' } | Select-Object -Last 1
      if ([string](Get-ScheduledTask -TaskName $TaskName).State -notin @('Running', 'Queued')) { $finishedPolls++ } else { $finishedPolls = 0 }
    }
  } while (-not $complete -and $finishedPolls -lt 2 -and (Get-Date) -lt $deadline)
  $state = [string](Get-ScheduledTask -TaskName $TaskName).State
  $info = Get-ScheduledTaskInfo -TaskName $TaskName
  $verdict = if ($complete -and $complete.status -eq 'ok') { 'ok' }
             elseif ($complete) { 'failed' }
             elseif ($state -in @('Running', 'Queued')) { 'still_running' }
             elseif (-not $steps) { 'no_log_written' }
             else { 'failed' }
  Write-Json @{
    status = $verdict
    task_name = $TaskName
    last_task_result = $info.LastTaskResult
    last_run_time = if ($info.LastRunTime) { $info.LastRunTime.ToString('o') } else { $null }
    steps = @($steps | ForEach-Object {
      $entry = [ordered]@{ step = $_.step; status = $_.status }
      foreach ($name in 'error','reason','created_count','updated_count','skipped_count','events_may_exist_in_calendar','failed_step') {
        if ($_.PSObject.Properties[$name] -and $null -ne $_.$name) { $entry[$name] = $_.$name }
      }
      $entry
    })
    hint = switch ($verdict) {
      'ok' { 'Scheduled sync works.' }
      'still_running' { "Still running after $TimeoutMinutes minutes; check the log later." }
      'no_log_written' { 'The task ran but wrote no log. Check Task Scheduler history and run mmu.cmd doctor.' }
      default { 'See the failed step above; mmu.cmd doctor explains most errors.' }
    }
  }
  if ($verdict -eq 'ok') { exit 0 } else { exit 1 }
}

if ($IncludeOutlook -and $NoOutlook) { throw 'Cannot specify both -IncludeOutlook and -NoOutlook.' }
if ($IncludeTeams -and $NoTeams) { throw 'Cannot specify both -IncludeTeams and -NoTeams.' }
if ($SkipCalendar -and $EnableCalendar) { throw 'Cannot specify both -SkipCalendar and -EnableCalendar.' }
if ($FastCheck -and $NoFastCheck) { throw 'Cannot specify both -FastCheck and -NoFastCheck.' }

$effectiveOutlook = $false
$effectiveTeams = $false
$effectiveSkipCalendar = $false
$effectiveFastCheck = $false

$existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
$existingFastTask = Get-ScheduledTask -TaskName $fastTaskName -ErrorAction SilentlyContinue
$existingArgs = Get-ExistingTaskConfigText $existingTask
$existingFastArgs = Get-ExistingTaskConfigText $existingFastTask

if ($PSBoundParameters.ContainsKey('IncludeOutlook')) {
  $effectiveOutlook = [bool]$IncludeOutlook
} elseif ($NoOutlook) {
  $effectiveOutlook = $false
} elseif (-not $ReplaceOptions -and $existingArgs -match '(?:^|\s)-IncludeOutlook(?:\s|"|$)') {
  $effectiveOutlook = $true
}

if ($PSBoundParameters.ContainsKey('IncludeTeams')) {
  $effectiveTeams = [bool]$IncludeTeams
} elseif ($NoTeams) {
  $effectiveTeams = $false
} elseif (-not $ReplaceOptions -and $existingArgs -match '(?:^|\s)-IncludeTeams(?:\s|"|$)') {
  $effectiveTeams = $true
}

if ($PSBoundParameters.ContainsKey('SkipCalendar')) {
  $effectiveSkipCalendar = [bool]$SkipCalendar
} elseif ($EnableCalendar) {
  $effectiveSkipCalendar = $false
} elseif (-not $ReplaceOptions -and $existingArgs -match '(?:^|\s)-SkipCalendar(?:\s|"|$)') {
  $effectiveSkipCalendar = $true
}

if ($PSBoundParameters.ContainsKey('FastCheck')) {
  $effectiveFastCheck = [bool]$FastCheck
} elseif ($NoFastCheck) {
  $effectiveFastCheck = $false
} elseif (-not $ReplaceOptions -and $existingFastTask -and $existingFastArgs -match '(?:^|\s)-FastCheck(?:\s|"|$)') {
  $effectiveFastCheck = $true
}

$psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
if (-not $psCmd) {
  $psCmd = Get-Command powershell.exe -ErrorAction Stop
}
$pwshPath = $psCmd.Source
$syncScript = Join-Path $PSScriptRoot 'scheduled-sync.ps1'
if (-not (Test-Path -LiteralPath $syncScript -PathType Leaf)) {
  throw "Missing script: $syncScript"
}

$IncludeOutlook = $effectiveOutlook
$IncludeTeams = $effectiveTeams
$SkipCalendar = $effectiveSkipCalendar

$taskArgs = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$syncScript`""
if ($IncludeOutlook) { $taskArgs += ' -IncludeOutlook' }
if ($IncludeTeams) { $taskArgs += ' -IncludeTeams' }
if ($SkipCalendar) { $taskArgs += ' -SkipCalendar' }
Write-WindowlessWrapper -WrapperPath $wrapperPath -ShellPath $pwshPath -Arguments $taskArgs
$action = New-ScheduledTaskAction `
  -Execute $wscriptPath `
  -Argument ('//B //Nologo "{0}"' -f $wrapperPath) `
  -WorkingDirectory (Split-Path $PSScriptRoot -Parent)

# Every day at 09:00 and 21:00 local time (locale-safe DateTime values)
$trigger = @(
  (New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(9))),
  (New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours(21)))
)

$settings = New-ScheduledTaskSettingsSet `
  -StartWhenAvailable `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
  -MultipleInstances IgnoreNew

$taskDescription = 'MMU eBwise snapshot + announcement deep-sync + Google Calendar sync (daily 09:00 and 21:00, catches up if the PC was off).'
$currentIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$principalCandidates = @()
if ($currentIdentity -and $currentIdentity.Name) {
  $principalCandidates += (New-ScheduledTaskPrincipal -UserId $currentIdentity.Name -LogonType Interactive -RunLevel Limited)
}
if ($currentIdentity -and $currentIdentity.User -and $currentIdentity.User.Value) {
  $principalCandidates += (New-ScheduledTaskPrincipal -UserId $currentIdentity.User.Value -LogonType Interactive -RunLevel Limited)
}
# Final fallback: omit -Principal so Task Scheduler binds the current interactive user directly
# (avoids 0x80070057 "The parameter is incorrect." when PC name == username or under MSA/AzureAD).
$principalCandidates += $null

$registered = $false
$lastRegError = $null
foreach ($candidate in $principalCandidates) {
  try {
    $regParams = @{
      TaskName    = $TaskName
      Action      = $action
      Trigger     = $trigger
      Settings    = $settings
      Description = $taskDescription
      Force       = $true
    }
    if ($null -ne $candidate) {
      $regParams['Principal'] = $candidate
    }
    Register-ScheduledTask @regParams | Out-Null
    $registered = $true
    break
  } catch {
    $lastRegError = $_
  }
}
if (-not $registered) {
  throw $lastRegError
}

# Optional two-tier fast path: lightweight HTTP-only check every N minutes (no browser launch).
$fastRegistered = $false
if ($effectiveFastCheck) {
  $fastArgs = $taskArgs + ' -FastCheck'
  Write-WindowlessWrapper -WrapperPath $fastWrapperPath -ShellPath $pwshPath -Arguments $fastArgs
  $fastAction = New-ScheduledTaskAction `
    -Execute $wscriptPath `
    -Argument ('//B //Nologo "{0}"' -f $fastWrapperPath) `
    -WorkingDirectory (Split-Path $PSScriptRoot -Parent)
  $fastTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes $FastCheckIntervalMinutes)
  $fastSettings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15) `
    -MultipleInstances IgnoreNew
  $fastDesc = "MMU eBwise lightweight HTTP-only fast check (every $FastCheckIntervalMinutes min; triggers full sync only when new announcements or deadline changes are detected)."
  foreach ($candidate in $principalCandidates) {
    try {
      $fastRegParams = @{
        TaskName    = $fastTaskName
        Action      = $fastAction
        Trigger     = $fastTrigger
        Settings    = $fastSettings
        Description = $fastDesc
        Force       = $true
      }
      if ($null -ne $candidate) { $fastRegParams['Principal'] = $candidate }
      Register-ScheduledTask @fastRegParams | Out-Null
      $fastRegistered = $true
      break
    } catch { $fastError = $_ }
  }
  if (-not $fastRegistered) { throw $fastError }
} elseif ($existingFastTask -and $existingFastTask.TaskName -eq $fastTaskName -and
          $existingFastArgs -match '(?:^|\s)-FastCheck(?:\s|"|$)') {
  Unregister-ScheduledTask -TaskName $fastTaskName -Confirm:$false -ErrorAction Stop
  if (Test-Path -LiteralPath $fastWrapperPath -PathType Leaf) {
    Remove-Item -LiteralPath $fastWrapperPath -Force -ErrorAction SilentlyContinue
  }
}

Set-MmuToastProtocol
$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Json @{
  status = 'registered'
  task_name = $TaskName
  fast_check_task = if ($fastRegistered) { $fastTaskName } else { $null }
  fast_check_enabled = [bool]$fastRegistered
  fast_check_interval_minutes = if ($fastRegistered) { $FastCheckIntervalMinutes } else { $null }
  schedule = if ($fastRegistered) { "Two-tier: HTTP fast-check every ${FastCheckIntervalMinutes}m + daily full sync at 09:00 and 21:00" } else { 'Daily 09:00 and 21:00 local time (StartWhenAvailable)' }
  include_outlook = [bool]$effectiveOutlook
  include_teams = [bool]$effectiveTeams
  skip_calendar = [bool]$effectiveSkipCalendar
  next_run_time = if ($info.NextRunTime) { $info.NextRunTime.ToString('o') } else { $null }
  shell = $pwshPath
  launcher = $wscriptPath
  wrapper_script = $wrapperPath
  fast_check_wrapper_script = if ($fastRegistered) { $fastWrapperPath } else { $null }
  script = $syncScript
  browser_note = 'Keep the dedicated Chrome/Edge window open (minimized is fine) and signed in to eBwise for 09:00/21:00 syncs; a notification appears if closed or expired.'
  next_step = 'Verify it once: .\mmu.cmd schedule -RunNow'
}
