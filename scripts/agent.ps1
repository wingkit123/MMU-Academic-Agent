param(
  [Parameter(Mandatory=$true)]
  [ValidateSet('start-mock','start-browser','browser-status','status','stop','relogin','rollback','verify-local','snapshot-status','sync-status','changes','content-status','coverage-status','deadlines','deadline-cache-status','courses','assignments','materials','forums','verify-projections','verify-deadline-source','probe-content','refresh-tracked','refresh-open-content','capture-rendered','capture-attachment','cached-attachment','probe-other-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle','refresh','deep-sync','clic-sync','outlook-sync','calendar-sync','export-ics','weekly-digest','sync-loop','pause','resume','ego-status','ego-handoff','ego-resume','ego-claim','ego-recover','verify-account')]
  [string]$Action,
  [ValidateRange(1024,65535)]
  [int]$Port = 8765,
  [ValidateSet('cdp','ego')]
  [string]$Browser,
  [ValidateRange(1024,65535)]
  [int]$CdpPort = 9224,
  [ValidateRange(15,1440)]
  [int]$IntervalMinutes = 30,
  [ValidateRange(0,1455)]
  [int]$WaitForSyncMinutes = 0,
  [switch]$Fast,
  [switch]$UserFinished,
  [switch]$LocalContent,
  [switch]$TrackChanges,
  [switch]$TrackContent,
  [switch]$TrackOpenContent,
  [switch]$CacheContent,
  [switch]$Sniff,
  [switch]$IncludeCode,
  [switch]$VerifyDeadline,
  [switch]$CacheDeadlines,
  [switch]$IncludeAssignmentIntro,
  [ValidateRange(1,2147483647)]
  [int]$AssignmentId,
  [ValidateRange(1,2147483647)]
  [int]$CourseId,
  [ValidateRange(0,10000)]
  [int]$CourseOffset = 0,
  [ValidateRange(1,2147483647)]
  [int]$FolderId,
  [ValidateRange(1,2147483647)]
  [int]$PageId,
  [ValidateRange(1,2147483647)]
  [int]$AnnouncementId,
  [ValidateRange(1,[long]::MaxValue)]
  [long]$LastObservedAt,
  [switch]$FirstVisibleAnnouncement,
  [switch]$AnnouncementCandidates,
  [switch]$Preview,
  [ValidateSet('all','deadlines','timetable')]
  [string]$Scope = 'all',
  [string]$OutputPath,
  [switch]$IncludeOutlook
)
$ErrorActionPreference = 'Stop'
if ($Action -in 'start-browser','browser-status') {
  $launcher = Join-Path $PSScriptRoot 'launch-browser.ps1'
  $launchArgs = @('-Port', $CdpPort)
  if ($Action -eq 'browser-status') { $launchArgs += '-Status' }
  if ($IncludeOutlook -and $Action -eq 'start-browser') { $launchArgs += '-IncludeOutlook' }
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  & $psExe -NoProfile -ExecutionPolicy Bypass -File $launcher @launchArgs
  exit $LASTEXITCODE
}
$effectiveBrowser = if ($PSBoundParameters.ContainsKey('Browser')) {
  $Browser
} elseif ($env:MMU_BROWSER_BACKEND -in 'cdp','ego') {
  $env:MMU_BROWSER_BACKEND
} else {
  'cdp'
}
if ($Action -in 'ego-status','ego-handoff','ego-resume','ego-claim','ego-recover') {
  if ($PSBoundParameters.ContainsKey('Browser') -and $Browser -eq 'cdp') {
    throw 'Ego Space actions require -Browser ego; Chrome/Edge CDP uses direct login in the isolated browser profile.'
  }
  $effectiveBrowser = 'ego'
}
$python = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Project virtual environment not found. See README.md.' }
if (($Action -in 'ego-resume','ego-claim') -ne [bool]$UserFinished) {
  throw 'Use -UserFinished only with ego-resume or ego-claim, after explicit handoff.'
}
if (($WaitForSyncMinutes -or $Fast) -and $Action -ne 'verify-local') { throw 'Verification options apply only to verify-local.' }
if ($Preview -and $Action -notin 'verify-local','calendar-sync','clic-sync','outlook-sync','export-ics') { throw 'Preview applies only to verify-local, calendar-sync, clic-sync, outlook-sync, or export-ics.' }
if (($PSBoundParameters.ContainsKey('Scope') -or $OutputPath) -and $Action -ne 'export-ics') { throw 'Use -Scope and -OutputPath only with export-ics.' }
if ($IncludeOutlook -and $Action -ne 'start-browser') { throw 'Use -IncludeOutlook only with start-browser.' }
if ($LocalContent -and $Action -notin 'probe-content','courses','assignments','materials','forums','content-status','deadline-cache-status','verify-deadline-source','capture-rendered','capture-attachment','cached-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle','clic-sync','outlook-sync') { throw 'This action does not support -LocalContent.' }
if ($LastObservedAt -and $Action -ne 'changes') { throw 'Use -LastObservedAt only with changes.' }
if ($AssignmentId -and $Action -notin 'probe-content','capture-rendered','capture-attachment','cached-attachment','probe-other-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle') { throw 'Use -AssignmentId only with assignment content commands.' }
if ($Action -in 'capture-attachment','cached-attachment','probe-other-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle' -and -not $AssignmentId) { throw 'Content commands require -AssignmentId.' }
if ($CacheContent -and ($Action -notin 'capture-attachment','capture-other-text','capture-rendered','assignment-bundle' -or -not $AssignmentId -or ($Action -eq 'assignment-bundle' -and -not $VerifyDeadline))) { throw 'Use -CacheContent with an exact assignment capture or verified deadline.' }
if ($Sniff -and $Action -ne 'probe-other-attachment') { throw 'Use -Sniff only with probe-other-attachment.' }
if ($IncludeCode -and ($Action -ne 'cached-notebook' -or -not $LocalContent)) { throw 'Use -IncludeCode with cached-notebook -LocalContent.' }
if ($VerifyDeadline -and $Action -ne 'assignment-bundle') { throw 'Use -VerifyDeadline only with assignment-bundle.' }
if ($CacheDeadlines -and $Action -ne 'verify-deadline-source') { throw 'Use -CacheDeadlines only with verify-deadline-source.' }
if ($CourseId -and $Action -notin 'forums','deep-sync') { throw 'Use -CourseId only with forums or deep-sync.' }
if ($PSBoundParameters.ContainsKey('CourseOffset') -and ($Action -ne 'forums' -or $CourseId)) { throw 'Use -CourseOffset only with forums and without -CourseId.' }
if ($AnnouncementCandidates -and $Action -ne 'forums') { throw 'Use -AnnouncementCandidates only with forums.' }
if ($FolderId -and $Action -ne 'probe-content') { throw 'Use -FolderId only with probe-content.' }
if ($PageId -and ($Action -ne 'capture-rendered' -or $AssignmentId -or $AnnouncementId -or $FirstVisibleAnnouncement)) { throw 'Use -PageId with capture-rendered and no other content selector.' }
if (($AnnouncementId -or $FirstVisibleAnnouncement) -and $Action -ne 'capture-rendered') { throw 'Announcement selection applies only to capture-rendered.' }
if ($AnnouncementId -and $FirstVisibleAnnouncement) { throw 'Choose one announcement selector.' }
if ($AssignmentId -and ($AnnouncementId -or $FirstVisibleAnnouncement)) { throw 'Choose either an assignment or an announcement.' }
if ($TrackChanges -and $Action -notin 'probe-content','capture-rendered','capture-attachment','capture-other-text','verify-deadline-source') { throw 'Use -TrackChanges with a supported content command.' }
if ($TrackChanges -and $Action -eq 'verify-deadline-source' -and -not $IncludeAssignmentIntro) { throw 'Use -IncludeAssignmentIntro when tracking Calendar introductions.' }
if ($TrackContent -and $Action -ne 'sync-loop') { throw 'Use -TrackContent with sync-loop.' }
if ($TrackOpenContent -and $Action -ne 'sync-loop') { throw 'Use -TrackOpenContent with sync-loop.' }
if ($IncludeAssignmentIntro -and $Action -notin 'verify-deadline-source','probe-content') { throw 'Use -IncludeAssignmentIntro with verify-deadline-source or probe-content.' }
if (($Preview -and ($WaitForSyncMinutes -or $Fast)) -or ($Fast -and $WaitForSyncMinutes)) {
  throw 'Choose one verification mode.'
}
. (Join-Path $PSScriptRoot 'codex-processes.ps1')
function Assert-CodexClosed {
  $blockers = @(Get-CodexBlockers)
  if ($blockers.Count) {
    $summary = ($blockers | ForEach-Object { "$($_.role)=$($_.pid)" }) -join ', '
    throw "codex_running: close the listed Codex processes and run verify-local in separate PowerShell ($summary)."
  }
}
$command = @('-m', 'mmu_agent.operations', $Action, '--port', $Port)
$backend = $null
switch ($Action) {
  'verify-local' { $backend = 'snapshot' }
  'snapshot-status' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'status') }
  'sync-status' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.sync_status') }
  'changes' {
    $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'changes')
    if ($LastObservedAt) { $command += '--last-observed-at', $LastObservedAt }
  }
  'content-status' {
    $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'content-status')
    if ($LocalContent) { $command += '--local-content' }
  }
  'deadlines' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'deadlines') }
  { $_ -in 'courses','assignments','materials' } {
    $backend = 'snapshot'
    $command = @('-m', 'mmu_agent.snapshot_control', $Action)
    if ($LocalContent) { $command += '--local-content' }
  }
  'verify-projections' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'verify-projections') }
  'verify-deadline-source' {
    $backend = 'ego'
    $command = @('-m', 'mmu_agent.deadline_source')
    if ($LocalContent) { $command += '--local-content' }
    if ($IncludeAssignmentIntro) { $command += '--include-assignment-intro' }
    if ($TrackChanges) { $command += '--track-changes' }
    if ($CacheDeadlines) { $command += '--cache-deadlines' }
  }
  'cached-attachment' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.attachment_pdf', '--cached', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' } }
  'probe-other-attachment' { $backend = 'ego'; $command = @('-m', 'mmu_agent.attachment_pdf', '--probe-other', '--assignment-id', $AssignmentId); if ($Sniff) { $command += '--sniff' } }
  'capture-other-text' { $backend = 'ego'; $command = @('-m', 'mmu_agent.attachment_pdf', '--other-text', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' }; if ($TrackChanges) { $command += '--track-changes' }; if ($CacheContent) { $command += '--cache-content' } }
  'cached-other-text' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.attachment_pdf', '--cached', '--other-text', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' } }
  'cached-notebook' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.notebook_content', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' }; if ($IncludeCode) { $command += '--include-code' } }
  'cached-description' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.attachment_pdf', '--cached', '--description', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' } }
  'assignment-bundle' { $backend = if ($VerifyDeadline) { 'ego' } else { 'snapshot' }; $command = @('-m', 'mmu_agent.assignment_bundle', '--assignment-id', $AssignmentId); if ($LocalContent) { $command += '--local-content' }; if ($VerifyDeadline) { $command += '--verify-deadline' }; if ($CacheContent) { $command += '--cache-deadline' } }
  'deadline-cache-status' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.assignment_bundle', '--deadline-cache-status'); if ($LocalContent) { $command += '--local-content' } }
  'coverage-status' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.academic_coverage') }
  'probe-content' {
    $backend = 'ego'
    $command = @('-m', 'mmu_agent.content_probe')
    if ($LocalContent) { $command += '--local-content' }
    if ($AssignmentId) { $command += '--assignment-id', $AssignmentId }
    if ($FolderId) { $command += '--folder-id', $FolderId }
    if ($IncludeAssignmentIntro) { $command += '--include-assignment-intro' }
    if ($TrackChanges) { $command += '--track-changes' }
  }
  'capture-rendered' {
    $backend = 'ego'
    $command = @('-m', 'mmu_agent.rendered_content')
    if ($LocalContent) { $command += '--local-content' }
    if ($AssignmentId) { $command += '--assignment-id', $AssignmentId }
    if ($PageId) { $command += '--page-id', $PageId }
    if ($AnnouncementId) { $command += '--announcement-id', $AnnouncementId }
    if ($FirstVisibleAnnouncement) { $command += '--first-visible-announcement' }
    if ($TrackChanges) { $command += '--track-changes' }
    if ($CacheContent) { $command += '--cache-content' }
  }
  'capture-attachment' {
    $backend = 'ego'
    $command = @('-m', 'mmu_agent.attachment_pdf', '--assignment-id', $AssignmentId)
    if ($LocalContent) { $command += '--local-content' }
    if ($TrackChanges) { $command += '--track-changes' }
    if ($CacheContent) { $command += '--cache-content' }
  }
  'pause' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'pause') }
  'resume' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.snapshot_control', 'resume') }
  'refresh' { $backend = 'ego'; $command = @('-m', 'mmu_agent.snapshot_sync', 'refresh') }
  'deep-sync' { $backend = 'ego'; $command = @('-m', 'mmu_agent.deep_sync'); if ($CourseId) { $command += '--course-id', $CourseId } }
  'clic-sync' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.clic_sync', 'sync'); if ($Preview) { $command += '--dry-run' }; if ($LocalContent) { $command += '--local-content' } }
  'outlook-sync' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.outlook_sync', 'sync'); if ($Preview) { $command += '--dry-run' }; if ($LocalContent) { $command += '--local-content' } }
  'calendar-sync' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.calendar_sync', 'sync'); if ($Preview) { $command += '--dry-run' } }
  'export-ics' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.ics_export', '--scope', $Scope); if ($OutputPath) { $command += '--output', $OutputPath }; if ($Preview) { $command += '--dry-run' } }
  'weekly-digest' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.calendar_sync', 'digest') }
  'sync-loop' { $backend = 'ego'; $command = @('-m', 'mmu_agent.snapshot_sync', 'loop', '--interval-minutes', $IntervalMinutes, '--append-status-log'); if ($TrackContent) { $command += '--track-content' }; if ($TrackOpenContent) { $command += '--track-open-content' } }
  'refresh-tracked' { $backend = 'ego'; $command = @('-m', 'mmu_agent.tracked_content') }
  'refresh-open-content' { $backend = 'ego'; $command = @('-m', 'mmu_agent.refresh_open_content') }
  'forums' { $backend = 'ego'; $command = @('-m', 'mmu_agent.forum_catalog'); if ($LocalContent) { $command += '--local-content' }; if ($CourseId) { $command += '--course-id', $CourseId }; if ($CourseOffset) { $command += '--course-offset', $CourseOffset }; if ($AnnouncementCandidates) { $command += '--announcement-candidates' } }
  'verify-account' { $backend = 'ego'; $command = @('-m', 'mmu_agent.account_enroll', '--verify-existing') }
  'ego-handoff' { $backend = 'ego'; $command = @('-m', 'mmu_agent.ego_session', 'prepare') }
  { $_ -in 'ego-status','ego-resume','ego-claim','ego-recover' } {
    $backend = 'ego'
    $command = @('-m', 'mmu_agent.ego_session', $Action.Substring(4))
    if ($UserFinished) { $command += '--user-finished' }
  }
}
$previous = @{}
try {
  if ($backend) {
    $resolvedBackend = if ($backend -eq 'ego' -and $effectiveBrowser -eq 'cdp') { 'browser' } else { $backend }
    $localSettings = @{
      MMU_BACKEND = $resolvedBackend; MMU_ALLOW_REAL_DATA = 'yes';
      MMU_ALLOW_MCP_LIVE_OUTPUT = 'no'; MMU_ALLOW_LOCAL_SNAPSHOT_MCP = 'no';
      MMU_EGO_TARGET = 'dedicated';
      MMU_BROWSER_BACKEND = $effectiveBrowser
    }
    if ($effectiveBrowser -eq 'cdp') {
      $localSettings['MMU_CDP_URL'] = if ($PSBoundParameters.ContainsKey('CdpPort') -or -not $env:MMU_CDP_URL) {
        "http://127.0.0.1:$CdpPort"
      } else {
        $env:MMU_CDP_URL
      }
    }
    foreach ($name in $localSettings.Keys) {
      $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
      [Environment]::SetEnvironmentVariable($name, $localSettings[$name], 'Process')
    }
  }
  if ($Action -eq 'verify-local') {
    if (-not $Preview) { Assert-CodexClosed }
    $periodicEpoch = $null
    $standalone = $null
    if ($Fast) {
      . (Join-Path $PSScriptRoot 'fast-acceptance.ps1')
      $standalone = Invoke-FastAcceptance
    }
    if ($WaitForSyncMinutes) {
      $begin = [DateTimeOffset]::UtcNow
      $log = Join-Path $env:LOCALAPPDATA 'MMU-Academic-Agent\runtime\periodic-status.log'
      do {
        Assert-CodexClosed
        if (Test-Path -LiteralPath $log -PathType Leaf) {
          foreach ($line in (Get-Content -LiteralPath $log -Tail 32 -Encoding UTF8)) {
            try { $entry = $line | ConvertFrom-Json -ErrorAction Stop } catch { continue }
            if ($entry.status -eq 'ok' -and $entry.last_successful_sync -gt $begin.ToUnixTimeSeconds()) {
              $periodicEpoch = $entry.last_successful_sync
            }
          }
        }
        if ($null -ne $periodicEpoch) { break }
        if ([DateTimeOffset]::UtcNow -ge $begin.AddMinutes($WaitForSyncMinutes)) {
          throw 'periodic_sync_unverified: no later periodic success appeared while Codex was closed.'
        }
        Start-Sleep -Seconds 5
      } while ($true)
    }
    $receipt = & $python -I @command
    $code = $LASTEXITCODE
    if ($code -eq 0) {
      if (-not $Preview) { Assert-CodexClosed }
      $result = $receipt | ConvertFrom-Json
      if ($null -ne $periodicEpoch) {
        if ($result.last_successful_sync -lt $periodicEpoch) {
          throw 'periodic_sync_unverified: the encrypted snapshot does not corroborate the log.'
        }
        $result | Add-Member -NotePropertyName periodic_success_while_closed -NotePropertyValue $periodicEpoch
      }
      if ($null -ne $standalone) {
        if ($result.last_successful_sync -lt $standalone.last_successful_sync) {
          throw 'standalone_sync_unverified: the encrypted snapshot does not corroborate the background receipt.'
        }
        $result | Add-Member -NotePropertyName standalone_success_while_closed -NotePropertyValue $standalone.last_successful_sync
        $result | Add-Member -NotePropertyName standalone_busy_retries -NotePropertyValue $standalone.busy_retries
      }
      $result | Add-Member -NotePropertyName codex_closed_verified -NotePropertyValue (-not $Preview)
      $result | ConvertTo-Json -Compress
    }
  } else {
    & $python -I @command
    $code = $LASTEXITCODE
  }
} finally {
  foreach ($name in $previous.Keys) {
    [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
  }
}
exit $code
