from typing import Any

from mcp import types


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "cognex_start_session",
        "description": "Start work with a unique session ID and project. Returns the previous session summary and project context.",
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
        "description": "Save progress, test results and next steps for the next agent. Call after starting a session.",
        "inputSchema": {
            "type": "object",
            "properties": {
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
        "description": "Save a durable fact, preference or lesson. To correct a memory, supply its ID as supersedes and use the same project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "supersedes": {"type": "string", "minLength": 1},
                "content": {"type": "string", "description": "Memory content"},
                "memory_type": {
                    "type": "string",
                    "description": "Type: fact, preference, decision, pattern, context, lesson",
                    "enum": ["fact", "preference", "decision", "pattern", "context", "lesson"],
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
                    "description": "Tags",
                },
                "context": {"type": "string", "description": "Additional context"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "recall",
        "description": "Search a project using filters.project. Expand a hit using its kind, source_id and detail=full. Check status before acting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "source_id": {"type": "string", "description": "Expand a hit by id with its source kind and optional project filter."},
                "kind": {"type": "string", "enum": ["all", "memory", "unit", "decision"], "default": "all"},
                "detail": {"type": "string", "enum": ["ids", "snippets", "full"], "default": "snippets"},
                "filters": {"type": "object", "properties": {"project": {"type": "string"}, "type": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}}},
                "limit": {"type": "integer", "default": 8},
            },
            "required": [],
        },
    },
    {
        "name": "note_reasoning",
        "description": "Record a decision, rejected option and reason, assumption, constraint or open question for a project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["decision", "assumption", "rejection", "constraint", "question"],
                },
                "content": {"type": "string"},
                "refs": {"type": "array", "items": {"type": "string"}},
                "project": {"type": "string"},
            },
            "required": ["kind", "content"],
        },
    },
    {
        "name": "question_resolve",
        "description": "Resolve a previously recorded question using its ID and the saved answer reference.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question_id": {"type": "string"},
                "answer_ref": {"type": "string"},
            },
            "required": ["question_id", "answer_ref"],
        },
    },
    {
        "name": "handoff_create",
        "description": "Create a signed handoff with goals, pending work, decisions and open questions. Pass serialized to handoff_resume.",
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
        "description": "Verify a signed manifest using the local key and resume a project on the same Cognex installation.",
        "inputSchema": {
            "type": "object",
            "properties": {"manifest_json": {"type": "string"}},
            "required": ["manifest_json"],
        },
    },
]


def list_all_tools() -> list[types.Tool]:
    from cognex_mcp.tools.dispatcher import TOOL_HANDLERS

    return [types.Tool(**tool) for tool in TOOL_DEFINITIONS if tool["name"] in TOOL_HANDLERS]
