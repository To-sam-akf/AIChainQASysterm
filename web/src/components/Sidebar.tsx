import { useState } from "react";
import { BarChart3, Boxes, FileText, History, MessageSquareText, Pencil, Plus, Trash2, X } from "lucide-react";
import { researchStatusLabels } from "../ResearchWorkspace";
import { ContextMenu } from "../workspace/ContextMenu";
import type { ConversationSummary, View } from "../types";

function Sidebar(props: {
  mode: "expanded" | "collapsed" | "hidden";
  onMode: (mode: "expanded" | "collapsed" | "hidden") => void;
  conversations: ConversationSummary[];
  currentId: string;
  view: View;
  editingId: string;
  editingTitle: string;
  onClose: () => void;
  onNewConversation: () => void;
  onLoadConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  onPin: (item: ConversationSummary) => void;
  onStartRename: (item: ConversationSummary) => void;
  onRename: (id: string) => void;
  onEditTitle: (title: string) => void;
  onViewChange: (view: View) => void;
}) {
  const [historyQuery, setHistoryQuery] = useState("");
  return (
    <aside className="sidebar">
      <button className="mobile-close" type="button" onClick={props.onClose} aria-label="关闭侧栏">
        <X size={18} />
      </button>
      <div className="brand">
        <div className="brand-mark">
          <span />
          <span />
        </div>
        <div className="brand-text">AIKA</div>
      </div>

      <button className="new-chat" title="新对话" type="button" onClick={props.onNewConversation}>
        <Plus size={19} />
        <span>新对话</span>
      </button>

      <nav className="nav-list" aria-label="主导航">
        <button className={props.view === "chat" ? "active" : ""} title="智能问答" type="button" onClick={() => props.onViewChange("chat")}>
          <MessageSquareText size={20} />
          <span>智能问答</span>
        </button>
        <button className={props.view === "knowledge" ? "active" : ""} title="知识库" type="button" onClick={() => props.onViewChange("knowledge")}>
          <FileText size={20} /><span>知识库</span>
        </button>
        <button
          className={props.view === "overview" ? "active" : ""}
          title="数据概览"
          type="button"
          onClick={() => props.onViewChange("overview")}
        >
          <BarChart3 size={20} />
          <span>数据概览</span>
        </button>
        <button className={props.view === "graph" ? "active" : ""} title="产业链图谱" type="button" onClick={() => props.onViewChange("graph")}>
          <Boxes size={20} />
          <span>产业链图谱</span>
        </button>
      </nav>

      <button className="collapsed-history" type="button" title="展开历史记录" aria-label="展开历史记录" onClick={() => props.onMode("expanded")}><History size={19} /></button>
      <section className="history-panel">
        <div className="section-title">
          <History size={16} />
          <span>问答历史</span>
        </div>
        <input className="history-search" aria-label="搜索历史对话" placeholder="搜索历史对话" value={historyQuery} onChange={event => setHistoryQuery(event.target.value)} />
        <div className="history-list">
          {props.conversations.length === 0 && <div className="empty-history">暂无历史对话</div>}
          {props.conversations.filter(item => `${item.title} ${item.preview}`.toLowerCase().includes(historyQuery.toLowerCase())).map((item) => (
            <article className={`history-item ${props.currentId === item.id ? "selected" : ""}`} key={item.id}><ContextMenu label={`对话操作：${item.title}`} actions={[{ label: item.pinned ? "取消置顶" : "置顶", run: () => props.onPin(item) }, { label: "重命名", run: () => props.onStartRename(item) }, { label: "删除", run: () => props.onDeleteConversation(item.id) }]}>
              {props.editingId === item.id ? (
                <form
                  onSubmit={(event) => {
                    event.preventDefault();
                    props.onRename(item.id);
                  }}
                >
                  <input
                    value={props.editingTitle}
                    autoFocus
                    onChange={(event) => props.onEditTitle(event.target.value)}
                    onBlur={() => props.onRename(item.id)}
                  />
                </form>
              ) : (
                <button className="history-open" title={item.title} type="button" onClick={() => props.onLoadConversation(item.id)}>
                  <strong>{item.pinned ? "📌 " : ""}{item.title}</strong>
                  <span>{item.preview}</span>
                  {item.unfinished_tasks?.map(task => <small key={task.task_id}>{task.research_enabled === false ? ({ pending: "等待回答", running: "正在回复", interrupted: "回答已中断", blocked: "回答未完成", failed: "回答失败", completed: "回答完成" })[task.status] : researchStatusLabels[task.status]}：{task.public_message}</small>)}
                </button>
              )}
              </ContextMenu><div className="history-actions">
                <button type="button" title={item.pinned ? "取消置顶" : "置顶"} aria-label={item.pinned ? "取消置顶" : "置顶"} onClick={() => props.onPin(item)}>{item.pinned ? "★" : "☆"}</button>
                <button type="button" onClick={() => props.onStartRename(item)} aria-label="重命名">
                  <Pencil size={14} />
                </button>
                <button type="button" onClick={() => props.onDeleteConversation(item.id)} aria-label="删除">
                  <Trash2 size={14} />
                </button>
              </div>
            </article>
          ))}
        </div>
      </section>
      <div className="sidebar-bottom"><span>AIKA / RESEARCH</span><button type="button" title="折叠侧栏" onClick={() => props.onMode(props.mode === "expanded" ? "collapsed" : "expanded")}>↔</button></div>
    </aside>
  );
}


export { Sidebar };
