"""Persistent conversation storage for the web/API frontends."""

from __future__ import annotations

import json
import copy
import hashlib
import logging
import re
import uuid
import threading
from contextvars import ContextVar
from functools import wraps
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from aika.research_checkpoint import ResearchUpdates, merge_updates, snapshot_updates
from aika.research_workspace import (
    ResearchWorkspace, WorkspaceError, atomic_write, decode_json, encode_json,
    sync_directory, validate_component,
)

from aika.research_state import (
    ACTIVE, FailureInfo, ResearchState, StateConflict, inspect_research, resumed,
    revised, role_step_id, transition, validate_successor, readable_research,
)
from aika.research_protocol import last_seq, state_index, transition_events


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONVERSATION_DIR = ROOT_DIR / "data" / "conversations"
logger = logging.getLogger(__name__)


class ConversationNotFoundError(KeyError):
    """Raised when a conversation id cannot be resolved to a stored file."""


class ConversationConflictError(ValueError):
    """An active task or a conflicting request prevents this operation."""


class ResearchRevisionConflict(ConversationConflictError):
    """Only this conflict can be retried without repeating external work."""


class InactiveAttemptError(ConversationConflictError):
    """An obsolete execution must stop, without treating corruption as cancel."""


class RecoveryConflict(ConversationConflictError):
    def __init__(self, message, current=None):
        super().__init__(message)
        self.current = current or {}


class InvalidConversationError(ValueError):
    """Raised when a conversation id or stored payload is invalid."""


_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_STORE_HEALTH = {}
_STORE_SCOPE = ContextVar("conversation_store_scope", default=None)
_STORE_EXTERNAL_CALLS = ContextVar("conversation_store_external_calls", default=0)


@dataclass(frozen=True)
class _ReadHealth:
    """Detached read fence; never used as a write/verification credential."""

    disabled: bool
    diagnostics: tuple
    observations: dict
    uncertain: dict | None


@dataclass
class _LoadedCommit:
    """A private, single-use baseline; never a cached workspace verification."""

    scope: object
    store: object
    path: Path
    before: dict
    current: ResearchState
    file_identity: tuple
    external_calls: int
    active: bool = True

    def take(self, store, path):
        if (not self.active or self.scope is None or self.store is not store or self.path != path
                or self.scope != _STORE_SCOPE.get() or self.scope[2] != threading.get_ident()):
            raise ConversationConflictError("存储局部上下文已失效")
        self.active = False
        if _file_identity(path) != self.file_identity:
            raise ResearchRevisionConflict("锁域内会话文件已变化，必须重新加载")
        return self.before


def _file_identity(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def conversation_locked(method):
    @wraps(method)
    def wrapped(self, conversation_id, *args, **kwargs):
        self._validate_id(conversation_id)
        path = self._path_for_id(conversation_id) or self._new_path(conversation_id)
        key = str(path.resolve())
        with _LOCKS_GUARD:
            lock = _LOCKS.setdefault(key, threading.RLock())
        from aika.commit_notifications import defer_notifications
        with defer_notifications():
            with lock:
                token = _STORE_SCOPE.set((self, key, threading.get_ident(), object()))
                external_token = _STORE_EXTERNAL_CALLS.set(0)
                try:
                    return method(self, conversation_id, *args, **kwargs)
                finally:
                    _STORE_SCOPE.reset(token)
                    _STORE_EXTERNAL_CALLS.reset(external_token)
    return wrapped


@dataclass(frozen=True)
class ConversationSummary:
    id: str
    title: str
    created_at: str
    updated_at: str
    turn_count: int
    preview: str
    pinned: bool = False
    deletion: dict[str, Any] | None = None
    unfinished_tasks: list[dict[str, Any]] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "turn_count": self.turn_count,
            "preview": self.preview,
            "pinned": self.pinned,
            "unfinished_tasks": self.unfinished_tasks or [],
            **({"deletion": self.deletion} if self.deletion is not None else {}),
        }


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def short_text(value: str, limit: int = 42) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 0)] + "..."


