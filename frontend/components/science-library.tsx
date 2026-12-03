import { useEffect, useState } from "react";
import { api, post } from "@/lib/api";

interface Source { source_id: string; name: string; url: string; terms_url: string; licence: string; scope: string }
interface Dataset {
  dataset_id: string; version: string; title: string; sha256: string; acquired_on: string;
  transformation: string; records: number; source: Source;
  domains: string[];
}
interface ScientificRecord {
  record_id: string; name: string; entity: keyof typeof entities; url: string; dataset_id: string; version: string;
  accession?: string; equivalent_accession?: string; rank?: string; taxonomy_id?: string; doi?: string; pmid?: string;
  verification?: string; locator?: string; scope?: string; study_object?: string; source: Source;
  designation?: string; acquired_on?: string; domains?: string[]; ncbi_tax_id?: number;
  identifiers?: { system: string; value: string }[]; synonyms?: string[];
  record_source?: Source;
}
interface StrainDetail { identity: ScientificRecord; taxonomy: ScientificRecord | null; related: ScientificRecord[]; publications: ScientificRecord[] }
interface Ingestion { run_id: string; status: string; records: number; imported_at: string; error?: string }
const entities = { taxonomy: "分类", strain_records: "菌株身份", publications: "文献", evidence_claims: "证据",
  phenotype_evidence: "表型证据", genome_assemblies: "组装元数据", functional_annotations: "功能注释",
  metabolic_pathways: "代谢通路", biosafety_records: "生物安全来源" };
export const domainLabels: Record<string, string> = {
  probiotics: "益生菌", agriculture: "农业与植物", food_fermentation: "食品发酵",
  environment: "环境与生态", industry: "工业微生物", synthetic_communities: "合成群落",
};

