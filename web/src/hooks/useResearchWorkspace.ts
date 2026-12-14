import type { StockRequest } from "../types";
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  continueResearchTask,
  createConversation,
  deleteConversation,
  followResearchTask,
  getConversation,
  getExamples,
  getResearchSnapshot,
  getStatus,
  listConversations,
  listResearchRoles,
  streamMessage,
  updateConversationPin,
  updateConversationTitle
} from "../api";
import { applyTaskEvent, mergeResearchSnapshot } from "../researchEvents";
import type {
  ApiStatus,
  ArtifactSelection,
  Conversation,
  ConversationSummary,
  ConversationTurn,
  ResearchRole,
  ResearchSnapshot,
  ResumeRequest
} from "../types";

export type ResearchWorkspaceView = "chat";

export type ResearchWorkspaceUi = {
  setToast: (message: string) => void;
  setView: (view: ResearchWorkspaceView) => void;
  setSidebarOpen: (open: boolean) => void;
  setInput: (value: string) => void;
  setSelectedTurn: (turn: ConversationTurn | null) => void;
};

const EMPTY_CONVERSATIONS: ConversationSummary[] = [];

function createPendingTurn(question: string, thinkingEnabled: boolean, reasoningEffort: string): ConversationTurn {
  return {
    created_at: new Date().toISOString(),
    question,
    answer: "",
    thinking_enabled: thinkingEnabled,
    reasoning_effort: thinkingEnabled ? reasoningEffort : "",
    result: {
      question,
      contextual_question: question,
      answer: "",
      reasoning_content: "",
      answer_type: "streaming",
      plan: {},
      cypher: "",
      cypher_params: {},
      cypher_source: "",
      graph_records: [],
      rag_hits: [],
      evidence_cards: [],
      evidence: [],
      research_outputs: {
        report: { title: "", markdown: "", sections: [] },
        company_compare_table: { columns: [], rows: [] },
        risk_checklist: [],
        evidence_gaps: []
      },
      subgraph: [],
      diagnostics: { streaming: true },
      errors: []
    }
  };
}

function nextProgressItems(items: string[], message: string): string[] {
  const text = message.trim();
  if (!text || items[items.length - 1] === text) return items;
  return [...items, text].slice(-5);
}

