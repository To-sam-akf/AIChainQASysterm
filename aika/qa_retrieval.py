"""QA retrieval capabilities. No engine or execution ownership."""
from __future__ import annotations
from aika.qa_config import normalize_hyde_query_mode
import json
import re
from dataclasses import dataclass
from typing import Any
from aika.cypher_generator import GeneratedCypher, generate_cypher
from aika.extraction_schema import normalize_name
from aika.professional_qa import pseudo_cypher_for_plan, search_csv_graph
from aika.question_planner import QuestionPlan
from aika.rag_index import RagHit
from aika.research_claims import ResearchHit

HYDE_SYSTEM_PROMPT = """你是中国 AI 算力产业链问答系统的 HYDE 检索生成器。
根据用户问题和结构化问题规划，生成一段可能出现在年报、研报或技术白皮书中的假想答案。
这段内容只用于改进检索召回，不是最终答案，也不是证据。
不要输出 Markdown 标题，不要引用证据编号，不要给股票买卖建议、目标价或收益预测。
不得编造具体数值、日期、页码、报告名或政策名称；缺少证据时用概括性产业机制、公司敞口、风险、指标和同义表达扩展语义。
公司、主题和答案类型必须服从给定的问题规划。只输出假想答案正文。"""

TEMPLATE_RELATIONS = {
    "USES_TECHNOLOGY",
    "HAS_PRODUCT",
    "BELONGS_TO_CHAIN",
    "HAS_METRIC",
    "DISCLOSES_RISK",
    "SUPPORTED_BY_POLICY",
    "CONSTRAINS",
    "ENABLES",
    "DRIVES",
    "DEPENDS_ON",
    "RELIEVES",
    "HAS_EXPOSURE",
    "HAS_INDICATOR",
    "BENEFITS_FROM",
}

@dataclass(frozen=True)
class HydeQuery:
    """HYDE 生成结果和最终用于文本检索的 query。"""

    enabled: bool
    source: str
    query_mode: str
    hypothetical_answer: str = ""
    retrieval_query: str = ""
    error: str = ""

def normalize_query_text(value: str) -> str:
    """压缩 query 中的空白，保留中文和英文关键词。"""
    return " ".join(str(value or "").split()).strip()

def build_hyde_prompt(question: str, plan: QuestionPlan, *, max_chars: int) -> str:
    """构建 HYDE 假想答案 prompt。"""
    payload = {
        "question": question,
        "question_plan": plan.to_dict(),
        "max_chars": max_chars,
        "output": "只输出一段用于检索召回的假想答案正文，不要输出解释。",
    }
    return "请为以下问题生成 HYDE 检索用假想答案：\n" + json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
    )

