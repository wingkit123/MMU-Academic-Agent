# MMU Academic Mini Dashboard (Chrome extension, developer build)

An optional Chrome extension that opens a compact, read-only MMU view in Chrome's side panel when you click its toolbar icon. It shows:

- today's classes from your CLiC class schedule
- eBwise deadlines and assignments for the next 30 days (and anything overdue in the last 3 days)
- eBwise course announcements from the last 14 days
- CLiC attendance, with classes below 80% listed first
- when each source was last updated, and whether you are signed out

You do not need PowerShell, CMD, `.\mmu.cmd dashboard` or a local server to use it. It works on its own and does not need the rest of MMU Academic Agent. The panel has English and Simplified Chinese text. Use the button at the top right to switch.

> **Developer build.** This is an unpacked extension that you load yourself. It is not published on the Chrome Web Store. Chrome may show a "developer mode extensions" notice.

## Install once (load unpacked)

If you use MMU Academic Agent, install the extension in its dedicated Chrome window (the one opened by `.\mmu.cmd` setup or refresh, with the profile in `%LOCALAPPDATA%\MMU-Academic-Agent\browser-profile`). That profile already holds your eBwise and CLiC sign-in, so the extension uses the same login. Extensions belong to one Chrome profile, so it appears only in the profile where you load it. Your everyday Chrome profile is not affected.

1. Download or clone this repository and keep the `silent-extension/extension` folder somewhere permanent. Chrome loads the extension from that folder, so do not delete or move it afterwards.
2. In the dedicated MMU Academic Agent Chrome window (or your own Chrome profile if you use the extension on its own), open `chrome://extensions` (Chrome 116 or newer).
3. Turn on **Developer mode** (top right).
4. Click **Load unpacked** and choose the `silent-extension/extension` folder (the one that contains `manifest.json`).
5. Click the puzzle-piece icon in the toolbar and pin **MMU Academic Mini Dashboard**.
6. Click the pinned icon. The side panel opens.

You load it by hand once per profile. MMU Academic Agent does not install it for you: Google Chrome 137 and newer ignore the `--load-extension` command-line flag, and the agent does not set machine-wide Chrome policies. The extension stays installed in the dedicated profile between launches.

Sharing the profile login does not share data. The extension keeps its own copy in `chrome.storage.local`. It does not read the desktop agent's encrypted snapshots, and the agent does not read the extension's data.

To update after pulling new code, open `chrome://extensions` and click the reload icon on the extension card. Reload any open CLiC tab after that.

To remove it, click **Remove** on the extension card. Chrome deletes the extension's saved data at the same time.

## Daily use

1. Sign in to eBwise (`https://ebwise.mmu.edu.my`) in a tab of the same Chrome profile as usual. The extension uses that session; it never asks for or stores your password.
2. Click the toolbar icon. The panel loads eBwise deadlines and announcements on its own when the saved copy is older than 15 minutes. Press **Refresh** at any time.
3. For CLiC, open **View My Classes/Schedule** and **Attendance** in CLiC (`https://clic.mmu.edu.my`). While those pages are open, the extension reads what they show and saves the latest successful copy. The **Open CLiC** and **Open CLiC schedule / attendance** buttons open these pages.

If eBwise says you are signed out, a red notice with a **Sign in to eBwise** button appears. Sign in in the tab it opens, then press **Refresh**. A CLiC session timeout shows a similar notice.

## Permissions

| Permission | Why |
| --- | --- |
| `sidePanel` | Show the dashboard in Chrome's side panel and open it from the toolbar icon. |
| `storage` | Save the latest copy of your data in this Chrome profile (`chrome.storage.local`). |
| `https://ebwise.mmu.edu.my/*` | Read deadlines and announcements with your signed-in eBwise session. |
| `https://clic.mmu.edu.my/*` | Read your schedule and attendance from CLiC pages you open. |

The extension asks for no other sites, and no `tabs`, `cookies`, `scripting`, `alarms`, `nativeMessaging`, `identity` or Google permissions.

