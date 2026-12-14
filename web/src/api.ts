import type { StockRequest } from "./types";
import type {
  ApiStatus,
  ClaimReviewRequest,
  ClaimReviewResponse,
  Conversation,
  ConversationSummary,
  FeedbackCreateRequest,
  FeedbackResponse,
  GraphSubgraph,
  GraphSummary,
  MessageStreamEvent,
  ResearchRole, ResearchSnapshot, ResumeRequest, ResumeResponse, ArtifactContent, ArtifactSelection, ConversationTurn
} from "./types";
import { applyTaskEvent, mergeResearchSnapshot, ResearchResyncRequired } from "./researchEvents";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    const info = detail as { public_message?: string; failure?: { public_message?: string } };
    super(typeof detail === "string" ? detail : info?.public_message || info?.failure?.public_message || `请求失败（${status}）`);
  }
}

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {})
    },
    ...options
  });
  if (!response.ok) {
    let detail: unknown = `${response.status} ${response.statusText}`;
    try {
      const payload = await response.json();
      detail = payload.detail || detail;
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function getStatus(): Promise<ApiStatus> {
  return request<ApiStatus>("/api/status");
}

export async function getExamples(): Promise<string[]> {
  const payload = await request<{ examples: string[] }>("/api/examples");
  return payload.examples;
}

export function submitFeedback(payload: FeedbackCreateRequest): Promise<FeedbackResponse> {
  return request<FeedbackResponse>("/api/feedback", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export async function listConversations(): Promise<ConversationSummary[]> {
  const payload = await request<{ conversations: ConversationSummary[] }>("/api/conversations");
  return payload.conversations;
}

export function createConversation(title = ""): Promise<Conversation> {
  return request<Conversation>("/api/conversations", {
    method: "POST",
    body: JSON.stringify({ title })
  });
}

export function getConversation(id: string): Promise<Conversation> {
  return request<Conversation>(`/api/conversations/${encodeURIComponent(id)}`);
}

export function updateConversationTitle(id: string, title: string): Promise<Conversation> {
  return request<Conversation>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify({ title })
  });
}

export function updateConversationPin(id: string, pinned: boolean): Promise<Conversation> {
  return request<Conversation>(`/api/conversations/${encodeURIComponent(id)}/pin`, {
    method: "PATCH", body: JSON.stringify({ pinned })
  });
}

export function deleteConversation(id: string): Promise<void> {
  return request<void>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: "DELETE"
  });
}

export async function sendMessage(
  id: string,
  question: string,
  thinkingEnabled: boolean,
  reasoningEffort: string
): Promise<Conversation> {
  const payload = await request<{ conversation: Conversation }>(
    `/api/conversations/${encodeURIComponent(id)}/messages`,
    {
      method: "POST",
      body: JSON.stringify({
        question,
        thinking_enabled: thinkingEnabled,
        reasoning_effort: reasoningEffort
      })
    }
  );
  return payload.conversation;
}

export function listResearchRoles(): Promise<{ roles: ResearchRole[] }> {
  return request("/api/agent/roles");
}

export async function streamMessage(
  id: string,
  question: string,
  thinkingEnabled: boolean,
  reasoningEffort: string,
  onEvent: (event: MessageStreamEvent) => void,
  requestId = crypto.randomUUID(),
  signal?: AbortSignal,
  selection?: ArtifactSelection,
  researchEnabled = false,
  investment_research?: StockRequest
): Promise<Conversation> {
  const response = await fetch(`/api/conversations/${encodeURIComponent(id)}/messages/stream`, {
    method: "POST", signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, thinking_enabled: thinkingEnabled, reasoning_effort: reasoningEffort,
      request_id: requestId, research_enabled: researchEnabled, investment_research, ...selection })
  });
  return consumeMessageStream(response, onEvent);
}

export async function subscribeTaskEvents(id: string, taskId: string, afterSeq: number,
  onEvent: (event: MessageStreamEvent) => void, signal?: AbortSignal): Promise<Conversation> {
  const response = await fetch(`/api/conversations/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}/events?after_seq=${afterSeq}`, { signal });
  return consumeMessageStream(response, onEvent);
}

