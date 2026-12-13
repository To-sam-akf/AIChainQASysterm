"""Rebuildable, source-bound conversation memory. No model or retrieval calls.

Only user statements become constraints; research answers are represented by
identities and status, never promoted to facts. Cached entries are accepted only
when their source bytes and schema agree. No source messages are rewritten.
"""
from __future__ import annotations

import re
from aika.research_plan import digest
from aika.question_planner import extract_companies, normalize_topic

VERSION = 1
MEMORY_PREFIX = "会话约束原文（仅供理解上下文；当前用户问题与明确纠正优先，冲突旧条件不得沿用；旧回答不是事实依据）：\n"


def _entry(turn, index):
    text = turn.get("question", "")
    normalized = normalize_topic(text)
    def position(name):
        from aika import question_planner
        positions = [normalized.find(normalize_topic(alias)) for alias in question_planner.company_lookup().aliases_by_company.get(name, (name,))
                     if normalize_topic(alias) and normalize_topic(alias) in normalized]
        return min(positions, default=len(normalized))
    companies = sorted(extract_companies(text), key=position)
    return {"turn_id": turn.get("task_id") or f"legacy-{index}",
            "source_digest": digest(text), "quote": text,
            "companies": companies,
            "periods": list(dict.fromkeys(re.findall(r"(?:19|20)\d{2}(?:年(?:度)?)?", text))),
            "units": list(dict.fromkeys(re.findall(r"亿元|万元|人民币|美元|百分比|百分点|%|兆瓦|MW|GW|千瓦时", text))),
            "correction": bool(re.search(r"更正|改为|改成|纠正|不是.+是|只看|以.+为准", text)),
            "cancel": bool(re.search(r"取消.*(?:问题|追问)|不用回答|不必回答", text))}


def build_session_memory(conversation, cached=None):
    turns = conversation.get("turns", [])
    reusable = {}
    if (isinstance(cached, dict) and cached.get("version") == VERSION and isinstance(cached.get("sources"), list)
            and cached.get("revision") == digest({k: v for k, v in cached.items() if k != "revision"})):
        reusable = {entry.get("turn_id"): entry for entry in cached.get("sources", []) if isinstance(entry, dict)}
    sources, refs, questions, source_states = [], [], [], []
    active, ambiguous, company_order = {}, [], []
    corrections = []
    for index, turn in enumerate(turns):
        if not turn.get("question") or turn.get("management_ledger"):
            continue
        identity = turn.get("task_id") or f"legacy-{index}"
        existing = reusable.get(identity)
        entry = existing if (existing and existing.get("source_digest") == digest(turn["question"])
                             and existing.get("quote") == turn["question"]) else _entry(turn, index)
        sources.append(entry)
        if len(entry["companies"]) > 1 and not re.search(r"如果|假如|假设", entry["quote"]):
            company_order = list(entry["companies"])
        for field in ("companies", "periods", "units"):
            values = entry[field]
            if values:
                previous = active.get(field)
                # Explicit single-condition correction replaces the previous
                # value. Multiple values remain a set, not a guessed scalar.
                if previous and values != previous["values"] and (not entry["correction"] or re.search(r"如果|假如|假设|是否", entry["quote"])):
                    ambiguous.append({"field": field, "values": values, "source_turn_id": entry["turn_id"]})
                    continue
                active[field] = {"values": values, "source_turn_id": entry["turn_id"]}
                if entry["correction"] and previous and previous != active[field]:
                    corrections.append({"field": field, "replaces": previous, "current": active[field]})
        raw = turn.get("research") or {}
        source_states.append({"turn_id": entry["turn_id"], "status": turn.get("status"),
            "manifest_digest": digest(raw.get("manifest", {})), "invalidated_digest": digest(raw.get("invalidated_artifacts", {})),
            "verification": ((turn.get("result") or {}).get("verification") or {}).get("status"),
            "answer_digest": digest(turn.get("answer", ""))})
        if raw.get("manifest"):
            for aid, artifact in raw["manifest"].items():
                if artifact.get("type") not in {"draft", "final_result"}:
                    continue
                if aid in raw.get("invalidated_artifacts", {}) or not artifact.get("available", True):
                    continue
                refs.append({"task_id": turn.get("task_id"), "artifact_id": aid,
                             "status": turn.get("status"), "outcome": raw.get("outcome"),
                             "content_hash": artifact["content_hash"], "verification":
                                 ((turn.get("result") or {}).get("verification") or {}).get("status", "unverified")})
        verification = (turn.get("result") or {}).get("verification") or {}
        answered = bool(turn.get("answer") and turn.get("status") == "completed" and
                        (verification.get("status") == "pass" and raw.get("outcome") == "complete" if raw else
                         (turn.get("result") or {}).get("answer_type") != "conversation" or
                         (turn.get("result") or {}).get("diagnostics", {}).get("ordinary_answered", False)))
        if entry["cancel"] and questions:
            # Unqualified cancellation targets only the latest open question;
            # older or ambiguous references remain open for clarification.
            if not re.search(r"之前|早先|第.+个", entry["quote"]):
                previous_open = next((q for q in reversed(questions) if q["status"] == "open"), None)
                if previous_open:
                    previous_open["status"] = "cancelled"
        questions.append({"source_turn_id": entry["turn_id"],
                          "status": "cancelled" if entry["cancel"] else "answered" if answered else "open"})
    payload = {"version": VERSION,
            "covered_turn_ids": [entry["turn_id"] for entry in sources],
            "source_digest": digest({"sources": sources, "source_states": source_states}), "sources": sources, "source_states": source_states,
            "goal": sources[-1] if sources else None, "constraints": active,
            "corrections": corrections, "ambiguities": ambiguous, "company_order": company_order,
            "open_questions": questions, "artifact_refs": refs}
    return {**payload, "revision": digest(payload)}


