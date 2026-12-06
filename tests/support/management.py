"""Shared management fixtures and helpers; no collected tests."""
import pytest
from aika.conversation_store import ConversationStore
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
