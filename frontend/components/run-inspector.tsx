import { useEffect, useState } from "react";
import { BookOpen, ClipboardList, Clock3, FileText, PanelRightClose } from "lucide-react";
import { type Agent, type RunStatus, type Runtime, type Task, timeLabel } from "@/lib/api";
import { Status } from "./dashboard";

export const runLabels: Record<RunStatus, string> = {
  pending: "等待", running: "运行中", completed: "已完成", failed: "失败", cancelled: "已中断", skipped: "已跳过",
};
const snapshotKeys: Record<string, string> = {
  requirement_length: "需求字数", scenario: "场景", member_count: "成员数", strains_count: "候选数",
  interactions_count: "候选互作数", plans_count: "方案数", evaluations: "搜索次数", strain_ids: "候选编号",
  checks: "审核结果", evidence_ids: "文献编号", execution_plan: "执行计划", baseline: "基线评分",
  source_task_id: "来源任务", count: "条目数", fields: "结果字段", characters: "字数", plan_count: "方案数",
  keywords: "检索词", retrieval: "检索来源", removed: "移除成员",
  skills: "使用的 Skills", evidence_count: "证据条数", review_revision: "审核修订次数",
};
function Summary({ data }: { data: Record<string, unknown> }) {
  return <dl className="trace-fields">{Object.entries(data).map(([name, value]) => <div key={name}>
    <dt>{snapshotKeys[name] ?? name}</dt><dd>{Array.isArray(value) ? value.map(item => item && typeof item === "object"
      ? "name" in item && "version" in item ? String(item.name) + " · " + String(item.version) : JSON.stringify(item) : item).join("、") :
      typeof value === "object" ? JSON.stringify(value) : String(value)}</dd></div>)}</dl>;
}
function stamp(value: string) { return new Date(value).toLocaleTimeString("zh-CN", { hour12: false }); }
function elapsed(ms: number) { return ms < 1000 ? Math.max(0, ms) + " ms" : (ms / 1000).toFixed(1) + " 秒"; }

export function RunInspector({ task, runtime, agents, close, openArtifact, openWorkspace }: {
  task?: Task; runtime?: Runtime; agents: Agent[]; close: () => void; openArtifact: (kind: string) => void;
  openWorkspace?: () => void;
}) {
  const [time, setTime] = useState(Date.now);
  useEffect(() => {
    if (task?.task_status !== "running") return;
    setTime(Date.now());
    const timer = setInterval(() => setTime(Date.now()), 500);
    return () => clearInterval(timer);
  }, [task?.task_id, task?.task_status]);
  const runs = runtime?.runs ?? [];
  const labels = new Map(agents.map((a) => [a.agent, a]));
  const active = runs.filter((run) => run.status === "running");
  const papers = task?.intermediate_results.literature?.papers ?? [];
  const artifacts = (runtime?.artifacts ?? []).filter(a => !(task?.task_status === "clarification" && a.kind === "execution_plan"));
  const duration = task?.finished_at ? Date.parse(task.finished_at) - Date.parse(task.created_at)
    : task?.task_status === "running" ? time - Date.parse(task.created_at) : null;
  return <aside className="panel inspector" aria-label="任务检查器">
    <div className="panel-head"><div><ClipboardList size={18}/><h2>任务检查器</h2></div>
      <button className="icon-button" aria-label="折叠检查器" onClick={close}><PanelRightClose size={17}/></button></div>
    <div className="inspector-body">
      {!task ? <p className="muted">发送研究需求后，这里会显示实际执行的步骤。</p> : <>
        <div className="task-meta"><Status value={task.task_status}/><span><Clock3 size={13}/> {duration === null ? "耗时未记录" : elapsed(duration)}</span></div>
        <p className="trace-caption">{timeLabel(task.created_at)} · {task.task_id.slice(0, 8)}</p>
        {openWorkspace && <button className="text-button" onClick={openWorkspace}>打开任务工作区</button>}
        {task.intermediate_results.research && <p className="trace-caption">检索 · {task.intermediate_results.research.retrieval.retrieval}
          {task.intermediate_results.research.retrieval.retrieval_issue && " · " + task.intermediate_results.research.retrieval.retrieval_issue}</p>}
        <h3>执行阶段</h3>
        {active.length > 0 && <p className="current-stage">{active.map(r => labels.get(r.agent_name)?.label ?? r.agent_name).join("、")}</p>}
        {!runs.length && <p className="muted">{task.task_status === "running" ? "等候执行记录…" : "该任务没有已保存的运行记录。"}</p>}
        <div className="run-list">{runs.map(run => <details className={"run-item " + run.status} key={run.run_id} data-agent={run.agent_name} data-status={run.status}>
          <summary><i/><strong>{labels.get(run.agent_name)?.label ?? run.agent_name}</strong><small>{runLabels[run.status]}</small></summary>
          <div className="run-details"><p>{labels.get(run.agent_name)?.description}</p><p>{run.detail}</p>
            {run.started_at && <small>{stamp(run.started_at)} → {run.finished_at ? stamp(run.finished_at) : "进行中"}
              {run.duration_ms !== null && " · " + elapsed(run.duration_ms)}</small>}
            {Object.keys(run.input_snapshot).length > 0 && <><h4>输入摘要</h4><Summary data={run.input_snapshot}/></>}
            {Object.keys(run.output_snapshot).length > 0 && <><h4>输出摘要</h4><Summary data={run.output_snapshot}/></>}
            {run.tool_calls.map(call => <details className="call-detail" key={call.call_id}><summary>{call.tool_name} · {runLabels[call.status]}</summary>
              <small>{call.started_at && stamp(call.started_at)} {call.duration_ms !== null && " · " + elapsed(call.duration_ms)}</small>
              <Summary data={call.arguments}/><Summary data={call.result_summary}/>{call.error && <p>{call.error}</p>}</details>)}
          </div></details>)}</div>
        {!!artifacts.length && <section className="inspector-section"><h3>科研产物</h3>{artifacts.map(a =>
          <button key={a.artifact_id} onClick={() => openArtifact(a.kind)}><FileText size={15}/>{a.name}</button>)}</section>}
        {!!papers.length && <section className="inspector-section"><h3>文献证据</h3>{papers.map(p =>
          <a key={p.url} href={p.url} target="_blank" rel="noreferrer"><BookOpen size={14}/>{p.title}</a>)}</section>}
      </>}
    </div>
  </aside>;
}
