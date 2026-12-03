import { useEffect, useState } from "react";
import { Download, Upload } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "@/lib/api";

export interface RunFile {
  file_id: string; logical_path: string; version: number; sha256: string; run_id: string | null;
  media_type: string; source: string; size: number;
  created_at?: string;
}
interface FileTree { directories: { group: string; name: string; count: number }[]; published: string[] }
type Preview = { kind: "csv"; rows: string[][]; truncated: boolean }
  | { kind: "text" | "markdown"; text: string; truncated: boolean };

export function ResearchFiles({ projectId, taskId, status, organized = false }: {
  projectId: string; taskId: string; status: string; organized?: boolean;
}) {
  const route = "/projects/" + projectId + "/runs/" + taskId;
  const [files, setFiles] = useState<RunFile[]>([]);
  const [selected, setSelected] = useState<string>();
  const [tree, setTree] = useState<FileTree>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [term, setTerm] = useState("");
  const [category, setCategory] = useState("");
  const [refresh, setRefresh] = useState(0);
  const file = files.find(item => item.file_id === selected);
  useEffect(() => {
    const abort = new AbortController();
    const fail = (e: Error) => { if (!abort.signal.aborted) setError(e.message); };
    if (organized) api<FileTree>(route + "/file-tree", { signal: abort.signal }).then(setTree).catch(fail);
    if (!organized || term || category) api<RunFile[]>(route + "/files", { signal: abort.signal }).then(setFiles).catch(fail);
    return () => abort.abort();
  }, [route, status, organized, refresh, term, category]);
  async function loadFolder(folder: string) {
    try {
      const rows = await api<RunFile[]>(route + "/files?directory=" + encodeURIComponent(folder));
      setFiles(old => [...old.filter(row => !row.logical_path.startsWith(folder + "/")), ...rows]);
    } catch (e) { setError((e as Error).message); }
  }
  async function upload(input: File) {
    setBusy(true);
    setError("");
    try {
      const added = await api<RunFile>(route + "/files?name=" + encodeURIComponent(input.name), {
        method: "POST", body: input, headers: { "Content-Type": "application/octet-stream" },
      });
      setFiles(old => old.some(row => row.file_id === added.file_id) ? old : [...old, added]);
      setRefresh(n => n + 1); setSelected(added.file_id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  function typeOf(row: RunFile) {
    if (row.media_type.startsWith("image/")) return "figure";
    if (["text/csv", "text/tab-separated-values", "application/json"].includes(row.media_type)) return "data";
    if (/\.(py|r|sql)$/i.test(row.logical_path)) return "code";
    return "document";
  }
  const groups: Record<string, string> = { inputs: "输入", work: "过程", deliverables: "交付" };
  const directories = organized ? tree?.directories ?? [] :
    [...new Set(files.map(row => row.logical_path.split("/")[0]))].map(name => ({ group: "", name, count: 0 }));
  return <section className="research-files" aria-label="科研文件">
    <div className="report-actions">
      <label className="file-upload"><Upload size={15}/>上传文件<input aria-label="上传科研文件" type="file" disabled={busy}
        accept=".md,.txt,.csv,.tsv,.json,.png,.jpg,.jpeg,.svg,.pdf,.py,.r,.sql" onChange={e => {
          const input = e.target.files?.[0]; if (input) void upload(input); e.target.value = "";
        }}/></label>
      <a href={"/api" + route + "/manifest"} download="manifest.json">清单</a>
      <a href={"/api" + route + "/bundle"} download><Download size={15}/>下载任务 ZIP</a>
      {organized && <button className="text-button" onClick={() => {
        setRefresh(n => n + 1);
        for (const folder of new Set(files.map(row => row.logical_path.split("/")[0]))) void loadFolder(folder);
      }}>刷新文件</button>}
    </div>
    {organized && <div className="science-controls"><label>查找文件<input value={term} onChange={e => setTerm(e.target.value)}/></label>
      <label>文件类型<select value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">全部类型</option><option value="document">文档</option><option value="data">数据</option>
        <option value="figure">图表</option><option value="code">代码</option>
      </select></label></div>}
    {error && <p className="error-text" role="alert">{error}</p>}
    {directories.map(({ name: folder, group, count }) => <details key={group + "/" + folder} open={!organized || !!term || !!category || undefined}
      onToggle={e => { if (organized && e.currentTarget.open && !term && !category) void loadFolder(folder); }} className="file-tree">
      <summary>{group && groups[group] + " · "}{folder}/{organized && " · " + count}</summary>
      {files.filter(row => row.logical_path.startsWith(folder + "/")
        && (!term || row.logical_path.toLowerCase().includes(term.toLowerCase())) && (!category || typeOf(row) === category)
        && (!organized || group === "inputs" || (group === "deliverables") === (tree?.published.includes(row.file_id) ?? false)))
        .map(row => <div key={row.file_id}>
        <button className="text-button" aria-pressed={selected === row.file_id}
          onClick={() => setSelected(row.file_id)}>
          {row.logical_path.split("/")[1]} · v{row.version}</button>
        {organized && <small>{row.size} B {row.created_at && " · " + new Date(row.created_at).toLocaleString("zh-CN")}</small>}
        <a download href={"/api" + route + "/files/" + row.file_id} aria-label={"下载 " + row.logical_path}><Download size={15}/></a>
      </div>)}
    </details>)}
    {!directories.length && <p className="muted">此任务暂无文件。</p>}
    {file && <FilePreview key={file.file_id} route={route} file={file}/>}
  </section>;
}

export function FilePreview({ route, file }: { route: string; file: RunFile }) {
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState("");
  const isImage = file.media_type.startsWith("image/");
  useEffect(() => {
    if (isImage) return;
    const abort = new AbortController();
    api<Preview>(route + "/files/" + file.file_id + "/preview", { signal: abort.signal }).then(setPreview)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [route, file.file_id, file.media_type, isImage]);
  return <div className="file-preview" aria-label="文件预览">
      <small>{file.source} · {file.size} B · {file.run_id ? "AgentRun " + file.run_id : "任务输入"}</small>
      {error && <p className="error-text" role="alert">{error}</p>}
      <details><summary>SHA-256</summary><code>{file.sha256}</code></details>
      {isImage && <img src={"/api" + route + "/files/" + file.file_id + "/preview"} alt={file.logical_path}/>}
      {file.media_type === "application/pdf" && <p>PDF 文本预览</p>}
      {preview?.truncated && <small>显示文件开头部分。</small>}
      {preview?.kind === "csv" && <div className="markdown preview-table" aria-label="表格预览" tabIndex={0}><table><tbody>{preview.rows.map((row, i) =>
        <tr key={i}>{row.map((cell, j) => i === 0 ? <th key={j} scope="col">{cell}</th> : <td key={j}>{cell}</td>)}</tr>)}</tbody></table></div>}
      {preview?.kind === "text" && <pre>{preview.text}</pre>}
      {preview?.kind === "markdown" && <div className="markdown"><ReactMarkdown skipHtml disallowedElements={["img"]}
        remarkPlugins={[remarkGfm]}>{preview.text}</ReactMarkdown></div>}
    </div>;
}