const taskUrl = (id: string, taskId: string) => `/api/conversations/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}`;
export function getResearchSnapshot(id: string, taskId: string, signal?: AbortSignal): Promise<ResearchSnapshot> {
  return request(`${taskUrl(id, taskId)}/research`, { signal });
}
export function getResearchArtifact(id: string, taskId: string, artifactId: string, signal?: AbortSignal): Promise<ArtifactContent> {
  return request(`${taskUrl(id, taskId)}/artifacts/${encodeURIComponent(artifactId)}`, { signal });
}
export function continueResearchTask(id: string, taskId: string, payload: ResumeRequest): Promise<ResumeResponse> {
  return request(`${taskUrl(id, taskId)}/resume`, { method: "POST", body: JSON.stringify(payload), signal: AbortSignal.timeout(30000) });
}

export async function followResearchTask(id: string, taskId: string, onEvent: (event: MessageStreamEvent) => void, signal?: AbortSignal): Promise<Conversation> {
  while (!signal?.aborted) {
    const snapshot = await getResearchSnapshot(id, taskId, signal);
    let observed = mergeResearchSnapshot({ task_id: taskId, answer: "", events: [], result: {} } as unknown as ConversationTurn, snapshot);
    onEvent({ type: "research_snapshot", snapshot });
    try {
      return await subscribeTaskEvents(id, taskId, snapshot.last_seq, event => {
        observed = applyTaskEvent(observed, event, true);
        onEvent(event);
      }, signal);
    } catch (error) {
      if (!(error instanceof ResearchResyncRequired)) throw error;
      // Saved events are the buffer. A fresh atomic snapshot covers every delta
      // through its last_seq; resubscribe only after that cursor.
    }
  }
  throw new DOMException("订阅已取消", "AbortError");
}

async function consumeMessageStream(response: Response, onEvent: (event: MessageStreamEvent) => void): Promise<Conversation> {
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const payload = await response.json();
      message = payload.detail || message;
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new Error(message);
  }
  if (!response.body) {
    throw new Error("当前浏览器不支持流式响应");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalConversation: Conversation | null = null;
  let streamError: Error | null = null;

  function dispatchBlock(block: string) {
    const lines = block.split("\n");
    let eventType = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) return;
    const payload = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
    const event = { type: eventType, ...payload } as MessageStreamEvent;
    onEvent(event);
    if (event.type === "final") {
      finalConversation = event.conversation;
    } else if (event.type === "error") {
      streamError = new Error(event.message || "生成失败");
    }
  }

  try { while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    buffer = buffer.replace(/\r\n/g, "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary).trim();
      buffer = buffer.slice(boundary + 2);
      if (block) dispatchBlock(block);
      boundary = buffer.indexOf("\n\n");
    }
    if (done) break;
  }
  const tail = buffer.trim();
  if (tail) dispatchBlock(tail);
  } finally { await reader.cancel().catch(() => undefined); reader.releaseLock(); }
  if (!finalConversation && streamError) throw streamError;
  if (!finalConversation) throw new Error("流式响应未返回最终结果");
  return finalConversation;
}

export function getGraphSummary(): Promise<GraphSummary> {
  return request<GraphSummary>("/api/graph/summary");
}

export function getGraphSubgraph(params: {
  company?: string;
  technology?: string;
  relation_type?: string;
}): Promise<GraphSubgraph> {
  const query = new URLSearchParams();
  if (params.company) query.set("company", params.company);
  if (params.technology) query.set("technology", params.technology);
  if (params.relation_type) query.set("relation_type", params.relation_type);
  return request<GraphSubgraph>(`/api/graph/subgraph?${query.toString()}`);
}

export function reviewClaim(claimId: string, payload: ClaimReviewRequest): Promise<ClaimReviewResponse> {
  return request<ClaimReviewResponse>(`/api/research/claims/${encodeURIComponent(claimId)}/review`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export async function cancelOrdinaryTask(conversationId: string, taskId: string): Promise<void> {
  const response = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}/tasks/${encodeURIComponent(taskId)}/cancel`, { method: "POST" });
  if (!response.ok) throw new Error("取消普通对话失败");
}

export const stockDirectory = () => request<Array<{ stock_code: string; company: string; full_name: string; market: string }>>("/api/investment/companies");
