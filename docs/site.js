const TRANSLATIONS = {
  en: {
    pageTitle: "MMU Academic Agent — Local Read-Only Study Companion",
    skipLink: "Skip to main content",
    navFilm: "Film",
    navFeatures: "Product",
    navMcp: "MCP",
    navSafety: "Security",
    navStart: "Setup",
    navFaq: "FAQ",
    specLine: "v0.4.3 · WINDOWS 10 / 11 x64 · LOCAL DPAPI",
    heroTitleHtml: "When a <em class=\"ink-blue\">deadline moves,</em> know what changed.",
    heroLeadHtml: "Check eBwise deadlines, CLiC attendance and course notices in one place. MMU Academic Agent keeps a local copy on your PC. You decide what goes into Google Calendar.",
    downloadZip: "Download Windows ZIP",
    ctaStart: "Setup guide",
    ctaFilm: "Watch 2:46 Film",
    ctaGithub: "GitHub ↗",
    stat1Label: "Passwords stored",
    stat1Num: "0",
    stat2Label: "CLiC barring threshold",
    stat2Num: "80%",
    stat3Label: "Scheduled local sync",
    stat3Num: "09:00 · 21:00",
    stat4Label: "Read-only MCP tools",
    stat4Num: "16",
    filmTag: "STORY FILM · 02:46 · 1080P",
    filmHeadingHtml: 'When a lecturer <em class="ink-red-light">quietly moves</em> a deadline.',
    filmLead:
      "Follow one end-to-end workflow from eBwise announcement detection to previewed calendar diff and local AI Q&A.",
    story1Title: "Deadline shifted",
    story1Desc: "13 Dec → 10 Dec inside an eBwise announcement.",
    story2Title: "Local diff detected",
    story2Desc: "DPAPI snapshot catches the mismatch immediately.",
    story3Title: "Preview before write",
    story3Desc: "Inspect exact event changes before syncing.",
    story4Title: "Calendar & AI aligned",
    story4Desc: "Google Calendar, .ics, and 16 MCP tools stay fresh.",
    filmTranscriptSummary: "Read text summary of the 2:46 film",
    filmTranscriptBody:
      "The story film follows an MMU student whose lecturer posts a revised deadline in eBwise. MMU Academic Agent refreshes the local DPAPI-encrypted snapshot, flags the date discrepancy between eBwise and Google Calendar, lets the student preview the exact diff before writing, updates the calendar cleanly, monitors CLiC 80% attendance, and answers natural-language questions through 16 read-only MCP tools.",
    filmDownload: "GitHub Releases ↗",
    featuresKicker: "01 / WORKFLOW SPEC",
    featuresHeadingHtml: 'Four MM<span class="ink-red">U</span> workflows, <em class="ink-blue">verified locally.</em>',
    featuresLead:
      "Select a workflow to inspect the exact terminal output generated on your Windows PC.",
    f1Title: "eBwise deadline diff & calendar sync",
    f1Desc: "Compares eBwise due dates against your local snapshot; exports .ics or diffs Google Calendar before writing.",
    f2Title: "CLiC 80% attendance & exam radar",
    f2Desc: "Reads CLiC attendance percentages and exam venues on demand; flags any subject approaching the 80% barring threshold.",
    f3Title: "Teams course channels & Outlook notices",
    f3Desc: "Polls Teams course channels and Outlook academic mail for Windows toasts; 1:1 private DMs are blocked in code.",
    f4Title: "Offline timetable planner (Alpha)",
    f4Desc: "Ranks next-term timetable combinations offline by day-off and 8 AM rules — strictly read-only, zero auto-enrolling.",
    inspectorNote: "Illustrative synthetic sample — real data stays encrypted on your PC.",
    mcpKicker: "02 / MODEL CONTEXT PROTOCOL",
    mcpHeadingHtml: '16 read-only MCP tools, <em class="ink-red">zero write access</em>.',
    mcpLead:
      "Ready out of the box for Antigravity, OpenAI Codex, and Claude Code. Every user runs the 16-tool stdio MCP locally against their own encrypted snapshot — never shared across accounts.",
    mcpPrivacyBadge: "PER-USER LOCAL ISOLATION",
    mcpPrivacyText:
      "Wing Kit never sees your academic data. When you ask your AI a question, only the tool results your AI reads are sent to the AI provider you chose.",
    mcpTryLabel: "CLICK ANY PROMPT TO COPY",
    clickToCopy: "Copy",
    copiedShort: "Copied",
    mcpQ1: "“What’s due in the next 7 days, and did any lecturer move a deadline?”",
    mcpQ2: "“Check my CLiC attendance — am I close to the 80% barring line in any class?”",
    mcpQ3: "“Summarize this week’s eBwise & Teams announcements and my rooms tomorrow.”",
    mcpQ4: "“Build a realistic revision plan around my actual assignment briefs and exam dates.”",
    safetyKicker: "03 / SECURITY SPECIFICATION",
    safetyHeadingHtml: '<em class="ink-safe">Zero-write</em> boundary for your university account.',
    safetyLead: "No cloud backend, no password storage, and zero write endpoints for MMU portals.",
    s1Title: "Zero passwords stored",
    s1Body: "You sign in normally inside your dedicated Chrome/Edge window (including MFA). Credentials are never written to config files or transmitted anywhere.",
    s2Title: "Strictly read-only surface",
    s2Body: "There is no code to submit assignments, post to forums, drop/add subjects, or open Campus Finances / Personal Information.",
    s3Title: "Windows DPAPI local vault",
    s3Body: "Saved snapshots and optional Google Calendar OAuth tokens are encrypted with Windows DPAPI, tied to your Windows account and bound numeric Moodle ID.",
    s4Title: "Open-source & verifiable",
    s4Body: "100% MIT-licensed source code with 480+ automated tests. Every sync script and MCP tool can be audited directly on GitHub.",
    startKicker: "04 / GUIDED SETUP",
    startHeadingHtml: 'Running on Windows in <span class="hl-blue">under 5 minutes.</span>',
    startLead: "Choose your preferred path below, follow the 3 steps, and verify with a single doctor command.",
    browserRuleTag: "SESSION RULE",
    browserRuleTitle: "Keep the dedicated Chrome/Edge window minimized — not closed.",
    browserRuleBody: " Scheduled refreshes and optional 15-minute checks use this signed-in session. A closed browser pauses live checks.",
    tabAiLabel: "AI Assistant Setup",
    tabRecommended: "Optional",
    tabInstallerLabel: "Windows ZIP",
    tabCalendarLabel: "Calendar Only",
    chooseClientLabel: "AI Client",
    aiCheck1Title: "Copy the tailored setup prompt & paste it into your AI chat",
    aiCheck1Desc: "Checks the release checksum and tests the bundled runtime.",
    aiCheck2Title: "Double-click bootstrap.cmd and sign in",
    aiCheck2Desc: "Complete MMU MFA in the dedicated Chrome/Edge window, then minimize it.",
    aiCheck3Title: "Verify your local snapshot",
    aiCheck3Desc: "Run .\\mmu.cmd doctor. Verify health_check in your AI client.",
    copyBtn: "Copy Prompt",
    copiedMsg: "Prompt copied — paste into your AI chat.",
    copyFailMsg: "Auto-copy unavailable. Please copy from the box above.",
    cmdCopiedAnnounce: "Command copied.",
    promptCopiedAnnounce: "Prompt copied.",
    pathAStep1Title: "Extract the Windows x64 ZIP",
    pathAStep1: "Choose a new folder. Keep Chrome or Edge installed.",
    pathAStep2Title: "Double-click bootstrap.cmd",
    pathAStep2: "Python and Node.js are included. No Git or package installation required.",
    pathAStep3Title: "Sign in & verify with doctor",
    pathAStep3: "Select services and sign in yourself. Keep the dedicated window open, then check setup with doctor.",
    pathAStep4Title: "Update later with one command",
    pathAStep4: 'On v0.3.3 or newer, open your MMU-Academic-Agent folder in File Explorer, click the address bar, type powershell (or cmd), press Enter, then run .\\mmu.cmd update (not from C:\\Windows\\System32). Or replace the folder path — PowerShell: & "C:\\Users\\YourName\\MMU-Academic-Agent\\mmu.cmd" update · CMD: "C:\\Users\\YourName\\MMU-Academic-Agent\\mmu.cmd" update.',
    pathADownload: "Download v0.4.3 ZIP",
    pathAWiki: "Read Student Wiki ↗",
    pathCStep1Title: "Complete base setup & refresh",
    pathCStep1: "Run .\\bootstrap.cmd and sign in to eBwise in the dedicated browser window.",
    pathCStep2Title: "Export .ics or preview Google Calendar changes",
    pathCStep2: "Import .ics manually or run .\\mmu.cmd calendar-sync. It asks before writing.",
    pathCStep3Title: "Choose when to sync",
    pathCStep3: "Daily runs are at 09:00 and 21:00. Add 15-minute eBwise checks if needed. Automatic Calendar writes require separate consent after your first preview and confirmation.",
    pathCCalGuide: "Read Calendar & OAuth Guide ↗",
    progressDone: "done",
    faqKicker: "05 / FAQ",
    faqHeading: "Straight answers.",
    faqLead: "The five questions students and parents ask first.",
    q1: "Is this an official Multimedia University app?",
    a1: "No. MMU Academic Agent is an independent open-source project built by Wing Kit, unaffiliated with Multimedia University.",
    q2: "Why can't I close the dedicated Chrome/Edge window?",
    a2: "Because MMU Academic Agent never stores your MMU password or reads cookies from your personal browser. It reads eBwise/Teams only through the dedicated Chrome/Edge window you signed into yourself. Minimize it to the taskbar — if you close it, automatic 09:00 / 21:00 syncs pause and Windows sends a clickable notification to reopen it.",
    q3: "Can it run on my phone or Mac?",
    a3: "The sync engine runs on Windows 10/11 PCs using Windows DPAPI encryption, Task Scheduler, and desktop notifications. Once synced to Google Calendar or exported to .ics, all deadlines and classes appear automatically on iPhone, Android, and Mac.",
    q4: "Could an AI accidentally submit my assignment or enroll me in a class?",
    a4: "No. Every university portal script and all 16 MCP tools are strictly read-only. There are no write endpoints for submissions, forum posts, enrollment, or finances.",
    q5: "Do I need a paid AI subscription to use it?",
    a5: "Not at all. The deadline checker, weekly digest, .ics export, Google Calendar sync, and Windows notifications run completely standalone without any paid AI service.",
    roadKicker: "06 / Roadmap",
    roadHeading: "What's next.",
    roadLead: "Planned improvements shaped by MMU student feedback.",
    r1Title: "macOS native support (gauging student demand)",
    r1Body: "Today's sync engine relies on Windows DPAPI, Task Scheduler, and Windows notifications. Native macOS support (Keychain + launchd) is on our roadmap — submit a quick vote via the Feedback link below so we can prioritize it. In the meantime, Google Calendar sync already shows all deadlines and classes on Mac and iPhone.",
    r2Title: "Easier no-terminal experience for all faculties",
    r2Body: "We added double-click Check-Status.cmd and Update-Agent.cmd shortcuts, and plan a lightweight tray launcher plus clearer SmartScreen and sign-in recovery guidance so non-IT students never have to type PowerShell commands.",
    r3Title: "Timetable Planner · live CLiC validation",
    r3Body: "Graduating Timetable Planner from Alpha after verifying live CLiC term layouts, linked components, and seat checks with student testers.",
    r4Title: "More faculty announcement date formats",
    r4Body: "Lecturers across faculties format quiz and replacement-class notices differently. Share anonymized examples through our Feedback form to improve parser accuracy.",
    noticeTitle: "Before you download",
    noticeIndependent: "Independent student project. Not affiliated with or endorsed by Multimedia University (MMU).",
    noticeReq: "<strong>Requires:</strong> Windows 10 / 11 (x64) and Google Chrome or Microsoft Edge.",
    noticeAccess: "<strong>Read vs. write:</strong> eBwise, CLiC and all 16 MCP tools only read. Google Calendar is optional: you preview the first changes and confirm before anything is written. Automatic updates need separate permission.",
    noticeMore: "First run, how to stop, troubleshooting",
    noticeFirstTitle: "First run",
    noticeFirst: "Run <code>bootstrap.cmd</code>, choose services and sign in yourself in the dedicated window. To check the package without changing anything, run <code>.\\bootstrap.cmd -CheckOnly</code>. To preview calendar changes, run <code>.\\mmu.cmd calendar-sync -Preview</code>.",
    noticeStopTitle: "Stop or exit",
    noticeStop: "Run <code>.\\mmu.cmd pause</code> to pause syncing (<code>resume</code> restarts it), and <code>.\\mmu.cmd schedule -Uninstall</code> to remove background tasks. Then close the dedicated window. To disconnect Google, run <code>.\\mmu.cmd calendar-auth -Logout</code>.",
    noticeHelpTitle: "Troubleshooting",
    noticeHelp: "Start with <code>.\\mmu.cmd doctor</code>. Browser closed: <code>.\\mmu.cmd start-browser</code>. Session expired: sign in again, then <code>.\\mmu.cmd refresh</code>. WinError 17: use a normal PowerShell window.",
    noticeRepo: "GitHub repository ↗",
    noticeRelease: "v0.4.3 release notes and checksums ↗",
    filmAudioNote: "The film starts muted; use the player controls to turn sound on. English captions are part of the picture, and a text summary is below.",
    demoKicker: "SYNC SAFETY DEMO · FICTIONAL DATA",
    demoHeading: "A new time moves the event. A missing time does not erase it.",
    demoLead: "Two made-up courses show what calendar sync does with a changed notice.",
    demoBefore: "In your calendar",
    demoNotice: "New notice",
    demoAfter: "Result",
    demo1Title: "Case 1 · Reschedule",
    demo1Before: "CS101 Lecture Quiz 1 · 12 Jan, 10:00–12:00",
    demo1Notice: "“CS101 Quiz 1 moved to 14 Jan, 2–4pm.”",
    demo1After: "Updated: the same event moves to 14 Jan, 14:00–16:00. No duplicate is created.",
    demo2Title: "Case 2 · TBA keeps the original",
    demo2Before: "CS202 Midterm · 20 Jan, 14:00–16:00",
    demo2Notice: "“CS202 Midterm on 20 Jan, time TBA.”",
    demo2After: "Kept: the 14:00–16:00 event stays. It is not overwritten or deleted.",
    demoNote: "Illustration only. Nothing here connects to an account. Writes need your confirmation or your earlier permission for automatic updates. The TBA rule applies when the date is unchanged. Changes to weekly recurring class series are held for your review.",
    footerNote: "Independent open-source project by Wing Kit · Unaffiliated with Multimedia University · MIT License",
    footerRepo: "GitHub",
    footerWiki: "Wiki",
    footerRelease: "Releases",
    footerFeedback: "Feedback",
    footerSecurity: "Security",
    langSwitched: "Language switched to English.",
    navChangelog: "Changelog",
    releaseStripText: "Surfaces deadline and schedule time changes in Windows notifications and Google Calendar notes, and fixes scheduled-sync ACL and announcement-date blockers.",
    releaseStripLink: "Full changelog →",
    clPageTitle: "Changelog — MMU Academic Agent",
    clNavHome: "Home",
    clTitleHtml: "Release <em class=\"ink-blue\">Changelog.</em>",
    clLead: "Every student-facing improvement, performance gain, and Windows reliability fix — synced directly from CHANGELOG.md.",
    clSourceMd: "View CHANGELOG.md ↗",
    clLatest: "LATEST",
    clViewRelease: "GitHub Release",
    clViewCommits: "Commit History",
    clSecAdded: "Added",
    clSecImproved: "Improved",
    clSecFixed: "Fixed",
  },
  zh: {
    pageTitle: "MMU Academic Agent — 本地只读 MMU 学业助手",
    skipLink: "跳到主要内容",
    navFilm: "宣传片",
    navFeatures: "产品演示",
    navMcp: "MCP",
    navSafety: "安全架构",
    navStart: "引导安装",
    navFaq: "常见问题",
    specLine: "v0.4.3 · WINDOWS 10 / 11 x64 · 本机加密",
    heroTitleHtml: "作业<span class=\"ink-blue\">改期</span>了，<br>一眼看清哪里变了。",
    heroLeadHtml: "把 eBwise 截止日期、CLiC 出勤记录和课程公告放在一起看。资料加密保存在你的电脑上，是否同步到 Google 日历由你决定。",
    downloadZip: "下载 Windows 便携包",
    ctaStart: "安装指南",
    ctaFilm: "观看 2:46 宣传片",
    ctaGithub: "GitHub ↗",
    stat1Label: "密码存储数量",
    stat1Num: "0",
    stat2Label: "CLiC 出勤警戒线",
    stat2Num: "80%",
    stat3Label: "本地定时同步",
    stat3Num: "09:00 · 21:00",
    stat4Label: "只读 MCP 工具",
    stat4Num: "16",
    filmTag: "官方故事宣传片 · 02:46 · 1080P",
    filmHeadingHtml: '当老师在公告里<span class="ink-red-light">悄悄提前</span>了截止日期。',
    filmLead:
      "完整呈现从 eBwise 变更捕捉、日历 Diff 预览确认，到本机 AI 问答的端到端真实工作流。",
    story1Title: "截止日期提前",
    story1Desc: "老师在 eBwise 公告将提交日从 12月13日 改为 12月10日。",
    story2Title: "本机识别差异",
    story2Desc: "刷新 DPAPI 加密快照，立刻标出时间冲突。",
    story3Title: "写入前先预览",
    story3Desc: "逐条确认将要变更的日程，拒绝静默误改。",
    story4Title: "日历与 AI 同步",
    story4Desc: "Google 日历、.ics 与 16 个只读 MCP 实时一致。",
    filmTranscriptSummary: "展开阅读 2 分 46 秒宣传片文字简介",
    filmTranscriptBody:
      "短片以一名 MMU 学生的真实周常为主线：老师在 eBwise 修改了作业截止日期，MMU Academic Agent 刷新本地 DPAPI 加密快照后识别出日期差异，先给学生预览变更明细，再安全更新至 Google 日历，同时盯紧 CLiC 80% 出勤红线，并支持通过 16 个只读 MCP 工具用自然语言随时向 AI 提问。",
    filmDownload: "GitHub Releases ↗",
    featuresKicker: "01 / 本地输出规格",
    featuresHeadingHtml: '四条 MMU 本地工作流，<span class="ink-blue">输出可逐行核对。</span>',
    featuresLead:
      "点击左侧工作流，直接查看本机终端生成的真实输出格式。",
    f1Title: "eBwise 改期 Diff 与日历同步",
    f1Desc: "对比 eBwise 作业/公告日期与本机快照；导出 .ics 或先预览 Diff 再写入 Google 日历。",
    f2Title: "CLiC 80% 出勤红线与考场雷达",
    f2Desc: "按需读取 CLiC 出勤率与考场座位；自动标出逼近 80% 禁考红线的课程。",
    f3Title: "Teams 课程频道与 Outlook 通知",
    f3Desc: "巡检 Teams 课程频道与 Outlook 学术邮件并发 Windows 通知；1 对 1 私聊在代码层硬拦截。",
    f4Title: "离线排课对比器（Alpha）",
    f4Desc: "按无课日、避开早八与空堂规则离线评分排课；严格只读，绝不自动选课。",
    inspectorNote: "以上为模拟演示数据——你的真实数据仅加密保存在本机。",
    mcpKicker: "02 / MODEL CONTEXT PROTOCOL",
    mcpHeadingHtml: '16 个只读 MCP 工具，<span class="ink-red">零写入权限</span>。',
    mcpLead:
      "开箱支持 Antigravity、OpenAI Codex 与 Claude Code。每位用户在自己电脑本地运行 16 个只读 stdio 工具，账号与数据完全隔离。",
    mcpPrivacyBadge: "一人一机 · 本地完全隔离",
    mcpPrivacyText:
      "开发者（Wing Kit）完全看不到任何人的数据。当你向 AI 提问时，只有 AI 读取到的查询结果会发往你自己选择的 AI 服务商。",
    mcpTryLabel: "点击任意提问即可复制",
    clickToCopy: "复制",
    copiedShort: "已复制",
    mcpQ1: "「未来 7 天我要交什么作业？有没有老师临时改期？」",
    mcpQ2: "「帮我查一下 CLiC 出勤率，哪门课快跌破 80% 禁考红线了？」",
    mcpQ3: "「总结这周 eBwise 和 Teams 频道的老师公告，并告诉我明天在哪上课。」",
    mcpQ4: "「结合我真实的作业要求和考试时间，帮我排一份这周的复习计划。」",
    safetyKicker: "03 / 安全规格书",
    safetyHeadingHtml: '针对校园账号的<span class="ink-safe">零写入</span>安全边界。',
    safetyLead: "无云端后端、零密码存储、对学校教务系统零写入接口。",
    s1Title: "绝不保存学校密码",
    s1Body: "你在自己的专用 Chrome/Edge 窗口中完成正常登录与 MFA 验证，密码不落盘、不上传。",
    s2Title: "严格只读攻击面",
    s2Body: "代码中不存在提交作业、论坛发帖、增删课程的功能，且明确屏蔽财务与个人敏感页面。",
    s3Title: "本机 Windows DPAPI 加密",
    s3Body: "课程快照与可选 Google 日历令牌均以 Windows DPAPI 本地加密，绑定当前账户与数字 Moodle ID。",
    s4Title: "完全开源，随时可审",
    s4Body: "100% MIT 开源协议并附带 480+ 项自动化测试，每一行抓取与 MCP 代码均可在 GitHub 审查。",
    startKicker: "04 / 交互式引导安装",
    startHeadingHtml: '<span class="hl-blue">5 分钟</span>在 Windows 上跑起来。',
    startLead: "选择适合你的方式，按 3 步完成配置，最后用一条 doctor 命令验收。",
    browserRuleTag: "窗口规则",
    browserRuleTitle: "请保持专用 Chrome/Edge 窗口最小化——不要点关闭。",
    browserRuleBody: " 定时同步和可选的 15 分钟检查都依赖该登录会话。关闭窗口后，实时检查会暂停。",
    tabAiLabel: "AI 助手一键部署",
    tabRecommended: "可选",
    tabInstallerLabel: "Windows 便携包",
    tabCalendarLabel: "纯日历模式",
    chooseClientLabel: "AI 客户端",
    aiCheck1Title: "复制下方专属提示词，粘贴发给你的 AI 助手",
    aiCheck1Desc: "核对压缩包校验值，并检查内置运行环境。",
    aiCheck2Title: "双击 bootstrap.cmd，按提示登录",
    aiCheck2Desc: "完成 MMU MFA 登录验证后最小化窗口即可。",
    aiCheck3Title: "检查本机快照",
    aiCheck3Desc: "运行 .\\mmu.cmd doctor，再在 AI 客户端检查 health_check。",
    copyBtn: "复制提示词",
    copiedMsg: "已复制提示词，直接粘贴到 AI 对话框即可。",
    copyFailMsg: "自动复制失败，请手动选中上方内容复制。",
    cmdCopiedAnnounce: "命令已复制。",
    promptCopiedAnnounce: "示例提问已复制。",
    pathAStep1Title: "解压 Windows x64 便携包",
    pathAStep1: "解压到新文件夹，电脑上需有 Chrome 或 Edge。",
    pathAStep2Title: "双击运行 bootstrap.cmd",
    pathAStep2: "已包含 Python 和 Node.js，无需另装 Git 或依赖包。",
    pathAStep3Title: "登录专用浏览器并用 doctor 验收",
    pathAStep3: "选择服务并亲自登录。保持专用窗口开启，用 doctor 检查状态。",
    pathAStep4Title: "后续一键更新版本",
    pathAStep4: 'v0.3.3 及以上请打开 MMU-Academic-Agent 解压目录，点击地址栏输入 powershell（或 cmd）回车，再运行 .\\mmu.cmd update（勿在 C:\\Windows\\System32 下运行）。若从开始菜单打开，请将路径替换为实际目录——PowerShell：& "C:\\Users\\YourName\\MMU-Academic-Agent\\mmu.cmd" update；CMD："C:\\Users\\YourName\\MMU-Academic-Agent\\mmu.cmd" update。',
    pathADownload: "下载 v0.4.3 便携包",
    pathAWiki: "查看学生 Wiki ↗",
    pathCStep1Title: "完成基础安装并刷新快照",
    pathCStep1: "运行 .\\bootstrap.cmd 并在专用浏览器窗口登录 eBwise。",
    pathCStep2Title: "导出 .ics 或预览 Google 日历变更",
    pathCStep2: "手动导入 .ics，或运行 .\\mmu.cmd calendar-sync，写入前会先问你。",
    pathCStep3Title: "选择同步频率",
    pathCStep3: "每天 09:00 和 21:00 完整同步，也可每 15 分钟检查 eBwise 公告与截止日期。首次预览并确认写入后，另行授权才能自动更新日历。",
    pathCCalGuide: "查看日历与 OAuth 配置指南 ↗",
    progressDone: "已完成",
    faqKicker: "05 / 常见问题",
    faqHeading: "直白解答。",
    faqLead: "同学和家长最先会问的 5 个问题。",
    q1: "这是多媒体大学（MMU）官方出品的软件吗？",
    a1: "不是。MMU Academic Agent 是由 Wing Kit 开发的独立开源项目，与 Multimedia University 官方无隶属关系。",
    q2: "为什么不能关闭专用 Chrome / Edge 窗口？",
    a2: "因为这个工具绝不保存你的学校密码，也不会读取你日常浏览器的 Cookie。它只能通过你亲手登录好的专用窗口获取只读数据。最小化到任务栏即可；若不慎关闭，自动同步会暂停，Windows 会弹出可点击的通知提醒你一键重开。",
    q3: "手机或 Mac 电脑能用吗？",
    a3: "同步程序运行在 Windows 10/11 上（使用 Windows DPAPI 本地加密、计划任务与桌面通知）。一旦同步到 Google 日历或导出 .ics，iPhone、Android 和 Mac 日历都会自动显示全部截止日期与课表。",
    q4: "AI 助手会不会误操作帮我交作业或者退课？",
    a4: "不会。全部抓取脚本和 16 个 MCP 工具严格只读，代码中不存在提交作业、发帖、选课或访问财务页面的写入接口。",
    q5: "需要买付费 AI 会员才能用吗？",
    a5: "完全不需要。截止日期检查、每周简报、.ics 导出、Google 日历同步和桌面提醒均可独立免费运行。",
    roadKicker: "06 / 后续计划",
    roadHeading: "未来改进方向。",
    roadLead: "根据 MMU 同学的真实反馈持续迭代。",
    r1Title: "原生 macOS 支持（正在统计同学需求）",
    r1Body: "目前同步程序依赖 Windows DPAPI、计划任务与桌面通知。原生 macOS 适配（Keychain + launchd）已列入后续计划——欢迎通过下方反馈入口投票。现阶段同步到 Google 日历后，Mac 和 iPhone 日历已可直接查看所有截止日期与课表。",
    r2Title: "零命令行体验优化（面向全校各学院）",
    r2Body: "现已新增双击即用的 Check-Status.cmd 与 Update-Agent.cmd 快捷方式，后续计划推出轻量托盘启动器及更直观的 SmartScreen / 登录恢复指引，让非 IT 学院同学完全不用敲 PowerShell。",
    r3Title: "选课排课器（Timetable Planner）真实 CLiC 验证",
    r3Body: "在真实 CLiC 选课页面完成关联组件与空位校验后，将排课器从 Alpha 推进到正式版。",
    r4Title: "适配更多学院的公告日期写法",
    r4Body: "不同学院 Lecturer 写 Quiz、考试和调课通知的格式各异。欢迎通过反馈表提交脱敏例子，帮我们持续提高解析准确率。",
    noticeTitle: "下载前请看",
    noticeIndependent: "学生独立项目，与 Multimedia University（MMU）无隶属关系，也未获其认可或背书。",
    noticeReq: "<strong>系统要求：</strong>Windows 10 / 11（x64），并装有 Google Chrome 或 Microsoft Edge。",
    noticeAccess: "<strong>读取与写入：</strong>eBwise、CLiC 与全部 16 个 MCP 工具只读取数据。Google 日历为可选功能：首次写入前先预览变更，经你确认才会写入；自动更新需另行授权。",
    noticeMore: "首次运行、停止方法与故障排查",
    noticeFirstTitle: "首次运行",
    noticeFirst: "运行 <code>bootstrap.cmd</code>，选择服务，并在专用窗口中亲自登录。只想检查安装包、不做任何改动，请运行 <code>.\\bootstrap.cmd -CheckOnly</code>。预览日历变更请运行 <code>.\\mmu.cmd calendar-sync -Preview</code>。",
    noticeStopTitle: "停止与退出",
    noticeStop: "运行 <code>.\\mmu.cmd pause</code> 暂停同步（<code>resume</code> 恢复），运行 <code>.\\mmu.cmd schedule -Uninstall</code> 移除后台任务，然后关闭专用窗口。断开 Google 连接请运行 <code>.\\mmu.cmd calendar-auth -Logout</code>。",
    noticeHelpTitle: "故障排查",
    noticeHelp: "先运行 <code>.\\mmu.cmd doctor</code>。浏览器已关闭：<code>.\\mmu.cmd start-browser</code>。登录过期：重新登录后运行 <code>.\\mmu.cmd refresh</code>。出现 WinError 17：改用普通 PowerShell 窗口。",
    noticeRepo: "GitHub 仓库 ↗",
    noticeRelease: "v0.4.3 发布说明与校验值 ↗",
    filmAudioNote: "影片默认静音，可用播放器控件开启声音。画面内含英文字幕，下方提供文字简介。",
    demoKicker: "同步安全演示 · 虚构数据",
    demoHeading: "时间改了，日程跟着改；时间未公布，原日程保留。",
    demoLead: "用两门虚构课程演示：公告变化时，日历同步会怎么做。",
    demoBefore: "日历现有日程",
    demoNotice: "新公告",
    demoAfter: "结果",
    demo1Title: "案例 1 · 改期",
    demo1Before: "CS101 课堂 Quiz 1 · 1月12日 10:00–12:00",
    demo1Notice: "“CS101 Quiz 1 改到 1月14日下午 2–4 点。”",
    demo1After: "已更新：同一条日程移到 1月14日 14:00–16:00，不会产生重复日程。",
    demo2Title: "案例 2 · 时间待定，保留原日程",
    demo2Before: "CS202 期中考 · 1月20日 14:00–16:00",
    demo2Notice: "“CS202 期中考 1月20日，时间待定（TBA）。”",
    demo2After: "已保留：14:00–16:00 的原日程不变，不会被覆盖或删除。",
    demoNote: "仅为示意，本页不连接任何账号。写入需经你确认，或事先授权自动更新。“时间待定”保护适用于日期未变的情况。每周重复课程的时间变动会暂停写入，等你核对。",
    footerNote: "Wing Kit 开发的独立开源项目 · 与 Multimedia University 无关 · MIT 协议",
    footerRepo: "GitHub",
    footerWiki: "Wiki",
    footerRelease: "Releases",
    footerFeedback: "反馈与建议",
    footerSecurity: "安全说明",
    langSwitched: "页面语言已切换为简体中文。",
    navChangelog: "更新日志",
    releaseStripText: "在 Windows 通知与 Google 日历备注中直接标出截止/日程改期明细，并修复定时同步权限与补考公告误拦截问题。",
    releaseStripLink: "查看完整更新日志 →",
    clPageTitle: "更新日志 — MMU Academic Agent",
    clNavHome: "首页",
    clTitleHtml: "版本<em class=\"ink-blue\">更新日志</em>。",
    clLead: "记录每个版本的功能演进、同步提速与 Windows 稳定性修复，直接由仓库 CHANGELOG.md 生成。",
    clSourceMd: "查看 CHANGELOG.md ↗",
    clLatest: "最新",
    clViewRelease: "GitHub 发布页",
    clViewCommits: "提交记录",
    clSecAdded: "新增",
    clSecImproved: "优化",
    clSecFixed: "修复",
  },
};

