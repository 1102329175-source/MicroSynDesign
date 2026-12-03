import { useState } from "react";
import { Download } from "lucide-react";
import { type Community, type Task } from "@/lib/api";
import { Composition, Network, Simulation } from "./visuals";
import { Markdown } from "./markdown";
import { ResearchFiles } from "./research-files";

export const resultTabs = { plans: "方案比较", interactions: "互作网络", strains: "候选菌株", literature: "文献证据",
  baseline: "评分基线", execution_plan: "执行计划", audit: "证据审核", report: "设计报告", files: "科研文件" };
export type ResultTab = keyof typeof resultTabs;

export function ResearchResults({ task, plan, setPlan, tab, changeTab, onMember, projectId }: {
  task: Task; plan?: Community; setPlan: (id: string) => void; tab: ResultTab;
  changeTab: (value: ResultTab) => void; onMember: (id: string) => void; projectId?: string;
}) {
  const [showReport, setShowReport] = useState(false);
  const result = task.intermediate_results;
  const plans = result.plans ?? [];
  const enabled = Object.keys(resultTabs).filter(key =>
    key === "report" ? task.final_report : key === "literature" ? result.literature?.papers.length :
    key === "files" ? projectId : key === "strains" ? result.strains?.length : key === "execution_plan" ? result.execution_plan && result.execution_plan.route !== "chat" :
    key === "baseline" ? result.baseline : key === "audit" ? result.audit : plans.length) as ResultTab[];
  const selected = enabled.includes(tab) ? tab : result.research && projectId ? "files" : enabled[0];
  if (!selected) return null;
  return <section className="research-results" aria-label="研究结果"><div className="results-head">
    <h3>研究结果</h3>{plans.length > 0 && <Simulation/>}</div>
    <div className="result-tabs">{enabled.map(key => <button aria-pressed={selected === key} key={key}
      onClick={() => changeTab(key)}>{key === "report" && result.research ? "研究报告" : resultTabs[key]}</button>)}</div>
    {selected === "files" && projectId && <ResearchFiles key={task.task_id}
      projectId={projectId} taskId={task.task_id} status={task.task_status}/>}
    {selected === "plans" && <><span className="trace-caption">评分版本 {result.scoring_version || "未记录"} · 搜索 {result.evaluations ?? 0} 次</span>
      <div className="markdown"><table><thead><tr><th>方案</th><th>功能</th><th>稳定性</th><th>综合</th></tr></thead>
        <tbody>{plans.map(p => <tr key={p.community_id}><td><button className="text-button" aria-pressed={p.community_id === plan?.community_id}
          onClick={() => setPlan(p.community_id)}>{p.name}</button></td><td>{p.predicted_function.function.toFixed(2)}</td>
          <td>{p.predicted_function.stability.toFixed(2)}</td><td>{p.predicted_function.overall.toFixed(2)}</td></tr>)}</tbody></table></div>
      {plan && <Composition members={plan.members}/>}</>}
    {selected === "execution_plan" && result.execution_plan && <p>{result.execution_plan.route} · {result.execution_plan.agents.join(" → ") || "等待补充信息"}</p>}
    {selected === "baseline" && result.baseline && <div className="scores">
      <span><strong>{result.baseline.function.toFixed(2)}</strong>等权功能分</span>
      <span><strong>{result.baseline.stability.toFixed(2)}</strong>等权稳定性指标</span>
      <span><strong>{result.baseline.overall.toFixed(2)}</strong>等权综合分</span></div>}
    {selected === "audit" && result.audit && <ul>{result.audit.checks.map(check => <li key={check}>{check}</li>)}</ul>}
    {selected === "interactions" && plan && <Network key={plan.community_id} plan={plan} onMember={onMember}/>}
    {selected === "strains" && <div className="resource-rows">{result.strains?.map(s => <button key={s.strain_id} onClick={() => onMember(s.strain_id)}>
      <strong>{s.name} · {s.strain_id}</strong><small>{s.role} · Simulation</small></button>)}</div>}
    {selected === "literature" && result.literature && <div className="resource-rows">
      <small>{({ online: "Europe PMC 在线检索", local: "本地方法书目", fallback: "在线检索回退至本地方法书目" })[result.literature.retrieval]}
        {result.literature.retrieval_issue && " · " + result.literature.retrieval_issue}</small>
      {result.literature.papers.map(p => <a key={p.url} href={p.url} target="_blank" rel="noreferrer">
      <strong>{p.title}</strong><small>{p.year} · {p.source} · {p.doi || p.url}</small></a>)}</div>}
    {selected === "report" && task.final_report && <><div className="report-actions"><button className="text-button" aria-expanded={showReport}
      onClick={() => setShowReport(!showReport)}>{showReport ? "收起全文" : "展开全文"}</button>
      <a href={"/api/tasks/" + task.task_id + "/report"} download><Download size={14}/>下载 Markdown</a></div>
      <Markdown>{showReport ? task.final_report : task.final_report.split("## 候选实体")[0]}</Markdown></>}
  </section>;
}