### If the panel says you are signed out but you are not

Chrome only sends your eBwise and CLiC sign-in to the extension when the extension may access those sites. If its site access was limited (for example to "On click"), the panel cannot tell that apart from being signed out. To restore it:

1. Open `chrome://extensions` and click **Details** on the **MMU Academic Mini Dashboard** card.
2. Under **Site access**, choose **On specific sites** and make sure both `https://ebwise.mmu.edu.my` and `https://clic.mmu.edu.my` are listed. Add any that are missing. "On all sites" also works, but the extension needs only these two.
3. Click the reload icon on the extension card.
4. Reload every CLiC tab that was already open, so the new copy of the extension can read it.
5. Open the side panel and press **Refresh**.

These menu names come from current Chrome versions and may differ in yours; please check what your Chrome shows. The panel tells the cases apart: **No access to eBwise in Chrome** means step 2 is needed, **Signed out of eBwise** or **eBwise session expired** means eBwise itself wants you to sign in again, **Signed out of CLiC** means a CLiC tab showed the sign-in page, and **CLiC session expired** means a CLiC tab showed PeopleSoft's timeout page. Only the main CLiC page sets the CLiC sign-in status; frames inside it do not.

## What it reads and how

**eBwise.** When you open the panel or press Refresh, the panel loads `https://ebwise.mmu.edu.my/my/` to get the page's session key, then calls these read-only Moodle functions through eBwise's own `/lib/ajax/service.php` endpoint:

- `core_calendar_get_action_events_by_timesort` (deadlines and assignments)
- `core_course_get_enrolled_courses_by_timeline_classification` (your current courses)
- `mod_forum_get_forums_by_courses` and `mod_forum_get_forum_discussions` (announcement forums)

The code refuses any other function name. It never submits, posts, marks or changes anything.

**CLiC.** A content script runs only on `https://clic.mmu.edu.my` pages. It reads the visible page text and tables, using the same parsing rules as the desktop agent (`mmu_agent/clic_parser.py`). It never clicks, types, navigates or submits. Only non-empty results are saved, so a blank or half-loaded page does not erase your last good copy.

## Data storage

- Everything is kept in this extension's `chrome.storage.local` in your Chrome profile: the last eBwise result, the last CLiC schedule, the last CLiC attendance, CLiC session status and your language choice.
- Nothing is sent to any server other than the two MMU portals you are already using. There is no analytics, no external service and no Python receiver or Native Messaging host.
- Nothing is written to Google Calendar. Use the main MMU Academic Agent `calendar-sync` command if you want phone reminders.
- **Clear saved data** at the bottom of the panel deletes the saved portal data. Removing the extension deletes it too.
- `chrome.storage.local` is not encrypted the way the desktop agent's DPAPI snapshots are. Anyone who can use your Chrome profile can read it. Do not install this on a shared Chrome profile.

## Limitations

- **CLiC updates only while a matching CLiC page is open.** The extension does not sign in to CLiC or open CLiC pages on its own. If you have not opened your schedule or attendance page recently, the panel shows the last saved copy and its age.
- A CLiC tab that was already open before you installed or reloaded the extension cannot be read until you reload that tab. The panel tells you when this happens.
- "Today's classes" uses the dated week that CLiC showed when it was saved. If that week does not include today, the panel shows no classes for today. Open the schedule again to save the current week.
- Announcements depend on eBwise allowing the forum functions for browser requests. If eBwise rejects them, the panel says announcements are unavailable and still shows deadlines.
- eBwise data refreshes only when the panel is open. There is no background polling, notification or scheduled sync.
- The extension does not check that the eBwise and CLiC accounts belong to the same student. Use it only in your own Chrome profile.
- No toolbar icon image is included yet, so Chrome shows its default letter icon.
- Changes in MMU portal layouts can stop the CLiC reader from finding data. The panel then keeps the last saved copy and marks it as out of date.

This independent student project is unaffiliated with Multimedia University.
