"""QA generation capabilities. No engine or execution ownership."""
from __future__ import annotations
from aika.generation_policy import fail_generation
import time
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from aika.professional_qa import build_professional_answer_prompt, fallback_professional_answer
from aika.question_planner import QuestionPlan

NO_EVIDENCE_ANSWER = "当前知识库中未找到相关证据。"

ANSWER_SYSTEM_PROMPT_TEMPLATE = """你是中国 AI 算力产业链专业投研问答助手。
只能根据提供的 Neo4j/CSV 图谱结果和本地 RAG 原文片段回答，不要编造证据外信息。
当前日期是 {current_date}。回答中不得臆造当前日期或把已给定报告年份误判为未来。
答案用中文，面向资深投资者，按"核心判断、技术机理、产业传导、公司排序、领先指标、反证/边界、证据"组织。
不要泛泛总结；涉及"哪些公司/谁受益"时必须按 core/direct/indirect/mentioned 敞口分层，直接敞口优先。
涉及"为什么/瓶颈/趋势"时必须解释技术机理和商业传导；缺少证据的栏目明确写"当前证据不足"。
可以给事实归纳、产业链位置、催化因素、风险和跟踪指标；禁止给股票买卖建议、目标价或收益预测。"""

def answer_system_prompt(current_date: str | None = None) -> str:
    """生成带当前日期的答案系统提示词。

    Args:
        current_date: 当前日期（可选，默认使用 datetime.now()）

    Returns:
        格式化后的系统提示词
    """
    return ANSWER_SYSTEM_PROMPT_TEMPLATE.format(current_date=current_date or datetime.now().date().isoformat())

def build_llm_options(*, thinking_enabled: bool | None, reasoning_effort: str | None) -> dict[str, Any]:
    """构建 LLM 调用参数选项。

    Args:
        thinking_enabled: 是否启用推理展示
        reasoning_effort: 推理努力程度

    Returns:
        LLM 参数字典（只包含非 None 的配置项）
    """
    options: dict[str, Any] = {}
    if thinking_enabled is not None:
        options["thinking_enabled"] = thinking_enabled
    if reasoning_effort:
        options["reasoning_effort"] = reasoning_effort
    return options

def stream_progress(stage: str, message: str) -> dict[str, str]:
    """构造流式进度事件。

    Args:
        stage: 阶段名称
        message: 进度消息

    Returns:
        进度事件字典
    """
    return {"type": "progress", "stage": stage, "message": message}

def describe_plan_progress(plan: QuestionPlan) -> str:
    """生成问题规划进度的中文描述文本。

    Args:
        plan: 查询计划

    Returns:
        中文描述字符串，如 "问题规划完成：主题研究，关注主题为AI芯片、光模块"
    """
    type_labels = {
        "topic_to_company": "主题到公司检索",
        "company_compare": "公司对比",
        "risk_analysis": "风险分析",
        "industry_bottleneck": "产业瓶颈分析",
        "company_profile": "公司画像",
        "thematic_research": "主题研究",
    }
    parts = [f"问题规划完成：{type_labels.get(plan.answer_type, plan.answer_type)}"]
    if plan.companies:
        parts.append(f"核心公司为{'、'.join(plan.companies[:4])}")
    if plan.topics:
        parts.append(f"关注主题为{'、'.join(plan.topics[:4])}")
    return "，".join(parts)

def chunk_text(text: str, *, size: int = 18) -> Iterator[str]:
    """将文本按指定大小分块。

    用于流式输出时将完整答案切分为多个 answer_delta 事件。

    Args:
        text: 待分块的文本
        size: 每块字符数（默认 18）

    Yields:
        文本块
    """
    value = str(text or "")
    if not value:
        return
    for index in range(0, len(value), size):
        yield value[index : index + size]

