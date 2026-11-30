from aika.qa_engine import QAEngine
from tests.test_centralized_multi_agent import SingleRagIndex
import pytest


def test_stream_emits_only_the_verified_final_answer(monkeypatch):
    engine = QAEngine(rag_index=SingleRagIndex(), llm_client=None)
    draft = "浪潮信息2026年AI服务器收入为999亿元[E1]。"

    def generate(*args, **kwargs):
        yield {"type": "answer_delta", "content": draft}
        yield {"type": "answer_complete", "answer": draft, "reasoning_content": ""}

    monkeypatch.setattr(engine, "_generate_answer_stream", generate)
    events = list(engine.answer_question_stream("浪潮信息有哪些AI服务器产品？", thinking_enabled=False))
    final = next(event["result"] for event in events if event["type"] == "final")
    visible = "".join(event.get("content", "") for event in events if event["type"] == "answer_delta")
    assert final["answer"] != draft
    # R3: absent a grounded local correction, preserve content and expose fail;
    # never use whole-sentence deletion as evidence of a reviewed final answer.
    audit = final["diagnostics"]["research_review"]
    assert audit["draft"] == draft and audit["edits"] == []
    assert final["verification"]["status"] == "fail"
    assert visible.startswith(draft) and "审核边界" in visible and "未通过证据核验" in visible
    assert all(event["content"] != draft for event in events if event["type"] == "answer_delta")
    assert audit["final"] == visible
    assert visible == final["answer"]


def test_stream_does_not_expose_draft_when_verification_crashes(monkeypatch):
    engine = QAEngine(rag_index=SingleRagIndex(), llm_client=None)
    draft = "尚未核验的结论[E1]。"

    def generate(*args, **kwargs):
        yield {"type": "answer_delta", "content": draft}
        yield {"type": "answer_complete", "answer": draft, "reasoning_content": ""}

    def fail(*args, **kwargs):
        raise RuntimeError("review unavailable")

    monkeypatch.setattr(engine, "_generate_answer_stream", generate)
    monkeypatch.setattr("aika.agents.verification.verify_answer_support", fail)
    seen = []
    with pytest.raises(RuntimeError, match="答案核验失败"):
        for event in engine.answer_question_stream("浪潮信息有哪些AI服务器产品？", thinking_enabled=False):
            seen.append(event)
    assert not any(event["type"] == "answer_delta" for event in seen)


def test_failed_second_verification_is_visible_in_the_final_answer(monkeypatch):
    engine = QAEngine(rag_index=SingleRagIndex(), llm_client=None)

    def generate(*args, **kwargs):
        yield {"type": "answer_delta", "content": "草稿"}
        yield {"type": "answer_complete", "answer": "草稿", "reasoning_content": ""}

    monkeypatch.setattr(engine, "_generate_answer_stream", generate)
    monkeypatch.setattr("aika.agents.verification.verify_answer_support",
                        lambda *a, **k: {"status": "fail", "checks": {}})
    monkeypatch.setattr("aika.agents.verification.build_evidence_limited_answer",
                        lambda *a, **k: "修订结果")
    events = list(engine.answer_question_stream("浪潮信息有哪些AI服务器产品？", thinking_enabled=False))
    final = next(event["result"] for event in events if event["type"] == "final")
    visible = "".join(event.get("content", "") for event in events if event["type"] == "answer_delta")
    assert final["verification"]["status"] == "fail"
    assert "未通过证据核验" in final["answer"]
    assert visible == final["answer"]
