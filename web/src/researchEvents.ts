import type { ConversationTurn, MessageStreamEvent, ResearchSnapshot } from "./types";

export class ResearchResyncRequired extends Error {}

export function mergeResearchSnapshot(turn: ConversationTurn, snapshot: ResearchSnapshot): ConversationTurn {
  if (turn.task_id && turn.task_id !== snapshot.task_id) return turn;
  const current = turn.research_snapshot;
  if (current && ((snapshot.revision ?? -1) < (current.revision ?? -1) || snapshot.last_seq < current.last_seq)) return turn;
  return { ...turn, task_id: snapshot.task_id, research_snapshot: snapshot, status: snapshot.status,
    outcome: snapshot.outcome, answer: snapshot.answer, result: { ...turn.result, answer: snapshot.answer } };
}

export function applyTaskEvent(turn: ConversationTurn, event: MessageStreamEvent, requireContinuous = false): ConversationTurn {
  if (event.type === "research_snapshot") return mergeResearchSnapshot(turn, event.snapshot);
  if (event.type === "final") {
    if (turn.task_id && event.turn.task_id && turn.task_id !== event.turn.task_id) return turn;
    const incoming = event.snapshot || event.turn.research_snapshot;
    if (incoming && mergeResearchSnapshot(turn, incoming) === turn) return turn;
    return { ...event.turn, research_snapshot: incoming };
  }
  if (event.task_id && turn.task_id && event.task_id !== turn.task_id) return turn;
  const current = turn.research_snapshot;
  const seq = event.seq;
  if (seq && (seq <= (current?.last_seq ?? 0) || turn.events?.some(item => item.task_id === event.task_id && item.seq === seq))) return turn;
  if (current?.revision !== null && current?.revision !== undefined && seq && event.revision === undefined) {
    if (requireContinuous) throw new ResearchResyncRequired("研究事件缺少版本");
    return turn;
  }
  if (current && event.revision !== undefined) {
    if (event.revision < (current.revision ?? -1)) return turn;
    if ((seq && seq !== current.last_seq + 1) || (event.revision > (current.revision ?? -1) && event.base_revision !== current.revision)) {
      if (requireContinuous) throw new ResearchResyncRequired("事件序号或研究版本缺失");
      return turn;
    }
    if (event.attempt_id !== current.attempt_id && event.type !== "research_state") return turn;
  }
  let next = { ...turn, task_id: turn.task_id || event.task_id, events: [...(turn.events || []), event] };
  let state = current ? { ...current, last_seq: seq ?? current.last_seq, revision: event.revision ?? current.revision } : undefined;
  if (event.type === "research_state") {
    state = { ...(state || { conversation_id: "", task_id: event.task_id, answer: turn.answer, last_seq: seq || 0,
      plan: {}, manifest: {}, citation_registry: {}, recovery: {}, budget: {}, revision: event.revision, attempt_id: event.attempt_id }), ...event.state,
      recovery: { ...(state?.recovery || {}), can_resume: event.state.can_resume ?? false,
        reason_code: event.state.reason_code, public_message: event.state.public_message,
        safe_next_action: event.state.safe_next_action } } as ResearchSnapshot;
    next = { ...next, status: event.state.status ?? next.status, outcome: event.state.outcome ?? next.outcome };
  }
  if (event.type === "task") next = { ...next, status: event.status, outcome: event.outcome ?? next.outcome,
    lead_role_id: event.lead_role_id ?? next.lead_role_id };
  if (state && event.type === "plan_updated" && event.plan_revision >= (state.plan.plan_revision || 0)) {
    const items = new Map((state.plan.items || []).map(item => [item.id, item]));
    for (const id of event.removed_ids || []) items.delete(id);
    for (const item of event.items || []) items.set(item.id, item);
    state.plan = { ...state.plan, plan_revision: event.plan_revision, items: [...items.values()], stop_reason: event.stop_reason,
      change_log: [...(state.plan.change_log || []), ...(event.change_log || [])] };
  }
  if (state && event.type === "workspace_updated") {
    state.manifest = { ...state.manifest, ...event.manifest };
    for (const id of event.invalidated_ids || []) if (state.manifest[id]) state.manifest[id] = { ...state.manifest[id], available: false };
    state.citation_registry = { ...state.citation_registry, ...event.citation_registry };
    state.report_artifact_id = event.report_artifact_id;
    state.import_provenance = event.import_provenance;
  }
  if (event.type === "draft_replaced") {
    next = { ...next, answer: "", result: { ...next.result, answer: "" } };
    if (state) state.generation_id = event.generation_id;
  }
  if (event.type === "answer_delta") {
    if (state?.generation_id && event.generation_id !== state.generation_id) return { ...next, research_snapshot: state };
    const answer = next.answer + (event.content || "");
    next = { ...next, answer, result: { ...next.result, answer } };
  }
  if (event.type === "error") next.error = event.message;
  if (state) {
    // Deployment policy comes from the live snapshot, not persisted old events.
    if (state.recovery.resume_enabled === false && state.recovery.can_resume) {
      state.recovery = { ...state.recovery, can_resume: false, reason_code: "resume_disabled",
        public_message: "研究继续功能暂未启用，已保存成果仍可查看和导出",
        safe_next_action: "保留当前会话，待管理员启用恢复并重启服务后继续" };
    }
    state.answer = next.answer; state.status = next.status || state.status; next.research_snapshot = state;
  }
  return next;
}
