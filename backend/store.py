import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from backend.database import insert_messages, migrate, now
from backend.events import WorkflowEvent
from backend.resources import index_results
from backend.run_records import close_attempts, encode, project_event, read_runs
from backend.schemas import Task


class Store:
    def __init__(self, root: Path):
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.path = root / "microsyn.sqlite3"
        self.reports = root / "reports"
        self.reports.mkdir(exist_ok=True)
        with closing(self._open()) as conn, conn:
            conn.execute("PRAGMA journal_mode=WAL")
            migrate(conn, root)

    def _open(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @contextmanager
    def connect(self, write=False):
        with closing(self._open()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn

    def create_project(self, name, description):
        stamp = now()
        project = dict(project_id=uuid4().hex, name=name, description=description, created_at=stamp, updated_at=stamp)
        with self.connect(True) as conn:
            conn.execute("INSERT INTO projects VALUES (:project_id,:name,:description,:created_at,:updated_at)", project)
        return project

    def projects(self):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC,project_id")]

    def get_project(self, project_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
            return dict(row) if row else None

    def create_session(self, project_id="default", title="新建研究会话"):
        stamp = now()
        session = dict(session_id=uuid4().hex, project_id=project_id, title=title, created_at=stamp, updated_at=stamp)
        with self.connect(True) as conn:
            conn.execute("INSERT INTO sessions(session_id,project_id,title,created_at,updated_at) "
                         "VALUES (:session_id,:project_id,:title,:created_at,:updated_at)", session)
            conn.execute("UPDATE projects SET updated_at=? WHERE project_id=?", (stamp, project_id))
        return session

    def list_sessions(self, project_id=None):
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM sessions WHERE (? IS NULL OR project_id=?) ORDER BY updated_at DESC",
                                (project_id, project_id))
            return [dict(row) for row in rows]

    def get_session(self, session_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            return dict(row) if row else None

    def rename_session(self, session_id, title):
        with self.connect(True) as conn:
            conn.execute("UPDATE sessions SET title=?,updated_at=? WHERE session_id=?", (title, now(), session_id))
        return self.get_session(session_id)

    def note(self, session_id, content):
        message = dict(message_id=uuid4().hex, session_id=session_id, task_id=None, role="user", message_type="note",
                       content=content, created_at=now())
        with self.connect(True) as conn:
            conn.execute("INSERT INTO messages VALUES (:message_id,:session_id,:task_id,:role,:message_type,:content,:created_at)", message)
            self._touch(conn, session_id, message["created_at"])
        return message

    @staticmethod
    def _touch(conn, session_id, stamp):
        conn.execute("UPDATE sessions SET updated_at=? WHERE session_id=?", (stamp, session_id))
        conn.execute("UPDATE projects SET updated_at=? WHERE project_id=(SELECT project_id FROM sessions WHERE session_id=?)",
                     (stamp, session_id))

    def messages(self, session_id):
        with self.connect() as conn:
            return [dict(row) for row in conn.execute("SELECT * FROM messages WHERE session_id=? ORDER BY created_at,rowid",
                                                      (session_id,))]

    def conversation(self, session_id, through_task_id):
        if not through_task_id:
            return []
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT role,substr(content,1,1200) AS content FROM messages WHERE session_id=? "
                "AND message_type IN ('request','answer','clarification') AND content<>'' "
                "AND rowid<=(SELECT MAX(rowid) FROM messages WHERE session_id=? AND task_id=?) "
                "ORDER BY rowid DESC LIMIT 8", (session_id, session_id, through_task_id),
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def session_detail(self, session_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            if row:
                tasks = [self._task(r) for r in conn.execute("SELECT data,status FROM tasks WHERE session_id=? ORDER BY created_at",
                                                             (session_id,))]
                messages = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE session_id=? ORDER BY created_at,rowid",
                                                          (session_id,))]
                return {**dict(row), "tasks": tasks, "messages": messages}

    @staticmethod
    def _task(row):
        # SQL owns the state used for scheduling and all public task reads.
        return Task.model_validate_json(row["data"]).model_copy(update={"task_status": row["status"]}) if row else None

    def _read(self, conn, task_id):
        return self._task(conn.execute("SELECT data,status FROM tasks WHERE task_id=?", (task_id,)).fetchone())

    def list_tasks(self, session_id=None, status=None):
        with self.connect() as conn:
            rows = conn.execute("SELECT data,status FROM tasks WHERE (? IS NULL OR session_id=?) "
                                "AND (? IS NULL OR status=?) ORDER BY created_at DESC",
                                (session_id, session_id, status, status))
            return [self._task(row) for row in rows]

    def start(self, session_id, requirement, mode, source_task_id=None, launch=None):
        task = Task(task_id=uuid4().hex, session_id=session_id, user_requirement=requirement,
                    source_task_id=source_task_id, task_status="running", mode=mode, created_at=now())
        with self.connect(True) as conn:
            conn.execute("INSERT INTO tasks(task_id,session_id,status,data,created_at,launch) VALUES (?,?,?,?,?,?)",
                         (task.task_id, session_id, task.task_status, task.model_dump_json(), task.created_at,
                          encode(launch) if launch is not None else None))
            insert_messages(conn, task)
            conn.execute("UPDATE sessions SET title=? WHERE session_id=? AND title='新建研究会话'",
                         (" ".join(requirement.split())[:52], session_id))
            self._touch(conn, session_id, task.created_at)
        return task

    def get_task(self, task_id):
        with self.connect() as conn:
            return self._read(conn, task_id)

    def replay(self, task_id, after):
        with self.connect() as conn:
            rows = conn.execute("SELECT id,kind,data FROM events WHERE task_id=? AND id>? ORDER BY id", (task_id, after))
            return [tuple(row) for row in rows]

    @staticmethod
    def _event(conn, task_id, kind, payload, uid=None):
        return conn.execute("INSERT INTO events(task_id,kind,data,event_uid) VALUES (?,?,?,?) "
                            "ON CONFLICT(task_id,event_uid) WHERE event_uid IS NOT NULL DO NOTHING",
                            (task_id, kind, encode(payload), uid)).rowcount == 1

    def record(self, event: WorkflowEvent, agent: dict | None = None):
        payload = event.model_dump(exclude_none=True)
        with self.connect(True) as conn:
            task = self._read(conn, event.task_id)
            if not task or task.task_status != "running":
                return
            if not self._event(conn, event.task_id, event.event, payload, event.uid):
                return
            project_event(conn, event.task_id, event.event, payload)
            if agent and event.event in {"agent_started", "agent_completed", "agent_failed"}:
                step = {**agent, **payload}
                task.agent_steps.append(step)
                self._event(conn, event.task_id, "step", step)
                if event.agent_name == "master" and event.snapshot and "execution_plan" in event.snapshot:
                    task.intermediate_results["execution_plan"] = event.snapshot["execution_plan"]
            elif event.event in {"tool_started", "tool_completed", "tool_failed"}:
                task.tool_events.append(payload)
            elif event.event == "model_fallback":
                task.model_fallbacks.append(payload)
            elif event.event == "message_delta":
                self._event(conn, event.task_id, "delta", payload)
                conn.execute("UPDATE messages SET content=content || ? WHERE task_id=? AND role='assistant'",
                             (event.text or "", event.task_id))
            else:
                return
            if event.event != "message_delta":
                conn.execute("UPDATE tasks SET data=? WHERE task_id=?", (task.model_dump_json(), event.task_id))

    def finish(self, task_id, status, **updates):
        if status not in {"completed", "clarification", "cancelled", "failed"}:
            raise ValueError("Invalid terminal state")
        with self.connect(True) as conn:
            task = self._read(conn, task_id)
            if not task or task.task_status != "running":
                return task
            final = Task.model_validate({**task.model_dump(), **updates, "task_status": status, "finished_at": now()})
            detail = final.error or {"completed": "已生成报告" if final.final_report else "已生成答复",
                                     "clarification": "等待用户补充需求"}.get(status, "任务已结束")
            close_attempts(conn, task_id, "cancelled" if status == "cancelled" else "failed", final.finished_at, detail)
            conn.execute("UPDATE tasks SET status=?,data=? WHERE task_id=?", (status, final.model_dump_json(), task_id))
            kind = "clarification" if status == "clarification" else "error" if final.error else "answer"
            conn.execute("UPDATE messages SET content=?,message_type=? WHERE task_id=? AND role='assistant'",
                         (final.reply or final.error or "", kind, task_id))
            if status in {"completed", "clarification"}:
                index_results(conn, final)
            self._touch(conn, task.session_id, final.finished_at)
            terminal = WorkflowEvent.create("terminal", task_id, "workflow", status, detail)
            self._event(conn, task_id, "terminal", {**terminal.model_dump(exclude_none=True), "error": final.error})
        return final

    def prepare_recovery(self, task_id, configuration):
        with self.connect(True) as conn:
            row = conn.execute("SELECT launch FROM tasks WHERE task_id=? AND status='running'", (task_id,)).fetchone()
            if not row or not row[0]:
                return None
            launch = json.loads(row[0])
            if launch.get("configuration") != configuration:
                return None
            stamp = now()
            close_attempts(conn, task_id, "cancelled", stamp, "服务重启，上次运行尝试已结束", pending=False)
            conn.execute("UPDATE messages SET content='' WHERE task_id=? AND role='assistant'", (task_id,))
            event = WorkflowEvent.create("task_resumed", task_id, "workflow", "running", "已恢复工作流，检查已保存的节点")
            self._event(conn, task_id, event.event, event.model_dump(exclude_none=True))
            return launch

    def runtime(self, task_id):
        with self.connect() as conn:
            task = self._read(conn, task_id)
            if not task:
                return None
            return dict(task=task, runs=read_runs(conn, task_id),
                        cursor=conn.execute("SELECT COALESCE(MAX(id),0) FROM events WHERE task_id=?", (task_id,)).fetchone()[0],
                        messages=[dict(r) for r in conn.execute("SELECT * FROM messages WHERE task_id=? ORDER BY rowid", (task_id,))],
                        artifacts=[dict(r) for r in conn.execute("SELECT * FROM artifacts WHERE task_id=? ORDER BY rowid", (task_id,))])

    def artifacts(self, task_id=None):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM artifacts WHERE (? IS NULL OR task_id=?) ORDER BY created_at DESC,rowid",
                                                  (task_id, task_id))]

    def artifact(self, artifact_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM artifacts WHERE artifact_id=?", (artifact_id,)).fetchone()
            if row:
                task = self._read(conn, row["task_id"])
                if row["kind"] == "research_file":
                    content = next(item for item in task.intermediate_results["research"]["files"] if item["file_id"] == artifact_id)
                    return {**dict(row), "content": content}
                content = task.final_report if row["kind"] == "report" else task.intermediate_results[row["kind"]]
                return {**dict(row), "content": content}

    def strains(self):
        with self.connect() as conn:
            return [json.loads(row[0]) for row in conn.execute("SELECT data FROM strains ORDER BY strain_id")]

    def papers(self, curated_only=False):
        with self.connect() as conn:
            return [json.loads(row[0]) for row in conn.execute("SELECT data FROM literature WHERE curated>=? ORDER BY curated DESC,rowid",
                                                               (int(curated_only),))]
