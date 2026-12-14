export type Role = "user" | "assistant";

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turn_count: number;
  preview: string;
  pinned: boolean;
  unfinished_tasks?: { research_enabled?: boolean; task_id: string; status: TaskStatus; reason_code: string; public_message: string }[];
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turns: ConversationTurn[];
  pinned: boolean;
}

export interface ResearchRole {
  id: string;
  name: string;
  avatar: string;
  responsibility: string;
  capabilities: string[];
}

export interface RoleEvent {
  type: "role_event";
  event_id: string;
  seq: number;
  task_id: string;
  conversation_id: string;
  created_at: string;
  role_id: string;
  step_id: string;
  status: "pending" | "running" | "completed" | "failed" | "skipped" | "degraded";
  summary: string;
  reason?: string;
  references?: Record<string, unknown>[];
  document?: KnowledgeDocument;
  evidence_gaps?: Record<string, unknown>[];
  conflicts?: Record<string, unknown>[];
}

export interface KnowledgeDocument {
  document_id: string;
  title: string;
  status: string;
  semantic_status?: string;
  error?: string;
  active_version?: number;
  pending_version?: number;
  source_deleted?: boolean;
}

export interface ConversationTurn {
  investment_research?: StockRequest;
  research_enabled?: boolean;
  task_id?: string;
  request_id?: string;
  lead_role_id?: string;
  status?: TaskStatus;
  outcome?: "complete" | "partial" | null;
  research_snapshot?: ResearchSnapshot;
  error?: string;
  events?: MessageStreamEvent[];
  created_at: string;
  question: string;
  answer: string;
  thinking_enabled: boolean;
  reasoning_effort: string;
  result: QAResult;
}

export interface QAResult {
  question: string;
  contextual_question: string;
  answer: string;
  reasoning_content: string;
  answer_type: string;
  plan: Record<string, unknown>;
  cypher: string;
  cypher_params: Record<string, unknown>;
  cypher_source: string;
  graph_records: Record<string, unknown>[];
  rag_hits: Record<string, unknown>[];
  evidence_cards: Record<string, unknown>[];
  evidence: Record<string, unknown>[];
  research_outputs?: ResearchOutputs;
  verification?: VerificationResult;
  subgraph: GraphEdge[];
  diagnostics: Record<string, unknown>;
  errors: string[];
}

export interface ResearchOutputs {
  report?: {
    title: string;
    markdown: string;
    sections: { title: string; content: string }[];
    report_type?: string;
    report_type_label?: string;
    coverage?: Record<string, unknown>;
    spec?: ReportSpec;
    html?: string;
  };
  company_compare_table?: {
    columns: string[];
    rows: Record<string, string>[];
  };
  risk_checklist?: Record<string, string>[];
  evidence_gaps?: Record<string, string>[];
  verification?: VerificationResult;
  task_outputs?: Record<string, unknown>;
  meta?: Record<string, unknown>;
}

export interface ReportSpec {
  report_type: string;
  topic: string;
  title: string;
  report_type_label?: string;
  usability?: string;
  coverage?: Record<string, unknown>;
  executive_summary?: Record<string, unknown>;
  charts?: ReportCharts;
  appendix?: Record<string, unknown>;
}

export interface ReportCharts {
  flow_map?: FlowMapChart;
  company_coverage_heatmap?: CompanyCoverageHeatmapChart;
  evidence_strength_bar?: EvidenceStrengthBarChart;
  source_freshness_timeline?: FreshnessTimelineChart;
}

export interface CompanyCoverageHeatmapChart {
  title?: string;
  columns?: string[];
  rows?: string[];
  cells?: Array<{
    company: string;
    segment: string;
    score: number;
    evidence_ids?: string[];
    reason?: string;
  }>;
  empty_message?: string;
}

export interface EvidenceStrengthBarChart {
  title?: string;
  counts?: Record<string, number>;
  empty_message?: string;
}

