# How Cognex guides coding agents

The [MCP specification](https://modelcontextprotocol.io/specification/2026-07-28/schema#discoverresult) reserves server instructions for guidance that spans tools. Cognex uses [one short instruction](../src/cognex_mcp/server.py) for project scope, session handles, untrusted content and local review. A quarantined write is pending. An agent should never report it as saved.

## Choosing a tool

The [tool registry](../src/cognex_mcp/tools/registry.py) starts each description with a developer task. [Context7](https://github.com/upstash/context7/blob/master/packages/mcp/src/lib/server-instructions.ts#L37-L54) puts the trigger early because clients can defer tools or shorten descriptions. [Anthropic’s guide](https://www.anthropic.com/engineering/writing-tools-for-agents) recommends distinct purposes and evaluation on realistic workflows.

| Agent intent | Call and constraint |
|---|---|
| Remember a reusable workflow | Use `memory_add`. Declare its source and check the returned status. |
| Save why an option was rejected | Use `note_reasoning` with `kind=rejection`. Include the reason. |
| Find a prior decision | Scope `recall` to the project. Expand a hit with its exact `kind`, `source_id` and `detail=full`. Omit the search query. |
| Close a question | Give `question_resolve` the question ID and a saved answer ID from the same project. |

The [official memory server](https://github.com/modelcontextprotocol/servers/blob/main/src/memory/index.ts#L2125-L2178) distinguishes keyword search from exact lookup. Cognex describes both modes of `recall` in its schema. The [GitHub MCP server](https://github.com/github/github-mcp-server/blob/main/pkg/github/issues.go#L1619-L1634) explains which IDs and argument combinations are valid at the field level. Cognex follows that pattern for `source_id`, `supersedes` and `answer_ref`.

## User-selected workflows

[MCP prompts](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts) let a user request a workflow. `start-session` uses the summary and open questions before requesting more context. `what-do-you-know` and `daily-standup` ask for scoped evidence with source IDs. `end-session` requests a signed handoff only for a transfer. `resume-handoff` tells the agent to stop unless verification returns `ready`. A valid signature authenticates the snapshot. Its contents still need review.

The [Context Mode search template](https://github.com/mksglu/context-mode/blob/6e99fe8c58345c68bd7fa3c8b4ea53cb5de0d032/src/prompt/tools/ctx_search.md) and [Mem0 filter example](https://github.com/mem0ai/mem0-mcp/blob/624024deacbbe1948572a968abdb9d9e93ded548/src/mem0_mcp_server/server.py#L246-L263) informed the inline project filter example. [Engram](https://github.com/Gentleman-Programming/engram/blob/2b5772c73db00d5c6292fdbf69a76c48af7a9214/internal/mcp/mcp.go#L345-L354) separates remembering durable conclusions from finding prior work. Cognex also distinguishes both from closing a session. See [the measured results](../REPORT.md#tool-selection).
