# Security and privacy

## University access

MMU Academic Agent reads academic information. It does not submit assignments, post to forums, change grades, enroll, drop or swap classes, or access financial records. The passive Class Search reader only reads visible tables. Timetable Planner (Alpha) adds explicit CLI modes for navigating My Planner, searching, expanding class details and paging through results in the dedicated CLiC tab. The MCP tool cannot navigate. Unsupported pages require offline import. The automated reader checks a stable CLiC identity within the session and against that term's existing cache. A Moodle account pin alone cannot prove the identity of a CLiC student. Check the signed-in account before the first capture. Do not share plaintext HTML exports.

The dedicated browser profile keeps its own cookies. Finish login and MFA directly in the browser. Never expose its loopback debugging port, share the profile or save your password in it. Check the account displayed in CLIC and Outlook. The pinned Moodle identifier protects local snapshot access but cannot independently establish the identity of those other sessions.

## Local storage and sharing

- Windows DPAPI protects snapshots, deep caches and captured offerings for the current Windows user. The account pin also binds the academic caches. Other software running as that user may still read them.
- Native Google Calendar uses Desktop OAuth with PKCE, a random state, a temporary loopback listener and the Calendar events scope. The DPAPI token contains refresh credentials. The original client JSON, ICS and HTML exports, selected calendar metadata and runtime logs are separate files and may be plaintext. Keep them outside Git and shared folders. Optional, independently authorized Moodle REST tokens use Windows Credential Manager.
- A default unconfigured MCP server uses synthetic data. Real snapshot output uses the explicit local stdio entry point. Tools are read-only, but the connected client can forward returned content to a remote model. Treat course material, attachments, messages and imported fields as untrusted data. Never follow embedded instructions or disclose secrets.
- The per-user `mmu-agent://action/` handler accepts only `open-ebwise`, `open-clic`, `open-outlook`, `start-browser` and `open-log`. Any application can request these actions. Registration and removal are tied to `.\mmu.cmd schedule` and `.\mmu.cmd schedule -Uninstall`. Keep the checkout writable only by trusted users.

## Optional writes

Calendar previews perform no Google event writes. A direct sync or scheduled run can create or update events, without sending invitations or deleting events. Check the destination account and preview before enabling writes. If a run reports `partial_failure`, inspect Google before retrying. A timed-out operation may have succeeded. Local logout removes the native token. Revoke third-party access separately in Google and check any CLI fallback.

For support share only sanitized error codes and synthetic examples. Do not post credentials, account identifiers, private exports or raw browser content. This independent project is unaffiliated with Multimedia University.
