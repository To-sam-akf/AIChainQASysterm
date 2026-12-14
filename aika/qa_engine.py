"""Stable QA facade for configuration, service admission and research capabilities.

Context, retrieval, generation and answer graph implementations live in their
QA modules. LangGraph owns orchestration; task runtimes own durable state.
Legacy private methods and helper imports remain compatibility delegates.
"""

from __future__ import annotations

from aika import qa_answer_graph
from aika.qa_answer_graph import answer_subgraph, add_dossier_edges, label_for_claim, target_for_claim, target_type_for_claim, ensure_relation_cards
from aika import qa_generation
from aika.qa_generation import NO_EVIDENCE_ANSWER, ANSWER_SYSTEM_PROMPT_TEMPLATE, answer_system_prompt, build_llm_options, chunk_text, stream_progress, describe_plan_progress
from aika import qa_retrieval
from aika.qa_retrieval import TEMPLATE_RELATIONS, HYDE_SYSTEM_PROMPT, HydeQuery, normalize_query_text, build_hyde_prompt, sanitize_hyde_answer, build_hyde_retrieval_query, hyde_diagnostics, template_cypher_for_plan
from aika import qa_context
from aika.qa_context import CONTEXTUALIZER_SYSTEM_PROMPT, HISTORY_COMPRESSION_SYSTEM_PROMPT, HISTORY_SUMMARY_PREFIX, normalize_conversation_history, normalize_conversation_messages, trim_history_to_chars, fit_summary_and_recent_to_budget, compress_history_with_llm, history_chunks, request_history_summary, sanitize_history_summary, build_contextualizer_prompt, heuristic_contextual_question, question_needs_context, sanitize_contextual_question, format_history_for_prompt

from aika.generation_policy import fail_generation
from contextlib import nullcontext
from aika.agents.roles import role_step, lead_role, lead_question
from aika.qa_config import (QAConfig, QAConfigurationError, normalize_agent_runner, validate_agent_config,
                            normalize_agent_max_steps, normalize_contextualizer_mode, normalize_hyde_query_mode)

import json
import os
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aika.cypher_generator import GeneratedCypher, generate_cypher
from aika.curated_graph import DEFAULT_CURATED_DIR
from aika.extraction_schema import normalize_name
from aika.frontend_data import LocalKnowledgeGraph, RELATION_LABELS
from aika.llm_client import OpenAICompatibleClient, load_dotenv
from aika.neo4j_client import Neo4jReadClient
from aika.agents.verification import build_evidence_limited_answer, verify_answer_support
from aika.professional_qa import (
    build_professional_answer_prompt,
    cards_from_graph_records,
    cards_from_rag_hits,
    cards_from_research_hits,
    assign_citation_ids,
    fallback_professional_answer,
    legacy_evidence_rows,
    pseudo_cypher_for_plan,
    rank_evidence_cards,
    search_csv_graph,
)
from aika.postgres_retrieval import (
    EMBEDDING_DIMENSIONS,
    PostgresRagIndex,
    PostgresResearchMemory,
    PostgresRetrievalStore,
    PostgresSemanticIndex,
)
from aika.question_planner import QuestionPlan, extract_companies, heuristic_plan_question, plan_question
from aika.rag_index import RagHit
from aika.reranker import normalize_rerank_mode
from aika.research_outputs import build_research_outputs
from aika.research_claims import ResearchHit


# ============================================================
# 常量与模板
# ============================================================


# 模板化 Cypher 查询中支持的关系类型集合


