const TRANSLATIONS = {
  en: {
    pageTitle: "MMU Academic Agent — Local Read-Only Study Companion by Wing Kit",
    skipLink: "Skip to main content",
    brandSub: "Local Read-Only Companion",
    navFilm: "Story Film",
    navFeatures: "What It Does",
    navMcp: "With Your AI",
    navSafety: "Safety",
    navStart: "Guided Setup",
    navFaq: "FAQ",
    pillReadOnly: "100% Local & Read-Only",
    pillWindows: "Windows 10 / 11 · Open-Source by Wing Kit",
    heroTitlePre: "Never miss a ",
    heroTitleHl: "moved MMU deadline",
    heroTitlePost: " again.",
    heroLeadPre: "A calm, ",
    heroLeadHl1: "strictly read-only",
    heroLeadMid: " Windows companion for Multimedia University students. It watches eBwise deadlines, CLiC ",
    heroLeadHl2: "80% attendance",
    heroLeadPost: ", Microsoft Teams course channels, and Google Calendar — without storing your password or touching your submissions.",
    ctaFilm: "Watch 2:46 Story Film",
    ctaStart: "Start Guided Setup",
    ctaGithub: "GitHub →",
    honestNotePre: "Runs locally on your Windows PC. Keep its ",
    honestNoteHl: "dedicated Chrome/Edge window open (minimized is fine)",
    honestNotePost: " for automatic syncs — zero stored passwords, zero auto-submissions.",
    heroStageTag: "2:46 Story Film",
    heroPlayLabel: "Play Story Film · 2:46",
    tel1: "DPAPI Local Vault",
    tel2: "16 Read-Only MCP Tools",
    tel3: "EN / 中文",
    stat1Num: "0",
    stat1Label: "MMU passwords stored anywhere",
    stat2Num: "80%",
    stat2Label: "CLiC attendance barring radar",
    stat3Num: "2× / day",
    stat3Label: "Auto sync at 09:00 & 21:00",
    stat4Num: "16",
    stat4Label: "Strictly read-only AI MCP tools",
    filmKicker: "Official Story Film · 2 min 46 sec",
    filmHeading: "See the full workflow in 2 minutes 46 seconds",
    filmLead:
      "What happens when a lecturer quietly moves a report deadline in an eBwise announcement? Watch the end-to-end journey from local detection to previewed calendar sync and AI Q&A.",
    story1Title: "Deadline moved: 13 Dec → 10 Dec",
    story1Desc: "Lecturer edits a report due date inside an eBwise announcement.",
    story2Title: "Flagged in local snapshot",
    story2Desc: "Refreshes your DPAPI-encrypted cache and spots the date mismatch.",
    story3Title: "You review the exact diff first",
    story3Desc: "Shows what will change before writing a single calendar event.",
    story4Title: "Calendar & AI stay in sync",
    story4Desc: "Updates Google Calendar or .ics cleanly and powers 16 read-only MCP tools.",
    filmCaption: "Streaming directly from this site (2:46 · 25.5 MB HD MP4). Ready to set it up on your PC?",
    filmCtaSetup: "Go to Guided Setup →",
    filmDownload: "GitHub Releases",
    filmTranscriptSummary: "Read a quick text summary of the 2:46 story film",
    filmTranscriptBody:
      "The story film follows an MMU student whose lecturer posts a revised deadline in eBwise. MMU Academic Agent refreshes the local DPAPI-encrypted snapshot, flags the date discrepancy between eBwise and Google Calendar, lets the student preview the exact diff before writing, updates the calendar cleanly, monitors CLiC 80% attendance, and answers natural-language questions through 16 read-only MCP tools.",
    featuresKicker: "Daily Academic Radar",
    featuresHeading: "Built for real MMU student headaches",
    featuresLead:
      "No technical jargon needed — here are the four everyday moments where it saves you time and stress.",
    f1Kicker: "eBwise + Calendar",
    f1Title: "Catch deadline changes automatically",
    f1Body:
      "Checks eBwise assignments and course announcements twice a day, exports an .ics file for Apple/Outlook/Google Calendar, or syncs directly to Google Calendar after you preview.",
    f1Compare: "Before: scrolling 6 course pages manually → After: one weekly digest + calendar alerts.",
    f2Kicker: "CLiC Watch",
    f2Title: "80% attendance & exam radar",
    f2Body:
      "Reads your enrolled CLiC timetable, recorded attendance percentages, and released exam venues on demand — highlighting any class getting close to the 80% barring line.",
    f2Compare: "Before: finding out too late before finals → After: early warning with exact course codes.",
    f3Kicker: "Teams & Outlook",
    f3Title: "Course announcements in one place",
    f3Body:
      "Optionally polls your Microsoft Teams Web course channels and unread academic Outlook emails, sending a Windows notification when lecturers post new updates.",
    f3Compare: "Privacy guard: 1:1 private Teams chats are actively blocked and never read.",
    f4Kicker: "Timetable Planner · Alpha",
    f4Title: "Compare next-term schedules offline",
    f4Body:
      "Rank section combinations by day-off preference, no-early-morning rules, and campus gaps in an interactive offline grid — strictly read-only, zero automatic enrolling.",
    f4Compare: "Note: Alpha uses offline/simulated verification; live CLiC calibration comes next registration window.",
    mcpKicker: "Model Context Protocol · 16 Read-Only Tools",
    mcpHeadingPre: "Let your own AI ",
    mcpHeadingHl: "actually know your MMU life",
    mcpLead:
      "Normally, AI assistants have zero idea what courses you take or when your assignments are due. With this local MCP server — ready out of the box via the Antigravity workspace plugin, OpenAI Codex (`config.toml`), or Claude Code (`.mcp.json`) — click any example prompt below to copy and try it after setup.",
    clickToCopy: "Copy",
    copiedShort: "Copied ✓",
    mcpRole1: "Deadlines & Changes",
    mcpQ1: "“What’s due in the next 7 days, and did any lecturer move a deadline?”",
    mcpA1: "Reads your real eBwise assignments, descriptions, and latest changes.",
    mcpRole2: "Attendance Watch",
    mcpQ2: "“Check my CLiC attendance — am I close to the 80% barring line in any class?”",
    mcpA2: "Flags exact course codes approaching 80% before exam week.",
    mcpRole3: "Classes & Notices",
    mcpQ3: "“Summarize this week’s eBwise & Teams announcements and my rooms tomorrow.”",
    mcpA3: "Combines your CLiC timetable with eBwise, Teams, and Outlook notices.",
    mcpRole4: "Personal Study Plan",
    mcpQ4: "“Build a realistic revision plan around my actual assignment briefs and exam dates.”",
    mcpA4: "Turns your real semester workload into a tailored daily checklist.",
    mcpPrivacyBadge: "100% Per-User Isolation",
    mcpPrivacyText:
      "Every user runs the MCP locally on their own Windows PC with their own MMU account. Wing Kit never sees anyone else’s data, and users never share data with each other. (Note: when you ask your AI a question, the answers your AI reads are sent to the AI provider you chose.)",
    safetyKicker: "Security by Architecture",
    safetyHeading: "Why students (and parents) can trust it",
    safetyLead:
      "Most people hesitate to connect anything to a university account. This project was engineered from day one to stay strictly read-only and local to your own computer.",
    s1Title: "Zero MMU passwords stored",
    s1Body:
      "You sign in normally inside your own Chrome or Edge window (including MFA). Your password is never typed into config files or sent anywhere.",
    s2Title: "Strictly read-only",
    s2Body:
      "There is no code to submit assignments, post to forums, drop/add subjects, or open Campus Finances / Personal Information.",
    s3Title: "Encrypted on your PC only",
    s3Body:
      "Saved snapshots and Google Calendar tokens are protected with Windows DPAPI, tied to your Windows login and your bound Moodle account.",
    s4Title: "Open source & inspectable",
    s4Body:
      "100% open-source under the MIT license with 480+ automated tests. Anyone can audit every single line on GitHub.",
    startKicker: "Interactive Guided Onboarding",
    startHeading: "Get set up in under 5 minutes",
    startLead:
      "Pick the path that fits you best, tick off each step as you go, and verify everything with one command.",
    browserRuleTag: "Important Rule",
    browserRuleTitle: "Keep the dedicated Academic Agent Chrome/Edge window open",
    browserRuleBodyPre: "To avoid storing your password, MMU Academic Agent uses its own isolated Chrome/Edge window. ",
    browserRuleBodyHl: "Minimize it to the taskbar instead of closing it",
    browserRuleBodyPost: " so 09:00 and 21:00 background syncs keep running. If you close it or your login expires, Windows pops up a one-click notification to reopen it.",
    tabRecommended: "Fastest",
    tabAiLabel: "AI Assistant Setup",
    tabInstallerLabel: "Double-Click Installer",
    tabCalendarLabel: "Calendar Only (No AI)",
    pathBTitle: "One-prompt setup with your AI coding agent",
    pathBSub: "Choose your AI client below — the setup prompt adapts automatically with the exact MCP registration step.",
    aiCheck1Title: "1. Copy the tailored setup prompt & paste it into your AI chat",
    aiCheck1Desc: "Your AI clones the repo, installs dependencies, and runs the offline pytest suite.",
    aiCheck2Title: "2. Sign in to eBwise & CLiC in the dedicated browser window",
    aiCheck2Desc: "Complete MMU MFA inside the dedicated Chrome/Edge window, then minimize it (do not close).",
    aiCheck3Title: "3. Run .\\mmu.cmd setup in a normal Windows PowerShell window",
    aiCheck3Desc: "Binds your numeric Moodle user ID locally, refreshes snapshots, and confirms MCP health_check.",
    copyBtn: "Copy Setup Prompt",
    copiedMsg: "Prompt copied! Paste it into your AI assistant chat.",
    copyFailMsg: "Could not auto-copy. Please select and copy the text box above.",
    cmdCopiedAnnounce: "Command copied to clipboard.",
    promptCopiedAnnounce: "Example prompt copied to clipboard.",
    pathATitle: "Double-click installer for Windows",
    pathASub: "No command-line experience required. Takes under 5 minutes.",
    pathAStep1Title: "1. Download & extract the ZIP",
    pathAStep1: "Download the project ZIP from GitHub and extract it to a normal folder (for example D:\\MMU-Academic-Agent).",
    pathAStep2Title: "2. Double-click bootstrap.cmd",
    pathAStep2: "Checks Python 3.11+, Node.js 18+, and Git for you, then sets up the local virtual environment.",
    pathAStep3Title: "3. Sign in & verify with doctor",
    pathAStep3: "Sign in to eBwise and CLiC in the dedicated Chrome/Edge window (leave it minimized), then run .\\mmu.cmd doctor.",
    pathADownload: "Download Latest Release",
    pathAWiki: "Read Illustrated Student Wiki",
    pathCTitle: "Calendar & Notifications only (zero AI needed)",
    pathCSub: "Use eBwise deadline alerts, .ics exports, and optional Google Calendar sync completely standalone.",
    pathCStep1Title: "1. Complete base setup & refresh",
    pathCStep1: "Run .\\bootstrap.cmd and sign in to eBwise in the dedicated browser window.",
    pathCStep2Title: "2. Export .ics or preview Google Calendar diff",
    pathCStep2: "Import the generated .ics into Apple/Outlook/Google Calendar, or preview direct Google sync before writing.",
    pathCStep3Title: "3. Enable twice-daily 09:00 & 21:00 auto-sync",
    pathCStep3: "Installs a local Windows Scheduled Task with clickable recovery notifications.",
    pathCCalGuide: "Read Calendar & OAuth Guide",
    progressDone: "steps done",
    faqKicker: "Straight Answers",
    faqHeading: "Common questions",
    faqLead: "Straight answers to the questions non-technical students and family members ask first.",
    q1: "Is this an official Multimedia University app?",
    a1: "No. MMU Academic Agent is an independent open-source side project built by Wing Kit, unaffiliated with Multimedia University.",
    q2: "Why can't I close the dedicated Chrome/Edge window?",
    a2: "Because MMU Academic Agent never stores your MMU password or steals cookies from your personal browser. It reads eBwise/Teams only through the dedicated Chrome/Edge window you signed into yourself. Just minimize that window to the taskbar — if you close it, automatic 09:00 / 21:00 syncs will pause and Windows will send a clickable notification to reopen it.",
    q3: "Can it run on my phone or Mac?",
    a3: "Currently it is built for Windows 10/11 PCs because it uses Windows DPAPI encryption, Windows Task Scheduler, and Windows notifications. Once synced to Google Calendar or exported to .ics, however, you will see all your deadlines and classes on your iPhone, Android phone, or Mac automatically.",
    q4: "Could an AI accidentally submit my assignment or enroll me in a class?",
    a4: "No. Every university portal action and all 16 MCP tools are strictly read-only. There are no write endpoints for submissions, forum posts, enrollment, or finances.",
    q5: "Do I need to pay for an AI subscription to use it?",
    a5: "Not at all. You can use the deadline checker, weekly digest, .ics calendar export, Google Calendar sync, and Windows notifications completely standalone without any paid AI service.",
    footerNote: "Independent open-source side project by Wing Kit · Unaffiliated with Multimedia University · MIT License",
    footerRepo: "GitHub Repository",
    footerWiki: "Student Wiki",
    footerRelease: "Releases",
    footerSecurity: "Security & Privacy",
    langSwitched: "Language switched to English.",
  },
  zh: {
    pageTitle: "MMU Academic Agent — Wing Kit 开发的本地只读 MMU 学业助手",
    skipLink: "跳到主要内容",
    brandSub: "本地只读学业助手",
    navFilm: "宣传片",
    navFeatures: "核心功能",
    navMcp: "AI 联动 (MCP)",
    navSafety: "安全隐私",
    navStart: "引导上手",
    navFaq: "常见问题",
    pillReadOnly: "100% 本地只读",
    pillWindows: "Windows 10 / 11 · Wing Kit 开源项目",
    heroTitlePre: "别再因为老师临时改期，错过任何一次 ",
    heroTitleHl: "MMU 截止日期",
    heroTitlePost: "。",
    heroLeadPre: "专为多媒体大学（MMU）学生打造的",
    heroLeadHl1: "严格只读",
    heroLeadMid: " Windows 学业助手。帮你自动盯着 eBwise 作业改期、CLiC ",
    heroLeadHl2: "80% 出勤红线",
    heroLeadPost: "、Microsoft Teams 课程频道与日历同步——绝不保存密码，也绝不代交作业或抢课。",
    ctaFilm: "观看 2:46 宣传片",
    ctaStart: "开始引导上手",
    ctaGithub: "GitHub →",
    honestNotePre: "纯本地运行在你的 Windows 电脑上。自动同步期间只需保持",
    honestNoteHl: "专用 Chrome/Edge 窗口开启（最小化到任务栏即可，不要关闭）",
    honestNotePost: "——零密码存储，零代交作业。",
    heroStageTag: "2:46 官方宣传片",
    heroPlayLabel: "播放完整宣传片 · 2:46",
    tel1: "DPAPI 本机加密",
    tel2: "16 个只读 MCP 工具",
    tel3: "中英双语",
    stat1Num: "0",
    stat1Label: "零密码存储，绝不上传账号信息",
    stat2Num: "80%",
    stat2Label: "CLiC 出勤禁考红线自动预警",
    stat3Num: "每天 2 次",
    stat3Label: "09:00 & 21:00 自动定时同步",
    stat4Num: "16 个",
    stat4Label: "严格只读 AI MCP 工具",
    filmKicker: "官方故事宣传片 · 2 分 46 秒",
    filmHeading: "2 分 46 秒看懂它如何帮到你",
    filmLead:
      "当老师在 eBwise 公告里悄悄把报告截止时间提前了，会发生什么？完整演示从本地快照识别、变更预览到同步 Google 日历与 AI 问答的全过程。",
    story1Title: "截止日期提前：12月13日 → 12月10日",
    story1Desc: "老师在 eBwise 课程公告里悄悄修改了报告提交时间。",
    story2Title: "本地快照立刻识别差异",
    story2Desc: "刷新本机 DPAPI 加密缓存，精准标出日期冲突。",
    story3Title: "写入前先给你看完整 Diff",
    story3Desc: "清楚展示将要新建/修改的日程，确认无误才写入。",
    story4Title: "日历与 AI 实时保持一致",
    story4Desc: "同步到 Google 日历或 .ics，并驱动 16 个只读 MCP 工具。",
    filmCaption: "当前直接播放本站托管高清版（2:46 · 25.5 MB MP4）。准备好在自己电脑上体验了吗？",
    filmCtaSetup: "进入引导上手 →",
    filmDownload: "GitHub Releases",
    filmTranscriptSummary: "展开阅读 2 分 46 秒宣传片的文字简介",
    filmTranscriptBody:
      "短片以一名 MMU 学生的真实周常为主线：老师在 eBwise 修改了作业截止日期，MMU Academic Agent 刷新本地 DPAPI 加密快照后识别出日期差异，先给学生预览变更明细，再安全更新至 Google 日历，同时盯紧 CLiC 80% 出勤红线，并支持通过 16 个只读 MCP 工具用自然语言随时向 AI 提问。",
    featuresKicker: "日常学业雷达",
    featuresHeading: "直击 MMU 学生的 4 个日常痛点",
    featuresLead: "不需要懂代码或命令行——看看它在哪些真实场景下帮你省心。",
    f1Kicker: "eBwise + 日历同步",
    f1Title: "自动捕捉作业与改期公告",
    f1Body:
      "每天定时读取 eBwise 作业与课程公告，支持一键导出 .ics 导入苹果/Outlook/Google 日历，或在预览确认后直接写入 Google Calendar。",
    f1Compare: "以前：挨个翻 6 门课找截止时间 → 现在：每周汇总 + 日历自动提醒。",
    f2Kicker: "CLiC 出勤预警",
    f2Title: "盯紧 80% 出勤红线与考场",
    f2Body:
      "按需读取 CLiC 课表、已记录出勤率与考试安排，自动标出接近或低于 80% 禁考红线的课程代码，提前避坑。",
    f2Compare: "以前：期末前才惊觉缺勤超标 → 现在：提前预警，一目了然。",
    f3Kicker: "Teams & Outlook",
    f3Title: "课程频道动态集中提醒",
    f3Body:
      "可选自动巡检 Microsoft Teams 网页版课程频道与 Outlook 学术邮件，有新公告时直接弹出 Windows 桌面通知。",
    f3Compare: "隐私隔离：主动拦截 1 对 1 私人聊天视图，绝不读取私聊内容。",
    f4Kicker: "Timetable Planner · Alpha",
    f4Title: "选课前离线对比排课方案",
    f4Body:
      "按“某天无课”“不排早八”“少空堂”等偏好离线打分对比课表方案，纯只读辅助决策，绝不自动抢课或提交选课。",
    f4Compare: "说明：目前为 Alpha 阶段（离线/模拟验证），真实 CLiC 选课页面校准将在下学期开窗后完成。",
    mcpKicker: "Model Context Protocol · 16 个只读工具",
    mcpHeadingPre: "接入 MCP 后，让你的 AI ",
    mcpHeadingHl: "真正懂你在 MMU 的一切",
    mcpLead:
      "平时直接问 AI「我这周要交什么作业？」，它根本不知道你选了什么课。装上这个本地只读 MCP（支持 Antigravity 内置插件、OpenAI Codex 与 Claude Code）后，点击下方任意示例即可复制提问。",
    clickToCopy: "点击复制",
    copiedShort: "已复制 ✓",
    mcpRole1: "作业与改期",
    mcpQ1: "「未来 7 天我要交什么作业？有没有老师临时改期？」",
    mcpA1: "直接读取你真实的 eBwise 作业要求、截止时间与最新变动。",
    mcpRole2: "出勤率预警",
    mcpQ2: "「帮我查一下 CLiC 出勤率，哪门课快跌破 80% 禁考红线了？」",
    mcpA2: "提前精准标出接近 80% 警戒线的课程代码。",
    mcpRole3: "课表与公告",
    mcpQ3: "「总结这周 eBwise 和 Teams 频道的老师公告，并告诉我明天在哪上课。」",
    mcpA3: "把 CLiC 教室课表和 eBwise / Teams / Outlook 通知一次汇总。",
    mcpRole4: "个性化复习计划",
    mcpQ4: "「结合我真实的作业要求和考试时间，帮我排一份这周的复习计划。」",
    mcpA4: "不再纸上谈兵，基于你真实的学期任务量生成专属日程。",
    mcpPrivacyBadge: "一人一机 · 数据完全隔离",
    mcpPrivacyText:
      "每位用户都是在自己的 Windows 电脑本地运行 MCP，只连接他自己的 MMU 账号与他自己的 AI 助手——开发者（Wing Kit）完全看不到任何人的数据，不同用户之间也绝对隔离。（注：向 AI 提问时，AI 读取到的查询内容会发送给你自己选用的 AI 服务商。）",
    safetyKicker: "架构级安全保障",
    safetyHeading: "为什么学生和家长都能放心用",
    safetyLead:
      "涉及学校账号，安全永远是第一位的。这个项目从第一行代码起就坚持“本地优先、严格只读”。",
    s1Title: "绝不保存学校密码",
    s1Body:
      "你直接在自己的专用 Chrome/Edge 浏览器里完成登录与 MFA 验证，密码不会写入任何文件，也不会上传到任何服务器。",
    s2Title: "严格只读，零写入风险",
    s2Body:
      "代码中不存在提交作业、发帖回复、增删课程的功能，且明确屏蔽财务（Campus Finances）与个人敏感信息页面。",
    s3Title: "仅限本机 Windows 加密",
    s3Body:
      "抓取的课程快照与日历授权令牌采用 Windows DPAPI 本地加密，绑定你的当前 Windows 账户与学号校验。",
    s4Title: "完全开源，透明可查",
    s4Body:
      "采用 MIT 开源协议并附带 480+ 项自动化测试，任何人都可以随时在 GitHub 审查全部源码。",
    startKicker: "交互式分步引导",
    startHeading: "5 分钟完成配置，按步骤勾选即可",
    startLead: "选择最适合你的方式，边做边勾选进度，最后用一条命令验收完成。",
    browserRuleTag: "重要提醒",
    browserRuleTitle: "请保持 Academic Agent 专用的 Chrome / Edge 窗口开启",
    browserRuleBodyPre: "因为程序绝不保存你的学校密码，它只能通过你亲手登录的专用 Chrome/Edge 窗口读取数据。",
    browserRuleBodyHl: "请将其最小化到任务栏，不要点 × 关闭",
    browserRuleBodyPost: "，这样每天 09:00 和 21:00 的自动同步才会持续运行；万一不小心关掉或登录过期，Windows 会弹通知让你一键重新打开。",
    tabRecommended: "最快",
    tabAiLabel: "AI 助手一键部署",
    tabInstallerLabel: "普通同学双击安装",
    tabCalendarLabel: "纯日历模式（不用 AI）",
    pathBTitle: "发一段话给 AI 助手自动配置",
    pathBSub: "在下方点选你使用的 AI 客户端，部署提示词会自动适配对应的 MCP 注册方式。",
    aiCheck1Title: "1. 复制下方专属提示词，发给你的 AI 助手",
    aiCheck1Desc: "AI 会自动克隆仓库、安装本地依赖并运行离线 pytest 自检。",
    aiCheck2Title: "2. 在弹出的专用浏览器里登录 eBwise 和 CLiC",
    aiCheck2Desc: "完成 MMU MFA 登录验证后，最小化窗口即可（不要关闭）。",
    aiCheck3Title: "3. 打开普通 Windows PowerShell 运行 .\\mmu.cmd setup",
    aiCheck3Desc: "在本地绑定你的数字 Moodle ID、刷新快照，并确认 MCP health_check 正常。",
    copyBtn: "一键复制部署提示词",
    copiedMsg: "已复制提示词！直接粘贴到你的 AI 助手对话框即可。",
    copyFailMsg: "自动复制失败，请手动选中上方文本框内容复制。",
    cmdCopiedAnnounce: "命令已复制到剪贴板。",
    promptCopiedAnnounce: "示例提问已复制到剪贴板。",
    pathATitle: "Windows 双击安装器（零命令行门槛）",
    pathASub: "不需要懂编程，跟着勾选 3 步即可完成。",
    pathAStep1Title: "1. 下载并解压项目 ZIP",
    pathAStep1: "从 GitHub 下载项目 ZIP 压缩包，解压到普通文件夹（例如 D:\\MMU-Academic-Agent）。",
    pathAStep2Title: "2. 双击运行 bootstrap.cmd",
    pathAStep2: "自动检查 Python 3.11+、Node.js 18+ 与 Git，并配置好本地虚拟环境。",
    pathAStep3Title: "3. 登录专用浏览器并用 doctor 验收",
    pathAStep3: "在专用 Chrome/Edge 窗口登录 eBwise 和 CLiC（最小化保持开启），然后运行 .\\mmu.cmd doctor。",
    pathADownload: "下载最新版本",
    pathAWiki: "查看图文学生 Wiki",
    pathCTitle: "纯日历与桌面提醒模式（无需任何 AI）",
    pathCSub: "只用 eBwise 截止日期汇总、.ics 导出和可选 Google 日历同步，完全独立免费运行。",
    pathCStep1Title: "1. 完成基础安装并刷新快照",
    pathCStep1: "运行 .\\bootstrap.cmd 并在专用浏览器窗口登录 eBwise。",
    pathCStep2Title: "2. 导出 .ics 或预览 Google 日历差异",
    pathCStep2: "把生成的 .ics 导入苹果/Outlook/Google 日历，或先预览变更再直接同步至 Google 日历。",
    pathCStep3Title: "3. 开启每天 09:00 & 21:00 自动同步",
    pathCStep3: "注册本机 Windows 计划任务，登录过期时弹出可点击的桌面恢复通知。",
    pathCCalGuide: "查看日历与 OAuth 配置指南",
    progressDone: "步已完成",
    faqKicker: "直白解答",
    faqHeading: "常见问题解答",
    faqLead: "把非技术同学和家人最常问的 5 个问题一次说清。",
    q1: "这是多媒体大学（MMU）官方出品的软件吗？",
    a1: "不是。MMU Academic Agent 是由 Wing Kit 开发的独立开源项目，与 Multimedia University 官方无隶属关系。",
    q2: "为什么不能关闭专门给 Academic Agent 用的 Chrome / Edge 窗口？",
    a2: "因为这个工具绝不保存你的学校密码，也不会读取你日常浏览器的 Cookie。它只能连接你亲手登录好的专用 Chrome/Edge 窗口来获取只读数据。平时把该窗口最小化放在任务栏就行；如果不小心关掉，09:00 / 21:00 的自动同步会暂停，Windows 也会弹出可点击的通知提醒你一键恢复。",
    q3: "手机或 Mac 电脑能用吗？",
    a3: "同步程序目前运行在 Windows 10/11 电脑上（依赖 Windows DPAPI 本地加密、计划任务与桌面通知）。不过一旦同步到 Google 日历或导出 .ics，你在 iPhone、Android 手机或 Mac 日历上都能自动看到所有截止日期和课表。",
    q4: "AI 助手会不会误操作帮我交作业或者退课？",
    a4: "不会。全部 16 个 AI MCP 工具和所有网页读取脚本都严格限制为只读，系统里根本没有提交作业、发帖、选课或访问财务页面的写入接口。",
    q5: "需要花钱买付费 AI 会员才能用吗？",
    a5: "完全不需要。截止日期汇总、每周简报、.ics 导出、Google 日历同步和 Windows 提醒都可以独立免费运行，不依赖任何付费 AI 服务。",
    footerNote: "Wing Kit 开发的独立开源项目 · 与 Multimedia University 无关 · MIT 协议",
    footerRepo: "GitHub 仓库",
    footerWiki: "学生指南 Wiki",
    footerRelease: "发布版本",
    footerSecurity: "安全与隐私说明",
    langSwitched: "页面语言已切换为简体中文。",
  },
};

