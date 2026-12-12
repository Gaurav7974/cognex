# Upgrading Cognex from 0.2.0 to 0.3.0

This release changes MCP tool discovery, upgrades the database to schema 25 and requires sync protocol 2. Plan a maintenance window for every peer. Keep the old environment and its data until verification is complete.

## Before opening the database

1. Stop all clients, sync services and hooks that write to Cognex.
2. Back up the **whole** `~/.cognex.db/` directory, including SQLite sidecar files and the private `keys/` directory. Include any custom `--db-path` locations. Keep the backup outside your repository. Never share the private key.
3. Install the release wheel in a fresh Python environment. Confirm the new executable reports 0.3.0 with `cognex --version`. If it fails to start, see [troubleshooting](configuration.md#troubleshooting).
4. Make a second, writable copy of the backup. Point `cognex --db-path "/path/to/copy/cognex.db" --status` at the copy. Check session history and a known citation with your MCP client using the same path. The signing key still comes from the user home directory. Never connect the test copy to a sync peer.

## Client changes

| Previous use | 0.3.0 |
| --- | --- |
| `memory_search`, `memory_get_context`, `unit_search`, `ledger_find_similar` | Use `recall` with an explicit project and the appropriate kind. Update callers for the new result format. |
| Recording decisions and raising questions | Use `note_reasoning`. Close a question with `question_resolve` and a saved answer ID. |
| Full state transfer over MCP | Use a signed handoff to continue work on the same installation. It carries a briefing. Full bundle export remains a Python API. |
| Trust, sync, transcript and administrative tools | Removed from default MCP dispatch. Review integrations individually. There is no automatic alias for each old call. |
| Reusing a session ID | Allocate a new ID each time. Keep the project stable and pass the returned session handle when present. |
| Global decay | Specify `--project NAME` or explicitly request `--all-projects`. Preview first. |
| Python imports from `cognex_mcp.types` | The obsolete input definitions were removed. Use the tool schemas returned by MCP discovery. |

See the [eight default tools](tools.md) for arguments, review status and optional operations. A queued write becomes available only after local approval.

## Cutover and rollback

After verifying the copy, point clients at the new executable and the original database. Start one client first, check the migrated data and refresh tool discovery. Review the contents and create a new signed handoff to establish a fresh integrity baseline. The digest now includes project identity and excludes volatile read counters.

Upgrade both sync peers before resuming. The first exchange includes existing records. Later exchanges track changes and deletions. Earlier deletions have no historical markers. Use independent databases because copying a database duplicates its sync identity. Conflicting corrections stop the exchange for manual reconciliation.

To roll back, stop all writers, save the upgraded directory separately and restore the untouched backup with its original keys and 0.2.0 environment. Changes after the backup need separate recovery. Never open the upgraded database with the old server.
