import pytest
import sys
from pathlib import Path
src_path = Path(__file__).resolve().parents[3] / 'src'
sys.path.insert(0, str(src_path))
from cognex_mcp.context import CognexContext
from cognex_mcp.tools.audit_tools import audit_get_recent
from cognex_mcp.tools.audit_tools import audit_verify
from cognex_mcp.tools.memory_tools import memory_decay
from cognex_mcp.tools.dispatcher import handle_tool_call

@pytest.fixture(autouse=True)
def fresh_context(tmp_path):
    CognexContext.reset_instance()
    db = str(tmp_path / 'cognex.db')
    CognexContext.get_instance(db_path=db, project='test-project')
    yield
    CognexContext.reset_instance()

@pytest.mark.asyncio
async def test_memory_add_basic():
    result = await handle_tool_call('memory_add', {'content': 'prefer dark mode always', 'memory_type': 'preference', 'project': 'test-project', 'tags': ['ui']})
    assert 'id' in result
    assert result['content'] == 'prefer dark mode always'

@pytest.mark.asyncio
async def test_memory_add_with_type_and_tags():
    result = await handle_tool_call('memory_add', {'content': 'Test memory: Python is great', 'memory_type': 'fact', 'project': 'test-project', 'tags': ['python', 'test']})
    assert 'id' in result
    assert 'python' in result['content'].lower()
    assert result['type'] == 'fact'

@pytest.mark.asyncio
async def test_memory_search_finds_added():
    await handle_tool_call('memory_add', {'content': 'prefer pytest over unittest', 'project': 'test-project'})
    result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'filters': {'project': 'test-project'}, 'query': 'pytest'})
    assert result['count'] >= 1
    assert any(('pytest' in m['content'].lower() for m in result['memories']))

@pytest.mark.asyncio
async def test_memory_search_empty_db():
    result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full'})
    assert result['count'] == 0
    assert result['memories'] == []

@pytest.mark.asyncio
async def test_memory_get_context_returns_keys():
    await handle_tool_call('memory_add', {'content': 'use black for formatting'})
    result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'query': 'formatting'})
    assert 'memories' in result
    assert 'count' in result
    assert result['count'] >= 1
    assert isinstance(result['memories'], list)
    assert len(result['memories']) == result['count']

@pytest.mark.asyncio
async def test_memory_decay_runs_without_error():
    await handle_tool_call('memory_add', {'content': 'test memory'})
    result = await memory_decay(factor=0.95)
    assert 'memories_removed' in result
    assert isinstance(result['memories_removed'], int)

@pytest.mark.asyncio
async def test_memory_search_with_project_filter():
    await handle_tool_call('memory_add', {'content': 'api project memory', 'project': 'api'})
    await handle_tool_call('memory_add', {'content': 'web project memory', 'project': 'web'})
    result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'filters': {'project': 'api'}})
    assert result['count'] >= 1
    assert all((m['project'] == 'api' for m in result['memories']))

@pytest.mark.asyncio
async def test_memory_add_and_search():
    added = await handle_tool_call('memory_add', {'content': 'searchable memory test content', 'project': 'test-project'})
    memory_id = added['id']
    assert memory_id is not None
    result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'filters': {'project': 'test-project'}, 'query': 'searchable memory'})
    assert result['count'] >= 1
    assert any((m['id'] == memory_id for m in result['memories']))

@pytest.mark.asyncio
async def test_memory_add_multiple_tags():
    result = await handle_tool_call('memory_add', {'content': 'tagged memory for filtering', 'project': 'test-project', 'tags': ['tag1', 'tag2', 'tag3']})
    assert 'id' in result
    memory_id = result['id']
    search_result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'filters': {'project': 'test-project'}, 'query': 'tagged memory'})
    found = [m for m in search_result['memories'] if m['id'] == memory_id]
    assert len(found) == 1
    assert set(found[0]['tags']) == {'tag1', 'tag2', 'tag3'}

@pytest.mark.asyncio
async def test_audit_get_recent_after_memory_add():
    await handle_tool_call('memory_add', {'content': 'audited memory', 'project': 'audit-test'})
    result = await audit_get_recent(project='audit-test', limit=10)
    assert 'entries' in result
    assert 'entries_count' in result
    assert result['entries_count'] >= 0

@pytest.mark.asyncio
async def test_audit_verify_valid_entry():
    await handle_tool_call('cognex_start_session', {'session_id': 'test-session-verify', 'project': 'audit-test'})
    entries = await audit_get_recent(project='audit-test', limit=1)
    assert entries['entries_count'] >= 1
    log_id = entries['entries'][0]['log_id']
    verify = await audit_verify(log_id=log_id)
    assert verify['valid'] is True
    assert verify['log_id'] == log_id

@pytest.mark.asyncio
async def test_memory_deduplication():
    content = 'deduplication test content'
    result1 = await handle_tool_call('memory_add', {'content': content, 'project': 'dedup-test'})
    id1 = result1['id']
    result2 = await handle_tool_call('memory_add', {'content': content, 'project': 'dedup-test'})
    id2 = result2['id']
    search_result = await handle_tool_call('recall', {'kind': 'memory', 'detail': 'full', 'filters': {'project': 'dedup-test'}, 'query': content})
    assert search_result['count'] == 1
    assert len(search_result['memories']) == 1
    assert search_result['memories'][0]['content'] == content