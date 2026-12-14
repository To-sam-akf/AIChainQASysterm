"""Source deletion in the existing PostgreSQL document transaction."""
from __future__ import annotations


def revoke_graph_source(connection, document_id):
    # May run with the feature disabled after graph data was previously written.
    # The additive migration is optional for existing installations.
    row = connection.execute("SELECT to_regclass('knowledge_graph_tasks') AS graph_table").fetchone()
    if not row or not row['graph_table']:
        return
    connection.execute('''UPDATE knowledge_graph_heads SET revoked=true,
        write_generation=write_generation+1 WHERE document_id=%s''', (document_id,))
    connection.execute('UPDATE knowledge_graph_evidence SET revoked=true WHERE document_id=%s', (document_id,))
    connection.execute('''UPDATE knowledge_graph_outbox SET status='cancelled',updated_at=now()
        WHERE task_id IN (SELECT task_id FROM knowledge_graph_tasks WHERE document_id=%s)
        AND status<>'confirmed' ''', (document_id,))
    connection.execute('''UPDATE knowledge_graph_tasks SET status='cancelled',snapshot=NULL,updated_at=now()
        WHERE document_id=%s''', (document_id,))
    connection.execute('''UPDATE knowledge_graph_operations SET response_text=NULL,
        status=CASE WHEN status='reserved' THEN 'unknown' ELSE status END
        WHERE task_id IN (SELECT task_id FROM knowledge_graph_tasks WHERE document_id=%s)''', (document_id,))
    connection.execute('DELETE FROM knowledge_graph_source_chunks WHERE document_id=%s', (document_id,))
