import { useEffect, useRef, useState } from "react";
import { Bot, ChevronDown, FilePenLine, FlaskConical, LoaderCircle, MessageSquare, PanelRightOpen, Send, Square, UserRound } from "lucide-react";
import { examples, timeLabel, type Agent, type Community, type Runtime, type SessionDetail, type Task } from "@/lib/api";
import { useRuntime } from "@/hooks/use-runtime";
import { Status } from "./dashboard";
import { Markdown } from "./markdown";
import { ResearchResults, resultTabs, type ResultTab } from "./research-results";
import { RunInspector } from "./run-inspector";

interface Props {
  session?: SessionDetail; agents: Agent[]; active?: Task; running?: string; live?: Runtime;
  busy: boolean; error: string; streamIssue: string; loading: boolean; retry: () => void;
  draft: string; changeDraft: (text: string) => void; onSubmit: (note: boolean, research: ResearchMode) => void; onCancel: () => void;
  onProjectTask: (taskId: string) => void;
  onSelect: (task: Task) => void; plan?: Community; setPlan: (id: string) => void; onMember: (id: string) => void;
}
type ResearchMode = "standard" | "literature_review" | "strain_research";
export function Design(props: Props) {
  const [showInspector, setShowInspector] = useState(true);
  const [tab, setTab] = useState<ResultTab>("plans");
  const [note, setNote] = useState(false);
  const [research, setResearch] = useState<ResearchMode>("standard");
  const results = useRef<HTMLDivElement>(null);
  const history = useRuntime(props.active && props.active.task_id !== props.running ? props.active.task_id : undefined, false);
  const runtime = props.active?.task_id === props.live?.task.task_id ? props.live : history.runtime;
  const scroll = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const messages = props.session?.messages ?? [];
  const tasks = props.session?.tasks ?? [];
  const latest = tasks.at(-1);
  const lastText = messages.at(-1)?.content;
  useEffect(() => { follow.current = true; }, [props.session?.session_id]);
  useEffect(() => {
    if (follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [messages.length, lastText]);
  const selectedId = props.active?.task_id;
  function openResult(kind: string) {
    if (kind === "research_file") setTab("files");
    if (kind in resultTabs) setTab(kind as ResultTab);
    results.current?.scrollIntoView({ block: "nearest" });
  }
  return <div className={"view design-view workbench" + (showInspector ? "" : " inspector-hidden")}>
    <div className="design-grid"><section className="panel chat">
      <div className="panel-head"><div><MessageSquare size={19}/><h1>{props.session?.title || "科研对话工作台"}</h1></div>
        {!showInspector && <button className="text-button" onClick={() => setShowInspector(true)}><PanelRightOpen size={16}/>任务检查器</button>}</div>
      <div className="chat-body" ref={scroll} onScroll={() => { const box = scroll.current;
        if (box) follow.current = box.scrollHeight - box.scrollTop - box.clientHeight < 80; }}>
        {!messages.length ? <div className="chat-welcome"><div className="welcome-icon"><FlaskConical size={28}/></div>
          <h2>{props.loading ? "正在读取会话…" : "今天想研究什么群落？"}</h2>
          {!props.loading && <><p>可以描述模拟设计、修改已有方案，也可以直接提问。</p>
            <div className="examples">{examples.map(example => <button key={example} onClick={() => { setNote(false); setResearch("standard"); props.changeDraft(example); }}>{example}</button>)}</div></>}
        </div> : messages.map(message => {
          const task = tasks.find(t => t.task_id === message.task_id);
          if (message.role === "user") return <article className="turn bubble-user" key={message.message_id} data-role="user">
            <div><span>{message.message_type === "note" ? "研究笔记" : "你"} · {timeLabel(message.created_at)}</span>
              <div>{message.content}</div></div><div className="avatar user"><UserRound size={16}/></div></article>;
          return <article className="turn bubble-agent" key={message.message_id} data-role="assistant">
            <div className="avatar agent"><Bot size={18}/></div><div className="assistant-content">
            <div className="response-title"><strong>菌合万象</strong>{task && <Status value={task.task_status}/>}</div>
            {message.content && <Markdown>{message.content}</Markdown>}
            {task?.task_status === "running" && !message.content && <p className="agent-progress"><LoaderCircle className="spin" size={15}/>
              {props.live?.runs.filter(r => r.status === "running").map(r => r.detail).join(" · ") || "工作流正在执行…"}</p>}
            {task?.model_fallbacks?.map(item => <small className="error-text" key={item.timestamp}>{item.detail}</small>)}
            {task?.intermediate_results.execution_plan && <details className="tool-log"><summary>任务规划</summary>
              <p>{["master", ...task.intermediate_results.execution_plan.agents].map(name => props.agents.find(a => a.agent === name)?.label ?? name).join(" · ")}</p></details>}
            {task && <button className="text-button" onClick={() => { props.onSelect(task); setShowInspector(true); setTab("plans"); }}>
              {task.task_id === selectedId ? "查看执行记录" : "从此消息继续研究"}<ChevronDown size={13}/></button>}
            {task && task.task_id === selectedId && task.task_status !== "clarification" && <div ref={results}><ResearchResults task={task} plan={props.plan} projectId={props.session?.project_id}
              setPlan={props.setPlan} tab={tab} changeTab={setTab} onMember={props.onMember}/></div>}
          </div></article>;
        })}
      </div>
      <div className="chat-bottom">
        {(props.streamIssue || history.issue) && <p className="error-text" role="status">{props.streamIssue || history.issue}</p>}
        {props.error && <p className="error-text" role="alert">{props.error} <button className="text-button" onClick={props.retry}>重新读取</button></p>}
        {props.active && latest?.task_id !== selectedId && <p className="source-hint">正在追问 {timeLabel(props.active.created_at)} 的任务
          {latest && <button className="text-button" onClick={() => props.onSelect(latest)}>回到最新任务</button>}</p>}
        {props.active?.intermediate_results.plans?.length && !props.running ? <div className="quick-actions">{["为什么选这几个成员？", "移除一个成员会怎样？", "推荐另一个组合"].map(s =>
          <button key={s} onClick={() => { setNote(false); setResearch("standard"); props.changeDraft(s); }}>{s}</button>)}</div> : null}
        <form onSubmit={e => { e.preventDefault(); props.onSubmit(note, research); }}>
          <label className="sr-only" htmlFor="requirement">{note ? "研究笔记" : "设计需求"}</label>
          <textarea id="requirement" value={props.draft} maxLength={2400} onChange={e => props.changeDraft(e.target.value)}
            placeholder={note ? "记录研究笔记…" : research === "strain_research" ? "输入研究领域、菌株名称或保藏编号…" : research === "literature_review" ? "描述希望核对的合成群落公开方法…" : props.active?.task_status === "clarification" ? "补充条件、调整人数或继续提问…" : "输入问题、设计需求，或追问已有方案…"}
            onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); props.onSubmit(note, research); } }}/>
          <div className="composer-footer"><div className="composer-modes">
            <button type="button" className="text-button" aria-pressed={note} onClick={() => { setNote(!note); setResearch("standard"); }}>
              <FilePenLine size={15}/>{note ? "笔记模式" : "记笔记"}</button>
            <button type="button" className="text-button" aria-pressed={research === "literature_review"} onClick={() => {
              setResearch(research === "literature_review" ? "standard" : "literature_review"); setNote(false);
              if (!props.draft.trim()) props.changeDraft("请对合成微生物群落的公开研究方法进行文献调研，整理研究对象、方法、来源和适用范围，生成证据表和报告。");
            }}>文献调研</button>
            <button type="button" className="text-button" aria-pressed={research === "strain_research"} onClick={() => {
              setResearch(research === "strain_research" ? "standard" : "strain_research"); setNote(false);
            }}>菌株调查</button>
          </div>
            {props.running ? <button type="button" className="button secondary" onClick={props.onCancel}><Square size={14}/>中断任务</button>
              : <button className="button primary" disabled={props.busy || props.loading || !props.draft.trim()}><Send size={15}/>{note ? "保存笔记" : "发送"}</button>}</div>
        </form>
      </div></section>
      {showInspector && <RunInspector task={props.active} runtime={runtime} agents={props.agents} close={() => setShowInspector(false)}
        openArtifact={openResult} openWorkspace={props.active ? () => props.onProjectTask(props.active!.task_id) : undefined}/>}
    </div>
  </div>;
}
