"""HR-03 r02 regressions: route caps, H observability, graph cap, code hash."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from aika.hybrid_eval.exports import PUBLIC_INSTRUCTIONS
from aika.hybrid_runtime import RUNTIME_VERSION, runtime_code_sha256
from aika.hybrid_runtime.corpus import SourceGraph, digest, page_id
from aika.hybrid_runtime.runner import Budget, VARIANT_MAX_CALLS, VARIANTS, run


TASK = {'request_id':'opaque-r02','question':'甲公司液冷供应链','task_instructions':PUBLIC_INSTRUCTIONS}
PDF = digest('r02 fixture pdf')
TEXT = '甲公司液冷供应链原文'


def page():
    return {'chunk_id':page_id(PDF,1,TEXT),'text':TEXT,'text_sha256':digest(TEXT),
            'pdf_sha256':PDF,'physical_page':1,'report_id':'r02-fixture'}


class Store:
    def __init__(self, pages): self.pages = pages
    def get(self, cid): return self.pages[cid]


class Port:
    identity = {'backend':'r02-fixture'}
    def __init__(self, log): self.log = log
    def search(self, query, limit):
        self.log.append(('search',query))
        return [{'chunk_id':PAGE['chunk_id'],'score':1.0}]
    def generate(self, query):
        self.log.append(('generate',query))
        return {'text':'假想扩展','usage':{'completion_tokens':7}}


PAGE = page()
PAGES = {PAGE['chunk_id']:PAGE}


def factories(log):
    return {ch: (lambda ch=ch: Port(log)) for ch in ('B','V','H','G')}


class R02Tests(unittest.TestCase):
    def test_variant_cap_table_matches_routes(self):
        self.assertEqual(VARIANT_MAX_CALLS, {'HR_B':1,'HR_V':1,'HR_BV':2,'HR_BVH':4,'HR_BVG':3,'HR_FULL':5})
        self.assertEqual(set(VARIANT_MAX_CALLS), set(VARIANTS))

    def test_trace_records_and_applies_effective_variant_cap(self):
        for variant, cap in VARIANT_MAX_CALLS.items():
            with self.subTest(variant=variant):
                log = []
                result = run(TASK, variant, factories(log), Store(PAGES), Budget(max_calls=99))
                self.assertEqual(result['status'], 'ok')
                self.assertEqual(result['variant_max_calls'], cap)
                self.assertEqual(result['effective_max_calls'], cap)
                self.assertEqual(result['total_calls'], cap)
                self.assertLessEqual(result['total_calls'], cap)

    def test_h_success_usage_is_recorded_in_call(self):
        log = []
        result = run(TASK, 'HR_BVH', factories(log), Store(PAGES))
        h = [c for c in result['calls'] if c['channel'] == 'H'][0]
        self.assertEqual(h['status'], 'completed')
        self.assertEqual(h['usage'], {'completion_tokens':7})
        self.assertEqual(h['model_metadata']['usage'], {'completion_tokens':7})
        self.assertEqual(result['hypothetical_passage']['text'], '假想扩展')

    def test_h_failure_metadata_is_recorded_in_call(self):
        class FailingH:
            def __init__(self):
                self.last_metadata = {'reservation':1,'status':'failed','error_type':'HTTPError','http_status':401,'usage':None}
            def generate(self, query):
                raise RuntimeError('r02 fixture failure')
        ports = factories([])
        ports['H'] = FailingH
        result = run(TASK, 'HR_BVH', ports, Store(PAGES))
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['evidence'], [])
        h = [c for c in result['calls'] if c['channel'] == 'H'][0]
        self.assertEqual(h['status'], 'failed')
        self.assertEqual(h['model_metadata']['http_status'], 401)
        self.assertEqual(h['model_metadata']['status'], 'failed')

    def test_graph_records_expansion_cap_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'g.sqlite'
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE edges(edge_id INTEGER PRIMARY KEY,body TEXT NOT NULL)')
            for i in range(600):
                edge = {'head':'甲公司','tail':'邻居%03d' % i,'relation':'r','time_key':'annual:2025',
                        'chunk_id':PAGE['chunk_id'],'properties':{'relation_id':'r%03d' % i},
                        'source_semantics_status':'automatic_not_human_verified'}
                db.execute('INSERT INTO edges(body) VALUES(?)', (json.dumps(edge),))
            db.commit(); db.close()
            graph = SourceGraph(path)
            graph.search('甲公司', 20)
            self.assertEqual(graph.last_usage['expansion_cap'], 500)
            self.assertTrue(graph.last_usage['cap_reached'])
            self.assertLessEqual(graph.last_usage['expanded_edges'], 500)

    def test_runtime_code_hash_is_stable_and_in_trace(self):
        self.assertEqual(RUNTIME_VERSION, 'hr03_v2')
        first = runtime_code_sha256()
        self.assertEqual(first, runtime_code_sha256())
        self.assertEqual(len(first), 64)
        int(first, 16)
        result = run(TASK, 'HR_B', factories([]), Store(PAGES))
        self.assertEqual(result['runtime_code_sha256'], first)
        self.assertEqual(result['runtime_version'], 'hr03_v2')


if __name__ == '__main__':
    unittest.main()
