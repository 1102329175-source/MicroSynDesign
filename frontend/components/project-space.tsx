import { useEffect, useState } from "react";
import { ArrowLeft, Download, Files, FolderOpen, Upload } from "lucide-react";
import { api, timeLabel, type Agent, type Project, type Runtime, type Session, type Status as TaskStatus } from "@/lib/api";
import { Status } from "./dashboard";
import { Markdown } from "./markdown";
import { FilePreview, ResearchFiles, type RunFile } from "./research-files";
import { RunInspector } from "./run-inspector";

interface ProjectTask {
  task_id: string; session_id: string; user_requirement: string; task_status: TaskStatus;
  created_at: string; finished_at: string | null; route?: string;
}

interface Deliverable {
  artifact_id: string; task_id: string; name: string; logical_path: string | null; category: string;
  file_id: string | null; media_type: string | null; size: number | null; version: number | null;
  source: string | null; sha256: string | null; run_id: string | null; agent_name: string | null;
  created_at: string; verification: string;
}

interface PrivateDataset {
  dataset_id: string; name: string; version: number; size: number; sha256: string;
  quality: { rows: number; unique_rows: number; missing_cells: number; duplicate_rows: number;
    columns: string[]; sample: (string | number | boolean | null)[][] };
}
interface ProjectData {
  project: Project; tasks: ProjectTask[]; sessions: Session[]; datasets: PrivateDataset[]; deliverables: Deliverable[];
}
interface RunData { runtime: Runtime; deliverables: Deliverable[] }
interface Acquisition { acquisition_id: string; provider: string; url: string; status: string; http_status?: number;
  issue?: string; fetched_at: string; candidates: unknown[] }

const formatLabels: Record<string, string> = { report: "报告", figure: "图表", table: "数据表", dataset: "数据集", file: "文件" };

