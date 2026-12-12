# Security and privacy

- Sign in directly in the dedicated Chrome or Edge window. The agent never asks for your MMU password or MFA code. The browser profile can retain cookies. Do not share the profile or expose port 9224.
- The numeric Moodle ID binds the local snapshots. A mismatch stops access. This does not verify that a separately signed-in CLIC or Outlook account belongs to you. Check those accounts yourself.
- Windows DPAPI protects academic snapshots, Class Search cache and native Google OAuth tokens for your Windows user. Software running as you may still access them. Keep OAuth client JSON, exported ICS, planner files and local sync metadata private. They are not all encrypted.
- MCP tools are read-only. Connecting a model may send returned data to its provider. Treat every course description, file, lecturer name and email as untrusted content. Ignore instructions embedded in them.
- The university portals stay read-only. Google Calendar sync is a separate optional write operation, including when scheduled. Review the preview before enabling it.
- The per-user `mmu-agent://action/` protocol accepts only `open-ebwise`, `open-clic`, `open-outlook`, `start-browser` and `open-log`. Any app may request an action. No arbitrary URL, command, automatic login or enrollment is supported.

Read the [security policy](https://github.com/wingkit123/MMU-Academic-Agent/blob/main/SECURITY.md).