def memory_history(memory):
    """Lossless user provenance; long assistant bodies never enter this view."""
    import json
    if not memory["sources"]:
        return []
    payload = {key: memory[key] for key in ("constraints", "corrections", "ambiguities", "company_order", "sources", "open_questions", "artifact_refs")}
    if "context_source_ids" in memory:
        allowed = set(memory["context_source_ids"])
        payload["sources"] = [entry for entry in memory["sources"] if entry["turn_id"] in allowed]
        payload["omitted_source_ids"] = [entry["turn_id"] for entry in memory["sources"] if entry["turn_id"] not in allowed]
    return [{"role": "user", "content": MEMORY_PREFIX + json.dumps(
        payload,
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))}]


def select_memory_context(memory, question, *, count, high_water, low_water):
    """Discard only irrelevant, answered user history after the high-water mark.

    No summarizer calls or guesses: constraints, corrections, unresolved items
    and original ordered companies retain their verbatim provenance. Explicit
    thresholds support hysteresis; the default caller uses the configured hard
    ceiling for both until a measured proactive policy is selected.
    """
    if type(high_water) is not int or type(low_water) is not int or not 0 < low_water <= high_water:
        raise ValueError("Invalid memory high/low watermarks")
    import json
    result = {**memory, "context_source_ids": [s["turn_id"] for s in memory["sources"]]}
    def size():
        return count(json.dumps(memory_history(result), ensure_ascii=False))
    before = size()
    if before > high_water:
        protected = {row["source_turn_id"] for row in memory["constraints"].values()}
        protected.update(row["source_turn_id"] for row in memory["open_questions"] if row["status"] == "open")
        for correction in memory["corrections"]:
            protected.update([correction["replaces"]["source_turn_id"], correction["current"]["source_turn_id"]])
        protected.update(row["source_turn_id"] for row in memory["ambiguities"])
        if memory["sources"]:
            protected.add(memory["sources"][-1]["turn_id"])
        order_source = next((row for row in reversed(memory["sources"]) if row["companies"] == memory["company_order"]), None)
        if order_source:
            protected.add(order_source["turn_id"])
        terms = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{2}", question))
        for row in memory["sources"]:
            if size() <= low_water:
                break
            if row["turn_id"] in protected or terms & set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]{2}", row["quote"])):
                continue
            result["context_source_ids"].remove(row["turn_id"])
    result["context_diagnostics"] = {"before_tokens": before, "after_tokens": size(), "high_water": high_water,
                                     "low_water": low_water, "count_kind": getattr(count, "kind", "estimated"),
                                     "strategy": "verbatim_source_selection", "summary_calls": 0}
    result["revision"] = digest({k: v for k, v in result.items() if k != "revision"})
    return result