export interface FlowMapChart {
  title?: string;
  nodes?: Array<{ id: string; label: string }>;
  links?: Array<{ source: string; target: string; value: number; evidence_ids?: string[] }>;
  caption?: string;
  empty_message?: string;
}

export interface FreshnessTimelineChart {
  title?: string;
  items?: Array<{ year: string; count: number; freshness: string }>;
  empty_message?: string;
}

export interface ConflictClaim {
  citation_id?: string;
  claim_id?: string;
  title?: string;
  evidence?: string;
  source?: string;
  page?: string;
  as_of_date?: string;
  claim_type?: string;
  exposure_level?: string;
}

export interface ConflictGroup {
  conflict_group_id: string;
  conflict_type: string;
  topic?: string;
  company?: string;
  claim_a: ConflictClaim;
  claim_b: ConflictClaim;
  resolution: string;
  confidence?: string;
}

export interface VerificationResult {
  status: "pass" | "warn" | "fail" | string;
  checks: Record<string, unknown>;
  evidence_gaps?: Record<string, string>[];
  conflict_groups?: ConflictGroup[];
}

export interface ClaimReviewRequest {
  claim_text?: string;
  claim_type?: string;
  topic?: string;
  companies?: string[] | string;
  evidence_span?: string;
  exposure_level?: string;
  confidence?: string;
  as_of_date?: string;
  review_status?: string;
  reviewer_note?: string;
}

export interface ClaimReviewResponse {
  claim: Record<string, unknown>;
  review: Record<string, unknown>;
}

export interface FeedbackCreateRequest {
  conversation_id: string;
  turn_index: number;
  question: string;
  answer_hash: string;
  helpful?: boolean | null;
  evidence_supported?: boolean | null;
  missing_answer?: boolean | null;
  human_score?: number | null;
  note?: string;
  citation_ids?: string[];
}

export interface FeedbackResponse {
  feedback: Record<string, unknown>;
}

export interface GraphEdge {
  source: string;
  target: string;
  label: string;
  source_type: string;
  target_type: string;
  source_kind?: string;
  citation_id?: string;
  claim_type?: string;
  exposure_level?: string;
}

export interface ApiStatus {
  graph_backend: string;
  neo4j_enabled: boolean;
  rag_enabled: boolean;
  research_enabled: boolean;
  embedding_enabled: boolean;
  llm_enabled: boolean;
  csv_graph_enabled: boolean;
  graph_data_dir: string;
  errors: {
    graph: string;
    rag: string;
    research: string;
    embedding: string;
    llm: string;
  };
  stats: GraphStats;
  settings: {
    thinking_enabled: boolean;
    reasoning_effort: string;
    reasoning_efforts: string[];
    agent_enabled: boolean;
    agent_max_steps: number;
    hyde_enabled?: boolean;
    hyde_query_mode?: string;
    hyde_max_chars?: number;
  };
}

export interface GraphStats {
  companies: number;
  reports: number;
  entities: number;
  relations: number;
  entity_counts: Record<string, number>;
  relation_counts: Record<string, number>;
  research?: {
    claims?: number;
    dossiers?: number;
    reviewed_claims?: number;
    rejected_claims?: number;
    direct_exposure_companies?: number;
    claim_type_counts?: Record<string, number>;
  };
}

export interface GraphSummary extends GraphStats {
  companies_options: string[];
  technologies_options: string[];
  relation_options: Record<string, string>;
}

export interface GraphSubgraph {
  rows: Record<string, unknown>[];
  edges: GraphEdge[];
  svg: string;
}