def conversation_messages_from_turns(turns: list[dict[str, Any]]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for turn in turns:
        if turn.get("status", "completed") != "completed" or turn.get("source_redacted"):
            continue
        question = str(turn.get("question") or "").strip()
        answer = str(turn.get("answer") or "").strip()
        if question:
            messages.append({"role": "user", "content": question})
        if answer:
            messages.append({"role": "assistant", "content": answer})
    return messages


def conversation_markdown(conversation: dict[str, Any], *, research_config_fingerprint: str | None = None) -> str:
    turns = list(conversation.get("turns") or [])
    lines = [
        "# AI算力产业链知识图谱问答记录",
        "",
        f"- 标题：{conversation.get('title') or title_from_turns(turns)}",
        f"- 保存时间：{now_iso()}",
        f"- 对话轮次：{len(turns)}",
        "",
    ]
    for index, turn in enumerate(turns, start=1):
        result = turn.get("result") or {}
        contextual_question = result.get("contextual_question", turn.get("question", ""))
        lines.extend(
            [
                f"## 第 {index} 轮",
                "",
                f"**用户问题**：{turn.get('question', '')}",
                "",
                "**研究流程**：" + ("关（普通会话，未执行研究）" if turn.get("research_enabled") is False else "开"),
                "",
            ]
        )
        if contextual_question and contextual_question != turn.get("question"):
            lines.extend([f"**上下文改写**：{contextual_question}", ""])
        if turn.get("task_id") and turn.get("research_enabled") is not False:
            lines.extend([f"**任务状态**：{turn.get('status', 'completed')}", ""])
            _, recovery = inspect_research(turn, conversation_id=conversation.get("id"),
                                           expected_config_fingerprint=research_config_fingerprint)
            info = turn.get("recovery") or recovery.model_dump(mode="json")
            lines.extend([f"**继续状态**：{info['reason_code']}；{info['public_message']}", ""])
            if isinstance(turn.get("research"), dict):
                lines.extend([f"**研究结果覆盖**：{turn['research'].get('outcome') or '尚未结束'}", ""])
            for event in turn.get("events", []) if isinstance(turn.get("events", []), list) else []:
                if not isinstance(event, dict):
                    continue
                if event.get("type") == "role_event":
                    from aika.agents.roles import ROLE_BY_ID
                    name = ROLE_BY_ID.get(event["role_id"], {}).get("name", event["role_id"])
                    lines.append(f"- {name} · {event['status']}：{event.get('summary', '')}")
            lines.append("")
        lines.extend([f"**助手回答**：{turn.get('answer', '')}", ""])
        snapshot = turn.get("research_snapshot") or {}
        items = snapshot.get("plan", {}).get("items", [])
        if items:
            lines.extend(["**研究计划**", ""])
            for item in items:
                lines.append(f"- {item.get('company') or item.get('kind', '')} · {item.get('status', '')}：{item.get('goal', '')}；"
                             f"依赖={','.join(item.get('dependencies', [])) or '无'}；缺口={len(item.get('gap_refs', []))}")
            lines.append("")
        if turn.get("error"):
            lines.extend([f"**失败或受阻原因**：{turn['error']}", ""])
        for attempt in snapshot.get("attempts", []):
            lines.append(f"- 执行批次 {attempt.get('attempt_id')}：{attempt.get('status')}" +
                         (f"；{attempt['error'].get('public_message', '')}" if attempt.get('error') else ""))
        for operation in snapshot.get("resume_operations", []):
            lines.append(f"- 恢复请求 {operation.get('request_id')}：{operation.get('outcome')}" +
                         (f"；{operation['failure'].get('public_message', '')}" if operation.get('failure') else ""))
        if snapshot.get("import_selection"):
            lines.extend(["", "**导入来源**：" + json.dumps(snapshot["import_selection"], ensure_ascii=False), ""])
        research = turn.get("research") if isinstance(turn.get("research"), dict) else {}
        registry = research.get("citation_registry")
        registry = registry if isinstance(registry, dict) else {}
        if registry:
            cards = {card.get("citation_id"): card for card in result.get("evidence_cards", [])
                     if isinstance(card, dict) and isinstance(card.get("citation_id"), str)}
            manifest = research.get("manifest")
            manifest = manifest if isinstance(manifest, dict) else {}
            valid_uid = lambda value: isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
            by_uid = {entry.get("evidence_uid"): entry for entry in manifest.values()
                      if isinstance(entry, dict) and valid_uid(entry.get("evidence_uid"))}
            lines.extend(["**固定引用登记**", ""])
            citations = [key for key in registry if isinstance(key, str) and re.fullmatch(r"E[1-9][0-9]*", key) and valid_uid(registry[key])]
            if len(citations) != len(registry):
                lines.append("引用登记含损坏或不兼容条目，已保留原文件，可通过 JSON 导出排查。")
            for citation in sorted(citations, key=lambda value: int(value[1:])):
                uid, card = registry[citation], cards.get(citation, {})
                entry = by_uid.get(uid, {})
                lines.append(f"- [{citation}] evidence_uid={uid}；原文对象={entry.get('original_object_hash') or entry.get('content_hash') or 'unknown'}；"
                             f"来源={card.get('source') or 'unknown'}；页码={card.get('page') or 'unknown'}；"
                             f"适用时期={card.get('period') or 'unknown'}；发布日期={card.get('published_at') or 'unknown'}")
            lines.append("")
    return "\n".join(lines)


def conversation_json(conversation: dict[str, Any]) -> str:
    payload = dict(conversation)
    payload["saved_at"] = now_iso()
    return json.dumps(payload, ensure_ascii=False, indent=2)


def title_from_turns(turns: list[dict[str, Any]]) -> str:
    first_question = next((str(turn.get("question") or "").strip() for turn in turns if turn.get("question")), "")
    return short_text(first_question, 28) if first_question else "新对话"


def preview_from_turns(turns: list[dict[str, Any]]) -> str:
    if not turns:
        return "还没有消息"
    latest = turns[-1]
    return short_text(str(latest.get("question") or latest.get("answer") or ""), 56)


class ConversationStore:
    def __init__(self, directory: Path | str = DEFAULT_CONVERSATION_DIR, *,
                 research_config_fingerprint: str | None = None, local_config=None) -> None:
        self.directory = Path(directory)
        self.research_config_fingerprint = research_config_fingerprint
        self.workspace = ResearchWorkspace(self.directory)
        self.recovery_diagnostics: list[dict[str, str]] = []
        self.local_config = local_config
        # Multiple wrappers share the same single-process directory authority,
        # just as they share the session locks. A new wrapper is not a restart.
        with _LOCKS_GUARD:
            health = _STORE_HEALTH.setdefault(str(self.directory.resolve()), {
                'lock': threading.RLock(), 'observations': {}, 'uncertain': {}, 'disabled': set()})
        self.execution_disabled = health['disabled']
        self._observation_lock = health['lock']
        self._execution_observations = health['observations']
        self._uncertain_commits = health['uncertain']
        self._tail_observations = health.setdefault('tails', {})

    def observe_stream_tail(self, cid, tid, attempt_id, **counts):
        """Local diagnostics, never an acknowledgement or second progress log."""
        with self._observation_lock:
            self._tail_observations[(cid, tid, attempt_id)] = copy.deepcopy(counts)

    def stream_tail_observation(self, cid, tid, attempt_id):
        with self._observation_lock:
            return copy.deepcopy(self._tail_observations.get((cid, tid, attempt_id), {}))

    def observe_execution_failure(self, cid, tid, attempt_id, kind, **counts):
        """Best-effort process-local health, usable even when disk reads fail.

        No text, exception details or second durable progress log is stored.
        """
        with self._observation_lock:
            key = (cid, tid, attempt_id)
            old = self._execution_observations.get(key, {})
            rank = {'cancelled': 0, 'stale_attempt': 0, 'read': 1, 'write': 1,
                    'validation': 1, 'commit_unknown': 2}
            if rank.get(old.get('kind'), -1) > rank.get(kind, -1):
                kind = old['kind']
            self._execution_observations[key] = {**old, 'kind': kind, **counts}
            if kind not in {'cancelled', 'stale_attempt'}:
                self.execution_disabled.add(cid)

    def execution_observation(self, cid, tid, attempt_id):
        with self._observation_lock:
            return dict(self._execution_observations.get((cid, tid, attempt_id), {}))

    def _mark_uncertain(self, path, before, after):
        """Install the read/publication fence before releasing the writer lock."""
        cid = after['id']
        old = {t.get('task_id'): t for t in (before or {}).get('turns', [])}
        affected = {t['task_id']: last_seq(old.get(t['task_id'], {}))
                    for t in after['turns'] if t.get('task_id') and t != old.get(t['task_id'])}
        with self._observation_lock:
            self._uncertain_commits[cid] = {
                'before_bytes': encode_json(before) if before is not None else None,
                'candidate_hash': hashlib.sha256(encode_json(after)).hexdigest(),
                'affected': affected, 'readback': 'unreadable'}
            self.execution_disabled.add(cid)
        for turn in after['turns']:
            if turn.get('task_id') in affected:
                raw = turn.get('research') or {}
                self.observe_execution_failure(cid, turn['task_id'], raw.get('attempt_id'), 'commit_unknown')
        # This is observation, never acknowledgement of crash durability.
        try:
            visible = self._load_path(path)
            digest = hashlib.sha256(encode_json(visible)).hexdigest()
            visibility = ('candidate_visible' if digest == hashlib.sha256(encode_json(after)).hexdigest()
                          else 'original_visible' if before is not None and visible == before else 'different')
        except Exception:
            visibility = 'unreadable'
        with self._observation_lock:
            self._uncertain_commits[cid]['readback'] = visibility

    def _atomic_conversation_write(self, path, before, after):
        from aika.research_workspace import CommitUncertainError
        from aika.research_errors import PersistenceWriteError
        from aika.task_lifecycle import require_flush_deadline
        require_flush_deadline()
        try:
            atomic_write(path, encode_json(after))
            from aika.commit_notifications import committed
            committed(self.directory, after["id"])
        except CommitUncertainError:
            self._mark_uncertain(path, before, after)
            raise
        except OSError as exc:
            raise PersistenceWriteError('会话写入或同步失败') from exc

    def _inspect(self, conversation_id, turn, *, parse_audits=True):
        state, view = inspect_research(turn, conversation_id=conversation_id,
                                      expected_config_fingerprint=self.research_config_fingerprint)
        if state is not None:
            try:
                validate_component(state.task_id)
                validate_component(state.workspace_id)
                self.workspace.verify(state, parse_audits=parse_audits)
            except WorkspaceError as exc:
                from aika.research_state import ResearchView
                return None, ResearchView(can_resume=False, read_only=True,
                    reason_code=exc.reason_code, public_message=str(exc),
                    safe_next_action="保留文件供排查，不要重建或回退阶段")
            if state.status not in ACTIVE and state.status != "completed":
                from aika.research_recovery import local_resume_reason, ACTIONS, MESSAGES
                reason = local_resume_reason(self, state)
                if reason is None and self.local_config:
                    try:
                        _STORE_EXTERNAL_CALLS.set(_STORE_EXTERNAL_CALLS.get() + 1)
                        config = self.local_config()
                        mismatch = any((state.model_id if key == "model_id" else state.effective_config.get(key, value)) != value
                                       for key, value in config.items())
                    except (ValueError, TypeError):
                        mismatch = True
                    if mismatch:
                        reason = "config_incompatible"
                if reason:
                    view = view.model_copy(update={"can_resume": False, "reason_code": reason,
                        "read_only": view.read_only or reason == "checkpoint_invalid",
                        "public_message": MESSAGES[reason], "safe_next_action": ACTIONS[reason]})
                elif state.graph_checkpoint_ref and state.reason_code == "config_incompatible":
                    view = view.model_copy(update={"can_resume": True, "reason_code": "interrupted",
                        "public_message": "检查点可继续，执行时将核验在线条件", "safe_next_action": "继续研究"})
        return state, view

    def _read_health(self, conversation_id):
        with self._observation_lock:
            return _ReadHealth(
                conversation_id in self.execution_disabled,
                tuple(copy.deepcopy(self.recovery_diagnostics)),
                {key: copy.deepcopy(value) for key, value in self._execution_observations.items()
                 if key[0] == conversation_id},
                copy.deepcopy(self._uncertain_commits.get(conversation_id)))

    def _recovery_view(self, conversation_id, turn, *, parse_audits=True, _health=None):
        health = _health if _health is not None else self._read_health(conversation_id)
        view = self._inspect(conversation_id, turn, parse_audits=parse_audits)[1].model_dump(mode="json")
        if turn.get("research_enabled") is False and "research" not in turn:
            status = turn.get("status") or "completed"
            result = turn.get("result")
            diagnostics = result.get("diagnostics") if isinstance(result, dict) else None
            code = diagnostics.get("reason_code") if isinstance(diagnostics, dict) else None
            view.update(can_resume=False, read_only=False,
                reason_code=code or "ordinary_" + str(status),
                public_message=turn.get("error") or ("普通模型正在回复" if status in {"pending", "running"} else "普通对话已保存"),
                safe_next_action="继续普通对话" if status == "completed" else "需要时重新提交普通对话")
        ledger = turn.get("management_ledger")
        operations = ledger.get("operations", []) if isinstance(ledger, dict) else []
        operations = operations if isinstance(operations, list) else []
        if isinstance(ledger, dict) and (ledger.get("reason_code") == "operation_outcome_unknown"
                or any(isinstance(op, dict) and op.get("status") == "unknown"
                       for op in operations)):
            from aika.research_management import UNKNOWN_ACTION
            view.update(can_resume=False, reason_code="operation_outcome_unknown",
                        public_message="资料操作结果尚未确认，请核对已有资料", safe_next_action=UNKNOWN_ACTION)
        elif isinstance(ledger, dict) and turn.get("status") not in ("pending", "running") and turn.get("status") != "completed":
            from aika.research_management import UNKNOWN_ACTION
            view.update(can_resume=False, reason_code="source_unavailable",
                public_message="资料操作已保留，请核对原资料 ID 和版本的处理状态", safe_next_action=UNKNOWN_ACTION)
        raw = turn.get("research") or {}
        if not isinstance(raw, dict):
            raw = {}
        if raw and not raw.get("graph_checkpoint_ref") and turn.get("status") != "completed" and view["reason_code"] != "operation_outcome_unknown":
            from aika.research_recovery import ACTIONS, MESSAGES
            view.update(can_resume=False)
            if not view["read_only"]:
                view.update(reason_code="legacy_no_checkpoint", public_message=MESSAGES["legacy_no_checkpoint"],
                            safe_next_action=ACTIONS["legacy_no_checkpoint"])
        from aika.research_recovery import resume_operations, ACTIONS, MESSAGES
        diagnosed_unreadable = any(item["conversation_id"] == conversation_id and item["reason_code"] == "recovery_read_only"
            and item.get("task_id", turn.get("task_id")) == turn.get("task_id") for item in health.diagnostics)
        if diagnosed_unreadable and turn.get("status") in ("pending", "running") and not view["read_only"]:
            view.update(can_resume=False, read_only=True, reason_code="checkpoint_invalid",
                        public_message=MESSAGES["checkpoint_invalid"], safe_next_action=ACTIONS["checkpoint_invalid"])
        if health.disabled:
            view.update(can_resume=False, reason_code="recovery_write_failed",
                        public_message=MESSAGES["recovery_write_failed"], safe_next_action=ACTIONS["recovery_write_failed"])
        observation = health.observations.get((conversation_id, turn.get('task_id'), raw.get('attempt_id')))
        uncertain = health.uncertain
        uncertain = uncertain if uncertain and turn.get('task_id') in uncertain['affected'] else None
        if observation:
            view['execution_observation'] = observation
            if (observation.get('kind') not in {'cancelled', 'stale_attempt'}
                    and turn.get('status') in {'pending', 'running', 'completed'}):
                view.update(effective_status='interrupted', stored_status=turn.get('status'), can_resume=False)
            if observation.get('kind') == 'commit_unknown':
                view.update(commit_outcome='unknown', can_resume=False,
                    public_message='提交结果尚未确认，已停止后续执行；回读不代表断电持久性已确认')
        if uncertain:
            view.update(effective_status='interrupted', stored_status=turn.get('status'), can_resume=False,
                reason_code='recovery_write_failed', commit_outcome='unknown', readback=uncertain['readback'],
                public_message='提交结果尚未确认，已停止执行；回读不代表断电持久性已确认',
                safe_next_action='保留当前文件，检查存储后重启并核对已有检查点，勿重复提交')
        events = turn.get("events", [])
        if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
            view.update(can_resume=False, read_only=True, reason_code="checkpoint_invalid",
                        public_message=MESSAGES["checkpoint_invalid"], safe_next_action=ACTIONS["checkpoint_invalid"])
        try:
            attempts = resume_operations(turn)
        except ValueError:
            attempts = []
            view.update(can_resume=False, read_only=True, reason_code="checkpoint_invalid",
                        public_message=MESSAGES["checkpoint_invalid"], safe_next_action=ACTIONS["checkpoint_invalid"])
        if attempts and attempts[-1].get("failure") and turn.get("status") != "completed":
            view.update(attempts[-1]["failure"])
        nodes = {"plan", "dispatch", "query_wave", "graphrag_join", "review", "summarize", "generate_answer", "verify_answer", "publish"}
        node = lambda value: value if isinstance(value, str) and value in nodes else None
        last_error = raw.get("last_error") if isinstance(raw.get("last_error"), dict) else {}
        if isinstance(last_error.get("reason_code"), str) and last_error["reason_code"] in ACTIONS:
            reason = last_error["reason_code"]
            view["last_error"] = {"reason_code": reason, "public_message": MESSAGES[reason],
                                  "failure_stage": node(last_error.get("stage")), "safe_next_action": ACTIONS[reason]}
        view.update(last_completed_node=node(raw.get("last_completed_node")), next_node=node(raw.get("next_node")),
                    failure_stage=node(view.get("failure_stage")) or node(last_error.get("stage")))
        if turn.get("status") in ("pending", "running") and (("research" in turn and view["read_only"]) or diagnosed_unreadable or health.disabled):
            view.update(effective_status="interrupted", stored_status=turn["status"])
        elif view["read_only"] and turn.get("status", "completed") not in ("pending", "running", "interrupted", "blocked", "completed", "failed"):
            view.update(effective_status="interrupted", stored_status="invalid")
        from aika.research_recovery import resume_enabled
        view["resume_enabled"] = resume_enabled()
        if view["can_resume"] and not view["resume_enabled"] and turn.get("status") not in ("pending", "running", "completed"):
            # Keep original diagnostics available; this policy is not a persisted failure.
            view["underlying_recovery"] = {k: view[k] for k in ("reason_code", "public_message", "safe_next_action")}
            view.update(can_resume=False, reason_code="resume_disabled",
                public_message="研究继续功能暂未启用，已保存成果仍可查看和导出",
                safe_next_action="保留当前会话，待管理员启用恢复并重启服务后继续")
        return view

    def task_status(self, conversation_id, turn):
        raw = turn.get('research') if isinstance(turn.get('research'), dict) else {}
        observed = self.execution_observation(conversation_id, turn.get('task_id'), raw.get('attempt_id'))
        if (observed and observed.get('kind') not in {'cancelled', 'stale_attempt'}
                and turn.get('status') in {'pending', 'running', 'completed'}):
            return 'interrupted'
        with self._observation_lock:
            uncertain = self._uncertain_commits.get(conversation_id)
            if uncertain and turn.get('task_id') in uncertain['affected']:
                return 'interrupted'
        if turn.get("status") in ("pending", "running") and (conversation_id in self.execution_disabled or any(
                item["conversation_id"] == conversation_id and item.get("task_id", turn.get("task_id")) == turn.get("task_id")
                for item in self.recovery_diagnostics)):
            return self._recovery_view(conversation_id, turn).get("effective_status", turn["status"])
        return turn.get("status", "completed")

    @conversation_locked
    def research_view(self, conversation_id: str, task_id: str) -> dict[str, Any]:
        conversation = self.get(conversation_id)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        if conversation.get("deletion") is not None:
            return self._deletion_view()
        return self._recovery_view(conversation_id, turn)

    @conversation_locked
    def _capture_document(self, conversation_id):
        # get() decodes an owned JSON tree. No writer or process cache holds its
        # nested containers. Capture health under the same conversation lock,
        # in the writer's conversation -> observation lock order.
        return self.get(conversation_id), self._read_health(conversation_id)

    def capture(self, conversation_id: str) -> dict[str, Any]:
        """Capture one committed prefix, then verify/project without writer locks."""
        conversation, health = self._capture_document(conversation_id)
        return self.with_research_views(conversation, parse_audits=False, _health=health)

    @staticmethod
    def _deletion_view():
        return {"can_resume": False, "read_only": True, "reason_code": "deletion_pending",
                "public_message": "会话删除未完成", "safe_next_action": "再次删除以清理残留"}

    def with_research_views(self, conversation, *, parse_audits=True, _health=None):
        # Work from a caller's already-redacted snapshot. Never read object contents into it.
        health = _health if _health is not None else self._read_health(conversation['id'])
        turns = []
        for turn in conversation["turns"]:
            view = self._deletion_view() if conversation.get("deletion") is not None else self._recovery_view(conversation["id"], turn, parse_audits=parse_audits, _health=health)
            uncertain = health.uncertain
            guarded = uncertain and turn.get('task_id') in uncertain['affected']
            baseline = uncertain['before_bytes'] if guarded else None
            if guarded:
                previous = next((t for t in decode_json(baseline)['turns']
                                 if t.get('task_id') == turn.get('task_id')), None) if baseline else None
                # Preserve raw disk records; expose only the confirmed prefix.
                if turn.get('source_redacted') or turn.get('source_unavailable'):
                    # A baseline is private storage, not authority to undo a
                    # caller's source redaction. Keep only its redacted prefix.
                    confirmed = uncertain['affected'][turn['task_id']]
                    turn = {**turn, 'answer': '', 'result': None,
                            'events': [event for event in turn.get('events', [])
                                       if type(event.get('seq')) is int and event['seq'] <= confirmed]}
                else:
                    turn = copy.deepcopy(previous or {**turn, 'events': [], 'answer': '', 'result': None})
                turn = {**turn, 'outcome': None, 'error': view['public_message']}
            elif view.get('effective_status') == 'interrupted' and turn.get('status') == 'completed':
                events = turn.get('events', [])
                stop = next((i for i, e in enumerate(events)
                    if (e.get('type') == 'task' and e.get('status') == 'completed')
                    or (e.get('type') == 'research_state' and e.get('state', {}).get('status') == 'completed')), len(events))
                turn = {**turn, 'events': events[:stop], 'outcome': None, 'result': None, 'error': view['public_message']}
            turns.append({**turn, "recovery": view, "status": view.get("effective_status", turn.get("status", "completed"))})
        return {**conversation, "turns": turns}

    def _research(self, conversation_id, turn):
        state, view = self._inspect(conversation_id, turn)
        if view.read_only:
            raise ConversationConflictError(f"{view.reason_code}: {view.public_message}")
        return state

    def _ensure_writable(self, conversation):
        if conversation.get("deletion") is not None:
            raise ConversationConflictError("会话删除未完成，请再次删除以清理残留")
        for turn in conversation["turns"]:
            if "research" in turn:
                raw = turn["research"]
                if isinstance(raw, dict) and raw.get("schema_version") in {1, 2} and turn.get("status") not in ("pending", "running"):
                    try:
                        legacy = readable_research(raw)
                        if legacy.task_id != turn.get("task_id") or legacy.conversation_id != conversation["id"]:
                            raise ValueError("identity mismatch")
                        continue
                    except ValueError:
                        pass
                self._research(conversation["id"], turn)
            elif turn.get("status", "completed") not in {"pending", "running", "interrupted", "blocked", "completed", "failed"}:
                raise ConversationConflictError("未知任务状态，只能读取原记录")

    def list(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        conversations = []
        for path in self._json_paths():
            try:
                conversations.append(self._load_path(path))
            except (InvalidConversationError, OSError, json.JSONDecodeError):
                self._diagnose(path, "recovery_read_only", "无法读取此会话，原文件已保留")
                continue
        conversations.sort(key=lambda item: (item.get("pinned") is True, str(item.get("updated_at") or item.get("created_at") or "")), reverse=True)
        if limit is not None:
            conversations = conversations[:limit]
        return [self._summary(item).to_dict() for item in conversations]

    def create(self, *, title: str = "") -> dict[str, Any]:
        created_at = now_iso()
        conversation_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        conversation = {
            "id": conversation_id,
            "title": title.strip() or "新对话",
            "created_at": created_at,
            "updated_at": created_at,
            "pinned": False,
            "turns": [],
        }
        self._write(self._new_path(conversation_id), conversation)
        return conversation

    @conversation_locked
    def get(self, conversation_id: str) -> dict[str, Any]:
        path = self._path_for_id(conversation_id)
        if path is None:
            raise ConversationNotFoundError(conversation_id)
        return self._load_path(path)

    @conversation_locked
    def update_title(self, conversation_id: str, title: str) -> dict[str, Any]:
        title = title.strip()
        if not title:
            raise InvalidConversationError("Conversation title cannot be empty")
        conversation, path = self._load_with_path(conversation_id)
        conversation["title"] = short_text(title, 80)
        conversation["updated_at"] = now_iso()
        self._write(path, conversation)
        return conversation

    @conversation_locked
    def update_pinned(self, conversation_id: str, pinned: bool) -> dict[str, Any]:
        conversation, path = self._load_with_path(conversation_id)
        conversation["pinned"] = pinned
        self._write(path, conversation)
        return conversation

    @conversation_locked
    def delete(self, conversation_id: str) -> None:
        path = self._path_for_id(conversation_id)
        if path is None:
            raise ConversationNotFoundError(conversation_id)
        conversation = self.get(conversation_id)
        from aika.conversation_tasks import runtime
        if runtime.task_is_executing(self, conversation_id):
            raise ConversationConflictError("执行线程尚未退出，请稍后删除会话")
        if any(t.get("status") in ("pending", "running") for t in conversation["turns"]):
            raise ConversationConflictError("任务仍在执行，完成后可删除会话")
        if conversation.get("deletion") is None:
            self._ensure_writable(conversation)
        # A durable marker authorizes retrying partial cleanup without requiring missing objects.
        conversation["deletion"] = {"state": "pending", "reason_code": "deletion_pending",
                                    "public_message": "会话删除未完成，请再次删除以清理残留"}
        atomic_write(path, encode_json(conversation))
        from aika.commit_notifications import committed
        committed(self.directory, conversation_id)
        try:
            self.workspace.delete_conversation(conversation["id"])
            temporary_name = re.compile(rf"\.{re.escape(path.name)}\.[0-9a-f]{{32}}\.tmp")
            for temporary in path.parent.iterdir():
                if temporary_name.fullmatch(temporary.name):
                    temporary.unlink()
            path.unlink()
        except (OSError, WorkspaceError):
            conversation["deletion"].update(state="failed", reason_code="workspace_cleanup_failed",
                                              public_message="工作区清理失败，请再次删除以清理残留")
            atomic_write(path, encode_json(conversation))
            raise ConversationConflictError("工作区清理失败，已保留删除记录，可再次删除重试") from None
        sync_directory(path.parent)

    @conversation_locked
    def append_turn(self, conversation_id: str, turn: dict[str, Any]) -> dict[str, Any]:
        conversation, path = self._load_with_path(conversation_id)
        if "research" in turn:
            state = self._research(conversation_id, turn)
            if state.revision != 0 or state.status != "pending" or state.workspace_id != state.task_id:
                raise ConversationConflictError("新研究任务必须从初始状态创建")
        if turn.get("task_id") and any(t.get("task_id") == turn["task_id"] for t in conversation["turns"]):
            raise ConversationConflictError("任务 ID 已存在")
        turns = list(conversation.get("turns") or [])
        turns.append(turn)
        conversation["turns"] = turns
        if not conversation.get("title") or conversation.get("title") == "新对话":
            conversation["title"] = title_from_turns(turns)
        conversation["updated_at"] = now_iso()
        self._write(path, conversation)
        return conversation

    @conversation_locked
    def begin_task(self, conversation_id: str, turn: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        conversation = self.get(conversation_id)
        for existing in conversation["turns"]:
            if existing.get("request_id") == turn["request_id"]:
                if existing.get("request_signature") != turn["request_signature"]:
                    raise ConversationConflictError("相同请求 ID 的内容不一致")
                return existing, False
        if any(t.get("status") in {"pending", "running"} for t in conversation["turns"]):
            raise ConversationConflictError("当前会话已有执行中的任务")
        self.append_turn(conversation_id, turn)
        return turn, True

    def task(self, conversation_id: str, task_id: str) -> dict[str, Any]:
        for turn in self.get(conversation_id)["turns"]:
            if turn.get("task_id") == task_id:
                return turn
        raise ConversationNotFoundError(task_id)

    @conversation_locked
    def update_task(self, conversation_id: str, task_id: str, *, event: dict[str, Any] | None = None,
                    attempt_id: str | None = None, expected_revision: int | None = None,
                    **updates: Any) -> dict[str, Any]:
        conversation, path = self._load_with_path(conversation_id)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        if "research" in turn:
            current = self._research(conversation_id, turn)
            self._check_revision(current, attempt_id, expected_revision)
            if set(updates) - {"research", "status", "answer", "result", "error"}:
                raise InvalidConversationError("研究更新包含非执行字段")
            try:
                candidate = (ResearchState.model_validate(updates["research"]) if "research" in updates
                             else revised(current, revision=current.revision + 1))
                if "status" in updates and updates["status"] != candidate.status:
                    raise StateConflict("任务状态与研究状态不一致")
                patch = snapshot_updates(current, candidate,
                    {k: v for k, v in updates.items() if k in {"answer", "result", "error"}})
            except (ValidationError, StateConflict, ValueError):
                raise ConversationConflictError("研究状态更新无效或不允许此状态转换") from None
            return self.commit_research_transition(conversation_id, task_id,
                attempt_id=attempt_id, expected_revision=expected_revision,
                updates=patch, events=[] if event is None else [event])
        elif "research" in updates:
            raise ConversationConflictError("不能从旧事件推断或补写研究检查点")
        if turn.get("status") not in {"pending", "running"}:
            return turn
        if event is not None:
            events = turn.setdefault("events", [])
            if event.get("type") == "role_event":
                previous = next((e for e in reversed(events) if e.get("type") == "role_event" and e.get("step_id") == event["step_id"]), None)
                if previous and previous["status"] in {"completed", "failed", "degraded", "skipped"}:
                    return turn
        if event is not None:
            event = {**event, "event_id": uuid.uuid4().hex, "seq": last_seq(turn) + 1,
                     "conversation_id": conversation_id, "task_id": task_id, "created_at": now_iso()}
            events.append(event)
            if event["type"] == "answer_delta":
                turn["answer"] = turn.get("answer", "") + event["content"]
        turn.update(updates)
        conversation["updated_at"] = now_iso()
        self._write(path, conversation)
        return turn

    @staticmethod
    def _check_revision(current, attempt_id, expected_revision):
        from aika.task_lifecycle import require_execution_active
        require_execution_active()
        if attempt_id != current.attempt_id or current.status not in ACTIVE:
            raise InactiveAttemptError("研究执行批次已失效")
        if type(expected_revision) is not int or expected_revision != current.revision:
            raise ResearchRevisionConflict("研究 revision 已失效")

    @conversation_locked
    def commit_research_transition(self, conversation_id: str, task_id: str, *,
                                   expected_revision: int, attempt_id: str,
                                   updates: ResearchUpdates | dict, events: list[dict]) -> dict:
        path = self._path_for_id(conversation_id)
        if path is None:
            raise ConversationNotFoundError(conversation_id)
        # _ensure_writable may consult externally supplied configuration for a
        # stopped sibling. Sample before any such callback, not after it.
        file_identity = _file_identity(path)
        external_calls = _STORE_EXTERNAL_CALLS.get()
        conversation, path = self._load_with_path(conversation_id)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        if "research" not in turn:
            raise ConversationConflictError("旧任务没有研究检查点")
        current = self._research(conversation_id, turn)
        self._check_revision(current, attempt_id, expected_revision)
        # Keep an independent original for event-prefix checks. The candidate
        # below never shares mutable JSON containers with this baseline.
        loaded = _LoadedCommit(_STORE_SCOPE.get(), self, path,
                               copy.deepcopy(conversation), current, file_identity, external_calls)
        try:
            return self._commit_loaded_transition(loaded, conversation, turn,
                updates=updates, events=events, attempt_id=attempt_id)
        finally:
            loaded.active = False
            loaded.before = {}

    def _commit_loaded_transition(self, loaded, conversation, turn, *, updates, events, attempt_id):
        current = loaded.current
        conversation_id, task_id, path = current.conversation_id, current.task_id, loaded.path
        try:
            patch = ResearchUpdates.model_validate(updates)
            candidate = merge_updates(current, patch)
            final = None
            if not patch.source_invalidation:
                from aika.research_audit_store import validate_audit_transition
                final = validate_audit_transition(current, candidate, read=lambda key: self.workspace.read(
                    conversation_id, task_id, candidate.manifest[key].content_hash))
        except (ValidationError, StateConflict, ValueError) as exc:
            raise ConversationConflictError(f"研究增量提交无效: {exc}") from None
        if patch.evidence_uids:
            from aika.research_context import evidence_uid
            newly_registered = set(candidate.citation_registry.values()) - set(current.citation_registry.values())
            for uid in newly_registered:
                entries = [entry for entry in candidate.manifest.values() if entry.evidence_uid == uid]
                if not entries:
                    raise ConversationConflictError("引用缺少证据对象")
                try:
                    if not any(evidence_uid(self.workspace.read(conversation_id, task_id, entry.content_hash)) == uid
                               for entry in entries):
                        raise ConversationConflictError("证据 UID 与原文不一致")
                except (TypeError, ValueError, AttributeError) as exc:
                    raise ConversationConflictError("证据 UID 或原文无效") from exc
        publishes_verified_report = (candidate.status == "completed"
                                     and candidate.effective_config.get("publication_contract_version") == 1)
        saved_events = turn.setdefault("events", [])
        generation = next((e.get('generation_id') for e in reversed(saved_events)
                           if e.get('type') == 'draft_replaced'), None)
        for raw in events:
            event = dict(raw)
            if publishes_verified_report and (event.get("type") != "task"
                    or event.get("outcome", candidate.outcome) != candidate.outcome):
                raise ConversationConflictError("发布事件与已核验报告状态不一致")
            if event.get('type') == 'draft_replaced':
                if {'answer', 'result'} & set(patch.turn):
                    raise ConversationConflictError('草稿替换不能同时覆盖正文或结果')
                replacement = event.get('generation_id')
                operation = next((o for o in candidate.budget.operations if o.operation_id == replacement), None)
                if not replacement or operation is None or operation.kind != 'artifact' or operation.node != 'generate_answer' or operation.attempt_id != attempt_id or operation.status != 'prepared':
                    raise InactiveAttemptError('新草稿缺少当前执行批次的有效生成操作')
                if any(e.get('type') == 'draft_replaced' and e.get('generation_id') == replacement for e in saved_events):
                    raise InactiveAttemptError('不能重新启用历史 generation')
                generation = replacement
            if event.get('type') == 'answer_delta' and generation is not None and event.get('generation_id') != generation:
                raise InactiveAttemptError('正文不属于当前 generation，拒绝迟到片段')
            if event.get("attempt_id", attempt_id) != attempt_id:
                raise ConversationConflictError("事件属于失效的执行批次")
            if event.get("type") == "task" and event.get("status") != candidate.status:
                raise ConversationConflictError("任务事件与已提交状态不一致")
            event.update(attempt_id=attempt_id, revision=candidate.revision)
            if event.get("type") == "role_event":
                stage = event.get("stage")
                if stage not in {"plan", "dispatch", "query_wave", "graphrag_join", "review",
                                 "summarize", "generate_answer", "verify_answer", "publish"}:
                    raise InvalidConversationError("研究角色事件必须声明执行阶段")
                try:
                    event["step_id"] = role_step_id(attempt_id, stage,
                        event.get("assignment_id") or "stage", event["step_id"])
                except (ValueError, KeyError):
                    raise InvalidConversationError("研究角色事件缺少执行标识") from None
                previous = next((e for e in reversed(saved_events) if e.get("type") == "role_event"
                                 and e.get("step_id") == event["step_id"]), None)
                if previous and previous["status"] in {"completed", "failed", "degraded", "skipped"}:
                    continue
                if event.get("status") in {"completed", "degraded", "skipped"}:
                    if stage == "query_wave" and event.get("assignment_id"):
                        saved_query = any(r.attempt_id == attempt_id and r.round_index == current.round_index
                            and r.assignment_id == event["assignment_id"] and (r.status == "completed" or event.get("status") == "skipped")
                            for r in candidate.assignment_receipts.values())
                        if not saved_query:
                            raise ConversationConflictError("查询完成事件缺少已保存的成果 receipt")
                    elif candidate.last_completed_node != stage:
                        raise ConversationConflictError("角色完成事件缺少已提交阶段检查点")
            event.update(event_id=uuid.uuid4().hex, seq=last_seq(turn) + 1,
                         conversation_id=conversation_id, task_id=task_id, created_at=now_iso())
            saved_events.append(event)
            if event.get("type") == "draft_replaced":
                turn["answer"] = ""
                if isinstance(turn.get("result"), dict):
                    turn["result"] = {**turn["result"], "answer": ""}
            if event.get("type") == "answer_delta":
                turn["answer"] = turn.get("answer", "") + event["content"]
        turn.update(patch.turn, research=candidate.model_dump(mode="json"), status=candidate.status,
                    outcome=candidate.outcome)
        if publishes_verified_report:
            result = turn.get("result")
            if (final is None or turn.get("answer") != final["answer"]
                    or not isinstance(result, dict) or result.get("answer") != final["answer"]):
                raise ConversationConflictError("待发布正文与已核验最终报告不一致")
        conversation["updated_at"] = now_iso()
        self._write(path, conversation, _loaded=loaded)
        return turn

    def merge_research_transition(self, conversation_id: str, task_id: str, *, attempt_id: str,
                                  updates: ResearchUpdates | dict, events: list[dict] | None = None):
        """Retry local CAS only. Never accept a callable that could repeat external work."""
        patch = ResearchUpdates.model_validate(updates)
        for _ in range(8):
            turn = self.task(conversation_id, task_id)
            current = self._research(conversation_id, turn)
            if current.attempt_id != attempt_id or current.status not in ACTIVE:
                raise InactiveAttemptError("研究执行批次已失效")
            try:
                return self.commit_research_transition(conversation_id, task_id,
                    expected_revision=current.revision, attempt_id=attempt_id, updates=patch,
                    events=events or [])
            except ResearchRevisionConflict:
                continue
        raise ResearchRevisionConflict("本地并发提交冲突，请重新读取状态")

    @conversation_locked
    def save_research_object(self, conversation_id: str, task_id: str, *, attempt_id: str, value) -> str:
        conversation, _ = self._load_with_path(conversation_id)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        current = self._research(conversation_id, turn)
        if current.attempt_id != attempt_id or current.status not in ACTIVE:
            raise InactiveAttemptError("研究执行批次已失效")
        from aika.research_workspace import CommitUncertainError
        from aika.research_errors import PersistenceWriteError
        try:
            return self.workspace.put(conversation_id, task_id, value)
        except CommitUncertainError:
            # An object may be visible, but its reference was not committed.
            self.observe_execution_failure(conversation_id, task_id, attempt_id, 'commit_unknown', commit_scope='object')
            raise
        except OSError as exc:
            self.observe_execution_failure(conversation_id, task_id, attempt_id, 'write', commit_scope='object')
            raise PersistenceWriteError('成果写入或同步失败') from exc
        except WorkspaceError:
            self.observe_execution_failure(conversation_id, task_id, attempt_id, 'validation', commit_scope='object')
            raise

    @conversation_locked
    def read_research_artifact(self, conversation_id: str, task_id: str, artifact_id: str, *, source_status=None):
        with self._observation_lock:
            uncertain = self._uncertain_commits.get(conversation_id)
            if uncertain and task_id in uncertain['affected']:
                raise ConversationConflictError('recovery_write_failed: 提交未确认，暂不公开成果')
        turn = self.task(conversation_id, task_id)
        # Targeted artifact reads validate the state and dependency closure only;
        # full workspace verification remains mandatory on recovery and writes.
        state, view = inspect_research(turn, conversation_id=conversation_id,
                                      expected_config_fingerprint=self.research_config_fingerprint)
        if state is None and turn.get("research", {}).get("schema_version") in {1, 2}:
            try:
                state = readable_research(turn["research"])
                if state.task_id != task_id or state.conversation_id != conversation_id:
                    raise ValueError("identity mismatch")
            except ValueError:
                raise ConversationConflictError("checkpoint_invalid: 旧研究成果不可读取") from None
        if state is None or (view.read_only and turn.get("research", {}).get("schema_version") not in {1, 2}):
            raise ConversationConflictError(f"{view.reason_code}: {view.public_message}")
        if artifact_id in state.invalidated_artifacts:
            raise ConversationConflictError(state.invalidated_artifacts[artifact_id] + ": 成果来源已失效")
        artifact = state.manifest.get(artifact_id)
        if artifact is None or not artifact.available or artifact.type == "graph_checkpoint":
            raise ConversationNotFoundError(artifact_id)
        pending = [artifact_id]
        seen = set()
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            seen.add(key)
            if key in state.invalidated_artifacts:
                raise ConversationConflictError("source_deleted: 依赖成果来源已失效")
            entry = state.manifest.get(key)
            if entry is None or not entry.available:
                raise ConversationConflictError("source_unavailable: 依赖成果不可用")
            for source in entry.source_dependencies:
                try:
                    status = source_status(source) if source_status is not None else "unavailable"
                except Exception:
                    status = "unavailable"
                if status != "valid":
                    code = "source_deleted" if status == "deleted" else "source_unavailable"
                    raise ConversationConflictError(f"{code}: 来源已删除、过期或无法核验")
            pending.extend(entry.artifact_dependencies)
        objects = {}
        for key in sorted(seen):
            entry = state.manifest[key]
            if entry.original_object_hash:
                self.workspace.read(conversation_id, task_id, entry.original_object_hash)
            objects[key] = self.workspace.read(conversation_id, task_id, entry.content_hash)
        content = objects[artifact_id]
        if isinstance(content, dict) and content.get("type") == "coverage_selection_audit_note" and not artifact.origin_task_id:
            from aika.research_audit_store import resolve_audit_note
            try:
                resolve_audit_note(content, state, artifact_id=artifact_id, read=lambda ref: objects[ref])
            except (ValueError, KeyError, TypeError, IndexError):
                raise WorkspaceError("audit_invalid", "阶段审计对象或依赖绑定无效") from None
        return objects[artifact_id]

    def register_research_evidence(self, conversation_id, task_id, *, attempt_id, evidence_uids, artifacts=None):
        """Validate passage identity, then append UIDs and artifacts in one CAS."""
        return self.merge_research_transition(conversation_id, task_id, attempt_id=attempt_id,
                                              updates=ResearchUpdates(evidence_uids=list(evidence_uids),
                                                                      manifest_additions=artifacts or {}))

    @conversation_locked
    def read_research_evidence(self, conversation_id, task_id, evidence_uid, *, source_status=None):
        state = ResearchState.model_validate(self.task(conversation_id, task_id).get("research"))
        entry = next((entry for entry in state.manifest.values() if entry.evidence_uid == evidence_uid and entry.available), None)
        if entry is None:
            raise ConversationNotFoundError(evidence_uid)
        index = self.read_research_artifact(conversation_id, task_id, entry.artifact_id, source_status=source_status)
        if entry.original_object_hash:
            return self.workspace.read(conversation_id, task_id, entry.original_object_hash)
        return index

    def reserve_research_operation(self, conversation_id, task_id, *, attempt_id, operation):
        return self.merge_research_transition(conversation_id, task_id, attempt_id=attempt_id,
            updates=ResearchUpdates(operation_additions=[operation]))

    def settle_research_operation(self, conversation_id, task_id, *, attempt_id, operation):
        return self.merge_research_transition(conversation_id, task_id, attempt_id=attempt_id,
            updates=ResearchUpdates(operation_settlements=[operation]))

    def save_research_receipt(self, conversation_id, task_id, *, attempt_id, receipt, artifacts=None):
        from aika.research_state import AssignmentReceipt
        receipt = AssignmentReceipt.model_validate(receipt)
        return self.merge_research_transition(conversation_id, task_id, attempt_id=attempt_id,
            updates=ResearchUpdates(receipt_additions={receipt.receipt_id: receipt},
                                    manifest_additions=artifacts or {}))

    def recover_tasks(self) -> int:
        recovered = 0
        self.recovery_diagnostics = []
        for path in self._json_paths():
            conversation_id = self._id_from_path(path)
            try:
                conversation_id = self._load_path(path)["id"]
                recovered += self._recover_conversation(conversation_id)
            except (ConversationConflictError, ConversationNotFoundError, InvalidConversationError, OSError) as exc:
                code = "recovery_write_failed" if isinstance(exc, OSError) else "recovery_read_only"
                self._diagnose(path, code, "启动扫描写入失败，请检查存储后重试" if isinstance(exc, OSError)
                               else "启动扫描无法恢复此会话，请检查原记录")
                # No exception text: it may contain filesystem paths or private payloads.
                continue
        return recovered

    def _diagnose(self, path, code, message, task_id=None):
        identity = self._id_from_path(path)
        try:
            self._validate_id(identity)
        except InvalidConversationError:
            identity = "record-" + hashlib.sha256(path.name.encode()).hexdigest()[:16]
        item = {"conversation_id": identity, "reason_code": code, "public_message": message}
        if task_id is not None:
            try:
                validate_component(task_id)
                item["task_id"] = task_id
            except WorkspaceError:
                pass
        if item not in self.recovery_diagnostics:
            self.recovery_diagnostics.append(item)
            logger.warning("Conversation recovery: id=%s code=%s", identity, code)

    def _write_recovery(self, path, before, after, task_id, *, allow_resume=False):
        """Narrow lifecycle write: preserve siblings, even when a sibling is unreadable.

        Execution/object writes still use the ordinary full validation path. This
        path cannot repair unknown schemas or replace checkpoints and artifacts.
        """
        with self._observation_lock:
            if after['id'] in self._uncertain_commits:
                raise ConversationConflictError('提交结果尚未确认，禁止补偿写入或重放')
        if self._load_path(path) != before:
            raise RecoveryConflict("会话已变化，请刷新后重试")
        if before.get("deletion") is not None:
            raise ConversationConflictError("会话删除未完成")
        if {k: v for k, v in before.items() if k not in {"turns", "updated_at"}} != {
                k: v for k, v in after.items() if k not in {"turns", "updated_at"}}:
            raise ConversationConflictError("恢复不能修改会话元数据")
        if len(before["turns"]) != len(after["turns"]):
            raise ConversationConflictError("恢复不能创建任务")
        found = False
        for old, new in zip(before["turns"], after["turns"]):
            if old.get("task_id") != task_id:
                if old != new:
                    raise ConversationConflictError("恢复不能修改其他任务")
                continue
            if found:
                raise ConversationConflictError("任务标识重复，保留原文件供排查")
            found = True
            if set(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)) - {
                    "research", "status", "events", "error", "resume_operations"}:
                raise ConversationConflictError("恢复不能修改成果")
            if "research" in old:
                current = ResearchState.model_validate(old["research"])
                candidate = ResearchState.model_validate(new["research"])
                if current != candidate:
                    eligible = current
                    if allow_resume and not current.can_resume and self._inspect(before["id"], old)[1].can_resume:
                        eligible = revised(current, can_resume=True)
                    validate_successor(eligible, candidate, allow_resume=allow_resume)
                    if current.checkpoint_id != candidate.checkpoint_id or current.manifest != candidate.manifest:
                        raise ConversationConflictError("恢复不能改写检查点")
            if new.get("events", [])[:len(old.get("events", []))] != old.get("events", []):
                raise ConversationConflictError("恢复不能改写历史事件")
            if new.get("resume_operations", [])[:len(old.get("resume_operations", []))] != old.get("resume_operations", []):
                raise ConversationConflictError("恢复不能改写请求历史")
        if not found:
            raise ConversationNotFoundError(task_id)
        self._index_research_events(before, after)
        self._atomic_conversation_write(path, before, after)

    @conversation_locked
    def _recover_conversation(self, conversation_id):
        conversation = self.get(conversation_id)
        path = self._path_for_id(conversation_id)
        recovered = 0
        for turn in conversation["turns"]:
            if turn.get("status", "completed") not in ("pending", "running", "interrupted", "blocked", "completed", "failed"):
                self._diagnose(path, "recovery_read_only", "任务状态无法读取，原记录已保留", turn.get("task_id"))
                continue
            if turn.get("status") in ("pending", "running"):
                try:
                    events = turn.get("events", [])
                    if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
                        raise InvalidConversationError("任务事件损坏，原记录已保留")
                    self.interrupt_task(conversation_id, turn["task_id"], "服务重启导致任务中断")
                    recovered += 1
                except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OSError) as exc:
                    if isinstance(exc, OSError):
                        self.execution_disabled.add(conversation_id)
                    self._diagnose(path, "recovery_write_failed" if isinstance(exc, OSError) else "recovery_read_only",
                        "启动扫描写入失败，请检查存储后重试" if isinstance(exc, OSError) else "启动扫描无法恢复此任务，原记录已保留",
                        turn.get("task_id"))
        return recovered

    @conversation_locked
    def fail_task(self, conversation_id: str, task_id: str, message: str, *,
                  attempt_id: str | None = None, expected_revision: int | None = None) -> None:
        turn = self.task(conversation_id, task_id)
        if "research" in turn:
            state = self._research(conversation_id, turn)
            if attempt_id != state.attempt_id or expected_revision != state.revision:
                raise ConversationConflictError("失败结果属于失效的执行批次")
            error = FailureInfo(attempt_id=state.attempt_id, reason_code="transient_error",
                                public_message=message, stage=state.next_node)
            failed = transition(state, "failed", reason_code="transient_error", public_message=message,
                                safe_next_action="核对失败原因后决定是否继续", can_resume=True, error=error)
            self.commit_research(conversation_id, task_id, failed, attempt_id=attempt_id,
                                 expected_revision=expected_revision,
                                 event={"type": "error", "message": message}, error=message)
            return
        latest = {e["step_id"]: e for e in turn.get("events", []) if e.get("type") == "role_event"}
        for step_id, event in latest.items():
            if event["status"] in {"pending", "running"}:
                self.update_task(conversation_id, task_id, event={"type": "role_event", "role_id": event["role_id"], "step_id": step_id, "status": "failed", "summary": message})
        self.update_task(conversation_id, task_id, event={"type": "error", "message": message}, status="failed", error=message)

    @conversation_locked
    def interrupt_task(self, conversation_id: str, task_id: str, message: str) -> None:
        turn = self.task(conversation_id, task_id)
        if "research" not in turn:
            if turn.get("status") not in ("pending", "running"):
                return
            if turn.get("research_enabled") is False:
                self.update_task(conversation_id, task_id, status="interrupted", error=message,
                    event={"type": "task", "status": "interrupted", "reason_code": "ordinary_interrupted",
                           "public_message": message, "safe_next_action": "重新提交普通对话；此轮不会自动续跑"})
                return
            if "management_ledger" in turn:
                from aika.research_management import ManagementLedger, UNKNOWN_ACTION
                ManagementLedger(self, conversation_id, task_id).interrupt()
                self.update_task(conversation_id, task_id, status="blocked", error=UNKNOWN_ACTION,
                    event={"type": "task", "status": "blocked", "reason_code": "operation_outcome_unknown",
                           "safe_next_action": UNKNOWN_ACTION})
            else:
                self.fail_task(conversation_id, task_id, message + "，旧任务无恢复凭据，请查看已有资料后重新提交")
            return
        state = self._research(conversation_id, turn)
        if state.status not in ACTIVE:
            return
        conversation = self.get(conversation_id)
        before = copy.deepcopy(conversation)
        target = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
        from aika.research_recovery import local_resume_reason, ACTIONS
        reason = local_resume_reason(self, state)
        if reason == "checkpoint_invalid":
            raise ConversationConflictError("检查点无法安全解码，保留原文件")
        stopped = transition(state, "interrupted", reason_code=reason or "transient_error", public_message=message,
                             safe_next_action="继续研究时将检查配置与资料来源" if state.graph_checkpoint_ref else "选择已保存成果创建新任务",
                             can_resume=reason is None and (bool(state.graph_checkpoint_ref) or not state.effective_config.get("p5_workspace_enabled", False)))
        if reason:
            stopped = revised(stopped, safe_next_action=ACTIONS[reason])
        target.update(research=stopped.model_dump(mode="json"), status="interrupted")
        self._append_recovery_event(conversation_id, target, stopped, "interrupted")
        conversation["updated_at"] = now_iso()
        self._write_recovery(self._path_for_id(conversation_id), before, conversation, task_id)

    @staticmethod
    def _append_recovery_event(conversation_id, turn, state, status, **extra):
        events = turn.setdefault("events", [])
        events.append({"type": "task", "status": status, "attempt_id": state.attempt_id,
            "revision": state.revision, "seq": last_seq(turn) + 1, "event_id": uuid.uuid4().hex,
            "conversation_id": conversation_id, "task_id": state.task_id, "created_at": now_iso(), **extra})

    def commit_research(self, conversation_id: str, task_id: str, state: ResearchState, *,
                        attempt_id: str, expected_revision: int, event=None, **updates):
        return self.update_task(conversation_id, task_id, attempt_id=attempt_id,
                                expected_revision=expected_revision, event=event,
                                research=state.model_dump(mode="json"), status=state.status, **updates)

    def resume_response(self, conversation_id, turn, operation=None):
        raw = turn.get("research") if isinstance(turn.get("research"), dict) else {}
        attempt_id = (operation or {}).get("attempt_id") or raw.get("attempt_id")
        attempts = raw.get("attempts") if isinstance(raw.get("attempts"), list) else []
        attempt = next((a for a in attempts if isinstance(a, dict) and a.get("attempt_id") == attempt_id), {})
        def identifier(value):
            try:
                return validate_component(value)
            except WorkspaceError:
                return None
        revision = raw.get("revision")
        statuses = {"pending", "running", "interrupted", "blocked", "completed", "failed"}
        safe_status = lambda value: value if isinstance(value, str) and value in statuses else None
        view = self._recovery_view(conversation_id, turn)
        return {"task_id": identifier(turn.get("task_id")), "attempt_id": identifier(attempt_id),
            "attempt_status": 'interrupted' if view.get('commit_outcome') == 'unknown' else safe_status(attempt.get("status")), "status": view.get("effective_status", safe_status(turn.get("status"))),
            "checkpoint_id": identifier(raw.get("checkpoint_id")), "revision": revision if type(revision) is int and revision >= 0 else None,
            "recovery": view,
            **({"failure": operation["failure"]} if operation and operation.get("failure") else {})}

    @conversation_locked
    def check_resume(self, conversation_id, task_id, *, request_id, expected_checkpoint_id, expected_revision):
        """Dedup before any engine construction; bind aliases to the original attempt."""
        conversation = self.get(conversation_id)
        before = copy.deepcopy(conversation)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        current = self.resume_response(conversation_id, turn)
        if conversation_id in self.execution_disabled:
            raise RecoveryConflict("存储或提交结果未确认，不能继续执行", current)
        params = {"request_id": request_id, "expected_checkpoint_id": expected_checkpoint_id,
                  "expected_revision": expected_revision}
        from aika.research_recovery import resume_operations
        try:
            operations = resume_operations(turn)
        except ValueError:
            raise RecoveryConflict("恢复请求记录损坏，请保留文件排查", current) from None
        for operation in reversed(operations):
            if operation["request_id"] == request_id:
                if any(operation[k] != value for k, value in params.items()):
                    raise RecoveryConflict("恢复请求 ID 的参数不一致", current)
                return self.resume_response(conversation_id, turn, operation), 200
        raw = turn.get("research") or {}
        state = None
        if isinstance(raw, dict):
            try:
                state = ResearchState.model_validate(raw)
            except ValueError:
                state = None
            for previous in state.resume_requests if state else []:
                if previous.request_id == request_id:
                    if (previous.expected_checkpoint_id, previous.expected_revision) != (expected_checkpoint_id, expected_revision):
                        raise RecoveryConflict("恢复请求 ID 的参数不一致", current)
                    return self.resume_response(conversation_id, turn, {"attempt_id": previous.attempt_id}), 200
        if "research" in turn and state is None:
            raise RecoveryConflict("研究状态损坏或版本不兼容，请保留原文件", current)
        if turn.get("status") == "completed":
            # Audit metadata may grow; completed research/result/checkpoint never changes.
            record = {**params, "attempt_id": raw.get("attempt_id"), "outcome": "reused"}
            turn.setdefault("resume_operations", []).append(record)
            self._write_recovery(self._path_for_id(conversation_id), before, conversation, task_id)
            return current, 200
        if any(t.get("task_id") != task_id and t.get("status") in ("pending", "running") for t in conversation["turns"]):
            raise RecoveryConflict("当前会话已有执行中的任务", current)
        # A racing request may refer to the baseline of the now-running attempt,
        # even after its worker has committed a more recent checkpoint.
        if isinstance(raw, dict) and turn.get("status") in ("pending", "running"):
            baselines = [r for r in state.resume_requests if r.attempt_id == state.attempt_id] if state else []
            if any(r.expected_checkpoint_id == expected_checkpoint_id and r.expected_revision == expected_revision for r in baselines):
                record = {**params, "attempt_id": raw["attempt_id"], "outcome": "reused"}
                turn.setdefault("resume_operations", []).append(record)
                self._write_recovery(self._path_for_id(conversation_id), before, conversation, task_id)
                return self.resume_response(conversation_id, turn, record), 200
            raise RecoveryConflict("任务已运行或检查点已变化，请刷新当前版本", current)
        if not isinstance(raw, dict) or (raw.get("checkpoint_id"), raw.get("revision")) != (expected_checkpoint_id, expected_revision):
            raise RecoveryConflict("恢复请求的检查点或 revision 已失效", current)
        return None

    @conversation_locked
    def claim_resume(self, conversation_id, task_id, **params):
        existing = self.check_resume(conversation_id, task_id, **params)
        if existing is not None:
            return existing, False
        if conversation_id in self.execution_disabled:
            raise RecoveryConflict("恢复状态保存失败，请检查存储后重启服务")
        conversation = self.get(conversation_id)
        before = copy.deepcopy(conversation)
        turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
        state = self._research(conversation_id, turn)
        view = self._inspect(conversation_id, turn)[1]
        if not view.can_resume:
            raise RecoveryConflict("任务当前不能继续，请查看恢复原因", self.resume_response(conversation_id, turn))
        candidate = resumed(revised(state, can_resume=True), request_id=params["request_id"])
        turn.update(research=candidate.model_dump(mode="json"), status="running")
        turn.setdefault("resume_operations", []).append({**params, "attempt_id": candidate.attempt_id, "outcome": "started"})
        self._append_recovery_event(conversation_id, turn, candidate, "running", action="resume")
        conversation["updated_at"] = now_iso()
        self._write_recovery(self._path_for_id(conversation_id), before, conversation, task_id, allow_resume=True)
        return turn, True

    @conversation_locked
    def record_resume_failure(self, conversation_id, task_id, params, error, *, attempt_id=None):
        """Append preflight errors without erasing execution failures or checkpoint bytes."""
        from aika.research_recovery import failure_info
        conversation = self.get(conversation_id)
        before = copy.deepcopy(conversation)
        turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
        raw = turn.get("research")
        stage = raw.get("next_node") if isinstance(raw, dict) else None
        info = failure_info(error, stage)
        if turn.get("status") == "completed":
            return self.resume_response(conversation_id, turn)
        if self._recovery_view(conversation_id, turn)["read_only"] and attempt_id is None:
            self._diagnose(self._path_for_id(conversation_id), "recovery_read_only", "恢复诊断无法安全写入，原文件已保留", task_id)
            return {**self.resume_response(conversation_id, turn), "failure": info, "persisted": False}
        # Don't attach a stale preflight failure to a different worker's attempt.
        if attempt_id is None and isinstance(raw, dict) and (
                raw.get("revision") != params["expected_revision"] or raw.get("checkpoint_id") != params["expected_checkpoint_id"]):
            existing = self.check_resume(conversation_id, task_id, **params)
            if existing:
                return existing[0]
            raise RecoveryConflict("预检期间检查点已变化", self.resume_response(conversation_id, turn))
        if attempt_id is not None:
            state = ResearchState.model_validate(raw)
            if state.attempt_id != attempt_id or state.status not in ACTIVE:
                return self.resume_response(conversation_id, turn)
            failure = FailureInfo(attempt_id=attempt_id, reason_code=info["reason_code"],
                                  public_message=info["public_message"], stage=stage)
            stopped = transition(state, "failed", reason_code=info["reason_code"],
                public_message=info["public_message"], safe_next_action=info["safe_next_action"],
                can_resume=bool(state.graph_checkpoint_ref) and info["reason_code"] not in {
                    "budget_exhausted", "checkpoint_invalid", "config_incompatible"}, error=failure)
            turn.update(research=stopped.model_dump(mode="json"), status="failed", error=info["public_message"])
            self._append_recovery_event(conversation_id, turn, stopped, "failed", **info)
        # Multiple threads may fail the same preflight; store just one decision.
        record = next((r for r in turn.get("resume_operations", []) if r["request_id"] == params["request_id"] and r.get("failure")), None)
        if record is None:
            record = {**params, "attempt_id": attempt_id or (raw or {}).get("attempt_id"),
                      "outcome": "failed", "failure": info}
            turn.setdefault("resume_operations", []).append(record)
            self._write_recovery(self._path_for_id(conversation_id), before, conversation, task_id)
        return self.resume_response(conversation_id, turn, record)

    @conversation_locked
    def resume_research_state(self, conversation_id: str, task_id: str, *, request_id: str,
                              expected_checkpoint_id: str, expected_revision: int) -> dict[str, Any]:
        """State-only explicit transition. Does not create a thread or call a model."""
        conversation, path = self._load_with_path(conversation_id)
        turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
        if turn is None:
            raise ConversationNotFoundError(task_id)
        state = self._research(conversation_id, turn)
        for request in state.resume_requests:
            if request.request_id == request_id:
                if request.expected_revision != expected_revision or request.expected_checkpoint_id != expected_checkpoint_id:
                    raise ConversationConflictError("恢复请求 ID 的参数不一致")
                return turn
        if state.status == "completed":
            return turn
        if type(expected_revision) is not int or expected_revision != state.revision or expected_checkpoint_id != state.checkpoint_id:
            raise ConversationConflictError("恢复请求的检查点或 revision 已失效")
        if any(t.get("task_id") != task_id and t.get("status") in ("pending", "running") for t in conversation["turns"]):
            raise ConversationConflictError("当前会话已有执行中的任务")
        try:
            candidate = resumed(state, request_id=request_id)
            validate_successor(state, candidate, allow_resume=True)
        except (ValidationError, StateConflict, ValueError):
            raise ConversationConflictError("该任务不能继续执行") from None
        turn.update(research=candidate.model_dump(mode="json"), status="running")
        events = turn.setdefault("events", [])
        events.append({"type": "task", "status": "running", "attempt_id": candidate.attempt_id,
                       "revision": candidate.revision, "seq": last_seq(turn) + 1, "event_id": uuid.uuid4().hex,
                       "conversation_id": conversation_id, "task_id": task_id, "created_at": now_iso()})
        conversation["updated_at"] = now_iso()
        self._write(path, conversation)
        return turn

    def export(self, conversation_id: str, fmt: str) -> tuple[str, str, str]:
        from aika.research_protocol import public_conversation
        conversation = public_conversation(self, self.capture(conversation_id))
        safe_title = re.sub(r"[^A-Za-z0-9_.\-\u4e00-\u9fff]+", "_", conversation.get("title") or conversation_id).strip("_")
        safe_title = safe_title or conversation_id
        fmt = fmt.casefold()
        if fmt == "md":
            return conversation_markdown(conversation, research_config_fingerprint=self.research_config_fingerprint), f"{safe_title}.md", "text/markdown; charset=utf-8"
        if fmt == "json":
            return conversation_json(conversation), f"{safe_title}.json", "application/json; charset=utf-8"
        raise InvalidConversationError("Export format must be md or json")

    def history_messages(self, conversation_id: str) -> list[dict[str, str]]:
        from aika import api_projection
        return conversation_messages_from_turns(api_projection.redact_deleted_sources(self.get(conversation_id)).get("turns") or [])

    def _load_with_path(self, conversation_id: str) -> tuple[dict[str, Any], Path]:
        if conversation_id in self.execution_disabled:
            raise ConversationConflictError('recovery_write_failed: 存储故障后已停止后续写入')
        path = self._path_for_id(conversation_id)
        if path is None:
            raise ConversationNotFoundError(conversation_id)
        conversation = self._load_path(path)
        self._ensure_writable(conversation)
        return conversation, path

    def _summary(self, conversation: dict[str, Any]) -> ConversationSummary:
        turns = list(conversation.get("turns") or [])
        return ConversationSummary(
            id=str(conversation["id"]),
            title=str(conversation.get("title") or title_from_turns(turns)),
            created_at=str(conversation.get("created_at") or ""),
            updated_at=str(conversation.get("updated_at") or conversation.get("created_at") or ""),
            turn_count=len(turns),
            preview=preview_from_turns(turns),
            pinned=conversation.get("pinned") is True,
            deletion=conversation.get("deletion"),
            unfinished_tasks=[{"task_id": turn.get("task_id"), "status": self.task_status(conversation["id"], turn),
                "research_enabled": turn.get("research_enabled", True),
                "reason_code": self._recovery_view(conversation["id"], turn)["reason_code"],
                "public_message": self._recovery_view(conversation["id"], turn)["public_message"]}
                for turn in turns if turn.get("task_id") and self.task_status(conversation["id"], turn) != "completed"],
        )

    def _load_path(self, path: Path) -> dict[str, Any]:
        try:
            if path.is_symlink():
                raise InvalidConversationError("Conversation path cannot be a symbolic link")
            payload = decode_json(path.read_bytes())
        except OSError as exc:
            from aika.research_errors import PersistenceReadError
            raise PersistenceReadError('会话读取失败') from exc
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise InvalidConversationError(f"Invalid conversation JSON: {path.name}") from exc
        if not isinstance(payload, dict):
            raise InvalidConversationError(f"Conversation payload must be an object: {path.name}")
        return self._normalize_payload(path, payload)

    def _normalize_payload(self, path: Path, payload: dict[str, Any]) -> dict[str, Any]:
        turns = payload.get("turns") or []
        if not isinstance(turns, list):
            raise InvalidConversationError(f"Conversation turns must be a list: {path.name}")
        stat = path.stat()
        fallback_time = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
        conversation_id = str(payload.get("id") or self._id_from_path(path))
        self._validate_id(conversation_id)
        if self._path_for_id(conversation_id) != path:
            raise InvalidConversationError("Conversation id does not match its file")
        if any(not isinstance(turn, dict) for turn in turns):
            raise InvalidConversationError("Conversation turn must be an object")
        created_at = str(
            payload.get("created_at")
            or next((turn.get("created_at") for turn in turns if isinstance(turn, dict) and turn.get("created_at")), "")
            or payload.get("saved_at")
            or fallback_time
        )
        updated_at = str(payload.get("updated_at") or payload.get("saved_at") or fallback_time)
        title = str(payload.get("title") or title_from_turns(turns))
        normalized = dict(payload)
        normalized.update(
            {
                "id": conversation_id,
                "title": title,
                "created_at": created_at,
                "updated_at": updated_at,
                "turns": turns,
                "pinned": payload.get("pinned") is True,
            }
        )
        return normalized

    def _json_paths(self) -> list[Path]:
        try:
            if not self.directory.exists():
                return []
            candidates = list(self.directory.iterdir())
        except OSError:
            self._diagnose(Path("scan-directory.json"), "recovery_read_only", "无法扫描会话目录，请检查本地存储权限")
            return []
        paths = []
        for path in candidates:
            try:
                eligible = path.is_file() and path.suffix == ".json"
            except OSError:
                self._diagnose(path, "recovery_read_only", "无法读取此记录，请检查本地存储权限")
                continue
            if not eligible:
                continue
            if ":Zone.Identifier" in path.name or path.name.endswith(".Zone.Identifier"):
                continue
            if path.name.startswith("."):
                continue
            paths.append(path)
        return paths

    def _path_for_id(self, conversation_id: str) -> Path | None:
        self._validate_id(conversation_id)
        candidates = [
            self.directory / f"conversation_{conversation_id}.json",
            self.directory / f"qa_conversation_{conversation_id}.json",
            self.directory / f"{conversation_id}.json",
        ]
        if conversation_id.startswith(("conversation_", "qa_conversation_")):
            candidates.insert(0, self.directory / f"{conversation_id}.json")
        for path in candidates:
            if path.exists() and path.is_file():
                return path
        return None

    def _new_path(self, conversation_id: str) -> Path:
        self._validate_id(conversation_id)
        return self.directory / f"conversation_{conversation_id}.json"

    @staticmethod
    def _id_from_path(path: Path) -> str:
        stem = path.stem
        for prefix in ("conversation_", "qa_conversation_"):
            if stem.startswith(prefix):
                return stem[len(prefix) :]
        return stem

    @staticmethod
    def _validate_id(conversation_id: str) -> None:
        try:
            validate_component(conversation_id)
        except WorkspaceError:
            raise InvalidConversationError("Invalid conversation id") from None

    @staticmethod
    def _index_research_events(before, after):
        """Index every committed revision, even commits containing only budget changes.

        Run immediately before the single JSON replacement. Historical prefixes
        are immutable, including old event schemas and sequence numbers.
        """
        previous = {turn.get("task_id"): turn for turn in (before or {}).get("turns", [])}
        for turn in after["turns"]:
            if not isinstance(turn.get("research"), dict):
                continue
            old_turn = previous.get(turn.get("task_id"), {})
            raw, old_raw = turn["research"], old_turn.get("research")
            if old_raw is None:
                continue  # Initial revision 0 is represented by the atomic snapshot.
            if raw == old_raw and turn.get("resume_operations") == old_turn.get("resume_operations"):
                continue
            current = ResearchState.model_validate(raw)
            old = ResearchState.model_validate(old_raw) if old_raw else None
            prefix = old_turn.get("events", [])
            events = turn.setdefault("events", [])
            if events[:len(prefix)] != prefix:
                raise ConversationConflictError("研究提交不能改写历史事件")
            appended = events[len(prefix):]
            indexes = transition_events(old, current) if old and old != current else [{"type": "research_state", "state": state_index(raw)}]
            if not old:
                indexes.append({"type": "task", "status": current.status})
            explicit_task = any(e.get("type") == "task" for e in appended)
            indexes = [e for e in indexes if e["type"] != "task" or not explicit_task]
            seq = last_seq(old_turn)
            combined = []
            for event in [*indexes, *appended]:
                if event.get("type") == "task":
                    event = {"outcome": current.outcome, "reason_code": current.reason_code,
                             "public_message": current.public_message, **event}
                seq += 1
                combined.append({**event, "seq": seq, "event_id": event.get("event_id") or uuid.uuid4().hex,
                    "conversation_id": after["id"], "task_id": current.task_id, "attempt_id": current.attempt_id,
                    "revision": current.revision, "base_revision": old.revision if old else None,
                    "created_at": event.get("created_at") or now_iso()})
            turn["events"] = [*prefix, *combined]

    def _write(self, path: Path, conversation: dict[str, Any], *, _loaded=None) -> None:
        before = None
        if _loaded is not None and _loaded.external_calls == _STORE_EXTERNAL_CALLS.get():
            before = _loaded.take(self, path)
            # Recheck bytes at the original write boundary. In particular a
            # matching revision is not evidence that objects remain intact.
            self._ensure_writable(before)
        else:
            if _loaded is not None:
                _loaded.active = False
            if path.exists():
                before = self._load_path(path)
                self._ensure_writable(before)
        self._ensure_writable(conversation)
        for turn in conversation["turns"]:
            if "research" in turn:
                answer = turn.get("answer", "")
                if not isinstance(answer, str):
                    raise InvalidConversationError("研究回答必须是文本")
                result = turn.get("result")
                if result is not None and (not isinstance(result, dict)
                        or "answer" in result and (not isinstance(result["answer"], str)
                            or turn["status"] == "completed" and result["answer"] != answer)):
                    raise InvalidConversationError("研究结果与回答不一致")
                if turn["status"] == "completed" and not answer.strip():
                    raise InvalidConversationError("研究任务没有可用报告，不能保存为空白成功结果")
        self._index_research_events(before, conversation)
        if _loaded is not None and _file_identity(path) != _loaded.file_identity:
            raise ResearchRevisionConflict("写入前会话文件已变化，必须重新加载")
        self._atomic_conversation_write(path, before, conversation)