const INSPECTOR_DATA = {
  deadlines: {
    cmd: ".\\mmu.cmd calendar-sync",
    badge: "DIFF PREVIEW",
    headEn: "EBWISE → GOOGLE CALENDAR DIFF (NO CHANGES WRITTEN YET)",
    headZh: "EBWISE → GOOGLE 日历变更预览（尚未写入）",
    rows: [
      { k: "TCP2101 · Lab Report 2", v: "13 Dec → 10 Dec  [-3d MOVED]", cls: "term-warn" },
      { k: "CDS2201 · Quiz 3", v: "15 Dec 23:59  [NEW EVENT]", cls: "term-safe" },
      { k: "TDS2111 · Group Proposal", v: "18 Dec 17:00  [UNCHANGED]", cls: "" },
      { k: "ICS export path", v: "local\\exports\\mmu-deadlines.ics", cls: "" },
      { k: "Snapshot vault", v: "DPAPI encrypted · bound Moodle ID", cls: "" },
      { k: "Write status", v: "Dry-run preview · 0 events modified", cls: "term-safe" },
    ],
  },
  attendance: {
    cmd: ".\\mmu.cmd clic-sync --attendance",
    badge: "80% RADAR",
    headEn: "CLIC RECORDED ATTENDANCE · BARRING THRESHOLD 80.0%",
    headZh: "CLIC 已记录出勤率 · 禁考红线 80.0%",
    rows: [
      { k: "CDS2201 · Data Mining (TT2L)", v: "81.2%  [WATCH · 1 ABSENCE LEFT]", cls: "term-alert" },
      { k: "TCP2101 · Algorithms (TC1L)", v: "91.7%  [SAFE]", cls: "term-safe" },
      { k: "TDS2111 · Machine Learning", v: "94.4%  [SAFE]", cls: "term-safe" },
      { k: "Exam venue check", v: "FCI-CR2014 · Released 12 Dec", cls: "" },
      { k: "Portal guard", v: "Finances & Personal Info blocked", cls: "" },
      { k: "Last CLiC refresh", v: "Local snapshot · verified", cls: "term-safe" },
    ],
  },
  teams: {
    cmd: ".\\mmu.cmd refresh -IncludeTeams -IncludeOutlook",
    badge: "PRIVACY GUARD",
    headEn: "COURSE CHANNELS & ACADEMIC MAIL (READ-ONLY POLL)",
    headZh: "课程频道与学术邮件巡检（严格只读）",
    rows: [
      { k: "Teams · TCP2101 General", v: "New post: Lab 4 rubric updated", cls: "term-warn" },
      { k: "Outlook · FCI Academic", v: "1 unread: Final exam seating PDF", cls: "" },
      { k: "Teams · 1:1 Private Chats", v: "BLOCKED BY GUARD (NEVER READ)", cls: "term-safe" },
      { k: "Merge cache", v: "Deduplicated across eBwise + Teams", cls: "" },
      { k: "Schedule cadence", v: "09:00 & 21:00 local Windows Task", cls: "" },
      { k: "Desktop notification", v: "Dispatched via Windows Toast", cls: "term-safe" },
    ],
  },
  planner: {
    cmd: ".\\mmu.cmd plan-timetable -FromPlanner -DayOff FRI",
    badge: "ALPHA · OFFLINE",
    headEn: "TOP CONSTRAINT-RANKED COMBINATION (ZERO AUTO-ENROLL)",
    headZh: "约束打分最优排课方案（纯离线，绝不自动选课）",
    rows: [
      { k: "Rank #1 · Score 96 / 100", v: "FRI OFF · 0 early 08:00 slots", cls: "term-safe" },
      { k: "MON / WED", v: "10:00–12:00 TC1L · 14:00–16:00 TT2L", cls: "" },
      { k: "TUE / THU", v: "10:00–13:00 Lab · 1h gap max", cls: "" },
      { k: "Conflict check", v: "0 lecture / tutorial overlaps", cls: "term-safe" },
      { k: "Output artifact", v: "Interactive offline HTML week grid", cls: "" },
      { k: "Enrollment guard", v: "Read-only · confirm live in CLiC", cls: "term-warn" },
    ],
  },
};