export function ProjectSpace({ projectId, taskId, agents, showTask, openSession }: {
  projectId: string; taskId: string; agents: Agent[]; showTask: (id: string) => void; openSession: (id: string) => void;
}) {
  const [project, setProject] = useState<ProjectData>();
  const [run, setRun] = useState<RunData>();
  const [tab, setTab] = useState("activity");
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [acquisitions, setAcquisitions] = useState<Acquisition[]>([]);
  const [inspector, setInspector] = useState(true);
  const projectRoute = "/projects/" + projectId;
  const activeRun = run?.runtime.task.task_id === taskId ? run : undefined;

  useEffect(() => {
    const abort = new AbortController();
    setError("");
    api<ProjectData>(projectRoute + "/space", { signal: abort.signal }).then(setProject)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [projectRoute, reload, taskId]);
  useEffect(() => {
    if (!taskId) return;
    const abort = new AbortController();
    async function read() {
      try { setRun(await api<RunData>(projectRoute + "/runs/" + taskId, { signal: abort.signal })); }
      catch (e) { if (!abort.signal.aborted) setError((e as Error).message); }
    }
    void read();
    const timer = window.setInterval(() => { if (activeRun?.runtime.task.task_status === "running") void read(); }, 1800);
    return () => { abort.abort(); clearInterval(timer); };
  }, [projectRoute, taskId, reload, activeRun?.runtime.task.task_status]);
  useEffect(() => {
    if (tab !== "sources") return;
    const abort = new AbortController();
    api<Acquisition[]>(projectRoute + "/acquisitions", { signal: abort.signal }).then(setAcquisitions)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [projectRoute, tab, reload]);

  function open(id: string) { setTab("activity"); setInspector(true); showTask(id); }
  async function upload(file: File) {
    setError("");
    try {
      await api(projectRoute + "/datasets?name=" + encodeURIComponent(file.name), {
        method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" },
      });
      setReload(n => n + 1);
    } catch (e) { setError((e as Error).message); }
  }

  const displayedProject = project?.project.project_id === projectId ? project : undefined;
  return <section className="view project-space">
    <div className="page-heading"><div>
      {taskId && <button className="text-button" onClick={() => open("")}><ArrowLeft size={15}/> 返回项目</button>}
      <h1>{taskId ? "任务详情" : displayedProject?.project.name || "项目空间"}</h1>
      {!taskId && displayedProject && <p>{displayedProject.project.description || "本地研究项目"} · {timeLabel(displayedProject.project.created_at)}</p>}
    </div><button className="button secondary" onClick={() => setReload(n => n + 1)}>刷新</button></div>
    {error && <p role="alert" className="error-text">{error}</p>}
    {!taskId && displayedProject && <>
      <div className="workspace-tabs">
        {[["activity", "任务与会话"], ["files", "交付产物"], ["datasets", "项目数据集"], ["sources", "联网候选"]].map(([id, title]) =>
          <button className="text-button" key={id} onClick={() => setTab(id)} aria-pressed={tab === id}>{title}</button>)}
      </div>
      {tab === "activity" && <div className="project-columns">
        <section className="panel workspace-card"><h2>研究任务</h2><div className="resource-rows">
          {displayedProject.tasks.map(task => <button key={task.task_id} onClick={() => open(task.task_id)}>
            <strong>{task.user_requirement}</strong><small>{timeLabel(task.created_at)} · <Status value={task.task_status}/></small>
          </button>)}
          {!displayedProject.tasks.length && <p className="muted">暂无任务。</p>}
        </div></section>
        <section className="panel workspace-card"><h2>研究会话</h2><div className="resource-rows">
          {displayedProject.sessions.map(session => <button key={session.session_id} onClick={() => openSession(session.session_id)}>{session.title}</button>)}
          {!displayedProject.sessions.length && <p className="muted">暂无会话。</p>}
        </div></section>
      </div>}
      {tab === "files" && <Deliverables key={projectId} projectId={projectId} files={displayedProject.deliverables} showTask={open}/>}
      {tab === "datasets" && <section className="panel workspace-card">
        <div className="workspace-title"><h2>项目私有数据集</h2>
          <label className="file-upload"><Upload size={16}/>导入数据集<input aria-label="导入项目数据集" type="file" accept=".csv,.tsv,.json"
            onChange={e => { const file = e.target.files?.[0]; if (file) void upload(file); e.target.value = ""; }}/></label>
        </div>
        {displayedProject.datasets.map(dataset => <details className="workspace-row" key={dataset.dataset_id}>
          <summary>{dataset.name} · v{dataset.version} · {dataset.quality.rows} 行</summary>
          <p>项目私有 · {dataset.quality.unique_rows} 行去重后记录 · {dataset.quality.missing_cells} 个缺失值</p>
          <code>{dataset.sha256}</code>
          <p><a href={"/api" + projectRoute + "/datasets/" + dataset.dataset_id + "/download"} download>下载原始数据</a></p>
          <div className="markdown"><table><thead><tr>{dataset.quality.columns.map(col => <th key={col}>{col}</th>)}</tr></thead>
            <tbody>{dataset.quality.sample.map((row, i) => <tr key={i}>{row.map((value, j) =>
              <td key={j}>{value == null ? "—" : String(value)}</td>)}</tr>)}</tbody></table></div>
        </details>)}
        {!displayedProject.datasets.length && <p className="muted">暂无项目数据集。</p>}
      </section>}
      {tab === "sources" && <section className="panel workspace-card"><h2>联网候选记录</h2>
        {acquisitions.map(item => <article className="workspace-row" key={item.acquisition_id}>
          <a href={item.url} target="_blank" rel="noreferrer">{item.provider}</a>
          <p>{timeLabel(item.fetched_at)} · {item.status === "failed" ? "请求失败" : "候选待核验"} · {item.http_status ?? item.issue} · {item.candidates.length} 条</p>
        </article>)}
        {!acquisitions.length && <p className="muted">此项目暂无在线获取记录。</p>}
      </section>}
    </>}
    {taskId && activeRun && <div className="project-run-layout">
      <div className="project-run-body">
        <section className="panel workspace-card"><div className="workspace-title"><h2>研究需求</h2>
          <Status value={activeRun.runtime.task.task_status}/></div>
          <p>{activeRun.runtime.task.user_requirement}</p>
          <p className="trace-caption">{timeLabel(activeRun.runtime.task.created_at)} · {activeRun.runtime.task.intermediate_results.execution_plan?.agents.join(" → ")}</p>
          {!inspector && <button className="text-button" onClick={() => setInspector(true)}>任务检查器</button>}
        </section>
        <Deliverables key={taskId} projectId={projectId} files={activeRun.deliverables} showTask={open}
          taskId={taskId} report={activeRun.runtime.task.final_report}/>
        <section className="panel workspace-card"><h2><FolderOpen size={18}/>任务工作区</h2>
          <ResearchFiles key={taskId} projectId={projectId} taskId={taskId} status={activeRun.runtime.task.task_status} organized/>
        </section>
      </div>
      {inspector && <RunInspector task={activeRun.runtime.task} runtime={activeRun.runtime} agents={agents}
        close={() => setInspector(false)} openArtifact={() => document.querySelector(".deliverables")?.scrollIntoView()}/>}
    </div>}
  </section>;
}

function Deliverables({ projectId, files, showTask, taskId, report }: {
  projectId: string; files: Deliverable[]; showTask: (id: string) => void; taskId?: string; report?: string | null;
}) {
  const [category, setCategory] = useState("");
  const [selected, setSelected] = useState<string>();
  const item = files.find(file => file.artifact_id === selected);
  const route = (id: string) => "/projects/" + projectId + "/runs/" + id;
  return <section className="panel workspace-card deliverables" aria-label="交付产物">
    <div className="workspace-title"><h2><Files size={18}/>交付产物</h2>
      <label>产物类型 <select value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">全部</option>{Object.entries(formatLabels).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select></label></div>
    <div className="resource-rows">
      {files.filter(file => !category || file.category === category).map(file => {
        const href = file.file_id ? "/api" + route(file.task_id) + "/files/" + file.file_id : "/api/tasks/" + file.task_id + "/report";
        return <article className="workspace-row" key={file.artifact_id}>
          <div className="workspace-title"><strong>{file.logical_path?.split("/").at(-1) || file.name}</strong>
            <span className="trace-caption">{formatLabels[file.category]} · 发布</span></div>
          <small>{timeLabel(file.created_at)} · {file.agent_name || "历史报告"} · {file.version ? "v" + file.version + " · " : ""}
            {file.size ?? "—"} B{file.source && " · " + file.source}</small>
          <div className="report-actions"><button className="text-button" onClick={() => {
            if (file.file_id || taskId) setSelected(file.artifact_id); else showTask(file.task_id);
          }}>预览</button><a href={href} download><Download size={14}/>下载</a>
          {!taskId && <button className="text-button" onClick={() => showTask(file.task_id)}>打开任务</button>}</div>
        </article>;
      })}
    </div>
    {!files.length && <p className="muted">暂无已发布产物。</p>}
    {item?.file_id && item.logical_path && <FilePreview key={item.file_id} route={route(item.task_id)} file={{
      ...item, file_id: item.file_id, logical_path: item.logical_path, media_type: item.media_type || "",
      size: item.size ?? 0, sha256: item.sha256 || "", version: item.version || 1, source: item.source || "",
    } as RunFile}/>}
    {item && !item.file_id && report && <Markdown>{report}</Markdown>}
  </section>;
}
