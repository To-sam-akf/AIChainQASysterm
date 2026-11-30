from aika.agents.planner import TaskPlanner
from aika.qa_engine import QAEngine
from aika.question_planner import heuristic_plan_question
from tests.test_centralized_multi_agent import SingleRagIndex
from types import SimpleNamespace
from aika.agents.coverage import has_risk_evidence


def test_investment_question_requests_risk_coverage_but_factual_question_does_not():
    planner = TaskPlanner()
    investment = heuristic_plan_question("英维克能否受益液冷发展？")
    factual = heuristic_plan_question("英维克有哪些液冷产品？")
    assert "risk_evidence" in planner.plan(investment.question, investment).required_coverage
    assert "risk_evidence" not in planner.plan(factual.question, factual).required_coverage


def test_missing_risk_triggers_bounded_supplement_in_real_agent_pipeline():
    class RecordingIndex(SingleRagIndex):
        def __init__(self):
            self.queries = []

        def search(self, question, **kwargs):
            self.queries.append(question)
            return super().search(question, **kwargs)

    index = RecordingIndex()
    engine = QAEngine(rag_index=index, llm_client=None, enable_hyde=False)
    result = engine.answer_question("浪潮信息能否受益AI服务器？")
    coverage = result["diagnostics"]["agent_coverage"]
    assert "risk_evidence" in coverage["required"]
    assert any("风险" in query or "反证" in query for query in index.queries[1:])
    assert coverage["retrieval_round"] <= coverage["max_retrieval_rounds"]
    assert "risk_evidence" in coverage["missing"]


def test_another_companys_risk_does_not_fill_the_gap():
    plan = heuristic_plan_question("英维克能否受益液冷发展？")
    unrelated = SimpleNamespace(company="其他公司", text="存在竞争风险", snippet="", title="")
    state = SimpleNamespace(graph_records=[], research_hits=[], semantic_hits=[], rag_hits=[unrelated])
    assert not has_risk_evidence(state, plan)
    state.rag_hits.append(SimpleNamespace(company="英维克", text="订单不及预期风险", snippet="", title=""))
    assert has_risk_evidence(state, plan)
