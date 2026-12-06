"""Shared plans fixtures and helpers; no collected tests."""
from aika.agents.planner import TaskPlanner
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from tests.p0_harness import FIXTURE_DIR, read_json


def fixture_plan(*, max_steps=4, max_calls=24, rounds=3):
    q = QuestionPlan(question=read_json(FIXTURE_DIR / "config.json")["question"], answer_type="company_compare",
        companies=["A公司", "B公司", "C公司"], needs_comparison=True, needs_risk=True, needs_metrics=True, needs_chain=True)
    task = TaskPlanner(max_steps=max_steps, max_llm_calls=max_calls, max_retrieval_rounds=rounds).plan(q.question, q)
    return q, task


def cards(*, supplemented=False):
    return [EvidenceCard(citation_id=f"E{index}", kind="rag", title=d["source_title"], evidence=d["text"],
        source=d["source_title"], page=d["page"], company=d["company"], published_at=d["published_at"], period=d["period"],
        section=d["section"]) for index, d in enumerate(read_json(FIXTURE_DIR / "corpus.json"), 1)
        if d["visibility"] == "initial" or supplemented and d["source_id"] == "b-revenue-2025"]
