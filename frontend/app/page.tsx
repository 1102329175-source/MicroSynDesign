"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  BookOpen, ChevronRight, Database, Download, FileText, FlaskConical, FolderOpen, House, Menu, MessageSquare,
  Network as NetworkIcon, Plus, Radio, Settings2, X,
} from "lucide-react";
import { Dashboard, Status } from "@/components/dashboard";
import { Design } from "@/components/design";
import { Markdown } from "@/components/markdown";
import { PaperLibrary, ProjectSwitcher } from "@/components/project-switcher";
import { ResearchMethods, ResearchSkills, ScienceLibrary } from "@/components/science-library";
import { ProjectSpace } from "@/components/project-space";
import { Composition, Empty, Network, Simulation } from "@/components/visuals";
import { useSession } from "@/hooks/use-session";
import { api, post, scenarios, timeLabel, type Health, type Project, type Overview, type Paper, type Session, type Strain, type Task, type TaskSummary } from "@/lib/api";

const navigation = [
  { id: "design", label: "工作台", icon: MessageSquare },
  { id: "project", label: "项目空间", icon: FolderOpen },
  { id: "resources", label: "科学资源", icon: BookOpen },
  { id: "settings", label: "设置", icon: Settings2 },
] as const;
const legacyNavigation = [
  { id: "literature", label: "文献库", icon: BookOpen },
  { id: "network", label: "菌群可视化", icon: NetworkIcon },
  { id: "strains", label: "菌株知识库", icon: Database },
  { id: "science", label: "科学数据与数据集", icon: Database },
  { id: "skills", label: "研究 Skills", icon: BookOpen },
  { id: "reports", label: "设计报告中心", icon: FileText },
  { id: "home", label: "科研总览", icon: House },
] as const;
type View = (typeof navigation)[number]["id"] | (typeof legacyNavigation)[number]["id"];

function hashView(): View {
  const hash = location.hash.slice(1).split("/")[0];
  return [...navigation, ...legacyNavigation].find((item) => item.id === hash)?.id ?? "design";
}

