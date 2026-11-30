"""Budget, credential isolation and configurable graph boundaries (offline)."""
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from aika.hybrid_runtime.corpus import SourceGraph
from aika.hybrid_runtime.development import DeepSeekSettings, DevelopmentHyDE, StageBudget


class DevelopmentTests(unittest.TestCase):
    def test_explicit_env_mapping_normalizes_only_official_origins(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'env'
            for suffix in ('', '/v1', '/anthropic'):
                p.write_text('LLM_API_KEY="fixture-secret"\nLLM_BASE_URL=https://api.deepseek.com'+suffix+'\nLLM_MODEL=ignored-app-alias\n')
                settings = DeepSeekSettings.from_dotenv(p)
                self.assertEqual(settings.base, 'https://api.deepseek.com')
                self.assertEqual(settings.model, 'deepseek-v4-pro')
                self.assertNotIn('fixture-secret', repr(settings))
            p.write_text('LLM_API_KEY=fixture-secret\nLLM_BASE_URL=https://untrusted.invalid\n')
            with self.assertRaises(ValueError):
                DeepSeekSettings.from_dotenv(p)

    def test_budget_survives_reopen_and_forbids_retry_and_extra_call(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'ledger'
            b = StageBudget(p, max_requests=1)
            r = b.reserve('job', 200, 512)
            b.finish(r, {'status': 'failed', 'actual_billed_usd': None})
            reopened = StageBudget(p, max_requests=1)
            for job in ('job', 'other'):
                with self.assertRaises(ValueError):
                    reopened.reserve(job, 200, 512)
            rows = [json.loads(s) for s in p.read_text().splitlines()]
            self.assertEqual(sum(x['event'] == 'reserved' for x in rows), 1)

    def test_cost_and_report_threshold_refuse_before_http(self):
        with tempfile.TemporaryDirectory() as folder:
            for i, options in enumerate(({'cap_usd': 0.0001, 'report_usd': 0.00005},
                                         {'cap_usd': 1, 'report_usd': 0.001})):
                with self.assertRaises(ValueError):
                    StageBudget(Path(folder)/str(i), **options).reserve('job', 4096, 512)
            with self.assertRaises(ValueError):
                StageBudget(Path(folder)/'oversize').reserve('job', 4097, 512)

    def test_success_records_real_usage_and_bounded_payload(self):
        result = {'model': 'deepseek-v4-pro', 'usage': {'prompt_tokens': 100, 'completion_tokens': 20, 'total_tokens': 120},
                  'choices': [{'finish_reason': 'stop', 'message': {'content': '假想检索段'}}]}
        with tempfile.TemporaryDirectory() as folder:
            budget = StageBudget(Path(folder)/'ledger')
            h = DevelopmentHyDE(DeepSeekSettings('fixture-secret'), budget)
            h.job_id = 'job'
            def response(request, timeout):
                payload = json.loads(request.data)
                self.assertEqual(payload['max_tokens'], 512)
                self.assertEqual(payload['thinking'], {'type': 'disabled'})
                self.assertEqual(timeout, 45)
                return io.BytesIO(json.dumps(result).encode())
            with patch('urllib.request.urlopen', side_effect=response) as call:
                self.assertEqual(h.generate('公开问题')['text'], '假想检索段')
                call.assert_called_once()
            self.assertEqual(h.last_usage['total_tokens'], 120)
            self.assertIsNone(h.last_metadata['actual_billed_usd'])
            self.assertNotIn('fixture-secret', budget.path.read_text())

    def test_unknown_usage_retains_attempt_and_does_not_echo_exception(self):
        with tempfile.TemporaryDirectory() as folder:
            b = StageBudget(Path(folder)/'ledger', max_requests=1)
            h = DevelopmentHyDE(DeepSeekSettings('fixture-secret'), b)
            h.job_id = 'job'
            with patch('urllib.request.urlopen', side_effect=OSError('echo fixture-secret')):
                with self.assertRaises(RuntimeError) as error:
                    h.generate('公开问题')
            self.assertNotIn('fixture-secret', str(error.exception))
            self.assertNotIn('fixture-secret', b.path.read_text())
            self.assertEqual(h.last_metadata['status'], 'failed')
            with self.assertRaises(ValueError):
                b.reserve('second', 100, 512)

    def test_graph_cap_is_configurable_without_changing_default(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'graph.sqlite'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE edges(edge_id INTEGER PRIMARY KEY,body TEXT NOT NULL)')
                for i in range(2100):
                    db.execute('INSERT INTO edges(body) VALUES(?)', (json.dumps({'head': '甲公司', 'tail': '产品'+str(i),
                        'relation': 'HAS_PRODUCT', 'time_key': '2025', 'chunk_id': str(i),
                        'properties': {'relation_id': str(i)},
                        'source_semantics_status': 'automatic_not_human_verified'}),))
            for cap in (500, 2000):
                g = SourceGraph(path, max_expansions=cap)
                g.search('甲公司', 20)
                self.assertEqual(g.last_usage['expanded_edges'], cap)
                self.assertTrue(g.last_usage['cap_reached'])
                self.assertEqual(g.identity['max_hops'], 2)


if __name__ == '__main__':
    unittest.main()
