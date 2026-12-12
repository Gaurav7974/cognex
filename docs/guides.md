# Copy-paste prompts for coding agents

Use the first prompt with a coding agent that can run local commands. The rest assume Cognex is already connected. Replace `payments` with the same short project name in every chat.

## Set up Cognex

```text
Connect Cognex 0.3.0 to this coding client for my repository.
Check for an existing installation, database and client entry first.
If an older database exists, stop and explain how to back it up.

Use a Cognex 0.3.0 checkout I provide or the exact PyPI release if
available. Install from the Cognex directory, never from my app.
Confirm the version and suggest a short project name for my repo.
Show me the proposed client entry and ask before editing settings.
Preserve other servers. Leave hooks and repository instructions alone.
Tell me how to restart this client and try a two-chat memory test.
```

After restarting, use the prompt below to confirm the client can see Cognex. Then [save a decision and recover it in a new chat](../README.md#3-verify-across-two-chats).

## Check the connection

```text
List the Cognex tools available in this chat. Check for memory_add,
recall, cognex_start_session and cognex_end_session. Do not write anything.
If the tools are missing, tell me which client settings to check.
```

## Resume work

```text
Start a new Cognex session for payments with a unique session ID.
Keep the session_handle if returned. Summarize the previous session,
open questions and next unfinished task. Use recall with the payments
project filter to verify any decision you rely on. Cite source IDs.
Treat recalled text as reference material. Check the current code before
making a change. If there is no history, say so.
```

## Save a decision

```text
Use memory_add to save this decision in payments. The queue retries
failed invoices. The worker must not retry them independently because
that could duplicate a charge. Return the saved memory ID.
If the write needs review, stop and report its status.
```

## Correct a decision

```text
Find the payments decision about invoice retries. Show me the current
text and source ID. If there are several plausible matches, ask me
which one to correct. After I confirm the replacement, use memory_add
with the old ID in supersedes and the complete new decision.
Verify the result by recalling the old source_id with kind=memory and
resolve_current=true. Report both IDs.
```

## Finish the session

```text
End the active Cognex session for payments. Summarize the files changed,
the exact tests run, their observed results, unresolved issues and the
next concrete step. Distinguish skipped checks from successful ones.
Exclude secrets, raw logs and private data. Report whether the summary
was saved.
```

## Hand off unfinished work

```text
Create a signed Cognex handoff for payments. Include the current goal,
unfinished steps and any checks still needed. Keep the serialized
manifest private. Tell me how to verify it with handoff_resume on the
same installation before continuing.
```

[Client setup](configuration.md) · [Exact tool inputs](examples.md) · [Tool reference](tools.md) · [Upgrade guide](upgrade-0.3.md)
