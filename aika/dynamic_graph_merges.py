"""Auditable entity equivalence corrections preserving historical assertion IDs."""
from __future__ import annotations

from psycopg.types.json import Jsonb

from aika.dynamic_graph_catalog import validated_identity
from aika.dynamic_graph_store import GraphTaskConflict
from aika.dynamic_graph_models import normalized_name


def review_actor(actor,reason):
    if not actor.strip() or len(actor)>100 or not reason.strip() or len(reason)>1000:
        raise ValueError('bounded actor and reason required')


class EntityMerges:
    def __init__(self,pool): self.pool=pool

    def merge(self,source_id,target_id,*,source_revision,target_revision,actor,reason):
        review_actor(actor,reason)
        if source_id==target_id: raise ValueError('cannot merge entity with itself')
        with self.pool.connection() as c,c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            rows=c.execute('SELECT * FROM knowledge_graph_entities WHERE entity_id=ANY(%s) ORDER BY entity_id FOR UPDATE',
                           ([source_id,target_id],)).fetchall()
            entities={row['entity_id']:dict(row) for row in rows}
            if len(entities)!=2: raise KeyError('entity missing')
            source,target=entities[source_id],entities[target_id]
            if (source['catalog_revision']!=source_revision or target['catalog_revision']!=target_revision
                or source['resolution_status']!='resolved' or target['resolution_status']!='resolved'):
                raise GraphTaskConflict('entity catalog changed')
            if source['entity_type']!=target['entity_type']:
                raise GraphTaskConflict('cannot merge different entity types')
            if source['external_id'] and target['external_id'] and source['external_id']!=target['external_id']:
                raise GraphTaskConflict('conflicting external identities require correction first')
            # Avoid chained equivalence operations; rollback must restore exact
            # prior identities without unrolling unrelated later corrections.
            links=c.execute('''SELECT 1 FROM knowledge_graph_entity_merges WHERE reverted_at IS NULL
                AND (source_id=ANY(%s) OR target_id=ANY(%s)) LIMIT 1''',
                ([source_id,target_id],[source_id,target_id])).fetchone()
            if links: raise GraphTaskConflict('entity already participates in an active merge')
            self._ensure_idle(c,[source_id,target_id])
            aliases=validated_identity([*target['aliases'],source['canonical_name'],*source['aliases']],target['external_id'])['aliases']
            c.execute('''UPDATE knowledge_graph_entities SET aliases=%s,aliases_normalized=%s,
                catalog_revision=catalog_revision+1 WHERE entity_id=%s''',
                (Jsonb(aliases),[normalized_name(alias) for alias in aliases],target_id))
            c.execute("UPDATE knowledge_graph_entities SET resolution_status='merged',catalog_revision=catalog_revision+1 WHERE entity_id=%s",
                      (source_id,))
            # Full row JSON may contain values from psycopg; current entity rows
            # contain JSON/scalars only, and are immutable audit snapshots.
            audit=c.execute('''INSERT INTO knowledge_graph_entity_merges
                (source_id,target_id,source_before,target_before,target_revision,actor,reason)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING merge_id''',
                (source_id,target_id,Jsonb(source),Jsonb(target),target_revision+1,actor.strip(),reason.strip())).fetchone()
            self._invalidate(c,[source_id,target_id])
        self._notify()
        return dict(merge_id=audit['merge_id'],source_id=source_id,target_id=target_id,status='rebuild_required')

    def revert(self,merge_id,*,actor,reason):
        review_actor(actor,reason)
        with self.pool.connection() as c,c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            merge=c.execute('SELECT * FROM knowledge_graph_entity_merges WHERE merge_id=%s FOR UPDATE',(merge_id,)).fetchone()
            if not merge: raise KeyError(merge_id)
            if merge['reverted_at']: raise GraphTaskConflict('merge already reverted')
            rows=c.execute('SELECT * FROM knowledge_graph_entities WHERE entity_id=ANY(%s) ORDER BY entity_id FOR UPDATE',
                           ([merge['source_id'],merge['target_id']],)).fetchall()
            current={row['entity_id']:row for row in rows}
            source,target=current[merge['source_id']],current[merge['target_id']]
            if (target['catalog_revision']!=merge['target_revision'] or source['catalog_revision']!=merge['source_before']['catalog_revision']+1
                or source['resolution_status']!='merged'):
                raise GraphTaskConflict('later catalog correction blocks merge rollback')
            self._ensure_idle(c,[merge['source_id'],merge['target_id']])
            for before in (merge['source_before'],merge['target_before']):
                c.execute('''UPDATE knowledge_graph_entities SET aliases=%s,aliases_normalized=%s,
                    resolution_status=%s,catalog_revision=catalog_revision+1 WHERE entity_id=%s''',
                    (Jsonb(before['aliases']),[normalized_name(value) for value in before['aliases']],
                     before['resolution_status'],before['entity_id']))
            c.execute('''UPDATE knowledge_graph_entity_merges SET reverted_at=now(),revert_actor=%s,
                revert_reason=%s WHERE merge_id=%s''',(actor.strip(),reason.strip(),merge_id))
            self._invalidate(c,[merge['source_id'],merge['target_id']])
        self._notify()
        return dict(merge_id=merge_id,status='reverted_rebuild_required')

    @staticmethod
    def _ensure_idle(c,ids):
        # Catalog lock is already held. Persisting candidates takes that lock
        # first too, so a newly resolved link cannot appear behind this check.
        row=c.execute('''SELECT t.task_id FROM knowledge_graph_tasks t
            WHERE (t.status IN ('queued','extracting','resolving','writing') OR EXISTS (
                SELECT 1 FROM knowledge_graph_outbox pending
                JOIN knowledge_graph_heads h ON h.document_id=t.document_id AND h.write_generation=pending.generation
                JOIN knowledge_documents d ON d.document_id=t.document_id
                WHERE pending.task_id=t.task_id AND pending.generation=t.generation
                AND pending.status IN ('pending','delivering','failed') AND NOT h.revoked
                AND d.deleted_at IS NULL AND d.active_version=t.document_version)) AND EXISTS (
                SELECT 1 FROM knowledge_graph_evidence e
                JOIN knowledge_graph_assertions a USING(assertion_id)
                WHERE e.task_id=t.task_id AND (a.subject_id=ANY(%s) OR a.object_id=ANY(%s)))
            LIMIT 1 FOR UPDATE OF t''',(ids,ids)).fetchone()
        if row:
            raise GraphTaskConflict('related graph task is in flight; finish it before catalog merge or rollback')

    @staticmethod
    def _invalidate(c,ids):
        # Never overwrite saved facts or historical graph generations. Explicit
        # reconstruction re-resolves snapshots and requires review of new facts.
        c.execute('''UPDATE knowledge_graph_tasks SET status='stale',updated_at=now()
            WHERE status IN ('ready','partial') AND task_id IN (
                SELECT e.task_id FROM knowledge_graph_evidence e
                JOIN knowledge_graph_assertions a USING(assertion_id)
                WHERE a.subject_id=ANY(%s) OR a.object_id=ANY(%s))''',(ids,ids))

    @staticmethod
    def _notify():
        from aika.commit_notifications import sources_changed
        sources_changed()
