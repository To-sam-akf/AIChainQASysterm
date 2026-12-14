-- Explicit operational rollback for 003_dynamic_graph.sql. Never run automatically.
--
-- Before executing:
--   1. Stop new graph requests and wait for the graph workers to drain.
--   2. Export graph audit tables (tasks/evidence/reviews/catalog audits/merges) and
--      back up the graph namespace, e.g. pg_dump --schema-only/--data-only of the
--      knowledge_graph_* tables and a Neo4j dump of the dynamic namespace.
--   3. Keep the text data: knowledge_documents, knowledge_versions rows, and
--      rag_chunks are not referenced destructively below.
--
-- This drops only the additive objects created by 003. Rolling back also drops
-- graph_requested/graph_schedule_error flags; re-running 003 restores the schema
-- but not the dropped graph facts. Roll forward is the normal recovery path.

DROP TABLE IF EXISTS knowledge_graph_entity_merges CASCADE;
DROP TABLE IF EXISTS knowledge_graph_task_assertions CASCADE;
DROP TABLE IF EXISTS knowledge_graph_catalog_audits CASCADE;
DROP TABLE IF EXISTS knowledge_graph_reviews CASCADE;
DROP TABLE IF EXISTS knowledge_graph_source_chunks CASCADE;
DROP TABLE IF EXISTS knowledge_graph_operations CASCADE;
DROP TABLE IF EXISTS knowledge_graph_budgets CASCADE;
DROP TABLE IF EXISTS knowledge_graph_outbox CASCADE;
DROP TABLE IF EXISTS knowledge_graph_evidence CASCADE;
DROP TABLE IF EXISTS knowledge_graph_assertions CASCADE;
DROP TABLE IF EXISTS knowledge_graph_entities CASCADE;
DROP TABLE IF EXISTS knowledge_graph_heads CASCADE;
DROP TABLE IF EXISTS knowledge_graph_tasks CASCADE;

ALTER TABLE IF EXISTS knowledge_versions DROP COLUMN IF EXISTS graph_requested;
ALTER TABLE IF EXISTS knowledge_versions DROP COLUMN IF EXISTS graph_schedule_error;
