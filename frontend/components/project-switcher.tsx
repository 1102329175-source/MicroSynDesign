import { useState } from "react";
import { FolderOpen, Plus } from "lucide-react";
import { type Project } from "@/lib/api";

export function ProjectSwitcher({ projects, selected, select, create }: {
  projects: Project[]; selected: string; select: (id: string) => void; create: (name: string) => Promise<void>;
}) {
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return <section className="project-switcher"><div className="sidebar-label"><label htmlFor="project">研究项目</label>
    <button className="icon-button" aria-label="新建研究项目" aria-expanded={adding} onClick={() => { setAdding(!adding); setError(""); }}><Plus size={16}/></button></div>
    <div className="project-choice"><FolderOpen size={16}/><select id="project" value={selected} onChange={e => select(e.target.value)}>
      {!projects.length && <option value={selected}>正在读取项目</option>}
      {projects.map(p => <option key={p.project_id} value={p.project_id}>{p.name}</option>)}</select></div>
    {adding && <form className="project-form" onSubmit={async e => {
      e.preventDefault(); if (busy || !name.trim()) return; setBusy(true);
      try { await create(name.trim()); setAdding(false); setName(""); }
      catch (err) { setError((err as Error).message); } finally { setBusy(false); }
    }}><label htmlFor="project-name">项目名称</label><input id="project-name" autoFocus value={name} maxLength={100} onChange={e => setName(e.target.value)}/>
      <button className="button secondary" disabled={busy || !name.trim()}>创建项目</button>{error && <small role="alert">{error}</small>}</form>}
  </section>;
}

export function PaperLibrary({ papers, error }: { papers?: import("@/lib/api").Paper[]; error: string }) {
  return <section className="view"><div className="page-heading"><div><h1>文献库</h1><p>固定书目与已归档任务引用的公共文献。</p></div></div>
    <div className="panel paper-library">{papers?.map(p => <article key={p.url}><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a>
      <small>{p.year} · {p.publication || p.source} · {p.doi || p.url}</small>
      {p.verification && <a href={p.verification.abstract_url} target="_blank" rel="noreferrer">核对过的摘要 · {p.verification.checked_on}</a>}</article>)}
      {!papers?.length && <p>{error || (papers ? "尚无文献记录" : "正在读取书目…")}</p>}</div></section>;
}
