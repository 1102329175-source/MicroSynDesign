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
from backend.run_records import close_attempts, plan_runs, project_event
from backend.schemas import ExecutionPlan, Task

SCHEMA_VERSION = 1
DATABASES = ("microsyn.sqlite3", "checkpoints.sqlite3")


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
    if version != 0:
        raise ValueError(f"不支持该工作区的数据库版本 {version}")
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
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
