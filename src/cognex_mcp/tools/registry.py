from typing import Any

from mcp import types


WRITE_POLICY = {
    "session_handle": {"type": "string", "minLength": 1, "description": "Use the project of this open session."},
    "source": {"type": "string", "enum": ["agent", "user", "code", "tool", "tool_output", "web", "email"],
               "description": "Declare the actual origin. Web, email and tool content waits for local approval. Never retry under a different source."},
    "high_impact": {"type": "boolean", "description": "Require local confirmation before use."},
    "derivable": {"type": "boolean", "description": "True for facts reproducible from code or output."},
}


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "cognex_start_session",
        "description": "Start a new coding session in a project. Load the last session summary and prior progress. Keep session_handle if returned.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Unique session identifier",
                },
                "project": {
                    "type": "string",
                    "description": "Project name",
                    "default": "",
                },
            },
            "required": ["session_id"],
        },
    },
    {
        "name": "cognex_end_session",
        "description": "End the current session and save progress. Summarize completed work, test results, blockers and next steps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_handle": {"type": "string", "minLength": 1, "description": "Use the handle returned by stateless start."},
                "summary": {"type": "string", "description": "Session summary"},
                "key_decisions": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Key decisions made",
                },
                "tools_used": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Tools used",
                },
                "errors": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Errors encountered",
                },
                "input_tokens": {
                    "type": "integer",
                    "description": "Input token count",
                    "default": 0,
                },
                "output_tokens": {
                    "type": "integer",
                    "description": "Output token count",
                    "default": 0,
                },
            },
            "required": [],
        },
    },
    {
        "name": "memory_add",
        "description": "Save a durable fact, preference, workflow or lesson. Replace a memory using supersedes in the same project. Check for quarantine.",
        "inputSchema": {
            "type": "object",
            "properties": {
                **WRITE_POLICY,
                "valid_from": {"type": "string", "description": "Inclusive effective time, ISO 8601."},
                "valid_to": {"type": "string", "description": "Exclusive end, ISO 8601."},
                "supersedes": {"type": "string", "minLength": 1, "description": "Current memory ID in the same project. Supply complete replacement content and metadata."},
                "content": {"type": "string", "description": "Memory content"},
                "memory_type": {
                    "type": "string",
                    "description": "Use procedural for workflows, episodic for events, semantic for stable facts and decision for a correctable choice. Use note_reasoning for the rationale.",
                    "enum": ["fact", "preference", "decision", "pattern", "context", "lesson", "episodic", "semantic", "procedural"],
                    "default": "fact",
                },
                "scope": {
                    "type": "string",
                    "description": "Scope: private, project, global",
                    "enum": ["private", "project", "global"],
                    "default": "private",
                },
                "project": {"type": "string", "description": "Project name"},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional tags. For a direct reply include reply-<parent memory ID>. Use speaker-<name> for the author.",
                },
                "context": {"type": "string", "description": "Additional context"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "recall",
        "description": "Search saved memories, earlier decisions and project constraints. Look up a cited source or what was true on a date. Scope with filters.project or session_handle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "session_handle": {"type": "string", "minLength": 1},
                "resolve_current": {"type": "boolean", "description": "Follow a memory citation to its latest version within one project."},
                "evidence": {"type": "boolean", "default": False, "description": "For a multi-part question use kind=memory, query and project. Rank complementary sources and direct replies. Check term_coverage and verify citations before answering."},
                "valid_at": {"type": "string", "description": "Effective time for memory search, ISO 8601."},
                "known_at": {"type": "string", "description": "Recording cutoff for memory search, ISO 8601. Pair with valid_at to reconstruct past knowledge."},
                "max_tokens": {"type": "integer", "minimum": 64, "description": "Estimated result budget using four UTF-8 bytes per token."},
                "source_id": {"type": "string", "description": "Use the exact ID and kind from a hit. Omit query, tags, type, valid_at and known_at."},
                "kind": {"type": "string", "enum": ["all", "memory", "unit", "decision"], "default": "all"},
                "detail": {"type": "string", "description": "Start with ids or snippets. Request full for one cited source.", "enum": ["ids", "snippets", "full"], "default": "snippets"},
                "filters": {"type": "object", "description": 'Example {"project":"payments"}. Unscoped queries can span projects.', "properties": {"project": {"type": "string"}, "type": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}}},
                "limit": {"type": "integer", "default": 8},
            },
            "required": [],
        },
    },
    {
        "name": "note_reasoning",
        "description": "Record why a project decision was made or an option rejected. Save an assumption, constraint or unresolved question for later review.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["decision", "assumption", "rejection", "constraint", "question"],
                },
                "content": {"type": "string"},
                **WRITE_POLICY,
                "refs": {"type": "array", "items": {"type": "string"}},
                "project": {"type": "string"},
            },
            "required": ["kind", "content"],
        },
    },
    {
        "name": "question_resolve",
        "description": "Resolve an open question by linking its ID to an existing answer reference in the same project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_id": {"type": "string"},
                "answer_ref": {"type": "string", "description": "ID of a saved memory, decision or unit. Save the answer first."},
            },
            "required": ["question_id", "answer_ref"],
        },
    },
    {
        "name": "handoff_create",
        "description": "Create a signed handoff manifest to transfer current goals and in-flight work to another agent. Return the serialized value.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "goal_stack": {"type": "array", "items": {"type": "string"}},
                "in_flight_ops": {"type": "array", "items": {"type": "string"}},
                "notes": {"type": "string"},
                "prior_baseline": {"type": "string"},
            },
            "required": ["project", "goal_stack"],
        },
    },
    {
        "name": "handoff_resume",
        "description": "Verify a signed handoff and restore goals and pending operations from an existing manifest. Continue only when status is ready.",
        "inputSchema": {
            "type": "object",
            "properties": {"manifest_json": {"type": "string", "description": "Exact serialized JSON string from handoff_create. A manifest ID is insufficient."}},
            "required": ["manifest_json"],
        },
    },
]


def list_all_tools() -> list[types.Tool]:
    from cognex_mcp.tools.dispatcher import TOOL_HANDLERS

    return [types.Tool(**tool) for tool in TOOL_DEFINITIONS if tool["name"] in TOOL_HANDLERS]
