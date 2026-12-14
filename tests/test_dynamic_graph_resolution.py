from aika.dynamic_graph_models import EntityCandidate
from aika.dynamic_graph_resolution import CatalogEntity, resolve_entity


def entity(name='甲公司', **kwargs):
    return EntityCandidate(name=name, entity_type='Company', **kwargs)


def test_registered_alias_reuses_entity_across_documents():
    catalog = (CatalogEntity(entity_id='a', entity_type='Company', canonical_name='甲股份有限公司', aliases=('甲公司',)),)
    assert resolve_entity(entity(), catalog, scope='doc1').entity_id == 'a'
    assert resolve_entity(entity(), catalog, scope='doc2').entity_id == 'a'


def test_same_name_ambiguity_is_preserved_and_types_do_not_cross_match():
    catalog = tuple(CatalogEntity(entity_id=i, entity_type='Company', canonical_name='甲公司') for i in ('a','b'))
    resolution = resolve_entity(entity(), catalog, scope='doc')
    assert resolution.status == 'pending_review'
    assert resolution.alternatives == ('a','b')
    assert resolve_entity(EntityCandidate(name='甲公司', entity_type='Product'), catalog, scope='doc').rule == 'new_entity'


def test_external_id_conflict_and_model_aliases_do_not_merge():
    catalog = (CatalogEntity(entity_id='a', entity_type='Company', canonical_name='甲公司', external_id='CN:1'),)
    assert resolve_entity(entity(external_id='CN:2'), catalog, scope='doc').status == 'pending_review'
    assert resolve_entity(entity('别的公司', aliases=('甲公司',)), catalog, scope='doc').status == 'pending_review'
    assert resolve_entity(entity('甲', external_id='CN:1'), catalog, scope='doc').entity_id == 'a'


def test_unknown_entities_remain_source_scoped_until_review():
    a = resolve_entity(entity(), (), scope='doc1')
    b = resolve_entity(entity(), (), scope='doc2')
    assert a.status == b.status == 'pending_review'
    assert a.entity_id != b.entity_id
    assert a == resolve_entity(entity(), (), scope='doc1')
