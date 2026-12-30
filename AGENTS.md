# AGENTS.md: MMU Academic Agent

These rules apply to every coding agent working in this repository.

## External systems

- Treat eBwise and CLIC as read-only (never submit or mutate anything on MMU portals).
- Agents may run live sync (`fast-check`, `refresh`, `deep-sync`, `scheduled-sync`) and write/update Google Calendar events (`calendar-sync`) directly when syncing or verifying changes, without asking for extra confirmation each time.
- Automated tests (`pytest`) must still use mocks and local fixtures only and stay offline.

## Credentials and private data

- Never read env files, key stores (including the OS keyring used by `mmu-credential`), tokens, or credential values, and never paste them into agent context, logs, or reports.
- Do not use real student data in tests or fixtures.

## Tests and checks

- Tests must use mocks and local fixtures only. They must not contact MMU, Google, or other services.
- Safe checks, in this exact form:
  - `python -m ruff check`
  - `python -m pytest -q tests`

## Releases

- Pushing a release tag currently triggers a public GitHub release workflow.
- Do not create or push release tags, and do not publish packages or releases, unless that specific release is authorized by the user.
- Do not modify the release workflow without explicit authorization.

## Working tree

- Preserve existing uncommitted work. Do not reset, revert, stash, clean, or overwrite changes you did not make.