def contextual_question(question, memory):
    """Resolve ordinal references using original company order, never search rank."""
    if not memory.get("sources"):
        return question
    ordinal = re.search(r"第([一二三四五六七八九十1-9])家", question)
    companies = memory.get("company_order") or memory.get("constraints", {}).get("companies", {}).get("values", [])
    from aika.qa_context import question_needs_context
    selected = []
    if ordinal:
        value = ordinal[1]
        index = int(value) - 1 if value.isdigit() else "一二三四五六七八九十".index(value)
        if index >= len(companies):
            from aika.research_operations import OperationBlocked
            raise OperationBlocked("config_incompatible", "无法确定序号指代，请明确公司名称")
        selected = [companies[index]]
    elif not extract_companies(question) and question_needs_context(question):
        selected = memory.get("constraints", {}).get("companies", {}).get("values", [])
    constraints = memory.get("constraints", {})
    suffix = []
    if selected:
        suffix.append("研究对象：" + "、".join(selected))
    if question_needs_context(question) or ordinal:
        if not re.search(r"(?:19|20)\d{2}", question):
            suffix.extend(constraints.get("periods", {}).get("values", []))
        if not re.search(r"亿元|万元|美元|百分比|百分点|%|MW|GW", question):
            suffix.extend(constraints.get("units", {}).get("values", []))
    return question + ("；沿用条件：" + "，".join(suffix) if suffix else "")


def validate_frozen_memory(memory, conversation):
    if not isinstance(memory, dict) or memory.get("version") != VERSION or not isinstance(memory.get("sources"), list):
        raise ValueError("Unsupported frozen session memory")
    authoritative = {_entry(turn, index)["turn_id"]: _entry(turn, index)
                     for index, turn in enumerate(conversation.get("turns", [])) if turn.get("question")}
    if any(authoritative.get(entry.get("turn_id")) != entry for entry in memory["sources"]):
        raise ValueError("Frozen memory source changed or disappeared")
    if memory.get("source_digest") != digest({"sources": memory["sources"], "source_states": memory.get("source_states")}) or memory.get("revision") != digest({k: v for k, v in memory.items() if k != "revision"}):
        raise ValueError("Frozen memory digest mismatch")


def ordinary_answer(question, memory):
    if re.fullmatch(r"(?:你好|您好|嗨|hello|hi|谢谢|多谢|晚安)[！!。 .～~]*", question, re.I):
        return "你好！可以继续对话；需要检索资料并核验证据时，请打开“研究流程”后发送问题。" if "谢" not in question else "不客气。"
    if re.search(r"(?:刚才|之前|我)(?:说|提|要求).*(?:什么|哪些)|我的(?:条件|要求)", question):
        quotes = [entry["quote"] for entry in memory["sources"]]
        return ("你在本会话提出过：\n\n" + "\n\n".join(quotes)) if quotes else "本会话还没有更早的要求。"
    return "本轮未执行研究，尚未检索资料或核验证据。需要有来源支撑的事实或分析时，请打开“研究流程”后重新提交。"
