import threading
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aika import api_deps
from aika.api_routes.knowledge import router
from aika.dynamic_graph_service import DynamicGraphService, GraphServiceUnavailable, public_task


def test_bounded_queue_and_shutdown_refuse_new_work():
    entered, finish = threading.Event(), threading.Event()
    store, executor = Mock(), Mock()
    store.enqueue.side_effect = lambda identity: {'task_id':identity.task_id,'status':'queued'}
    executor.run.side_effect = lambda *_: entered.set() or finish.wait(3)
    service = DynamicGraphService(store, executor, extractor_version='v1', capacity=1)
    try:
        service.request('a',1)
        assert entered.wait(2)
        with pytest.raises(GraphServiceUnavailable): service.request('b',1)
    finally:
        finish.set()
        service.shutdown()
    with pytest.raises(GraphServiceUnavailable): service.request('a',1)


def test_public_projection_never_leaks_snapshot_or_internal_fields():
    assert public_task({'status':'failed','snapshot':'secret','error':'secret','payload':'secret'}) == {'status':'failed'}


def test_graph_api_disabled_and_explicit_request():
    app = FastAPI()
    app.include_router(router, prefix='/api')
    knowledge = Mock(graph_service=None)
    app.dependency_overrides[api_deps.knowledge_base] = lambda: knowledge
    client = TestClient(app)
    assert client.get('/api/knowledge/documents/doc/graph?version=1').status_code == 503
    graph = Mock()
    knowledge.graph_service = graph
    graph.request.return_value = {'status':'queued'}
    response = client.post('/api/knowledge/documents/doc/graph', json={'version':1})
    assert response.status_code == 202
    graph.request.assert_called_once_with('doc',1)
    assert client.post('/api/knowledge/documents/doc/graph', json={'version':0}).status_code == 422


def test_review_api_checks_source_and_preserves_expected_status():
    app = FastAPI()
    app.include_router(router, prefix='/api')
    knowledge = Mock()
    app.dependency_overrides[api_deps.knowledge_base] = lambda: knowledge
    client = TestClient(app)
    values = dict(version=1, evidence_id='e', assertion_id='a', expected_status='pending_review',
                  status='accepted', actor='local-user', reason='checked original text')
    knowledge.graph_service.review.return_value = {'review_status':'accepted','graph_status':'stale'}
    response = client.post('/api/knowledge/documents/doc/graph/review', json=values)
    assert response.status_code == 200
    knowledge.get.assert_called_once_with('doc', version=1)
    knowledge.graph_service.review.assert_called_once_with('doc', 1,
        **{key:value for key,value in values.items() if key != 'version'})
    knowledge.get.side_effect = KeyError('doc')
    knowledge.graph_service.review.reset_mock()
    assert client.post('/api/knowledge/documents/doc/graph/review', json=values).status_code == 404
    knowledge.graph_service.review.assert_not_called()


def test_startup_recovery_marks_only_without_submitting_jobs():
    store, executor = Mock(), Mock()
    service = DynamicGraphService(store, executor, extractor_version='v1')
    try:
        service.recover()
        store.mark_interrupted.assert_called_once_with()
        executor.run.assert_not_called()
    finally:
        service.shutdown()


def test_upload_graph_choice_forwarded_explicitly():
    app = FastAPI()
    app.include_router(router, prefix='/api')
    knowledge = Mock()
    knowledge.create.return_value={'document_id':'doc'}
    app.dependency_overrides[api_deps.knowledge_base] = lambda: knowledge
    response=TestClient(app).post('/api/knowledge/documents',json={'kind':'text','content':'原文','graph_requested':True})
    assert response.status_code==201
    assert knowledge.create.call_args.kwargs=={'graph_requested':True}


def test_unconfigured_graph_upload_is_rejected_before_document_write():
    from aika.knowledge_base import KnowledgeBase
    store=Mock()
    knowledge=KnowledgeBase(store)
    with pytest.raises(ValueError,match='图谱服务未配置'):
        knowledge.create('text','原文',graph_requested=True)
    store.pool.connection.assert_not_called()


def test_lost_enqueue_after_text_commit_is_visible_and_never_auto_runs():
    store, executor=Mock(),Mock()
    store.get_task.side_effect=KeyError('missing')
    store.request_intent.return_value=True
    service=DynamicGraphService(store,executor,extractor_version='v1')
    try:
        status=service.status('doc',1)
        assert status['status']=='failed'
        assert status['retryable'] and status['failure_stage']=='queued'
        executor.run.assert_not_called()
        store.enqueue.assert_not_called()
    finally: service.shutdown()
