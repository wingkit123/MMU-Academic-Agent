# 更新日志（简体中文）

`CHANGELOG.md` 的中文对照版，供[网站更新日志](https://wingkit123.github.io/MMU-Academic-Agent/changelog.html)中文模式使用（由 `scripts/build_changelog.py` 生成）。  
版本、小节和条目的顺序必须与 `CHANGELOG.md` 一致；缺少的条目在中文模式下显示英文原文。

## [v0.4.3] - 2026-12-30

在 Windows 通知与 Google 日历备注中直接标出截止/日程时间变动，并修复定时同步快照权限与补考公告误拦截问题。

### Added
- **截止/日程改期醒目提醒**：当 Google 日历同步检测到已有作业、测验或课程时间变动时，Windows 通知会直接列出改期明细（`旧时间 -> 新时间`，标注提前/延期，提前项优先显示），并在对应的 Google 日历事件备注中追加一行改期留痕。
- **新手快捷方式与反馈入口**：新增双击即用的 `Check-Status.cmd` 与 `Update-Agent.cmd`，优化 `bootstrap.cmd` 首次安装后的引导提示，并补充反馈入口。

### Fixed
- **定时同步快照 ACL 兼容**：允许非提权计划任务读取由管理员提权写入但仍为单用户严格权限的加密快照，并在后续写入时将快照所有者归正为当前用户。
- **补考公告历史日期误拦截**：忽略 `was held on ...` 等过去完成语境中的历史考试日期，避免补考通知触发 `ambiguous_correction` 误拦截日历写入。
- **Deep-sync CDP 稳定性**：将分组 CDP 抓取改为顺序执行，并对偶发 `request_failed` 自动重试一次。

---

## [v0.4.2] - 2026-12-27

PowerShell 启动专用浏览器时默认常驻 eBwise、Outlook 与 Microsoft Teams，并加强同步与登出保护。

### Improved
- **专用浏览器常驻标签页**：通过 PowerShell（`.\mmu.cmd start-browser` 或通知操作）启动专用 Chrome/Edge 时，现在默认打开并复用 **eBwise**、**Outlook** 与 **Microsoft Teams** 三个标签页。如需关闭可选标签，可传入 `-IncludeOutlook:$false` / `-IncludeTeams:$false`（或对 `launch-browser.ps1` 传入 `-NoOutlook` / `-NoTeams`）。
- **Mini Dashboard 扩展图标**：为 Chrome 侧边栏扩展补充工具栏图标。

### Fixed
- **日历写入预览校验**：写入 Google Calendar 前强制校验 `preview_hash`，防止预览与写入之间计划偏移。
- **单课程 deep-sync 缓存保留**：指定单门课程运行 `deep-sync` 时不再清空其他课程已缓存的公告。
- **Google 日历登出保护**：防止正在进行的 OAuth token 刷新在用户登出后重新写回凭证。

---

## [v0.4.1] - 2026-12-25

修正课程公告中的测验与考试日期解析。

### Fixed
- **考试周数关联**：避免把混合式学习周数误当成测验或考试周；公告中的线上测验、Tutorial Class 等地点描述仍能保留正确周数。
- **相对考试日期**：按公告最初发布时间和吉隆坡时区解析“明天”，避免把 `2.10pm` 这类带点时间误识别成日期。无法可靠判断的相对日期会留待核对。
- **重复考试公告**：相对日期公告与同一考试的明确日期公告在时间一致时只规划一个日历事件。

---

## [v0.4.0] - 2026-12-25

### Added
- **本地学习面板**：运行 `.\mmu.cmd dashboard` 可在私有只读页面查看缓存的课程日期、截止日期、公告和出勤。
- **学术更新提醒**：可选的快速检查会显示公告和截止日期的简短标题。Windows 通知发送失败后，下次检查会重试。
- **版本更新摘要**：更新通知和更新程序会显示 GitHub Release 的 Changes 部分中的简短摘要。
- **单独的日历**：`.\mmu.cmd configure -CalendarId "<日历 ID>"` 可保存一个 Google 日历（例如你自己创建的 "MMU Academic"），截止日期、公告和课表同步都会写入该日历。这只是本机设置，不会写入 Google；在你确认对新日历的第一次写入前，写入确认和自动更新都会关闭。原日历中的事件不会被移动或删除。每个日历有各自的本地同步状态。默认仍为 `primary`。
- **提醒强度**：将 `-ReminderProfile` 设为 `active`、`balanced` 或 `quiet`。例如，`.\mmu.cmd configure -ReminderProfile balanced`。`active`（默认）与之前版本相同。调低强度不会删除 Google Calendar 中已有的提醒事件。
- **日历通知**：每个事件最多可设五个提醒时间，范围为截止前四周至事件开始时。
- **Mini Dashboard 扩展**：可在专用 Chrome profile 中手动加载侧边栏扩展，查看本机捕获的 eBwise 和 CLiC 信息。
- **eBwise 登录恢复**：eBwise 确认登录过期后，计划同步最多尝试一次页面上的 Microsoft 365 登录，核对已绑定账号，再重试失败的检查。密码、账号选择和 MFA 提示仍由你处理。
- **源码安装要求 Node.js 20+**：升级 Node.js 后，可运行 `.\bootstrap.cmd -ForceReinstall` 更新已有的浏览器驱动。

## [v0.3.10] - 2026-12-23

无需先手动打开，即可从相关的未读 Outlook 课程通知中找到会议链接，同步日志也更易读。

### Improved
- **自动扫描未读课程会议通知**：Outlook Web 同步现会自动打开有限数量的相关未读课程会议通知并读取其中的会议链接，你无需再逐封手动选中。扫描的邮件数量与正文长度均有上限。以这种方式打开邮件可能会在 Outlook 中将其标记为已读。
- **会议链接校验**：扫描得到的会议链接同样须通过已批准域名校验，才会写入 Google Calendar；其他链接一律丢弃。
- **易读的同步日志**：同步日志现包含每次运行的通俗摘要，同时仍保留机器可读日志，便于排查问题。

---

## [v0.3.9] - 2026-12-23

保留 Outlook 课程通知中的在线会议链接，并写入 Google Calendar 事件。

### Fixed
- **Outlook 会议链接抓取**：Outlook Web 同步现会读取已读邮件以及阅读窗格中当前选中邮件（无论已读或未读）的有限长度 HTML 正文，保留此前只读纯文本时丢失的在线会议链接。抓取保持只读，绝不会主动打开未读邮件；只有你自己已选中的未读邮件才会被读取。
- **会议链接白名单校验**：仅保留已批准域名上的会议链接，其他链接一律丢弃。
- **日历描述与地点**：通过校验的会议链接会写入 Google Calendar 事件的描述与地点。

---

## [v0.3.8] - 2026-12-21

修复考试公告提及“撞课请于某日前发邮件”时触发 `ambiguous_correction` 误拦截日历同步的问题。

### Fixed
- **撞课申报邮件截止行过滤**：在显式考试/测验日期提取中忽略行政沟通/撞课申报行（例如 *“If you have any timetable clashes with the examination, kindly email me by or before 31 December 2026”*），不再误生成重复的 `(时间未公布)` 事件或导致 Google Calendar 同步被 `ambiguous_correction` 拦截。

---

## [v0.3.7] - 2026-12-21

更准确的调课/补课与 Outlook 跨行日程解析，防止 TBA 占位事件覆盖已有带时间日程，降低 CLiC 过期提醒频率，并改进 PowerShell/CMD 升级提示。

### Fixed
- **日历与 Outlook 解析准确率**：改进调课/补课与跨行时间表解析，支持从 `@mmu.edu.my` 发件人名称/邮箱匹配课程代码，剥离 Moodle 论坛发帖元信息头避免误抓发帖时间，并在已缓存完整讨论帖时跳过截断的 eBwise 通知邮件。
- **TBA 降级保护**：防止仅有日期的 `(time TBA)` / `(时间未公布)` 占位事件覆盖同一天已有的带时间 Google Calendar 事件，并暴露 `unparsed_high_signal` 高信号公告供手动核查。
- **CLiC 过期提醒冷却**：将 CLiC 登录过期 Windows 通知冷却周期调整为 7 天。
- **`doctor` PowerShell 提示**：为 `doctor` 输出中的 `mmu.cmd` 命令统一加上 `.\` 前缀，便于在 PowerShell 中直接复制运行。

### Improved
- **升级文档说明**：更新官网与 Installation Wiki，覆盖 PowerShell 和 CMD 两种方式，并提醒先进入解压目录再运行 `.\mmu.cmd update`。

---

## [v0.3.6] - 2026-12-20

修复 `fast-check` 在含简介的 Moodle 论坛页崩溃的问题，并在官网与 Wiki 补全一键更新说明。

### Fixed
- **`fast-check` 简介哈希崩溃**：修复 `mmu_agent/fast_check.py` 解析 `#intro` / `.activity-description` 时未定义变量 `node`（`NameError` / `F821`）导致的报错。

### Improved
- **更新文档补全**：在官网中英双语页面与 Installation Wiki 中补全 `.\mmu.cmd update` 一键更新说明。

---

## [v0.3.5] - 2026-12-20

补全 Moodle 论坛简介抓取与监控，修复跨行考试时间解析，并优化登录过期通知刷新行为。

### Improved
- **文档与官网界面优化**：调整学生指南页面的几何排版、动效与参数表文案。

### Fixed
- **全部论坛简介抓取与监控**：深度同步现会抓取所有 Moodle 论坛的 `#intro` / `.activity-description` 文本（无论是否有讨论帖），`fast-check` 也改为监控全部论坛并将简介哈希纳入变更检测。
- **跨行考试日期与时间解析**：考核公告中拆分成多行的 `Date:`、`Time:`（及 `Mode:`、`Venue:`、`Location:`、`Room:`）现会正确合并，不再误合并不同考核项或回落为 `08:00 (时间未公布)`。
- **可操作登录通知刷新**：恢复可操作的同步与登录通知，按 15 分钟计划任务周期删旧重弹过期提醒（恢复后自动清除），并在 eBwise `login_required` 时继续执行 CLiC 检查。

---

## [v0.3.4] - 2026-12-18

后台定时同步完全无窗口静默运行，降低专用浏览器内存占用，并优化登录过期通知冷却机制。

### Improved
- **定时同步静默提速**：计划任务通过无窗口 `.vbs` 包装器启动，Windows PowerShell 5.1 进程内直调 WinRT 发送通知，并直调 `fast-check` 减少额外壳进程开销。
- **专用浏览器省内存**：启动专用 Chrome / Edge 时自动开启内存节省 / 休眠标签页，后台同步结束后对最小化或后台浏览器进程执行工作集内存回收。
- **安装日历引导**：明确提示日历自动同步已默认开启，并将待完成的日历授权步骤置顶（#22）。

### Fixed
- **登录过期通知与冷却**：针对 eBwise（`login_required`、`cdp_unavailable`）、Outlook（`outlook_login_required`、`outlook_tab_not_found`）和 Teams（`teams_login_required`、`teams_tab_not_found`）异常增加 3 小时通知冷却，恢复同步后自动清除冷却状态。

---

## [v0.3.3] - 2026-12-17

一条命令更新，一条命令设置 Google Calendar，屏幕上不再显示 JSON。

### Added
- **一条命令更新**：`.\mmu.cmd update` 会下载最新版本，核对 SHA256 校验值，然后切换过去。数据和设置都会保留，旧版本留作备用。`.\mmu.cmd update -Check` 只检查不安装。
- **更新提醒**：定时同步每天检查一次 GitHub，每个新版本只弹一次 Windows 通知。`.\mmu.cmd doctor` 也会显示是否为最新版本。

### Improved
- **日历只需一条命令**：`.\mmu.cmd calendar-sync` 需要时会先登录 Google，再同步。只有新增或变动的事件才会在写入前询问。不再有单独的预览步骤。
- **纯文字输出**：命令显示易读的文字，不再显示 JSON。需要 JSON 时加上 `-Json`。

### Fixed
- **安装时的 Teams 同步**：Teams 同步失败时，安装程序会自动重试一次；Teams 页面较慢时，也不会再因每个团队 30 秒超时而失败。

---

## [v0.3.2] - 2026-12-16

日历事件和通知可选英文或中文，下载包和网站也更轻。

### Added
- **语言选项**：安装时会询问日历事件和 Windows 通知使用英文还是中文，之后也可在 `.\mmu.cmd configure` 中切换。未选择前，跟随 Windows 显示语言。已经同步过的用户保持中文，已有事件不会改变。

### Improved
- **下载包和网站更轻**：25.5 MB 的故事短片改由 GitHub Release 提供，不再放在仓库里，Windows ZIP 和网站都不再包含它。网站页眉和页脚改用 71 KB 的 logo，而不是 400 KB 的版本。

### Fixed
- **Calendar 登录提示**：登录后如果无法保存 Calendar 连接状态，现在会显示警告，而不是静默失败。

---

## [v0.3.1] - 2026-12-16

登记账号更省事，Google Calendar 步骤更清楚，CLiC 刷新更快。

### Added
- **自动识别 eBwise User ID（`#14`）**：`account_enroll` 会从已登录的专用浏览器读取你本人的 User ID 并请你确认；读不到时改为手动输入。

### Improved
- **deep sync 失败后的 Calendar 步骤（`#12`）**：Calendar 已连接但 deep sync 失败时，安装程序会按顺序列出要运行的命令。
- **Calendar 写入说明（`#13`）**：README 和安装程序说明“严格只读”限制的是 AI 助手，你仍可以自己写入 Calendar 事件。
- **CLiC 刷新更快**：CLiC 页面在网络空闲后立即继续，不再每次固定等待 11.5 秒。

### Fixed
- **发布前检查**：每次推送和 Pull Request 都会运行完整测试与 lint；发布构建改为运行全部测试，而不是只跑 6 个文件。4 个因同名而从未运行的 Teams 测试现在会运行。

---

## [v0.3.0] - 2026-12-15

同步更快、可选 15 分钟检查、自带 Windows 便携运行环境，以及明确的 Google Calendar 授权关卡。

### Added
- **自带运行环境的 Windows Release ZIP**：内置便携版 Python 3.15.2、Node.js 26.13.1、`playwright-core` 和 Google Calendar 桌面 OAuth 客户端，学生无需再手动安装 Python、Node.js 或 Git（`scripts/build_portable.py`）。
- **可选 15 分钟快速检查（`#7`）**：通过已验证的专用浏览器会话进行轻量 HTTPS 检查（`.\mmu.cmd fast-check`），状态经 DPAPI 加密并绑定账号；只有在 09:00 与 21:00 两次运行之间出现新的或变更的公告/截止日期时，才触发完整刷新。
- **可选 Google Calendar 自动写入（`#8`）**：`setup.ps1` 和 `.\mmu.cmd configure` 中有单独的授权关卡——须先查看首次预览并确认一次手动写入，才能开启之后的自动写入；任何 `review_required` 标记都会阻止自动写入。
- **并行门户同步**：所选的可选门户（CLiC、Outlook、Teams）同时运行，写入锁只需短暂排队（`scripts/portal-group.ps1`）。

### Improved
- **同步性能**：eBwise 课程详情分批抓取（最多 3 个并发请求），未变更的公告正文在 24 小时内复用。真实只读 eBwise 测试：5 门课刷新 `9.62s`，冷启动 deep sync `61.11s`，热启动 deep sync `30.08s`（34/34 帖子复用），快速检查 `4.91s`。
- **第 N 周日期解析（`#9`）**：结合配置的日期、公告内容和 CLiC 学期数据；随时可用 `.\mmu.cmd set-week1 -Week1Monday YYYY-MM-DD` 确认课表估算。
- **学生文档与网站**：更新 `README.md` 和 GitHub Pages（`EN` / `中文`），突出便携 ZIP 流程、15 分钟检查和 Calendar 授权规则。

### Fixed
- **打包终端中的浏览器可见性（`#6`）**：`scripts/launch-browser.ps1` 现在只校验专用 CDP 进程和标签页，不会激活无关的个人 Chrome/Edge 窗口；打包终端隐藏窗口时会给出清楚的指引。
- **Windows 与 CI 稳定性（`#9`）**：修复 `npm.cmd` 兼容性、离线 `pytest` 隔离，以及提权 Windows 下 `mmu_agent/snapshot_store.py` 的 `TokenOwner` ACL 检查。

---

## [v0.2.2] - 2026-12-15

Outlook 学术邮件同步到日历，并修复 Windows 任务计划程序的稳定性问题。

### Added
- **Outlook 学术邮件转入日历**：从已同步的 Outlook Web 邮件中提取学术截止/考核通知，经三级课程匹配后写入 `.ics` 和 Google Calendar 预览/同步。

### Fixed
- **任务计划注册（`0x80070057`）**：修复电脑名与用户名相同、或使用 Microsoft/AzureAD 账号时 `Register-ScheduledTask` 的 principal 处理（`scripts/install-schedule.ps1`）。

---

## [v0.2.1] - 2026-12-15

上手体验打磨，并修复 PowerShell 5.1 的稳定性问题。

### Improved
- **优先使用 Release ZIP**：一句话 AI 安装指引和 GitHub Pages 改为优先使用预打包的 Windows Release ZIP，内置 Google Calendar 桌面 OAuth 客户端。
- **安装向导、doctor 与每周摘要体验**：进度显示更清楚，可配置模块（`.\mmu.cmd configure`），每周摘要更易读。

### Fixed
- **PowerShell 5.1 退出码问题**：在 `Invoke-LiveSyncStep` 中缓存 `Process.Handle`，让 Windows PowerShell 5.1 在安装时能可靠读取子进程退出码。
- **缺少 GCal OAuth 时的保护**：源码用户没有 `gcal-client-secrets.json` 时，会得到清楚的指引。

---

## [v0.2.0] - 2026-12-13

学生体验 v2、只读 Microsoft Teams Web 同步，以及 2:46 故事短片。

### Added
- **只读 Microsoft Teams Web 同步**：新增第 16 个只读 MCP 工具（`get_teams_updates`）和 `.\mmu.cmd teams-sync`，支持 All Teams 网格轮询、多课程 DPAPI 缓存增量合并、可点击的 `open-teams` 恢复通知，并严格屏蔽 1 对 1 私聊。
- **原生 Google Calendar OAuth**：PKCE + Windows DPAPI 令牌存储，支持 REST API 并可回退到旧版 CLI。
- **课表规划器（Alpha）**：离线周视图，按空闲日和早课规则为下学期的课段组合打分（严格只读，不会自动选课）。
- **可续跑的 `bootstrap.cmd` 与学生 Wiki**：引导式 Windows 安装向导、可操作的 `mmu-agent://` 恢复通知、`docs/wiki/` 和 1080p 故事短片。

---

## [v0.1.0] - 2026-12-07

MMU Academic Agent 首个公开版本。

### Added
- **本地只读 eBwise 与 CLiC 同步**：通过专用 Chrome/Edge CDP 抓取，快照经 Windows DPAPI 加密并绑定账号，保存在本机（`%LOCALAPPDATA%\MMU-Academic-Agent`）。
- **截止日期对比与日历导出**：检测 eBwise 作业和公告中变动的截止日期，导出 `.ics`，并在改动任何事件前预览 Google Calendar 写入。
- **本地 MCP 服务器（`mmu-ebwise`）**：为本地 AI 助手（Antigravity、OpenAI Codex、Claude Code）提供只读 stdio MCP 工具。