const CLIENT_PROMPTS = {
  antigravity: {
    labelEn: "Antigravity · Auto-loads .agents/plugins/mmu-academic-agent/",
    labelZh: "Antigravity · 自动加载工作区插件 .agents/plugins/mmu-academic-agent/",
    step5:
      "5. Antigravity auto-loads `.agents/plugins/mmu-academic-agent/` from this workspace. Verify `health_check` reports a fresh local snapshot.",
  },
  codex: {
    labelEn: "OpenAI Codex · Merge config.example.toml into ~/.codex/config.toml",
    labelZh: "OpenAI Codex · 将 config.example.toml 合并进 ~/.codex/config.toml",
    step5:
      "5. Register the read-only `mmu-ebwise` stdio MCP server by merging `config.example.toml` into `%USERPROFILE%\\.codex\\config.toml` (pointing to `portable\\python.exe -I -m mmu_agent.local_snapshot_stdio`). Verify `health_check` reports a fresh local snapshot.",
  },
  claude: {
    labelEn: "Claude Code · Copy .mcp.json.example to .mcp.json",
    labelZh: "Claude Code · 复制 .mcp.json.example 为 .mcp.json",
    step5:
      "5. Copy `.mcp.json.example` to `.mcp.json` so Claude Code loads the read-only `mmu-ebwise` stdio MCP server (`portable\\python.exe -I -m mmu_agent.local_snapshot_stdio`). Verify `health_check` reports a fresh local snapshot.",
  },
  other: {
    labelEn: "Kiro / Cursor / Any MCP Client · Register local_snapshot_stdio",
    labelZh: "Kiro / Cursor / 任意 MCP 客户端 · 注册 local_snapshot_stdio",
    step5:
      "5. Register the read-only `mmu-ebwise` stdio MCP server pointing to `portable\\python.exe -I -m mmu_agent.local_snapshot_stdio` in my MCP client config. Verify `health_check` reports a fresh local snapshot.",
  },
};

