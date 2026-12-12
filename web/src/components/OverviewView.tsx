import { useEffect, useMemo, useState } from "react";
import { getGraphSummary } from "../api";
import type { ApiStatus, GraphSummary } from "../types";

function OverviewView(props: { status: ApiStatus | null }) {
  const stats = props.status?.stats;
  const researchStats = stats?.research;
  const [graphSummary, setGraphSummary] = useState<GraphSummary | null>(null);
  useEffect(() => {
    let active = true;
    getGraphSummary().then(payload => { if (active) setGraphSummary(payload); }).catch(() => undefined);
    return () => { active = false; };
  }, []);
  const companies = graphSummary?.companies ?? stats?.companies;
  const reports = graphSummary?.reports ?? stats?.reports;
  const entities = graphSummary?.entities ?? stats?.entities;
  const relations = graphSummary?.relations ?? stats?.relations;
  const entityCounts = graphSummary?.entity_counts ?? stats?.entity_counts ?? {};
  const relationCounts = graphSummary?.relation_counts ?? stats?.relation_counts ?? {};
  return (
    <section className="page-panel">
      <div className="page-header">
        <span className="eyebrow">SYSTEM OVERVIEW</span>
        <h1>数据概览</h1>
        <p>图谱、RAG、Embedding 和 LLM 状态集中展示，便于演示前快速确认系统健康度。</p>
      </div>
      <div className="metric-grid">
        <MetricCard label="公司" value={companies} />
        <MetricCard label="报告" value={reports} />
        <MetricCard label="实体" value={entities} />
        <MetricCard label="关系" value={relations} />
        <MetricCard label="Claim" value={researchStats?.claims} />
        <MetricCard label="Dossier" value={researchStats?.dossiers} />
        <MetricCard label="已审校 Claim" value={researchStats?.reviewed_claims} />
        <MetricCard label="直接敞口公司" value={researchStats?.direct_exposure_companies} />
      </div>
      <div className="status-strip">
        <StatusPill label="图谱后端" value={props.status?.graph_backend?.toUpperCase() ?? "UNKNOWN"} />
        <StatusPill label="Neo4j" value={props.status?.neo4j_enabled ? "可用" : "降级/未启用"} />
        <StatusPill label="本地 RAG" value={props.status?.rag_enabled ? "就绪" : "未构建"} />
        <StatusPill label="投研层" value={props.status?.research_enabled ? "就绪" : "未构建"} />
        <StatusPill label="LLM" value={props.status?.llm_enabled ? "就绪" : "未配置"} />
        <StatusPill label="Embedding" value={props.status?.embedding_enabled ? "就绪" : "未启用"} />
      </div>
      <div className="chart-grid">
        <BarList title="实体分布" data={entityCounts} />
        <BarList title="关系分布" data={relationCounts} />
      </div>
    </section>
  );
}

function MetricCard(props: { label: string; value?: number }) {
  return (
    <div className="metric-card">
      <span>{props.label}</span>
      <strong>{props.value?.toLocaleString() ?? "—"}</strong>
    </div>
  );
}

function StatusPill(props: { label: string; value: string }) {
  return (
    <div className="status-pill">
      <span>{props.label}</span>
      <strong>{props.value}</strong>
    </div>
  );
}

function BarList(props: { title: string; data: Record<string, number> }) {
  const entries = useMemo(() => Object.entries(props.data).sort((a, b) => b[1] - a[1]).slice(0, 10), [props.data]);
  const max = Math.max(...entries.map(([, value]) => value), 1);
  return (
    <div className="bar-card">
      <h3>{props.title}</h3>
      {entries.map(([label, value]) => (
        <div className="bar-row" key={label}>
          <span>{label}</span>
          <div>
            <i style={{ width: `${Math.max((value / max) * 100, 4)}%` }} />
          </div>
          <b>{value}</b>
        </div>
      ))}
    </div>
  );
}


export { OverviewView };