export default function Page() {
  const [view, setView] = useState<View>("design");
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("default");
  const [projectTaskId, setProjectTaskId] = useState("");
  const [resourceTab, setResourceTab] = useState("real");
  const [health, setHealth] = useState<Health>();
  const [papers, setPapers] = useState<Paper[]>();
  const [overview, setOverview] = useState<Overview>();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [reports, setReports] = useState<TaskSummary[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [selectedTask, setSelectedTask] = useState("");
  const [archiveTaskId, setArchiveTaskId] = useState("");
  const [archive, setArchive] = useState<Task>();
  const [planId, setPlanId] = useState("");
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [archiveError, setArchiveError] = useState("");
  const [loading, setLoading] = useState(true);
  const [mobileNav, setMobileNav] = useState(false);
  const [strainId, setStrainId] = useState("");
  const indexRequest = useRef(0);
  const restoredProject = useRef<string | null>(null);

  const refreshIndex = useCallback(() => {
    const request = ++indexRequest.current;
    Promise.all([api<Overview>("/overview"), api<Session[]>("/sessions"), api<TaskSummary[]>("/reports"),
      api<Project[]>("/projects"), api<Health>("/health"), api<Paper[]>("/literature")])
      .then(([data, history, exports, projects, health, citations]) => {
        if (request !== indexRequest.current) return;
        if (restoredProject.current && !projects.some(p => p.project_id === restoredProject.current)) {
          const id = history.find(s => s.session_id === localStorage.getItem("microsyn-session"))?.project_id ?? "default";
          setProjectId(id); localStorage.setItem("microsyn-project", id);
        }
        restoredProject.current = null;
        setProjects(projects); setHealth(health); setPapers(citations);
        setOverview(data); setSessions(history); setReports(exports); setError("");
      })
      .catch((reason: Error) => { if (request === indexRequest.current) setError(reason.message); })
      .finally(() => { if (request === indexRequest.current) setLoading(false); });
  }, []);

  useEffect(() => {
    const route = () => {
      const next = hashView();
      setView(next);
      const [, first, second] = location.hash.slice(1).split("/");
      if (next === "project" && second && /^(default|[a-f0-9]{32})$/.test(first)) {
        setProjectId(first);
        localStorage.setItem("microsyn-project", first);
      }
      const task = second || first;
      setProjectTaskId(next === "project" && /^[a-f0-9]{32}$/.test(task || "") ? task : "");
    };
    route();
    setSessionId(localStorage.getItem("microsyn-session") || "");
    restoredProject.current = localStorage.getItem("microsyn-project") || "default";
    setProjectId(restoredProject.current);
    setSelectedTask(localStorage.getItem("microsyn-task") || "");
    setPlanId(localStorage.getItem("microsyn-plan") || "");
    window.addEventListener("hashchange", route);
    refreshIndex();
    return () => window.removeEventListener("hashchange", route);
  }, [refreshIndex]);

  function navigate(target: View) {
    setView(target);
    location.hash = target;
    setMobileNav(false);
    window.scrollTo(0, 0);
  }

  function openProjectTask(id: string) {
    setProjectTaskId(id);
    setView("project");
    location.hash = id ? "project/" + projectId + "/" + id : "project";
    setMobileNav(false);
    window.scrollTo(0, 0);
  }

  function chooseTask(id: string) {
    setSelectedTask(id);
    if (id) localStorage.setItem("microsyn-task", id); else localStorage.removeItem("microsyn-task");
  }

  function choosePlan(id: string) {
    setPlanId(id);
    if (id) localStorage.setItem("microsyn-plan", id); else localStorage.removeItem("microsyn-plan");
  }

  function selectSession(id: string, keepDraft = false) {
    setSessionId(id);
    if (id) localStorage.setItem("microsyn-session", id);
    else localStorage.removeItem("microsyn-session");
    chooseTask("");
    choosePlan("");
    if (!keepDraft) setDraft("");
    navigate("design");
  }

  async function createSession(keepDraft = false) {
    const session = await api<Session>("/sessions", post({ project_id: projectId }));
    selectSession(session.session_id, keepDraft);
    refreshIndex();
    return session.session_id;
  }

  function chooseProject(id: string) {
    restoredProject.current = null;
    setProjectId(id); localStorage.setItem("microsyn-project", id);
    setArchiveTaskId(""); setArchive(undefined);
    selectSession("");
  }

  async function createProject(name: string) {
    const project = await api<Project>("/projects", post({ name }));
    setProjects(old => [project, ...old]); chooseProject(project.project_id); refreshIndex();
  }
  function newTask() { void createSession().catch((reason: Error) => setError(reason.message)); }
  const forgetSession = useCallback((id: string) => {
    if (localStorage.getItem("microsyn-session") === id) localStorage.removeItem("microsyn-session");
    setSessionId((current) => current === id ? "" : current);
  }, []);
  const chat = useSession(sessionId, refreshIndex, forgetSession);
  const tasks = chat.detail?.tasks ?? [];
  const current = tasks.find((task) => task.task_id === selectedTask) ?? tasks.at(-1);
  const plan = current?.intermediate_results.plans?.find((p) => p.community_id === planId) ?? current?.intermediate_results.plans?.[0];
  const projectSessions = sessions.filter(s => s.project_id === projectId);
  const projectReports = reports.filter(r => projectSessions.some(s => s.session_id === r.session_id));
  const archiveId = archiveTaskId || projectReports[0]?.task_id || "";

  useEffect(() => {
    if ((view !== "network" && view !== "reports") || !archiveId) return;
    const abort = new AbortController();
    setArchiveError("");
    api<Task>("/tasks/" + archiveId, { signal: abort.signal })
      .then(setArchive)
      .catch((reason: Error) => { if (!abort.signal.aborted) setArchiveError(reason.message); });
    return () => abort.abort();
  }, [view, archiveId]);

  const open = (task: TaskSummary) => {
    const owner = sessions.find(s => s.session_id === task.session_id);
    if (owner) chooseProject(owner.project_id);
    selectSession(task.session_id); chooseTask(task.task_id);
  };

  async function submit(note: boolean, research: "standard" | "literature_review" | "strain_research") {
    const text = draft.trim();
    if (!text || chat.running || chat.submitting) return;
    const canFollow = current?.task_status === "clarification" || current?.task_status === "completed";
    const source = canFollow && research === "standard" ? current?.task_id : undefined;
    if (await chat.submit(text, source, source ? plan?.community_id : undefined, () => createSession(true), note, research)) {
      setDraft(currentDraft => currentDraft.trim() === text ? "" : currentDraft);
      if (!note) { chooseTask(""); choosePlan(""); }
    }
  }

  const fetchedArchive = archive?.task_id === archiveId ? archive : undefined;
  const archivePlans = fetchedArchive?.intermediate_results.plans ?? [];
  const shownPlan = archivePlans.find((candidate) => candidate.community_id === planId) ?? archivePlans[0];
  const activeNav = [...navigation, ...legacyNavigation].find((item) => item.id === view)!;
  const scientificView = ["science", "skills", "project", "resources"].includes(view) ||
    (view === "design" && !!current?.intermediate_results.research) || (view === "reports" && !!fetchedArchive?.intermediate_results.research);

  return <div className="shell">
    {mobileNav && <button className="mobile-scrim" aria-label="关闭导航" onClick={() => setMobileNav(false)} />}
    <aside className={"sidebar" + (mobileNav ? " mobile-open" : "")}>
      <button className="brand" onClick={() => navigate("design")}><span className="brand-icon"><NetworkIcon size={23} /></span>
        <span><strong>菌合万象</strong><small>MicroSynDesign</small></span></button>
      <ProjectSwitcher projects={projects} selected={projectId} select={chooseProject} create={createProject}/>
      <button className="button sidebar-new" onClick={newTask}><Plus size={18} />新建研究会话</button>
      <nav aria-label="主导航">
        {navigation.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => navigate(id)}
          aria-current={view === id ? "page" : undefined} className={view === id ? "active" : ""}><Icon size={18} />{label}</button>)}
      </nav>
      <div className="sidebar-history">
        <h2>研究会话</h2>
        {projectSessions.length ? projectSessions.map((session) => <button key={session.session_id} title={session.title}
          onClick={() => selectSession(session.session_id)} className={sessionId === session.session_id && view === "design" ? "active" : ""}>
          <MessageSquare size={15} /><span>{session.title}</span>
        </button>) : <p>暂无历史会话</p>}
      </div>
      <div className="sidebar-foot"><div className="tile-icon muted-tile"><FlaskConical size={18} /></div>
        <div><strong>本地科研工作区</strong><span>{health?.model || "本地规则"}</span></div>
      </div>
    </aside>
    <div className="main">
      <header className="topbar">
        <div className="breadcrumb">
          <button className="icon-button menu-toggle" aria-label="打开导航" onClick={() => setMobileNav(true)}><Menu size={22} /></button>
          <span>{projects.find(p => p.project_id === projectId)?.name || "工作空间"}</span><ChevronRight size={15} /><strong>{activeNav.label}</strong>
        </div>
        <div className="top-actions">{!scientificView && <Simulation>{overview?.mode === "model" ? "模型接入 · Simulation" : "Demo · Simulation"}</Simulation>}
          <span className="system-state"><Radio size={15} />{error ? "服务不可用" : loading ? "连接中" : "本地服务已连接"}</span></div>
      </header>
      {error && <div className="error-banner" role="alert">{error}<button className="text-button" onClick={refreshIndex}>重新连接</button></div>}
      <main>
        {view === "home" && <Dashboard overview={overview} onNew={newTask} onOpen={open} navigate={navigate}
          onOpenPlan={(id) => {
            const report = reports.find(r => r.task_id === id);
            const owner = sessions.find(s => s.session_id === report?.session_id);
            if (owner && owner.project_id !== projectId) chooseProject(owner.project_id);
            setArchiveTaskId(id); choosePlan(""); navigate("network");
          }} />}
        {view === "design" && <Design
          session={chat.detail} agents={overview?.agents ?? []} active={current} running={chat.running}
          busy={chat.submitting} error={chat.error} streamIssue={chat.issue} live={chat.runtime}
          loading={!!sessionId && !chat.detail && !chat.error} retry={chat.reload}
          draft={draft} changeDraft={setDraft} onSubmit={submit} onCancel={chat.cancel}
          onSelect={(task) => { chooseTask(task.task_id); choosePlan(""); }} plan={plan} setPlan={choosePlan} onProjectTask={openProjectTask}
          onMember={(id) => { setStrainId(id); navigate("strains"); }} />}
        {view === "strains" && <StrainLibrary requested={strainId} clear={() => setStrainId("")} />}
        {view === "science" && <ScienceLibrary/>}
        {view === "skills" && <ResearchSkills/>}
        {view === "project" && <ProjectSpace key={projectId} agents={overview?.agents ?? []} projectId={projectId}
          taskId={projectTaskId} showTask={openProjectTask} openSession={selectSession}/>}
        {view === "resources" && <div className="view resources-view">
          <div className="page-heading"><h1>科学资源中心</h1></div>
          <div className="workspace-tabs">{[["real", "真实菌种库"], ["papers", "文献"], ["datasets", "科学数据与数据集"],
            ["skills", "Skills"], ["methods", "Methods"], ["simulation", "模拟菌株"]].map(([id, label]) =>
            <button type="button" className="text-button" key={id} onClick={() => setResourceTab(id)}
              aria-pressed={resourceTab === id}>{label}</button>)}</div>
          {resourceTab === "real" && <ScienceLibrary key="real" strainOnly/>}
          {resourceTab === "papers" && <PaperLibrary papers={papers} error={error}/>}
          {resourceTab === "datasets" && <ScienceLibrary key="datasets"/>}
          {resourceTab === "skills" && <ResearchSkills/>}
          {resourceTab === "methods" && <ResearchMethods/>}
          {resourceTab === "simulation" && <StrainLibrary requested="" clear={() => {}}/>}
        </div>}
        {view === "literature" && <PaperLibrary papers={papers} error={error}/>}
        {view === "settings" && <section className="view"><div className="page-heading"><h1>工作区设置</h1></div>
          <div className="panel settings-panel"><h2>服务端配置</h2><dl><dt>模型供应商</dt><dd>{health?.provider || "Demo"}</dd>
            <dt>模型</dt><dd>{health?.model || "本地规则"}</dd><dt>评分版本</dt><dd>{health?.scoring_profile || "读取中"}</dd>
            <dt>在线文献检索</dt><dd>{overview?.literature_online ? "开启" : "关闭"}</dd></dl>
            <p>在服务端环境变量或项目 .env 中修改配置，重新启动后生效。</p></div></section>}
        {(view === "reports" || view === "network") && <div className="view">
          <div className="page-heading"><div><h1>{view === "reports" ? "设计报告中心" : "菌群可视化"}</h1>
            <p>{view === "reports" ? "查阅历史方案和文献调研报告。" : "比较组分权重，检查抽象互作与接口交换。"}</p></div>{view === "network" && <Simulation />}</div>
          {archiveError && <p className="error-banner" role="alert">{archiveError}</p>}
          <div className="archive-grid">
            <aside className="panel archive-list"><div className="panel-head"><h2>已完成任务</h2></div>
              {projectReports.map((task) => <button key={task.task_id} onClick={() => { setArchiveTaskId(task.task_id); choosePlan(""); }}
                className={archiveId === task.task_id ? "selected" : ""}><FileText size={17} /><span><strong>{task.user_requirement}</strong>
                <small>{timeLabel(task.created_at)}</small></span></button>)}
              {!projectReports.length && <p className="muted archive-empty">{loading ? "正在加载…" : "暂无已完成任务"}</p>}
            </aside>
            {!archiveId ? <section className="panel"><Empty title="暂无可展示的方案" description="运行一个设计任务后，方案会显示在这里。" />
              <div className="empty-action"><button className="button primary" onClick={newTask}><Plus size={17} />新建设计任务</button></div></section>
              : !fetchedArchive ? <section className="panel"><Empty title={archiveError ? "任务读取失败" : "正在读取任务"} description="从本地工作区读取历史记录。" /></section>
              : view === "reports" ? <section className="panel report">
                <div className="panel-head"><div><FileText size={19} /><h2>任务报告</h2></div>
                  <a className="button secondary" href={"/api/tasks/" + fetchedArchive.task_id + "/report"} download><Download size={17} />下载 Markdown</a>
                </div>
                <div className="report-content"><Markdown>{fetchedArchive.final_report || ""}</Markdown></div>
              </section> : shownPlan ? <div className="visual-stack">
                <div className="panel plan-summary">
                  <div className="panel-head"><div><h2>菌群组成</h2><p>{scenarios[shownPlan.application_context]} · 权重为模拟模型内比例</p></div>
                    <label className="sr-only" htmlFor="network-plan">选择方案</label>
                    <select id="network-plan" value={shownPlan.community_id} onChange={(event) => choosePlan(event.target.value)}>
                      {archivePlans.map((p) => <option key={p.community_id} value={p.community_id}>{p.name}</option>)}
                    </select></div>
                  <div className="plan-body"><Composition members={shownPlan.members} /><div className="scores">
                    <span><strong>{shownPlan.predicted_function.function.toFixed(2)}</strong>功能规则分</span>
                    <span><strong>{shownPlan.predicted_function.stability.toFixed(2)}</strong>稳定性指标</span>
                    <span><strong>{shownPlan.predicted_function.overall.toFixed(2)}</strong>综合分</span>
                  </div></div>
                </div>
                <Network key={shownPlan.community_id} plan={shownPlan} onMember={(id) => { setStrainId(id); navigate("strains"); }} />
              </div> : <section className="panel"><Empty title="当前约束下没有模拟方案" description="在设计报告中核对样本池与成员数量限制。" /></section>}
          </div>
        </div>}
      </main>
    </div>
  </div>;
}

