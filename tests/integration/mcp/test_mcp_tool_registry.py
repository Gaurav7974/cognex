import pytest
import sys
from pathlib import Path
src_path = Path(__file__).resolve().parents[3] / 'src'
sys.path.insert(0, str(src_path))
from cognex_mcp.tools.registry import TOOL_DEFINITIONS

def test_all_tools_have_required_fields():
    for tool in TOOL_DEFINITIONS:
        assert 'name' in tool, f'Tool missing name: {tool}'
        assert 'description' in tool, f"Tool {tool.get('name', '?')} missing description"
        assert 'inputSchema' in tool, f"Tool {tool.get('name', '?')} missing inputSchema"

def test_no_duplicate_tool_names():
    names = [t['name'] for t in TOOL_DEFINITIONS]
    assert len(names) == len(set(names)), f'Duplicate tool names found: {[n for n in names if names.count(n) > 1]}'

def test_tool_registry_not_empty():
    assert len(TOOL_DEFINITIONS) > 0, 'Tool registry is empty'

def test_discovery_matches_dispatch():
    from cognex_mcp.tools.dispatcher import TOOL_HANDLERS
    from cognex_mcp.tools.registry import list_all_tools

    expected = {
        'memory_add', 'recall', 'cognex_start_session', 'cognex_end_session',
        'note_reasoning', 'question_resolve', 'handoff_create', 'handoff_resume',
    }
    assert set(TOOL_HANDLERS) == expected
    assert {tool.name for tool in list_all_tools()} == expected
    assert {tool['name'] for tool in TOOL_DEFINITIONS} == expected


@pytest.mark.parametrize('name', [
    'trust_check', 'trust_record', 'trust_query', 'trust_manage', 'memory_decay',
    'memory_search', 'memory_get_context', 'pattern_analyze', 'pattern_stats',
    'unit_commit', 'provenance_trace', 'audit_get_recent', 'ledger_record',
    'swarm_compile_intent', 'sync_push', 'arc_start', 'teleport_create_bundle',
    'chp_create_channel', 'cognex_report', 'memory_consolidate',
])
async def test_removed_tools_cannot_be_invoked(name):
    from cognex_mcp.tools.dispatcher import handle_tool_call

    with pytest.raises(ValueError, match='Unknown tool'):
        await handle_tool_call(name, {})
