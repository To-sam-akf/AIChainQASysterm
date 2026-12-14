"""Public projections shared by HTTP responses, exports and event streams.

Source redaction resolves the read-only source reader through ``api_deps`` at
call time so the canonical dependency remains the single patch/test point.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

from aika import api_deps


def _nodes(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from _nodes(item)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def has_dynamic_source(value):
    return (any('knowledge:' in text for text in _strings(value))
            or any(key in node for node in _nodes(value) for key in ('document_id', 'source_id')))


def source_policy_inputs(conversation):
    """Scan all legacy locators without JSON-encoding the historical events."""
    conversation = {"turns": [turn for turn in conversation.get("turns", [])
                              if turn.get("research_enabled") is not False]}
    ids = {match for text in _strings(conversation)
           for match in re.findall(r'knowledge:([0-9a-f]{32})', text)}
    dynamic_ids = set(ids)
    for node in _nodes(conversation):
        for key in ('document_id', 'report_id', 'source_id'):
            value = node.get(key)
            if isinstance(value, str) and re.fullmatch(r'[0-9a-f]{32}', value):
                ids.add(value)
                if key != 'report_id':
                    dynamic_ids.add(value)
    if not ids:
        return set(), {}
    service = api_deps.source_reader()
    with service.store.pool.connection() as c:
        rows = c.execute("SELECT document_id, deleted_at, active_version FROM knowledge_documents WHERE document_id = ANY(%s)", (list(ids),)).fetchall()
    found = {r['document_id'] for r in rows}
    deleted = (dynamic_ids - found) | {r['document_id'] for r in rows
               if 'deleted_at' not in r or r['deleted_at'] is not None}
    active = {r['document_id']: str(r['active_version']) for r in rows
              if r.get('active_version') is not None and r['document_id'] not in deleted}
    return deleted, active


def legacy_turn_policy(turn, deleted, active_versions):
    from aika.research_runtime import source_dependencies
    versions = {(source.source_id,source.version) for source in source_dependencies(turn)
                if source.source_id in active_versions}
    affected = False
    for node in _nodes(turn):
        source, version = node.get('source_id'), node.get('version')
        if source in active_versions and version is not None:
            versions.add((source, str(version)))
        ref = ' '.join(str(node.get(key) or '') for key in
                       ('semantic_ref_id', 'chunk_id', 'source', 'source_title', 'source_url', 'report_id'))
        affected = affected or any(str(node.get(key) or '') in deleted for key in
                                  ('document_id', 'report_id', 'source_id')) or any('knowledge:' + item in ref for item in deleted)
    stale = [{'source_id': doc, 'saved_version': version, 'active_version': active_versions[doc]}
             for doc, version in sorted(versions) if doc in active_versions and version != active_versions[doc]]
    return affected, stale


def redact_deleted_sources(conversation: dict[str, Any]) -> dict[str, Any]:
    """Hide persisted evidence excerpts when their source has been deleted."""
    deleted, active_versions = source_policy_inputs(conversation)
    result = copy.deepcopy(conversation)
    for turn in result.get("turns", []):
        if turn.get("research_enabled") is False:
            continue
        graph_dependencies = [node for node in _nodes(turn) if node.get('graph_source_dependency') is not None
                              or str(node.get('source_id','')).startswith('dg_')]
        graph_invalid = False
        if graph_dependencies:
            try:
                from aika.research_runtime import live_source_status,source_dependencies
                dependencies=[source.model_dump() for source in source_dependencies(turn)
                              if source.source_id.startswith('dg_')]
                source_store = api_deps.source_reader().store
                graph_invalid = any(live_source_status(source, retrieval_store=source_store) != 'valid'
                                    for source in dependencies)
            except Exception:
                graph_invalid = True
        try:
            _, stale = legacy_turn_policy(turn, deleted, active_versions)
        except Exception:
            if not graph_dependencies:
                raise
            stale = []
            graph_invalid = True
        affected = graph_invalid
        def scrub(value):
            nonlocal affected
            if isinstance(value, list):
                return [scrub(item) for item in value]
            if not isinstance(value, dict):
                return value
            ref = " ".join(str(value.get(key) or "") for key in ("semantic_ref_id", "chunk_id", "source", "source_title", "source_url", "report_id"))
            doc_ids = {str(value.get(key) or "") for key in ("document_id", "report_id", "source_id")}
            if doc_ids.intersection(deleted) or any(f"knowledge:{item}" in ref for item in deleted):
                affected = True
                for field in ("evidence", "evidence_span", "text", "snippet", "raw_text", "source_data"):
                    if value.get(field):
                        value[field] = "来源已删除"
                value["source_deleted"] = True
                value["source"] = "来源已删除"
            return {key: scrub(item) for key, item in value.items()}
        scrubbed = scrub(turn)
        turn.clear()
        turn.update(scrubbed)
        if affected:
            # A paraphrase, numeric conclusion, or split delta can leak a deleted
            # source without containing its verbatim excerpt. Hide the entire
            # derived turn instead of attempting substring replacement.
            def hide(value):
                if isinstance(value, list):
                    return [hide(item) for item in value]
                if isinstance(value, dict):
                    return {key: hide(item) for key, item in value.items()}
                if isinstance(value, str):
                    return "[图谱来源已失效或暂无法核验]" if graph_invalid else "[来源已删除]"
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    return None
                return value
            turn["answer"] = "[图谱来源已失效或暂无法核验，相关研究成果已隐藏]" if graph_invalid else "[来源已删除，相关研究成果已隐藏]"
            if turn.get("error"):
                turn["error"] = "[来源已删除，相关研究成果已隐藏]"
            if isinstance(turn.get("result"), dict):
                turn["result"] = hide(turn["result"])
            for event in turn.get("events", []):
                for key in set(event) - {"type", "seq", "role_id", "step_id", "status"}:
                    event[key] = hide(event[key])
            # Plan items and manifests can themselves contain derived text.
            turn.pop("research", None)
            turn["source_redacted"] = True
            if graph_invalid:
                turn["source_unavailable"] = True
        elif stale:
            turn["source_stale"] = True
            turn["source_versions"] = stale
            warning = "\n\n来源版本提示：部分依据已有新版本；本轮结论保留原资料版本和适用时期，尚未按新版本重新核验。"
            turn["answer"] = str(turn.get("answer") or "") + warning
            if isinstance(turn.get("result"), dict):
                turn["result"]["answer"] = turn["answer"]
    return result


def agent_task_markdown(task: dict[str, Any]) -> str:
    final_outputs = task.get("final_outputs") if isinstance(task.get("final_outputs"), dict) else {}
    research_outputs = task.get("research_outputs") if isinstance(task.get("research_outputs"), dict) else {}
    report = research_outputs.get("report") if isinstance(research_outputs, dict) else {}
    if not isinstance(report, dict):
        report = {}
    title = str(final_outputs.get("report_title") or report.get("title") or task.get("title") or "Agent 研究任务")
    report_markdown = str(final_outputs.get("report_markdown") or report.get("markdown") or final_outputs.get("qa_answer") or "")
    task_type = str(final_outputs.get("task_type") or task.get("task_type") or "")
    task_label = str(final_outputs.get("task_label") or task_type or "Agent 任务")
    lines = [
        f"# {title}",
        "",
        f"- 任务 ID：{task.get('task_id', '')}",
        f"- 任务类型：{task_label}（{task_type}）",
        f"- 状态：{task.get('status', '')}",
        f"- 用户目标：{task.get('goal', '')}",
        f"- 更新时间：{task.get('updated_at', '')}",
        "",
    ]
    task_outputs = research_outputs.get("task_outputs") if isinstance(research_outputs, dict) else {}
    task_output_markdown = agent_task_outputs_markdown(task_outputs if isinstance(task_outputs, dict) else {})
    if task_output_markdown:
        lines.extend([task_output_markdown, ""])
    if report_markdown:
        lines.extend([report_markdown, ""])
    gaps = research_outputs.get("evidence_gaps") if isinstance(research_outputs, dict) else []
    if isinstance(gaps, list) and gaps:
        lines.extend(["## 证据缺口", ""])
        for gap in gaps:
            if isinstance(gap, dict):
                lines.append(f"- {gap.get('gap', '')}（{gap.get('priority', '')}）")
        lines.append("")
    return "\n".join(lines)


def agent_task_outputs_markdown(task_outputs: dict[str, Any]) -> str:
    if not task_outputs:
        return ""
    schema_type = str(task_outputs.get("schema_type") or "")
    lines = ["## 任务结构化输出", "", f"- Schema：{schema_type or 'unknown'}", ""]
    title_map = {
        "compare_table": "公司对比表",
        "common_drivers": "共同驱动",
        "differences": "差异点",
        "risk_differences": "风险差异",
        "profile": "公司画像",
        "business_position": "业务卡位",
        "technology_products": "产品/技术",
        "indicators": "指标证据",
        "risks": "风险",
        "risk_checklist": "风险清单",
        "counter_evidence": "反证/边界",
        "follow_up_indicators": "跟踪指标",
        "evidence_gaps": "证据缺口",
        "missing_companies": "缺失公司证据",
        "missing_metrics": "缺失指标证据",
        "missing_risks": "缺失风险证据",
        "suggested_sources": "建议补充来源",
        "evidence_index": "证据索引",
    }
    for key, title in title_map.items():
        value = task_outputs.get(key)
        block = markdown_value_preview(value)
        if block:
            lines.extend([f"### {title}", "", block, ""])
    return "\n".join(lines).strip()


def markdown_value_preview(value: Any) -> str:
    if isinstance(value, dict):
        rows = value.get("rows")
        if isinstance(rows, list):
            return markdown_value_preview(rows)
        items = [(str(key), str(item)) for key, item in value.items() if item not in (None, "", [], {})]
        return "\n".join(f"- {key}：{item}" for key, item in items[:8])
    if isinstance(value, list):
        lines: list[str] = []
        for item in value[:8]:
            if isinstance(item, dict):
                text = str(
                    item.get("gap")
                    or item.get("risk")
                    or item.get("risks")
                    or item.get("evidence")
                    or item.get("indicator")
                    or item.get("business_position")
                    or item.get("suggested_source")
                    or item.get("company")
                    or item.get("scope")
                    or item
                )
                extra = str(item.get("citation_id") or item.get("priority") or "")
                lines.append(f"- {text}" + (f"（{extra}）" if extra else ""))
            elif item:
                lines.append(f"- {item}")
        return "\n".join(lines)
    if isinstance(value, str):
        return value
    return ""
