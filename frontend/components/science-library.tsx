import { useEffect, useState } from "react";
import { api, post } from "@/lib/api";

interface Source { name: string; url: string; terms_url: string; licence: string; scope: string }
interface Dataset {
  dataset_id: string; version: string; title: string; sha256: string; acquired_on: string;
  transformation: string; records: number; source: Source;
}
interface ScientificRecord {
  record_id: string; name: string; entity: keyof typeof entities; url: string; dataset_id: string; version: string;
  accession?: string; equivalent_accession?: string; rank?: string; taxonomy_id?: string; doi?: string; pmid?: string;
  verification?: string; locator?: string; scope?: string; study_object?: string; source: Source;
}
interface Ingestion { run_id: string; status: string; records: number; imported_at: string; error?: string }
const entities = { taxonomy: "分类", strain_records: "菌株身份", publications: "文献", evidence_claims: "证据",
  phenotype_evidence: "表型证据" };

export function ScienceLibrary() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [records, setRecords] = useState<ScientificRecord[]>([]);
  const [ingestions, setIngestions] = useState<Ingestion[]>([]);
  const [dataset, setDataset] = useState("");
  const [entity, setEntity] = useState("");
  const [term, setTerm] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api<Dataset[]>("/science/datasets").then(setDatasets).catch(e => setError(e.message)); }, []);
  useEffect(() => {
    const abort = new AbortController();
    const [id, version] = dataset.split("/");
    const params = new URLSearchParams({ term });
    if (entity) params.set("entity", entity);
    if (id) { params.set("dataset_id", id); params.set("version", version); }
    api<ScientificRecord[]>("/science/records?" + params, { signal: abort.signal })
      .then(setRecords).catch(e => { if (!abort.signal.aborted) setError(e.message); });
    if (id) api<Ingestion[]>("/science/datasets/" + encodeURIComponent(id) + "/ingestions", { signal: abort.signal })
      .then(setIngestions).catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [dataset, entity, term]);
  return <section className="view science-view">
    <div className="page-heading"><h1>科学数据与数据集</h1></div>
    {error && <p className="error-text" role="alert">{error}</p>}
    <div className="science-datasets">{datasets.map(entry => {
      const key = [entry.dataset_id, entry.version].join("/");
      return <article className="panel science-card" key={key}>
        <h2>{entry.title}</h2><p>{entry.version} · {entry.records} 条记录 · {entry.acquired_on}</p>
        <p>{entry.transformation}</p>
        <a href={entry.source.terms_url} target="_blank" rel="noreferrer">{entry.source.name} · {entry.source.licence}</a>
        <details><summary>版本校验</summary><code>{entry.sha256}</code></details>
        <button className="text-button" aria-pressed={dataset === key} onClick={() => { setIngestions([]); setDataset(key); }}>
          浏览此版本</button></article>;
    })}</div>
    <div className="panel science-card">
      <div className="science-controls">
        <label>数据集<select value={dataset} onChange={e => { setIngestions([]); setDataset(e.target.value); }}>
          <option value="">全部数据集</option>{datasets.map(entry => <option key={entry.dataset_id + entry.version}
            value={entry.dataset_id + "/" + entry.version}>{entry.title} · {entry.version}</option>)}</select></label>
        <label>记录类型<select value={entity} onChange={e => setEntity(e.target.value)}>
          <option value="">全部类型</option>{Object.entries(entities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>检索记录<input value={term} maxLength={120} onChange={e => setTerm(e.target.value)} placeholder="名称或来源编号"/></label>
      </div>
      {dataset && <details><summary>导入记录</summary>{ingestions.map(record =>
        <p key={record.run_id}>{record.imported_at} · {record.status} · {record.records} 条 {record.error}</p>)}</details>}
      <div className="resource-rows science-records">{records.map(record => <article key={record.dataset_id + record.version + record.record_id}>
        <a href={record.url} target="_blank" rel="noreferrer"><strong>{record.name}</strong></a>
        <small>{entities[record.entity]} · {record.record_id} · {record.source.name} · {record.version}</small>
        <small>{[record.accession, record.equivalent_accession, record.rank, record.taxonomy_id, record.doi,
          record.pmid && "PMID " + record.pmid, record.verification, record.locator].filter(Boolean).join(" · ")}</small>
        {record.study_object && <p>{record.study_object}。{record.scope}</p>}
      </article>)}</div>
      {!records.length && <p className="muted">暂无符合条件的记录。</p>}
    </div>
  </section>;
}

interface Skill {
  name: string; description: string; instructions: string; version: string; source: "builtin" | "user-import";
  tools: string[]; enabled: boolean; requested_tools?: string;
}

export function ResearchSkills() {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [error, setError] = useState("");
  const [confirmed, setConfirmed] = useState("");
  const reload = () => api<Skill[]>("/research/skills").then(setSkills).catch(e => setError(e.message));
  useEffect(() => { void reload(); }, []);
  async function upload(file: File) {
    setError("");
    try {
      if (file.name !== "SKILL.md" || file.size > 16000) throw Error("请选择 16 KB 以内的 SKILL.md");
      await api("/research/skills", post({ content: await file.text() }));
      await reload();
    } catch (e) { setError((e as Error).message); }
  }
  async function toggle(skill: Skill) {
    setError("");
    try {
      await api("/research/skills/" + encodeURIComponent(skill.name) + "/" + encodeURIComponent(skill.version), {
        ...post({ enabled: !skill.enabled, confirmed: confirmed === skill.name + "/" + skill.version }), method: "PATCH",
      });
      setConfirmed("");
      await reload();
    } catch (e) { setError((e as Error).message); }
  }
  return <section className="view science-view"><div className="page-heading"><h1>研究 Skills</h1></div>
    <div className="panel science-card"><label>导入 SKILL.md <input type="file" accept=".md" onChange={e => {
      const file = e.target.files?.[0]; if (file) void upload(file); e.target.value = "";
    }}/></label>{error && <p className="error-text" role="alert">{error}</p>}</div>
    <div className="science-datasets">{skills.map(skill => {
      const key = skill.name + "/" + skill.version;
      return <article className="panel science-card" key={key}>
        <h2>{skill.name}</h2><small>{skill.version} · {skill.source === "builtin" ? "内置" : "用户导入"} · {skill.enabled ? "已启用" : "停用"}</small>
        <p>{skill.description}</p>
        <details><summary>查看说明和权限</summary><pre>{skill.instructions}</pre>
          <p>{skill.tools.length ? skill.tools.join("、") : "授权工具 0 项"}</p>
          {skill.requested_tools && <p>声明的工具 · {skill.requested_tools}</p>}
          {!skill.enabled && <label><input type="checkbox" checked={confirmed === key}
            onChange={e => setConfirmed(e.target.checked ? key : "")}/> 已审阅说明与权限</label>}
        </details>
        {skill.source === "user-import" && <button className="text-button" disabled={!skill.enabled && confirmed !== key}
          onClick={() => void toggle(skill)}>{skill.enabled ? "停用" : "启用"}</button>}
      </article>;
    })}</div></section>;
}