export function ScienceLibrary({ strainOnly = false }: { strainOnly?: boolean }) {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [records, setRecords] = useState<ScientificRecord[]>([]);
  const [ingestions, setIngestions] = useState<Ingestion[]>([]);
  const [dataset, setDataset] = useState("");
  const [entity, setEntity] = useState(strainOnly ? "strain_records" : "");
  const [domain, setDomain] = useState("");
  const [source, setSource] = useState("");
  const [taxonomy, setTaxonomy] = useState("");
  const [selected, setSelected] = useState<ScientificRecord>();
  const [detail, setDetail] = useState<StrainDetail>();
  const [term, setTerm] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api<Dataset[]>("/science/datasets").then(setDatasets).catch(e => setError(e.message)); }, []);
  useEffect(() => {
    const abort = new AbortController();
    const [id, version] = dataset.split("/");
    const params = new URLSearchParams({ term });
    if (entity) params.set("entity", entity);
    if (domain) params.set("domain", domain);
    if (source) params.set("source_id", source);
    if (id) { params.set("dataset_id", id); params.set("version", version); }
    api<ScientificRecord[]>("/science/records?" + params, { signal: abort.signal })
      .then(setRecords).catch(e => { if (!abort.signal.aborted) setError(e.message); });
    if (id) api<Ingestion[]>("/science/datasets/" + encodeURIComponent(id) + "/ingestions", { signal: abort.signal })
      .then(setIngestions).catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [dataset, entity, term, domain, source]);
  useEffect(() => {
    if (!selected) return;
    const abort = new AbortController();
    const ref = [selected.dataset_id, selected.version, selected.record_id].map(encodeURIComponent).join("/");
    api<StrainDetail>("/science/strains/" + ref, { signal: abort.signal }).then(setDetail)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [selected]);
  const selectedDetail = detail?.identity.record_id === selected?.record_id && detail?.identity.version === selected?.version ? detail : undefined;
  const datasetList = datasets.filter(entry => !domain || entry.domains.includes(domain));
  const sources = [...new Set(datasets.map(entry => entry.source.source_id))];
  const taxa = [...new Set(records.map(row => row.name))].sort();
  const shown = records.filter(row => !taxonomy || taxonomy === row.name);
  return <section className="view science-view">
    <div className="page-heading"><h1>{strainOnly ? "真实菌种库" : "科学数据与数据集"}</h1></div>
    {error && <p className="error-text" role="alert">{error}</p>}
    {!strainOnly && <div className="science-datasets">{datasetList.map(entry => {
      const key = [entry.dataset_id, entry.version].join("/");
      return <article className="panel science-card" key={key}>
        <h2>{entry.title}</h2><p>{entry.version} · {entry.records} 条记录 · {entry.domains.map(domain => domainLabels[domain]).join("、")}</p>
        <p>{entry.transformation}</p>
        <a href={entry.source.terms_url} target="_blank" rel="noreferrer">{entry.source.name} · {entry.source.licence}</a>
        <details><summary>版本校验</summary><code>{entry.sha256}</code></details>
        <button className="text-button" aria-pressed={dataset === key} onClick={() => { setIngestions([]); setDataset(key); }}>
          浏览此版本</button></article>;
    })}</div>}
    <div className="panel science-card">
      <div className="science-controls">
        <label>数据集<select value={dataset} onChange={e => { setIngestions([]); setDataset(e.target.value); }}>
          <option value="">全部数据集</option>{datasetList.map(entry => <option key={entry.dataset_id + entry.version}
            value={entry.dataset_id + "/" + entry.version}>{entry.title} · {entry.version}</option>)}</select></label>
        {!strainOnly && <label>记录类型<select value={entity} onChange={e => setEntity(e.target.value)}>
          <option value="">全部类型</option>{Object.entries(entities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>}
        <label>研究领域<select value={domain} onChange={e => { setDomain(e.target.value); setDataset(""); setTaxonomy(""); }}>
          <option value="">全部领域</option>{Object.entries(domainLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>来源<select value={source} onChange={e => { setSource(e.target.value); setTaxonomy(""); }}>
          <option value="">全部来源</option>{sources.map(key => <option key={key} value={key}>{key}</option>)}
        </select></label>
        {strainOnly && <label>分类名称<select value={taxonomy} onChange={e => setTaxonomy(e.target.value)}>
          <option value="">全部分类</option>{taxa.map(name => <option key={name}>{name}</option>)}
        </select></label>}
        <label>检索记录<input value={term} maxLength={120} onChange={e => setTerm(e.target.value)} placeholder="名称或来源编号"/></label>
      </div>
      {dataset && <details><summary>导入记录</summary>{ingestions.map(record =>
        <p key={record.run_id}>{record.imported_at} · {record.status} · {record.records} 条 {record.error}</p>)}</details>}
      <div className="resource-rows science-records">{shown.map(record => <article key={record.dataset_id + record.version + record.record_id}>
        {record.entity === "strain_records" ? <button className="text-button" onClick={() => setSelected(record)}>
          <strong>{record.name}{record.accession ? " · " + record.accession : ""}</strong></button>
          : <a href={record.url} target="_blank" rel="noreferrer"><strong>{record.name}</strong></a>}
        <small>{record.entity === "strain_records" ? "真实档案" : entities[record.entity]} · {record.record_id} · {record.source.name} · {record.version}</small>
        <small>{[record.accession, record.equivalent_accession, record.rank, record.taxonomy_id, record.doi,
          record.pmid && "PMID " + record.pmid, record.verification, record.locator].filter(Boolean).join(" · ")}</small>
        {record.study_object && <p>{record.study_object}。{record.scope}</p>}
      </article>)}</div>
      {!shown.length && <p className="muted">暂无符合条件的记录。</p>}
    </div>
    {selected && <aside className="panel workspace-card strain-detail" aria-label="菌株详情">
      <div className="workspace-title"><h2>{selected.name} · {selected.accession || selected.record_id}</h2>
        <button className="text-button" onClick={() => setSelected(undefined)}>关闭详情</button></div>
      {selectedDetail ? <>
        <p>真实档案 · {selectedDetail.identity.verification || "source_record"} · {selectedDetail.identity.acquired_on}</p>
        <p>{[selectedDetail.taxonomy?.name, selectedDetail.taxonomy?.ncbi_tax_id && "TaxID " + selectedDetail.taxonomy.ncbi_tax_id,
          ...(selectedDetail.taxonomy?.synonyms || [])].filter(Boolean).join(" · ")}</p>
        <p>{[selected.accession, selected.equivalent_accession, selected.designation,
          ...(selected.identifiers || []).map(id => id.system + " " + id.value)].filter(Boolean).join(" · ")}</p>
        <p><a href={selected.url} target="_blank" rel="noreferrer">{selected.source.name} · {selected.source.licence}</a></p>
        <h3>关联资料</h3>
        {[...selectedDetail.related, ...selectedDetail.publications].map(record => <p key={record.record_id}>
          {entities[record.entity]} · <a href={record.url} target="_blank" rel="noreferrer">{record.name}</a> {record.scope}
          {record.record_source && <small> · {record.record_source.name} · {record.record_source.licence}</small>}</p>)}
        {!selectedDetail.related.length && <p className="muted">本版本暂无关联组装、表型或文献记录。</p>}
      </> : <p>正在读取菌株详情…</p>}
    </aside>}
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
  const reload = () => api<Skill[]>("/research/skills?research=true").then(setSkills).catch(e => setError(e.message));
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

export function ResearchMethods() {
  const [methods, setMethods] = useState<{ method_id: string; version: string; theory: string; references: string[]; limitations: string }[]>([]);
  const [error, setError] = useState("");
  useEffect(() => { api<typeof methods>("/research/methods").then(setMethods).catch(e => setError(e.message)); }, []);
  return <div className="science-datasets">
    {error && <p className="error-text" role="alert">{error}</p>}
    {methods.map(method => <article className="panel science-card" key={method.method_id}>
      <h2>{method.method_id} · {method.version}</h2><p>{method.theory}</p><p>{method.limitations}</p>
      {method.references.map(url => <p key={url}><a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname}</a></p>)}
    </article>)}
  </div>;
}
