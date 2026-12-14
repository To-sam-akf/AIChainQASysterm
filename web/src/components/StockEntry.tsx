import { useRef, useState } from "react";
import { stockDirectory } from "../api";
import type { StockRequest } from "../types";
import "./StockEntry.css";

export function StockEntry({ disabled, onSubmit }: {
  disabled: boolean;
  onSubmit: (question: string, research: boolean, stock: StockRequest) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [companies, setCompanies] = useState<Awaited<ReturnType<typeof stockDirectory>>>([]);
  const [search, setSearch] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const matches = companies.filter(c => [c.stock_code, c.company, c.full_name].some(s => s.includes(search.trim())));
  const selected = matches.find(c => c.stock_code === code);

  async function open() {
    setError("");
    setCompanies([]);
    setCode("");
    setSearch("");
    dialog.current?.querySelector("form")?.reset();
    dialog.current?.showModal();
    try {
      setCompanies(await stockDirectory());
    } catch {
      setError("公司目录加载失败，请关闭后重试");
    }
  }

  return <>
    <button type="button" className="pill" disabled={disabled} onClick={open}>单股深度研究</button>
    <dialog className="stock-entry" ref={dialog} aria-label="单股深度研究">
      <form onSubmit={event => {
        event.preventDefault();
        if (!selected) return;
        const data = new FormData(event.currentTarget);
        const range = (key: string) => ({ min: Number(data.get(key + "Min")), max: Number(data.get(key + "Max")) });
        const fundamental = range("fundamental"), short = range("event");
        if (fundamental.min > fundamental.max || short.min > short.max) return setError("起始月数不能大于结束月数");
        const time = data.get("time");
        const as_of = time ? time + "+08:00" : undefined;
        if (as_of && Date.parse(as_of) > Date.now()) return setError("分析时点不能晚于当前时间");
        dialog.current?.close();
        onSubmit("单股研究 · " + selected.company + " " + code, true,
          { stock_code: code, as_of, fundamental_months: fundamental, event_months: short });
      }}>
        <strong>单股深度研究</strong>
        <small>按分析时点检索当时可用的资料，并重新核验证据。</small>
        <input aria-label="搜索股票" placeholder="输入公司名称或六位代码" value={search}
          onChange={e => { setSearch(e.target.value); setCode(""); }} />
        <select required aria-label="选择 A 股" value={code} onChange={e => setCode(e.target.value)}>
          <option value="">{matches.length ? "请选择公司" : "暂无匹配公司"}</option>
          {matches.map(c => <option key={c.stock_code} value={c.stock_code}>{c.market} {c.stock_code} {c.full_name}</option>)}
        </select>
        <label>分析时点（北京时间，留空使用提交时间）<input name="time" type="datetime-local" /></label>
        {([["fundamental", "基本面", 12, 36], ["event", "短期事件", 1, 3]] as const).map(([key, label, min, max]) =>
          <div key={key}>{label}（月）
            <input aria-label={label + "起始月数"} name={key + "Min"} type="number" min="1" required defaultValue={min} /> 至
            <input aria-label={label + "结束月数"} name={key + "Max"} type="number" min="1" required defaultValue={max} />
          </div>)}
        {error && <small role="alert">{error}</small>}
        <div><button type="button" className="pill" onClick={() => dialog.current?.close()}>取消</button>
          <button type="submit" disabled={!selected || disabled} className="pill active">开始单股研究</button></div>
      </form>
    </dialog>
  </>;
}