function buildSetupPrompt(clientKey) {
  const cfg = CLIENT_PROMPTS[clientKey] || CLIENT_PROMPTS.antigravity;
  return [
    "Download and set up MMU-Academic-Agent on my Windows machine (strictly read-only, local-first):",
    "",
    "1. Download MMU-Academic-Agent-*-windows.zip and SHA256SUMS.txt from https://github.com/wingkit123/MMU-Academic-Agent/releases/latest. Check the SHA-256 digest before extracting into a new local folder. Keep any existing installation.",
    "2. Run .\\bootstrap.cmd -CheckOnly in that folder. The Windows ZIP includes Python, Node.js and the Google Calendar desktop client. Stop if the check fails and explain the error.",
    "3. Have me run .\\bootstrap.cmd in a normal Windows PowerShell window, select services and sign in myself. Never ask for passwords, MFA codes or my Moodle ID in chat.",
    "4. Wait for me to finish setup. Run .\\mmu.cmd doctor and report only status and recovery steps. Do not authorize Calendar writes or change scheduled tasks on my behalf.",
    cfg.step5,
  ].join("\n");
}

const announcer = document.getElementById("live-announcer");
const langButtons = document.querySelectorAll("[data-lang-btn]");
const copyButton = document.getElementById("copy-prompt-btn");
const copyFeedback = document.getElementById("copy-feedback");
const promptCode = document.getElementById("ai-prompt-text");
const consoleClientLabel = document.getElementById("console-client-label");
const clientButtons = document.querySelectorAll("[data-client]");
const tablist = document.querySelector(".setup-tablist");
const tabs = Array.from(document.querySelectorAll('.setup-tablist [role="tab"]'));
const panels = Array.from(document.querySelectorAll('.wizard-panels [role="tabpanel"]'));
const progressText = document.getElementById("wizard-progress-text");
const progressFill = document.getElementById("wizard-progress-fill");
const promoVideo = document.getElementById("promo-video");
const heroWatchBtn = document.getElementById("hero-watch-btn");
const inspectorRows = Array.from(document.querySelectorAll(".inspector-row"));
const inspectorCmd = document.getElementById("inspector-cmd");
const inspectorBadge = document.getElementById("inspector-badge");
const inspectorOutput = document.getElementById("inspector-output");
const navToggle = document.getElementById("nav-toggle");
const primaryNav = document.getElementById("primary-nav");
const navLinks = Array.from(document.querySelectorAll('#primary-nav a[href^="#"]'));

