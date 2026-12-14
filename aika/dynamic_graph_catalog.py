"""Explicit, versioned human catalog corrections; model claims never call this."""
from __future__ import annotations

from psycopg.types.json import Jsonb

from aika.dynamic_graph_models import normalized_name
from aika.dynamic_graph_store import GraphTaskConflict


def validated_identity(aliases, external_id):
    if not isinstance(external_id,str) or len(external_id)>200:
        raise ValueError('external identity exceeds limit')
    if not isinstance(aliases,(list,tuple)) or len(aliases)>100:
        raise ValueError('alias list exceeds limit')
    values=[]
    seen=set()
    for alias in aliases:
        if not isinstance(alias,str) or not alias.strip() or len(alias)>500:
            raise ValueError('invalid entity alias')
        key=normalized_name(alias)
        if key not in seen:
            seen.add(key);values.append(alias.strip())
    return dict(aliases=values,external_id=external_id.strip())


class GraphCatalog:
    def __init__(self, pool):
        self.pool=pool

    def correct(self,entity_id,*,aliases,external_id,expected_revision,actor,reason):
        value=validated_identity(aliases,external_id)
        return self._change(entity_id,value,expected_revision,actor,reason)

    def revert(self,audit_id,*,expected_revision,actor,reason):
        with self.pool.connection() as c:
            row=c.execute('SELECT * FROM knowledge_graph_catalog_audits WHERE audit_id=%s',(audit_id,)).fetchone()
            if not row: raise KeyError(audit_id)
        if row['revision'] != expected_revision:
            raise GraphTaskConflict('only the current catalog correction can be reverted')
        return self._change(row['entity_id'],row['before_value'],expected_revision,actor,reason,reverts=audit_id)

    def _change(self,entity_id,value,expected_revision,actor,reason,reverts=None):
        value=validated_identity(value['aliases'],value['external_id'])
        if not isinstance(actor,str) or not actor.strip() or len(actor)>100 or not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
            raise ValueError('bounded actor and correction reason required')
        with self.pool.connection() as c,c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            row=c.execute('SELECT * FROM knowledge_graph_entities WHERE entity_id=%s FOR UPDATE',(entity_id,)).fetchone()
            if not row: raise KeyError(entity_id)
            if row['catalog_revision']!=expected_revision or row['resolution_status']!='resolved':
                raise GraphTaskConflict('catalog revision changed or entity not resolved')
            if value['external_id']:
                other=c.execute('''SELECT entity_id FROM knowledge_graph_entities WHERE entity_type=%s
                    AND external_id=%s AND entity_id<>%s''',
                    (row['entity_type'],value['external_id'],entity_id)).fetchone()
                if other: raise GraphTaskConflict('external identity already belongs to another entity')
            before=dict(aliases=list(row['aliases']),external_id=row['external_id'])
            revision=expected_revision+1
            c.execute('''UPDATE knowledge_graph_entities SET aliases=%s,aliases_normalized=%s,external_id=%s,catalog_revision=%s
                WHERE entity_id=%s''',(Jsonb(value['aliases']),[normalized_name(alias) for alias in value['aliases']],value['external_id'],revision,entity_id))
            audit=c.execute('''INSERT INTO knowledge_graph_catalog_audits
                (entity_id,revision,before_value,after_value,actor,reason,reverts_audit_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING audit_id''',
                (entity_id,revision,Jsonb(before),Jsonb(value),actor.strip(),reason.strip(),reverts)).fetchone()
        return dict(entity_id=entity_id,revision=revision,audit_id=audit['audit_id'])
