"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BookOpen, ChevronRight, Database, Download, FileText, FlaskConical, House, Menu, MessageSquare,
  Network as NetworkIcon, Plus, Radio, X,
} from "lucide-react";
import { Dashboard, Status } from "@/components/dashboard";
import { Design, Markdown } from "@/components/design";
import { Composition, Empty, Network, Simulation } from "@/components/visuals";
import { useSession } from "@/hooks/use-session";
import { api, post, scenarios, timeLabel, type Overview, type Paper, type Session, type Strain, type Task, type TaskSummary } from "@/lib/api";

const navigation = [
  { id: "home", label: "科研总览", icon: House },
  { id: "design", label: "AI 对话工作台", icon: MessageSquare },
  { id: "network", label: "菌群可视化", icon: NetworkIcon },
  { id: "strains", label: "菌株知识库", icon: Database },
  { id: "reports", label: "设计报告中心", icon: FileText },
] as const;
type View = typeof navigation[number]["id"];

function hashView(): View {
  const hash = location.hash.slice(1);
  return navigation.find((item) => item.id === hash)?.id ?? "home";
}

export default function Page() {
  const [view, setView] = useState<View>("home");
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

  const refreshIndex = useCallback(() => {
    Promise.all([api<Overview>("/overview"), api<Session[]>("/sessions"), api<TaskSummary[]>("/reports")])
      .then(([data, history, exports]) => {
        setOverview(data); setSessions(history); setReports(exports); setError("");
      })
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const route = () => setView(hashView());
    route();
    setSessionId(localStorage.getItem("microsyn-session") || "");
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

  function selectSession(id: string) {
    setSessionId(id);
    if (id) localStorage.setItem("microsyn-session", id);
    else localStorage.removeItem("microsyn-session");
    setSelectedTask("");
    setPlanId("");
    setDraft("");
    navigate("design");
  }

  async function createSession() {
    const session = await api<Session>("/sessions", post());
    selectSession(session.session_id);
    refreshIndex();
    return session.session_id;
  }

  function newTask() {
    selectSession("");
  }

  const forgetSession = useCallback((id: string) => {
    if (localStorage.getItem("microsyn-session") === id) localStorage.removeItem("microsyn-session");
    setSessionId((current) => current === id ? "" : current);
  }, []);
  const chat = useSession(sessionId, refreshIndex, forgetSession);
  const tasks = chat.detail?.tasks ?? [];
  const current = tasks.find((task) => task.task_id === selectedTask) ?? tasks.at(-1);
  const plan = current?.intermediate_results.plans?.find((p) => p.community_id === planId) ?? current?.intermediate_results.plans?.[0];
  const archiveId = archiveTaskId || reports[0]?.task_id || "";

  useEffect(() => {
    if ((view !== "network" && view !== "reports") || !archiveId) return;
    const abort = new AbortController();
    setArchiveError("");
    api<Task>("/tasks/" + archiveId, { signal: abort.signal })
      .then(setArchive)
      .catch((reason: Error) => { if (!abort.signal.aborted) setArchiveError(reason.message); });
    return () => abort.abort();
  }, [view, archiveId]);

  const open = (task: TaskSummary) => { selectSession(task.session_id); setSelectedTask(task.task_id); };
  function openResult(target: "network" | "reports") {
    if (current) { setArchiveTaskId(current.task_id); setArchive(current); }
    navigate(target);
  }

  async function submit() {
    const text = draft.trim();
    if (!text || chat.running || chat.submitting) return;
    const canFollow = current?.task_status === "clarification" || (current?.task_status === "completed" && current.final_report);
    const source = canFollow ? current?.task_id : undefined;
    if (await chat.submit(text, source, source ? plan?.community_id : undefined, createSession)) {
      setDraft("");
      setSelectedTask("");
      setPlanId("");
    }
  }

  const fetchedArchive = archive?.task_id === archiveId ? archive : undefined;
  const archivePlans = fetchedArchive?.intermediate_results.plans ?? [];
  const shownPlan = archivePlans.find((candidate) => candidate.community_id === planId) ?? archivePlans[0];
  const activeNav = navigation.find((item) => item.id === view)!;

  return <div className="shell">
    {mobileNav && <button className="mobile-scrim" aria-label="关闭导航" onClick={() => setMobileNav(false)} />}
    <aside className={"sidebar" + (mobileNav ? " mobile-open" : "")}>
      <button className="brand" onClick={() => navigate("home")}><span className="brand-icon"><NetworkIcon size={23} /></span>
        <span><strong>MicroSynDesign</strong><small>微群智设</small></span></button>
      <button className="button sidebar-new" onClick={newTask}><Plus size={18} />新建设计任务</button>
      <nav aria-label="主导航">
        {navigation.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => navigate(id)}
          aria-current={view === id ? "page" : undefined} className={view === id ? "active" : ""}><Icon size={18} />{label}</button>)}
      </nav>
      <div className="sidebar-history">
        <h2>研究会话</h2>
        {sessions.length ? sessions.map((session) => <button key={session.session_id} title={session.title}
          onClick={() => selectSession(session.session_id)} className={sessionId === session.session_id && view === "design" ? "active" : ""}>
          <MessageSquare size={15} /><span>{session.title}</span>
        </button>) : <p>暂无历史会话</p>}
      </div>
      <div className="sidebar-foot"><div className="tile-icon muted-tile"><FlaskConical size={18} /></div>
        <div><strong>本地科研工作区</strong><span>MicroSynDesign v0.3</span></div>
      </div>
    </aside>
    <div className="main">
      <header className="topbar">
        <div className="breadcrumb">
          <button className="icon-button menu-toggle" aria-label="打开导航" onClick={() => setMobileNav(true)}><Menu size={22} /></button>
          <span>工作空间</span><ChevronRight size={15} /><strong>{activeNav.label}</strong>
        </div>
        <div className="top-actions"><Simulation>{overview?.mode === "model" ? "模型接入 · Simulation" : "Demo · Simulation"}</Simulation>
          <span className="system-state"><Radio size={15} />{error ? "服务不可用" : loading ? "连接中" : "本地服务已连接"}</span></div>
      </header>
      {error && <div className="error-banner" role="alert">{error}<button className="text-button" onClick={refreshIndex}>重新连接</button></div>}
      <main>
        {view === "home" && <Dashboard overview={overview} onNew={newTask} onOpen={open} navigate={navigate}
          onOpenPlan={(id) => { setArchiveTaskId(id); setPlanId(""); navigate("network"); }} />}
        {view === "design" && <Design
          session={chat.detail} agents={overview?.agents ?? []} active={current} running={chat.running}
          busy={chat.submitting} error={chat.error} disconnected={chat.disconnected}
          draft={draft} changeDraft={setDraft} onSubmit={submit} onCancel={chat.cancel}
          onSelect={(task) => { setSelectedTask(task.task_id); setPlanId(""); }} plan={plan} setPlan={setPlanId}
          openNetwork={() => openResult("network")} openReport={() => openResult("reports")} />}
        {view === "strains" && <StrainLibrary requested={strainId} clear={() => setStrainId("")} showBibliography />}
        {(view === "reports" || view === "network") && <div className="view">
          <div className="page-heading"><div><h1>{view === "reports" ? "设计报告中心" : "菌群可视化"}</h1>
            <p>{view === "reports" ? "查阅历史方案、规则依据和方法背景。" : "比较组分权重，检查抽象互作与接口交换。"}</p></div><Simulation /></div>
          {archiveError && <p className="error-banner" role="alert">{archiveError}</p>}
          <div className="archive-grid">
            <aside className="panel archive-list"><div className="panel-head"><h2>已完成任务</h2></div>
              {reports.map((task) => <button key={task.task_id} onClick={() => { setArchiveTaskId(task.task_id); setPlanId(""); }}
                className={archiveId === task.task_id ? "selected" : ""}><FileText size={17} /><span><strong>{task.user_requirement}</strong>
                <small>{timeLabel(task.created_at)}</small></span></button>)}
              {!reports.length && <p className="muted archive-empty">{loading ? "正在加载…" : "暂无已完成任务"}</p>}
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
                    <select id="network-plan" value={shownPlan.community_id} onChange={(event) => setPlanId(event.target.value)}>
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

function StrainLibrary({ requested, clear, showBibliography }: { requested: string; clear: () => void; showBibliography: boolean }) {
  const [data, setData] = useState<Strain[]>();
  const [papers, setPapers] = useState<Paper[]>([]);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [scenario, setScenario] = useState("");
  const [selection, setSelection] = useState(requested);
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      api<Strain[]>("/strains", { signal: abort.signal }),
      api<Paper[]>("/literature", { signal: abort.signal }),
    ]).then(([strains, citations]) => { setData(strains); setPapers(citations); })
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
    {showBibliography && <section className="panel bibliography">
      <div className="panel-head"><div><BookOpen size={19} /><h2>公开方法背景</h2></div></div>
      <ul>{papers.map((paper) => <li key={paper.doi}><a href={paper.url} target="_blank" rel="noreferrer">{paper.title}</a>
        <span>{paper.year} · {paper.publication || paper.source} · {paper.doi}
          {paper.verification && <> · <a href={paper.verification.abstract_url} target="_blank" rel="noreferrer">摘要核对记录</a></>}
        </span></li>)}</ul>
    </section>}
  </div>;
}
