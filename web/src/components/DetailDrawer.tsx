import { useEffect } from "react";
import { ResearchWorkspace } from "../ResearchWorkspace";
import { RoleWorkspace } from "../RoleWorkspace";
import { Inspector } from "../workspace/Inspector";
import type { ArtifactSelection, ClaimReviewRequest, ConversationTurn, DetailTab, ResearchRole } from "../types";
import { EvidenceCards, JsonBlock, SubgraphMini } from "./EvidenceCards";
import { ResearchOutputsView } from "./ResearchOutputs";
import { VerificationPanel } from "./VerificationPanel";
import { verificationFromResult } from "./conversationDisplay";

function DetailDrawer(props: {
  conversationId: string;
  selection?: ArtifactSelection;
  onSelection: (selection?: ArtifactSelection) => void;
  onRefresh: (taskId: string) => void;
  researchDisabled: boolean;
  turn: ConversationTurn | null;
  citation: string;
  roles: ResearchRole[];
  onRetry: (question: string) => void;
  width: number;
  onWidth: (width: number) => void;
  open: boolean;
  tab: DetailTab;
  onTab: (tab: DetailTab) => void;
  onClose: () => void;
  onClaimReview: (claimId: string, payload: ClaimReviewRequest) => Promise<void>;
}) {
  useEffect(() => {
    if (!props.open || props.tab !== "evidence" || !props.citation) return;
    const timer = window.setTimeout(() => { const cards = document.querySelectorAll<HTMLElement>(".evidence-card[data-citation-id]"); [...cards].find(card => card.dataset.citationId === props.citation)?.scrollIntoView({ block: "nearest" }); }, 50);
    return () => window.clearTimeout(timer);
  }, [props.open, props.tab, props.citation, props.turn]);

  if (!props.turn || !props.open) return null;
  const result = props.turn.result;
  const evidence = result.evidence_cards?.length ? result.evidence_cards : result.evidence;
  const verification = verificationFromResult(result);

  return (
    <Inspector title={result.answer_type || "问答诊断"} label="证据详情" width={props.width} onWidth={props.onWidth} onClose={props.onClose}>
      {result.contextual_question && result.contextual_question !== result.question && (
        <div className="context-note">上下文改写：{result.contextual_question}</div>
      )}
      <div className="drawer-tabs">
        {[
          ["collaboration", "协作"],
          ["research", "投研"],
          ["verification", "验证"],
          ["evidence", "证据"],
          ["cypher", "查询"],
          ["diagnostics", "诊断"],
          ["graph", "子图"]
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={props.tab === key ? "active" : ""}
            onClick={() => props.onTab(key as DetailTab)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="drawer-body">
        {props.tab === "collaboration" && <RoleWorkspace turn={props.turn} roles={props.roles} onEvidence={() => props.onTab("evidence")} onRetry={props.onRetry} defaultExpanded />}
        {props.tab === "research" && <>{props.turn.research_snapshot && <ResearchWorkspace key={props.turn.task_id}
          snapshot={props.turn.research_snapshot} conversationId={props.conversationId} citation={props.citation}
          selection={props.selection} onSelection={props.onSelection} disabled={props.researchDisabled}
          onRefresh={() => props.onRefresh(props.turn!.task_id!)} />}
          <ResearchOutputsView outputs={result.research_outputs} /></>}
        {props.tab === "verification" && <VerificationPanel verification={verification} />}
        {props.tab === "evidence" && (
          <EvidenceCards rows={evidence} empty="当前没有证据卡片" onClaimReview={props.onClaimReview} />
        )}
        {props.tab === "cypher" && (
          <div className="code-stack">
            <pre>{result.cypher || "无 Cypher 查询"}</pre>
            <JsonBlock value={result.cypher_params} />
          </div>
        )}
        {props.tab === "diagnostics" && (
          <div className="code-stack">
            <JsonBlock value={result.plan} title="问题规划" />
            <JsonBlock value={result.diagnostics} title="诊断信息" />
            {result.errors?.map((error) => (
              <div className="warning" key={error}>
                {error}
              </div>
            ))}
          </div>
        )}
        {props.tab === "graph" && <SubgraphMini edges={result.subgraph} />}
      </div>
    </Inspector>
  );
}


export { DetailDrawer };
