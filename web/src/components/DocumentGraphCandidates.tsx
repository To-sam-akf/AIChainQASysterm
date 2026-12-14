import { useState } from "react";

type Candidate = { evidence_id: string; assertion_id: string; review_status: string; subject_name: string; object_name: string; predicate: string; quote: string; page: string };
export function DocumentGraphCandidates({ documentId, version }: { documentId: string; version: number }) {
  const [rows, setRows] = useState<Candidate[] | null>(null);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const base = `/api/knowledge/documents/${encodeURIComponent(documentId)}/graph`;
  async function load() {
    setBusy(true);
    try {
      const response = await fetch(`${base}/candidates?version=${version}`);
      if (!response.ok) throw new Error("候选证据读取失败");
      const result = await response.json() as { candidates: Candidate[] };
      setRows(result.candidates);
    } catch { setMessage("候选证据读取失败"); }
    finally { setBusy(false); }
  }
  async function review(row: Candidate, status: string) {
    if (!reason.trim()) { setMessage("请填写审核理由"); return; }
    setBusy(true);
    try {
      const response = await fetch(`${base}/review`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        version, evidence_id: row.evidence_id, assertion_id: row.assertion_id,
        expected_status: row.review_status, status, actor: "local-user", reason,
      }) });
      if (!response.ok) { setMessage("审核未保存，请刷新候选后重试"); return; }
      setRows(current => current?.map(item => item.evidence_id === row.evidence_id && item.assertion_id === row.assertion_id ? { ...item, review_status: status } : item) ?? null);
      setMessage("审核已保存，请在图谱状态区更新图谱。接受前请核对关系方向、实体身份与原文是否一致。");
    } catch { setMessage("审核保存失败"); }
    finally { setBusy(false); }
  }
  return <section aria-label="图谱候选审核">
    <button type="button" disabled={busy} onClick={() => void load()}>{rows ? "刷新候选证据" : "查看实体关系及证据"}</button>
    {rows && <><p>接受表示确认实体身份和关系均有原文支持。待审关系不用于默认回答。</p>
      <label>审核理由<input maxLength={1000} value={reason} onChange={event => setReason(event.target.value)} /></label>
      {!rows.length && <p>当前版本暂无候选证据。</p>}
      {rows.map(row => <article key={`${row.assertion_id}:${row.evidence_id}`}>
        <p>{row.subject_name} → {row.predicate} → {row.object_name}</p>
        <blockquote>{row.quote}</blockquote><p>页码：{row.page || "未提供"} · {({ pending_review: "待审核", accepted: "已接受", rejected: "已拒绝" } as Record<string, string>)[row.review_status] || row.review_status}</p>
        <button disabled={busy || !reason.trim() || row.review_status === "accepted"} onClick={() => void review(row, "accepted")}>接受</button>
        <button disabled={busy || !reason.trim() || row.review_status === "rejected"} onClick={() => void review(row, "rejected")}>拒绝</button>
        <button disabled={busy || !reason.trim() || row.review_status === "pending_review"} onClick={() => void review(row, "pending_review")}>撤销审核</button>
      </article>)}
    </>}
    {message && <p role="status">{message}</p>}
  </section>;
}
