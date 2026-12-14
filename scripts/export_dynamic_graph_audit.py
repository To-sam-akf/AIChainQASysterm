#!/usr/bin/env python3
"""Export a redacted dynamic graph audit package; no model, Neo4j or write path."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description='导出动态图谱审计快照（脱敏只读）；不替代 pg_dump 备份')
    parser.add_argument('--output', required=True, help='输出 JSON 路径')
    parser.add_argument('--document-id', default=None, help='只导出指定资料；省略则导出全部（受 limit 限制）')
    parser.add_argument('--limit', type=int, default=5000, help='每类记录上限，默认 5000')
    parser.add_argument('--force', action='store_true', help='允许覆盖已存在的输出文件')
    args = parser.parse_args()
    target = Path(args.output).expanduser()
    if target.exists() and not args.force:
        parser.error('输出文件已存在；确认后使用 --force')
    if not target.parent.exists():
        parser.error('输出目录不存在')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from aika.llm_client import load_dotenv
    load_dotenv()
    from aika.dynamic_graph_export import export_audit
    from aika.postgres_retrieval import PostgresRetrievalStore
    store = None
    try:
        store = PostgresRetrievalStore(require_semantic=False)
        package = export_audit(store, document_id=args.document_id, limit=args.limit)
        target.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'status': 'exported', 'output': str(target),
                          'tasks': len(package['tasks']),
                          'evidence': len(package['evidence']),
                          'truncated': package['limits']['truncated']}, ensure_ascii=False))
        return 0
    except Exception:
        print('动态图谱审计导出失败；请核对专用数据库、迁移与输出路径。', file=sys.stderr)
        return 1
    finally:
        if store is not None:
            store.close()


if __name__ == '__main__':
    raise SystemExit(main())
