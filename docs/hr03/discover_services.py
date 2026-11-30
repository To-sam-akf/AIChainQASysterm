"""Read-only service metadata discovery. Never print or persist credentials."""
import base64
import datetime
import json
from pathlib import Path
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def container_env(name):
    r = subprocess.run(['docker', 'inspect', '--format', '{{json .Config.Env}}', name], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError('cannot inspect service configuration: ' + name)
    return dict(s.split('=', 1) for s in json.loads(r.stdout) if '=' in s)


def main():
    result = {'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'scope': 'read-only service metadata; no database/index writes; no credential values persisted'}
    env = container_env('aiqasys-postgres')
    user, db = env.get('POSTGRES_USER', 'postgres'), env.get('POSTGRES_DB', env.get('POSTGRES_USER', 'postgres'))
    sql = """BEGIN READ ONLY;
SELECT current_database(), current_user, version();
SELECT extname,extversion FROM pg_extension ORDER BY extname;
SELECT table_name FROM information_schema.tables WHERE table_schema='public' ORDER BY table_name;
SELECT column_name,data_type FROM information_schema.columns WHERE table_schema='public' AND table_name='rag_chunks' ORDER BY ordinal_position;
COMMIT;"""
    argv = ['docker', 'exec', 'aiqasys-postgres', 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-U', user, '-d', db, '-c', sql]
    r = subprocess.run(argv, capture_output=True, text=True)
    result['postgres'] = {'container': 'aiqasys-postgres', 'port': 5432, 'database': db, 'role': user,
                          'exit_code': r.returncode, 'stdout': r.stdout, 'stderr': r.stderr,
                          'transaction_mode': 'BEGIN READ ONLY'}
    env = container_env('aiqasys-neo4j')
    auth = env.get('NEO4J_AUTH', '')
    headers = {'Content-Type': 'application/json'}
    if auth and auth != 'none':
        headers['Authorization'] = 'Basic ' + base64.b64encode(auth.replace('/', ':', 1).encode()).decode()
    statements = [
        {'statement': 'CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition'},
        {'statement': 'MATCH (n) RETURN labels(n) AS labels, count(*) AS count ORDER BY count DESC LIMIT 10'},
        {'statement': 'MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS count ORDER BY count DESC LIMIT 10'},
        {'statement': 'MATCH (a)-[r]->(b) RETURN keys(a) AS head_keys, keys(r) AS edge_keys, keys(b) AS tail_keys LIMIT 3'},
    ]
    request = urllib.request.Request('http://127.0.0.1:7474/db/neo4j/tx/commit',
        data=json.dumps({'statements': statements}).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.load(response)
            result['neo4j'] = {'container': 'aiqasys-neo4j', 'port': 7474, 'http_status': response.status,
                               'errors': data.get('errors', []), 'results': data.get('results', [])}
    except Exception as exc:
        result['neo4j'] = {'container': 'aiqasys-neo4j', 'status': 'failed', 'error_type': type(exc).__name__,
                           'note': 'credential values omitted; no fallback to unauthenticated service'}
    path = ROOT / 'docs/hr03/service-discovery.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
