from unittest.mock import MagicMock

import pytest

from aika.dynamic_graph_merges import EntityMerges
from aika.dynamic_graph_store import GraphTaskConflict


def setup(source_type='Company',target_type='Company',source_external='',target_external=''):
    pool=MagicMock();c=pool.connection.return_value.__enter__.return_value
    def row(identifier,kind,external):
        return dict(entity_id=identifier,entity_type=kind,canonical_name=identifier,aliases=[],
                    external_id=external,catalog_revision=0,resolution_status='resolved')
    entities=MagicMock();entities.fetchall.return_value=[row('a',source_type,source_external),row('b',target_type,target_external)]
    links=MagicMock();links.fetchone.return_value=None
    audit=MagicMock();audit.fetchone.return_value={'merge_id':1}
    idle=MagicMock();idle.fetchone.return_value=None
    c.execute.side_effect=[MagicMock(),entities,links,idle,MagicMock(),MagicMock(),audit,MagicMock()]
    return EntityMerges(pool),c


@pytest.mark.parametrize('types,externals',[(('Company','Product'),('','')), (('Company','Company'),('CN:1','CN:2'))])
def test_merge_rejects_different_types_and_conflicting_external_ids(types,externals):
    merges,c=setup(*types,*externals)
    with pytest.raises(GraphTaskConflict):
        merges.merge('a','b',source_revision=0,target_revision=0,actor='human',reason='reviewed')
    assert not any('UPDATE ' in call.args[0] for call in c.execute.call_args_list)


def test_merge_preserves_assertion_and_evidence_history_and_requires_rebuild():
    merges,c=setup()
    result=merges.merge('a','b',source_revision=0,target_revision=0,actor='human',reason='same legal entity')
    assert result['status']=='rebuild_required'
    sql='\n'.join(call.args[0] for call in c.execute.call_args_list)
    assert 'INSERT INTO knowledge_graph_entity_merges' in sql
    assert 'UPDATE knowledge_graph_assertions' not in sql
    assert 'UPDATE knowledge_graph_evidence' not in sql
    assert "status='stale'" in sql


def test_merge_cannot_implicitly_create_chains():
    merges,c=setup()
    linked=MagicMock();linked.fetchone.return_value={'exists':1}
    entities=MagicMock();entities.fetchall.return_value=[dict(entity_id=identifier,entity_type='Company',canonical_name=identifier,
        aliases=[],external_id='',catalog_revision=0,resolution_status='resolved') for identifier in ('a','b')]
    c.execute.side_effect=[MagicMock(),entities,linked]
    with pytest.raises(GraphTaskConflict,match='active merge'):
        merges.merge('a','b',source_revision=0,target_revision=0,actor='human',reason='reviewed')


def test_merge_rollback_rejects_later_target_correction():
    pool=MagicMock();c=pool.connection.return_value.__enter__.return_value
    journal=MagicMock();journal.fetchone.return_value=dict(reverted_at=None,source_id='a',target_id='b',
        target_revision=1,source_before={'catalog_revision':0})
    entities=MagicMock();entities.fetchall.return_value=[dict(entity_id='a',catalog_revision=1,resolution_status='merged'),
        dict(entity_id='b',catalog_revision=2,resolution_status='resolved')]
    c.execute.side_effect=[MagicMock(),journal,entities]
    with pytest.raises(GraphTaskConflict,match='later catalog correction'):
        EntityMerges(pool).revert(1,actor='human',reason='undo')
    assert not any('UPDATE ' in call.args[0] for call in c.execute.call_args_list)
