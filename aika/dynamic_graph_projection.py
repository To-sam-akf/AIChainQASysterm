"""Immutable outbox payloads and a dedicated parameterized Neo4j write adapter."""
from __future__ import annotations

import hashlib

from pydantic import Field, model_validator

from aika.dynamic_graph_models import Contract, GraphTaskIdentity, stable_id, normalized_name


class ProjectionEntity(Contract):
    entity_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    entity_type: str = Field(min_length=1)


class ProjectionRelation(Contract):
    assertion_id: str = Field(min_length=1)
    subject_id: str = Field(min_length=1)
    object_id: str = Field(min_length=1)
    predicate: str = Field(min_length=1)
    polarity: str
    evidence_ids: tuple[str, ...] = Field(min_length=1)


class ProjectionPayload(Contract):
    payload_version: int = 1
    namespace: str = Field(min_length=1, max_length=100)
    identity: GraphTaskIdentity
    generation: int = Field(ge=1)
    entities: tuple[ProjectionEntity, ...]
    relations: tuple[ProjectionRelation, ...]

    @model_validator(mode='after')
    def validate_references(self):
        if self.payload_version != 1:
            raise ValueError('unsupported projection payload')
        ids = [entity.entity_id for entity in self.entities]
        if len(ids) != len(set(ids)):
            raise ValueError('duplicate projection entities')
        assertions = [relation.assertion_id for relation in self.relations]
        if len(assertions) != len(set(assertions)):
            raise ValueError('duplicate projection assertions')
        for relation in self.relations:
            if relation.subject_id not in ids or relation.object_id not in ids:
                raise ValueError('projection has dangling entity reference')
            if relation.polarity not in ('supports', 'denies'):
                raise ValueError('unsupported polarity')
            if len(set(relation.evidence_ids)) != len(relation.evidence_ids):
                raise ValueError('duplicate evidence references')
        return self

    @property
    def outbox_id(self):
        return stable_id('graph-outbox', self.namespace, self.identity.task_id, self.generation)

    @property
    def payload_hash(self):
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


class ProjectionReceipt(Contract):
    outbox_id: str
    payload_hash: str
    entity_count: int
    relation_count: int

    def verify(self, payload: ProjectionPayload):
        expected = ProjectionReceipt.for_payload(payload)
        if self != expected:
            raise ValueError('projection receipt mismatch')

    @classmethod
    def for_payload(cls, payload):
        return cls(outbox_id=payload.outbox_id, payload_hash=payload.payload_hash,
                   entity_count=len(payload.entities), relation_count=len(payload.relations))


