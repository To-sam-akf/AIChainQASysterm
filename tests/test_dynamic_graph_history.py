from types import SimpleNamespace
from unittest.mock import MagicMock

from aika import api_deps
from aika.api_projection import redact_deleted_sources


def test_revoked_graph_reference_hides_saved_answer_and_event_deltas(monkeypatch):
    store=MagicMock()
    c=store.pool.connection.return_value.__enter__.return_value
    doc='1'*32
    c.execute.return_value.fetchall.return_value=[dict(document_id=doc,deleted_at=None,active_version=2)]
    monkeypatch.setattr(api_deps,'source_reader',lambda: SimpleNamespace(store=store))
    monkeypatch.setattr('aika.research_runtime.live_source_status',lambda *_args,**_kwargs:'stale')
    card=dict(document_id=doc,chunk_id=f'knowledge:{doc}:1:0',version='1',evidence='秘密原文',
              graph_source_dependency=dict(source_id='dg_'+('a'*64),version='b'*64,content_hash='c'*64))
    raw={'turns':[{'answer':'秘密结论','result':{'evidence_cards':[card]},'events':[{'type':'answer_delta','content':'秘密结论'}]}]}
    result=redact_deleted_sources(raw)
    assert '秘密' not in str(result)
    assert result['turns'][0]['source_unavailable']
    assert '秘密' in str(raw)


def test_old_active_graph_does_not_show_text_version_stale_warning(monkeypatch):
    store=MagicMock()
    doc='1'*32
    store.pool.connection.return_value.__enter__.return_value.execute.return_value.fetchall.return_value=[dict(document_id=doc,deleted_at=None,active_version=2)]
    monkeypatch.setattr(api_deps,'source_reader',lambda: SimpleNamespace(store=store))
    monkeypatch.setattr('aika.research_runtime.live_source_status',lambda *_args,**_kwargs:'valid')
    card=dict(document_id=doc,chunk_id=f'knowledge:{doc}:1:0',version='1',evidence='有效原文',
              graph_source_dependency=dict(source_id='dg_'+('a'*64),version='b'*64,content_hash='c'*64))
    result=redact_deleted_sources({'turns':[{'answer':'仍有效','result':{'evidence_cards':[card]}}]})
    assert result['turns'][0]['answer']=='仍有效'
    assert not result['turns'][0].get('source_stale')
