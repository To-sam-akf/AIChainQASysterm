"""Read-only source snapshot; no credentials in outputs or command arguments."""
import base64
import datetime
import json
from pathlib import Path
import subprocess
import urllib.request
from discover_services import container_env, ROOT


def main():
    target = ROOT / 'docs/hr03/runtime'
    target.mkdir(parents=True, exist_ok=True)
    env = container_env('aiqasys-postgres')
    sql = """BEGIN READ ONLY;
SELECT json_build_object('chunks',count(*),'reports',count(distinct report_id),'embedded',count(embedding)) FROM rag_chunks;
SELECT json_build_object('model',embedding_model,'status',embedding_status,'dimension',vector_dims(embedding),'count',count(*)) FROM rag_chunks GROUP BY 1,embedding_model,embedding_status,vector_dims(embedding) LIMIT 20;
COMMIT;"""
    # Aggregate dimensions separately; no source text or embedding exported from PG.
    sql = sql.replace('GROUP BY 1,embedding_model', 'GROUP BY embedding_model')
    r = subprocess.run(['docker','exec','aiqasys-postgres','psql','-X','-At','-v','ON_ERROR_STOP=1',
                        '-U',env.get('POSTGRES_USER','postgres'),'-d',env.get('POSTGRES_DB','postgres'),'-c',sql],
                       capture_output=True,text=True)
    (target / 'postgres-readonly.txt').write_text(r.stdout + r.stderr)
    if r.returncode:
        raise RuntimeError('PostgreSQL read-only aggregate failed; see safe SQL output')
    env = container_env('aiqasys-neo4j')
    headers = {'Content-Type':'application/json'}
    auth = env.get('NEO4J_AUTH','')
    if auth and auth != 'none':
        headers['Authorization'] = 'Basic ' + base64.b64encode(auth.replace('/',':',1).encode()).decode()
    statement = ('MATCH (a)-[r]->(b) RETURN a.name AS head, type(r) AS relation, b.name AS tail, '
                 'properties(r) AS properties ORDER BY r.relation_id, head, tail')
    req = urllib.request.Request('http://127.0.0.1:7474/db/neo4j/tx/commit',headers=headers,
        data=json.dumps({'statements':[{'statement':statement}]}).encode())
    with urllib.request.urlopen(req,timeout=30) as response:
        data = json.load(response)
    if data.get('errors'):
        raise RuntimeError('Neo4j read-only query failed')
    rows = data['results'][0]['data']
    edges = [dict(zip(['head','relation','tail','properties'],item['row'])) for item in rows]
    snapshot = {'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'backend':'Neo4j 5.26 read-only HTTP source snapshot', 'statement':statement,
                'edge_count':len(edges),'edges':edges}
    path = target / 'neo4j-snapshot.json'
    if path.exists():
        raise RuntimeError('snapshot already exists; refuse overwrite')
    path.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'postgres_exit_code':r.returncode,'neo4j_edges':len(edges),'snapshot':str(path.relative_to(ROOT))}))


if __name__ == '__main__':
    main()
