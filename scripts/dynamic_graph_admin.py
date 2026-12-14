#!/usr/bin/env python3
"""Explicit graph schema/GC maintenance; --help initializes no services."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser(description='动态图谱专用库维护；数据库写入须按项目授权规则执行')
    parser.add_argument('action',choices=('init-constraints','collect-obsolete'))
    parser.add_argument('--limit',type=int,default=20)
    args=parser.parse_args()
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from aika.llm_client import load_dotenv
    load_dotenv()
    from neo4j import GraphDatabase
    from aika.dynamic_graph_projection import Neo4jDynamicWriter
    names=('URI','USER','PASSWORD','DATABASE')
    values={name:os.environ.get('KNOWLEDGE_GRAPH_NEO4J_'+name,'') for name in names}
    namespace=os.environ.get('KNOWLEDGE_GRAPH_NAMESPACE','')
    if not namespace or not all(values.values()):
        parser.error('需要完整的独立动态图谱写库配置')
    if not 1 <= args.limit <= 100:
        parser.error('limit必须在1到100之间')
    driver=GraphDatabase.driver(values['URI'],auth=(values['USER'],values['PASSWORD']))
    store=None
    try:
        writer=Neo4jDynamicWriter(driver,database=values['DATABASE'],namespace=namespace)
        if args.action=='init-constraints':
            writer.create_constraints()
            print(json.dumps({'status':'constraints_initialized'}))
        else:
            from aika.postgres_retrieval import PostgresRetrievalStore
            from aika.dynamic_graph_store import DynamicGraphStore
            store=PostgresRetrievalStore(require_semantic=False)
            result=DynamicGraphStore(store.pool).collect_obsolete(writer,limit=args.limit)
            print(json.dumps({'status':'collected','count':len(result)}))
        return 0
    except Exception:
        print('动态图谱维护失败；请核对专用库权限、迁移和服务状态。',file=sys.stderr)
        return 1
    finally:
        driver.close()
        if store is not None:
            store.close()


if __name__=='__main__':
    raise SystemExit(main())
