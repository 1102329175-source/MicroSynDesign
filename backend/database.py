"""SQLite schema migration, consistent backups and single-worker workspace ownership."""
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend.resources import index_results, seed_catalog
from backend.schemas import ExecutionPlan, Task

SCHEMA_VERSION = 3
DATABASES = ("microsyn.sqlite3", "checkpoints.sqlite3", "science.sqlite3")


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def workspace_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".runtime.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("工作区已被另一个本地服务占用") from exc
        yield  # Closing the descriptor releases the OS lock, including after a crash.


def copy_workspace(source: Path, destination: Path, *, restore=False):
    """Publish a new directory only after every SQLite backup has passed integrity checks."""
    source, destination = source.resolve(), destination.resolve()
    if destination.exists() or not (source / DATABASES[0]).is_file():
        raise ValueError("需要已有业务库和一个尚不存在的目标目录")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as scratch:
        staging = Path(scratch) / "snapshot"
        staging.mkdir()
        for name in DATABASES:
            original = source / name
            if original.is_file():
                with (closing(sqlite3.connect(original.as_uri() + "?mode=ro", uri=True)) as src,
                      closing(sqlite3.connect(staging / name)) as dst):
                    src.backup(dst)
                    if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or dst.execute("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("备份完整性校验失败")
        if restore:
            reports = staging / "reports"
            reports.mkdir()
            with closing(sqlite3.connect(staging / DATABASES[0])) as conn:
                for task_id, report in conn.execute("SELECT task_id,json_extract(data,'$.final_report') FROM tasks"):
                    if report and len(task_id) == 32 and all(c in "0123456789abcdef" for c in task_id):
                        (reports / f"{task_id}.md").write_text(report, encoding="utf-8")
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                file_tasks = (conn.execute("SELECT DISTINCT task_id FROM research_files").fetchall()
                              if version in {2, SCHEMA_VERSION} else [])
            if file_tasks:
                from backend.research_files import ResearchFiles
                from backend.store import Store

                files = ResearchFiles(Store(staging))
                for (task_id,) in file_tasks:
                    files.refresh(task_id)
        staging.rename(destination)


def insert_messages(conn, task, end=None):
    identity = (task.session_id, task.task_id)
    conn.execute("INSERT INTO messages VALUES (?,?,?,'user','request',?,?)",
                 (task.task_id + "-user", *identity, task.user_requirement, task.created_at))
    kind = "clarification" if task.task_status == "clarification" else "error" if task.error else "answer"
    conn.execute("INSERT INTO messages VALUES (?,?,?,'assistant',?,?,?)",
                 (task.task_id + "-assistant", *identity, kind, task.reply or task.error or "", end or task.created_at))


def migrate(conn, root):
    conn.execute("BEGIN IMMEDIATE")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == SCHEMA_VERSION:
        return
    if version not in {0, 1, 2}:
        raise ValueError(f"不支持该工作区的数据库版本 {version}")
    if version == 2:
        copy_workspace(root, root / "backups" / ("before-v3-" + uuid4().hex))
    else:
        migrate_v2(conn, root, version)
    conn.execute("""CREATE TABLE project_datasets (
        dataset_id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects,
        name TEXT NOT NULL, version INTEGER NOT NULL, media_type TEXT NOT NULL, sha256 TEXT NOT NULL,
        created_at TEXT NOT NULL, quality TEXT NOT NULL, content BLOB NOT NULL,
        UNIQUE(project_id,name,version)
    )""")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("工作区外键检查失败")
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def migrate_v2(conn, root, version):
    if version == 1:
        copy_workspace(root, root / "backups" / ("before-v2-" + uuid4().hex))
    else:
        migrate_v1(conn, root)
    conn.execute("ALTER TABLE artifacts RENAME TO artifacts_v1")
    conn.execute("""CREATE TABLE artifacts (
        artifact_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks,
        run_id TEXT REFERENCES agent_runs, kind TEXT NOT NULL, name TEXT NOT NULL,
        path TEXT NOT NULL, created_at TEXT NOT NULL
    )""")
    conn.execute("INSERT INTO artifacts SELECT * FROM artifacts_v1")
    conn.execute("DROP TABLE artifacts_v1")
    conn.execute("CREATE INDEX artifact_runs ON artifacts(run_id)")
    conn.execute("CREATE INDEX task_artifacts ON artifacts(task_id)")
    conn.execute("""CREATE TABLE research_files (
        file_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks, run_id TEXT,
        logical_path TEXT NOT NULL, version INTEGER NOT NULL, sha256 TEXT NOT NULL,
        media_type TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL, content BLOB NOT NULL,
        UNIQUE(task_id,logical_path,version)
    )""")
    conn.execute("""CREATE TABLE research_skills (
        name TEXT NOT NULL, version TEXT NOT NULL, data TEXT NOT NULL,
        enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), PRIMARY KEY(name,version)
    )""")
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("工作区外键检查失败")


def migrate_v1(conn, root):
    from backend.run_records import close_attempts, plan_runs, project_event

    legacy = conn.execute("SELECT 1 FROM sqlite_master WHERE name='tasks'").fetchone()
    if legacy:
        # Keep both stores before the first DDL or legacy-data write.
        copy_workspace(root, root / "backups" / ("before-v1-" + uuid4().hex))
    schema = Path(__file__).with_name("database_schema.sql").read_text(encoding="utf-8")
    statement = ""
    for line in schema.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            conn.execute(statement)
            statement = ""
    stamp = now()
    conn.execute("INSERT INTO projects VALUES ('default','默认研究项目','',?,?)", (stamp, stamp))
    conn.execute("UPDATE sessions SET project_id='default',updated_at=COALESCE("
                 "(SELECT MAX(created_at) FROM tasks WHERE tasks.session_id=sessions.session_id),created_at)")
    seed_catalog(conn)
    for row in conn.execute("SELECT data,status FROM tasks ORDER BY created_at"):
        task = Task.model_validate_json(row["data"]).model_copy(update={"task_status": row["status"]})
        end = task.finished_at
        canonical_agents = conn.execute("SELECT 1 FROM events WHERE task_id=? AND kind='agent_started' LIMIT 1",
                                        (task.task_id,)).fetchone()
        for record in conn.execute("SELECT kind,data FROM events WHERE task_id=? ORDER BY id", (task.task_id,)):
            kind, payload = record["kind"], json.loads(record["data"])
            if kind == "terminal":
                end = end or payload.get("timestamp")
            if kind == "step" and not canonical_agents:
                kind = {"running": "agent_started", "completed": "agent_completed",
                        "failed": "agent_failed"}.get(payload.get("status"), "step")
            project_event(conn, task.task_id, kind, payload)
        insert_messages(conn, task, end)
        if end and task.finished_at is None and task.task_status != "running":
            conn.execute("UPDATE tasks SET data=json_set(data,'$.finished_at',?) WHERE task_id=?", (end, task.task_id))
            task = task.model_copy(update={"finished_at": end})
        if task.task_status != "running":
            if task.intermediate_results.get("execution_plan"):
                plan_runs(conn, task.task_id, ExecutionPlan.model_validate(task.intermediate_results["execution_plan"]))
            close_attempts(conn, task.task_id, "cancelled" if task.task_status == "cancelled" else "failed",
                           end, "历史运行已结束")
        if task.task_status in {"completed", "clarification"}:
            index_results(conn, task)
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("历史库外键检查失败")
