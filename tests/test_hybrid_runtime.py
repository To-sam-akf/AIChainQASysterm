"""HR03 route/privacy/resource/source contracts; no remote services in these tests."""
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

from aika.hybrid_eval.exports import PUBLIC_INSTRUCTIONS
from aika.hybrid_runtime.corpus import BM25,PageStore,SourceGraph,digest,page_id,tokens
from aika.hybrid_runtime.runner import Budget,VARIANTS,ranked,rrf,run


TASK = {'request_id':'opaque-test','question':'甲公司液冷','task_instructions':PUBLIC_INSTRUCTIONS}


def page(text='甲公司液冷原文',number=1):
    pdf = digest('fixture pdf bytes')
    return {'chunk_id':page_id(pdf,number,text),'text':text,'text_sha256':digest(text),
            'pdf_sha256':pdf,'physical_page':number,'report_id':'fixture-only'}


class Store:
    def __init__(self,pages):
        self.pages = {p['chunk_id']:p for p in pages}

    def get(self,cid):
        return self.pages[cid]


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.p = page()
        self.q = page('乙原文',2)
        self.log = []

    def ports(self,results=None):
        log = self.log
        cid = self.p['chunk_id']
        class Search:
            def __init__(self,ch):
                self.ch = ch
                log.append(('factory',ch))
            def search(self,query,limit):
                log.append((self.ch,query))
                return results if results is not None else [{'chunk_id':cid,'score':1.0}]
            def generate(self,query):
                log.append(('H',query))
                return {'text':'假想液冷资料','usage':{'completion_tokens':7}}
        return {ch:lambda ch=ch:Search(ch) for ch in ('B','V','H','G')}

    def execute(self,variant='HR_FULL',budget=None,ports=None,store=None,task=None):
        return run(task or TASK,variant,ports or self.ports(),store or Store([self.p,self.q]),budget)

    def test_all_six_routes_use_exact_enabled_ports(self):
        for variant,enabled in VARIANTS.items():
            with self.subTest(variant=variant):
                self.log = []
                result = self.execute(variant)
                self.assertEqual(result['status'],'ok')
                self.assertEqual({c[1] for c in self.log if c[0]=='factory'},set(enabled))
                self.assertEqual(result['total_calls'],len(enabled)+('H' in enabled))

    def test_disabled_ports_are_not_even_looked_up(self):
        class Forbidden(dict):
            def __getitem__(self,key):
                if key in ('H','G'):
                    raise AssertionError('disabled cache/service access')
                return super().__getitem__(key)
        self.assertEqual(self.execute('HR_BV',ports=Forbidden(self.ports()))['status'],'ok')

    def test_hyde_changes_only_vector_queries(self):
        result = self.execute()
        self.assertEqual([q for ch,q in self.log if ch in ('B','G')],[TASK['question']]*2)
        self.assertEqual([q for ch,q in self.log if ch=='V'],[TASK['question'],'假想液冷资料'])
        self.assertNotIn('假想',json.dumps(result['evidence'],ensure_ascii=False))
        self.assertEqual(result['vector_fusion']['output'][0]['score'],2/61)
        self.assertEqual(result['fusion'][0]['score'],3/61)

    def test_private_fields_and_filters_are_rejected_before_services(self):
        for key in ('case_id','group_id','gold','filters','anchors','paths','judgments','source_report_id','category'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.execute(task={**TASK,key:{}})
        self.assertEqual(self.log,[])

    def test_per_case_instruction_injection_rejected(self):
        with self.assertRaises(ValueError):
            self.execute(task={**TASK,'task_instructions':'gold answer = ...'})

    def test_two_requests_do_not_reuse_hyde_or_query_cache(self):
        self.execute()
        self.execute(task={**TASK,'question':'另一公司光模块'})
        self.assertEqual([q for ch,q in self.log if ch=='H'],[TASK['question'],'另一公司光模块'])

    def test_unknown_variant_rejected_before_factory(self):
        with self.assertRaises(ValueError):
            self.execute('invented')
        self.assertEqual(self.log,[])

    def test_invalid_budget_rejected_before_factory(self):
        for budget in [Budget(final_k=0),Budget(candidate_depth=1),Budget(context_bytes=-1),Budget(context_bytes=1),Budget(wall_seconds=float('nan')),Budget(max_calls=True)]:
            with self.subTest(budget=budget),self.assertRaises(ValueError):
                self.execute(budget=budget)
        self.assertEqual(self.log,[])

    def test_query_budget_rejected_before_factory(self):
        with self.assertRaises(ValueError):
            self.execute(budget=Budget(query_bytes=2))
        self.assertEqual(self.log,[])

    def test_calls_reserved_and_stopped_at_cap(self):
        result = self.execute(budget=Budget(max_calls=2))
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['total_calls'],2)
        self.assertEqual([x[1] for x in self.log if x[0]=='factory'],['B','V'])
        self.assertEqual(result['evidence'],[])

    def test_failure_not_empty_success(self):
        def broken():
            raise RuntimeError('fixture failure')
        result = self.execute('HR_B',ports={'B':broken})
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['calls'][0]['status'],'failed')
        self.assertEqual(result['total_calls'],1)

    def test_soft_wall_timeout_is_explicit(self):
        class Slow:
            def search(self,*args):
                time.sleep(0.005)
                return []
        result = self.execute('HR_B',ports={'B':Slow},budget=Budget(wall_seconds=0.001))
        self.assertEqual(result['status'],'timeout')

    def test_empty_backend_results(self):
        self.assertEqual(self.execute('HR_B',ports=self.ports([]))['status'],'empty')

    def test_unknown_chunk_fails_source_expansion(self):
        result = self.execute('HR_B',ports=self.ports([{'chunk_id':'missing','score':1}]))
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['evidence'],[])

    def test_tampered_source_fails(self):
        corrupt = {**self.p,'text':'unrelated replacement'}
        self.assertEqual(self.execute('HR_B',store=Store([corrupt]))['status'],'failed')

    def test_whole_page_budget_skip_does_not_truncate_or_stop_search(self):
        large = page('长'*4000)
        rows = [{'chunk_id':large['chunk_id'],'score':2},{'chunk_id':self.q['chunk_id'],'score':1}]
        result = self.execute('HR_B',budget=Budget(context_bytes=1000),ports=self.ports(rows),store=Store([large,self.q]))
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['evidence'],[self.q])
        self.assertEqual(result['skipped'][0]['chunk_id'],large['chunk_id'])
        self.assertEqual(result['context_bytes'],len(json.dumps([self.q],ensure_ascii=False,separators=(',',':')).encode()))

    def test_duplicate_candidates_cannot_gain_credit(self):
        rows = [{'chunk_id':self.p['chunk_id'],'score':2}]*3
        result = self.execute('HR_B',ports=self.ports(rows))
        self.assertEqual(len(result['evidence']),1)
        self.assertEqual(result['fusion'][0]['score'],1/61)
        self.assertEqual(result['calls'][0]['raw_candidate_count'],3)

    def test_candidate_depth_enforced(self):
        rows = [{'chunk_id':self.p['chunk_id'],'score':2},{'chunk_id':self.q['chunk_id'],'score':1}]
        result = self.execute('HR_B',ports=self.ports(rows),budget=Budget(final_k=1,candidate_depth=1))
        self.assertEqual(len(result['calls'][0]['candidates']),1)

    def test_invalid_backend_score_fails_explicitly(self):
        result = self.execute('HR_B',ports=self.ports([{'chunk_id':self.p['chunk_id'],'score':float('nan')}]))
        self.assertEqual(result['status'],'failed')

    def test_oversize_hyde_stops_before_second_vector_call(self):
        ports = self.ports()
        class H:
            def generate(self,q):
                return {'text':'a'*4097}
        ports['H'] = H
        result = self.execute('HR_BVH',ports=ports)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(sum(c['channel']=='V' for c in result['calls']),1)

    def test_nested_rrf_uses_ranks_not_raw_score_scales(self):
        a,b = self.p['chunk_id'],self.q['chunk_id']
        result = rrf({'B':[{'chunk_id':a,'score':1e9},{'chunk_id':b,'score':1}],
                      'V':[{'chunk_id':b,'score':0.1}]})
        self.assertEqual(result[0]['chunk_id'],b)


