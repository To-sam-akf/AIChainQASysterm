import { useEffect, useState } from "react";
import { getResearchArtifact } from "./api";
import type { ArtifactContent, ArtifactSelection, ConversationTurn, ResearchSnapshot } from "./types";

export const researchStatusLabels: Record<string, string> = {
  pending: "等待执行", running: "研究中", interrupted: "研究已中断", blocked: "研究受阻", failed: "研究失败", completed: "研究完成"
};

export function ResearchSummary({ turn, onOpen, onResume, busy, conflict }: {
  turn: ConversationTurn; onOpen: () => void; onResume?: () => void; busy?: boolean; conflict?: boolean;
}) {
  const state = turn.research_snapshot;
  if (!state || turn.research_enabled === false) return null;
  const items = state.plan.items || [];
  const complete = items.filter(item => item.status === "completed").length;
  return <section className="research-summary" aria-label="研究进度">
    <div><strong>{researchStatusLabels[state.status]}</strong>{state.outcome === "partial" && <span>部分覆盖</span>}
      {items.length > 0 && <span>完成 {complete}/{items.length} 项</span>}
      <span>缺口 {items.reduce((n, item) => n + (item.gap_refs?.length || 0), 0)} 项</span></div>
    <p>{state.recovery.public_message}</p>
    {state.source_stale && <p role="status">部分来源已有新版本，尚未重新核验。</p>}
    {state.source_redacted && <p role="status">当前回答涉及不可用来源，相关内容已隐藏；仍可选择独立有效成果。</p>}
    {state.status !== "completed" && state.status !== "running" && state.status !== "pending" && <p>{state.recovery.safe_next_action}</p>}
    <div className="research-actions"><button type="button" onClick={onOpen}>查看计划与成果</button>
      {state.recovery.can_resume && !["completed", "running", "pending"].includes(state.status) && onResume &&
        <button type="button" disabled={busy || conflict} onClick={onResume}>{busy ? "正在核对继续请求…" : "继续研究"}</button>}
      {conflict && state.recovery.can_resume && <small>当前会话另有任务执行，结束后可继续。</small>}</div>
  </section>;
}

