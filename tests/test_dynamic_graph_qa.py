from unittest.mock import Mock

from aika.cypher_generator import GeneratedCypher
from aika.question_planner import QuestionPlan
from aika.qa_retrieval import query_graph
from aika.professional_qa import cards_from_graph_records
from aika.retrieval_errors import RetrievalFailure


def plan():
    return QuestionPlan(question='甲公司的产品', answer_type='company_profile', companies=['甲公司'])


def test_dynamic_relation_enters_existing_card_flow_with_original_reference(monkeypatch):
    monkeypatch.setattr('aika.qa_retrieval.search_csv_graph', lambda *_args, **_kwargs: [])
    reader=Mock()
    reader.search.return_value=[dict(subject='甲公司',object='乙产品',predicate='HAS_PRODUCT',polarity='supports',
        text='甲公司生产乙产品',source_title='公告',document_id='doc',document_version=1,
        ref_id='knowledge:doc:1:0',chunk_id='knowledge:doc:1:0')]
    rows=query_graph(Mock(),plan(),[],csv_graph=Mock(),graph_backend='csv',graph_client=None,
                     graph_limit=20,dynamic_graph_query=reader)
    cards=cards_from_graph_records(rows,plan())
    assert cards[0].document_id=='doc'
    assert cards[0].semantic_ref_id=='knowledge:doc:1:0'
    assert cards[0].evidence=='甲公司生产乙产品'


def test_dynamic_fault_keeps_static_evidence_and_exposes_gap(monkeypatch):
    monkeypatch.setattr('aika.qa_retrieval.search_csv_graph', lambda *_args, **_kwargs: [{'source':'static'}])
    reader=Mock()
    reader.search.side_effect=RetrievalFailure('service_unavailable','dynamic_graph')
    errors=[]
    rows=query_graph(Mock(),plan(),errors,csv_graph=Mock(),graph_backend='csv',graph_client=None,
                     graph_limit=20,dynamic_graph_query=reader)
    assert rows==[{'source':'static'}]
    assert 'service_unavailable' in errors[0]