@dataclass
class QAEngineStatus:
    """QA 引擎状态信息，记录各组件的可用性和错误状态。

    Attributes:
        neo4j_enabled: Neo4j 图数据库是否可用
        rag_enabled: RAG 索引是否可用
        llm_enabled: LLM 客户端是否可用
        research_enabled: 研究报告索引是否可用
        embedding_enabled: 语义向量索引是否可用
        csv_graph_enabled: CSV 图谱是否可用
        graph_backend: 当前使用的图谱后端（"neo4j" / "csv" / "none"）
        graph_data_dir: 图谱数据目录路径
        graph_error: 图谱组件的错误信息
        rag_error: RAG 索引的错误信息
        research_error: 研究报告索引的错误信息
        embedding_error: 语义索引的错误信息
        llm_error: LLM 客户端的错误信息
    """
    neo4j_enabled: bool
    rag_enabled: bool
    llm_enabled: bool
    research_enabled: bool = False
    embedding_enabled: bool = False
    csv_graph_enabled: bool = False
    graph_backend: str = "neo4j"
    graph_data_dir: str = ""
    graph_error: str = ""
    rag_error: str = ""
    research_error: str = ""
    embedding_error: str = ""
    llm_error: str = ""


@dataclass(frozen=True)


class CountingLLMClient:
    """LLM 客户端代理，在保持 hasattr 行为的同时记录远程调用次数。

    用于诊断和调试，可在 diagnostics 中输出每次 QA 流程的 LLM 调用量。
    只代理 TRACKED_METHODS 中的方法，其余属性和方法透传。
    """

    TRACKED_METHODS = {"chat_json", "chat_text", "chat_text_with_metadata", "chat_messages", "stream_chat_messages"}

    def __init__(self, client: Any) -> None:
        self._client = client
        self.calls: dict[str, int] = {"total": 0}

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._client, name)
        if name not in self.TRACKED_METHODS or not callable(attr):
            return attr

        def counted(*args: Any, **kwargs: Any) -> Any:
            self.calls["total"] = self.calls.get("total", 0) + 1
            self.calls[name] = self.calls.get(name, 0) + 1
            return attr(*args, **kwargs)

        return counted


