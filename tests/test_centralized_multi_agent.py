import json
import threading
import time

from aika.frontend_data import LocalKnowledgeGraph
from aika.llm_client import ChatTextResult
from aika.qa_engine import QAEngine
from aika.rag_index import RagHit
from aika.research_claims import ResearchHit


from tests.support.centralized import ConcurrencyProbe, SingleRagIndex, SlowGraphClient, StructuredMultiAgentLLM


class SlowRagIndex:
    def __init__(self, probe: ConcurrencyProbe) -> None:
        self.probe = probe

    def search(self, question, *, top_k, filters):
        del question, top_k, filters
        self.probe.run()
        return []


class SlowResearchMemory:
    def __init__(self, probe: ConcurrencyProbe) -> None:
        self.probe = probe

    def search(self, question, plan, *, limit):
        del question, plan, limit
        self.probe.run()
        return []


def test_centralized_runner_executes_three_retrievers_concurrently() -> None:
    probe = ConcurrencyProbe()
    engine = QAEngine(data_version="offline-fixture-v1", mode="demo",
        graph_client=SlowGraphClient(probe),
        rag_index=SlowRagIndex(probe),
        research_memory=SlowResearchMemory(probe),
        llm_client=None,
    )

    result = engine.answer_question("浪潮信息有哪些AI服务器产品？")

    assert probe.peak >= 3
    assert result["diagnostics"]["multi_agent"]["peak_concurrency"] >= 3
    assert result["diagnostics"]["multi_agent"]["rounds"][0]["elapsed_ms"] < 300
    assert result["evidence_cards"][0]["candidate_ids"]
    assert result["evidence_cards"][0]["retrieval_agent"] == "graph"


def test_supervisor_dynamically_selects_agent_and_summary_keeps_original_evidence() -> None:
    engine = QAEngine(data_version="offline-fixture-v1",
        rag_index=SingleRagIndex(),
        llm_client=StructuredMultiAgentLLM(),
        multi_agent_max_llm_calls=12,
    )

    result = engine.answer_question("浪潮信息有哪些AI服务器产品？")

    assignments = result["diagnostics"]["multi_agent"]["rounds"][0]["assignments"]
    assert [item["agent_type"] for item in assignments] == ["rag"]
    assert result["evidence_cards"][0]["evidence"] == "浪潮信息布局AI服务器。"
    assert result["evidence_cards"][0]["candidate_ids"]
    assert result["evidence_cards"][0]["retrieval_agent"] == "rag"
    assert result["diagnostics"]["llm_calls"]["total"] <= 12


def test_raw_metric_table_stops_supplement_and_reaches_answer_prompt():
    from tests.support.raw_metrics import TABLE, raw_hit

    class TableIndex:
        def search(self, *args, **kwargs):
            return [raw_hit()]

    class CaptureLLM(StructuredMultiAgentLLM):
        def chat_text(self, *, user_prompt, **kwargs):
            self.answer_messages = user_prompt
            return "研发投入为12,345.67万元，占营收2.35%，资本化678.90万元[E1]。"

        def chat_messages(self, *, messages, **kwargs):
            self.answer_messages = messages
            return ChatTextResult(content="研发投入为12,345.67万元，占营收2.35%，资本化678.90万元[E1]。")

    llm = CaptureLLM()
    result = QAEngine(data_version="offline-fixture-v1", rag_index=TableIndex(), llm_client=llm, multi_agent_max_llm_calls=12).answer_question(
        "浪潮信息2025年研发投入金额、资本化研发投入及占营收比例是多少？")
    diagnostics = result['diagnostics']
    assert diagnostics['agent_coverage']['satisfied'] == ['metric_evidence']
    assert diagnostics['agent_stop_reason'] == 'evidence_sufficient'
    assert len(diagnostics['multi_agent']['rounds']) == 1
    assert diagnostics['multi_agent']['llm']['fallback_count'] == 0
    assert result['evidence_cards'][0]['evidence'] == TABLE
    assert '678.90' in json.dumps(llm.answer_messages)


def test_supplement_stops_before_budget_cannot_cover_summary_and_answer():
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=StructuredMultiAgentLLM(),
                      multi_agent_max_llm_calls=7)
    result = engine.answer_question('浪潮信息2025年研发投入金额和占营收比例是多少？')
    diagnostics = result['diagnostics']
    assert diagnostics['agent_stop_reason'] == 'llm_budget_insufficient'
    assert diagnostics['agent_coverage']['missing'] == ['metric_evidence']
    assert len(diagnostics['multi_agent']['rounds']) == 1
    assert diagnostics['multi_agent']['llm']['fallback_count'] == 0
    assert diagnostics['multi_agent']['llm']['used_calls'] <= 7
    assert '无法回答该指标问题' in result['answer']


class ConditionalRiskMemory:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, question, plan, *, limit):
        del question, plan, limit
        self.calls += 1
        if self.calls == 1:
            return []
        return [
            ResearchHit(
                kind="claim",
                title="英维克风险",
                text="英维克液冷业务存在客户需求波动风险。",
                topic="液冷",
                company="英维克",
                claim_type="risk",
                source="测试报告",
                page="1",
                score=10.0,
            )
        ]


def test_review_gap_triggers_sequential_supplement_rounds() -> None:
    memory = ConditionalRiskMemory()
    engine = QAEngine(data_version="offline-fixture-v1", mode="demo", research_memory=memory, llm_client=None)

    result = engine.answer_question("英维克液冷业务主要风险是什么？")

    rounds = result["diagnostics"]["multi_agent"]["rounds"]
    assert len(rounds) >= 2
    assert [item["round"] for item in rounds[:2]] == [0, 1]
    assert result["diagnostics"]["agent_stop_reason"] == "evidence_sufficient"
