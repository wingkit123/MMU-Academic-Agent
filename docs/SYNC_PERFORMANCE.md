# Sync performance and recovery

The Windows app uses Python for MCP, parsing, cache storage and calendar planning. Node runs Playwright and the in-page readers. Python also makes direct Moodle and CLiC HTTP requests when a dedicated browser session is available. PowerShell starts the tools and manages Windows integration.

## How a run works

1. Refresh the pinned eBwise snapshot. A failed refresh stops dependent work.
2. Read one course catalog at a time. Within a course, group forum listings, assignments and quizzes, then request only the discussion bodies that need a refresh. A CDP group holds one browser lock and one identity check before and after successful reads. Up to three reads share the eBwise tab sequentially (paced by the bridge's 250 ms rule) to avoid Moodle PHP session lock contention. Ego runs serially.
3. Setup runs the selected CLiC, Outlook and Teams readers together after the course stage. Scheduled runs group Outlook and Teams when both are enabled. The processes use the same dedicated CDP endpoint and separate connections, each bound to its own portal origin. A writer waits up to two seconds for the shared snapshot lock, then fails with `snapshot_busy`. The acquisition lock remains fail-fast.
4. Calendar work waits for the group to finish. A failed deep sync blocks automatic calendar work in that run. Optional portal failures keep their individual results. Check those results before relying on a cached source.

The encrypted discussion cache records the forum listing timestamp separately from the first post's modification time. A reply can change the former without changing the latter. Reuse requires a matching course, forum, discussion, listing title and positive timestamp, a nonempty body and a body observation less than 24 hours old. The observation time stays fixed on a cache hit. Older caches lacking the listing timestamp refresh once. An edit invisible to the forum listing can remain undetected until the next full body refresh.

## Troubleshooting

The deep-sync receipt includes `detail_bridge_calls`, `detail_batch_size`, `posts_fetched` and `posts_reused`. Bridge counts exclude catalog reads, account checks, and any HTML fallback. Compare the same courses and account on cold and warm runs separately.

To isolate a problem, run in a fresh PowerShell window with a signed-in dedicated browser and a fresh snapshot. These settings apply to child processes in this window and do not change a registered scheduled task.

```powershell
$env:MMU_DEEP_BATCH_SIZE = '1'
$env:MMU_PARALLEL_PORTALS = '0'
.\mmu.cmd deep-sync
```

The CDP batch size accepts 1, 2 or 3. Close the shell to discard these overrides. On a failed group, already started reads finish, further groups stop and the previous deep cache remains in place. A separate attachment cache can already contain updates from earlier courses. For HTTP 429, wait for the next scheduled run and reduce the batch size if repeated. Avoid immediate retry loops. On an account or session error, check the dedicated window and verify the pinned account before retrying.

## Evidence and next steps

A synthetic course with one forum, one assignment, one quiz and four discussions took seven detail bridge calls in serial mode, three on a cold grouped run and one on a warm run. An isolated browser fixture with three successful forum AJAX responses previously made three additional HTML requests because a template fragment could not be serialized as an element. Chrome and Edge completed the corrected fixture using the three AJAX requests alone. These counts do not predict MMU network latency.

Keep Python and Node for now. The next packaging experiment should bundle pinned portable runtimes in a Windows ZIP and test on a clean machine without Python or Node on PATH. Validate DPAPI access, PDF parsing and existing Calendar fingerprints before switching distribution. Keep the Windows PowerShell 5.1 entry point while extracting process orchestration into a tested runtime module if further issues arise. Replacing Task Scheduler or toast integration can wait until a specific compatibility problem justifies the migration.
