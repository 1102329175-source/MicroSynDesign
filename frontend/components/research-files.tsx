import { useEffect, useState } from "react";
import { Download, Upload } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "@/lib/api";

interface RunFile {
  file_id: string; logical_path: string; version: number; sha256: string; run_id: string | null;
  media_type: string; source: string; size: number;
}
type Preview = { kind: "csv"; rows: string[][]; truncated: boolean }
  | { kind: "text" | "markdown"; text: string; truncated: boolean };

export function ResearchFiles({ projectId, taskId, status }: { projectId: string; taskId: string; status: string }) {
  const route = "/projects/" + projectId + "/runs/" + taskId;
  const [files, setFiles] = useState<RunFile[]>([]);
  const [selected, setSelected] = useState<string>();
  const [preview, setPreview] = useState<Preview>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const file = files.find(item => item.file_id === selected);
  const isImage = file?.media_type.startsWith("image/");
  useEffect(() => {
    const abort = new AbortController();
    api<RunFile[]>(route + "/files", { signal: abort.signal }).then(setFiles)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [route, status]);
  useEffect(() => {
    if (!file || isImage || file.media_type === "application/pdf") return;
    const abort = new AbortController();
    api<Preview>(route + "/files/" + file.file_id + "/preview", { signal: abort.signal }).then(setPreview)
      .catch(e => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [route, file, isImage]);
  async function upload(input: File) {
    setBusy(true);
    setError("");
    try {
      const added = await api<RunFile>(route + "/files?name=" + encodeURIComponent(input.name), {
        method: "POST", body: input, headers: { "Content-Type": "application/octet-stream" },
      });
      setFiles(await api<RunFile[]>(route + "/files"));
      setPreview(undefined); setSelected(added.file_id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const folders = [...new Set(files.map(row => row.logical_path.split("/")[0]))];
  return <section className="research-files" aria-label="科研文件">
    <div className="report-actions">
      <label className="file-upload"><Upload size={15}/>上传文件<input aria-label="上传科研文件" type="file" disabled={busy}
        accept=".md,.txt,.csv,.json,.png,.jpg,.jpeg,.pdf" onChange={e => {
          const input = e.target.files?.[0]; if (input) void upload(input); e.target.value = "";
        }}/></label>
      <a href={"/api" + route + "/manifest"} download="manifest.json">清单</a>
      <a href={"/api" + route + "/bundle"} download><Download size={15}/>下载任务 ZIP</a>
    </div>
    {error && <p className="error-text" role="alert">{error}</p>}
    {folders.map(folder => <details key={folder} open className="file-tree"><summary>{folder}/</summary>
      {files.filter(row => row.logical_path.startsWith(folder + "/")).map(row => <div key={row.file_id}>
        <button className="text-button" aria-pressed={selected === row.file_id}
          onClick={() => { if (selected !== row.file_id) { setError(""); setPreview(undefined); setSelected(row.file_id); } }}>
          {row.logical_path.split("/")[1]} · v{row.version}</button>
        <a download href={"/api" + route + "/files/" + row.file_id} aria-label={"下载 " + row.logical_path}><Download size={15}/></a>
      </div>)}
    </details>)}
    {!files.length && <p className="muted">此任务暂无文件。</p>}
    {file && <div className="file-preview" aria-label="文件预览">
      <small>{file.source} · {file.size} B · {file.run_id ? "AgentRun " + file.run_id : "任务输入"}</small>
      <details><summary>SHA-256</summary><code>{file.sha256}</code></details>
      {isImage && <img src={"/api" + route + "/files/" + file.file_id + "/preview"} alt={file.logical_path}/>}
      {file.media_type === "application/pdf" && <p>PDF 可下载查看。</p>}
      {preview?.truncated && <small>显示文件开头部分。</small>}
      {preview?.kind === "csv" && <div className="markdown"><table><tbody>{preview.rows.map((row, i) =>
        <tr key={i}>{row.map((cell, j) => i === 0 ? <th key={j} scope="col">{cell}</th> : <td key={j}>{cell}</td>)}</tr>)}</tbody></table></div>}
      {preview?.kind === "text" && <pre>{preview.text}</pre>}
      {preview?.kind === "markdown" && <div className="markdown"><ReactMarkdown skipHtml disallowedElements={["img"]}
        remarkPlugins={[remarkGfm]}>{preview.text}</ReactMarkdown></div>}
    </div>}
  </section>;
}