function setMobileNav(open, { returnFocus = false } = {}) {
  if (!navToggle || !primaryNav) return;
  const next = Boolean(open);
  navToggle.setAttribute("aria-expanded", String(next));
  primaryNav.classList.toggle("is-open", next);
  if (!next && returnFocus) navToggle.focus();
}

if (navToggle && primaryNav) {
  navToggle.addEventListener("click", () => {
    const isOpen = navToggle.getAttribute("aria-expanded") === "true";
    setMobileNav(!isOpen);
  });

  for (const link of navLinks) {
    link.addEventListener("click", () => setMobileNav(false));
  }

  document.addEventListener("click", (event) => {
    if (navToggle.getAttribute("aria-expanded") !== "true") return;
    if (!primaryNav.contains(event.target) && !navToggle.contains(event.target)) {
      setMobileNav(false);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && navToggle.getAttribute("aria-expanded") === "true") {
      setMobileNav(false, { returnFocus: true });
    }
  });

  window.matchMedia("(min-width: 721px)").addEventListener("change", (e) => {
    if (e.matches) setMobileNav(false);
  });
}

if ("IntersectionObserver" in window && navLinks.length) {
  const sectionMap = new Map();
  for (const link of navLinks) {
    const id = link.getAttribute("href").slice(1);
    const sec = document.getElementById(id);
    if (sec) sectionMap.set(sec, link);
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        for (const link of navLinks) link.classList.remove("is-current");
        const active = sectionMap.get(entry.target);
        if (active) active.classList.add("is-current");
      }
    },
    { rootMargin: "-25% 0px -60% 0px", threshold: 0 }
  );
  for (const sec of sectionMap.keys()) observer.observe(sec);
}

