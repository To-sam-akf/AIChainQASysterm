import { BarChart3, Boxes, ClipboardList, FileText, Table2 } from "lucide-react";
import { ContextMenu } from "../workspace/ContextMenu";
import type { CompanyCoverageHeatmapChart, EvidenceStrengthBarChart, FlowMapChart, FreshnessTimelineChart, ReportCharts, ResearchOutputs } from "../types";
import { renderAnswerMarkdown } from "./markdown";

function ResearchOutputsView(props: { outputs?: ResearchOutputs }) {
  const outputs = props.outputs;
  if (!outputs) return <div className="empty-table">当前回答没有生成投研产物</div>;
  const report = outputs.report;
  const charts = report?.spec?.charts;
  const hasCharts = hasReportChartData(charts);
  const table = outputs.company_compare_table;
  const risks = outputs.risk_checklist ?? [];
  const gaps = outputs.evidence_gaps ?? [];
  return (
    <div className="research-output">
      <TaskOutputsView outputs={outputs.task_outputs} />
      <ReportChartsView charts={charts} />
      <section className="research-section">
        <div className="research-section-title">
          <FileText size={16} />
          {report?.markdown ? <ContextMenu label="研究报告操作" actions={[{ label: "复制报告", run: () => { void navigator.clipboard.writeText(report.markdown).catch(() => window.alert("复制失败，请检查浏览器权限")); } }]}><span>{report.title || "投研简报"}</span></ContextMenu> : <span>{report?.title || "投研简报"}</span>}
        </div>
        <div className="research-report">
          {report?.sections?.length ? (
            report.sections.filter((section) => !(hasCharts && section.title === "图表")).map((section) => (
              <div className="research-report-section" key={section.title}>
                <h4>{section.title}</h4>
                <div>{renderAnswerMarkdown(section.content)}</div>
              </div>
            ))
          ) : (
            <div className="empty-table">当前证据不足以生成报告</div>
          )}
        </div>
      </section>
      <section className="research-section">
        <div className="research-section-title">
          <Table2 size={16} />
          <span>公司对比表</span>
        </div>
        <ResearchTable rows={table?.rows ?? []} empty="当前证据不足以生成公司对比表" />
      </section>
      <section className="research-section">
        <div className="research-section-title">
          <ClipboardList size={16} />
          <span>风险清单</span>
        </div>
        <ResearchList rows={risks} primaryKey="risk" secondaryKeys={["scope", "priority", "follow_up", "citation_id"]} empty="当前证据不足以生成风险清单" />
      </section>
      <section className="research-section">
        <div className="research-section-title">
          <FileText size={16} />
          <span>证据缺口</span>
        </div>
        <ResearchList rows={gaps} primaryKey="gap" secondaryKeys={["priority", "suggested_source"]} empty="当前证据包未识别出关键缺口" />
      </section>
    </div>
  );
}

function ReportChartsView(props: { charts?: ReportCharts }) {
  const charts = props.charts;
  if (!hasReportChartData(charts)) return null;
  return (
    <section className="research-section report-chart-section">
      <div className="research-section-title">
        <BarChart3 size={16} />
        <span>证据覆盖图表</span>
      </div>
      <div className="report-chart-grid">
        <EvidenceStrengthChart chart={charts?.evidence_strength_bar} />
        <FreshnessTimelineChartView chart={charts?.source_freshness_timeline} />
        <CompanyHeatmapChart chart={charts?.company_coverage_heatmap} />
        <FlowMapChartView chart={charts?.flow_map} />
      </div>
    </section>
  );
}

function hasReportChartData(charts?: ReportCharts): boolean {
  if (!charts) return false;
  return (
    Boolean(charts.company_coverage_heatmap?.cells?.length) ||
    Boolean(charts.evidence_strength_bar?.counts && Object.values(charts.evidence_strength_bar.counts).some(Boolean)) ||
    Boolean(charts.flow_map?.links?.length) ||
    Boolean(charts.source_freshness_timeline?.items?.length)
  );
}

function EvidenceStrengthChart(props: { chart?: EvidenceStrengthBarChart }) {
  const counts = props.chart?.counts ?? {};
  const entries = Object.entries(counts);
  if (!entries.some(([, value]) => Number(value) > 0)) return <ChartEmpty title={props.chart?.title ?? "证据强度柱状图"} message={props.chart?.empty_message} />;
  const max = Math.max(...entries.map(([, value]) => Number(value)), 1);
  const labels: Record<string, string> = {
    direct: "直接证据",
    indirect: "间接证据",
    mentioned: "仅提及",
    unsupported: "未支撑",
    no_evidence: "无证据"
  };
  return (
    <article className="report-chart-card">
      <div className="report-chart-head">
        <strong>{props.chart?.title ?? "证据强度柱状图"}</strong>
        <span>数量</span>
      </div>
      <div className="evidence-bar-chart">
        {entries.map(([key, value]) => (
          <div className="evidence-bar-row" key={key}>
            <span>{labels[key] ?? key}</span>
            <div>
              <i style={{ width: `${(Number(value) / max) * 100}%` }} />
            </div>
            <b>{value}</b>
          </div>
        ))}
      </div>
      <p className="chart-note">敞口级别按证据卡统计；未支撑和无证据按审计条目统计，统计口径不同。</p>
    </article>
  );
}

