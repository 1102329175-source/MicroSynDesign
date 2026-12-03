from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.research_files import FilePolicyError, MAX_FILE, csv_rows
from backend.scientific_data import Entity, Identifier
from backend.research_methods import METHODS


class SkillImport(BaseModel):
    content: str = Field(min_length=1, max_length=16000)


class SkillActivation(BaseModel):
    enabled: bool
    confirmed: bool = False


def research_routes():
    router = APIRouter(prefix="/api")

    @router.get("/research/methods")
    def methods():
        return list(METHODS.values())

    @router.get("/research/skills")
    def skills(request: Request):
        return request.app.state.skills.list()

    @router.post("/research/skills", status_code=201)
    def import_skill(request: Request, payload: SkillImport):
        try:
            return request.app.state.skills.ingest(payload.content)
        except (ValueError, RecursionError) as error:
            raise HTTPException(422, str(error).splitlines()[0]) from error

    @router.patch("/research/skills/{name}/{version}")
    def activate_skill(request: Request, name: str, version: str, payload: SkillActivation):
        if payload.enabled and not payload.confirmed:
            raise HTTPException(422, "请先审阅并确认此 Skill")
        try:
            return request.app.state.skills.activate(name, version, payload.enabled)
        except KeyError as error:
            raise HTTPException(404, "找不到导入的 Skill") from error

    @router.get("/science/datasets")
    def datasets(request: Request):
        return request.app.state.science.datasets()

    @router.get("/science/datasets/{dataset_id}/ingestions")
    def ingestions(request: Request, dataset_id: Identifier):
        return request.app.state.science.ingestion_runs(dataset_id)

    @router.get("/science/records")
    def records(request: Request, entity: Entity | None = None, dataset_id: Identifier | None = None,
                version: Identifier | None = None, term: str = Query("", max_length=120),
                limit: int = Query(50, ge=1, le=200)):
        return request.app.state.science.query(entity, dataset_id, version, term, limit)

    def scope(request, project_id, task_id):
        files = request.app.state.research_files
        try:
            files.project_id(task_id, project_id)
        except KeyError as error:
            raise HTTPException(404, "找不到此项目中的任务") from error
        return files

    prefix = "/projects/{project_id}/runs/{task_id}"

    @router.get(prefix + "/files")
    def list_files(request: Request, project_id: str, task_id: str):
        return scope(request, project_id, task_id).list(task_id)

    @router.get(prefix + "/manifest")
    def manifest(request: Request, project_id: str, task_id: str):
        return scope(request, project_id, task_id).manifest(task_id)

    @router.post(prefix + "/files", status_code=201)
    async def upload(request: Request, project_id: str, task_id: str, name: str = Query(max_length=125)):
        files = await run_in_threadpool(scope, request, project_id, task_id)
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "请以 application/octet-stream 上传")
        received = bytearray()
        async for chunk in request.stream():
            if len(received) + len(chunk) > MAX_FILE:
                raise HTTPException(413, "文件超过 2 MiB")
            received.extend(chunk)
        try:
            record = await run_in_threadpool(files.write, task_id, "inputs/" + name, bytes(received),
                                             "user-upload", project=project_id)
            await run_in_threadpool(files.refresh, task_id)
            return record
        except FilePolicyError as error:
            raise HTTPException(422, str(error)) from error

    def require_file(request, project_id, task_id, file_id):
        try:
            return scope(request, project_id, task_id).read(task_id, file_id)
        except KeyError as error:
            raise HTTPException(404, "找不到任务文件") from error
        except FilePolicyError as error:
            raise HTTPException(409, str(error)) from error

    @router.get(prefix + "/files/{file_id}/preview")
    def preview(request: Request, project_id: str, task_id: str, file_id: str):
        info, content = require_file(request, project_id, task_id, file_id)
        media = info["media_type"]
        if media.startswith("image/"):
            return Response(content, media_type=media, headers={"X-Content-Type-Options": "nosniff"})
        if media == "text/csv":
            try:
                rows, truncated = csv_rows(content, 50)
            except FilePolicyError as error:
                raise HTTPException(422, str(error)) from error
            return {"kind": "csv", "rows": rows, "truncated": truncated}
        if media.startswith("text/") or media == "application/json":
            return {"kind": "markdown" if media == "text/markdown" else "text",
                    "text": content[:60000].decode("utf-8-sig", errors="replace"), "truncated": len(content) > 60000}
        raise HTTPException(415, "此文件提供下载")

    @router.get(prefix + "/files/{file_id}")
    def download(request: Request, project_id: str, task_id: str, file_id: str):
        row, content = require_file(request, project_id, task_id, file_id)
        filename = quote(PurePosixPath(row["logical_path"]).name)
        return Response(content, media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "X-Content-Type-Options": "nosniff",
        })

    @router.get(prefix + "/bundle")
    def bundle(request: Request, project_id: str, task_id: str):
        try:
            payload = scope(request, project_id, task_id).export(task_id)
        except FilePolicyError as error:
            raise HTTPException(409, str(error)) from error
        return Response(payload, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{task_id}.zip"'})

    return router
