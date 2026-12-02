"""Materialize inspectable Agent and tool attempts from canonical persisted events."""
import json
from datetime import datetime
from uuid import uuid4

from backend.schemas import ExecutionPlan
from backend.agents.registry import AGENTS


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def duration(start, end):
    if not start or not end:
        return None
    return max(0, round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() * 1000))


def plan_runs(conn, task_id, plan):
    for name in AGENTS:
        if name == "master" or conn.execute(
            "SELECT 1 FROM agent_runs WHERE task_id=? AND agent_name=?", (task_id, name)
        ).fetchone():
            continue
        status = "pending" if name in plan.agents else "skipped"
        conn.execute("INSERT INTO agent_runs(run_id,task_id,agent_name,status) VALUES (?,?,?,?)",
                     (uuid4().hex, task_id, name, status))


def close_attempts(conn, task_id, status, stamp, detail, *, pending=True):
    rows = conn.execute("SELECT * FROM agent_runs WHERE task_id=? AND status IN ('running','pending')",
                        (task_id,)).fetchall()
    for row in rows:
        if row["status"] == "pending" and not pending:
            continue
        final = "skipped" if row["status"] == "pending" else status
        conn.execute("UPDATE agent_runs SET status=?,finished_at=?,duration_ms=?,detail=?,error=? WHERE run_id=?",
                     (final, stamp, duration(row["started_at"], stamp), detail,
                      detail if final in {"failed", "cancelled"} else None, row["run_id"]))
        for call in conn.execute("SELECT * FROM tool_calls WHERE run_id=? AND status='running'", (row["run_id"],)):
            conn.execute("UPDATE tool_calls SET status=?,finished_at=?,duration_ms=?,error=? WHERE call_id=?",
                         (status, stamp, duration(call["started_at"], stamp), detail, call["call_id"]))


def project_event(conn, task_id, kind, event):
    """Old events may lack attempt IDs. Pair them only within the same task and active Agent."""
    if kind not in {"agent_started", "agent_progress", "agent_completed", "agent_failed",
                    "tool_started", "tool_completed", "tool_failed"}:
        return
    name = event.get("agent_name") or event.get("agent")
    if not name:
        return
    stamp, detail = event.get("timestamp"), event.get("detail", "")
    run_id = event.get("run_id")
    if kind == "agent_started":
        run_id = run_id or uuid4().hex
        waiting = conn.execute("SELECT run_id FROM agent_runs WHERE task_id=? AND agent_name=? AND status='pending'",
                               (task_id, name)).fetchone()
        if waiting:
            conn.execute("UPDATE agent_runs SET run_id=?,status='running',started_at=?,input_snapshot=?,detail=? "
                         "WHERE run_id=?", (run_id, stamp, encode(event.get("snapshot") or {}), detail, waiting[0]))
        else:
            conn.execute("INSERT INTO agent_runs(run_id,task_id,agent_name,status,started_at,input_snapshot,detail) "
                         "VALUES (?,?,?,'running',?,?,?)", (run_id, task_id, name, stamp,
                                                           encode(event.get("snapshot") or {}), detail))
        return
    run = conn.execute("SELECT * FROM agent_runs WHERE task_id=? AND agent_name=? AND status='running' "
                       "AND (? IS NULL OR run_id=?) ORDER BY rowid DESC LIMIT 1", (task_id, name, run_id, run_id)).fetchone()
    if not run:
        return
    run_id = run["run_id"]
    if kind == "agent_progress":
        conn.execute("UPDATE agent_runs SET detail=? WHERE run_id=?", (detail, run_id))
    elif kind in {"agent_completed", "agent_failed"}:
        status = "failed" if kind == "agent_failed" else "completed"
        snapshot = event.get("snapshot") or {}
        conn.execute("UPDATE agent_runs SET status=?,output_snapshot=?,detail=?,finished_at=?,duration_ms=?,error=? "
                     "WHERE run_id=?", (status, encode(snapshot), detail, stamp, duration(run["started_at"], stamp),
                                        detail if status == "failed" else None, run_id))
        if name == "master" and snapshot.get("execution_plan"):
            plan_runs(conn, task_id, ExecutionPlan.model_validate(snapshot["execution_plan"]))
    elif kind == "tool_started":
        conn.execute("UPDATE agent_runs SET detail=? WHERE run_id=?", (detail, run_id))
        conn.execute("INSERT INTO tool_calls(call_id,run_id,tool_name,status,started_at,arguments) "
                     "VALUES (?,?,?,'running',?,?)", (event.get("call_id") or uuid4().hex, run_id, event["tool"],
                                                     stamp, encode(event.get("snapshot") or {})))
    else:
        call_id = event.get("call_id")
        call = conn.execute("SELECT * FROM tool_calls WHERE run_id=? AND tool_name=? AND status='running' "
                            "AND (? IS NULL OR call_id=?) ORDER BY rowid DESC LIMIT 1",
                            (run_id, event["tool"], call_id, call_id)).fetchone()
        if call:
            status = "failed" if kind == "tool_failed" else "completed"
            conn.execute("UPDATE tool_calls SET status=?,finished_at=?,duration_ms=?,result_summary=?,error=? "
                         "WHERE call_id=?", (status, stamp, duration(call["started_at"], stamp),
                                             encode(event.get("snapshot") or {}), detail if status == "failed" else None,
                                             call["call_id"]))


def read_runs(conn, task_id):
    runs = {}
    for row in conn.execute("SELECT * FROM agent_runs WHERE task_id=? ORDER BY rowid", (task_id,)):
        item = dict(row)
        for key in ("input_snapshot", "output_snapshot"):
            item[key] = json.loads(item[key])
        runs[item["run_id"]] = {**item, "tool_calls": []}
    for row in conn.execute("SELECT c.* FROM tool_calls c JOIN agent_runs r USING(run_id) "
                            "WHERE r.task_id=? ORDER BY c.rowid", (task_id,)):
        item = dict(row)
        for key in ("arguments", "result_summary"):
            item[key] = json.loads(item[key])
        runs[item["run_id"]]["tool_calls"].append(item)
    return list(runs.values())