let currentLang = "en";
let currentClient = "antigravity";
let activeTabKey = "installer";
let activeCapKey = "deadlines";

function announce(message) {
  if (!announcer) return;
  announcer.textContent = "";
  window.setTimeout(() => {
    announcer.textContent = message;
  }, 40);
}

async function copyTextToClipboard(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const helper = document.createElement("textarea");
  helper.value = text;
  helper.setAttribute("readonly", "");
  helper.style.position = "fixed";
  helper.style.opacity = "0";
  document.body.appendChild(helper);
  helper.select();
  document.execCommand("copy");
  helper.remove();
}

function renderInspector(capKey) {
  activeCapKey = capKey;
  const data = INSPECTOR_DATA[capKey] || INSPECTOR_DATA.deadlines;
  for (const row of inspectorRows) {
    row.setAttribute("aria-selected", String(row.getAttribute("data-cap") === capKey));
  }
  if (inspectorCmd) inspectorCmd.textContent = data.cmd;
  if (inspectorBadge) inspectorBadge.textContent = data.badge;
  if (!inspectorOutput) return;

  inspectorOutput.replaceChildren();
  const heading = document.createElement("p");
  heading.className = "term-head";
  heading.textContent = currentLang === "zh" ? data.headZh : data.headEn;
  inspectorOutput.appendChild(heading);

  for (const r of data.rows) {
    const line = document.createElement("div");
    line.className = "term-line";
    const k = document.createElement("span");
    k.className = "term-k";
    k.textContent = r.k;
    const v = document.createElement("span");
    v.className = `term-v ${r.cls}`.trim();
    v.textContent = r.v;
    line.append(k, v);
    inspectorOutput.appendChild(line);
  }
}

