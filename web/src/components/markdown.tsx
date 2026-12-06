import type { ReactNode } from "react";

function renderAnswerMarkdown(markdown: string): ReactNode[] {
  const lines = markdown.split(/\r?\n/);
  const rendered: ReactNode[] = [];
  const cells = (line: string) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, "|"));
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    const text = line.trim();
    const separator = lines[index + 1]?.trim();
    if (text.includes("|") && separator?.includes("|") && cells(separator).every((cell) => /^:?-{3,}:?$/.test(cell))) {
      const headers = cells(text);
      const rows: string[][] = [];
      const tableIndex = index;
      index += 2;
      while (index < lines.length && lines[index].trim().includes("|") && lines[index].trim()) {
        rows.push(cells(lines[index]));
        index += 1;
      }
      index -= 1;
      rendered.push(<div className="table-wrap markdown-table-wrap" key={tableIndex} tabIndex={0} aria-label="表格，可横向滚动">
        <table className="markdown-table"><thead><tr>{headers.map((header, i) => <th scope="col" key={i}>{renderInlineMarkdown(header)}</th>)}</tr></thead>
          <tbody>{rows.map((row, i) => <tr key={i}>{headers.map((_, j) => <td key={j}>{renderInlineMarkdown(row[j] ?? "")}</td>)}</tr>)}</tbody>
        </table>
      </div>);
      continue;
    }
    if (!text) { rendered.push(<div className="answer-space" key={index} />); continue; }
    if (text.startsWith("### ")) {
      rendered.push(<h3 key={index}>{renderInlineMarkdown(text.slice(4))}</h3>); continue;
    }
    if (text.startsWith("## ")) {
      rendered.push(<h3 key={index}>{renderInlineMarkdown(text.slice(3))}</h3>); continue;
    }
    const bulletMatch = text.match(/^[-*]\s+(.+)$/);
    if (bulletMatch) {
      rendered.push(
        <p className="answer-bullet" key={index}>
          <span>•</span>
          <span>{renderInlineMarkdown(bulletMatch[1])}</span>
        </p>
      ); continue;
    }
    const orderedMatch = text.match(/^(\d+)\.\s+(.+)$/);
    if (orderedMatch) {
      rendered.push(
        <p className="answer-bullet" key={index}>
          <span>{orderedMatch[1]}.</span>
          <span>{renderInlineMarkdown(orderedMatch[2])}</span>
        </p>
      ); continue;
    }
    rendered.push(<p key={index}>{renderInlineMarkdown(text)}</p>);
  }
  return rendered;
}

function renderInlineMarkdown(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\[E\d+\])/g).filter(Boolean).map((part, index) => {
    if (/^\[E\d+\]$/.test(part)) return <button type="button" className="inline-citation" data-citation={part.slice(1, -1)} key={index} title="查看证据">{part}</button>;
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    return <span key={index}>{part}</span>;
  });
}


export { renderAnswerMarkdown };