function FreshnessTimelineChartView(props: { chart?: FreshnessTimelineChart }) {
  const items = props.chart?.items ?? [];
  if (!items.length) return <ChartEmpty title="来源年份分布" message={props.chart?.empty_message} />;
  const max = Math.max(...items.map((item) => Number(item.count)), 1);
  return (
    <article className="report-chart-card">
      <div className="report-chart-head">
        <strong>来源年份分布</strong>
        <span>证据卡数</span>
      </div>
      <p className="chart-note">仅统计标注日期的证据卡；新鲜度为报告生成时的状态。</p>
      <div className="freshness-timeline-chart">
        {items.map((item) => (
          <div className={`freshness-year ${item.freshness || "unknown"}`} key={item.year}>
            <span>{item.year}</span>
            <div>
              <i style={{ height: `${Math.max((Number(item.count) / max) * 100, 12)}%` }} />
            </div>
            <b>{item.count}</b>
            <em>{freshnessLabel(item.freshness)}</em>
          </div>
        ))}
      </div>
    </article>
  );
}

function CompanyHeatmapChart(props: { chart?: CompanyCoverageHeatmapChart }) {
  const chart = props.chart;
  const rows = chart?.rows ?? [];
  const columns = chart?.columns ?? [];
  const cells = chart?.cells ?? [];
  if (!rows.length || !columns.length || !cells.length) return <ChartEmpty title={chart?.title ?? "公司覆盖热力图"} message={chart?.empty_message} />;
  const cellMap = new Map(cells.map((cell) => [`${cell.company}\u0000${cell.segment}`, cell]));
  return (
    <article className="report-chart-card wide">
      <div className="report-chart-head">
        <strong>{chart?.title ?? "公司覆盖热力图"}</strong>
        <span>0 无证据 · 5 高覆盖</span>
      </div>
      <div className="heatmap-wrap">
        <table className="coverage-heatmap">
          <thead>
            <tr>
              <th>公司</th>
              {columns.map((column) => <th key={column}>{column}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row}>
                <th>{row}</th>
                {columns.map((column) => {
                  const cell = cellMap.get(`${row}\u0000${column}`);
                  const score = clampNumber(Number(cell?.score ?? 0), 0, 5);
                  return (
                    <td key={column}>
                      <span className={`heatmap-score score-${score}`} title={`${cell?.reason || "无证据"} ${cell?.evidence_ids?.join("、") || ""}`}>
                        {score}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

function FlowMapChartView(props: { chart?: FlowMapChart }) {
  const links = props.chart?.links ?? [];
  if (!links.length) return <ChartEmpty title="证据关联" message={props.chart?.empty_message} />;
  return (
    <article className="report-chart-card wide">
      <div className="report-chart-head">
        <strong>证据关联</strong>
        <span>共 {links.length} 条</span>
      </div>
      <p className="chart-note">展示记录中的起点、关联对象和本地权重，不能据此判断供应链关系或市场规模。历史报告的起点可能是文档名称。</p>
      <div className="table-wrap flow-relations-wrap" tabIndex={0} aria-label="证据关联表，可滚动查看">
        <table className="markdown-table flow-relations">
          <thead><tr><th scope="col">记录起点</th><th scope="col">关联对象</th><th scope="col">权重</th><th scope="col">证据编号</th></tr></thead>
          <tbody>{links.map((link, index) => <tr key={`${link.source}-${link.target}-${index}`}>
            <td>{link.source}</td><td>{link.target}</td><td>{link.value}</td><td>{link.evidence_ids?.join("、") || "未标注"}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </article>
  );
}

function ChartEmpty(props: { title: string; message?: string }) {
  return (
    <article className="report-chart-card empty">
      <div className="report-chart-head">
        <strong>{props.title}</strong>
        <span>No chart data</span>
      </div>
      <div className="empty-table">{props.message || "当前证据不足"}</div>
    </article>
  );
}

function freshnessLabel(value: string) {
  return { fresh: "新鲜", aging: "较旧", stale: "过期", unknown: "未知" }[value] ?? value;
}

function clampNumber(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, Math.round(value)));
}

function TaskOutputsView(props: { outputs?: Record<string, unknown> }) {
  const outputs = props.outputs;
  if (!outputs) return null;
  const schemaType = String(outputs.schema_type ?? "");
  const taskLabel = String(outputs.task_label ?? schemaType);
  const cards = taskOutputCards(outputs);
  if (!cards.length) return null;
  return (
    <section className="research-section task-output-section">
      <div className="research-section-title">
        <Boxes size={16} />
        <span>{taskLabel || "任务结构化输出"}</span>
      </div>
      <div className="task-output-grid">
        {cards.map((card) => (
          <article className="task-output-card" key={card.title}>
            <strong>{card.title}</strong>
            <ResearchList rows={card.rows} primaryKey={card.primaryKey} secondaryKeys={card.secondaryKeys} empty="当前证据不足" />
          </article>
        ))}
      </div>
    </section>
  );
}

function taskOutputCards(outputs: Record<string, unknown>) {
  const specs = [
    { key: "common_drivers", title: "共同驱动", primaryKey: "evidence", secondaryKeys: ["scope", "citation_id"] },
    { key: "differences", title: "差异点", primaryKey: "business_position", secondaryKeys: ["company", "leading_indicators", "citations"] },
    { key: "risk_differences", title: "风险差异", primaryKey: "risks", secondaryKeys: ["company", "citations"] },
    { key: "technology_products", title: "产品/技术", primaryKey: "evidence", secondaryKeys: ["scope", "citation_id"] },
    { key: "indicators", title: "指标证据", primaryKey: "evidence", secondaryKeys: ["scope", "citation_id"] },
    { key: "counter_evidence", title: "反证/边界", primaryKey: "evidence", secondaryKeys: ["scope", "citation_id"] },
    { key: "follow_up_indicators", title: "跟踪指标", primaryKey: "indicator", secondaryKeys: ["scope", "citation_id"] },
    { key: "missing_companies", title: "缺失公司证据", primaryKey: "gap", secondaryKeys: ["priority", "suggested_source"] },
    { key: "missing_metrics", title: "缺失指标证据", primaryKey: "gap", secondaryKeys: ["priority", "suggested_source"] },
    { key: "missing_risks", title: "缺失风险证据", primaryKey: "gap", secondaryKeys: ["priority", "suggested_source"] },
    { key: "evidence_index", title: "证据索引", primaryKey: "title", secondaryKeys: ["citation_id", "source", "page"] }
  ];
  return specs
    .map((spec) => ({
      ...spec,
      rows: arrayRecords(outputs[spec.key])
    }))
    .filter((item) => item.rows.length > 0)
    .slice(0, 4);
}

function arrayRecords(value: unknown): Record<string, string>[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => {
      if (item && typeof item === "object" && !Array.isArray(item)) {
        return Object.fromEntries(Object.entries(item as Record<string, unknown>).map(([key, val]) => [key, String(val ?? "")]));
      }
      return { value: String(item ?? "") };
    })
    .filter((row) => Object.values(row).some(Boolean));
}

function ResearchTable(props: { rows: Record<string, string>[]; empty: string }) {
  if (!props.rows.length) return <div className="empty-table">{props.empty}</div>;
  return (
    <div className="research-table">
      {props.rows.slice(0, 10).map((row) => (
        <article className="research-row" key={row.company}>
          <div>
            <strong>{row.company || "公司"}</strong>
            <span>{row.chain_segment || "未识别"} · {row.exposure_level || "未分级"}</span>
          </div>
          <p>{row.business_evidence || "当前证据不足"}</p>
          <dl>
            <dt>指标</dt>
            <dd>{row.leading_indicators || "当前证据不足"}</dd>
            <dt>风险</dt>
            <dd>{row.risks || "当前证据不足"}</dd>
            <dt>证据</dt>
            <dd>{row.citations || "无"}</dd>
          </dl>
        </article>
      ))}
    </div>
  );
}

function ResearchList(props: {
  rows: Record<string, string>[];
  primaryKey: string;
  secondaryKeys: string[];
  empty: string;
}) {
  if (!props.rows.length) return <div className="empty-table">{props.empty}</div>;
  return (
    <div className="research-list">
      {props.rows.slice(0, 12).map((row, index) => (
        <article className="research-list-item" key={`${row[props.primaryKey]}-${index}`}>
          <p>{row[props.primaryKey]}</p>
          <div>
            {props.secondaryKeys.map((key) => (
              row[key] ? <span key={key}>{row[key]}</span> : null
            ))}
          </div>
        </article>
      ))}
    </div>
  );
}


export { ResearchOutputsView, ResearchList, arrayRecords };
