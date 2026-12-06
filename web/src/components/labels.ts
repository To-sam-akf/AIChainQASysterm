export const EVIDENCE_KIND_LABELS: Record<string, string> = {
  dossier: "Dossier",
  claim: "Claim",
  graph: "Graph",
  rag: "RAG"
};

export const CLAIM_TYPE_LABELS: Record<string, string> = {
  company_exposure: "公司敞口",
  mechanism: "技术机理",
  bottleneck: "瓶颈",
  indicator: "领先指标",
  risk: "风险",
  supply_chain: "产业传导",
  trend: "趋势",
  policy: "政策"
};

export const EXPOSURE_LABELS: Record<string, string> = {
  core: "核心敞口",
  direct: "直接敞口",
  indirect: "间接敞口",
  mentioned: "仅提及"
};

export const CLAIM_REVIEW_STATUSES = [
  ["revised", "已修正"],
  ["approved", "已确认"],
  ["needs_review", "待复核"],
  ["rejected", "噪声/弃用"]
];

export const CONFLICT_TYPE_LABELS: Record<string, string> = {
  optimistic_vs_risk: "乐观判断 vs 风险披露",
  old_vs_new: "新旧证据冲突",
  exposure_level_conflict: "敞口等级冲突",
  technical_route_conflict: "技术路线冲突"
};