const CLIENT_PROMPTS = {
  antigravity: {
    labelEn: "Antigravity · Auto-loads .agents/plugins/mmu-academic-agent/",
    labelZh: "Antigravity · 自动加载工作区插件 .agents/plugins/mmu-academic-agent/",
    step4:
      "4. Antigravity auto-loads `.agents/plugins/mmu-academic-agent/` from this workspace. Verify `health_check` reports a fresh local snapshot.",
  },
  codex: {
    labelEn: "OpenAI Codex · Merge config.example.toml into ~/.codex/config.toml",
    labelZh: "OpenAI Codex · 将 config.example.toml 合并进 ~/.codex/config.toml",
    step4:
      "4. Register the read-only `mmu-ebwise` stdio MCP server by merging `config.example.toml` into `%USERPROFILE%\\.codex\\config.toml` (pointing to `.venv\\Scripts\\python.exe -I -m mmu_agent.local_snapshot_stdio`). Verify `health_check` reports a fresh local snapshot.",
  },
  claude: {
    labelEn: "Claude Code · Copy .mcp.json.example to .mcp.json",
    labelZh: "Claude Code · 复制 .mcp.json.example 为 .mcp.json",
    step4:
      "4. Copy `.mcp.json.example` to `.mcp.json` so Claude Code loads the read-only `mmu-ebwise` stdio MCP server (`.venv\\Scripts\\python.exe -I -m mmu_agent.local_snapshot_stdio`). Verify `health_check` reports a fresh local snapshot.",
  },
  other: {
    labelEn: "Kiro / Cursor / Any MCP Client · Register local_snapshot_stdio",
    labelZh: "Kiro / Cursor / 任意 MCP 客户端 · 注册 local_snapshot_stdio",
    step4:
      "4. Register the read-only `mmu-ebwise` stdio MCP server pointing to `.venv\\Scripts\\python.exe -I -m mmu_agent.local_snapshot_stdio` in my MCP client config. Verify `health_check` reports a fresh local snapshot.",
  },
};

