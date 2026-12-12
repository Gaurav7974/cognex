# Optional capture hooks

Point the host's command hook at the absolute path to the installed executable. Use the same project and database as the MCP server. Register once per event. Do this only in trusted local settings. Cognex does not edit the host configuration when you run a hook.

| Host | Command | Events |
|---|---|---|
| [Claude Code](https://code.claude.com/docs/en/hooks) | `cognex hook --host claude --project payments` | PreToolUse, PostToolUse, PreCompact, SessionStart, UserPromptSubmit |
| [Codex](https://developers.openai.com/codex/hooks/) | `cognex hook --host codex --project payments` | PreToolUse, PostToolUse, PreCompact, SessionStart, UserPromptSubmit |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/) | `cognex hook --host gemini --project payments` | BeforeTool, AfterTool, PreCompress, SessionStart, BeforeAgent |

A single command hook in a host using the Claude Code settings format looks like this. Adapt the executable path. Live client configuration and event delivery remain unverified.

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "cognex hook --host claude --project payments"}]}
    ]
  }
}
```

The command reads one JSON event from stdin. It logs the project, session ID, host, event, timestamp and recognized tool name. Raw tool arguments and responses are discarded. Only a user prompt starting with `remember:` requests an episodic note. The same review rules apply. Avoid secrets. Hook metadata and pending writes are retained locally.

Before compaction, the hook saves up to five source IDs. On session start or the next prompt with the same session ID, it follows corrections and returns up to five 160-character notes and recent tool names in `hookSpecificOutput.additionalContext`. A different session starts with the project digest and current memories. A host that ignores this field will not inject the snapshot.

Test locally with a disposable path in PowerShell.

```powershell
'{"session_id":"s","hook_event_name":"UserPromptSubmit","prompt":"remember: prefer a staged rollout"}' | cognex hook --host claude --project demo --db-path demo.db
'{"session_id":"s","hook_event_name":"SessionStart"}' | cognex hook --host claude --project demo --db-path demo.db
```