for (const row of inspectorRows) {
  row.addEventListener("click", () => {
    renderInspector(row.getAttribute("data-cap"));
  });
}

function updateClientPrompt() {
  const cfg = CLIENT_PROMPTS[currentClient] || CLIENT_PROMPTS.antigravity;
  if (promptCode) promptCode.textContent = buildSetupPrompt(currentClient);
  if (consoleClientLabel) {
    consoleClientLabel.textContent = currentLang === "zh" ? cfg.labelZh : cfg.labelEn;
  }
  for (const btn of clientButtons) {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-client") === currentClient));
  }
}

function updateChecklistProgress() {
  const activePanel = panels.find((p) => p.getAttribute("data-panel") === activeTabKey);
  if (!activePanel || !progressText || !progressFill) return;
  const boxes = Array.from(activePanel.querySelectorAll('input[type="checkbox"]'));
  const total = boxes.length || 3;
  const checked = boxes.filter((b) => b.checked).length;
  const dict = TRANSLATIONS[currentLang];
  progressText.textContent = `${checked} / ${total} ${dict.progressDone}`;
  progressFill.style.inlineSize = `${Math.round((checked / total) * 100)}%`;
}

function selectTab(tabKey, { moveFocus = false, scroll = false } = {}) {
  activeTabKey = tabKey;
  for (const tab of tabs) {
    const isSelected = tab.getAttribute("data-tab") === tabKey;
    tab.setAttribute("aria-selected", String(isSelected));
    tab.toggleAttribute("focusgroupstart", isSelected);
    if (isSelected) {
      if (scroll) tab.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (moveFocus) tab.focus();
    }
  }
  for (const panel of panels) {
    const isMatch = panel.getAttribute("data-panel") === tabKey;
    if (isMatch) panel.removeAttribute("hidden");
    else panel.setAttribute("hidden", "until-found");
  }
  updateChecklistProgress();
}