function buildSetupPrompt(clientKey) {
  const cfg = CLIENT_PROMPTS[clientKey] || CLIENT_PROMPTS.antigravity;
  return [
    "Clone https://github.com/wingkit123/MMU-Academic-Agent.git into a local workspace and set up MMU-Academic-Agent on my Windows machine (strictly read-only, local-first):",
    "",
    "1. Run `.\\bootstrap.cmd -CheckOnly` first (or create `.venv` with Python 3.11+, run `.\\.venv\\Scripts\\python.exe -m pip install -e \".[test,html,pdf]\"`, and `npm install --omit=dev`), then verify the offline baseline with `.\\.venv\\Scripts\\python.exe -m pytest -q`.",
    "2. Start the dedicated browser window via `.\\mmu.cmd start-browser` (add `-IncludeTeams` / `-IncludeOutlook` if I want Teams or Outlook Web read-only checks). Pause and ask me to sign in to MMU eBwise and CLiC inside that dedicated window.",
    "3. Once I confirm login, ask me to open a NORMAL Windows PowerShell window (outside packaged desktop app terminals to avoid WinError 17), `cd` to the repo folder, and run `.\\mmu.cmd setup`. Use `.\\mmu.cmd doctor` to diagnose any issue.",
    cfg.step4,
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
const heroPlayTrigger = document.getElementById("hero-play-trigger");
const heroWatchBtn = document.getElementById("hero-watch-btn");

let currentLang = "en";
let currentClient = "antigravity";
let activeTabKey = "ai";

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

function updateClientPrompt() {
  const cfg = CLIENT_PROMPTS[currentClient] || CLIENT_PROMPTS.antigravity;
  if (promptCode) {
    promptCode.textContent = buildSetupPrompt(currentClient);
  }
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

function selectTab(tabKey, { moveFocus = false } = {}) {
  activeTabKey = tabKey;
  for (const tab of tabs) {
    const isSelected = tab.getAttribute("data-tab") === tabKey;
    tab.setAttribute("aria-selected", String(isSelected));
    tab.toggleAttribute("focusgroupstart", isSelected);
    if (isSelected) {
      tab.scrollIntoView({ block: "nearest", inline: "nearest" });
      if (moveFocus) tab.focus();
    }
  }
  for (const panel of panels) {
    const isMatch = panel.getAttribute("data-panel") === tabKey;
    if (isMatch) {
      panel.removeAttribute("hidden");
    } else {
      panel.setAttribute("hidden", "until-found");
    }
  }
  updateChecklistProgress();
}

for (const tab of tabs) {
  tab.addEventListener("click", () => {
    selectTab(tab.getAttribute("data-tab"));
  });
}

// Keyboard arrow fallback for browsers without native focusgroup support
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

// Sync tab selection when browser Find-in-Page matches inside hidden="until-found" panel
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

// Persist interactive checklist checkboxes
const allCheckboxes = document.querySelectorAll('input[type="checkbox"][data-check-id]');
for (const box of allCheckboxes) {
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

// Hero Play triggers scroll + start story film
function jumpAndPlayFilm(event) {
  if (event) event.preventDefault();
  const filmSection = document.getElementById("film");
  if (filmSection) {
    filmSection.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  if (promoVideo) {
    window.setTimeout(() => {
      promoVideo.play().catch(() => {
        // Autoplay with sound may require direct interaction on video controls
      });
    }, 350);
  }
}

if (heroPlayTrigger) heroPlayTrigger.addEventListener("click", jumpAndPlayFilm);
if (heroWatchBtn) heroWatchBtn.addEventListener("click", jumpAndPlayFilm);

// Main AI Setup Prompt copy button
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

// Click-to-copy on MCP example prompt cards
for (const card of document.querySelectorAll("[data-copy-prompt-key]")) {
  card.addEventListener("click", async () => {
    const key = card.getAttribute("data-copy-prompt-key");
    const dict = TRANSLATIONS[currentLang];
    const raw = (key && dict[key]) || "";
    const cleaned = raw.replace(/^[“「]|[”」]$/g, "");
    const chip = card.querySelector(".copy-chip");
    try {
      await copyTextToClipboard(cleaned);
      card.classList.add("is-copied");
      if (chip) chip.textContent = dict.copiedShort;
      announce(dict.promptCopiedAnnounce);
      window.setTimeout(() => {
        card.classList.remove("is-copied");
        if (chip) chip.textContent = TRANSLATIONS[currentLang].clickToCopy;
      }, 1800);
    } catch {
      // Ignore clipboard failure
    }
  });
}

// Inline command copy buttons inside guided checklists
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
  document.title = dict.pageTitle;

  for (const el of document.querySelectorAll("[data-i18n]")) {
    const key = el.getAttribute("data-i18n");
    if (key && Object.hasOwn(dict, key)) {
      el.textContent = dict[key];
    }
  }

  for (const btn of langButtons) {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-lang-btn") === next));
  }

  if (copyFeedback) copyFeedback.textContent = "";
  updateClientPrompt();
  updateChecklistProgress();

  try {
    localStorage.setItem("mmu_agent_site_lang", next);
  } catch {
    // Ignore storage errors
  }

  if (announceChange) {
    announce(dict.langSwitched);
  }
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
selectTab("ai");