class SourceTests(unittest.TestCase):
    def make_db(self,root):
        path = Path(root)/'source.sqlite'
        db = sqlite3.connect(path)
        db.executescript('CREATE TABLE pages(chunk_id TEXT PRIMARY KEY,body TEXT,length INTEGER);CREATE TABLE postings(term TEXT,chunk_id TEXT,tf INTEGER);CREATE TABLE edges(edge_id INTEGER PRIMARY KEY,body TEXT);')
        p = page()
        db.execute('INSERT INTO pages VALUES(?,?,?)',(p['chunk_id'],json.dumps(p),4))
        db.executemany('INSERT INTO postings VALUES(?,?,?)',[(t,p['chunk_id'],1) for t in set(tokens(p['text']))])
        for n,(head,tail,year) in enumerate([('甲公司','冷板','annual:2025'),('冷板','介质','annual:2025'),('冷板','另一年产品','annual:2024')]):
            edge = {'head':head,'tail':tail,'relation':'fixture_relation','time_key':year,'chunk_id':p['chunk_id'],
                    'properties':{'relation_id':str(n)},'source_semantics_status':'automatic_not_human_verified'}
            db.execute('INSERT INTO edges(body) VALUES(?)',(json.dumps(edge),))
        db.commit();db.close()
        return path,p

    def test_actual_bm25_lexical_match_and_no_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,p = self.make_db(tmp)
            backend = BM25(path)
            self.assertEqual(backend.search('液冷',1)[0]['chunk_id'],p['chunk_id'])
            self.assertEqual(backend.search('absentword',1),[])

    def test_source_store_checks_content_address_and_is_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,p = self.make_db(tmp)
            store = PageStore(path)
            self.assertEqual(store.get(p['chunk_id']),p)
            with self.assertRaises(sqlite3.OperationalError):
                store.db.execute('DELETE FROM pages')
            with self.assertRaises(ValueError):
                store.get('nonexistent')

    def test_source_identity_tampering_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,p = self.make_db(tmp)
            p['physical_page'] = 99
            db = sqlite3.connect(path)
            db.execute('UPDATE pages SET body=?',(json.dumps(p),));db.commit();db.close()
            with self.assertRaises(ValueError):
                PageStore(path).get(p['chunk_id'])

    def test_graph_two_hops_do_not_cross_time_and_preserve_source_direction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,p = self.make_db(tmp)
            edges = SourceGraph(path).search('甲公司',10)[0]['edges']
            self.assertTrue(any(e['edge_path']==['0','1'] for e in edges))
            self.assertFalse(any(e['edge_id']=='2' for e in edges))
            self.assertEqual(edges[0]['head'],'甲公司')
            self.assertEqual(edges[0]['tail'],'冷板')

    def test_graph_no_seed_returns_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,p = self.make_db(tmp)
            self.assertEqual(SourceGraph(path).search('完全不相关',10),[])

    def test_vector_wrong_model_and_dimension_refuse_before_backend(self):
        from aika.hybrid_runtime.providers import VectorSearch
        for dimension,model in [(2048,'BAAI/bge-small-zh-v1.5'),(512,'wrong-model')]:
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/'manifest.json'
                path.write_text(json.dumps({'dimension':dimension,'model':model}))
                with patch.dict('sys.modules',{'numpy':object()}),self.assertRaises(ValueError):
                    VectorSearch('nonexistent',path,'nonexistent','nonexistent')

    def test_global_hyde_cap_survives_new_provider_and_never_calls_http(self):
        from aika.hybrid_runtime.providers import HyDE
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp)/'ledger.jsonl'
            ledger.write_text('{}\n{}\n')
            with patch.dict('os.environ',{'ANTHROPIC_API_KEY':'fake-not-real','ANTHROPIC_BASE_URL':'https://api.deepseek.com','ANTHROPIC_MODEL':'deepseek-v4-pro'}),patch('urllib.request.urlopen') as http:
                with self.assertRaises(ValueError):
                    HyDE(ledger).generate('液冷')
                http.assert_not_called()

    def test_official_anthropic_origin_maps_to_openai_protocol_without_secret_output(self):
        from aika.hybrid_runtime.providers import HyDE
        import io
        response = {'choices':[{'message':{'content':'假想资料'},'finish_reason':'stop'}],
                    'model':'fixture-model','usage':{'prompt_tokens':30,'completion_tokens':4}}
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp)/'ledger.jsonl'
            with patch.dict('os.environ',{'ANTHROPIC_API_KEY':'fake-secret-must-not-persist','ANTHROPIC_BASE_URL':'https://api.deepseek.com/anthropic','ANTHROPIC_MODEL':'deepseek-v4-pro'}),patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(response).encode())) as http:
                result = HyDE(ledger).generate('液冷')
                request = http.call_args.args[0]
                self.assertEqual(request.full_url,'https://api.deepseek.com/chat/completions')
                payload = json.loads(request.data)
                self.assertEqual(payload['max_tokens'],192)
                self.assertEqual(payload['thinking'],{'type':'disabled'})
                self.assertIsNone(result['actual_billed_usd'])
                self.assertNotIn('fake-secret',ledger.read_text())

    def test_hyde_http_failure_is_reserved_once_and_not_retried(self):
        from aika.hybrid_runtime.providers import HyDE
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp)/'ledger.jsonl'
            with patch.dict('os.environ',{'ANTHROPIC_API_KEY':'fake','ANTHROPIC_BASE_URL':'https://api.deepseek.com','ANTHROPIC_MODEL':'deepseek-v4-pro'}),patch('urllib.request.urlopen',side_effect=TimeoutError('fixture')) as http:
                with self.assertRaises(TimeoutError):
                    HyDE(ledger).generate('液冷')
                self.assertEqual(http.call_count,1)
                self.assertEqual(len(ledger.read_text().splitlines()),1)
                failure = json.loads(ledger.with_name('hyde-response-1.json').read_text())
                self.assertEqual(failure['status'],'failed')
                self.assertIsNone(failure['usage'])

    def test_no_gold_imports_in_retrieval_or_builders(self):
        root = Path(__file__).resolve().parents[1]/'aika/hybrid_runtime'
        for name in ('corpus.py','providers.py','runner.py','__main__.py'):
            text = (root/name).read_text()
            for forbidden in ('cases.private','tasks.private-map','bound-v1','from .binding','source_annotation'):
                self.assertNotIn(forbidden,text,name)


if __name__ == '__main__':
    unittest.main()
