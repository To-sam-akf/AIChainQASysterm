#!/usr/bin/env python3
"""Explicit human catalog corrections and audit reads; no model or Neo4j calls."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser(description='动态图实体权威目录与可撤销修订；写入须按项目授权执行')
    parser.add_argument('action',choices=('show','correct','revert','merge','revert-merge'))
    parser.add_argument('--entity-id')
    parser.add_argument('--audit-id',type=int)
    parser.add_argument('--merge-id',type=int)
    parser.add_argument('--target-id')
    parser.add_argument('--target-revision',type=int)
    parser.add_argument('--expected-revision',type=int)
    parser.add_argument('--alias',action='append',default=[])
    parser.add_argument('--external-id',default='')
    parser.add_argument('--actor',default='local-user')
    parser.add_argument('--reason',default='')
    args=parser.parse_args()
    if args.action in ('show','correct','merge') and not args.entity_id:
        parser.error('此操作需要entity-id')
    if args.action not in ('show','revert-merge') and (args.expected_revision is None or args.expected_revision<0 or not args.reason.strip()):
        parser.error('修订与撤销需要expected-revision和reason')
    if args.action=='revert' and (not args.audit_id or args.audit_id<1):
        parser.error('撤销需要正整数audit-id')
    if args.action=='merge' and (not args.target_id or args.target_revision is None or args.target_revision<0):
        parser.error('合并需要target-id和target-revision')
    if args.action=='revert-merge' and (not args.merge_id or not args.reason.strip()):
        parser.error('撤销合并需要merge-id和reason')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from aika.postgres_retrieval import PostgresRetrievalStore
    from aika.dynamic_graph_catalog import GraphCatalog
    store=None
    try:
        store=PostgresRetrievalStore(require_semantic=False)
        catalog=GraphCatalog(store.pool)
        if args.action=='show':
            with store.pool.connection() as c:
                row=c.execute('''SELECT entity_id,canonical_name,entity_type,aliases,external_id,
                    catalog_revision,resolution_status FROM knowledge_graph_entities WHERE entity_id=%s''',
                    (args.entity_id,)).fetchone()
                if not row: raise KeyError(args.entity_id)
                audits=c.execute('''SELECT audit_id,revision,actor,reason,reverts_audit_id
                    FROM knowledge_graph_catalog_audits WHERE entity_id=%s ORDER BY revision DESC LIMIT 100''',
                    (args.entity_id,)).fetchall()
            result=dict(entity=dict(row),audits=[dict(item) for item in audits])
        elif args.action=='correct':
            result=catalog.correct(args.entity_id,aliases=args.alias,external_id=args.external_id,
                expected_revision=args.expected_revision,actor=args.actor,reason=args.reason)
        elif args.action=='merge':
            from aika.dynamic_graph_merges import EntityMerges
            result=EntityMerges(store.pool).merge(args.entity_id,args.target_id,
                source_revision=args.expected_revision,target_revision=args.target_revision,
                actor=args.actor,reason=args.reason)
        elif args.action=='revert-merge':
            from aika.dynamic_graph_merges import EntityMerges
            result=EntityMerges(store.pool).revert(args.merge_id,actor=args.actor,reason=args.reason)
        else:
            result=catalog.revert(args.audit_id,expected_revision=args.expected_revision,
                                  actor=args.actor,reason=args.reason)
        print(json.dumps(result,ensure_ascii=False))
        return 0
    except Exception:
        print('目录操作未完成；请核对专用数据库、当前修订号和审计记录。',file=sys.stderr)
        return 1
    finally:
        if store is not None: store.close()


if __name__=='__main__':
    raise SystemExit(main())