for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab.getAttribute("data-tab")));
}

if (tablist) {
  tablist.addEventListener("keydown", (event) => {
    const idx = tabs.indexOf(document.activeElement);
    if (idx === -1) return;
    let nextIdx = idx;
    if (event.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
    else if (event.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") nextIdx = 0;
    else if (event.key === "End") nextIdx = tabs.length - 1;
    else return;
    event.preventDefault();
    selectTab(tabs[nextIdx].getAttribute("data-tab"), { moveFocus: true });
  });
}

for (const panel of panels) {
  panel.addEventListener("beforematch", () => {
    const key = panel.getAttribute("data-panel");
    if (key) selectTab(key);
  });
}

for (const btn of clientButtons) {
  btn.addEventListener("click", () => {
    currentClient = btn.getAttribute("data-client") || "antigravity";
    updateClientPrompt();
    if (copyFeedback) copyFeedback.textContent = "";
  });
}

for (const box of document.querySelectorAll('input[type="checkbox"][data-check-id]')) {
  const key = `mmu_agent_check_${box.getAttribute("data-check-id")}`;
  try {
    box.checked = localStorage.getItem(key) === "1";
  } catch {
    // Ignore storage errors
  }
  box.addEventListener("change", () => {
    try {
      localStorage.setItem(key, box.checked ? "1" : "0");
    } catch {
      // Ignore storage errors
    }
    updateChecklistProgress();
  });
}

if (heroWatchBtn) {
  heroWatchBtn.addEventListener("click", (event) => {
    event.preventDefault();
    const filmSection = document.getElementById("film");
    if (filmSection) filmSection.scrollIntoView({ behavior: "smooth", block: "start" });
    if (promoVideo) {
      window.setTimeout(() => {
        promoVideo.play().catch(() => {});
      }, 350);
    }
  });
}

if (copyButton && promptCode) {
  copyButton.addEventListener("click", async () => {
    const text = promptCode.textContent.trim();
    const dict = TRANSLATIONS[currentLang];
    try {
      await copyTextToClipboard(text);
      if (copyFeedback) copyFeedback.textContent = dict.copiedMsg;
      announce(dict.copiedMsg);
    } catch {
      if (copyFeedback) copyFeedback.textContent = dict.copyFailMsg;
      announce(dict.copyFailMsg);
    }
  });
}

for (const row of document.querySelectorAll("[data-copy-prompt-key]")) {
  row.addEventListener("click", async () => {
    const key = row.getAttribute("data-copy-prompt-key");
    const dict = TRANSLATIONS[currentLang];
    const cleaned = ((key && dict[key]) || "").replace(/^[“「]|[”」]$/g, "");
    const state = row.querySelector(".copy-state");
    try {
      await copyTextToClipboard(cleaned);
      row.classList.add("is-copied");
      if (state) state.textContent = dict.copiedShort;
      announce(dict.promptCopiedAnnounce);
      window.setTimeout(() => {
        row.classList.remove("is-copied");
        if (state) state.textContent = TRANSLATIONS[currentLang].clickToCopy;
      }, 1600);
    } catch {
      // Ignore clipboard failure
    }
  });
}

for (const btn of document.querySelectorAll("[data-copy-cmd]")) {
  btn.addEventListener("click", async () => {
    const cmd = btn.getAttribute("data-copy-cmd") || "";
    const dict = TRANSLATIONS[currentLang];
    try {
      await copyTextToClipboard(cmd);
      btn.classList.add("is-copied");
      announce(dict.cmdCopiedAnnounce);
      window.setTimeout(() => btn.classList.remove("is-copied"), 1500);
    } catch {
      // Ignore clipboard failure
    }
  });
}

function applyLanguage(lang, { announceChange = false } = {}) {
  const next = lang === "zh" ? "zh" : "en";
  currentLang = next;
  const dict = TRANSLATIONS[next];

  document.documentElement.lang = next === "zh" ? "zh-Hans" : "en";
  document.title = document.body.classList.contains("page-changelog")
    ? dict.clPageTitle
    : dict.pageTitle;

  for (const el of document.querySelectorAll("[data-i18n]")) {
    const key = el.getAttribute("data-i18n");
    if (key && Object.hasOwn(dict, key)) {
      el.textContent = dict[key];
    }
  }

  for (const el of document.querySelectorAll("[data-i18n-html]")) {
    const key = el.getAttribute("data-i18n-html");
    if (key && Object.hasOwn(dict, key)) {
      el.innerHTML = dict[key];
    }
  }

  for (const btn of langButtons) {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-lang-btn") === next));
  }

  if (copyFeedback) copyFeedback.textContent = "";
  renderInspector(activeCapKey);
  updateClientPrompt();
  updateChecklistProgress();

  try {
    localStorage.setItem("mmu_agent_site_lang", next);
  } catch {
    // Ignore storage errors
  }

  if (announceChange) announce(dict.langSwitched);
}

for (const btn of langButtons) {
  btn.addEventListener("click", () => {
    applyLanguage(btn.getAttribute("data-lang-btn"), { announceChange: true });
  });
}

function detectInitialLang() {
  try {
    const saved = localStorage.getItem("mmu_agent_site_lang");
    if (saved === "en" || saved === "zh") return saved;
  } catch {
    // Ignore storage errors
  }
  const browserLang = (navigator.language || "").toLowerCase();
  return browserLang.startsWith("zh") ? "zh" : "en";
}

applyLanguage(detectInitialLang());
if (document.querySelector(".setup-tablist [role='tab']")) {
  selectTab("installer");
}