function StrainLibrary({ requested, clear }: { requested: string; clear: () => void }) {
  const [data, setData] = useState<Strain[]>();
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [scenario, setScenario] = useState("");
  const [selection, setSelection] = useState(requested);
  useEffect(() => {
    const abort = new AbortController();
    api<Strain[]>("/strains", { signal: abort.signal }).then(setData)
      .catch((reason: Error) => { if (!abort.signal.aborted) setError(reason.message); });
    return () => abort.abort();
  }, []);
  const results = data?.filter((strain) => (!scenario || strain.scenario === scenario) &&
    [strain.name, strain.strain_id, strain.role].some((value) => value.toLowerCase().includes(query.trim().toLowerCase()))) ?? [];
  const current = data?.find((strain) => strain.strain_id === selection) || results[0];
  return <div className="view">
    <div className="page-heading"><div><h1>菌株知识库</h1><p>查阅虚构档案、抽象功能角色和方法书目。</p></div><Simulation /></div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    <div className="library-grid">
      <section className="panel">
        <div className="panel-head"><div><Database size={18} /><h2>模拟档案</h2></div><span className="muted">{data ? results.length + " 条" : "读取中"}</span></div>
        <div className="filters"><input aria-label="搜索菌株" placeholder="搜索名称、编号或角色" value={query}
          onChange={(event) => { setQuery(event.target.value); setSelection(""); }} />
          <select aria-label="情景筛选" value={scenario} onChange={(event) => { setScenario(event.target.value); setSelection(""); }}>
            <option value="">全部情景</option>{Object.entries(scenarios).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></div>
        {results.length ? <div className="strain-list">{results.map((strain) => <button key={strain.strain_id}
          className={current?.strain_id === strain.strain_id ? "selected" : ""} onClick={() => setSelection(strain.strain_id)}>
          <div className="tile-icon teal"><FlaskConical size={17} /></div><span><strong>{strain.name}</strong><small>{strain.strain_id}</small></span>
          <span className="muted">{strain.role}</span><ChevronRight size={16} />
        </button>)}</div> :
          <Empty title={data ? "没有匹配记录" : error ? "档案不可用" : "正在加载档案"} description="可以按编号、名称或角色查找。" />}
      </section>
      <section className="panel strain-detail">
        <div className="panel-head"><h2>菌株详情</h2>{selection && <button className="icon-button" aria-label="重置档案选择" onClick={() => { setSelection(""); clear(); }}><X size={18} /></button>}</div>
        {current ? <div className="strain-content"><Simulation /><h2>{current.name} <span>{current.strain_id}</span></h2>
          <dl>
            <dt>分类与情景</dt><dd>{current.taxonomy} · {scenarios[current.scenario]}</dd>
            <dt>来源与可信度</dt><dd>{current.source}。档案的实体与特征均为人工构造。</dd>
            <dt>功能角色</dt><dd>{current.functions.join("、")}</dd>
            <dt>抽象输入</dt><dd>{current.metabolic_features.consumes.join("、")}</dd>
            <dt>抽象输出</dt><dd>{current.metabolic_features.produces.join("、")}</dd>
            <dt>抽象通路</dt><dd>{current.pathways.join("、")}</dd>
            <dt>文献证据</dt><dd>该虚构实体没有直接文献证据。</dd>
          </dl>
        </div> : <Empty title="尚未选择模拟档案" description="选择一条档案查看详细信息。" />}
      </section>
    </div>
  </div>;
}