def generate_answer(
    question: str,
    contextual_question: str,
    history: list[dict[str, str]],
    plan: QuestionPlan,
    graph_records: list[dict[str, Any]],
    evidence_cards: list[Any],
    errors: list[str],
    llm_options: dict[str, Any],
    llm_client: Any | None,
    generation_diagnostics: list[dict[str, Any]] | None = None,
    *,
    mode: Any,
) -> tuple[str, str]:
    """基于多源证据生成最终答案（非流式）。

    无证据时返回 NO_EVIDENCE_ANSWER。
    有 LLM 时使用专业答案 prompt 调用 LLM 生成。
    正式研究生成失败时抛出 GenerationFailure；仅 demo 使用模板。

    Args:
        question: 用户原始问题
        contextual_question: 上下文补全后的问题
        history: 对话历史
        plan: 查询计划
        graph_records: 图查询结果
        evidence_cards: 排序筛选后的证据卡片
        errors: 错误收集列表
        llm_options: LLM 参数
        llm_client: LLM 客户端

    Returns:
        (answer_text, reasoning_content) 元组
    """
    if not evidence_cards:
        return NO_EVIDENCE_ANSWER, ""
    if mode == "demo":
        return fallback_professional_answer(plan, evidence_cards, graph_records), ""
    if llm_client is None:
        fail_generation("missing_model")
    prompt_question = question
    if contextual_question != question:
        prompt_question = f"用户当前追问：{question}\n结合历史对话改写后的检索问题：{contextual_question}"
    user_prompt = build_professional_answer_prompt(prompt_question, plan, graph_records, evidence_cards)
    if llm_client is not None and hasattr(llm_client, "chat_text"):
        started = time.perf_counter()
        try:
            if history and hasattr(llm_client, "chat_messages"):
                response = llm_client.chat_messages(
                    messages=[
                        {"role": "system", "content": answer_system_prompt()},
                        *history,
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.2,
                    **llm_options,
                )
            elif hasattr(llm_client, "chat_text_with_metadata"):
                response = llm_client.chat_text_with_metadata(
                    system_prompt=answer_system_prompt(),
                    user_prompt=user_prompt,
                    temperature=0.2,
                    **llm_options,
                )
            else:
                from aika.llm_client import ChatTextResult
                response = ChatTextResult(content=llm_client.chat_text(
                    system_prompt=answer_system_prompt(), user_prompt=user_prompt,
                    temperature=0.2, **llm_options,
                ))
            content = str(response.content or "").strip()
            if generation_diagnostics is not None:
                generation_diagnostics.append({
                    "mode": "non_stream", "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                    "finish_reason": getattr(response, "finish_reason", "") or None,
                    "usage": getattr(response, "usage", None), "answer_chars": len(content),
                    "reasoning_chars": len(response.reasoning_content or ""),
                })
            if getattr(response, "finish_reason", "") in {"length", "content_filter"}:
                fail_generation("request_failed", answer=content, diagnostics=generation_diagnostics)
            if content:
                return content, response.reasoning_content
            errors.append("LLM answer was empty; no final answer was returned")
            fail_generation("empty_body", diagnostics=generation_diagnostics)
        except Exception as exc:
            from aika.generation_policy import GenerationFailure
            if isinstance(exc, GenerationFailure):
                raise
            if generation_diagnostics is not None:
                generation_diagnostics.append({
                    "mode": "non_stream", "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                    "error": str(exc),
                })
            errors.append(f"LLM answer failed: {exc}")
            fail_generation("request_failed", error=exc, diagnostics=generation_diagnostics)
    fail_generation("missing_model")

def generate_answer_stream(
    question: str,
    contextual_question: str,
    history: list[dict[str, str]],
    plan: QuestionPlan,
    graph_records: list[dict[str, Any]],
    evidence_cards: list[Any],
    errors: list[str],
    llm_options: dict[str, Any],
    llm_client: Any | None,
    *,
    thinking_enabled: bool,
    generation_diagnostics: list[dict[str, Any]] | None = None,
    mode: Any,
) -> Iterator[dict[str, Any]]:
    """流式生成答案。

    优先使用 LLM 的 stream_chat_messages 实现逐 token 输出。
    请求前选择传输方式；请求失败交由统一策略停止，不补发请求。

    Args:
        question: 用户原始问题
        contextual_question: 上下文补全后的问题
        history: 对话历史
        plan: 查询计划
        graph_records: 图查询结果
        evidence_cards: 证据卡片列表
        errors: 错误收集列表
        llm_options: LLM 参数
        llm_client: LLM 客户端
        thinking_enabled: 是否显示思考过程

    Yields:
        answer_delta 事件（逐 chunk）或 answer_complete 事件
    """
    if not evidence_cards:
        for chunk in chunk_text(NO_EVIDENCE_ANSWER):
            yield {"type": "answer_delta", "content": chunk}
        yield {"type": "answer_complete", "answer": NO_EVIDENCE_ANSWER, "reasoning_content": ""}
        return

    prompt_question = question
    if contextual_question != question:
        prompt_question = f"用户当前追问：{question}\n结合历史对话改写后的检索问题：{contextual_question}"
    user_prompt = build_professional_answer_prompt(prompt_question, plan, graph_records, evidence_cards)

    if thinking_enabled:
        yield {"type": "progress", "stage": "answer", "message": "正在生成结论、证据和风险边界"}

    if mode != "demo" and llm_client is not None and hasattr(llm_client, "stream_chat_messages"):
        chunks: list[str] = []
        started = time.perf_counter()
        finish_reason = ""
        usage = None
        reasoning_chars = 0
        completed = False
        try:
            messages = [
                {"role": "system", "content": answer_system_prompt()},
                *history,
                {"role": "user", "content": user_prompt},
            ]
            for chunk in llm_client.stream_chat_messages(
                messages=messages,
                temperature=0.2,
                **llm_options,
            ):
                finish_reason = str(getattr(chunk, "finish_reason", "") or finish_reason)
                usage = getattr(chunk, "usage", None) or usage
                reasoning_chars += len(str(getattr(chunk, "reasoning_content", "") or ""))
                reason = str(getattr(chunk, "finish_reason", "") or "")
                completed = completed or reason in {"stop", "[DONE]"}
                content = str(getattr(chunk, "content", "") or "")
                if content:
                    chunks.append(content)
                    yield {"type": "answer_delta", "content": content}
                if reason in {"length", "content_filter"}:
                    raise RuntimeError("模型流未确认完整结束：" + reason)
            if not completed:
                raise RuntimeError("模型流未确认完整结束")
            answer = "".join(chunks).strip()
            if generation_diagnostics is not None:
                generation_diagnostics.append({"mode": "stream", "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                    "finish_reason": finish_reason or None, "usage": usage, "answer_chars": len(answer),
                    "reasoning_chars": reasoning_chars})
            if answer:
                yield {"type": "answer_complete", "answer": answer, "reasoning_content": ""}
                return
            fail_generation("empty_body", diagnostics=generation_diagnostics)
        except Exception as exc:
            from aika.generation_policy import GenerationFailure
            if isinstance(exc, GenerationFailure):
                raise
            if generation_diagnostics is not None:
                generation_diagnostics.append({"mode": "stream", "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                    "finish_reason": finish_reason or None, "usage": usage, "answer_chars": len("".join(chunks).strip()),
                    "reasoning_chars": reasoning_chars, "error": str(exc)})
            errors.append(f"LLM answer stream failed: {exc}")
            from requests import RequestException
            kind = "request_failed" if not chunks and isinstance(exc, RequestException) else "stream_interrupted"
            fail_generation(kind, error=exc, answer="".join(chunks), diagnostics=generation_diagnostics)

    # Choose synchronous transport before making any request (demo included).
    answer, reasoning_content = generate_answer(
        question,
        contextual_question,
        history,
        plan,
        graph_records,
        evidence_cards,
        errors,
        llm_options,
        llm_client,
        generation_diagnostics,
        mode=mode,
    )
    for chunk in chunk_text(answer):
        yield {"type": "answer_delta", "content": chunk}
    yield {"type": "answer_complete", "answer": answer, "reasoning_content": reasoning_content}
