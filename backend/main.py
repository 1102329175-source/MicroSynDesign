import asyncio
import sqlite3
from contextlib import asynccontextmanager
from typing import Annotated

import aiosqlite
import httpx
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from pydantic import BaseModel

from backend import schemas
from backend.agents.registry import AGENTS
from backend.config import Settings
from backend.data_sources import AcquisitionService
from backend.database import workspace_lock
from backend.execution import ExecutionService
from backend.research_api import research_routes
from backend.research_files import ResearchFiles
from backend.research_skills import Skills
from backend.scientific_data import ScientificCatalogue
from backend.workbench_api import workbench_routes
from backend.llm.client import LLMClient
from backend.schemas import Task, TaskInput
from backend.runtime_models import SessionInput
from backend.store import Store
from backend.strain_workflow import is_strain_request
from backend.workflow import build_graph

def preview(task: Task):
    return task.model_dump(exclude={
        "final_report", "intermediate_results", "reply", "agent_steps", "tool_events", "model_fallbacks",
    })


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        with workspace_lock(settings.workspace):
            db = app.state.store = Store(settings.workspace)
            app.state.science = science = ScientificCatalogue(settings.workspace)
            science.seed()
            app.state.research_files = files = ResearchFiles(db)
            app.state.skills = Skills(db)
            async with (
                aiosqlite.connect(settings.workspace / "checkpoints.sqlite3") as conn,
                httpx.AsyncClient(timeout=settings.llm_timeout) as http,
            ):
                allowed = [(schemas.__name__, name) for name, cls in vars(schemas).items()
                           if isinstance(cls, type) and cls.__module__ == schemas.__name__ and issubclass(cls, BaseModel)]
                saver = AsyncSqliteSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=allowed))
                model = LLMClient(settings, http) if settings.mode == "model" else None
                graph = build_graph(settings, saver, model, research_context={
                    "science": science, "research_files": files, "acquisition": AcquisitionService(science, http),
                    "science_online": settings.science_online,
                })
                app.state.execution = service = ExecutionService(db, graph, settings, files)
                service.recover()
                try:
                    yield
                finally:
                    await service.close()

    app = FastAPI(title="MicroSynDesign", version="0.7.0", lifespan=lifespan)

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

    app.include_router(workbench_routes(store, require_session, require_task))
    app.include_router(research_routes())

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
            "counts": {"strains": len(store().strains()), "papers": len(store().papers()),
                       "tasks": len(tasks), "reports": sum(bool(t.final_report) for t in tasks)},
            "recent": [preview(t) for t in tasks[:6]],
            "recent_plan": recent_plan,
        }

    @app.get("/api/strains")
    async def list_strains():
        return store().strains()

    @app.get("/api/literature")
    async def list_papers():
        return store().papers()

    @app.get("/api/sessions")
    async def list_sessions(project_id: str | None = None):
        return store().list_sessions(project_id)

    @app.post("/api/sessions", status_code=201)
    async def new_session(request: SessionInput | None = None):
        request = request or SessionInput()
        if not store().get_project(request.project_id):
            raise HTTPException(404, "找不到该项目")
        return store().create_session(request.project_id, request.title)

    @app.get("/api/sessions/{session_id}")
    async def get_session(session_id: str):
        session = store().session_detail(session_id)
        if session is None:
            raise HTTPException(404, "找不到该会话")
        return session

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
        if (request.task_kind == "standard" and not request.source_task_id and not request.focus_community_id
                and is_strain_request(request.user_requirement)):
            request = request.model_copy(update={"task_kind": "strain_research"})
        if request.task_kind in {"literature_review", "strain_research"}:
            if request.source_task_id or request.focus_community_id:
                raise HTTPException(422, "科学调研以当前研究请求创建独立任务")
            source = None
        elif request.source_task_id:
            source = require_task(request.source_task_id)
            if source.session_id != session_id or source.task_status not in {"completed", "clarification"}:
                raise HTTPException(409, "追问来源必须是本会话的已完成任务或待澄清任务")
        else:
            source = next((t for t in db.list_tasks(session_id) if t.task_status in {"completed", "clarification"}), None)
        pending = None
        previous = source
        if source:
            info = source.intermediate_results
            if source.task_status == "clarification":
                pending = source
                previous = db.get_task(source.source_task_id) if source.source_task_id else None
            elif info.get("execution_plan", {}).get("route") in {"knowledge", "chat"}:
                pending = db.get_task(info["pending_task_id"]) if info.get("pending_task_id") else None
                previous = db.get_task(source.source_task_id) if source.source_task_id else None
                if not request.focus_community_id and info.get("focus_community_id"):
                    request = request.model_copy(update={"focus_community_id": info["focus_community_id"]})
        if request.focus_community_id:
            plans = previous.intermediate_results.get("plans", []) if previous else []
            if not any(plan["community_id"] == request.focus_community_id for plan in plans):
                raise HTTPException(422, "所选方案不属于来源任务")
        service = app.state.execution
        launch = {"request": request.model_dump(), "pending": pending.task_id if pending else None,
                  "conversation": db.conversation(session_id, source.task_id if source else None),
                  "configuration": service.configuration()}
        try:
            task = db.start(session_id, request.user_requirement, settings.mode, previous.task_id if previous else None, launch)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "此会话已有正在运行的任务") from exc
        service.schedule(task, launch)
        return task

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel(task_id: str):
        task = require_task(task_id)
        return app.state.execution.cancel(task_id) if task.task_status == "running" else task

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
