const TRANSLATIONS = {
  en: {
    pageTitle: "MMU Academic Agent — Local Read-Only Study Companion by Wing Kit",
    skipLink: "Skip to main content",
    navFeatures: "What It Does",
    navMcp: "With Your AI",
    navSafety: "Safety",
    navStart: "Get Started",
    navFaq: "FAQ",
    pillReadOnly: "100% Local & Read-Only",
    pillWindows: "Windows 10 / 11 · Open-Source Side Project by Wing Kit",
    heroTitlePre: "Never miss a ",
    heroTitleHl: "moved MMU deadline",
    heroTitlePost: " again.",
    heroLeadPre: "A calm, ",
    heroLeadHl1: "strictly read-only",
    heroLeadMid: " Windows helper for Multimedia University students. It watches eBwise deadlines, CLiC ",
    heroLeadHl2: "80% attendance",
    heroLeadPost: ", Microsoft Teams course channels, and Google Calendar — without storing your password or touching your submissions.",
    ctaFilm: "Watch 110s Film",
    ctaStart: "Get Started in 3 Steps",
    ctaGithub: "View on GitHub",
    honestNotePre: "Runs locally on your Windows PC. Keep its ",
    honestNoteHl: "dedicated Chrome/Edge window open (minimized is fine)",
    honestNotePost: " for automatic syncs — it never submits homework, never enrolls courses, and never uploads your password.",
    stat1Num: "0",
    stat1Label: "MMU passwords stored anywhere",
    stat2Num: "80%",
    stat2Label: "CLiC attendance barring radar",
    stat3Num: "2× / day",
    stat3Label: "Auto sync at 09:00 & 21:00",
    stat4Num: "16",
    stat4Label: "Strictly read-only AI MCP tools",
    filmHeading: "See how it works in 110 seconds",
    filmLead:
      "What happens when a lecturer quietly moves a report deadline in an eBwise announcement? Follow one real workflow from detection to calendar update.",
    story1Badge: "Step 1 · Change",
    story1Title: "Deadline moved: 13 Dec → 10 Dec",
    story1Desc: "Lecturer edits a report due date inside an eBwise announcement.",
    story2Badge: "Step 2 · Detect",
    story2Title: "Flagged in local snapshot",
    story2Desc: "Refreshes your DPAPI-encrypted cache and spots the date mismatch.",
    story3Badge: "Step 3 · Preview",
    story3Title: "You review the exact diff first",
    story3Desc: "Shows what will change before writing a single event.",
    story4Badge: "Step 4 · Synced",
    story4Title: "Calendar & phone stay updated",
    story4Desc: "Updates Google Calendar or .ics cleanly — zero guesswork.",
    filmCaption:
      "Playing local-hosted preview (8.28 MB). Want the crisp 1080p 60fps master edition?",
    filmDownload: "Download 1080p60 on Release v0.2.0",
    filmTranscriptSummary: "Read a quick text summary of the 110-second film",
    filmTranscriptBody:
      "The film follows an MMU student whose lecturer posts a revised deadline in eBwise. MMU Academic Agent refreshes the local encrypted snapshot, flags the date discrepancy between eBwise and Google Calendar, lets the student preview the exact diff before writing, updates the calendar cleanly, and answers natural-language questions through 16 read-only MCP tools.",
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
    mcpHeadingPre: "Let your own AI ",
    mcpHeadingHl: "actually know your MMU life",
    mcpLead:
      "Normally, AI assistants have zero idea what courses you take or when your assignments are due. With this local MCP server — ready out of the box via the Antigravity workspace plugin, OpenAI Codex (`config.toml`), or Claude Code (`.mcp.json`) — you or any student can let their own AI assistant safely look up real MMU deadlines, attendance, announcements, and timetable on demand.",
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
    startHeading: "Two easy ways to get started",
    startLead:
      "Whether you prefer clicking an installer yourself or letting an AI assistant set everything up, both paths take under 5 minutes on Windows.",
    browserRuleTag: "Important Rule",
    browserRuleTitle: "Do not close the dedicated Academic Agent Chrome/Edge window",
    browserRuleBodyPre: "To avoid storing your password, MMU Academic Agent uses its own isolated Chrome/Edge window. ",
    browserRuleBodyHl: "Keep that window open (minimizing it to the taskbar is totally fine!)",
    browserRuleBodyPost: " so 09:00 and 21:00 background syncs keep running. If you close it or your login expires, Windows pops up a one-click notification to reopen it.",
    pathATitle: "Option A: For everyone (Double-click installer)",
    pathASub: "No command-line experience required.",
    pathAStep1: "Download the project ZIP from GitHub and extract it to a normal folder (for example D:\\MMU-Academic-Agent).",
    pathAStep2: "Double-click bootstrap.cmd inside the extracted folder. It checks Python, Node.js, and Git for you.",
    pathAStep3: "Run .\\mmu.cmd setup (pick modules in one screen, sign in, watch live sync progress), and adjust any time with .\\mmu.cmd configure.",
    pathADownload: "Download Latest Release (v0.2.0)",
    pathAWiki: "Read Illustrated Student Wiki",
    pathBTitle: "Option B: One-prompt setup with an AI assistant",
    pathBSub: "Works with Antigravity (built-in plugin), OpenAI Codex (~/.codex/config.toml), Claude Code (.mcp.json), Kiro, and Cursor.",
    copyBtn: "Copy Setup Prompt",
    copiedMsg: "Prompt copied! Paste it into your AI assistant chat.",
    copyFailMsg: "Could not auto-copy. Please select and copy the text box above.",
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
    footerRelease: "Release v0.2.0 (1080p60 Film)",
    footerSecurity: "Security & Privacy",
    langSwitched: "Language switched to English.",
  },
  zh: {
    pageTitle: "MMU Academic Agent — Wing Kit 开发的本地只读 MMU 学业助手",
    skipLink: "跳到主要内容",
    navFeatures: "核心功能",
    navMcp: "AI 联动 (MCP)",
    navSafety: "安全隐私",
    navStart: "快速上手",
    navFaq: "常见问题",
    pillReadOnly: "100% 本地只读",
    pillWindows: "Windows 10 / 11 · Wing Kit 开源 Side Project",
    heroTitlePre: "别再因为老师临时改期，错过任何一次 ",
    heroTitleHl: "MMU 截止日期",
    heroTitlePost: "。",
    heroLeadPre: "专为多媒体大学（MMU）学生打造的",
    heroLeadHl1: "严格只读",
    heroLeadMid: " Windows 助手。帮你自动盯着 eBwise 作业改期、CLiC ",
    heroLeadHl2: "80% 出勤红线",
    heroLeadPost: "、Microsoft Teams 课程频道与日历同步——绝不保存密码，也绝不代交作业或抢课。",
    ctaFilm: "观看 110 秒介绍片",
    ctaStart: "3 步快速开始",
    ctaGithub: "前往 GitHub",
    honestNotePre: "纯本地运行在你的 Windows 电脑上。自动同步期间只需保持",
    honestNoteHl: "专用 Chrome/Edge 窗口开启（最小化到任务栏即可，不要关闭）",
    honestNotePost: "——它不存密码、不代交作业、不自动选课。",
    stat1Num: "0",
    stat1Label: "零密码存储，绝不上传账号信息",
    stat2Num: "80%",
    stat2Label: "CLiC 出勤禁考红线自动预警",
    stat3Num: "每天 2 次",
    stat3Label: "09:00 & 21:00 自动定时同步",
    stat4Num: "16 个",
    stat4Label: "严格只读 AI MCP 工具",
    filmHeading: "110 秒看懂它如何帮到你",
    filmLead:
      "当老师在 eBwise 公告里悄悄把报告截止时间提前了，会发生什么？完整演示从发现变更到同步 Google 日历的全过程。",
    story1Badge: "第 1 步 · 改期",
    story1Title: "截止日期提前：12月13日 → 12月10日",
    story1Desc: "老师在 eBwise 课程公告里悄悄修改了报告提交时间。",
    story2Badge: "第 2 步 · 捕捉",
    story2Title: "本地快照立刻识别差异",
    story2Desc: "刷新本机 DPAPI 加密快照，精准标出日期冲突。",
    story3Badge: "第 3 步 · 预览",
    story3Title: "写入前先给你看完整 Diff",
    story3Desc: "清楚展示将要新建/修改的日程，确认无误才动手。",
    story4Badge: "第 4 步 · 同步",
    story4Title: "电脑与手机日历自动更新",
    story4Desc: "同步到 Google 日历或 .ics，不再靠记忆硬扛。",
    filmCaption: "当前播放同源托管预览版（8.28 MB）。想看高清 1080p 60fps 原画版？",
    filmDownload: "在 Release v0.2.0 下载 1080p60 原画",
    filmTranscriptSummary: "展开阅读 110 秒宣传片的文字简介",
    filmTranscriptBody:
      "短片以一名 MMU 学生的真实周常为主线：老师在 eBwise 修改了作业截止日期，MMU Academic Agent 刷新本地加密快照后识别出日期差异，先给学生预览变更明细，再安全更新至 Google 日历，同时支持通过 16 个只读 MCP 工具用自然语言随时向 AI 提问。",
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
    mcpHeadingPre: "接入 MCP 后，让你的 AI ",
    mcpHeadingHl: "真正懂你在 MMU 的一切",
    mcpLead:
      "平时直接问 AI「我这周要交什么作业？」，它根本不知道你选了什么课。装上这个本地只读 MCP（支持 Antigravity 内置插件、OpenAI Codex 的 config.toml 与 Claude Code 的 .mcp.json）后，你或任何安装它的 MMU 同学都能让自己的 AI 助手随时安全查询你本人的作业、出勤率、老师公告与课表。",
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
    startHeading: "两种简单方式，5 分钟上手",
    startLead: "无论你是普通同学想直接双击安装，还是习惯让 AI 助手代劳，都可以零门槛开始。",
    browserRuleTag: "重要提醒",
    browserRuleTitle: "不要关闭 Academic Agent 专用的 Chrome / Edge 窗口",
    browserRuleBodyPre: "因为程序绝不保存你的学校密码，它只能通过你亲手登录的专用 Chrome/Edge 窗口读取数据。",
    browserRuleBodyHl: "请保持该专用窗口开启（最小化到任务栏完全没问题，但不要点 × 关闭）",
    browserRuleBodyPost: "，这样每天 09:00 和 21:00 的自动同步才会持续运行；万一不小心关掉或登录过期，Windows 会弹通知让你一键重新打开。",
    pathATitle: "方式 A：普通同学（双击安装器）",
    pathASub: "不需要懂编程或命令行。",
    pathAStep1: "从 GitHub 下载项目 ZIP 压缩包，解压到普通文件夹（例如 D:\\MMU-Academic-Agent）。",
    pathAStep2: "双击文件夹里的 bootstrap.cmd，它会自动检查并引导安装所需的运行环境。",
    pathAStep3: "运行 .\\mmu.cmd setup（一屏勾选模块、自动打开登录页、实时查看首次同步进度），后续可随时用 .\\mmu.cmd configure 开关模块与管理缓存。",
    pathADownload: "下载最新版本 (v0.2.0)",
    pathAWiki: "查看图文学生 Wiki",
    pathBTitle: "方式 B：发一段话给 AI 助手一键部署",
    pathBSub: "支持 Antigravity（内置插件）、OpenAI Codex（~/.codex/config.toml）、Claude Code（.mcp.json）、Kiro 与 Cursor。",
    copyBtn: "一键复制部署提示词",
    copiedMsg: "已复制提示词！直接粘贴到你的 AI 助手对话框即可。",
    copyFailMsg: "自动复制失败，请手动选中上方文本框内容复制。",
    faqHeading: "常见问题解答",
    faqLead: "把非技术同学和家人最常问的 5 个问题一次说清。",
    q1: "这是多媒体大学（MMU）官方出品的软件吗？",
    a1: "不是。MMU Academic Agent 是由 Wing Kit 开发的独立开源 Side Project，与 Multimedia University 官方无隶属关系。",
    q2: "为什么不能关闭专门给 Academic Agent 用的 Chrome / Edge 窗口？",
    a2: "因为这个工具绝不保存你的学校密码，也不会读取你日常浏览器的 Cookie。它只能连接你亲手登录好的专用 Chrome/Edge 窗口来获取只读数据。平时把该窗口最小化放在任务栏就行；如果不小心关掉，09:00 / 21:00 的自动同步会暂停，Windows 也会弹出可点击的通知提醒你一键恢复。",
    q3: "手机或 Mac 电脑能用吗？",
    a3: "同步程序目前运行在 Windows 10/11 电脑上（依赖 Windows DPAPI 本地加密、计划任务与桌面通知）。不过一旦同步到 Google 日历或导出 .ics，你在 iPhone、Android 手机或 Mac 日历上都能自动看到所有截止日期和课表。",
    q4: "AI 助手会不会误操作帮我交作业或者退课？",
    a4: "不会。全部 16 个 AI MCP 工具和所有网页读取脚本都严格限制为只读，系统里根本没有提交作业、发帖、选课或访问财务页面的写入接口。",
    q5: "需要花钱买付费 AI 会员才能用吗？",
    a5: "完全不需要。截止日期汇总、每周简报、.ics 导出、Google 日历同步和 Windows 提醒都可以独立免费运行，不依赖任何付费 AI 服务。",
    footerNote: "Wing Kit 开发的独立开源 Side Project · 与 Multimedia University 无关 · MIT 协议",
    footerRepo: "GitHub 仓库",
    footerWiki: "学生指南 Wiki",
    footerRelease: "Release v0.2.0（1080p60 原画片）",
    footerSecurity: "安全与隐私说明",
    langSwitched: "页面语言已切换为简体中文。",
  },
};

const announcer = document.getElementById("live-announcer");
const langButtons = document.querySelectorAll("[data-lang-btn]");
const copyButton = document.getElementById("copy-prompt-btn");
const copyFeedback = document.getElementById("copy-feedback");
const promptCode = document.getElementById("ai-prompt-text");

let currentLang = "en";

function announce(message) {
  if (!announcer) return;
  announcer.textContent = "";
  window.setTimeout(() => {
    announcer.textContent = message;
  }, 40);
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

  if (copyFeedback) {
    copyFeedback.textContent = "";
  }

  try {
    localStorage.setItem("mmu_agent_site_lang", next);
  } catch {
    // Ignore storage errors in private browsing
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

if (copyButton && promptCode) {
  copyButton.addEventListener("click", async () => {
    const text = promptCode.textContent.trim();
    const dict = TRANSLATIONS[currentLang];
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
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
      if (copyFeedback) copyFeedback.textContent = dict.copiedMsg;
      announce(dict.copiedMsg);
    } catch {
      if (copyFeedback) copyFeedback.textContent = dict.copyFailMsg;
      announce(dict.copyFailMsg);
    }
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
