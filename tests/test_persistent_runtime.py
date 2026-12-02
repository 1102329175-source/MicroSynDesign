import asyncio
import json
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from textwrap import dedent

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.database import SCHEMA_VERSION, copy_workspace, workspace_lock
from backend.events import WorkflowEvent
from backend.execution import ExecutionService
from backend.main import create_app
from backend.schemas import Task
from backend.store import Store
from backend.tools import registry


def test_v0_upgrade_backup_restore_and_replay(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    stamp = "2026-01-01T10:00:00+00:00"
    task = Task(task_id="a"*32, session_id="s", user_requirement="存档", task_status="completed",
                mode="demo", final_report="# 历史报告", reply="已完成", created_at=stamp)
    with closing(sqlite3.connect(root / "microsyn.sqlite3")) as conn, conn:
        conn.executescript("""
            CREATE TABLE sessions(session_id TEXT PRIMARY KEY,title TEXT,created_at TEXT);
            CREATE TABLE tasks(task_id TEXT PRIMARY KEY,session_id TEXT REFERENCES sessions,status TEXT,data TEXT,created_at TEXT);
            CREATE TABLE events(id INTEGER PRIMARY KEY,task_id TEXT REFERENCES tasks,kind TEXT,data TEXT);
        """)
        conn.execute("INSERT INTO sessions VALUES ('s','旧会话',?)", (stamp,))
        conn.execute("INSERT INTO tasks VALUES (?,?,'completed',?,?)",
                     (task.task_id, "s", task.model_dump_json(exclude={"finished_at"}), stamp))
        for i, status in enumerate(("running", "completed")):
            conn.execute("INSERT INTO events VALUES (?,?,?,?)", (10+i, task.task_id, "step",
                         json.dumps(dict(agent="review", status=status, timestamp=stamp, detail="历史事件"))))
        conn.execute("INSERT INTO events VALUES (17,?,'terminal',?)", (task.task_id, json.dumps({"timestamp": stamp})))
    db = Store(root)
    backup, = (root / "backups").iterdir()
    with closing(sqlite3.connect(backup / "microsyn.sqlite3")) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    assert db.get_session("s")["project_id"] == "default"
    rt = db.runtime(task.task_id)
    assert rt["cursor"] == 17 and len(rt["messages"]) == 2
    assert rt["task"].finished_at == stamp
    assert rt["runs"][0]["status"] == "completed" and rt["runs"][0]["duration_ms"] == 0
    assert db.artifact(rt["artifacts"][0]["artifact_id"])["content"] == task.final_report
    assert [row[0] for row in db.replay(task.task_id, 10)] == [11, 17]
    assert len(Store(root).artifacts()) == 1 and len(list((root / "backups").iterdir())) == 1
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    restored = tmp_path / "restored"
    copy_workspace(backup, restored, restore=True)
    assert (restored / "reports" / (task.task_id + ".md")).read_text(encoding="utf-8") == task.final_report
    assert Store(restored).get_task(task.task_id).final_report == task.final_report
    with pytest.raises(ValueError):
        copy_workspace(backup, restored, restore=True)


def test_runtime_transactions_and_idempotence(tmp_path):
    db = Store(tmp_path)
    project = db.create_project("测试", "独立项目")
    session = db.create_session(project["project_id"])["session_id"]
    note = db.note(session, "研究笔记")
    assert note["task_id"] is None and len(db.list_tasks(session)) == 0
    task = db.start(session, "通用互补", "demo")
    other = db.create_session()["session_id"]
    with pytest.raises(sqlite3.IntegrityError), db.connect(True) as conn:
        conn.execute("UPDATE messages SET session_id=? WHERE task_id=?", (other, task.task_id))
    with pytest.raises(sqlite3.IntegrityError):
        db.start(session, "同会话重复启动", "demo")
    event = WorkflowEvent.create("message_delta", task.task_id, "review", "running", "摘要", text="片段")
    db.record(event)
    db.record(event)
    assert db.runtime(task.task_id)["messages"][-1]["content"] == "片段"
    with db.connect(True) as conn:
        conn.execute("CREATE TRIGGER fail_artifact BEFORE INSERT ON artifacts BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        db.finish(task.task_id, "completed", final_report="# 报告", reply="答复")
    assert db.get_task(task.task_id).task_status == "running"
    assert [kind for _, kind, _ in db.replay(task.task_id, 0)] == ["message_delta", "delta"]
    assert not db.artifacts(task.task_id)
    db.finish(task.task_id, "cancelled", error="已中断")
    db.finish(task.task_id, "completed", reply="迟到回复")
    db.record(event.model_copy(update={"uid": "late"}))
    assert [kind for _, kind, _ in db.replay(task.task_id, 0)].count("terminal") == 1
    assert Store(tmp_path).messages(session)[-1]["content"] == "已中断"
    with workspace_lock(tmp_path), pytest.raises(RuntimeError), workspace_lock(tmp_path):
        pass


def test_api_project_run_artifact_and_shared_resources(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as c:
        project = c.post("/api/projects", json={"name":"读书组"}).json()["project_id"]
        assert c.get("/api/projects/" + project).json()["name"] == "读书组"
        assert c.post("/api/sessions", json={"project_id":"absent"}).status_code == 404
        session = c.post("/api/sessions", json={"project_id":project}).json()["session_id"]
        assert c.patch("/api/sessions/"+session,json={"title":"来源可追溯"}).json()["title"] == "来源可追溯"
        assert [s["session_id"] for s in c.get("/api/sessions",params={"project_id":project}).json()] == [session]
        path = "/api/sessions/" + session
        assert c.post(path+"/messages",json={"content":"单独笔记"}).json()["task_id"] is None
        for _ in range(2):
            task_id = c.post(path+"/tasks",json={"user_requirement":"土壤养分转化，三个成员"}).json()["task_id"]
            base = "/api/tasks/"+task_id
            frames = c.get(base+"/events").text
            ids = [int(s[4:]) for s in frames.splitlines() if s.startswith("id: ")]
            rt = c.get(base+"/runtime").json()
            assert ids == sorted(set(ids)) and rt["cursor"] == ids[-1]
            assert c.get(base+"/agents").json() == rt["runs"]
            assert len(rt["runs"]) == 7 and all(r["status"] == "completed" and r["duration_ms"] >= 0 for r in rt["runs"])
            assert rt["task"]["reply"] == rt["messages"][-1]["content"]
            run_ids = {r["run_id"] for r in rt["runs"]}
            assert len(run_ids) == 7 and all(a["run_id"] in run_ids for a in rt["artifacts"])
            assert {a["kind"] for a in rt["artifacts"]} == {"execution_plan","baseline","audit","literature","strains","interactions","plans","report"}
            assert {a["run_id"] for a in rt["artifacts"]} == run_ids
            for a in rt["artifacts"]:
                assert c.get("/api/artifacts/"+a["artifact_id"]).json()["content"]
            assert rt["runs"][0]["output_snapshot"]["execution_plan"]["route"] == "design"
            by_name = {run["agent_name"]: run for run in rt["runs"]}
            assert by_name["review"]["input_snapshot"]["evidence_ids"] == by_name["literature"]["output_snapshot"]["evidence_ids"]
            for r in rt["runs"]:
                assert all(t["run_id"] == r["run_id"] and t["status"] == "completed" and t["result_summary"] for t in r["tool_calls"])
        assert len(c.get(path+"/messages").json()) == 5
        with c.app.state.store.connect() as conn:
            for resource, links, key in [("strains","task_strains","strain_id"),("literature","task_literature","paper_id")]:
                rows = conn.execute(f"SELECT {key},COUNT(*) FROM {links} GROUP BY {key}").fetchall()
                assert rows and all(row[1] == 2 for row in rows)
                assert all(conn.execute(f"SELECT COUNT(*) FROM {resource} WHERE {key}=?", (row[0],)).fetchone()[0] == 1 for row in rows)
            assert conn.execute("SELECT COUNT(*) FROM communities").fetchone()[0] == 6


def test_server_restart_continues_checkpoint_and_partial_attempts(tmp_path, monkeypatch):
    entered = threading.Event()
    async def interrupted(*args):
        entered.set()
        await asyncio.Event().wait()

    settings = Settings(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(registry, "search_literature", interrupted)
        with TestClient(create_app(settings)) as c:
            session = c.post("/api/sessions").json()["session_id"]
            tid = c.post("/api/sessions/"+session+"/tasks",json={"user_requirement":"土壤养分转化，三个成员"}).json()["task_id"]
            assert entered.wait(8)
            base = "/api/tasks/"+tid
            for _ in range(100):
                rt = c.get(base+"/runtime").json()
                if any(r["agent_name"] == "literature" and r["tool_calls"] for r in rt["runs"]): break
                time.sleep(0.02)
            assert rt["task"]["task_status"] == "running"
            cursor = rt["cursor"]
    assert Store(tmp_path).get_task(tid).task_status == "running"
    with TestClient(create_app(settings)) as c:
        stream = c.get(base+"/events",headers={"Last-Event-ID":str(cursor)}).text
        assert "event: task_resumed" in stream and stream.count("event: terminal") == 1
        rt = c.get(base+"/runtime").json()
        assert rt["task"]["task_status"] == "completed" and len(rt["messages"]) == 2
        assert [r["status"] for r in rt["runs"] if r["agent_name"] == "master"] == ["completed"]
        attempts = [r for r in rt["runs"] if r["agent_name"] == "literature"]
        assert [r["status"] for r in attempts] == ["cancelled","completed"]
        assert [r["tool_calls"][0]["status"] for r in attempts] == ["cancelled","completed"]
        assert len(rt["artifacts"]) == 8 and c.get(base+"/report").text == rt["task"]["final_report"]


def test_restart_publishes_finished_graph_without_running_nodes_again(tmp_path, monkeypatch):
    reached = threading.Event()
    settings = Settings(tmp_path)
    with monkeypatch.context() as patch:
        # Simulate exit after the final graph checkpoint, before the business transaction.
        patch.setattr(ExecutionService, "complete", lambda *args: reached.set())
        with TestClient(create_app(settings)) as c:
            session = c.post("/api/sessions").json()["session_id"]
            tid = c.post(f"/api/sessions/{session}/tasks", json={"user_requirement": "通用互补，三个成员"}).json()["task_id"]
            assert reached.wait(10)
            partial = c.get(f"/api/tasks/{tid}/runtime").json()
            assert partial["task"]["task_status"] == "running" and not partial["artifacts"]
    with TestClient(create_app(settings)) as c:
        c.get(f"/api/tasks/{tid}/events")
        after = c.get(f"/api/tasks/{tid}/runtime").json()
        assert after["task"]["task_status"] == "completed"
        assert after["runs"] == partial["runs"] and len(after["artifacts"]) == 8
        assert len(after["messages"]) == 2 and after["messages"][1]["content"] == after["task"]["reply"]


def test_restart_before_first_checkpoint_or_with_incompatible_configuration(tmp_path):
    settings = Settings(tmp_path)
    db = Store(tmp_path)
    request = {"user_requirement": "土壤养分转化，三个成员"}
    config = ExecutionService(db, None, settings).configuration()
    def pending(configuration):
        session = db.create_session()["session_id"]
        return db.start(session, request["user_requirement"], "demo", launch={"request":request,"configuration":configuration})
    good = pending(config)
    mismatch = pending({**config, "profile": "missing-version"})
    with TestClient(create_app(settings)) as c:
        c.get(f"/api/tasks/{good.task_id}/events")
        assert db.get_task(good.task_id).task_status == "completed"
        assert db.get_task(mismatch.task_id).task_status == "failed"
        assert [kind for _,kind,_ in db.replay(mismatch.task_id,0)] == ["terminal"]


def test_abrupt_worker_process_exit_releases_lock_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("MICRO_LITERATURE_ONLINE", "false")
    monkeypatch.setenv("MICRO_SCORING_PROFILE", "simulation-v1")
    # Exit inside the serving process, bypassing ASGI shutdown and SQLite cleanup.
    worker = dedent("""
        import asyncio, os, sys, time
        from pathlib import Path
        from fastapi.testclient import TestClient
        from backend.config import Settings
        from backend.main import create_app
        from backend.tools import registry
        async def waiting(*args):
            await asyncio.Event().wait()
        registry.search_literature = waiting
        with TestClient(create_app(Settings(Path(sys.argv[1])))) as c:
            sid = c.post("/api/sessions").json()["session_id"]
            tid = c.post(f"/api/sessions/{sid}/tasks", json={"user_requirement":"土壤，三个成员"}).json()["task_id"]
            for _ in range(200):
                rt = c.get(f"/api/tasks/{tid}/runtime").json()
                if any(r["agent_name"] == "literature" and r["tool_calls"] for r in rt["runs"]):
                    os._exit(17)
                time.sleep(0.02)
    """)
    proc = subprocess.run([sys.executable, "-c", worker, str(tmp_path)], timeout=35,
                          cwd=Path(__file__).resolve().parents[1])
    assert proc.returncode == 17
    db = Store(tmp_path)
    task, = db.list_tasks(status="running")
    with TestClient(create_app(Settings(tmp_path))) as c:
        sse = c.get(f"/api/tasks/{task.task_id}/events").text
        assert sse.count("event: terminal") == 1 and "event: task_resumed" in sse
        rt = db.runtime(task.task_id)
        assert rt["task"].task_status == "completed" and len(rt["artifacts"]) == 8
        assert sum(r["agent_name"] == "master" for r in rt["runs"]) == 1