class QAEngine:
    """QA 引擎主类，协调知识图谱、RAG、研究报告、语义检索和 LLM 生成的全流程。

    普通研究统一使用 QAAgent / LangGraphAgentRunner。

    数据源支持：
    - 知识图谱：Neo4j 或 CSV 文件
    - RAG 索引：PostgreSQL 中的文档向量索引
    - 研究报告：PostgreSQL 中的声明/摘要索引
    - 语义索引：PostgreSQL 中的多类型语义向量索引
    """

    def __init__(
        self,
        *,
        llm_client: Any | None = None,
        graph_client: Any | None = None,
        dynamic_graph_query: Any | None = None,
        csv_graph: LocalKnowledgeGraph | None = None,
        rag_index: Any | None = None,
        research_memory: Any | None = None,
        semantic_index: Any | None = None,
        retrieval_store: PostgresRetrievalStore | None = None,
        enable_llm_cypher: bool = False,
        enable_llm_planner: bool = False,
        contextualizer_mode: str = "auto",
        rag_top_k: int = 6,
        semantic_top_k: int = 8,
        graph_limit: int = 50,
        rerank_top_n: int = 12,
        evidence_top_n: int = 6,
        core_companies_only: bool = True,
        history_max_turns: int = 3,
        history_max_chars: int = 4000,
        history_compression_enabled: bool = True,
        history_summary_max_chars: int = 1600,
        history_compression_chunk_chars: int = 12000,
        enable_hyde: bool = True,
        hyde_query_mode: str = "hybrid",
        hyde_max_chars: int = 700,
        enable_agent: bool = True,
        agent_max_steps: int = 4,
        agent_runner: str = "langgraph",
        rerank_mode: str = "auto",
        drift_max_subquestions: int = 6,
        global_dossier_top_k: int = 3,
        local_claim_top_k: int = 12,
        graph_path_top_k: int = 6,
        multi_agent_max_workers: int = 5,
        multi_agent_max_llm_calls: int = 12,
        research_context_budget: Any | None = None,
        research_token_counter: Any | None = None,
        research_workspace_enabled: bool = True,
        multi_agent_task_timeout_seconds: float = 90.0,
        status: QAEngineStatus | None = None,
        mode: str = "research",
        data_version: str = "",
    ) -> None:
        """初始化 QA 引擎。

        Args:
            llm_client: LLM 客户端（如 OpenAICompatibleClient）
            graph_client: Neo4j 图数据库客户端
            csv_graph: CSV 图谱数据（LocalKnowledgeGraph）
            rag_index: RAG 索引（PostgresRagIndex）
            research_memory: 研究报告索引（PostgresResearchMemory）
            semantic_index: 语义向量索引（PostgresSemanticIndex）
            retrieval_store: PostgreSQL 检索存储
            enable_llm_cypher: 是否启用 LLM 生成 Cypher 查询
            enable_llm_planner: 是否启用 LLM 问题规划
            contextualizer_mode: 追问上下文补全模式（"auto" / "heuristic" / "llm"）
            rag_top_k: RAG 检索返回的候选数
            semantic_top_k: 语义检索返回的候选数
            graph_limit: 图谱查询返回的记录数上限
            rerank_top_n: 重排序的候选数
            evidence_top_n: 最终保留的证据卡片数
            core_companies_only: 是否只查询核心上市公司
            history_max_turns: 不压缩、直接保留原文的最近对话轮数
            history_max_chars: 压缩摘要与最近原文的总字符预算
            history_compression_enabled: 是否使用 LLM 压缩较早对话
            history_summary_max_chars: 压缩摘要的最大字符数
            history_compression_chunk_chars: 单次送入压缩器的历史字符数
            enable_hyde: 是否启用 HYDE 检索前假想答案生成
            hyde_query_mode: HYDE 检索 query 模式（"hybrid" / "answer_only"）
            hyde_max_chars: HYDE 假想答案最大字符数
            enable_agent: 兼容配置，仅接受 True
            agent_max_steps: Agent 最大步数（1-4）
            agent_runner: 兼容配置，仅接受 "langgraph"
            rerank_mode: 重排序模式（"auto" / "llm" / "none"）
            drift_max_subquestions: GraphRAG DRIFT 最大子问题数
            global_dossier_top_k: 全局档案检索 top-k
            local_claim_top_k: 本地声明检索 top-k
            graph_path_top_k: 图谱路径检索 top-k
            multi_agent_max_workers: 中心化查询 Agent 最大并发数
            multi_agent_max_llm_calls: 单次问答的中心化 Agent LLM 调用预算
            multi_agent_task_timeout_seconds: 单轮并行查询的超时时间
            status: 引擎状态对象（可选，不传则自动生成）
        """
        if mode not in {"research", "demo"}:
            raise QAConfigurationError("QA_MODE must be research or demo")
        if mode == "demo" and any(isinstance(client, (OpenAICompatibleClient, Neo4jReadClient,
                PostgresRetrievalStore, PostgresRagIndex, PostgresResearchMemory, PostgresSemanticIndex))
                for client in (llm_client, graph_client, retrieval_store, rag_index, research_memory, semantic_index)):
            raise QAConfigurationError("demo mode does not accept real model/database clients")
        self.mode = mode
        self.data_version = data_version
        self.llm_client = llm_client
        self.graph_client = graph_client
        self.dynamic_graph_query = dynamic_graph_query
        self.csv_graph = csv_graph
        self.rag_index = rag_index
        self.research_memory = research_memory
        self.semantic_index = semantic_index
        self.retrieval_store = retrieval_store
        self.enable_llm_cypher = enable_llm_cypher
        self.enable_llm_planner = enable_llm_planner
        self.contextualizer_mode = normalize_contextualizer_mode(contextualizer_mode)
        self.rag_top_k = rag_top_k
        self.semantic_top_k = semantic_top_k
        self.graph_limit = graph_limit
        self.rerank_top_n = rerank_top_n
        self.evidence_top_n = evidence_top_n
        self.core_companies_only = core_companies_only
        self.history_max_turns = max(0, int(history_max_turns or 0))
        self.history_max_chars = max(0, int(history_max_chars or 0))
        self.history_compression_enabled = bool(history_compression_enabled)
        self.history_summary_max_chars = max(200, int(history_summary_max_chars or 1600))
        self.history_compression_chunk_chars = max(1000, int(history_compression_chunk_chars or 12000))
        self.enable_hyde = bool(enable_hyde)
        self.hyde_query_mode = normalize_hyde_query_mode(hyde_query_mode)
        self.hyde_max_chars = max(80, int(hyde_max_chars or 700))
        validate_agent_config(enable_agent, agent_runner)
        self.enable_agent = True
        self.agent_max_steps = normalize_agent_max_steps(agent_max_steps)
        self.agent_runner = normalize_agent_runner(agent_runner)
        self.rerank_mode = normalize_rerank_mode(rerank_mode)
        self.drift_max_subquestions = max(1, int(drift_max_subquestions or 6))
        self.global_dossier_top_k = max(0, int(global_dossier_top_k or 3))
        self.local_claim_top_k = max(0, int(local_claim_top_k or 12))
        self.graph_path_top_k = max(0, int(graph_path_top_k or 6))
        self.multi_agent_max_workers = max(1, int(multi_agent_max_workers or 5))
        self.multi_agent_max_llm_calls = max(0, int(multi_agent_max_llm_calls or 12))
        self.research_context_budget = research_context_budget
        self.research_token_counter = research_token_counter
        self.research_workspace_enabled = bool(research_workspace_enabled)
        self.multi_agent_task_timeout_seconds = max(1.0, float(multi_agent_task_timeout_seconds or 90.0))
        self.status = status or QAEngineStatus(
            neo4j_enabled=graph_client is not None,
            csv_graph_enabled=csv_graph is not None,
            rag_enabled=rag_index is not None,
            research_enabled=research_memory is not None,
            embedding_enabled=semantic_index is not None,
            llm_enabled=llm_client is not None,
            graph_backend="neo4j" if graph_client is not None else "csv" if csv_graph is not None else "none",
        )

        self.graph_backend = self.status.graph_backend

    @classmethod
    def from_env(cls, *, config: QAConfig | None = None) -> "QAEngine":
        """Parse local configuration only; research clients are built on admission."""
        from aika.qa_services import local_engine
        return local_engine(cls, config if config is not None else QAConfig.from_env())

    def require_ready(self) -> None:
        """Check only selected services, never called by history reads/startup."""
        validate_agent_config(self.enable_agent, self.agent_runner)
        if getattr(self, "config", None) is not None:
            from aika.qa_services import prepare_services, QAReadinessError
            try:
                prepare_services(self)
            except QAReadinessError as exc:
                self._readiness_errors = dict(exc.missing)
                raise
            self._readiness_errors = {}
        elif self.mode == "research" and self.llm_client is None:
            from aika.qa_services import QAReadinessError
            raise QAReadinessError({"llm": "正式研究需要生成模型；离线确定性回答请显式使用 demo 模式"})

    def close(self) -> None:
        """释放资源：关闭图数据库连接和 PostgreSQL 连接。"""
        if self.graph_client is not None and hasattr(self.graph_client, "close"):
            self.graph_client.close()
        if self.dynamic_graph_query is not None and hasattr(self.dynamic_graph_query, "close"):
            self.dynamic_graph_query.close()
        if self.retrieval_store is not None:
            self.retrieval_store.close()

    # ============================================================
    # 公开入口：同步回答 + 流式回答
    # ============================================================

    def answer_question(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None = None,
        *,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
        research_runtime: Any | None = None,
    ) -> dict[str, Any]:
        """回答用户问题（同步入口）。

        所有普通请求使用同一 LangGraph 研究入口。

        Args:
            question: 用户问题
            conversation_history: 对话历史（可选）
            thinking_enabled: 是否显示思考过程
            reasoning_effort: 推理努力程度

        Returns:
            包含 answer、evidence、verification、subgraph、diagnostics 等的完整结果字典
        """
        from aika.agents.qa_agent import QAAgent

        return QAAgent(self, max_steps=self.agent_max_steps).run(
            question, conversation_history=conversation_history,
            thinking_enabled=thinking_enabled, reasoning_effort=reasoning_effort,
            research_runtime=research_runtime,
        )

    def answer_question_stream(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None = None,
        *,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
        research_runtime: Any | None = None,
    ) -> Iterator[dict[str, Any]]:
        """流式回答用户问题。

        逐步产生 progress（进度）、answer_delta（答案片段）、final（最终结果）事件。
        支持思考过程的可视化展示。

        Args:
            question: 用户问题
            conversation_history: 对话历史
            thinking_enabled: 是否显示思考过程
            reasoning_effort: 推理努力程度

        Yields:
            事件字典：{"type": "progress", "stage": ..., "message": ...}
            或 {"type": "answer_delta", "content": ...}
            或 {"type": "answer_complete", "answer": ..., "reasoning_content": ...}
            或 {"type": "final", "result": {...}}
        """
        from aika.agents.qa_agent import QAAgent

        yield from QAAgent(self, max_steps=self.agent_max_steps).run_stream(
            question, conversation_history=conversation_history,
            thinking_enabled=thinking_enabled, reasoning_effort=reasoning_effort,
            research_runtime=research_runtime,
        )

    def prepare_conversation_history(
        self,
        conversation_history: list[dict[str, str]] | None,
        *,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> tuple[list[dict[str, str]], dict[str, Any]]:
        return qa_context.prepare_conversation_history(
            conversation_history,
            errors=errors,
            llm_options=llm_options,
            llm_client=llm_client,
            history_compression_chunk_chars=self.history_compression_chunk_chars,
            history_compression_enabled=self.history_compression_enabled,
            history_max_chars=self.history_max_chars,
            history_max_turns=self.history_max_turns,
            history_summary_max_chars=self.history_summary_max_chars,
        )

    def _prepare_conversation_history(
        self,
        conversation_history: list[dict[str, str]] | None,
        *,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> tuple[list[dict[str, str]], dict[str, Any]]:
        return self.prepare_conversation_history(
            conversation_history,
            errors=errors,
            llm_options=llm_options,
            llm_client=llm_client,
        )


    # ============================================================
    # 各阶段私有方法
    # ============================================================

    def should_use_llm_planner(
        self,
        plan: QuestionPlan,
        llm_client: Any | None,
    ) -> bool:
        return qa_retrieval.should_use_llm_planner(
            plan,
            llm_client,
            enable_llm_planner=self.enable_llm_planner,
        )

    def _should_use_llm_planner(
        self,
        plan: QuestionPlan,
        llm_client: Any | None,
    ) -> bool:
        return self.should_use_llm_planner(
            plan,
            llm_client,
        )

    def build_hyde_query(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> HydeQuery:
        return qa_retrieval.build_hyde_query(
            question,
            plan,
            errors,
            llm_options,
            llm_client,
            enable_hyde=self.enable_hyde,
            hyde_max_chars=self.hyde_max_chars,
            hyde_query_mode=self.hyde_query_mode,
        )

    def _build_hyde_query(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> HydeQuery:
        return self.build_hyde_query(
            question,
            plan,
            errors,
            llm_options,
            llm_client,
        )

    def hyde_retrieval_query(
        self,
        question: str,
        hyde_query: HydeQuery | None,
    ) -> str:
        return qa_retrieval.hyde_retrieval_query(
            question,
            hyde_query,
        )

    def _hyde_retrieval_query(
        self,
        question: str,
        hyde_query: HydeQuery | None,
    ) -> str:
        return self.hyde_retrieval_query(
            question,
            hyde_query,
        )

    def generate_display_cypher(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> GeneratedCypher:
        return qa_retrieval.generate_display_cypher(
            question,
            plan,
            errors,
            llm_options,
            llm_client,
            enable_llm_cypher=self.enable_llm_cypher,
            graph_backend=self.graph_backend,
            graph_limit=self.graph_limit,
        )

    def _generate_display_cypher(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> GeneratedCypher:
        return self.generate_display_cypher(
            question,
            plan,
            errors,
            llm_options,
            llm_client,
        )

    def query_graph(
        self,
        generated: GeneratedCypher,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[dict[str, Any]]:
        return qa_retrieval.query_graph(
            generated,
            plan,
            errors,
            csv_graph=self.csv_graph,
            graph_backend=self.graph_backend,
            graph_client=self.graph_client,
            graph_limit=self.graph_limit,
            dynamic_graph_query=self.dynamic_graph_query,
        )

    def _query_graph(
        self,
        generated: GeneratedCypher,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[dict[str, Any]]:
        return self.query_graph(
            generated,
            plan,
            errors,
        )

    def search_rag(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[RagHit]:
        return qa_retrieval.search_rag(
            question,
            plan,
            errors,
            rag_index=self.rag_index,
            rag_top_k=self.rag_top_k,
            rerank_top_n=self.rerank_top_n,
            status=self.status,
        )

    def _search_rag(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[RagHit]:
        return self.search_rag(
            question,
            plan,
            errors,
        )

    def search_research(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[ResearchHit]:
        return qa_retrieval.search_research(
            question,
            plan,
            errors,
            evidence_top_n=self.evidence_top_n,
            rerank_top_n=self.rerank_top_n,
            research_memory=self.research_memory,
            status=self.status,
        )

    def _search_research(
        self,
        question: str,
        plan: QuestionPlan,
        errors: list[str],
    ) -> list[ResearchHit]:
        return self.search_research(
            question,
            plan,
            errors,
        )

    def contextualize_question(
        self,
        question: str,
        history: list[dict[str, str]],
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> str:
        return qa_context.contextualize_question(
            question,
            history,
            errors,
            llm_options,
            llm_client,
            contextualizer_mode=self.contextualizer_mode,
        )

    def _contextualize_question(
        self,
        question: str,
        history: list[dict[str, str]],
        errors: list[str],
        llm_options: dict[str, Any],
        llm_client: Any | None,
    ) -> str:
        return self.contextualize_question(
            question,
            history,
            errors,
            llm_options,
            llm_client,
        )

    def generate_answer(
        self,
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
    ) -> tuple[str, str]:
        return qa_generation.generate_answer(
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
            mode=self.mode,
        )

    def _generate_answer(
        self,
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
    ) -> tuple[str, str]:
        return self.generate_answer(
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
        )

    def generate_answer_stream(
        self,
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
    ) -> Iterator[dict[str, Any]]:
        return qa_generation.generate_answer_stream(
            question,
            contextual_question,
            history,
            plan,
            graph_records,
            evidence_cards,
            errors,
            llm_options,
            llm_client,
            thinking_enabled=thinking_enabled,
            generation_diagnostics=generation_diagnostics,
            mode=self.mode,
        )

    def _generate_answer_stream(
        self,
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
    ) -> Iterator[dict[str, Any]]:
        return self.generate_answer_stream(
            question,
            contextual_question,
            history,
            plan,
            graph_records,
            evidence_cards,
            errors,
            llm_options,
            llm_client,
            thinking_enabled=thinking_enabled,
            generation_diagnostics=generation_diagnostics,
        )


# ============================================================
# 模块级辅助函数
# ============================================================


def record_timing(timings_ms: dict[str, float], name: str, started_at: float) -> None:
    """记录阶段耗时到 timings 字典。

    Args:
        timings_ms: 耗时字典（可变）
        name: 阶段名称
        started_at: 阶段开始时间（time.perf_counter）
    """
    timings_ms[name] = round((time.perf_counter() - started_at) * 1000, 2)
