"""Conservative entity resolution over an authoritative catalog; no fuzzy merging."""
from __future__ import annotations

from aika.dynamic_graph_models import Contract, EntityCandidate, normalized_name, stable_id


class CatalogEntity(Contract):
    entity_id: str
    entity_type: str
    canonical_name: str
    aliases: tuple[str, ...] = ()
    external_id: str = ''
    resolved: bool = True


class EntityResolution(Contract):
    entity_id: str
    status: str
    rule: str
    alternatives: tuple[str, ...] = ()


def resolve_entity(candidate: EntityCandidate, catalog: tuple[CatalogEntity, ...], *, scope: str) -> EntityResolution:
    """Model-provided aliases never become catalog aliases without review.

    A fresh entity uses a source scope until accepted into the catalog. Exact
    names only reuse a unique resolved entry; external-ID disagreement blocks
    that match. Unknown external IDs are claims for review, not stable anchors.
    """
    if not scope:
        raise ValueError('source scope required')
    typed = [entity for entity in catalog if entity.entity_type == candidate.entity_type and entity.resolved]
    if candidate.external_id:
        matches = [entity for entity in typed if entity.external_id == candidate.external_id]
        rule = 'external_id'
    else:
        matches = []
        rule = 'exact_name'
    if not matches:
        name = normalized_name(candidate.name)
        matches = [entity for entity in typed if name in {
            normalized_name(value) for value in (entity.canonical_name, *entity.aliases)
        } and not (candidate.external_id and entity.external_id and candidate.external_id != entity.external_id)]
        rule = 'exact_name_or_registered_alias'
    ids = sorted({entity.entity_id for entity in matches})
    if len(ids) == 1:
        return EntityResolution(entity_id=ids[0], status='resolved', rule=rule)
    return EntityResolution(
        entity_id=stable_id('graph-candidate-entity', scope, candidate.entity_type,
                            normalized_name(candidate.name), candidate.external_id),
        status='pending_review', rule='ambiguous' if ids else 'new_entity', alternatives=tuple(ids),
    )