export type TaskStatus = "pending" | "running" | "interrupted" | "blocked" | "completed" | "failed";
export interface ResearchRecovery {
  can_resume: boolean; read_only: boolean; reason_code: string;
  resume_enabled?: boolean;
  public_message: string; safe_next_action: string;
  last_completed_node?: string; next_node?: string;
}
export interface ResearchArtifact {
  artifact_id: string; type: string; content_hash: string; plan_item_id?: string;
  available: boolean; evidence_uid?: string; reason_code?: string;
  source_dependencies?: { source_id: string; version: string; as_of_date?: string | null; period?: string; published_at?: string }[];
  origin_task_id?: string; origin_artifact_id?: string;
}
export interface ResearchPlanItem {
  id: string; goal: string; kind: string; status: string; company?: string; dimension?: string;
  parent_item_id?: string | null; created_revision?: number;
  dependencies: string[]; reason?: string; outcome?: "complete" | "partial";
  result_refs: string[]; evidence_refs: string[]; gap_refs: string[];
  coverage_cells?: { company: string; period?: string; dimension?: string; status: string; reason?: string }[];
}
export interface ResearchSnapshot {
  conversation_id: string; task_id: string; attempt_id: string | null;
  checkpoint_id: string | null; revision: number | null; last_seq: number;
  status: TaskStatus; outcome?: "complete" | "partial" | null;
  answer: string; generation_id?: string | null; recovery: ResearchRecovery;
  plan: { plan_revision?: number; items?: ResearchPlanItem[]; change_log?: Record<string, unknown>[]; stop_reason?: string | null };
  manifest: Record<string, ResearchArtifact>; citation_registry: Record<string, string>;
  budget: { limits?: { max_calls: number; max_retrieval_rounds: number; max_retries: number }; calls_reserved?: number; calls_used?: number; remaining_calls?: number; context?: Record<string, unknown> };
  report_artifact_id?: string; import_provenance?: Record<string, unknown>[];
  source_redacted?: boolean; source_stale?: boolean; source_unavailable?: boolean;
  resume_operations?: {request_id: string; outcome: string; failure?: { public_message: string }}[];
}
export interface ArtifactSelection { source_task_id: string; artifact_ids: string[] }
export interface ResumeRequest { request_id: string; expected_checkpoint_id: string; expected_revision: number }
export interface ResumeResponse { task_id: string; attempt_id: string; status: TaskStatus; snapshot: ResearchSnapshot; failure?: { public_message: string }; persisted?: boolean }
export interface ArtifactContent { task_id: string; artifact_id: string; content_hash: string; type: string; content: unknown }
interface EventEnvelope { seq?: number; task_id?: string; attempt_id?: string; revision?: number; base_revision?: number | null; generation_id?: string }
export type MessageStreamEvent = EventEnvelope & (
  | RoleEvent
  | { type: "task"; status: TaskStatus; task_id: string; lead_role_id?: string; outcome?: "complete" | "partial"; seq: number }
  | { type: "progress"; stage: string; message: string; seq?: number }
  | { type: "answer_delta"; content: string; seq?: number }
  | { type: "research_state"; state: Partial<ResearchSnapshot> & { can_resume?: boolean; reason_code?: string; public_message?: string; safe_next_action?: string } }
  | { type: "plan_updated"; plan_revision: number; items: ResearchPlanItem[]; removed_ids: string[]; stop_reason?: string; change_log?: Record<string, unknown>[] }
  | { type: "workspace_updated"; manifest: Record<string, ResearchArtifact>; citation_registry: Record<string, string>; invalidated_ids: string[]; report_artifact_id?: string; import_provenance?: Record<string, unknown>[] }
  | { type: "draft_replaced"; generation_id: string }
  | { type: "research_snapshot"; snapshot: ResearchSnapshot }
  | { type: "final"; conversation: Conversation; turn: ConversationTurn; snapshot?: ResearchSnapshot }
  | { type: "error"; message: string; seq?: number });

export type View = "chat" | "overview" | "graph" | "knowledge";
export type DetailTab = "collaboration" | "research" | "verification" | "evidence" | "cypher" | "diagnostics" | "graph";

export interface StockRequest {
  stock_code: string;
  as_of?: string;
  fundamental_months: { min: number; max: number };
  event_months: { min: number; max: number };
  company?: string;
  full_name?: string;
  market?: string;
  template_version?: number;
}