def sanitize_hyde_answer(content: str, *, max_chars: int) -> str:
    """清洗 HYDE 输出，避免把提示性包装文本带入检索。"""
    text = str(content or "").strip()
    text = re.sub(r"^```(?:\w+)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"(?im)^\s*(#+\s*)?(HYDE|假想答案|检索答案|初步答案)[:：]\s*", "", text).strip()
    text = normalize_query_text(text)
    if not text:
        return ""
    limit = max(80, int(max_chars or 700))
    return text[:limit].strip()

def build_hyde_retrieval_query(question: str, hyde_query: HydeQuery | None) -> str:
    """根据 HYDE 结果生成文本检索 query。"""
    base_query = normalize_query_text(question)
    if hyde_query is None or not hyde_query.hypothetical_answer.strip():
        return base_query
    hypothetical_answer = normalize_query_text(hyde_query.hypothetical_answer)
    if not hypothetical_answer:
        return base_query
    if normalize_hyde_query_mode(hyde_query.query_mode) == "answer_only":
        return hypothetical_answer
    return normalize_query_text(f"{base_query} {hypothetical_answer}")

def hyde_diagnostics(hyde_query: HydeQuery | None) -> dict[str, Any]:
    """序列化 HYDE 诊断信息。"""
    if hyde_query is None:
        return {
            "enabled": False,
            "generated": False,
            "source": "missing",
            "query_mode": "hybrid",
            "answer_chars": 0,
            "query_chars": 0,
            "error": "",
            "preview": "",
        }
    answer = hyde_query.hypothetical_answer or ""
    retrieval_query = hyde_query.retrieval_query or ""
    return {
        "enabled": hyde_query.enabled,
        "generated": bool(answer.strip()),
        "source": hyde_query.source,
        "query_mode": hyde_query.query_mode,
        "answer_chars": len(answer),
        "query_chars": len(retrieval_query),
        "error": hyde_query.error,
        "preview": answer[:160],
    }

def template_cypher_for_plan(plan: QuestionPlan, *, limit: int = 50, error: str = "") -> GeneratedCypher:
    """根据查询计划生成模板化 Cypher 查询。

    自动处理关系类型选择、公司名归一化、主题匹配等逻辑。
    对于 industry_bottleneck 类型问题，自动补充 CONSTRAINS 等瓶颈相关关系。

    Args:
        plan: 查询计划
        limit: 返回记录数上限
        error: 错误信息（可选，传递上游错误）

    Returns:
        GeneratedCypher 对象
    """
    relations = [relation for relation in plan.relations if relation in TEMPLATE_RELATIONS]
    if plan.answer_type == "industry_bottleneck":
        for relation in ("CONSTRAINS", "DISCLOSES_RISK", "SUPPORTED_BY_POLICY", "ENABLES"):
            if relation not in relations:
                relations.append(relation)
    if not relations:
        relations = ["USES_TECHNOLOGY", "HAS_PRODUCT", "BELONGS_TO_CHAIN"]
    relation_clause = "|".join(relations)

    where: list[str] = ["type(r) <> 'MENTIONED_IN'"]
    params: dict[str, Any] = {}
    if plan.companies:
        params["company_norms"] = [normalize_name(company, "Company") for company in plan.companies]
        where.append("c.normalized_name IN $company_norms")
    if plan.expanded_topics:
        topics = plan.expanded_topics[:12]
        params["topics"] = topics
        params["topic_norms"] = [normalize_name(topic) for topic in topics]
        where.append(
            "(x.normalized_name IN $topic_norms OR any(topic IN $topics "
            "WHERE x.name CONTAINS topic OR r.evidence CONTAINS topic OR r.section CONTAINS topic))"
        )

    cypher = (
        f"MATCH (c:Company)-[r:{relation_clause}]->(x)\n"
        f"WHERE {' AND '.join(where)}\n"
        "RETURN c.name AS company, labels(c) AS company_labels, type(r) AS relation, "
        "x.name AS target, labels(x) AS target_labels, r.evidence AS evidence, "
        "r.source_title AS source, r.source_tier AS source_tier, r.page AS page, "
        "r.section AS section, r.source_report_id AS report_id\n"
        f"LIMIT {limit}"
    )
    return GeneratedCypher(cypher=cypher, params=params, source="template", error=error)

def should_use_llm_planner(
    plan: QuestionPlan,
    llm_client: Any | None,
    *,
    enable_llm_planner: Any,
) -> bool:
    """判断是否应该使用 LLM 进行问题规划优化。

    当满足以下条件时使用 LLM planner：
    1. enable_llm_planner 为 True
    2. LLM 客户端可用且支持 chat_json
    3. 问题的 answer_type 为 thematic_research 且未识别出公司和主题

    Args:
        plan: 启发式规则生成的 QuestionPlan
        llm_client: LLM 客户端

    Returns:
        是否启用 LLM 规划
    """
    if not enable_llm_planner or llm_client is None or not hasattr(llm_client, "chat_json"):
        return False
    return plan.answer_type == "thematic_research" and not plan.companies and not plan.topics

def build_hyde_query(
    question: str,
    plan: QuestionPlan,
    errors: list[str],
    llm_options: dict[str, Any],
    llm_client: Any | None,
    *,
    enable_hyde: Any,
    hyde_max_chars: Any,
    hyde_query_mode: Any,
) -> HydeQuery:
    """生成 HYDE 检索 query，失败时回退原问题。"""
    base_query = normalize_query_text(question)
    query_mode = hyde_query_mode
    if not enable_hyde:
        return HydeQuery(
            enabled=False,
            source="disabled",
            query_mode=query_mode,
            retrieval_query=base_query,
        )
    if llm_client is None or not (hasattr(llm_client, "chat_text") or hasattr(llm_client, "chat_messages")):
        return HydeQuery(
            enabled=True,
            source="fallback_no_llm",
            query_mode=query_mode,
            retrieval_query=base_query,
            error="LLM client unavailable",
        )

    prompt = build_hyde_prompt(base_query, plan, max_chars=hyde_max_chars)
    try:
        if hasattr(llm_client, "chat_text"):
            content = llm_client.chat_text(
                system_prompt=HYDE_SYSTEM_PROMPT,
                user_prompt=prompt,
                temperature=0.0,
                **llm_options,
            )
        else:
            response = llm_client.chat_messages(
                messages=[
                    {"role": "system", "content": HYDE_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                **llm_options,
            )
            content = getattr(response, "content", "")
        hypothetical_answer = sanitize_hyde_answer(str(content or ""), max_chars=hyde_max_chars)
        if not hypothetical_answer:
            return HydeQuery(
                enabled=True,
                source="fallback_empty",
                query_mode=query_mode,
                retrieval_query=base_query,
                error="empty HYDE answer",
            )
        retrieval_query = build_hyde_retrieval_query(
            base_query,
            HydeQuery(
                enabled=True,
                source="llm",
                query_mode=query_mode,
                hypothetical_answer=hypothetical_answer,
                retrieval_query=base_query,
            ),
        )
        return HydeQuery(
            enabled=True,
            source="llm",
            query_mode=query_mode,
            hypothetical_answer=hypothetical_answer,
            retrieval_query=retrieval_query,
        )
    except Exception as exc:
        from aika.research_errors import propagate_persistence_control
        propagate_persistence_control(exc)
        message = f"HYDE generation failed: {exc}"
        errors.append(message)
        return HydeQuery(
            enabled=True,
            source="fallback_error",
            query_mode=query_mode,
            retrieval_query=base_query,
            error=str(exc),
        )

def hyde_retrieval_query(
    question: str,
    hyde_query: HydeQuery | None,
) -> str:
    """将任意检索问题与本轮 HYDE 假想答案组合。"""
    return build_hyde_retrieval_query(question, hyde_query)

def generate_display_cypher(
    question: str,
    plan: QuestionPlan,
    errors: list[str],
    llm_options: dict[str, Any],
    llm_client: Any | None,
    *,
    enable_llm_cypher: Any,
    graph_backend: Any,
    graph_limit: Any,
) -> GeneratedCypher:
    """根据问题规划生成 Cypher 查询语句（三级降级策略）。

    1. CSV 图谱模式 → 使用 pseudo_cypher_for_plan（基于计划直接构建伪查询）
    2. 模板模式（LLM Cypher 未启用或无 LLM）→ template_cypher_for_plan
    3. LLM 模式 → generate_cypher 让 LLM 动态生成，失败时回退到模板

    Args:
        question: 用户问题
        plan: 查询计划
        errors: 错误收集列表
        llm_options: LLM 调用参数
        llm_client: LLM 客户端

    Returns:
        GeneratedCypher（包含 cypher 语句、参数、来源标记）
    """
    if graph_backend == "csv":
        return GeneratedCypher(
            cypher=pseudo_cypher_for_plan(plan, limit=graph_limit),
            params={
                "companies": plan.companies,
                "topic": plan.expanded_topics[0] if plan.expanded_topics else "",
            },
            source="question_plan_csv",
        )
    if not enable_llm_cypher or llm_client is None:
        return template_cypher_for_plan(plan, limit=graph_limit)
    try:
        return generate_cypher(
            question,
            client=llm_client,
            enable_llm=enable_llm_cypher,
            limit=graph_limit,
            llm_options=llm_options,
        )
    except Exception as exc:
        from aika.research_errors import propagate_persistence_control
        propagate_persistence_control(exc)
        errors.append(f"Cypher generation failed: {exc}")
        return template_cypher_for_plan(plan, limit=graph_limit, error=str(exc))

def query_graph(
    generated: GeneratedCypher,
    plan: QuestionPlan,
    errors: list[str],
    *,
    csv_graph: Any,
    graph_backend: Any,
    graph_client: Any,
    graph_limit: Any,
    dynamic_graph_query: Any = None,
) -> list[dict[str, Any]]:
    """Read the selected static graph plus an explicitly supplied dynamic source."""
    from aika.retrieval_errors import RetrievalFailure, retrieve
    if graph_backend == "csv":
        if csv_graph is None:
            raise RetrievalFailure("service_unavailable", "csv")
        rows = retrieve("csv", lambda: search_csv_graph(csv_graph, plan, limit=graph_limit))
    elif graph_backend == "neo4j":
        if graph_client is None:
            raise RetrievalFailure("service_unavailable", "neo4j")
        rows = retrieve("neo4j", lambda: graph_client.run_read_query(
            generated.cypher, generated.params, limit=graph_limit))
    else:
        raise RetrievalFailure("capability_disabled", "graph")
    if dynamic_graph_query is not None:
        names = list(dict.fromkeys([*plan.companies, *plan.topics, *plan.expanded_topics]))[:20]
        if names:
            try:
                from aika.research_plan import requested_cutoff
                dynamic = dynamic_graph_query.search(names, limit=min(100, graph_limit),
                    max_hops=2 if plan.needs_chain else 1, as_of=requested_cutoff(plan.question),
                    predicates=tuple(dict.fromkeys([*plan.relations,'SUPPLIES','CUSTOMER_OF','DEPENDS_ON'])) if plan.needs_chain else ())
                for row in dynamic:
                    rows.append(dict(row, company=row['subject'], target=row['object'],
                        relation=(row['predicate'] if row['polarity'] == 'supports'
                                  else '否认:' + row['predicate']),
                        evidence=row['text'], source=row['source_title'], report_id=row['document_id'],
                        source_title=row['source_title'], source_url=row.get('source_url', ''),
                        published_at=row.get('disclosed_at', '') or '',
                        document_id=row['document_id'], chunk_id=row.get('chunk_id', ''),
                        semantic_ref_id=row['ref_id'], version=str(row['document_version'])))
            except RetrievalFailure as exc:
                errors.append(str(exc))
    return rows

def search_rag(
    question: str,
    plan: QuestionPlan,
    errors: list[str],
    *,
    rag_index: Any,
    rag_top_k: Any,
    rerank_top_n: Any,
    status: Any,
) -> list[RagHit]:
    from aika.retrieval_errors import RetrievalFailure, retrieve
    if rag_index is None:
        raise RetrievalFailure("service_unavailable" if status.rag_error else "capability_disabled", "postgres_rag")
    filters = {}
    if len(plan.companies) == 1 and plan.answer_type in {"risk_analysis", "company_profile"}:
        filters["company"] = plan.companies[0]
    query = " ".join([question, *plan.expanded_topics])
    return retrieve("postgres_rag", lambda: rag_index.search(
        query, top_k=max(rag_top_k, min(rerank_top_n, 20)), filters=filters))

def search_research(
    question: str,
    plan: QuestionPlan,
    errors: list[str],
    *,
    evidence_top_n: Any,
    rerank_top_n: Any,
    research_memory: Any,
    status: Any,
) -> list[ResearchHit]:
    from aika.retrieval_errors import RetrievalFailure, retrieve
    if research_memory is None:
        raise RetrievalFailure("service_unavailable" if status.research_error else "capability_disabled", "postgres_research")
    return retrieve("postgres_research", lambda: research_memory.search(
        question, plan, limit=max(evidence_top_n, min(rerank_top_n, 20))))
