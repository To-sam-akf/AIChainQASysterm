"""Compatibility and dependency boundaries of extracted QA capabilities."""
import subprocess
import sys

from aika.qa_engine import QAEngine
from aika.question_planner import heuristic_plan_question


def test_capabilities_import_without_engine_or_service_assembly():
    result = subprocess.run([sys.executable, '-c', '''
import sys
from aika import qa_context, qa_retrieval, qa_generation, qa_answer_graph
assert 'aika.qa_engine' not in sys.modules
assert 'aika.qa_services' not in sys.modules
'''], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_hyde_compatibility_import_is_same_codec_type():
    from aika.qa_engine import HydeQuery as OldHydeQuery
    from aika.qa_retrieval import HydeQuery
    from aika.research_results import encode_result, decode_result
    assert OldHydeQuery is HydeQuery
    query = OldHydeQuery(enabled=True, source='llm', query_mode='hybrid', hypothetical_answer='液冷', retrieval_query='液冷产品')
    assert type(decode_result(encode_result(query))) is HydeQuery
    assert decode_result(encode_result(query)) == query


def test_retrieval_uses_replaced_client_and_current_limits():
    class Index:
        def __init__(self): self.calls = []
        def search(self, query, **kwargs):
            self.calls.append((query, kwargs))
            return []
    original, replacement = Index(), Index()
    engine = QAEngine(mode='demo', rag_index=original)
    plan = heuristic_plan_question('浪潮信息有哪些AI服务器产品？')
    engine.search_rag('first', plan, [])
    engine.rag_index = replacement
    engine.rag_top_k = 27
    engine._search_rag('second', plan, [])
    assert len(original.calls) == len(replacement.calls) == 1
    assert replacement.calls[0][0].startswith('second')
    assert replacement.calls[0][1]['top_k'] == 27
