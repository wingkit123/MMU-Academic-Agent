function Get-MmuLogLanguage {
  param([string]$RuntimeDir)
  try {
    $config = Get-Content -LiteralPath (Join-Path $RuntimeDir 'academic-calendar.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
    if ($config.language -in 'zh','en') { return [string]$config.language }
  } catch {}
  if (Test-Path -LiteralPath (Join-Path $RuntimeDir 'calendar-sync-state.json') -PathType Leaf) { return 'zh' }
  if ((Get-UICulture).TwoLetterISOLanguageName -eq 'zh') { return 'zh' }
  return 'en'
}

function Get-MmuLogLabel {
  param([hashtable]$Labels, [string]$Key, [int]$LanguageIndex)
  if ($Key -and $Labels.ContainsKey($Key)) { return $Labels[$Key][$LanguageIndex] }
  if ($Key -match '^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$') { return ($Key -replace '[_-]', ' ') }
  return ''
}

function Write-MmuReadableSyncLog {
  param(
    [Parameter(Mandatory = $true)][string]$LogPath,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [ValidateSet('auto','zh','en')][string]$Language = 'auto'
  )
  if ($Language -eq 'auto') { $Language = Get-MmuLogLanguage -RuntimeDir (Split-Path -Parent $LogPath) }
  $index = if ($Language -eq 'zh') { 0 } else { 1 }
  $steps = @{
    start = @('开始同步','Sync started'); complete = @('同步结束','Sync finished')
    'fast-check' = @('轻量检查','Quick check'); 'snapshot-status' = @('快照状态','Snapshot status')
    refresh = @('刷新 eBwise','Refresh eBwise'); 'deep-sync' = @('同步课程公告','Sync course announcements')
    'fast-check-ack' = @('确认检查','Acknowledge check'); 'clic-tab-check' = @('检查 CLiC 页面','Check CLiC tab')
    'outlook-sync' = @('同步 Outlook','Sync Outlook'); 'teams-sync' = @('同步 Teams','Sync Teams')
    'calendar-write' = @('写入 Google Calendar','Write Google Calendar'); 'state-save' = @('保存同步状态','Save sync state')
    'update-check' = @('检查更新','Check for updates'); notify = @('Windows 通知','Windows notification')
  }
  $states = @{
    ok = @('成功','Success'); running = @('进行中','Running'); error = @('失败','Failed'); failed = @('失败','Failed')
    skipped = @('已跳过','Skipped'); blocked = @('已阻止','Blocked'); suppressed = @('冷却中','Suppressed')
    submitted = @('已提交','Submitted'); fresh = @('有效','Fresh'); stale = @('已过期','Stale')
    paused = @('已暂停','Paused'); unknown = @('未知','Unknown'); update_available = @('有新版本','Update available')
    absent = @('不存在','Absent'); not_expired = @('未过期','Not expired'); expired = @('已过期','Expired')
  }
  $fields = @{
    created_count = @('新增','Created'); updated_count = @('更新','Updated'); skipped_count = @('跳过','Skipped')
    unread_count = @('未读','Unread'); academic_count = @('课程相关','Academic')
    new_academic_count = @('新增课程消息','New academic'); items_count = @('消息数','Messages')
    discussions_cached = @('公告数','Announcements'); age_seconds = @('快照年龄（秒）','Snapshot age (seconds)')
    latest = @('最新版本','Latest version'); current = @('当前版本','Current version')
  }
  $reasons = @{
    login_required = @('需要重新登录','Sign-in required'); outlook_login_required = @('Outlook 需要重新登录','Outlook sign-in required')
    teams_login_required = @('Teams 需要重新登录','Teams sign-in required'); gcalendar_auth_required = @('日历需要授权','Calendar authorization required')
    cdp_unavailable = @('专用浏览器未连接','Dedicated browser unavailable'); user_control = @('浏览器正在手动使用','Browser is under manual control')
    sync_busy = @('已有同步正在运行','Another sync is running'); cooldown = @('通知处于冷却期','Notification cooldown')
    skip_calendar = @('已关闭日历写入','Calendar writes disabled'); gcalendar_unavailable = @('日历不可用','Calendar unavailable')
    outlook_tab_not_found = @('未找到 Outlook 页面','Outlook tab not found'); teams_tab_not_found = @('未找到 Teams 页面','Teams tab not found')
  }
  $lines = New-Object 'System.Collections.Generic.List[string]'
  $lines.Add(@('MMU 自动同步记录','MMU background sync log')[$index])
  $lines.Add(@('时间为本机时间。每行显示一个同步步骤。','Times are local. Each line shows a sync step.')[$index])
  $lines.Add('')
  $lastRun = $null
  $invalid = 0
  if (Test-Path -LiteralPath $LogPath -PathType Leaf) {
    foreach ($raw in (Get-Content -LiteralPath $LogPath -Tail 2000 -Encoding UTF8)) {
      try { $entry = $raw | ConvertFrom-Json -ErrorAction Stop } catch { $invalid++; continue }
      if (-not $entry -or -not $entry.step) { $invalid++; continue }
      if ($lastRun -and $entry.run_id -and $lastRun -ne $entry.run_id) { $lines.Add('') }
      if ($entry.run_id) { $lastRun = $entry.run_id }
      $time = @('时间未知','Time unknown')[$index]
      try { if ($entry.timestamp) { $time = ([DateTimeOffset]$entry.timestamp).ToLocalTime().ToString('yyyy-MM-dd HH:mm:ss') } } catch {}
      $step = Get-MmuLogLabel $steps ([string]$entry.step) $index
      $state = Get-MmuLogLabel $states ([string]$entry.status) $index
      if (-not $state) { $state = @('未知','Unknown')[$index] }
      $parts = New-Object 'System.Collections.Generic.List[string]'
      foreach ($key in $fields.Keys | Sort-Object) {
        $value = $entry.$key
        if ($null -ne $value -and ([string]$value -match '^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$')) {
          $parts.Add(('{0} {1}' -f $fields[$key][$index], $value))
        }
      }
      foreach ($key in @('error','reason','last_error')) {
        $label = Get-MmuLogLabel $reasons ([string]$entry.$key) $index
        if ($label) { $parts.Add($label) }
      }
      if ($entry.failed_step) {
        $failed = Get-MmuLogLabel $steps ([string]$entry.failed_step) $index
        if ($failed) { $parts.Add((@('失败步骤','Failed step')[$index] + ' ' + $failed)) }
      }
      $detail = if ($parts.Count) { '  ' + ($parts -join ' · ') } else { '' }
      $lines.Add(('{0}  {1}  {2}{3}' -f $time, $step, $state, $detail))
      if ($entry.events_may_exist_in_calendar -eq $true) {
        $lines.Add(@('  重试前请先检查 Google Calendar，部分事件可能已写入。','  Check Google Calendar before retrying. Some events may already exist.')[$index])
      } elseif ([string]$entry.error -eq 'gcalendar_auth_required') {
        $lines.Add(@('  请运行 .\mmu.cmd calendar-sync 完成日历授权。','  Run .\mmu.cmd calendar-sync to authorize Google Calendar.')[$index])
      } elseif ([string]$entry.error -match 'login|auth|expired') {
        $lines.Add(@('  建议在专用浏览器重新登录对应服务。','  Sign in again to the affected service in the dedicated browser.')[$index])
      } elseif ([string]$entry.error -match 'cdp_unavailable|browser') {
        $lines.Add(@('  建议运行 .\mmu.cmd start-browser。','  Run .\mmu.cmd start-browser.')[$index])
      }
    }
  }
  if ($invalid) { $lines.Add((@('无法解析的记录','Unreadable records')[$index] + ': ' + $invalid)) }
  if ($lines.Count -eq 3) { $lines.Add(@('暂无同步记录。','No sync records yet.')[$index]) }
  [IO.File]::WriteAllLines($OutputPath, $lines.ToArray(), (New-Object Text.UTF8Encoding($true)))
  return $OutputPath
}