export function useResearchWorkspace(ui: ResearchWorkspaceUi) {
  const [status, setStatus] = useState<ApiStatus | null>(null);
  const [examples, setExamples] = useState<string[]>([]);
  const [researchRoles, setResearchRoles] = useState<ResearchRole[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>(EMPTY_CONVERSATIONS);
  const [current, setCurrent] = useState<Conversation | null>(null);
  const [researchEnabled, setResearchEnabled] = useState(() => {
    try { return localStorage.getItem("aika.research.enabled") === "true"; } catch { return false; }
  });
  const [thinkingEnabled, setThinkingEnabled] = useState(false);
  const [reasoningEffort, setReasoningEffort] = useState("low");
  const [sending, setSending] = useState(false);
  const [streamingTurn, setStreamingTurn] = useState<ConversationTurn | null>(null);
  const [streamingProgress, setStreamingProgress] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [followingTask, setFollowingTask] = useState<{ cid: string; tid: string }>();
  const [artifactSelection, setArtifactSelection] = useState<ArtifactSelection>();
  const [resuming, setResuming] = useState<Record<string, boolean>>({});
  const currentIdRef = useRef<string | undefined>();
  const navigationEpoch = useRef(0);
  const submissionAbort = useRef<AbortController | null>(null);
  const resumePending = useRef(new Set<string>());
  const resumeRequests = useRef<Record<string, ResumeRequest>>({});
  currentIdRef.current = current?.id;
  const activeTask = current?.turns.find(turn => turn.status === "pending" || turn.status === "running");

  useEffect(() => {
    if (followingTask?.cid !== current?.id) {
      setFollowingTask(current?.id && activeTask?.task_id ? { cid: current.id, tid: activeTask.task_id } : undefined);
    } else if (activeTask?.task_id && activeTask.task_id !== followingTask?.tid) {
      setFollowingTask({ cid: current!.id, tid: activeTask.task_id });
    }
  }, [current?.id, activeTask?.task_id, followingTask?.cid, followingTask?.tid]);

  useEffect(() => {
    void loadInitial();
    void listResearchRoles().then(payload => setResearchRoles(payload.roles)).catch(() => ui.setToast("角色资料暂不可用，请重试加载"));
    // Bootstrap data is loaded once; refresh actions are explicit.
  }, []);

  useEffect(() => {
    try { localStorage.setItem("aika.research.enabled", String(researchEnabled)); } catch { /* memory preference remains visible */ }
  }, [researchEnabled]);

  useEffect(() => () => { submissionAbort.current?.abort(); }, []);

  useEffect(() => {
    const conversationId = followingTask?.cid;
    const taskId = followingTask?.tid;
    if (!conversationId || !taskId) return;
    const controller = new AbortController();
    let stopped = false;
    async function follow() {
      while (!stopped) {
        try {
          await followResearchTask(conversationId!, taskId!, event => {
            if (stopped) return;
            setCurrent(previous => previous && previous.id === conversationId ? { ...previous,
              turns: previous.turns.map(turn => turn.task_id === taskId ? applyTaskEvent(turn, event) : turn) } : previous);
            if (event.type === "final") {
              setFollowingTask(value => value?.cid === conversationId && value?.tid === taskId ? undefined : value);
              void refreshConversations();
            }
          }, controller.signal);
          return;
        } catch {
          if (stopped) return;
          ui.setToast("连接中断，正在读取任务状态并重新订阅…");
          await new Promise(resolve => window.setTimeout(resolve, 2000));
        }
      }
    }
    void follow();
    return () => { stopped = true; controller.abort(); };
    // Event updates keep the same task ID and must not restart subscriptions.
  }, [followingTask?.cid, followingTask?.tid]);

  async function refreshConversations() {
    const items = await listConversations();
    setConversations(items);
  }

  async function loadInitial() {
    const epoch = navigationEpoch.current;
    setLoading(true);
    try {
      const [statusPayload, examplePayload, conversationPayload] = await Promise.all([
        getStatus(),
        getExamples(),
        listConversations()
      ]);
      setStatus(statusPayload);
      setExamples(examplePayload);
      setConversations(conversationPayload);
      setThinkingEnabled(statusPayload.settings.thinking_enabled);
      setReasoningEffort(statusPayload.settings.reasoning_effort);
      if (conversationPayload.length > 0 && epoch === navigationEpoch.current) {
        const latest = await getConversation(conversationPayload[0].id);
        if (epoch === navigationEpoch.current) setCurrent(latest);
      }
    } catch (error) {
      ui.setToast(error instanceof Error ? error.message : "加载系统状态失败");
    } finally {
      setLoading(false);
    }
  }

  async function refreshStatus() {
    try {
      setStatus(await getStatus());
    } catch {
      ui.setToast("刷新系统状态失败");
    }
  }

  function applySnapshot(conversationId: string, snapshot: ResearchSnapshot) {
    setCurrent(previous => previous?.id === conversationId ? { ...previous,
      turns: previous.turns.map(turn => turn.task_id === snapshot.task_id ? mergeResearchSnapshot(turn, snapshot) : turn) } : previous);
  }

  async function refreshResearch(taskId: string) {
    const cid = current?.id;
    if (!cid) return;
    try { applySnapshot(cid, await getResearchSnapshot(cid, taskId)); }
    catch (error) { if (currentIdRef.current === cid) ui.setToast(error instanceof Error ? error.message : "读取研究状态失败"); }
  }

  async function continueTask(turn: ConversationTurn) {
    const cid = current?.id, tid = turn.task_id;
    if (!cid || !tid || activeTask || resumePending.current.has(`${cid}/${tid}`)) return;
    const key = `${cid}/${tid}`, storageKey = `aika.resume.${key}`;
    resumePending.current.add(key); setResuming(value => ({ ...value, [tid]: true }));
    try {
      const snapshot = await getResearchSnapshot(cid, tid);
      applySnapshot(cid, snapshot);
      if (!snapshot.checkpoint_id || snapshot.revision === null || snapshot.status === "completed") return;
      if (!snapshot.recovery.can_resume) { ui.setToast(snapshot.recovery.public_message); return; }
      let pending: ResumeRequest | null = resumeRequests.current[key] || null;
      try { pending = pending || JSON.parse(sessionStorage.getItem(storageKey) || "null"); } catch { /* storage unavailable */ }
      if (!pending) pending = { request_id: crypto.randomUUID(), expected_checkpoint_id: snapshot.checkpoint_id, expected_revision: snapshot.revision };
      resumeRequests.current[key] = pending;
      try { sessionStorage.setItem(storageKey, JSON.stringify(pending)); } catch { /* memory operation remains explicit */ }
      const response = await continueResearchTask(cid, tid, pending);
      applySnapshot(cid, response.snapshot);
      delete resumeRequests.current[key];
      try { sessionStorage.removeItem(storageKey); } catch { /* storage unavailable */ }
      if (response.failure && currentIdRef.current === cid) ui.setToast(response.failure.public_message);
      const saved = await getConversation(cid);
      if (currentIdRef.current === cid) setCurrent(previous => previous?.id === cid ? { ...saved, turns: saved.turns.map(next => {
        const existing = previous.turns.find(item => item.task_id === next.task_id);
        return existing ? applyTaskEvent(existing, { type: "final", turn: next, conversation: saved }) : next;
      }) } : previous);
      await refreshConversations();
    } catch (error) {
      if (error instanceof ApiError) {
        delete resumeRequests.current[key];
        const detail = error.detail as { snapshot?: ResearchSnapshot };
        if (detail?.snapshot) applySnapshot(cid, detail.snapshot);
        try { sessionStorage.removeItem(storageKey); } catch { /* storage unavailable */ }
      }
      if (currentIdRef.current === cid) ui.setToast(error instanceof ApiError ? error.message : "继续请求结果尚未确认；点击继续将使用同一请求 ID 核对。");
    } finally { resumePending.current.delete(key); setResuming(value => ({ ...value, [tid]: false })); }
  }

  async function newConversation() {
    const epoch = ++navigationEpoch.current;
    setArtifactSelection(undefined);
    submissionAbort.current?.abort();
    setSending(false);
    try {
      const conversation = await createConversation();
      if (epoch !== navigationEpoch.current) return;
      setCurrent(conversation);
      ui.setSelectedTurn(null);
      ui.setInput("");
      setStreamingTurn(null);
      setStreamingProgress([]);
      ui.setView("chat");
      ui.setSidebarOpen(false);
      await refreshConversations();
    } catch (error) {
      ui.setToast(error instanceof Error ? error.message : "创建对话失败");
    }
  }

  async function loadConversation(id: string) {
    const epoch = ++navigationEpoch.current;
    setArtifactSelection(undefined);
    currentIdRef.current = id;
    submissionAbort.current?.abort();
    setSending(false);
    try {
      const conversation = await getConversation(id);
      if (epoch !== navigationEpoch.current) return;
      setCurrent(conversation);
      ui.setSelectedTurn(null);
      setStreamingTurn(null);
      setStreamingProgress([]);
      ui.setView("chat");
      ui.setSidebarOpen(false);
    } catch (error) {
      if (epoch === navigationEpoch.current) ui.setToast(error instanceof Error ? error.message : "读取对话失败");
    }
  }

  async function removeConversation(id: string) {
    try {
      await deleteConversation(id);
      if (current?.id === id) {
        setCurrent(null);
        ui.setSelectedTurn(null);
      }
      await refreshConversations();
    } catch (error) {
      ui.setToast(error instanceof Error ? error.message : "删除失败");
    }
  }

  async function togglePin(item: ConversationSummary) {
    try {
      const updated = await updateConversationPin(item.id, !item.pinned);
      if (current?.id === item.id) setCurrent(updated);
      await refreshConversations();
    } catch (error) {
      ui.setToast(error instanceof Error ? error.message : "更新置顶失败");
    }
  }

  async function renameConversation(id: string, title: string): Promise<boolean> {
    try {
      const updated = await updateConversationTitle(id, title);
      if (current?.id === id) setCurrent(updated);
      await refreshConversations();
      return true;
    } catch (error) {
      ui.setToast(error instanceof Error ? error.message : "重命名失败");
      return false;
    }
  }

  async function submit(question: string, researchOverride?: boolean, stock?: StockRequest) {
    const epoch = navigationEpoch.current;
    const trimmed = question.trim();
    if (!trimmed || sending || activeTask || followingTask?.cid === current?.id && followingTask) return;
    if (artifactSelection && !(researchOverride ?? researchEnabled)) { ui.setToast("请打开研究流程后引用成果"); return; }
    const submittedResearchEnabled = researchOverride ?? researchEnabled;
    setSending(true);
    ui.setToast("");
    const controller = new AbortController();
    submissionAbort.current = controller;
    let conversationId = current?.id;
    try {
      let conversation = current;
      if (!conversation) {
        conversation = await createConversation();
        if (epoch !== navigationEpoch.current) return;
        setCurrent(conversation);
        currentIdRef.current = conversation.id;
      }
      conversationId = conversation.id;
      const requestId = crypto.randomUUID();
      setStreamingTurn({ ...createPendingTurn(trimmed, thinkingEnabled, thinkingEnabled ? reasoningEffort : ""),
        investment_research: stock, research_enabled: submittedResearchEnabled, request_id: requestId, status: "running", lead_role_id: "chief", events: [] });
      setStreamingProgress([]);
      ui.setSelectedTurn(null);
      ui.setInput("");
      ui.setView("chat");
      const updated = await streamMessage(conversationId, trimmed, thinkingEnabled,
        thinkingEnabled ? reasoningEffort : "", event => {
          if (currentIdRef.current !== conversationId || epoch !== navigationEpoch.current) return;
          if (event.type === "final") {
            setCurrent(event.conversation);
            setStreamingTurn(null);
            setStreamingProgress([]);
          } else {
            setStreamingTurn(turn => turn ? applyTaskEvent(turn, event) : turn);
            if (event.type === "progress") setStreamingProgress(items => nextProgressItems(items, event.message));
            if (event.type === "error") ui.setToast(event.message);
          }
        }, requestId, controller.signal, artifactSelection, submittedResearchEnabled, stock);
      if (currentIdRef.current === conversationId && epoch === navigationEpoch.current) {
        setArtifactSelection(undefined);
        setCurrent(updated);
        setStreamingTurn(null);
        setStreamingProgress([]);
      }
      await refreshConversations();
    } catch (error) {
      if (!controller.signal.aborted && currentIdRef.current === conversationId && epoch === navigationEpoch.current) {
        ui.setToast(error instanceof Error ? error.message : "连接中断，正在恢复任务状态");
        // Reload the persisted turn; its active task triggers event resubscription.
        if (conversationId) {
          while (!controller.signal.aborted && currentIdRef.current === conversationId && epoch === navigationEpoch.current) {
            try {
              const saved = await getConversation(conversationId);
              if (currentIdRef.current === conversationId && epoch === navigationEpoch.current) setCurrent(saved);
              break;
            } catch {
              ui.setToast("暂时无法连接，任务状态将在网络恢复后更新…");
              await new Promise(resolve => window.setTimeout(resolve, 2000));
            }
          }
        }
        setStreamingTurn(null);
        setStreamingProgress([]);
      }
    } finally {
      if (submissionAbort.current === controller) setSending(false);
    }
  }

  return {
    status,
    examples,
    researchRoles,
    conversations,
    current,
    setCurrent,
    researchEnabled,
    setResearchEnabled,
    thinkingEnabled,
    setThinkingEnabled,
    reasoningEffort,
    setReasoningEffort,
    sending,
    streamingTurn,
    streamingProgress,
    loading,
    followingTask,
    artifactSelection,
    setArtifactSelection,
    resuming,
    activeTask,
    refreshStatus,
    refreshResearch,
    continueTask,
    newConversation,
    loadConversation,
    removeConversation,
    togglePin,
    renameConversation,
    submit
  };
}
