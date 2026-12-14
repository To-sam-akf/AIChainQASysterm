import { StockEntry } from "./StockEntry";
import type { StockRequest } from "../types";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { Bot, CheckCircle2, ChevronRight, CircleSlash, Download, FileText, Loader2, Save, Send, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { ResearchSummary, researchStatusLabels } from "../ResearchWorkspace";
import { RoleWorkspace } from "../RoleWorkspace";
import type { ArtifactSelection, Conversation, ConversationTurn, DetailTab, FeedbackCreateRequest, ResearchRole } from "../types";
import { cancelOrdinaryTask } from "../api";
import { renderAnswerMarkdown } from "./markdown";

function ChatView(props: {
  selection?: ArtifactSelection;
  onSelection: (selection?: ArtifactSelection) => void;
  onContinue: (turn: ConversationTurn) => void;
  resuming: Record<string, boolean>;
  roles: ResearchRole[];
  loading: boolean;
  conversation: Conversation | null;
  examples: string[];
  input: string;
  sending: boolean;
  streamingTurn: ConversationTurn | null;
  streamingProgress: string[];
  researchEnabled: boolean;
  onResearchChange: (value: boolean) => void;
  thinkingEnabled: boolean;
  reasoningEffort: string;
  reasoningEfforts: string[];
  onInput: (value: string) => void;
  onSubmit: (question?: string, researchOverride?: boolean, stock?: StockRequest) => void;
  onThinkingChange: (value: boolean) => void;
  onReasoningChange: (value: string) => void;
  onOpenDetails: (turn: ConversationTurn, citation?: string, tab?: DetailTab) => void;
  onFeedback: (payload: FeedbackCreateRequest) => Promise<void>;
  onExample: (value: string) => void;
}) {
  const hasTurns = Boolean(props.conversation?.turns.length || props.streamingTurn);
  return (
    <section className={`chat-page ${hasTurns ? "with-turns" : "empty"}`}>
      {!hasTurns ? (
        <div className="hero-chat">
          <div className="hero-mark" aria-hidden="true"><span /><i /></div><div className="hero-kicker">AI RESEARCH WORKSPACE</div>
          <h1>AIKA</h1>
          <p>面向产业链图谱、研报证据与连续追问的专业问答工作台</p>
          <Composer
            value={props.input}
            sending={props.sending}
            researchEnabled={props.researchEnabled}
            onResearchChange={props.onResearchChange}
            thinkingEnabled={props.thinkingEnabled}
            reasoningEffort={props.reasoningEffort}
            reasoningEfforts={props.reasoningEfforts}
            placeholder="请输入你想了解的 AI 算力链产业问题..."
            onChange={props.onInput}
            onSubmit={props.onSubmit}
            onThinkingChange={props.onThinkingChange}
            onReasoningChange={props.onReasoningChange}
          />
          <ExampleRail examples={props.examples} onPick={props.onExample} onSubmit={props.onSubmit} />
          {props.loading && (
            <div className="loading-line">
              <Loader2 size={16} className="spin" />
              <span>正在连接知识图谱与本地证据库</span>
            </div>
          )}
        </div>
      ) : (
        <div className="conversation-layout">
          <div className="conversation-header">
            <div>
              <span className="eyebrow">当前对话</span>
              <h2>{props.conversation?.title}</h2>
            </div>
            {props.conversation && (
              <div className="export-group">
                <a className="export-link" href={`/api/conversations/${props.conversation.id}/export?format=md`}>
                  <Download size={16} />
                  <span>MD</span>
                </a>
                <a className="export-link" href={`/api/conversations/${props.conversation.id}/export?format=json`}>
                  <Download size={16} />
                  <span>JSON</span>
                </a>
              </div>
            )}
          </div>
          <div className="message-list">
            {props.conversation?.turns.map((turn, index) => (
              <MessagePair
                key={`${turn.created_at}-${index}`}
                index={index}
                turn={turn}
                roles={props.roles}
                onRetry={(question) => props.onSubmit(question, turn.research_enabled === false ? false : undefined)}
                onContinue={() => props.onContinue(turn)}
                resumeBusy={props.resuming[turn.task_id || ""]}
                resumeConflict={Boolean(props.conversation?.turns.some(other => other.task_id !== turn.task_id && ["pending", "running"].includes(other.status || "")))}
                isStreaming={turn.status === "pending" || turn.status === "running"}
                conversationId={props.conversation?.id ?? ""}
                onOpenDetails={props.onOpenDetails}
                onFeedback={props.onFeedback}
              />
            ))}
            {props.streamingTurn && (
              <MessagePair
                index={props.conversation?.turns.length ?? 0}
                turn={props.streamingTurn}
                roles={props.roles}
                onRetry={(question) => props.onSubmit(question, props.streamingTurn?.research_enabled === false ? false : undefined)}
                isStreaming
                progressItems={props.streamingProgress}
                conversationId={props.conversation?.id ?? ""}
                onOpenDetails={props.onOpenDetails}
                onFeedback={props.onFeedback}
              />
            )}
            {props.sending && !props.streamingTurn && (
              <div className="assistant-thinking">
                <Loader2 size={18} className="spin" />
                <span>正在启动问答链路</span>
              </div>
            )}
          </div>
          {props.selection && <div className="research-selection" role="status"><strong>基于选中成果创建新研究</strong>
            <span>来源任务：{props.selection.source_task_id}</span>
            {props.selection.artifact_ids.map(id => <button type="button" key={id} aria-label={`移除成果 ${id}`} onClick={() => {
              const ids = props.selection!.artifact_ids.filter(key => key !== id);
              props.onSelection(ids.length ? { ...props.selection!, artifact_ids: ids } : undefined);
            }}>{id} ×</button>)}
            <button type="button" onClick={() => props.onSelection(undefined)}>取消成果引用</button></div>}
          <Composer
            compact
            hasSelection={!!props.selection}
            value={props.input}
            sending={props.sending}
            researchEnabled={props.researchEnabled}
            onResearchChange={props.onResearchChange}
            thinkingEnabled={props.thinkingEnabled}
            reasoningEffort={props.reasoningEffort}
            reasoningEfforts={props.reasoningEfforts}
            placeholder={props.selection ? "输入新的研究问题，将引用选中成果并重新核验…" : "输入追问；部分成果可在工作区显式选择引用…"}
            onChange={props.onInput}
            onSubmit={props.onSubmit}
            onThinkingChange={props.onThinkingChange}
            onReasoningChange={props.onReasoningChange}
          />
        </div>
      )}
    </section>
  );
}

function Composer(props: {
  value: string;
  sending: boolean;
  researchEnabled: boolean;
  onResearchChange: (value: boolean) => void;
  thinkingEnabled: boolean;
  reasoningEffort: string;
  reasoningEfforts: string[];
  placeholder: string;
  compact?: boolean;
  hasSelection?: boolean;
  onChange: (value: string) => void;
  onSubmit: (question?: string, researchOverride?: boolean, stock?: StockRequest) => void;
  onThinkingChange: (value: boolean) => void;
  onReasoningChange: (value: string) => void;
}) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 144)}px`;
  }, [props.value]);

  const reasoningEfforts = props.reasoningEfforts.length ? props.reasoningEfforts : ["low", "medium", "high"];
  const activeReasoningEffort = reasoningEfforts.includes(props.reasoningEffort)
    ? props.reasoningEffort
    : reasoningEfforts[0];

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      props.onSubmit();
    }
  }

  function toggleThinking() {
    props.onThinkingChange(!props.thinkingEnabled);
  }

  function cycleReasoningEffort() {
    if (!props.thinkingEnabled) {
      props.onReasoningChange(activeReasoningEffort);
      props.onThinkingChange(true);
      return;
    }
    const currentIndex = reasoningEfforts.indexOf(activeReasoningEffort);
    const nextEffort = reasoningEfforts[(currentIndex + 1) % reasoningEfforts.length];
    props.onReasoningChange(nextEffort);
  }

  return (
    <div className={`composer ${props.compact ? "compact" : ""}`}>
      {props.researchEnabled && !props.hasSelection && <StockEntry disabled={props.sending || !!props.value.trim()} onSubmit={props.onSubmit} />}
      <textarea
        ref={textareaRef}
        aria-label="输入问题"
        value={props.value}
        rows={1}
        placeholder={props.placeholder}
        onChange={(event) => props.onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="composer-footer">
        <div className="composer-controls">
          <button className={props.researchEnabled ? "pill active" : "pill"} type="button"
            aria-pressed={props.researchEnabled} onClick={() => props.onResearchChange(!props.researchEnabled)}>
            研究流程：{props.researchEnabled ? "开" : "关"}
          </button>
          <button
            className={props.thinkingEnabled ? "pill active" : "pill"}
            type="button"
            disabled={props.sending}
            aria-pressed={props.thinkingEnabled}
            onClick={toggleThinking}
          >
            思考模式：{props.thinkingEnabled ? "开" : "关"}
          </button>
          <button
            className={props.thinkingEnabled ? "pill active" : "pill"}
            type="button"
            disabled={props.sending || !props.thinkingEnabled}
            aria-pressed={props.thinkingEnabled}
            title={props.thinkingEnabled ? "点击切换思考强度" : "开启思考模式后可设置"}
            onClick={cycleReasoningEffort}
          >
            强度：{props.thinkingEnabled ? activeReasoningEffort : "不可用"}
          </button>
        </div>
        <button className="send-button" type="button" aria-label="发送问题" disabled={!props.value.trim() || props.sending} onClick={() => props.onSubmit()}>
          {props.sending ? <Loader2 size={18} className="spin" /> : <Send size={18} />}
        </button>
      </div>
    </div>
  );
}

function ExampleRail(props: { examples: string[]; onPick: (value: string) => void; onSubmit: (value: string) => void }) {
  return (
    <div className="example-rail">
      {props.examples.slice(0, 4).map((example) => (
        <button key={example} type="button" onClick={() => props.onPick(example)} onDoubleClick={() => props.onSubmit(example)}>
          <Sparkles size={14} />
          <span>{example}</span>
        </button>
      ))}
    </div>
  );
}

function MessagePair(props: {
  onContinue?: () => void;
  resumeBusy?: boolean;
  resumeConflict?: boolean;
  roles: ResearchRole[];
  onRetry: (question: string) => void;
  index: number;
  turn: ConversationTurn;
  conversationId: string;
  isStreaming?: boolean;
  progressItems?: string[];
  onOpenDetails: (turn: ConversationTurn, citation?: string, tab?: DetailTab) => void;
  onFeedback: (payload: FeedbackCreateRequest) => Promise<void>;
}) {
  const [cancelError, setCancelError] = useState("");
  const stock = props.turn.investment_research;
  const market = stock?.market === "SZ" ? "深市" : stock?.market === "SH" ? "沪市" : stock?.market || "";
  return (
    <article className="turn">
      <div className="message user-message" aria-label="用户问题">
        <div className="bubble">
          <p>{props.turn.question}</p>
        </div>
      </div>
      {props.turn.research_enabled !== false && <RoleWorkspace turn={props.turn} roles={props.roles} onEvidence={props.onOpenDetails} onCollaboration={() => props.onOpenDetails(props.turn, "", "collaboration")} onRetry={props.onRetry} />}
      <div className="message assistant-message">
        <div className="avatar">
          <Bot size={18} />
        </div>
        <div className="bubble answer">
          <div className="answer-meta">
            <span>{stock ? "单股研究" : `第 ${props.index + 1} 轮`}</span>
            <span>{props.turn.research_enabled === false ? "普通对话 · 未检索/核验" : "研究流程：开"}</span>
            <span>{props.turn.thinking_enabled ? `思考 ${props.turn.reasoning_effort}` : "快速回答"}</span>
            {props.isStreaming ? <span>{props.turn.research_enabled === false ? "正在回复" : "草稿，待核查"}</span> : <span>{props.turn.research_enabled === false ? (props.turn.status === "completed" ? "回答完成" : props.turn.status === "interrupted" ? "回答已中断" : "回答失败") : props.turn.status && props.turn.status !== "completed" ? `${researchStatusLabels[props.turn.status]}，以下为未完成内容` : props.turn.outcome === "partial" ? "部分研究报告，存在覆盖缺口" : "最终回答"}</span>}
          </div>
          {stock && (
            <div className="investment-scope">
              <strong>{stock.full_name || stock.company || stock.stock_code}</strong>
              <span>{market ? `${market} A 股 ` : ""}{stock.stock_code}</span>
              <span>分析时点（北京时间） {stock.as_of || "提交时确定"}</span>
              <span>基本面展望 {stock.fundamental_months.min}–{stock.fundamental_months.max} 个月</span>
              <span>短期事件 {stock.event_months.min}–{stock.event_months.max} 个月</span>
              {stock.template_version && <span>通用模板 v{stock.template_version}</span>}
            </div>
          )}
          {props.turn.thinking_enabled && Boolean(props.progressItems?.length) && (
            <ThoughtProgress items={props.progressItems ?? []} />
          )}
          <div className="answer-text" onClick={(event) => { const target = event.target as HTMLElement; const citation = target.closest<HTMLElement>("[data-citation]"); if (citation) props.onOpenDetails(props.turn, citation.dataset.citation); }}>
            {props.turn.answer ? (
              <>
                {renderAnswerMarkdown(props.turn.answer)}
                {props.isStreaming && <span className="stream-caret" />}
              </>
            ) : props.isStreaming ? (
              <div className="stream-placeholder">
                <Loader2 size={16} className="spin" />
                <span>正在生成答案</span>
              </div>
            ) : (
              <div className="stream-placeholder">{props.turn.research_enabled === false ? "本轮未生成答案，请查看错误后重试。" : "本轮未生成答案，请重试；可在证据与诊断中查看详情。"}</div>
            )}
          </div>
          <ResearchSummary key={props.turn.task_id} turn={props.turn}
            onOpen={(target) => props.onOpenDetails(props.turn, target || "", "research")}
            onResume={props.onContinue} busy={props.resumeBusy} conflict={props.resumeConflict} />
          {props.turn.research_enabled === false && props.turn.error && <p role="alert">{props.turn.error}</p>}
          {props.isStreaming && props.turn.research_enabled === false && props.turn.task_id && (
            <button type="button" onClick={() => { void cancelOrdinaryTask(props.conversationId, props.turn.task_id!).catch(() => setCancelError("取消失败，请稍后重试。")); }}>取消回答</button>
          )}
          {cancelError && <p role="alert">{cancelError}</p>}
          {!props.isStreaming && props.turn.research_enabled === false && props.turn.status !== "completed" && (
            <button type="button" onClick={() => props.onRetry(props.turn.question)}>重新提问</button>
          )}
          {!props.isStreaming && props.turn.research_enabled !== false && (
            <>
              <div className="answer-action-row">
                <button className="details-button" type="button" onClick={() => props.onOpenDetails(props.turn)}>
                  <FileText size={15} />
                  <span>查看证据与诊断</span>
                  <ChevronRight size={15} />
                </button>
              </div>
              <FeedbackControls
                conversationId={props.conversationId}
                turnIndex={props.index}
                turn={props.turn}
                onFeedback={props.onFeedback}
              />
            </>
          )}
        </div>
      </div>
    </article>
  );
}

function FeedbackControls(props: {
  conversationId: string;
  turnIndex: number;
  turn: ConversationTurn;
  onFeedback: (payload: FeedbackCreateRequest) => Promise<void>;
}) {
  const [helpful, setHelpful] = useState<boolean | null>(null);
  const [evidenceSupported, setEvidenceSupported] = useState<boolean | null>(null);
  const [missingAnswer, setMissingAnswer] = useState<boolean | null>(null);
  const [humanScore, setHumanScore] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    try {
      await props.onFeedback({
        conversation_id: props.conversationId,
        turn_index: props.turnIndex,
        question: props.turn.question,
        answer_hash: hashText(props.turn.answer),
        helpful,
        evidence_supported: evidenceSupported,
        missing_answer: missingAnswer,
        human_score: humanScore ? Number(humanScore) : null,
        note,
        citation_ids: citationIdsFromTurn(props.turn)
      });
      setSaved(true);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="feedback-panel" onSubmit={submit}>
      <div className="feedback-toggles">
        <button className={helpful === true ? "active" : ""} type="button" onClick={() => setHelpful(helpful === true ? null : true)}>
          <ThumbsUp size={14} />
          <span>有帮助</span>
        </button>
        <button className={helpful === false ? "active negative" : ""} type="button" onClick={() => setHelpful(helpful === false ? null : false)}>
          <ThumbsDown size={14} />
          <span>无帮助</span>
        </button>
        <button
          className={evidenceSupported === true ? "active" : ""}
          type="button"
          onClick={() => setEvidenceSupported(evidenceSupported === true ? null : true)}
        >
          <CheckCircle2 size={14} />
          <span>证据支持</span>
        </button>
        <button
          className={evidenceSupported === false ? "active negative" : ""}
          type="button"
          onClick={() => setEvidenceSupported(evidenceSupported === false ? null : false)}
        >
          <CircleSlash size={14} />
          <span>证据不足</span>
        </button>
        <button
          className={missingAnswer === true ? "active negative" : ""}
          type="button"
          onClick={() => setMissingAnswer(missingAnswer === true ? null : true)}
        >
          <FileText size={14} />
          <span>有遗漏</span>
        </button>
      </div>
      <div className="feedback-note-row">
        <select value={humanScore} onChange={(event) => setHumanScore(event.target.value)} aria-label="人工评分">
          <option value="">人工评分</option>
          {[5, 4, 3, 2, 1].map((score) => (
            <option key={score} value={score}>
              {score} 分
            </option>
          ))}
        </select>
        <input value={note} placeholder="补充反馈" onChange={(event) => setNote(event.target.value)} />
        <button type="submit" disabled={saving || saved}>
          {saving ? <Loader2 size={14} className="spin" /> : saved ? <CheckCircle2 size={14} /> : <Save size={14} />}
          <span>{saved ? "已保存" : "保存反馈"}</span>
        </button>
      </div>
    </form>
  );
}

function citationIdsFromTurn(turn: ConversationTurn) {
  const rows = turn.result.evidence_cards?.length ? turn.result.evidence_cards : turn.result.evidence;
  return rows.map((row) => String(row.citation_id ?? "")).filter(Boolean);
}

function hashText(text: string) {
  let hash = 5381;
  for (let index = 0; index < text.length; index += 1) {
    hash = ((hash << 5) + hash) ^ text.charCodeAt(index);
  }
  return (hash >>> 0).toString(16);
}

function ThoughtProgress(props: { items: string[] }) {
  return (
    <div className="thought-progress" aria-live="polite">
      {props.items.map((item, index) => (
        <div className="thought-step" key={`${item}-${index}`}>
          <span>{index + 1}</span>
          <p>{item}</p>
        </div>
      ))}
    </div>
  );
}


export { ChatView };
