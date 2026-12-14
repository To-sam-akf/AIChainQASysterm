from unittest.mock import MagicMock

import pytest

from aika.dynamic_graph_catalog import GraphCatalog,validated_identity
from aika.dynamic_graph_store import GraphTaskConflict


def test_alias_normalization_preserves_human_names_and_rejects_unbounded_input():
    assert validated_identity(['Ａ公司','A公司',' A公司 '],' CN:1 ')==dict(aliases=['Ａ公司'],external_id='CN:1')
    with pytest.raises(ValueError): validated_identity([''] ,'')
    with pytest.raises(ValueError): validated_identity(['x']*101,'')


def test_stale_catalog_revision_cannot_overwrite_later_human_correction():
    pool=MagicMock();c=pool.connection.return_value.__enter__.return_value
    row=MagicMock();row.fetchone.return_value=dict(catalog_revision=2,resolution_status='resolved')
    c.execute.side_effect=[MagicMock(),row]
    with pytest.raises(GraphTaskConflict):
        GraphCatalog(pool).correct('entity',aliases=['alias'],external_id='',expected_revision=1,actor='human',reason='checked')
    assert not any('UPDATE ' in call.args[0] for call in c.execute.call_args_list)


def test_rollback_refuses_overwriting_subsequent_catalog_change():
    pool=MagicMock();c=pool.connection.return_value.__enter__.return_value
    c.execute.return_value.fetchone.return_value=dict(entity_id='entity',revision=2,before_value={'aliases':[],'external_id':''})
    with pytest.raises(GraphTaskConflict,match='current catalog correction'):
        GraphCatalog(pool).revert(7,expected_revision=3,actor='human',reason='undo')
