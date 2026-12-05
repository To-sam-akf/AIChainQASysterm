"""Management replay safety with a real local Store and write-counting fake service."""
from types import SimpleNamespace
import time

import pytest

from aika.conversation_store import ConversationStore, ConversationConflictError
from aika.conversation_tasks import ConversationTaskRuntime, empty_result, knowledge_card
from aika.research_management import ManagementLedger, initial_ledger


def task(tmp_path, *, ledger=True, question='收录知识库资料“测试内容”'):
    store = ConversationStore(tmp_path)
    cid = store.create()['id']
    turn = {'task_id': 'task', 'question': question, 'status': 'running', 'events': [],
            'request_id': 'request', 'request_signature': 'signature'}
    if ledger:
        turn['management_ledger'] = initial_ledger()
    store.begin_task(cid, turn)
    return store, cid, ManagementLedger(store, cid, 'task')


class Service:
    def __init__(self, document=None):
        self.document = document
        self.reads = []
        self.writes = 0

    def get(self, document_id, **kwargs):
        self.reads.append((document_id, kwargs))
        if self.document is None:
            raise KeyError(document_id)
        return self.document

    def find_by_content_hash(self, content_hash):
        self.reads.append(('hash', content_hash))
        return [self.document] if self.document else []

    def create(self, *args, **kwargs):
        self.writes += 1
        pytest.fail('reconciliation executed create')

    retry = create
    delete = create
    start = create


def receipt(ledger, status='processing', **extra):
    operation = ledger.prepare('重新处理知识库资料 ' + 'a' * 32)
    document = {'document_id': 'a' * 32, 'pending_version': 2, 'active_version': 1,
                'status': status, **extra}
    ledger.receipt(operation['operation_key'], {'answer': '已接收'}, document)
    return operation, document


def test_prepared_key_and_success_output_are_reused(tmp_path):
    store, cid, ledger = task(tmp_path)
    operation = ledger.prepare('列出知识库有哪些资料')
    ledger.receipt(operation['operation_key'], {'answer': '原结果'}, None)
    again = ManagementLedger(ConversationStore(tmp_path), cid, 'task').prepare('列出知识库有哪些资料')
    assert again['operation_key'] == operation['operation_key']
    assert again['operation_id'].endswith('.r0')
    assert again['status'] == 'succeeded' and again['output']['answer'] == '原结果'
    assert len(store.task(cid, 'task')['management_ledger']['operations']) == 1


def test_prepared_cannot_execute_twice_and_restart_is_unknown(tmp_path):
    store, cid, ledger = task(tmp_path)
    ledger.prepare('收录知识库资料“测试内容”')
    with pytest.raises(ConversationConflictError):
        ledger.prepare('收录知识库资料“测试内容”')
    for _ in range(3):
        ConversationStore(tmp_path).recover_tasks()
    saved = store.task(cid, 'task')
    assert saved['status'] == 'blocked'
    assert saved['management_ledger']['operations'][0]['status'] == 'unknown'
    assert saved['management_ledger']['reason_code'] == 'operation_outcome_unknown'
    assert len(saved['management_ledger']['operations']) == 1
    assert '核对' in saved['management_ledger']['safe_next_action']


@pytest.mark.parametrize('status,active,pending,expected_state,reason', [
    ('ready', 2, None, 'ready', None),
    ('processing', 1, 2, 'processing', None),
    ('received', 1, 2, 'processing', None),
    ('failed', 1, 2, 'blocked', 'source_unavailable'),
    ('ready', 3, None, 'blocked', 'source_unavailable'),
    ('processing', 2, 3, 'blocked', 'source_unavailable'),
])
def test_reconcile_checks_real_expected_version_without_writes(tmp_path, status, active, pending, expected_state, reason):
    store, cid, ledger = task(tmp_path)
    receipt(ledger)
    service = Service({'document_id': 'a' * 32, 'status': status, 'active_version': active, 'pending_version': pending})
    for _ in range(3):
        result = ledger.reconcile(service)
        assert result['state'] == expected_state and result['reason_code'] == reason
    assert service.writes == 0
    assert service.reads[0][1] == {'include_deleted': True, 'version': 2}
    assert len(store.task(cid, 'task')['management_ledger']['operations']) == 1
    if status == 'failed':
        assert '原 ID' in result['safe_next_action'] and 'a' * 32 in result['safe_next_action']


def test_unknown_hash_even_one_match_is_not_proof(tmp_path):
    store, cid, ledger = task(tmp_path)
    ledger.prepare('收录知识库资料“测试内容”')
    ledger.interrupt()
    service = Service({'document_id': 'b' * 32, 'version': 1})
    result = ledger.reconcile(service)
    assert result['reason_code'] == 'operation_outcome_unknown'
    assert result['candidate_documents'] == [{'document_id': 'b' * 32, 'version': 1}]
    assert store.task(cid, 'task')['status'] == 'blocked'
    assert service.reads[0][0] == 'hash' and service.writes == 0


def test_known_id_without_version_still_queries_but_blocks(tmp_path):
    _, _, ledger = task(tmp_path)
    ledger.prepare('重新处理知识库资料 ' + 'a' * 32)
    ledger.interrupt()
    service = Service({'document_id': 'a' * 32, 'active_version': 3, 'status': 'ready'})
    assert ledger.reconcile(service)['reason_code'] == 'operation_outcome_unknown'
    assert service.reads[0][0] == 'a' * 32 and service.writes == 0


