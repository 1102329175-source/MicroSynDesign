import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from backend.agents.registry import AGENTS
from backend.config import Settings
from backend.events import WorkflowEvent
from backend.llm.client import LLMClient
from backend.schemas import Community, DesignRequest, Intent, Interaction, LiteratureResult, Strain, Task, TaskInput
from backend.store import Store
from backend.tools.knowledge import bibliography, catalog
from backend.workflow import DesignState, build_graph

logger = logging.getLogger(__name__)


def preview(task: Task):
    return task.model_dump(exclude={
        "final_report", "intermediate_results", "reply", "agent_steps", "tool_events", "model_fallbacks",
    })


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    workers: dict[str, asyncio.Task] = {}

    @asynccontextmanager
    async def lifespan(app):
        app.state.store = Store(settings.workspace)
        async with (
            AsyncSqliteSaver.from_conn_string(str(settings.workspace / "checkpoints.sqlite3")) as saver,
            httpx.AsyncClient(timeout=settings.llm_timeout) as http,
        ):
            model = LLMClient(settings, http) if settings.mode == "model" else None
            app.state.graph = build_graph(settings, saver, model)
            try:
                yield
            finally:
                for worker in list(workers.values()):
                    worker.cancel()
                await asyncio.gather(*list(workers.values()), return_exceptions=True)

    app = FastAPI(title="MicroSynDesign", version="0.4.0", lifespan=lifespan)

    def store() -> Store:
        return app.state.store

    def require_task(task_id: str) -> Task:
        task = store().get_task(task_id)
        if not task:
            raise HTTPException(404, "找不到该任务")
        return task

    def require_session(session_id: str):
        session = store().get_session(session_id)
        if not session:
            raise HTTPException(404, "找不到该会话")
        return session

    async def run(task: Task, request: TaskInput, previous: Task | None, pending: Task | None):
        db = store()
        try:
            inputs: DesignState = {"task_id": task.task_id, "requirement": request.user_requirement}
            focus_id = request.focus_community_id
            if pending:
                context = pending.intermediate_results
                inputs["pending_request"] = DesignRequest.model_validate(context["design_request"])
                inputs["pending_requirement"] = context.get("request_context", pending.user_requirement)
                focus_id = focus_id or context.get("focus_community_id")
            if previous:
                inputs["source_task_id"] = previous.task_id
                results = previous.intermediate_results
                if results.get("intent") and results["intent"]["action"] != "knowledge":
                    inputs["previous_intent"] = Intent.model_validate(results["intent"])
                if "literature" in results:
                    inputs["previous_literature"] = LiteratureResult.model_validate(results["literature"])
                inputs["previous_strains"] = [Strain.model_validate(item) for item in results.get("strains", [])]
                if "interactions" in results:
                    inputs["previous_interactions"] = [Interaction.model_validate(item) for item in results["interactions"]]
                inputs["previous_scoring_config"] = results.get("scoring_config") or (
                    {"version": results["scoring_version"]} if results.get("scoring_version") else {}
                )
                plans = results.get("plans", [])
                plan = next(
                    (p for p in plans if p["community_id"] == focus_id),
                    plans[0] if plans else None,
                )
                inputs["focus"] = Community.model_validate(plan) if plan else None
            final = {}
            async for channel, value in app.state.graph.astream(
                inputs, {"configurable": {"thread_id": task.task_id}},
                stream_mode=["custom", "values"],
            ):
                if channel == "custom":
                    event = WorkflowEvent.model_validate(value)
                    config = AGENTS.get(event.agent_name)
                    db.record(event, config.public() if config else None)
                else:
                    final = value
            keys = ("design_request", "decision_source", "agent_plan", "execution_plan", "intent", "literature", "strains", "features",
                    "candidates", "interactions", "interaction_explanation", "baseline", "comparison",
                    "plans", "evaluations", "audit", "audit_emphasis", "scoring_version",
                    "scoring_config", "sensitivity", "removal_comparison", "search_range")
            intermediate = {key: jsonable_encoder(final[key]) for key in keys if key in final}
            if final["design_request"].needs_clarification:
                focus = inputs.get("focus")
                prior = inputs.get("pending_requirement", "")
                intermediate["request_context"] = (prior + "\n" + request.user_requirement).strip()[-4800:]
                intermediate["focus_community_id"] = focus.community_id if focus else None
                db.finish(task.task_id, "clarification", intermediate_results=intermediate, reply=final["reply"])
                return
            report = final.get("report")
            if report:
                path = db.reports / f"{task.task_id}.md"
                temporary = path.with_suffix(".tmp")
                temporary.write_text(report, encoding="utf-8")
                temporary.replace(path)
            db.finish(
                task.task_id, "completed", intermediate_results=intermediate,
                final_report=report, reply=final["reply"],
            )
        except asyncio.CancelledError:
            db.finish(task.task_id, "cancelled", error="任务已中断")
            raise
        except Exception:
            logger.exception("Design workflow failed for %s", task.task_id)
            db.finish(task.task_id, "failed", error="工作流执行失败。可重新提交并查看服务端日志。")

    @app.get("/api/health")
    async def health():
        return {
            "status": "ok", "mode": settings.mode, "simulation": True,
            "provider": settings.provider if settings.mode == "model" else None,
            "model": settings.model if settings.mode == "model" else None,
            "scoring_profile": settings.scoring_profile,
        }

    @app.get("/api/overview")
    async def overview():
        tasks = store().list_tasks()
        recent_plan = None
        for task in tasks:
            plans = task.intermediate_results.get("plans", [])
            if plans:
                recent_plan = {"task_id": task.task_id, "plan": plans[0]}
                break
        return {
            "mode": settings.mode, "literature_online": settings.literature_online, "simulation": True,
            "agents": [config.public() for config in AGENTS.values()],
            "counts": {"strains": len(catalog()), "papers": len(bibliography()),
                       "tasks": len(tasks), "reports": sum(bool(t.final_report) for t in tasks)},
            "recent": [preview(t) for t in tasks[:6]],
            "recent_plan": recent_plan,
        }

    @app.get("/api/strains")
    async def list_strains():
        return catalog()

    @app.get("/api/literature")
    async def list_papers():
        return bibliography()

    @app.get("/api/sessions")
    async def list_sessions():
        return store().list_sessions()

    @app.post("/api/sessions", status_code=201)
    async def new_session():
        return store().create_session()

    @app.get("/api/sessions/{session_id}")
    async def get_session(session_id: str):
        session = require_session(session_id)
        return {**session, "tasks": list(reversed(store().list_tasks(session_id)))}

    @app.get("/api/reports")
    async def reports():
        return [preview(t) for t in store().list_tasks(status="completed") if t.final_report]

    @app.get("/api/tasks/{task_id}")
    async def get_task(task_id: str):
        return require_task(task_id)

    @app.post("/api/sessions/{session_id}/tasks", status_code=202)
    async def submit(session_id: str, request: TaskInput):
        require_session(session_id)
        db = store()
        pending = None
        if request.source_task_id:
            source = require_task(request.source_task_id)
            if source.session_id != session_id or source.task_status not in {"completed", "clarification"}:
                raise HTTPException(409, "追问来源必须是本会话的已完成任务或待澄清任务")
            pending = source if source.task_status == "clarification" else None
            previous = source if not pending else None
        else:
            history = db.list_tasks(session_id)
            pending = history[0] if history and history[0].task_status == "clarification" else None
            previous = next((
                item for item in history if item.task_status == "completed" and item.intermediate_results.get("intent")
                and item.intermediate_results["intent"]["action"] != "knowledge"
            ), None) if not pending else None
        if pending and pending.source_task_id:
            previous = require_task(pending.source_task_id)
        if request.focus_community_id:
            plans = previous.intermediate_results.get("plans", []) if previous else []
            if not any(plan["community_id"] == request.focus_community_id for plan in plans):
                raise HTTPException(422, "所选方案不属于来源任务")
        try:
            task = db.start(session_id, request.user_requirement, settings.mode, previous.task_id if previous else None)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "此会话已有正在运行的任务") from exc
        worker = asyncio.create_task(run(task, request, previous, pending))
        workers[task.task_id] = worker
        worker.add_done_callback(lambda _: workers.pop(task.task_id, None))
        return task

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel(task_id: str):
        task = require_task(task_id)
        if task.task_status == "running":
            task = store().finish(task_id, "cancelled", error="任务已中断")
            worker = workers.get(task_id)
            if worker:
                worker.cancel()
        return task

    @app.get("/api/tasks/{task_id}/report")
    async def export_report(task_id: str):
        task = require_task(task_id)
        if not task.final_report:
            raise HTTPException(404, "该任务尚无报告")
        return Response(
            task.final_report, media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="MicroSynDesign-{task_id}.md"'},
        )

    @app.get("/api/tasks/{task_id}/events")
    async def stream_events(
        task_id: str, after: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[int | None, Header()] = None,
    ):
        require_task(task_id)

        async def events():
            cursor = max(after, last_event_id or 0)
            yield ": connected\n\n"
            idle = 0
            while True:
                task = store().get_task(task_id)
                for cursor, kind, payload in store().replay(task_id, cursor):
                    yield f"id: {cursor}\nevent: {kind}\ndata: {payload}\n\n"
                    if kind == "terminal":
                        return
                if task and task.task_status != "running":
                    return
                await asyncio.sleep(0.1)
                idle += 1
                if idle % 100 == 0:
                    yield ": heartbeat\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
        })

    return app


app = create_app()
