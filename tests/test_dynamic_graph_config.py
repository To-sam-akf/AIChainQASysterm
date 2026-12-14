import pytest

from aika.qa_config import QAConfig, QAConfigurationError


def config(**changes):
    env=dict(QA_DYNAMIC_GRAPH_ENABLED='true',QA_DYNAMIC_GRAPH_URI='bolt://isolated',
        QA_DYNAMIC_GRAPH_USER='reader',QA_DYNAMIC_GRAPH_PASSWORD='secret',QA_DYNAMIC_GRAPH_DATABASE='test',
        QA_DYNAMIC_GRAPH_NAMESPACE='test',QA_DYNAMIC_GRAPH_DATA_VERSION='v1')
    env.update(changes)
    return QAConfig.from_env(environment=env)


def test_dynamic_query_configuration_frozen_without_credentials():
    first=config().public_values()
    assert first['dynamic_graph_enabled']
    assert len(first['dynamic_graph_identity'])==64
    assert 'secret' not in str(first) and 'bolt://' not in str(first)
    assert first['dynamic_graph_identity'] != config(QA_DYNAMIC_GRAPH_NAMESPACE='other').public_values()['dynamic_graph_identity']
    assert first['dynamic_graph_identity'] != config(QA_DYNAMIC_GRAPH_DATA_VERSION='v2').public_values()['dynamic_graph_identity']


def test_dynamic_query_requires_explicit_read_service_and_source_store():
    with pytest.raises(QAConfigurationError): config(QA_DYNAMIC_GRAPH_PASSWORD='')
    with pytest.raises(QAConfigurationError): config(QA_DISABLE_POSTGRES='true')
    with pytest.raises(QAConfigurationError): config(QA_DYNAMIC_GRAPH_DATA_VERSION='')
    assert 'dynamic_graph_enabled' not in config(QA_DYNAMIC_GRAPH_ENABLED='false').public_values()


def test_optional_dynamic_failure_preserves_static_and_rag_readiness():
    from types import SimpleNamespace
    from unittest.mock import Mock
    from aika.qa_services import prepare_services,csv_identity,capability_status
    configuration=config()
    reader=Mock();reader.check_connection.side_effect=RuntimeError('offline')
    engine=SimpleNamespace(config=configuration,csv_graph=object(),status=SimpleNamespace(graph_error=''),
        data_version=csv_identity(configuration.graph_data_dir),_services_ready=True,_service_lock=__import__('threading').RLock(),
        retrieval_store=Mock(),dynamic_graph_query=reader)
    prepare_services(engine)
    status=capability_status(engine)
    assert status['ready']
    assert status['capabilities']['dynamic_graph']['state']=='unavailable'
    engine.retrieval_store.ensure_ready.assert_called_once()
