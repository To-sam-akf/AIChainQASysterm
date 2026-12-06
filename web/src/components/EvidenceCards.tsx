import { FormEvent, useState } from "react";
import { Loader2, Pencil, Save } from "lucide-react";
import type { ClaimReviewRequest, GraphEdge } from "../types";
import { GraphCanvas } from "./GraphCanvas";
import { CLAIM_REVIEW_STATUSES, CLAIM_TYPE_LABELS, EVIDENCE_KIND_LABELS, EXPOSURE_LABELS } from "./labels";

function ClaimReviewPanel(props: {
  row: Record<string, unknown>;
  claimId: string;
  onSubmit: (claimId: string, payload: ClaimReviewRequest) => Promise<void>;
}) {
  const [claimText, setClaimText] = useState(fieldText(props.row, "evidence"));
  const [topic, setTopic] = useState(fieldText(props.row, "topic"));
  const [claimType, setClaimType] = useState(fieldText(props.row, "claim_type"));
  const [exposureLevel, setExposureLevel] = useState(fieldText(props.row, "exposure_level"));
  const [evidenceSpan, setEvidenceSpan] = useState(fieldText(props.row, "evidence_span"));
  const [confidence, setConfidence] = useState(fieldText(props.row, "confidence"));
  const [asOfDate, setAsOfDate] = useState(fieldText(props.row, "as_of_date"));
  const [reviewStatus, setReviewStatus] = useState(fieldText(props.row, "review_status") || "revised");
  const [reviewerNote, setReviewerNote] = useState(fieldText(props.row, "reviewer_note"));
  const [saving, setSaving] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      await props.onSubmit(props.claimId, {
        claim_text: claimText,
        topic,
        claim_type: claimType,
        exposure_level: exposureLevel,
        evidence_span: evidenceSpan,
        confidence,
        as_of_date: asOfDate,
        review_status: reviewStatus,
        reviewer_note: reviewerNote
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <details className="claim-review">
      <summary>
        <Pencil size={14} />
        <span>修正 Claim</span>
      </summary>
      <form onSubmit={handleSubmit}>
        <label>
          Claim
          <textarea value={claimText} rows={4} onChange={(event) => setClaimText(event.target.value)} />
        </label>
        <div className="review-grid">
          <label>
            主题
            <input value={topic} onChange={(event) => setTopic(event.target.value)} />
          </label>
          <label>
            类型
            <select value={claimType} onChange={(event) => setClaimType(event.target.value)}>
              <option value="">未分类</option>
              {Object.entries(CLAIM_TYPE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            敞口
            <select value={exposureLevel} onChange={(event) => setExposureLevel(event.target.value)}>
              <option value="">未分级</option>
              {Object.entries(EXPOSURE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            状态
            <select value={reviewStatus} onChange={(event) => setReviewStatus(event.target.value)}>
              {CLAIM_REVIEW_STATUSES.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            置信度
            <input value={confidence} onChange={(event) => setConfidence(event.target.value)} />
          </label>
          <label>
            时点
            <input value={asOfDate} onChange={(event) => setAsOfDate(event.target.value)} />
          </label>
        </div>
        <label>
          原文证据
          <textarea value={evidenceSpan} rows={3} onChange={(event) => setEvidenceSpan(event.target.value)} />
        </label>
        <label>
          备注
          <textarea value={reviewerNote} rows={2} onChange={(event) => setReviewerNote(event.target.value)} />
        </label>
        <button type="submit" disabled={saving}>
          {saving ? <Loader2 size={15} className="spin" /> : <Save size={15} />}
          <span>保存修正</span>
        </button>
      </form>
    </details>
  );
}

function EvidenceCards(props: {
  rows: Record<string, unknown>[];
  empty: string;
  onClaimReview: (claimId: string, payload: ClaimReviewRequest) => Promise<void>;
}) {
  if (!props.rows.length) return <div className="empty-table">{props.empty}</div>;
  const groups = props.rows.reduce<Record<string, Record<string, unknown>[]>>((acc, row) => {
    const kind = fieldText(row, "kind") || "other";
    const label = EVIDENCE_KIND_LABELS[kind] ?? kind;
    acc[label] = acc[label] ?? [];
    acc[label].push(row);
    return acc;
  }, {});
  return (
    <div className="evidence-groups">
      {Object.entries(groups).map(([label, rows]) => (
        <section className="evidence-group" key={label}>
          <div className="evidence-group-title">
            <span>{label}</span>
            <b>{rows.length}</b>
          </div>
          {rows.map((row, index) => (
            <EvidenceCardView
              row={row}
              key={`${fieldText(row, "citation_id") || label}-${index}`}
              onClaimReview={props.onClaimReview}
            />
          ))}
        </section>
      ))}
    </div>
  );
}

function EvidenceCardView(props: {
  row: Record<string, unknown>;
  onClaimReview: (claimId: string, payload: ClaimReviewRequest) => Promise<void>;
}) {
  const row = props.row;
  const citationId = fieldText(row, "citation_id");
  const claimId = fieldText(row, "claim_id");
  const title = fieldText(row, "title") || fieldText(row, "source") || "证据";
  const evidence = fieldText(row, "evidence");
  const evidenceSpan = fieldText(row, "evidence_span");
  const source = fieldText(row, "source");
  const page = fieldText(row, "page");
  const section = fieldText(row, "section");
  const claimType = fieldText(row, "claim_type");
  const exposureLevel = fieldText(row, "exposure_level");
  const confidence = fieldText(row, "confidence");
  const score = fieldText(row, "score");
  const semanticScore = fieldText(row, "semantic_score");
  const semanticRefId = fieldText(row, "semantic_ref_id");
  const knowledgeId = fieldText(row, "document_id") || /^knowledge:([0-9a-f]{32}):/.exec(semanticRefId)?.[1] || "";
  const knowledgeVersion = /^knowledge:[0-9a-f]{32}:(\d+):/.exec(semanticRefId)?.[1];
  const reviewStatus = fieldText(row, "review_status");
  const reviewerNote = fieldText(row, "reviewer_note");
  return (
    <article className="evidence-card" data-citation-id={citationId}>
      <div className="evidence-card-head">
        <div>
          <span className="citation-pill">{citationId || "E?"}</span>
          <strong>{title}</strong>
        </div>
        <div className="evidence-tags">
          {claimType && <span>{CLAIM_TYPE_LABELS[claimType] ?? claimType}</span>}
          {exposureLevel && <span>{EXPOSURE_LABELS[exposureLevel] ?? exposureLevel}</span>}
          {reviewStatus && <span>{reviewStatus}</span>}
        </div>
      </div>
      <p>{evidence || "无证据文本"}</p>
      {evidenceSpan && evidenceSpan !== evidence && <p className="evidence-span">原文：{evidenceSpan}</p>}
      <div className="evidence-meta">
        {source && <span>{source}</span>}
        {page && <span>p.{page}</span>}
        {section && <span>{section}</span>}
        {confidence && <span>置信度 {confidence}</span>}
        {semanticScore && semanticScore !== "0" && <span>semantic {semanticScore}</span>}
        {semanticRefId && <span>{semanticRefId}</span>}
        {knowledgeId && !row.source_deleted && <a href={`/?knowledge_document=${encodeURIComponent(knowledgeId)}${knowledgeVersion ? `&knowledge_version=${knowledgeVersion}` : ""}`} target="_blank" rel="noreferrer">查看资料原文</a>}
        {score && <span>score {score}</span>}
      </div>
      {reviewerNote && <div className="review-note">审校备注：{reviewerNote}</div>}
      {fieldText(row, "kind") === "claim" && claimId && (
        <ClaimReviewPanel row={row} claimId={claimId} onSubmit={props.onClaimReview} />
      )}
    </article>
  );
}

function fieldText(row: Record<string, unknown>, key: string) {
  const value = row[key];
  if (value === null || value === undefined) return "";
  return String(value);
}

function JsonBlock(props: { value: unknown; title?: string }) {
  return (
    <div className="json-block">
      {props.title && <h4>{props.title}</h4>}
      <pre>{JSON.stringify(props.value ?? {}, null, 2)}</pre>
    </div>
  );
}

function SubgraphMini(props: { edges: GraphEdge[] }) {
  return <GraphCanvas edges={props.edges} variant="compact" empty="当前答案没有可展示的子图" />;
}


export { EvidenceCards, JsonBlock, SubgraphMini };
