"""Shared catalog identities and links to the immutable result of a task."""
from backend.schemas import Paper, Strain
from backend.tools.knowledge import bibliography, catalog


def paper_id(paper):
    return "doi:" + paper.doi.strip().casefold() if paper.doi.strip() else paper.url


def seed_catalog(conn):
    for strain in catalog():
        conn.execute("INSERT INTO strains VALUES (?,1,?) ON CONFLICT(strain_id) DO UPDATE SET data=excluded.data",
                     (strain.strain_id, strain.model_dump_json()))
    for paper in bibliography():
        conn.execute("INSERT INTO literature VALUES (?,?,1) ON CONFLICT(paper_id) DO UPDATE SET data=excluded.data,curated=1",
                     (paper_id(paper), paper.model_dump_json()))


def index_results(conn, task):
    result = task.intermediate_results
    if result.get("execution_plan", {}).get("route") == "chat":
        return
    for artifact in result.get("research", {}).get("files", []):
        file_id, run_id = artifact["file_id"], artifact["run_id"]
        row = conn.execute("""SELECT f.logical_path,s.project_id FROM research_files f
            JOIN tasks t USING(task_id) JOIN sessions s USING(session_id)
            JOIN agent_runs a ON a.run_id=f.run_id AND a.task_id=f.task_id
            WHERE f.task_id=? AND f.file_id=? AND f.run_id=?""", (task.task_id, file_id, run_id)).fetchone()
        if row is None:
            raise ValueError("Research artifact is missing its task-scoped file or producer")
        path = f"/api/projects/{row[1]}/runs/{task.task_id}/files/{file_id}"
        conn.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?,?)",
                     (file_id, task.task_id, run_id, "research_file", row[0], path, task.finished_at))
    for raw in result.get("strains", []):
        strain = Strain.model_validate(raw)
        conn.execute("INSERT OR IGNORE INTO strains VALUES (?,1,?)", (strain.strain_id, strain.model_dump_json()))
        conn.execute("INSERT INTO task_strains VALUES (?,?)", (task.task_id, strain.strain_id))
    papers = result.get("literature", {}).get("papers", [])
    for raw in papers:
        paper = Paper.model_validate(raw)
        key = paper_id(paper)
        conn.execute("INSERT OR IGNORE INTO literature VALUES (?,?,0)", (key, paper.model_dump_json()))
        conn.execute("INSERT OR IGNORE INTO task_literature VALUES (?,?)", (task.task_id, key))
    sources = {"execution_plan": ("科研执行计划", "master"), "baseline": ("等权评分基线", "prediction"),
               "audit": ("证据审核记录", "review"), "literature": ("文献证据", "literature"), "strains": ("候选菌株", "strain"),
               "interactions": ("互作网络", "interaction"), "plans": ("群落方案与评分", "optimization"),
               "report": ("设计报告", "review")}
    for kind, (label, agent) in sources.items():
        present = bool(task.final_report) if kind == "report" else result.get(kind) is not None
        if not present or (kind == "literature" and not papers):
            continue
        if kind == "plans" and result.get("removal_comparison"):
            agent = "prediction"
        producer = conn.execute("SELECT run_id FROM agent_runs WHERE task_id=? AND agent_name=? AND status='completed' "
                                "ORDER BY rowid DESC LIMIT 1", (task.task_id, agent)).fetchone()
        # Reused historical results retain the source task ID on the task snapshot.
        artifact_id = task.task_id + "-" + kind
        path = f"reports/{task.task_id}.md" if kind == "report" else f"/api/artifacts/{artifact_id}"
        conn.execute("INSERT INTO artifacts VALUES (?,?,?,?,?,?,?)",
                     (artifact_id, task.task_id, producer[0] if producer else None, kind, label, path,
                      task.finished_at or task.created_at))
