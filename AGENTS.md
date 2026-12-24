# AGENTS.md: MMU Academic Agent

These rules apply to every coding agent working in this repository.

## External systems

- Treat eBwise and CLIC as read-only. Do not log in, sync external data, write Google Calendar events, or run scheduled or live sync without explicit authorization for the exact target and scope; that authorization persists for the same scope.
- Development checks and tests should use mocks or local fixtures and stay offline. A separately requested online check may contact only the explicitly authorized service and scope; do not write or sync data unless that write is also explicitly authorized.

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