export function ResearchWorkspace({ snapshot, conversationId, citation, selection, onSelection, onRefresh, disabled }: {
  snapshot: ResearchSnapshot; conversationId: string; citation?: string; selection?: ArtifactSelection;
  onSelection: (selection?: ArtifactSelection) => void; onRefresh: () => void; disabled: boolean;
}) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const [content, setContent] = useState<ArtifactContent | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [itemId, setItemId] = useState<string | null>(null);
  const manifest = snapshot.manifest;
  const taskId = snapshot.task_id;
  const selected = selection?.source_task_id === taskId ? selection.artifact_ids : [];
  useEffect(() => {
    if (!citation) return;
    const uid = snapshot.citation_registry[citation];
    const entry = Object.values(manifest).find(entry => entry.evidence_uid === uid);
    if (entry) { setExpanded(entry.artifact_id); setItemId(null); }
  }, [citation, manifest, snapshot.citation_registry]);
  const hash = expanded ? manifest[expanded]?.content_hash : undefined;
  const available = expanded ? manifest[expanded]?.available : false;
  useEffect(() => {
    setContent(null); setError("");
    if (!expanded || !available) { setLoading(false); return; }
    const controller = new AbortController();
    setLoading(true);
    void getResearchArtifact(conversationId, taskId, expanded, controller.signal).then(value => {
      if (!controller.signal.aborted) setContent(value);
    }).catch(error => {
      if (!controller.signal.aborted) { setError(error instanceof Error ? error.message : "成果读取失败"); onRefresh(); }
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
    // Refresh identity deliberately follows immutable object hash and validity.
  }, [conversationId, taskId, expanded, hash, available, snapshot.revision]);
  const toggle = (id: string) => {
    const ids = selected.includes(id) ? selected.filter(key => key !== id) : [...selected, id];
    onSelection(ids.length ? { source_task_id: taskId, artifact_ids: ids } : undefined);
  };
  const openCitation = (id: string) => {
    const uid = snapshot.citation_registry[id];
    const entry = Object.values(manifest).find(entry => entry.evidence_uid === uid);
    if (entry) { setItemId(null); setExpanded(entry.artifact_id); }
  };
  const text = content ? (typeof content.content === "string" ? content.content : JSON.stringify(content.content, null, 2)) : "";
  return <section className="research-workspace" aria-label="研究工作区">
    <h4>持续研究计划</h4>
    <p>按公司、时期与研究维度核验。角色执行记录见“协作”。</p>
    <div className="research-plan-grid">{(snapshot.plan.items || []).map(item => <button type="button" key={item.id}
      className={`research-plan-item ${itemId === item.id ? "selected" : ""}`} onClick={() => setItemId(itemId === item.id ? null : item.id)}>
      <strong>{item.company || (item.kind === "comparison" ? "综合比较" : item.goal)}</strong>
      <span>{researchStatusLabels[item.status] || item.status}{item.outcome === "partial" ? " · 部分覆盖" : ""}</span>
      <p>{item.goal}</p><small>证据 {item.evidence_refs?.length || 0} · 缺口 {item.gap_refs?.length || 0}</small>
      {item.dependencies?.length > 0 && <small>依赖：{item.dependencies.join("、")}</small>}
      {item.coverage_cells?.map((cell, i) => <small key={i}>{cell.period || "时期未知"} · {cell.dimension || "研究维度"} · {cell.status}{cell.reason ? `：${cell.reason}` : ""}</small>)}
      {item.reason && <p>{item.reason}</p>}</button>)}</div>
    {!snapshot.plan.items?.length && <p>当前没有可读的研究计划；旧任务可查看已有回答和证据。</p>}
    {snapshot.plan.stop_reason && <p>停止原因：{snapshot.plan.stop_reason}</p>}
    <h4>成果工作区</h4><p>选择成果后在输入框填写新问题，将创建新任务并重新核验。</p>
    <div className="research-actions">{Object.keys(snapshot.citation_registry).map(id => <button type="button" key={id} onClick={() => openCitation(id)} aria-label={`读取原文 ${id}`}>[{id}]</button>)}</div>
    {Object.values(manifest).filter(entry => !itemId || entry.plan_item_id === itemId).map(entry => <article className="research-artifact" key={entry.artifact_id}>
      <label><input type="checkbox" checked={selected.includes(entry.artifact_id)} disabled={disabled || !entry.available || ["pending", "running"].includes(snapshot.status)}
        onChange={() => toggle(entry.artifact_id)} aria-label={`选择成果 ${entry.artifact_id}`} />
        <span>{({ evidence: "原文证据", note: "研究笔记", gap: "证据缺口", draft: "报告草稿", final_result: "最终报告", query_result: "查询成果", question: "待研究问题" } as Record<string, string>)[entry.type] || entry.type}</span></label>
      <button type="button" disabled={!entry.available} onClick={() => setExpanded(expanded === entry.artifact_id ? null : entry.artifact_id)}>{expanded === entry.artifact_id ? "收起成果" : "读取成果"}</button>
      {!entry.available && <p role="status">成果不可用：{entry.reason_code || "来源失效"}</p>}
      {entry.origin_task_id && <small>继承自任务 {entry.origin_task_id}</small>}
      <small>来源适用时间：{entry.source_dependencies?.map(source => source.as_of_date || "未知").join("、") || "未知"}</small>
      <small>来源时期：{entry.source_dependencies?.map(source => source.period || "未知").join("、") || "未知"}；发布日期：{entry.source_dependencies?.map(source => source.published_at || "未知").join("、") || "未知"}</small>
      {expanded === entry.artifact_id && <div className="research-artifact-content">
        {loading && <p role="status">正在核验来源并读取成果…</p>}
        {error && <p role="alert">{error}</p>}
        {content && <pre>{text.split(/(\[E[1-9][0-9]*\])/g).map((part, i) => /^\[E[1-9][0-9]*\]$/.test(part)
          ? <button type="button" key={i} onClick={() => openCitation(part.slice(1, -1))}>{part}</button> : part)}</pre>}
      </div>}
    </article>)}
    {selected.length > 0 && <p role="status">已选择 {selected.length} 项成果，请在底部输入框提交新研究问题。</p>}
    {snapshot.budget.limits && <p>模型调用预占 {snapshot.budget.calls_reserved || 0}/{snapshot.budget.limits.max_calls}，剩余 {snapshot.budget.remaining_calls ?? "未知"}。失败与未知调用不退回预算。</p>}
    {snapshot.import_provenance?.length ? <details><summary>继承来源</summary><pre>{JSON.stringify(snapshot.import_provenance, null, 2)}</pre></details> : null}
    {snapshot.resume_operations?.length ? <details><summary>恢复记录</summary><ul>{snapshot.resume_operations.map((operation, i) => <li key={i}>{operation.outcome}{operation.failure ? `：${operation.failure.public_message}` : ""}</li>)}</ul></details> : null}
  </section>;
}
