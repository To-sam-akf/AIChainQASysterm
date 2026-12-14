-- Additive only. No graph jobs are requested or executed by this migration.
CREATE TABLE IF NOT EXISTS knowledge_graph_tasks (
    task_id text PRIMARY KEY,
    document_id text NOT NULL,
    document_version integer NOT NULL,
    extractor_version text NOT NULL,
    generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
    status text NOT NULL DEFAULT 'queued' CHECK (status IN
        ('not_requested','queued','extracting','resolving','writing','ready','partial','failed','stale','cancelled')),
    failure_stage text NOT NULL DEFAULT '',
    error_code text NOT NULL DEFAULT '',
    retryable boolean NOT NULL DEFAULT false,
    snapshot jsonb,
    counts jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, document_version, extractor_version),
    FOREIGN KEY (document_id, document_version) REFERENCES knowledge_versions(document_id, version)
);
CREATE TABLE IF NOT EXISTS knowledge_graph_heads (
    document_id text PRIMARY KEY REFERENCES knowledge_documents(document_id),
    active_task_id text REFERENCES knowledge_graph_tasks(task_id),
    active_generation bigint,
    write_generation bigint NOT NULL DEFAULT 0,
    revoked boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS knowledge_graph_entities (
    entity_id text PRIMARY KEY,
    entity_type text NOT NULL,
    canonical_name text NOT NULL,
    normalized_name text NOT NULL,
    external_id text NOT NULL DEFAULT '',
    aliases jsonb NOT NULL DEFAULT '[]',
    resolution_status text NOT NULL CHECK (resolution_status IN ('pending_review','resolved','merged')),
    resolution_audit jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS knowledge_graph_entity_names ON knowledge_graph_entities(entity_type, normalized_name);
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_graph_entity_external ON knowledge_graph_entities(entity_type, external_id) WHERE external_id <> '';
CREATE TABLE IF NOT EXISTS knowledge_graph_assertions (
    assertion_id text PRIMARY KEY,
    subject_id text NOT NULL REFERENCES knowledge_graph_entities(entity_id),
    predicate text NOT NULL,
    object_id text NOT NULL REFERENCES knowledge_graph_entities(entity_id),
    schema_version text NOT NULL,
    polarity text NOT NULL CHECK (polarity IN ('supports','denies')),
    valid_from text,
    valid_to text,
    disclosed_at text,
    review_status text NOT NULL CHECK (review_status IN ('pending_review','accepted','rejected'))
);
CREATE TABLE IF NOT EXISTS knowledge_graph_evidence (
    evidence_id text NOT NULL,
    source_id text NOT NULL UNIQUE,
    assertion_id text NOT NULL REFERENCES knowledge_graph_assertions(assertion_id),
    task_id text NOT NULL REFERENCES knowledge_graph_tasks(task_id),
    document_id text NOT NULL,
    document_version integer NOT NULL,
    chunk_id text NOT NULL,
    page text NOT NULL DEFAULT '',
    span_start integer NOT NULL CHECK (span_start >= 0),
    span_end integer NOT NULL CHECK (span_end > span_start),
    quote_hash text NOT NULL,
    review_status text NOT NULL DEFAULT 'pending_review' CHECK (review_status IN ('pending_review','accepted','rejected')),
    revoked boolean NOT NULL DEFAULT false,
    PRIMARY KEY (evidence_id, assertion_id, task_id),
    FOREIGN KEY (document_id, document_version) REFERENCES knowledge_versions(document_id, version)
);
CREATE INDEX IF NOT EXISTS knowledge_graph_evidence_source ON knowledge_graph_evidence(document_id, document_version);
CREATE TABLE IF NOT EXISTS knowledge_graph_outbox (
    outbox_id text PRIMARY KEY,
    task_id text NOT NULL REFERENCES knowledge_graph_tasks(task_id),
    generation bigint NOT NULL CHECK (generation > 0),
    payload_version integer NOT NULL,
    payload jsonb NOT NULL,
    payload_hash text NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','delivering','confirmed','failed','cancelled')),
    receipt jsonb,
    attempts integer NOT NULL DEFAULT 0,
    error_code text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(task_id, generation)
);
CREATE INDEX IF NOT EXISTS knowledge_graph_outbox_pending ON knowledge_graph_outbox(status, created_at);

-- Separate graph jobs have no conversation identity; their durable reservations
-- must not mutate the conversation research budget or reset on worker restart.
CREATE TABLE IF NOT EXISTS knowledge_graph_budgets (
    task_id text PRIMARY KEY REFERENCES knowledge_graph_tasks(task_id),
    model_identity text NOT NULL,
    max_calls integer NOT NULL CHECK (max_calls >= 0),
    max_input_characters bigint NOT NULL CHECK (max_input_characters >= 0),
    max_output_tokens integer NOT NULL CHECK (max_output_tokens > 0),
    calls_reserved integer NOT NULL DEFAULT 0 CHECK (calls_reserved >= 0),
    input_characters_reserved bigint NOT NULL DEFAULT 0 CHECK (input_characters_reserved >= 0)
);
CREATE TABLE IF NOT EXISTS knowledge_graph_operations (
    operation_key text PRIMARY KEY,
    task_id text NOT NULL REFERENCES knowledge_graph_tasks(task_id),
    generation bigint NOT NULL,
    request_hash text NOT NULL,
    status text NOT NULL CHECK (status IN ('reserved','succeeded','unknown')),
    response_text text,
    usage jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    settled_at timestamptz
);
CREATE INDEX IF NOT EXISTS knowledge_graph_operation_task ON knowledge_graph_operations(task_id);

CREATE TABLE IF NOT EXISTS knowledge_graph_source_chunks (
    chunk_id text PRIMARY KEY,
    document_id text NOT NULL,
    document_version integer NOT NULL,
    page text NOT NULL DEFAULT '',
    text text NOT NULL,
    FOREIGN KEY (document_id,document_version) REFERENCES knowledge_versions(document_id,version)
);
CREATE INDEX IF NOT EXISTS knowledge_graph_source_version ON knowledge_graph_source_chunks(document_id,document_version);

CREATE TABLE IF NOT EXISTS knowledge_graph_reviews (
    review_id bigserial PRIMARY KEY,
    task_id text NOT NULL REFERENCES knowledge_graph_tasks(task_id),
    evidence_id text NOT NULL,
    assertion_id text NOT NULL,
    actor text NOT NULL,
    reason text NOT NULL,
    previous_status text NOT NULL,
    next_status text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE knowledge_versions ADD COLUMN IF NOT EXISTS graph_requested boolean NOT NULL DEFAULT false;
ALTER TABLE knowledge_versions ADD COLUMN IF NOT EXISTS graph_schedule_error text NOT NULL DEFAULT '';

ALTER TABLE knowledge_graph_outbox ADD COLUMN IF NOT EXISTS collected_at timestamptz;

ALTER TABLE knowledge_graph_entities ADD COLUMN IF NOT EXISTS catalog_revision bigint NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS knowledge_graph_catalog_audits (
    audit_id bigserial PRIMARY KEY,
    entity_id text NOT NULL REFERENCES knowledge_graph_entities(entity_id),
    revision bigint NOT NULL,
    before_value jsonb NOT NULL,
    after_value jsonb NOT NULL,
    actor text NOT NULL,
    reason text NOT NULL,
    reverts_audit_id bigint REFERENCES knowledge_graph_catalog_audits(audit_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(entity_id,revision)
);
ALTER TABLE knowledge_graph_entities ADD COLUMN IF NOT EXISTS aliases_normalized text[] NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS knowledge_graph_aliases ON knowledge_graph_entities USING gin(aliases_normalized);

CREATE TABLE IF NOT EXISTS knowledge_graph_task_assertions (
    task_id text NOT NULL REFERENCES knowledge_graph_tasks(task_id),
    generation bigint NOT NULL,
    assertion_id text NOT NULL REFERENCES knowledge_graph_assertions(assertion_id),
    PRIMARY KEY(task_id,generation,assertion_id)
);
CREATE TABLE IF NOT EXISTS knowledge_graph_entity_merges (
    merge_id bigserial PRIMARY KEY,
    source_id text NOT NULL REFERENCES knowledge_graph_entities(entity_id),
    target_id text NOT NULL REFERENCES knowledge_graph_entities(entity_id),
    source_before jsonb NOT NULL,
    target_before jsonb NOT NULL,
    target_revision bigint NOT NULL,
    actor text NOT NULL,
    reason text NOT NULL,
    reverted_at timestamptz,
    revert_actor text,
    revert_reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK(source_id<>target_id)
);

ALTER TABLE knowledge_graph_budgets ADD COLUMN IF NOT EXISTS context_window integer CHECK(context_window>0);
ALTER TABLE knowledge_graph_budgets ADD COLUMN IF NOT EXISTS context_margin integer NOT NULL DEFAULT 1024 CHECK(context_margin>=0);
