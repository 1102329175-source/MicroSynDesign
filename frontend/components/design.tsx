import { useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Bot, Check, Circle, CircleAlert, FlaskConical, LoaderCircle, Network, PanelRight, Send, Square, UserRound } from "lucide-react";
import { type Agent, type Community, type SessionDetail, type Task, examples, statuses, timeLabel } from "@/lib/api";
import { Status } from "./dashboard";
import { Composition, Simulation } from "./visuals";

export function Markdown({ children }: { children: string }) {
  return <div className="markdown"><ReactMarkdown remarkPlugins={[remarkGfm]}
    components={{ a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>
    {children}
  </ReactMarkdown></div>;
}

function ToolLog({ task, agents }: { task: Task; agents: Agent[] }) {
  const tools = task.tool_events ?? [];
  const steps = task.agent_steps.filter((step) => step.status === "completed");
  if (!tools.length && !steps.length) return null;
  const latest = [...new Map(tools.map((tool) => [tool.agent_name + "/" + tool.tool, tool])).values()];
  return <details className="tool-log" open={task.task_status === "running" ? true : undefined}>
    <summary>工具调用记录 · {latest.length || steps.length} 项</summary>
    <ul>{latest.length ? latest.map((tool) =>
      <li key={tool.agent_name + "/" + tool.tool}><code>{tool.tool}</code>
        <span>{agents.find((agent) => agent.agent === tool.agent_name)?.label ?? tool.agent_name} · {statuses[tool.status]}</span>
        <span>{tool.detail}</span></li>
    ) : steps.map((step) => <li key={step.agent}><code>{step.tool}</code><span>{step.detail}</span></li>)}</ul>
  </details>;
}

interface Props {
  session?: SessionDetail; agents: Agent[]; active?: Task; running?: string; busy: boolean; error: string; disconnected: boolean;
  draft: string; changeDraft: (text: string) => void; onSubmit: () => void; onCancel: () => void;
  onSelect: (task: Task) => void; plan?: Community; setPlan: (id: string) => void;
  openNetwork: () => void; openReport: () => void;
}

export function Design(props: Props) {
  const scroll = useRef<HTMLDivElement>(null);
  const turns = props.session?.tasks ?? [];
  const latest = turns.at(-1);
  useEffect(() => {
    if (scroll.current && (!props.active || props.active.task_id === latest?.task_id))
      scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [latest, props.active]);

  const plans = props.active?.intermediate_results.plans || [];
  return <div className="view design-view">
    <div className="page-heading"><div><h1>AI 对话工作台</h1><p>从自然语言需求到可追溯的模拟群落方案。</p></div><Simulation /></div>
    <div className="design-grid">
      <section className="panel chat">
        <div className="panel-head"><div><div className="tile-icon teal"><Bot size={20} /></div><div><h2>{props.session?.title || "新建研究会话"}</h2><p>群落设计助手</p></div></div>
          {props.running && <Status value="running" />}</div>
        <div className="chat-body" ref={scroll} aria-live="polite">
          {!turns.length ? <div className="chat-welcome">
            <div className="welcome-icon"><FlaskConical size={29} /></div><h2>想探索什么样的模拟群落？</h2>
            <p>告诉我你的设计场景、成员数与偏好，或试试以下示例。</p>
            <div className="examples">{examples.map((example) => <button key={example} onClick={() => props.changeDraft(example)}>{example}</button>)}</div>
          </div> : turns.map((task) => <article className="turn" key={task.task_id}>
            <div className="bubble-user">
              <div><span>{timeLabel(task.created_at)}</span><div>{task.user_requirement}</div></div><div className="avatar user"><UserRound size={17} /></div>
            </div>
            <div className="bubble-agent">
              <div className="avatar agent"><Bot size={19} /></div>
              <div><div className="response-title"><strong>群落设计助手</strong><Status value={task.task_status} /></div>
                {(task.reply || task.clarification_prompt) && <Markdown>{task.reply || task.clarification_prompt || ""}</Markdown>}
                {task.task_status === "running" && !task.reply && !task.clarification_prompt && <p className="agent-progress"><LoaderCircle className="spin" size={16} />
                  {task.agent_steps.at(-1)?.detail || "正在启动工作流…"}</p>}
                {task.error && <p className="error-text">{task.error}</p>}
                {task.model_fallbacks?.map((item) => <p className="muted" key={item.agent_name + item.timestamp}>
                  {props.agents.find((agent) => agent.agent === item.agent_name)?.label ?? item.agent_name} · {item.detail}
                </p>)}
                {!task.model_fallbacks?.length && task.intermediate_results.intent?.selected_by === "fallback" &&
                  <p className="muted">本轮已使用本地规则回退。</p>}
                <ToolLog task={task} agents={props.agents} />
                <button className="text-button" onClick={() => props.onSelect(task)}>在侧栏查看此任务</button>
              </div>
            </div>
          </article>)}
        </div>
        <div className="chat-bottom">
          {props.disconnected && <div className="error-text" role="status">实时连接中断，正在恢复任务状态。</div>}
          {props.error && <div className="error-text" role="alert">{props.error}</div>}
          {props.active?.task_status === "completed" && plans.length > 0 && <div className="quick-actions">
            {["为什么选这几个成员？", "移除一个成员会怎样？", "推荐另一个组合"].map((text) =>
              <button key={text} onClick={() => props.changeDraft(text)}>{text}</button>)}
            {props.active.task_id !== latest?.task_id &&
              <span className="muted">基于 {timeLabel(props.active.created_at)} 的历史任务追问</span>}
          </div>}
          <form onSubmit={(event) => { event.preventDefault(); props.onSubmit(); }}>
            <label className="sr-only" htmlFor="requirement">设计需求</label>
            <textarea id="requirement" placeholder={props.active?.task_status === "clarification" ?
              "补充上面的澄清问题…" : "输入设计需求或追问…"} maxLength={2400} value={props.draft}
              onChange={(event) => props.changeDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault(); props.onSubmit();
                }
              }} />
            <div className="composer-footer"><span>Enter 发送 · Shift + Enter 换行</span>
              {props.running ? <button type="button" className="button secondary" onClick={props.onCancel}><Square size={15} />中断任务</button> :
                <button className="button primary" disabled={props.busy || !props.draft.trim()}><Send size={16} />发送</button>}
            </div>
          </form>
        </div>
      </section>
      <aside className="panel inspector">
        <div className="panel-head"><div><PanelRight size={19} /><h2>任务检查器</h2></div></div>
        <div className="inspector-body">
          <h3>Agent 执行</h3>
          <ol className="agent-list">{props.agents.map((agent) => {
            const state = props.active?.agent_steps.filter((s) => s.agent === agent.agent).at(-1);
            const stopped = state?.status === "running" && props.active?.task_status !== "running";
            const planned = props.active?.intermediate_results.execution_plan?.agents;
            const skipped = !state && agent.agent !== "master" && planned && !planned.includes(agent.agent);
            return <li key={agent.agent} className={stopped ? "" : state?.status || ""}>
              <i>{state?.status === "completed" ? <Check size={14} /> :
                state?.status === "failed" ? <CircleAlert size={14} /> :
                state?.status === "running" && !stopped ? <LoaderCircle className="spin" size={15} /> : <Circle size={12} />}</i>
              <div><strong>{agent.label}</strong><span>{stopped ? "任务已停止" :
                state?.detail ?? (skipped ? "本任务未调度" : agent.description)}</span></div>
            </li>;
          })}</ol>
          {!!plans.length && props.plan && <section className="inspector-results">
            <h3>设计结果 <Simulation /></h3>
            {props.active?.intermediate_results.scoring_version &&
              <p className="muted">评分版本 {props.active.intermediate_results.scoring_version}</p>}
            <label>模拟方案<select value={props.plan.community_id} onChange={(e) => props.setPlan(e.target.value)}>
              {plans.map((plan) => <option key={plan.community_id} value={plan.community_id}>{plan.name} · {plan.predicted_function.overall.toFixed(2)}</option>)}
            </select></label>
            <Composition members={props.plan.members} />
            <div className="result-links"><button className="button secondary" onClick={props.openNetwork}><Network size={16} />互作网络</button>
              <button className="text-button" onClick={props.openReport}>打开报告</button></div>
          </section>}
        </div>
      </aside>
    </div>
  </div>;
}
