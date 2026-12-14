import { DocumentGraphCandidates } from "./DocumentGraphCandidates";
import { useEffect, useState } from "react";

type GraphState = { status: string; failure_stage?: string; error_code?: string; retryable?: boolean; counts?: Record<string, number> };
const labels: Record<string, string> = { not_requested: "未请求", queued: "排队中", extracting: "抽取中", resolving: "实体解析中", writing: "图谱写入中", ready: "图谱处理完成", partial: "部分完成，存在待审核项", failed: "处理失败", stale: "待更新", cancelled: "已取消" };

export function DocumentGraphStatus({ documentId, version }: { documentId: string; version: number }) {
  const [state, setState] = useState<GraphState | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let running = false;
    setState(null); setError("");
    const read = async () => {
      if (running) return;
      running = true;
      try {
        const response = await fetch(`/api/knowledge/documents/${encodeURIComponent(documentId)}/graph?version=${version}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!response.ok) { setState(null); setError(response.status === 503 ? "图谱服务未配置或暂不可用" : "图谱状态读取失败"); return; }
        const data = await response.json() as GraphState;
        if (!controller.signal.aborted) { setState(data); setError(""); }
      } catch { if (!controller.signal.aborted) setError("图谱状态读取失败"); }
      finally { running = false; }
    };
    void read();
    const timer = window.setInterval(() => void read(), 3000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [documentId, version]);
  async function request() {
    setBusy(true);
    try {
      const response = await fetch(`/api/knowledge/documents/${encodeURIComponent(documentId)}/graph`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ version }),
      });
      if (!response.ok) { setError("图谱处理未受理，请稍后重试"); return; }
      setState(await response.json() as GraphState); setError("");
    } catch { setError("图谱处理请求失败"); }
    finally { setBusy(false); }
  }
  const canRequest = state && ["not_requested", "failed", "stale"].includes(state.status);
  return <section aria-label="文档图谱状态">
    <h3>图谱处理 · 版本 {version}</h3>
    <p role="status">{error || (state ? labels[state.status] || state.status : "正在读取图谱状态…")}</p>
    {state?.failure_stage && <p>失败阶段：{state.failure_stage}</p>}
    {state?.counts && <p>实体 {state.counts.entities ?? 0} · 关系候选 {state.counts.assertions ?? state.counts.candidates ?? 0} · 证据 {state.counts.evidence ?? 0}</p>}
    {canRequest && <button type="button" disabled={busy} onClick={() => void request()}>{busy ? "正在提交…" : state.status === "not_requested" ? "构建图谱" : "重试图谱处理"}</button>}
    {state && !error && <DocumentGraphCandidates key={`${documentId}:${version}`} documentId={documentId} version={version} />}
  </section>;
}