class Neo4jDynamicWriter:
    """Caller supplies a dedicated write driver; no environment credential fallback.

    Pending projections are immutable and never authorize query visibility. PostgreSQL
    heads plus live source verification decide which projection may be read.
    """
    def __init__(self, driver, *, database: str, namespace: str, max_records: int = 4000, batch_size: int = 256):
        if not database or not namespace or max_records < 1 or not 1 <= batch_size <= 1000:
            raise ValueError('explicit database, namespace and positive limit required')
        self.driver, self.database, self.namespace = driver, database, namespace
        self.max_records = max_records
        self.batch_size = batch_size

    def write(self, payload: ProjectionPayload) -> ProjectionReceipt:
        if payload.namespace != self.namespace:
            raise ValueError('projection namespace mismatch')
        if len(payload.entities) + len(payload.relations) > self.max_records:
            raise ValueError('projection write limit exceeded')
        with self.driver.session(database=self.database) as session:
            constraints = session.run("SHOW CONSTRAINTS YIELD type,labelsOrTypes,properties RETURN type,labelsOrTypes,properties")
            unique = {(tuple(row['labelsOrTypes']), tuple(row['properties'])) for row in constraints
                      if row['type'] in ('UNIQUENESS', 'NODE_PROPERTY_UNIQUENESS')}
            required = {((label,), (field,)) for label,field in (
                ('AIKADynamicCommit','id'), ('AIKADynamicEntity','key'), ('AIKADynamicAssertion','key'))}
            if not required <= unique:
                raise ValueError('dynamic graph unique constraints not initialized')
            return session.execute_write(self._write_transaction, payload, self.batch_size)

    @staticmethod
    def _write_transaction(tx, payload, batch_size=256):
        # MERGE on the unique ID serializes duplicate deliveries in this namespace.
        marker = tx.run('''MERGE (p:AIKADynamicCommit {id:$id})
            ON CREATE SET p.payload_hash=$hash,p.namespace=$namespace
            RETURN p.payload_hash AS payload_hash,p.complete AS complete''',
            id=payload.outbox_id, hash=payload.payload_hash, namespace=payload.namespace).single()
        if not marker or marker['payload_hash'] != payload.payload_hash:
            raise ValueError('outbox identity reused with different payload')
        if marker['complete']:
            return ProjectionReceipt.for_payload(payload)
        for offset in range(0,len(payload.entities),batch_size):
            tx.run('''UNWIND $rows AS row
                MERGE (e:AIKADynamicEntity {key:row.key})
                ON CREATE SET e.entity_id=row.entity_id,e.name=row.name,e.entity_type=row.entity_type,
                              e.namespace=$namespace,e.normalized_name=row.normalized_name''', rows=[dict(
                    entity.model_dump(), normalized_name=normalized_name(entity.name), key=stable_id('graph-node', payload.namespace, entity.entity_id)
                ) for entity in payload.entities[offset:offset+batch_size]], namespace=payload.namespace).consume()
        for offset in range(0,len(payload.relations),batch_size):
            tx.run('''UNWIND $rows AS row
                MATCH (s:AIKADynamicEntity {key:row.subject_key})
                MATCH (o:AIKADynamicEntity {key:row.object_key})
                CREATE (a:AIKADynamicAssertion {key:row.key})
                SET a += row,a.namespace=$namespace,a.outbox_id=$outbox_id
                CREATE (a)-[:SUBJECT]->(s)
                CREATE (a)-[:OBJECT]->(o)''', rows=[dict(
                    relation.model_dump(),
                    key=stable_id('graph-projection', payload.outbox_id, relation.assertion_id),
                    subject_key=stable_id('graph-node', payload.namespace, relation.subject_id),
                    object_key=stable_id('graph-node', payload.namespace, relation.object_id),
                ) for relation in payload.relations[offset:offset+batch_size]], namespace=payload.namespace,
                outbox_id=payload.outbox_id).consume()
        receipt = ProjectionReceipt.for_payload(payload)
        tx.run('''MATCH (p:AIKADynamicCommit {id:$id})
            SET p.complete=true,p.entity_count=$entities,p.relation_count=$relations''',
            id=payload.outbox_id, entities=receipt.entity_count, relations=receipt.relation_count).consume()
        return receipt

    def create_constraints(self):
        """Explicit schema setup only; never called by construction or query."""
        with self.driver.session(database=self.database) as session:
            for label, field in (('AIKADynamicCommit', 'id'), ('AIKADynamicEntity', 'key'),
                                 ('AIKADynamicAssertion', 'key')):
                session.run(f'CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{field} IS UNIQUE').consume()

    def collect_projection(self, outbox_id: str):
        """Called only while PostgreSQL has locked and authorized an obsolete head."""
        if not outbox_id.startswith('graph-outbox:') or len(outbox_id) != len('graph-outbox:')+64:
            raise ValueError('invalid graph outbox identity')
        from neo4j import unit_of_work
        @unit_of_work(timeout=5)
        def collect(tx):
            tx.run('''MATCH (a:AIKADynamicAssertion)
                WHERE a.namespace=$namespace AND a.outbox_id=$id DETACH DELETE a''',
                namespace=self.namespace,id=outbox_id).consume()
            tx.run('''MATCH (p:AIKADynamicCommit {id:$id,namespace:$namespace}) DETACH DELETE p''',
                namespace=self.namespace,id=outbox_id).consume()
            # Delete only this namespace's nodes that have no remaining links.
            tx.run('''MATCH (e:AIKADynamicEntity) WHERE e.namespace=$namespace
                AND NOT EXISTS { MATCH (e)--() } WITH e LIMIT 1000 DELETE e''',
                namespace=self.namespace).consume()
        with self.driver.session(database=self.database) as session:
            session.execute_write(collect)