@pytest.mark.parametrize('deleted', [False, True])
def test_deleted_sources_are_not_recreated(tmp_path, deleted):
    _, _, ledger = task(tmp_path)
    receipt(ledger)
    service = Service({'deleted_at': 'today'} if deleted else None)
    assert ledger.reconcile(service)['reason_code'] == 'source_deleted'
    assert service.writes == 0


def test_network_error_is_sanitized_and_preserves_receipt(tmp_path):
    store, cid, ledger = task(tmp_path)
    receipt(ledger)
    def get(*args, **kwargs):
        raise RuntimeError('api_key=server-secret full response')
    result = ledger.reconcile(SimpleNamespace(get=get))
    assert result['reason_code'] == 'transient_error'
    assert 'server-secret' not in str(store.task(cid, 'task'))
    assert store.task(cid, 'task')['management_ledger']['operations'][0]['status'] == 'succeeded'


def test_old_tasks_have_no_invented_recovery_credentials(tmp_path):
    store, cid, ledger = task(tmp_path, ledger=False)
    assert ledger.reconcile(Service())['reason_code'] == 'checkpoint_invalid'
    with pytest.raises(ConversationConflictError):
        ledger.prepare('列出知识库资料')
    store.recover_tasks()
    assert store.task(cid, 'task')['status'] == 'failed'
    assert '无恢复凭据' in store.task(cid, 'task')['error']


def test_public_document_error_does_not_contain_server_response():
    assert 'secret' not in str(knowledge_card({'document_id': 'a', 'error': 'secret server response', 'raw_text': 'secret'}))


def test_real_runtime_reserves_before_handler_and_does_not_repeat_unknown_write(tmp_path):
    store = ConversationStore(tmp_path)
    cid = store.create()['id']
    runtime = ConversationTaskRuntime()
    calls = []
    def handler(question):
        calls.append(question)
        saved = store.get(cid)['turns'][0]
        assert saved['management_ledger']['operations'][0]['status'] == 'prepared'
        raise RuntimeError('api_key=secret response after accepted write')
    turn = runtime.submit(store, cid, {'question': '收录知识库资料“内容”', 'thinking_enabled': False,
                          'reasoning_effort': ''}, SimpleNamespace(), handler, lambda c: c)
    deadline = time.monotonic() + 5
    while store.task(cid, turn['task_id'])['status'] in {'pending', 'running'} and time.monotonic() < deadline:
        time.sleep(.01)
    saved = store.task(cid, turn['task_id'])
    assert saved['status'] == 'blocked' and len(calls) == 1
    assert saved['management_ledger']['operations'][0]['status'] == 'unknown'
    for _ in range(3):
        store.recover_tasks()
    assert len(calls) == 1 and 'secret' not in str(store.task(cid, turn['task_id']))


def test_succeeded_delete_reconciliation_returns_saved_result_without_service_write_or_read(tmp_path):
    _, _, ledger = task(tmp_path)
    operation = ledger.prepare('确认删除知识库资料 ' + 'a' * 32)
    ledger.receipt(operation['operation_key'], {'answer': '已删除'}, None)
    service = Service()
    outcome = ledger.reconcile(service)
    assert outcome['state'] == 'saved' and outcome['output']['answer'] == '已删除'
    assert not service.reads and not service.writes


def test_capture_retry_target_persists_original_version_before_handler(tmp_path):
    store, cid, ledger = task(tmp_path)
    operation = ledger.prepare('重新处理知识库资料 ' + 'a' * 32)
    ledger.capture_target(operation['operation_key'], Service({'pending_version': 2, 'active_version': 1}))
    saved = store.task(cid, 'task')['management_ledger']['operations'][0]
    assert saved['expected_version'] == 2 and saved['status'] == 'prepared'


def test_missing_version_of_live_document_is_unavailable_not_deleted(tmp_path):
    _, _, ledger = task(tmp_path)
    receipt(ledger)
    def get(doc_id, **kwargs):
        if 'version' in kwargs:
            raise KeyError('version missing')
        return {'document_id': doc_id, 'active_version': 3, 'status': 'ready'}
    assert ledger.reconcile(SimpleNamespace(get=get))['reason_code'] == 'source_unavailable'


def test_reconciliation_network_retry_is_bounded_and_counted(tmp_path):
    store, cid, ledger = task(tmp_path)
    receipt(ledger)
    calls = []
    def get(*args, **kwargs):
        calls.append(args)
        raise RuntimeError('secret')
    for _ in range(4):
        outcome = ledger.reconcile(SimpleNamespace(get=get))
    assert len(calls) == 2 and outcome['retry_count'] == 1
    assert '已用完一次重试' in outcome['safe_next_action']
    assert 'secret' not in str(store.task(cid, 'task'))


def test_completed_management_operation_returns_saved_receipt(tmp_path):
    store, cid, ledger = task(tmp_path)
    operation = ledger.prepare('列出知识库有哪些资料')
    ledger.receipt(operation['operation_key'], {'answer': '已保存结果'}, None)
    store.update_task(cid, 'task', status='completed', answer='已保存结果')
    assert ledger.prepare('列出知识库有哪些资料')['output']['answer'] == '已保存结果'
    assert ledger.receipt(operation['operation_key'], {'answer': '不得替换'}, None)['output']['answer'] == '已保存结果'
    with pytest.raises(ConversationConflictError):
        ledger.prepare('收录知识库资料“新的内容”')
