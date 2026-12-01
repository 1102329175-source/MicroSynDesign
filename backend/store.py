import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.events import WorkflowEvent
from backend.schemas import Task


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.path = root / "microsyn.sqlite3"
        self.reports = root / "reports"
        self.reports.mkdir(exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY, title TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions,
                    status TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_run_per_session
                    ON tasks (session_id) WHERE status = 'running';
                CREATE INDEX IF NOT EXISTS session_tasks ON tasks (session_id, created_at);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks,
                    kind TEXT NOT NULL, data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS task_events ON events (task_id, id);
            """)
        for task in self.list_tasks(status="running"):
            self.finish(task.task_id, "failed", error="上一次服务退出，任务已停止。可在会话中重新提交。")

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def create_session(self):
        session = {"session_id": uuid4().hex, "title": "新建研究会话", "created_at": now()}
        with self.connect() as conn:
            conn.execute("INSERT INTO sessions VALUES (:session_id, :title, :created_at)", session)
        return session

    def list_sessions(self):
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT sessions.*, COALESCE(MAX(tasks.created_at), sessions.created_at) AS updated_at
                FROM sessions LEFT JOIN tasks USING(session_id)
                GROUP BY sessions.session_id ORDER BY updated_at DESC
            """)
            return [dict(row) for row in rows]

    def get_session(self, session_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            return dict(row) if row else None

    def list_tasks(self, session_id=None, status=None):
        with self.connect() as conn:
            rows = conn.execute("""
                SELECT data FROM tasks
                WHERE (? IS NULL OR session_id=?) AND (? IS NULL OR status=?)
                ORDER BY created_at DESC
            """, (session_id, session_id, status, status))
            return [Task.model_validate_json(row["data"]) for row in rows]

    def start(self, session_id, requirement, mode, source_task_id=None):
        task = Task(
            task_id=uuid4().hex, session_id=session_id, user_requirement=requirement,
            source_task_id=source_task_id,
            task_status="running", mode=mode, created_at=now(),
        )
        with self.connect() as conn:
            conn.execute("INSERT INTO tasks VALUES (?,?,?,?,?)", (
                task.task_id, session_id, task.task_status, task.model_dump_json(), task.created_at,
            ))
            conn.execute(
                "UPDATE sessions SET title=? WHERE session_id=? AND title='新建研究会话'",
                (" ".join(requirement.split())[:52], session_id),
            )
        return task

    def get_task(self, task_id):
        with self.connect() as conn:
            row = conn.execute("SELECT data FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            return Task.model_validate_json(row["data"]) if row else None

    def replay(self, task_id, after):
        with self.connect() as conn:
            records = conn.execute(
                "SELECT id, kind, data FROM events WHERE task_id=? AND id>? ORDER BY id", (task_id, after),
            )
            return [(row["id"], row["kind"], row["data"]) for row in records]

    @staticmethod
    def _event(conn, task_id, kind, payload):
        conn.execute(
            "INSERT INTO events (task_id, kind, data) VALUES (?,?,?)",
            (task_id, kind, json.dumps(payload, ensure_ascii=False)),
        )

    def record(self, event: WorkflowEvent, agent: dict | None = None):
        task = self.get_task(event.task_id)
        if not task or task.task_status != "running":
            return
        payload = event.model_dump(exclude_none=True)
        with self.connect() as conn:
            self._event(conn, event.task_id, event.event, payload)
            if agent and event.event in {"agent_started", "agent_completed", "agent_failed"}:
                step = {**agent, **payload}
                task.agent_steps.append(step)
                self._event(conn, event.task_id, "step", step)
            elif event.event in {"tool_started", "tool_completed", "tool_failed"}:
                task.tool_events.append(payload)
            elif event.event == "model_fallback":
                task.model_fallbacks.append(payload)
            elif event.event == "message_delta":
                self._event(conn, event.task_id, "delta", payload)
            if event.event in {
                "agent_started", "agent_completed", "agent_failed", "tool_started",
                "tool_completed", "tool_failed", "model_fallback",
            }:
                conn.execute("UPDATE tasks SET data=? WHERE task_id=?", (task.model_dump_json(), event.task_id))

    def finish(self, task_id, status, **updates):
        task = self.get_task(task_id)
        if not task or task.task_status != "running":
            return task
        final = Task.model_validate({
            **task.model_dump(), **updates, "task_status": status, "finished_at": now(),
        })
        with self.connect() as conn:
            conn.execute("UPDATE tasks SET status=?, data=? WHERE task_id=?", (
                status, final.model_dump_json(), task_id,
            ))
            detail = final.error or {
                "completed": "已生成报告" if final.final_report else "已生成答复",
                "clarification": "等待用户补充需求",
            }.get(status, "任务已结束")
            terminal = WorkflowEvent.create("terminal", task_id, "workflow", status, detail)
            self._event(conn, task_id, "terminal", {**terminal.model_dump(exclude_none=True), "error": final.error})
        return final
