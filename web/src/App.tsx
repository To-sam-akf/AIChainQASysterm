import type { StockRequest } from "./types";
import { ChatView } from "./components/ChatView";
import { DetailDrawer } from "./components/DetailDrawer";
import { GeometricBackdrop } from "./components/GeometricBackdrop";
import { OverviewView } from "./components/OverviewView";
import { Sidebar } from "./components/Sidebar";
import { useWorkspaceLayout } from "./workspace/useWorkspaceLayout";
import { lazy, Suspense } from "react";
const GraphExplorer = lazy(() => import("./GraphExplorer"));
const KnowledgeView = lazy(() => import("./KnowledgeView"));
import { Menu, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { reviewClaim, submitFeedback } from "./api";
import { useResearchWorkspace } from "./hooks/useResearchWorkspace";
import type { ClaimReviewRequest, Conversation, ConversationTurn, DetailTab, FeedbackCreateRequest, View } from "./types";


function updateConversationClaimReview(
  conversation: Conversation | null,
  claimId: string,
  claim: Record<string, unknown>
): Conversation | null {
  if (!conversation) return conversation;
  return {
    ...conversation,
    turns: conversation.turns.map((turn) => updateTurnClaimReview(turn, claimId, claim) ?? turn)
  };
}

function updateTurnClaimReview(
  turn: ConversationTurn | null,
  claimId: string,
  claim: Record<string, unknown>
): ConversationTurn | null {
  if (!turn) return turn;
  const updateRows = (rows: Record<string, unknown>[] = []) =>
    rows.map((row) => {
      if (String(row.claim_id ?? "") !== claimId) return row;
      return {
        ...row,
        evidence: String(claim.claim_text ?? row.evidence ?? ""),
        text: String(claim.claim_text ?? row.text ?? ""),
        topic: String(claim.topic ?? row.topic ?? ""),
        claim_type: String(claim.claim_type ?? row.claim_type ?? ""),
        exposure_level: String(claim.exposure_level ?? row.exposure_level ?? ""),
        confidence: String(claim.confidence ?? row.confidence ?? ""),
        as_of_date: String(claim.as_of_date ?? row.as_of_date ?? ""),
        evidence_span: String(claim.evidence_span ?? row.evidence_span ?? ""),
        review_status: String(claim.review_status ?? row.review_status ?? ""),
        reviewer_note: String(claim.reviewer_note ?? row.reviewer_note ?? "")
      };
    });
  return {
    ...turn,
    result: {
      ...turn.result,
      evidence_cards: updateRows(turn.result.evidence_cards),
      evidence: updateRows(turn.result.evidence)
    }
  };
}

function App() {
  const [view, setView] = useState<View>(() => new URLSearchParams(window.location.search).has("knowledge_document") ? "knowledge" : new URLSearchParams(window.location.search).has("graph_view") ? "graph" : "chat");
  const [knowledgeVisited, setKnowledgeVisited] = useState(view === "knowledge");
  useEffect(() => { if (view === "knowledge") setKnowledgeVisited(true); }, [view]);
  const [graphVisited, setGraphVisited] = useState(view === "graph");
  useEffect(() => { if (view === "graph") setGraphVisited(true); }, [view]);
  const [input, setInput] = useState("");
  const [toast, setToast] = useState("");
  const [selectedTurn, setSelectedTurn] = useState<ConversationTurn | null>(null);
  const [detailTab, setDetailTab] = useState<DetailTab>("research");
  const [selectedCitation, setSelectedCitation] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const layout = useWorkspaceLayout();
  const workspace = useResearchWorkspace({ setToast, setView, setSidebarOpen, setInput, setSelectedTurn });
  const {
    status, examples, researchRoles, conversations, current, setCurrent,
    thinkingEnabled, setThinkingEnabled, reasoningEffort, setReasoningEffort,
    sending, streamingTurn, streamingProgress, loading, followingTask,
    artifactSelection, setArtifactSelection, resuming, activeTask
  } = workspace;
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [focusMode, setFocusMode] = useState(false);
  const [commandIndex, setCommandIndex] = useState(0);
  const priorTurn = useRef<ConversationTurn | null>(null);
  const hiddenTurn = useRef<ConversationTurn | null>(null);
  const commandTrigger = useRef<HTMLElement | null>(null);
  const previousMode = useRef(layout.mode);
  const sidebarDrag = useRef<{ x: number; width: number } | null>(null);
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); if (!commandOpen) commandTrigger.current = document.activeElement as HTMLElement; setCommandOpen(value => !value); }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "b") { event.preventDefault(); layout.setMode(layout.mode === "hidden" ? "expanded" : "hidden"); }
      if (event.key === "Escape") { if (document.querySelector(".knowledge-dialog")) return; if (commandOpen) { setCommandOpen(false); commandTrigger.current?.focus(); } else if (sidebarOpen) setSidebarOpen(false); }
    };
    window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey);
  }, [layout.mode, commandOpen, sidebarOpen, selectedTurn, view]);
  const [editingId, setEditingId] = useState("");
  const [editingTitle, setEditingTitle] = useState("");

  async function handleDeleteConversation(id: string) {
    if (!window.confirm("删除这段对话？")) return;
    await workspace.removeConversation(id);
  }

  async function handleRename(id: string) {
    const title = editingTitle.trim();
    if (!title) {
      setEditingId("");
      return;
    }
    if (await workspace.renameConversation(id, title)) setEditingId("");
  }

  function handleSubmit(question = input, researchOverride?: boolean, stock?: StockRequest) {
    void workspace.submit(question, researchOverride, stock);
  }

  async function handleClaimReview(claimId: string, payload: ClaimReviewRequest) {
    try {
      const response = await reviewClaim(claimId, payload);
      setToast("Claim 修正已保存");
      setSelectedTurn((turn) => updateTurnClaimReview(turn, claimId, response.claim));
      setCurrent((conversation) => updateConversationClaimReview(conversation, claimId, response.claim));
    } catch (error) {
      setToast(error instanceof Error ? error.message : "保存 Claim 修正失败");
    }
  }

  async function handleFeedback(payload: FeedbackCreateRequest) {
    try {
      await submitFeedback(payload);
      setToast("反馈已保存");
    } catch (error) {
      setToast(error instanceof Error ? error.message : "保存反馈失败");
    }
  }

  const shellClassName = `app-shell sidebar-${layout.mode} view-${view} ${sidebarOpen ? "sidebar-open" : ""} ${selectedTurn && view === "chat" ? "has-inspector" : ""}`;
  const pageNames: Record<View, string> = { chat: "智能问答", knowledge: "知识库", overview: "数据概览", graph: "产业链图谱" };
  const pageEnglish: Record<View, string> = { chat: "RESEARCH WORKSPACE", knowledge: "KNOWLEDGE BASE", overview: "SYSTEM OVERVIEW", graph: "KNOWLEDGE UNIVERSE" };
  function toggleFocus() {
    if (!focusMode) { previousMode.current = layout.mode; priorTurn.current = selectedTurn; layout.setMode("hidden"); setSelectedTurn(null); }
    else { layout.setMode(previousMode.current); setSelectedTurn(priorTurn.current); }
    window.dispatchEvent(new CustomEvent("aika:focus", { detail: !focusMode }));
    setFocusMode(!focusMode);
  }

  const commands: { label: string; category: string; run: () => void }[] = [
    { label: "新建对话", category: "会话", run: () => void workspace.newConversation() },
    ...([ ["智能问答", "chat"], ["知识库", "knowledge"], ["数据概览", "overview"], ["产业链图谱", "graph"] ] as [string, View][]).map(([label, target]) => ({ label, category: "导航", run: () => setView(target) })),
    { label: "搜索历史对话", category: "搜索", run: () => { layout.setMode("expanded"); window.setTimeout(() => document.querySelector<HTMLInputElement>(".history-search")?.focus(), 50); } },
    { label: "搜索资料", category: "搜索", run: () => { setView("knowledge"); window.setTimeout(() => document.querySelector<HTMLInputElement>('[aria-label="搜索资料"]')?.focus(), 200); } },
    { label: "搜索图谱实体", category: "搜索", run: () => { setView("graph"); window.setTimeout(() => document.querySelector<HTMLInputElement>("#graph-search")?.focus(), 200); } },
    { label: "导入资料", category: "资料", run: () => { setView("knowledge"); window.setTimeout(() => document.querySelector<HTMLButtonElement>(".knowledge-heading .knowledge-primary")?.click(), 200); } },
    { label: "展开侧栏", category: "布局", run: () => layout.setMode("expanded") },
    { label: "折叠侧栏", category: "布局", run: () => layout.setMode("collapsed") },
    { label: "隐藏侧栏", category: "布局", run: () => layout.setMode("hidden") },
    { label: "显示或隐藏详情", category: "布局", run: () => { if (view === "chat") { if (selectedTurn) { hiddenTurn.current = selectedTurn; setSelectedTurn(null); } else if (hiddenTurn.current) setSelectedTurn(hiddenTurn.current); } else window.dispatchEvent(new Event("aika:toggle-inspector")); } },
    { label: focusMode ? "退出专注模式" : "进入专注模式", category: "布局", run: toggleFocus },
    { label: "恢复默认布局", category: "布局", run: () => { layout.setMode("expanded"); layout.setWidth(240); layout.setInspectorWidth(440); window.dispatchEvent(new Event("aika:reset-layout")); setToast("已恢复默认布局"); } },
  ];
  const filteredCommands = commands.filter(command => `${command.label} ${command.category}`.toLowerCase().includes(commandQuery.trim().toLowerCase()));
  function executeCommand(index: number) { const command = filteredCommands[index]; if (!command) return; setCommandOpen(false); setCommandQuery(""); setCommandIndex(0); command.run(); }

  return (
    <div className={shellClassName} style={{ "--sidebar-width": `${layout.mode === "expanded" ? layout.width : layout.mode === "collapsed" ? 64 : 0}px` } as React.CSSProperties}>
      <button className="mobile-menu" type="button" onClick={() => setSidebarOpen(true)} aria-label="打开侧栏">
        <Menu size={20} />
      </button>
      {sidebarOpen && <button className="sidebar-scrim" type="button" aria-label="关闭侧栏遮罩" onClick={() => setSidebarOpen(false)} />}
      <Sidebar
        mode={layout.mode}
        onMode={layout.setMode}
        conversations={conversations}
        currentId={current?.id ?? ""}
        view={view}
        editingId={editingId}
        editingTitle={editingTitle}
        onClose={() => setSidebarOpen(false)}
        onNewConversation={workspace.newConversation}
        onLoadConversation={workspace.loadConversation}
        onDeleteConversation={handleDeleteConversation}
        onPin={workspace.togglePin}
        onStartRename={(item) => {
          setEditingId(item.id);
          setEditingTitle(item.title);
        }}
        onRename={handleRename}
        onEditTitle={setEditingTitle}
        onViewChange={(nextView) => {
          setView(nextView);
          setSidebarOpen(false);
        }}
      />
      {layout.mode === "expanded" && <div className="sidebar-resize" role="separator" aria-label="调整侧栏宽度" aria-orientation="vertical" aria-valuemin={180} aria-valuemax={340} aria-valuenow={layout.width} tabIndex={0}
        onPointerDown={event => { sidebarDrag.current = { x: event.clientX, width: layout.width }; event.currentTarget.setPointerCapture(event.pointerId); }}
        onPointerMove={event => { if (!sidebarDrag.current) return; const next = sidebarDrag.current.width + event.clientX - sidebarDrag.current.x; if (next < 145) { layout.setMode("collapsed"); sidebarDrag.current = null; } else layout.setWidth(Math.max(180, Math.min(340, next))); }}
        onPointerUp={() => { sidebarDrag.current = null; }} onPointerCancel={() => { sidebarDrag.current = null; }}
        onDoubleClick={() => layout.setWidth(240)} onKeyDown={event => { if (event.key === "ArrowLeft" || event.key === "ArrowRight") { event.preventDefault(); layout.setWidth(Math.max(180, Math.min(340, layout.width + (event.key === "ArrowLeft" ? -10 : 10)))); } }} />}
      <main className="workspace">
        <header className="workspace-header">
          <div className="workspace-heading"><button type="button" className="header-icon" title="切换侧栏 (Ctrl+B)" aria-label="切换侧栏" onClick={() => { if (window.innerWidth <= 860) setSidebarOpen(true); else layout.setMode(layout.mode === "hidden" ? "expanded" : layout.mode === "expanded" ? "collapsed" : "expanded"); }}><Menu size={17} /></button><span className="header-name">{pageNames[view]}</span><span className="header-breadcrumb">/ {view === "chat" && current?.title ? current.title : pageEnglish[view]}</span></div>
          <div className="header-actions">{view === "chat" && current && <><a href={`/api/conversations/${current.id}/export?format=md`}>MD</a><a href={`/api/conversations/${current.id}/export?format=json`}>JSON</a></>}{view === "overview" && <button type="button" onClick={() => void workspace.refreshStatus()}>刷新</button>}<button type="button" onClick={(event) => { commandTrigger.current = event.currentTarget; setCommandOpen(true); }} title="命令面板 Ctrl+K">搜索 <kbd>⌘ K</kbd></button><button type="button" onClick={toggleFocus}>{focusMode ? "退出专注" : "专注"}</button><button type="button" onClick={() => layout.setMode(layout.mode === "hidden" ? "expanded" : "hidden")}>{layout.mode === "hidden" ? "显示侧栏" : "隐藏侧栏"}</button></div>
        </header>
        <GeometricBackdrop />
        {toast && (
          <div className="toast" role="alert">
            <span>{toast}</span>
            <button type="button" onClick={() => setToast("")} aria-label="关闭提示">
              <X size={16} />
            </button>
          </div>
        )}
        {view === "chat" && (
          <ChatView
            researchEnabled={workspace.researchEnabled}
            onResearchChange={workspace.setResearchEnabled}
            selection={artifactSelection}
            onSelection={setArtifactSelection}
            onContinue={workspace.continueTask}
            resuming={resuming}
            loading={loading}
            conversation={current}
            examples={examples}
            input={input}
            sending={sending || Boolean(activeTask) || followingTask?.cid === current?.id && Boolean(followingTask)}
            roles={researchRoles}
            streamingTurn={streamingTurn}
            streamingProgress={streamingProgress}
            thinkingEnabled={thinkingEnabled}
            reasoningEffort={reasoningEffort}
            reasoningEfforts={status?.settings.reasoning_efforts ?? ["low", "medium", "high"]}
            onInput={setInput}
            onSubmit={handleSubmit}
            onThinkingChange={setThinkingEnabled}
            onReasoningChange={setReasoningEffort}
            onOpenDetails={(turn, citation, tab) => {
              setSelectedCitation(citation || "");
              setSelectedTurn(turn);
              setDetailTab(tab || (citation && turn.research_snapshot?.citation_registry[citation] ? "research" : "evidence"));
            }}
            onFeedback={handleFeedback}
            onExample={(example) => setInput(example)}
          />
        )}
        <div hidden={view !== "knowledge"}>{knowledgeVisited && <Suspense fallback={<p>正在加载知识库…</p>}><KnowledgeView active={view === "knowledge"} /></Suspense>}</div>
        {view === "overview" && <OverviewView status={status} />}
        <div hidden={view !== "graph"}>{graphVisited && <GraphView active={view === "graph"} />}</div>
      </main>
      {commandOpen && <div className="command-backdrop" onMouseDown={() => { setCommandOpen(false); commandTrigger.current?.focus(); }}><div className="command-dialog" role="dialog" aria-modal="true" aria-label="命令面板" onMouseDown={event => event.stopPropagation()}><input autoFocus placeholder="搜索页面或操作…" value={commandQuery} onChange={event => { setCommandQuery(event.target.value); setCommandIndex(0); }} onKeyDown={event => { if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setCommandIndex(index => Math.max(0, Math.min(filteredCommands.length - 1, index + (event.key === "ArrowDown" ? 1 : -1)))); } else if (event.key === "Enter") { event.preventDefault(); executeCommand(commandIndex); } }} />{filteredCommands.map((command, index) => <button key={command.label} className={index === commandIndex ? "selected" : ""} type="button" onMouseEnter={() => setCommandIndex(index)} onClick={() => executeCommand(index)}>{command.label}<span>{command.category}</span></button>)}{!filteredCommands.length && <p>没有匹配的命令</p>}</div></div>}
      <DetailDrawer
        conversationId={current?.id || ""}
        selection={artifactSelection}
        onSelection={setArtifactSelection}
        onRefresh={workspace.refreshResearch}
        researchDisabled={Boolean(activeTask) || sending}
        citation={selectedCitation}
        width={layout.inspectorWidth}
        onWidth={layout.setInspectorWidth}
        roles={researchRoles}
        onRetry={handleSubmit}
        turn={current?.turns.find(turn => turn.task_id && turn.task_id === selectedTurn?.task_id) || (selectedTurn?.request_id === streamingTurn?.request_id ? streamingTurn : selectedTurn)}
        open={Boolean(selectedTurn) && view === "chat"}
        tab={detailTab}
        onTab={setDetailTab}
        onClose={() => setSelectedTurn(null)}
        onClaimReview={handleClaimReview}
      />
    </div>
  );
}

function GraphView(props: { active: boolean }) {
  return <Suspense fallback={<div>正在加载图谱…</div>}><GraphExplorer active={props.active} /></Suspense>;
}

export default App;
