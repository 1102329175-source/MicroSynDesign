from fastapi import APIRouter, HTTPException

from backend.runtime_models import Artifact, Message, NoteInput, Project, ProjectInput, RunRecord, RuntimeSnapshot, SessionRename


def workbench_routes(store, require_session, require_task):
    router = APIRouter(prefix="/api")

    @router.get("/projects", response_model=list[Project])
    async def projects():
        return store().projects()

    @router.post("/projects", status_code=201, response_model=Project)
    async def create_project(request: ProjectInput):
        return store().create_project(request.name, request.description)

    @router.get("/projects/{project_id}", response_model=Project)
    async def project(project_id: str):
        result = store().get_project(project_id)
        if not result:
            raise HTTPException(404, "找不到该项目")
        return result

    @router.patch("/sessions/{session_id}")
    async def rename(session_id: str, request: SessionRename):
        require_session(session_id)
        return store().rename_session(session_id, request.title)

    @router.get("/sessions/{session_id}/messages", response_model=list[Message])
    async def messages(session_id: str):
        require_session(session_id)
        return store().messages(session_id)

    @router.post("/sessions/{session_id}/messages", status_code=201, response_model=Message)
    async def note(session_id: str, request: NoteInput):
        require_session(session_id)
        return store().note(session_id, request.content)

    @router.get("/tasks/{task_id}/runtime", response_model=RuntimeSnapshot)
    async def runtime(task_id: str):
        result = store().runtime(task_id)
        if result is None:
            raise HTTPException(404, "找不到该任务")
        return result

    @router.get("/tasks/{task_id}/agents", response_model=list[RunRecord])
    async def agent_runs(task_id: str):
        return (await runtime(task_id))["runs"]

    @router.get("/artifacts", response_model=list[Artifact])
    async def artifacts(task_id: str | None = None):
        if task_id:
            require_task(task_id)
        return store().artifacts(task_id)

    @router.get("/artifacts/{artifact_id}")
    async def artifact(artifact_id: str):
        result = store().artifact(artifact_id)
        if result is None:
            raise HTTPException(404, "找不到该产物")
        return result

    return router
