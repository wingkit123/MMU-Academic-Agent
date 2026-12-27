param(
  [Parameter(Position=0)]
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
  [switch]$Status,
  [switch]$Logout,
  [string]$ClientSecretsPath,
  [switch]$FromClic,
  [switch]$FromPlanner,
  [string]$SearchCourses,
  [string]$Term,
  [string]$InputPath,
  [string]$PreferencesPath,
  [ValidatePattern('^\d{2}:\d{2}$')][string]$NoEarlyBefore,
  [ValidatePattern('^\d{2}:\d{2}$')][string]$NoLateAfter,
  [ValidateSet('MON','TUE','WED','THU','FRI','SAT','SUN')][string[]]$DayOff,
  [ValidateRange(1,20)][int]$Top,
  [switch]$IncludeFull,
  [string]$HtmlOut,
  [switch]$Preview,
  [ValidateSet('all','deadlines','timetable')]
  [string]$Scope = 'all',
  [string]$OutputPath,
  [switch]$IncludeClic,
  [switch]$IncludeOutlook,
  [switch]$IncludeTeams,
  [switch]$SkipCalendar,
  [ValidatePattern('^[0-9a-f]{32}$')][string]$FastReceipt,
  [switch]$FastCheck,
  [switch]$NoFastCheck,
  [ValidateRange(10,60)]
  [int]$FastCheckIntervalMinutes = 15,
  [switch]$ReplaceOptions,
  [switch]$Json,
  [switch]$List,
  [string[]]$Enable,
  [string[]]$Disable,
  [switch]$DeleteCache,
  [string]$PdfPath,
  [ValidatePattern('^[A-Za-z]{2,5}[0-9]{3,5}[A-Za-z]?$')]
  [string]$CourseCode,
  [ValidatePattern('^[0-9]{4}-[0-9]{2}-[0-9]{2}$')]
  [string]$Week1Monday,
  [switch]$All,
  [switch]$RunNow,
  [switch]$Uninstall,
  [switch]$Timetable,
  [switch]$AcceptTimetable,
  [ValidateSet('zh','en')]
  [string]$Language,
  [switch]$Check,
  [switch]$Yes,
  [ValidateLength(1,254)]
  [string]$CalendarId,
  [ValidateSet('active','balanced','quiet')]
  [string]$ReminderProfile,
  [ValidateLength(1,100)]
  [string]$EventReminders
)
$ErrorActionPreference = 'Stop'
$knownActions = @('setup','configure','doctor','enroll','syllabus-import','syllabus-list','syllabus-remove','set-week1','set-language','start-mock','start-browser','browser-status','status','stop','relogin','rollback','verify-local','snapshot-status','sync-status','changes','content-status','coverage-status','deadlines','deadline-cache-status','courses','assignments','materials','forums','verify-projections','verify-deadline-source','probe-content','refresh-tracked','refresh-open-content','capture-rendered','capture-attachment','cached-attachment','probe-other-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle','refresh','deep-sync','fast-check','clic-sync','capture-offered-classes','plan-timetable','outlook-sync','teams-sync','calendar-auth','calendar-sync','export-ics','weekly-digest','dashboard','sync-loop','pause','resume','verify-account', 'help', 'schedule', 'update')
function Show-MmuHelp([switch]$ListAll) {
  $lines = @(
    'MMU Academic Agent - run from this folder in a normal PowerShell window:',
    '',
    '  .\mmu.cmd setup                    First-time setup: browser, eBwise sign-in, account check',
    '  .\mmu.cmd configure                Enable/disable modules & manage cached data without re-running setup',
    '  .\mmu.cmd doctor                   Check everything and show the next step',
    '  .\mmu.cmd start-browser            Open the dedicated Chrome/Edge window (eBwise, Outlook & Teams)',
    '  .\mmu.cmd refresh                  Pull the latest eBwise courses and deadlines',
    '  .\mmu.cmd deep-sync                Pull active course announcements and assignments',
    '  .\mmu.cmd fast-check               Lightweight HTTP-only check for new announcements/deadlines',
    '  .\mmu.cmd dashboard                Private read-only page: today''s classes, deadlines, notices, attendance',
    '  .\mmu.cmd clic-sync                Pull CLIC timetable, attendance, and exam schedule',
    '  .\mmu.cmd teams-sync               Pull read-only Teams Web channel posts, assignments & meetings',
    '  .\mmu.cmd plan-timetable -FromPlanner Read My Planner and compare classes (Alpha)',
    '  .\mmu.cmd plan-timetable -SearchCourses "AAA1234,BBB1234" -Term "selected term" (Alpha)',
    '  .\mmu.cmd plan-timetable -FromClic Rank visible Class Search sections without enrolling (Alpha)',
    '  .\mmu.cmd calendar-sync            Connect Google Calendar if needed, then write deadlines and notices',
    '                                     (asks before writing when something is new or changed)',
    '  .\mmu.cmd calendar-auth -Status    Show the Google Calendar connection (-Logout to disconnect)',
    '  .\mmu.cmd calendar-sync -Timetable Write weekly CLIC classes to Google Calendar',
    '  .\mmu.cmd configure -CalendarId <id> Sync to another Google calendar (local setting, writes nothing)',
    '  .\mmu.cmd configure -ReminderProfile balanced  Fewer advance reminders: active, balanced or quiet',
    '  .\mmu.cmd configure -EventReminders "7d,1d,30m,0"  Google Calendar alerts on each event (up to 5; 0 = at start; default)',
    '  .\mmu.cmd export-ics               Save an .ics file for Google/Apple/Outlook calendar',
    '  .\mmu.cmd schedule -RunNow         Install 09:00/21:00 sync and run now (can write to Google)',
    '  .\mmu.cmd update                   Install the newest version from GitHub (-Check only looks)',
    '  .\mmu.cmd set-language -Language en Calendar & notification language: en or zh (default: Windows language)',
    '',
    'All commands: .\mmu.cmd help -All     Calendar details: docs\CALENDAR.md',
    'Add -Json to any command for raw JSON output.'
  )
  $lines | ForEach-Object { Write-Output $_ }
  if ($ListAll) {
    Write-Output ''
    Write-Output 'All commands (most are for troubleshooting or used by the AI assistant):'
    $script:knownActions | Where-Object { $_ -ne 'help' } | Sort-Object | ForEach-Object { Write-Output "  $_" }
  }
}
if (-not $Action -or $Action -eq 'help') {
  Show-MmuHelp -ListAll:$All
  exit 0
}
if ($Action -notin $knownActions) {
  [Console]::Error.WriteLine("Unknown command '$Action'. Run .\mmu.cmd help to see the commands.")
  exit 2
}
if (($Status -or $Logout -or $ClientSecretsPath) -and $Action -ne 'calendar-auth') { throw 'Use -Status, -Logout and -ClientSecretsPath only with calendar-auth.' }
if ($Logout -and ($Status -or $ClientSecretsPath)) { throw 'Use -Logout alone.' }
foreach ($key in 'FromClic','FromPlanner','SearchCourses','Term','InputPath','PreferencesPath','NoEarlyBefore','NoLateAfter','DayOff','Top','IncludeFull','HtmlOut') {
  if ($PSBoundParameters.ContainsKey($key) -and $Action -ne 'plan-timetable') { throw "Use -$key only with plan-timetable." }
}
if ($FromClic -and $InputPath) { throw 'Choose -FromClic or -InputPath.' }
if (([int][bool]$FromClic + [int][bool]$FromPlanner + [int][bool]$SearchCourses + [int][bool]$InputPath) -gt 1) { throw 'Choose one timetable source.' }
if ($SearchCourses -and !$Term) { throw 'Specify -Term exactly as displayed in CLiC.' }
if ($Term -and ($InputPath -or $FromClic)) { throw 'Use -Term with -SearchCourses, -FromPlanner or cached data.' }
if ($All) { throw 'Use -All only with help.' }
if (($Check -or $Yes) -and $Action -ne 'update') { throw 'Use -Check and -Yes only with update.' }
if (($RunNow -or $Uninstall) -and $Action -ne 'schedule') { throw 'Use -RunNow and -Uninstall only with schedule.' }
if ($RunNow -and $Uninstall) { throw 'Choose -RunNow or -Uninstall.' }
if (($Timetable -or $AcceptTimetable) -and $Action -ne 'calendar-sync') { throw 'Use -Timetable and -AcceptTimetable only with calendar-sync.' }
if ($AcceptTimetable -and $Preview) { throw '-AcceptTimetable writes nothing to Google Calendar; run it without -Preview.' }
if ($PSBoundParameters.ContainsKey('CalendarId') -and $Action -notin 'configure','calendar-sync') { throw 'Use -CalendarId only with configure or calendar-sync.' }
if ($PSBoundParameters.ContainsKey('ReminderProfile') -and $Action -ne 'configure') { throw 'Use -ReminderProfile only with configure.' }
if ($PSBoundParameters.ContainsKey('EventReminders') -and $Action -ne 'configure') { throw 'Use -EventReminders only with configure.' }
# A person at a terminal gets plain text. Scripts that read the result set MMU_OUTPUT=json or redirect stdout.
$humanOutput = -not $Json -and $env:MMU_OUTPUT -ne 'json'
if ($humanOutput) { try { $humanOutput = -not [Console]::IsOutputRedirected } catch { $humanOutput = $false } }
function Get-MmuPython {
  $portableExe = Join-Path (Split-Path $PSScriptRoot -Parent) 'portable\python.exe'
  if (Test-Path -LiteralPath $portableExe -PathType Leaf) { return $portableExe }
  return (Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe')
}
function Write-MmuResult([string]$Name, $Lines) {
  $text = @($Lines | ForEach-Object { [string]$_ })
  if (-not $humanOutput) { $text | ForEach-Object { Write-Output $_ }; return }
  $py = Get-MmuPython
  if (-not (Test-Path -LiteralPath $py -PathType Leaf)) { $text | ForEach-Object { Write-Output $_ }; return }
  $text | & $py -I -m mmu_agent.cli_human --render $Name
}
if ($Action -eq 'schedule') {
  # Wraps install-schedule.ps1 with -ExecutionPolicy Bypass: the default Restricted policy blocks running it directly.
  $installer = Join-Path $PSScriptRoot 'install-schedule.ps1'
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  if ($Uninstall) {
    $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File $installer -Uninstall
    $code = $LASTEXITCODE
    Write-MmuResult 'schedule' $out
    exit $code
  }
  $installArgs = @()
  if ($ReplaceOptions) { $installArgs += '-ReplaceOptions' }
  if ($PSBoundParameters.ContainsKey('IncludeOutlook')) {
    if ($IncludeOutlook) { $installArgs += '-IncludeOutlook' } else { $installArgs += '-NoOutlook' }
  }
  if ($PSBoundParameters.ContainsKey('IncludeTeams')) {
    if ($IncludeTeams) { $installArgs += '-IncludeTeams' } else { $installArgs += '-NoTeams' }
  }
  if ($PSBoundParameters.ContainsKey('SkipCalendar')) {
    if ($SkipCalendar) { $installArgs += '-SkipCalendar' } else { $installArgs += '-EnableCalendar' }
  }
  if ($PSBoundParameters.ContainsKey('FastCheck')) {
    if ($FastCheck) { $installArgs += '-FastCheck' } else { $installArgs += '-NoFastCheck' }
  } elseif ($NoFastCheck) {
    $installArgs += '-NoFastCheck'
  }
  if ($PSBoundParameters.ContainsKey('FastCheckIntervalMinutes')) {
    $installArgs += @('-FastCheckIntervalMinutes', [string]$FastCheckIntervalMinutes)
  }
  # Registering is idempotent and keeps the options of an existing task unless explicitly passed or -ReplaceOptions is set.
  $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File $installer @installArgs
  $code = $LASTEXITCODE
  Write-MmuResult 'schedule' $out
  if ($code -ne 0 -or -not $RunNow) { exit $code }
  $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File $installer -RunNow
  $code = $LASTEXITCODE
  Write-MmuResult 'schedule' $out
  exit $code
}
if ($Action -in 'start-browser','browser-status') {
  $launcher = Join-Path $PSScriptRoot 'launch-browser.ps1'
  $launchArgs = @('-Port', $CdpPort)
  if ($Action -eq 'browser-status') { $launchArgs += '-Status' }
  if ($IncludeClic -and $Action -eq 'start-browser') { $launchArgs += '-IncludeClic' }
  if ($Action -eq 'start-browser' -and $PSBoundParameters.ContainsKey('IncludeOutlook')) {
    $launchArgs += $(if ($IncludeOutlook) { '-IncludeOutlook' } else { '-NoOutlook' })
  }
  if ($Action -eq 'start-browser' -and $PSBoundParameters.ContainsKey('IncludeTeams')) {
    $launchArgs += $(if ($IncludeTeams) { '-IncludeTeams' } else { '-NoTeams' })
  }
  $psCmd = Get-Command pwsh -ErrorAction SilentlyContinue
  $psExe = if ($psCmd) { $psCmd.Source } else { 'powershell.exe' }
  $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File $launcher @launchArgs
  $code = $LASTEXITCODE
  Write-MmuResult $Action $out
  exit $code
}
$effectiveBrowser = if ($PSBoundParameters.ContainsKey('Browser')) {
  $Browser
} elseif ($env:MMU_BROWSER_BACKEND -in 'cdp','ego') {
  $env:MMU_BROWSER_BACKEND
} else {
  'cdp'
}
$python = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\python.exe'
$portable = Join-Path (Split-Path $PSScriptRoot -Parent) 'portable'
if (Test-Path -LiteralPath (Join-Path $portable 'python.exe') -PathType Leaf) {
  $python = Join-Path $portable 'python.exe'
  $env:PATH = "$portable;$env:PATH"
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
  [Console]::Error.WriteLine('Project virtual environment (.venv) is not installed yet.')
  [Console]::Error.WriteLine('Run .\bootstrap.cmd first to install Python/Node dependencies and run setup.')
  [Console]::Error.WriteLine('For a no-change preflight check, run: .\bootstrap.cmd -CheckOnly')
  exit 1
}
if ($Action -eq 'setup') {
  & (Join-Path $PSScriptRoot 'setup.ps1') -CdpPort $CdpPort
  exit $LASTEXITCODE
}
if ($Action -eq 'update') {
  $updateArgs = @('-I', '-m', 'mmu_agent.app_update', $(if ($Check) { 'check' } else { 'install' }))
  if ($Yes) { $updateArgs += '--yes' }
  # stdout carries the JSON result; prompts and progress go to stderr so they stay visible.
  $out = & $python @updateArgs
  $code = $LASTEXITCODE
  $line = @($out | ForEach-Object { "$_".Trim() } | Where-Object { $_.StartsWith('{') }) | Select-Object -Last 1
  $info = $null
  if ($line) { try { $info = $line | ConvertFrom-Json } catch {} }
  if ($code -eq 0 -and $info -and $info.status -eq 'updated') {
    $newCmd = Join-Path $info.install_path 'mmu.cmd'
    if (Get-ScheduledTask -TaskName 'MMU-eBwise-Academic-Sync' -ErrorAction SilentlyContinue) {
      # Point the background task at the new folder; existing options are kept.
      $prevOutput = $env:MMU_OUTPUT
      $env:MMU_OUTPUT = 'json'
      try { $null = & $newCmd schedule; $info | Add-Member -NotePropertyName schedule_moved -NotePropertyValue ($LASTEXITCODE -eq 0) }
      finally { if ($null -eq $prevOutput) { Remove-Item Env:\MMU_OUTPUT -ErrorAction SilentlyContinue } else { $env:MMU_OUTPUT = $prevOutput } }
    }
    $line = $info | ConvertTo-Json -Compress
  }
  Write-MmuResult 'update' $(if ($line) { $line } else { $out })
  exit $code
}
if ($Action -eq 'configure') {
  $configArgs = @('-I', '-m', 'mmu_agent.configure')
  if ($List) { $configArgs += '--list' }
  if ($Json) { $configArgs += '--json' }
  foreach ($m in @($Enable)) { if ($m) { $configArgs += '--enable', $m } }
  foreach ($m in @($Disable)) { if ($m) { $configArgs += '--disable', $m } }
  if ($DeleteCache) { $configArgs += '--delete-cache' }
  if ($PSBoundParameters.ContainsKey('CalendarId')) { $configArgs += @('--calendar-id', $CalendarId) }
  if ($PSBoundParameters.ContainsKey('ReminderProfile')) { $configArgs += @('--reminder-profile', $ReminderProfile) }
  if ($PSBoundParameters.ContainsKey('EventReminders')) { $configArgs += @('--event-reminders', $EventReminders) }
  & $python @configArgs
  exit $LASTEXITCODE
}
if ($Action -eq 'doctor') {
  $doctorArgs = @('-I', '-m', 'mmu_agent.doctor', '--cdp-url', "http://127.0.0.1:$CdpPort")
  if ($Json) { $doctorArgs += '--json' }
  & $python @doctorArgs
  exit $LASTEXITCODE
}
if ($Action -eq 'fast-check') {
  $fcArgs = @('-I', '-m', 'mmu_agent.fast_check', '--cdp-url', "http://127.0.0.1:$CdpPort")
  if ($FastReceipt) { $fcArgs += @('--ack', $FastReceipt) }
  if ($Preview) { $fcArgs += '--dry-run' }
  if ($humanOutput) { $fcArgs = @('-I', '-m', 'mmu_agent.cli_human', 'fast-check') + $fcArgs[1..($fcArgs.Count - 1)] }
  & $python @fcArgs
  exit $LASTEXITCODE
}
if (($WaitForSyncMinutes -or $Fast) -and $Action -ne 'verify-local') { throw 'Verification options apply only to verify-local.' }
if ($Preview -and $Action -notin 'verify-local','calendar-sync','clic-sync','outlook-sync','teams-sync','export-ics','syllabus-import','fast-check') { throw 'Preview applies only to verify-local, calendar-sync, clic-sync, outlook-sync, teams-sync, export-ics, syllabus-import, or fast-check.' }
if ($PdfPath -and $Action -ne 'syllabus-import') { throw 'Use -PdfPath only with syllabus-import.' }
if ($CourseCode -and $Action -notin 'syllabus-import','syllabus-remove') { throw 'Use -CourseCode only with syllabus-import or syllabus-remove.' }
if ($Action -eq 'syllabus-import' -and (-not $PdfPath -or -not $CourseCode)) { throw 'syllabus-import needs -PdfPath <file.pdf> and -CourseCode <e.g. MESF6223>.' }
if ($Action -eq 'syllabus-remove' -and -not $CourseCode) { throw 'syllabus-remove needs -CourseCode.' }
if (($Action -eq 'set-week1') -ne [bool]$Week1Monday) { throw 'Use -Week1Monday YYYY-MM-DD with set-week1.' }
if (($Action -eq 'set-language') -ne [bool]$Language) { throw 'Use -Language zh or -Language en with set-language.' }
if (($PSBoundParameters.ContainsKey('Scope') -or $OutputPath) -and $Action -ne 'export-ics') { throw 'Use -Scope and -OutputPath only with export-ics.' }
if ($IncludeClic -and $Action -ne 'start-browser') { throw 'Use -IncludeClic only with start-browser.' }
if ($IncludeOutlook -and $Action -notin 'start-browser','schedule') { throw 'Use -IncludeOutlook only with start-browser or schedule.' }
if ($IncludeTeams -and $Action -notin 'start-browser','schedule') { throw 'Use -IncludeTeams only with start-browser or schedule.' }
if ($SkipCalendar -and $Action -ne 'schedule') { throw 'Use -SkipCalendar only with schedule.' }
if (($FastCheck -or $NoFastCheck -or $PSBoundParameters.ContainsKey('FastCheckIntervalMinutes')) -and $Action -ne 'schedule') { throw 'Use -FastCheck, -NoFastCheck, and -FastCheckIntervalMinutes only with schedule.' }
if ($ReplaceOptions -and $Action -ne 'schedule') { throw 'Use -ReplaceOptions only with schedule.' }
if (($List -or $Enable -or $Disable -or $DeleteCache) -and $Action -ne 'configure') { throw 'Use -List, -Enable, -Disable, and -DeleteCache only with configure.' }
if ($LocalContent -and $Action -notin 'probe-content','courses','assignments','materials','forums','content-status','deadline-cache-status','verify-deadline-source','capture-rendered','capture-attachment','cached-attachment','capture-other-text','cached-other-text','cached-notebook','cached-description','assignment-bundle','clic-sync','outlook-sync','teams-sync') { throw 'This action does not support -LocalContent.' }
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
  'teams-sync' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.teams_sync', 'sync'); if ($Preview) { $command += '--dry-run' }; if ($LocalContent) { $command += '--local-content' } }
  'capture-offered-classes' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.timetable_planner', 'capture') }
  'plan-timetable' {
    $backend = 'snapshot'
    $command = @('-m','mmu_agent.timetable_planner','plan')
    if ($FromClic) { $command += '--from-clic' }
    if ($FromPlanner) { $command += '--from-planner' }
    if ($SearchCourses) { $command += @('--search-courses',$SearchCourses) }
    if ($Term) { $command += @('--term',$Term) }
    if ($InputPath) { $command += @('--input-path',$InputPath) }
    if ($PreferencesPath) { $command += @('--preferences-path',$PreferencesPath) }
    if ($NoEarlyBefore) { $command += @('--no-early-before',$NoEarlyBefore) }
    if ($NoLateAfter) { $command += @('--no-late-after',$NoLateAfter) }
    foreach ($day in $DayOff) { $command += @('--day-off',$day) }
    if ($Top) { $command += @('--top',"$Top") }
    if ($IncludeFull) { $command += '--include-full' }
    if ($HtmlOut) { $command += @('--html-out',$HtmlOut) }
  }
  'calendar-auth' {
    $command = @('-m', 'mmu_agent.gcal_auth')
    if ($Status) { $command += '--status' }
    if ($Logout) { $command += '--logout' }
    if ($ClientSecretsPath) { $command += @('--client-secrets-path', $ClientSecretsPath) }
  }
  'calendar-sync' {
    $backend = 'snapshot'
    $calendarAction = if ($Timetable -or $AcceptTimetable) { 'timetable' } else { 'sync' }
    $command = @('-m', 'mmu_agent.calendar_sync', $calendarAction)
    if ($Preview) { $command += '--dry-run' }
    if ($AcceptTimetable) { $command += '--accept-current' }
    if ($PSBoundParameters.ContainsKey('CalendarId')) { $command += @('--calendar-id', $CalendarId) }
  }
  'syllabus-import' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.syllabus_calendar', 'import', '--pdf', (Resolve-Path -LiteralPath $PdfPath).Path, '--course', $CourseCode.ToUpperInvariant()); if ($Preview) { $command += '--dry-run' } }
  'syllabus-list' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.syllabus_calendar', 'list') }
  'syllabus-remove' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.syllabus_calendar', 'remove', '--course', $CourseCode.ToUpperInvariant()) }
  'set-week1' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.syllabus_calendar', 'set-week1', '--date', $Week1Monday) }
  'set-language' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.syllabus_calendar', 'set-language', '--language', $Language) }
  'export-ics' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.ics_export', '--scope', $Scope); if ($OutputPath) { $command += '--output', $OutputPath }; if ($Preview) { $command += '--dry-run' } }
  'weekly-digest' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.calendar_sync', 'digest'); if ($Json) { $command += '--json' } }
  'dashboard' { $backend = 'snapshot'; $command = @('-m', 'mmu_agent.dashboard') }
  'sync-loop' { $backend = 'ego'; $command = @('-m', 'mmu_agent.snapshot_sync', 'loop', '--interval-minutes', $IntervalMinutes, '--append-status-log'); if ($TrackContent) { $command += '--track-content' }; if ($TrackOpenContent) { $command += '--track-open-content' } }
  'refresh-tracked' { $backend = 'ego'; $command = @('-m', 'mmu_agent.tracked_content') }
  'refresh-open-content' { $backend = 'ego'; $command = @('-m', 'mmu_agent.refresh_open_content') }
  'forums' { $backend = 'ego'; $command = @('-m', 'mmu_agent.forum_catalog'); if ($LocalContent) { $command += '--local-content' }; if ($CourseId) { $command += '--course-id', $CourseId }; if ($CourseOffset) { $command += '--course-offset', $CourseOffset }; if ($AnnouncementCandidates) { $command += '--announcement-candidates' } }
  'verify-account' { $backend = 'ego'; $command = @('-m', 'mmu_agent.account_enroll', '--verify-existing') }
  'enroll' { $backend = 'ego'; $command = @('-m', 'mmu_agent.account_enroll') }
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
      Write-MmuResult 'verify-local' ($result | ConvertTo-Json -Compress)
    }
  } elseif ($humanOutput) {
    & $python -I -m mmu_agent.cli_human $Action @command
    $code = $LASTEXITCODE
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
