from unittest.mock import Mock

import pytest

from aika.dynamic_graph_factory import build_graph_service
from aika.dynamic_graph_service import GraphServiceUnavailable


def test_disabled_graph_does_not_initialize_clients(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'false')
    source = Mock()
    assert build_graph_service(source) is None
    assert not source.mock_calls


def test_enabled_graph_requires_separate_credentials_and_explicit_limits(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'true')
    monkeypatch.delenv('KNOWLEDGE_GRAPH_NEO4J_URI', raising=False)
    with pytest.raises(GraphServiceUnavailable):
        build_graph_service(Mock())


@pytest.mark.parametrize('value,expected', [('true', True), ('false', False), ('', True)])
def test_auto_accept_env_is_passed_to_executor(monkeypatch, value, expected):
    import aika.dynamic_graph_factory as factory
    for name, setting in {
        'KNOWLEDGE_GRAPH_ENABLED': 'true',
        'KNOWLEDGE_GRAPH_NEO4J_URI': 'bolt://localhost:7687',
        'KNOWLEDGE_GRAPH_NEO4J_USER': 'user',
        'KNOWLEDGE_GRAPH_NEO4J_PASSWORD': 'password',
        'KNOWLEDGE_GRAPH_NEO4J_DATABASE': 'neo4j',
        'KNOWLEDGE_GRAPH_NAMESPACE': 'test',
        'KNOWLEDGE_GRAPH_MAX_CALLS': '1',
        'KNOWLEDGE_GRAPH_MAX_INPUT_CHARACTERS': '1000',
        'KNOWLEDGE_GRAPH_MAX_OUTPUT_TOKENS': '100',
        'KNOWLEDGE_GRAPH_CONTEXT_WINDOW': '4096',
    }.items():
        monkeypatch.setenv(name, setting)
    if value:
        monkeypatch.setenv('KNOWLEDGE_GRAPH_AUTO_ACCEPT', value)
    else:
        monkeypatch.delenv('KNOWLEDGE_GRAPH_AUTO_ACCEPT', raising=False)
    monkeypatch.setenv('KNOWLEDGE_GRAPH_LLM_API_KEY', 'graph-key')
    monkeypatch.setenv('KNOWLEDGE_GRAPH_LLM_BASE_URL', 'https://graph.example/v1')
    monkeypatch.setenv('KNOWLEDGE_GRAPH_LLM_MODEL', 'graph-small-model')
    client = Mock(base_url='https://graph.example/v1', model='graph-small-model')
    client_cls = Mock(return_value=client)
    monkeypatch.setattr('aika.llm_client.OpenAICompatibleClient', client_cls)
    monkeypatch.setattr('neo4j.GraphDatabase.driver', lambda *args, **kwargs: Mock())
    monkeypatch.setattr(factory, 'Neo4jDynamicWriter', lambda *args, **kwargs: Mock())
    executor = Mock()
    monkeypatch.setattr(factory, 'DynamicGraphExecutor', executor)
    monkeypatch.setattr(factory, 'DynamicGraphService', Mock(return_value=Mock()))
    build_graph_service(Mock(pool=Mock()))
    assert executor.call_args.kwargs['auto_accept'] is expected
    assert client_cls.call_args.kwargs['api_key'] == 'graph-key'
    assert client_cls.call_args.kwargs['base_url'] == 'https://graph.example/v1'
    assert client_cls.call_args.kwargs['model'] == 'graph-small-model'
    assert executor.call_args.kwargs['auto_accept_predicates'] is None


def test_auto_accept_predicate_whitelist_is_validated_and_passed(monkeypatch):
    import aika.dynamic_graph_factory as factory
    for name, setting in {
        'KNOWLEDGE_GRAPH_ENABLED': 'true',
        'KNOWLEDGE_GRAPH_NEO4J_URI': 'bolt://localhost:7687',
        'KNOWLEDGE_GRAPH_NEO4J_USER': 'user',
        'KNOWLEDGE_GRAPH_NEO4J_PASSWORD': 'password',
        'KNOWLEDGE_GRAPH_NEO4J_DATABASE': 'neo4j',
        'KNOWLEDGE_GRAPH_NAMESPACE': 'test',
        'KNOWLEDGE_GRAPH_MAX_CALLS': '1',
        'KNOWLEDGE_GRAPH_MAX_INPUT_CHARACTERS': '1000',
        'KNOWLEDGE_GRAPH_MAX_OUTPUT_TOKENS': '100',
        'KNOWLEDGE_GRAPH_CONTEXT_WINDOW': '4096',
        'KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES': 'HAS_PRODUCT, SUPPLIES,HAS_PRODUCT',
    }.items():
        monkeypatch.setenv(name, setting)
    client = Mock(base_url='https://graph.example/v1', model='m')
    monkeypatch.setattr('aika.llm_client.OpenAICompatibleClient', lambda **kwargs: client)
    monkeypatch.setattr('neo4j.GraphDatabase.driver', lambda *args, **kwargs: Mock())
    monkeypatch.setattr(factory, 'Neo4jDynamicWriter', lambda *args, **kwargs: Mock())
    executor = Mock()
    monkeypatch.setattr(factory, 'DynamicGraphExecutor', executor)
    monkeypatch.setattr(factory, 'DynamicGraphService', Mock(return_value=Mock()))
    build_graph_service(Mock(pool=Mock()))
    assert executor.call_args.kwargs['auto_accept_predicates'] == ('HAS_PRODUCT', 'SUPPLIES')
    monkeypatch.setenv('KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES', 'NOT_A_RELATION')
    with pytest.raises(GraphServiceUnavailable):
        build_graph_service(Mock(pool=Mock()))
