import { Activity, BookOpen, Database, FileText, FlaskConical, Network, Plus, Workflow, ChevronRight, Clock3, MessageSquare, Layers3 } from "lucide-react";
import { scenarios, timeLabel, statuses, type Overview, type TaskSummary } from "@/lib/api";
import { Empty, Simulation } from "./visuals";

export function Status({ value }: { value: TaskSummary["task_status"] }) {
  return <span className={"tag status " + value}><i />{statuses[value]}</span>;
}

export function HeroGraph() {
  return <div className="hero-graph" aria-hidden="true">
    <div className="hero-orbit outer" /><div className="hero-orbit inner" />
    <i className="hero-line l1" /><i className="hero-line l2" /><i className="hero-line l3" />
    <i className="hero-line l4" /><i className="hero-line l5" />
    <i className="hero-node n1" /><i className="hero-node n2" /><i className="hero-node n3" />
    <i className="hero-node n4" /><i className="hero-node n5" />
    <div className="hero-core"><Network size={35} strokeWidth={1.45} /></div>
  </div>;
}

interface Props {
  overview?: Overview; onNew: () => void; onOpen: (task: TaskSummary) => void;
  onOpenPlan: (taskId: string) => void;
  navigate: (page: "design" | "network" | "strains" | "reports") => void;
}

export function Dashboard({ overview, onNew, onOpen, onOpenPlan, navigate }: Props) {
  const latest = overview?.recent_plan;
  const counters = [
    { key: "strains", label: "模拟菌株档案", icon: Database, tone: "teal", target: "strains" },
    { key: "papers", label: "方法背景书目", icon: BookOpen, tone: "indigo", target: "strains" },
    { key: "tasks", label: "设计任务", icon: Workflow, tone: "blue", target: "design" },
    { key: "reports", label: "已生成报告", icon: FileText, tone: "gold", target: "reports" },
  ] as const;

  return <div className="view dashboard">
    <section className="hero">
      <div className="hero-content"><div className="hero-kicker"><FlaskConical size={16} />微群智设 · 科研工作台</div>
        <h1>设计功能型<br />微生物群落</h1>
        <p>用自然语言发起设计，在同一工作台跟踪多智能体计算、检查互作网络并导出可追溯报告。</p>
        <div className="hero-actions">
          <button className="button hero-primary" onClick={onNew}><Plus size={19} />新建设计任务</button>
          <button className="button hero-secondary" onClick={() => navigate("network")}><Network size={17} />查看群落网络</button>
        </div>
      </div>
      <HeroGraph />
    </section>
    <div className="counter-grid">
      {counters.map(({ key, label, icon: Icon, tone, target }) => <button className="counter panel" key={key} onClick={() => navigate(target)}>
        <div className={"tile-icon " + tone}><Icon size={20} /></div>
        <div><span>{label}</span><strong>{overview?.counts[key] ?? "—"}</strong></div><ChevronRight size={17} className="counter-chevron" />
      </button>)}
    </div>
    <div className="dashboard-lower">
      <section className="panel recent">
        <div className="panel-head"><div><Clock3 size={19} /><h2>最近设计任务</h2></div><button className="text-button" onClick={() => navigate("design")}>任务工作台</button></div>
        {overview?.recent.length ? <div className="recent-rows">{overview.recent.map((task) =>
          <button key={task.task_id} className="recent-row" onClick={() => onOpen(task)}>
            <div className="tile-icon teal"><MessageSquare size={17} /></div>
            <span><strong>{task.user_requirement}</strong><small>{timeLabel(task.created_at)}</small></span><Status value={task.task_status} />
          </button>)}</div> : <Empty title={overview ? "暂无设计任务" : "等待读取任务"} description="在 AI 对话中输入需求即可开始记录研究过程。" />}
      </section>
      <section className="panel workflow">
        <div className="panel-head"><div><Activity size={19} /><h2>研究流程</h2></div><Simulation /></div>
        <ol><li><i /><div><strong>定义目标</strong><span>总控提取场景、成员数与权衡偏好。</span></div></li>
          <li><i /><div><strong>寻找与计算</strong><span>核对背景文献，分析模拟接口和组合分数。</span></div></li>
          <li><i /><div><strong>检查与导出</strong><span>审核证据、查看群落构成与报告。</span></div></li></ol>
      </section>
    </div>
    <section className="panel compact-info"><Layers3 size={20} /><div><h2>最近生成的群落方案</h2>
      <p>{latest ? scenarios[latest.plan.application_context] + " · " +
        latest.plan.members.map((member) => member.name).join("、") + " · 综合分 " +
        latest.plan.predicted_function.overall.toFixed(2) : "完成一次设计后，可在这里打开最近生成的模拟方案。"}</p>
      </div>{latest && <button className="text-button" onClick={() => onOpenPlan(latest.task_id)}>查看方案</button>}
    </section>
  </div>;
}
