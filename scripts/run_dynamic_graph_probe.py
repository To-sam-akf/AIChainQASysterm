#!/usr/bin/env python3
"""Bounded opt-in model probe; --help and default preview make no service calls."""
import argparse
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import uuid4


def main():
    parser=argparse.ArgumentParser(description='动态图谱隔离模型探针；真实模型调用须单独授权')
    parser.add_argument('--corpus',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--max-calls',required=True,type=int)
    parser.add_argument('--max-input-characters',required=True,type=int)
    parser.add_argument('--max-output-tokens',required=True,type=int)
    parser.add_argument('--context-window',required=True,type=int)
    parser.add_argument('--run',action='store_true',help='实际执行；仅在模型额度与专用测试库已获授权后使用')
    args=parser.parse_args()
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from aika.eval.dynamic_graph import load_corpus,content_hash
    from aika.dynamic_graph_budget import GraphCallLimits
    corpus=load_corpus(args.corpus)
    if min(args.max_calls,args.max_input_characters,args.max_output_tokens,args.context_window)<=0:
        parser.error('all caps must be positive')
    preview=dict(corpus_hash=content_hash(corpus),sample_count=len(corpus['samples']),max_calls=args.max_calls,
        max_input_characters=args.max_input_characters,max_output_tokens=args.max_output_tokens,context_window=args.context_window)
    from aika.dynamic_graph_extraction import extraction_request,ExtractionBatch
    from aika.dynamic_graph_models import GraphTaskIdentity
    messages=[extraction_request(GraphTaskIdentity(document_id=sample['document_id'],document_version=sample['version'],extractor_version='dynamic-graph-v3'),ExtractionBatch.model_validate(chunk))
              for sample in corpus['samples'] for chunk in sample['chunks']]
    preview['required_chunk_calls']=len(messages)
    preview['estimated_input_characters']=sum(len(json.dumps(batch,ensure_ascii=False,sort_keys=True,separators=(',',':'))) for batch in messages)
    preview['max_request_utf8_bytes']=max((len(json.dumps(batch,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()) for batch in messages),default=0)
    if not args.run:
        print(json.dumps(dict(preview,mode='preview_no_requests')));return
    # Test URL must be supplied before dotenv is read; never fall back to DATABASE_URL.
    database_url=os.environ.get('TEST_DATABASE_URL','')
    parsed=urlsplit(database_url)
    if (parsed.scheme not in ('postgresql','postgres') or parsed.hostname not in ('127.0.0.1','localhost','::1')
        or not parsed.path.startswith('/aika_test_') or parsed.query or parsed.fragment):
        parser.error('require explicit dedicated local TEST_DATABASE_URL without URL options')
    if args.output.exists():parser.error('output directory exists; refusing history overwrite')
    from aika.llm_client import OpenAICompatibleClient
    from aika.dynamic_graph_probe import probe_sample
    from aika.dynamic_graph_store import DynamicGraphStore
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    from hashlib import sha256
    client=OpenAICompatibleClient(max_retries=1,request_attempt_limit=1)
    client.max_tokens=args.max_output_tokens
    limits=GraphCallLimits(model_identity=sha256((client.base_url+'\n'+client.model).encode()).hexdigest(),
        max_calls=args.max_calls,max_input_characters=args.max_input_characters,max_output_tokens=args.max_output_tokens,
        context_window=args.context_window)
    args.output.mkdir()
    (args.output/'manifest.json').write_text(json.dumps(dict(preview,model=client.model),ensure_ascii=False,indent=2)+'\n')
    schema='dg_probe_'+uuid4().hex
    with psycopg.connect(database_url,autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    root=Path(__file__).resolve().parents[1]
    with ConnectionPool(database_url,min_size=1,max_size=4,open=True,kwargs={'row_factory':dict_row,'options':f'-csearch_path={schema}'}) as pool:
        with pool.connection() as c:
            c.execute((root/'db/migrations/002_dynamic_knowledge.sql').read_text())
            c.execute("CREATE TABLE rag_chunks(chunk_id text PRIMARY KEY,report_id text,kind text,page text,text text)")
            c.execute((root/'db/migrations/003_dynamic_graph.sql').read_text())
        spent={'calls':0,'characters':0}
        def provider(messages,_tokens):
            count=len(json.dumps(messages,ensure_ascii=False,sort_keys=True,separators=(',',':')))
            if spent['calls']>=args.max_calls or spent['characters']+count>args.max_input_characters:
                raise ValueError('global probe budget exhausted')
            spent['calls']+=1;spent['characters']+=count
            # Persist whole-run reservation before the physical request as well.
            (args.output/'physical_reservations.json').write_text(json.dumps(spent)+'\n')
            result=client.chat_messages(messages=messages,temperature=0,thinking_enabled=False)
            if result.finish_reason!='stop':raise ValueError('incomplete provider output')
            return result.content,result.usage
        outcomes=[]
        for sample in corpus['samples']:
            try:
                row=probe_sample(DynamicGraphStore(pool),sample,provider=provider,limits=limits)
            except Exception:
                row=dict(sample_id=sample['sample_id'],status='failed',error_code='probe_failed',total_tokens=None)
            outcomes.append(row)
            (args.output/'outcomes.json').write_text(json.dumps(dict(preview,schema=schema,samples=outcomes),ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(dict(status='probe_finished',output=str(args.output),physical_calls=spent['calls'])))


if __name__=='__main__':main()
