import asyncio
from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.research_files import FilePolicyError, MAX_FILE, csv_rows, safe_svg
from backend.scientific_data import Entity, Identifier
from backend.research_methods import METHODS
from backend.scientific_data import Domain
from backend import project_workspace
from backend.tools.research import pdf_text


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
    def skills(request: Request, research: bool = False):
        return request.app.state.skills.list(all_builtins=research)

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
    def datasets(request: Request, domain: Domain | None = None):
        return request.app.state.science.datasets(domain)

    @router.get("/science/datasets/{dataset_id}/ingestions")
    def ingestions(request: Request, dataset_id: Identifier):
        return request.app.state.science.ingestion_runs(dataset_id)

    @router.get("/science/records")
    def records(request: Request, entity: Entity | None = None, dataset_id: Identifier | None = None,
                version: Identifier | None = None, term: str = Query("", max_length=120),
                limit: int = Query(50, ge=1, le=200), domain: Domain | None = None,
                source_id: Identifier | None = None):
        return request.app.state.science.query(entity, dataset_id, version, term, limit, domain=domain, source_id=source_id)

    @router.get("/science/strains/{dataset_id}/{version}/{record_id}")
    def strain(request: Request, dataset_id: Identifier, version: Identifier, record_id: Identifier):
        data = request.app.state.science.strain_detail(dataset_id, version, record_id)
        if data is None:
            raise HTTPException(404, "没有此版本的菌株档案")
        return data

    def project_store(request, project_id):
        store = request.app.state.store
        project = store.get_project(project_id)
        if not project:
            raise HTTPException(404, "找不到该项目")
        return store, project

    @router.get("/projects/{project_id}/space")
    def space(request: Request, project_id: str):
        store, project = project_store(request, project_id)
        return {"project": project, "sessions": store.list_sessions(project_id),
                "tasks": project_workspace.project_tasks(store, project_id),
                "deliverables": project_workspace.deliverables(store, project_id),
                "datasets": project_workspace.private_datasets(store, project_id)}

    @router.get("/projects/{project_id}/acquisitions")
    def acquisitions(request: Request, project_id: str):
        project_store(request, project_id)
        return request.app.state.science.acquisitions(project_id)

    @router.get("/projects/{project_id}/datasets")
    def private_datasets(request: Request, project_id: str):
        store, _ = project_store(request, project_id)
        return project_workspace.private_datasets(store, project_id)

    async def read_upload(request):
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "请以 application/octet-stream 上传")
        received = bytearray()
        async for chunk in request.stream():
            if len(received) + len(chunk) > MAX_FILE:
                raise HTTPException(413, "文件超过 2 MiB")
            received.extend(chunk)
        return bytes(received)

    @router.post("/projects/{project_id}/datasets", status_code=201)
    async def import_dataset(request: Request, project_id: str, name: str = Query(max_length=125)):
        store, _ = await run_in_threadpool(project_store, request, project_id)
        content = await read_upload(request)
        try:
            return await run_in_threadpool(project_workspace.import_dataset, store, project_id, name, content)
        except FilePolicyError as error:
            raise HTTPException(422, str(error)) from error

    @router.get("/projects/{project_id}/datasets/{dataset_id}/download")
    def download_dataset(request: Request, project_id: str, dataset_id: str):
        store, _ = project_store(request, project_id)
        try:
            record, content = project_workspace.private_dataset(store, project_id, dataset_id)
        except KeyError as error:
            raise HTTPException(404, "项目中没有该数据集") from error
        except FilePolicyError as error:
            raise HTTPException(409, str(error)) from error
        filename = quote(record["name"])
        return Response(content, media_type="application/octet-stream", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "X-Content-Type-Options": "nosniff",
        })

    def scope(request, project_id, task_id):
        files = request.app.state.research_files
        try:
            files.project_id(task_id, project_id)
        except KeyError as error:
            raise HTTPException(404, "找不到此项目中的任务") from error
        return files

    prefix = "/projects/{project_id}/runs/{task_id}"

    @router.get(prefix + "/files")
    def list_files(request: Request, project_id: str, task_id: str, directory: str | None = Query(None, max_length=24)):
        rows = scope(request, project_id, task_id).list(task_id)
        return [row for row in rows if directory is None or row["logical_path"].startswith(directory + "/")]

    @router.get(prefix + "/file-tree")
    def file_tree(request: Request, project_id: str, task_id: str):
        files = scope(request, project_id, task_id)
        rows = files.list(task_id)
        registered = {row["file_id"] for row in project_workspace.deliverables(files.store, project_id, task_id)}
        directories = {}
        for row in rows:
            folder = row["logical_path"].split("/")[0]
            group = "inputs" if folder == "inputs" else "deliverables" if row["file_id"] in registered else "work"
            directory = directories.setdefault((group, folder), {"group": group, "name": folder, "count": 0})
            directory["count"] += 1
        return {"directories": list(directories.values()), "published": sorted(registered - {None})}

    @router.get(prefix)
    def run_detail(request: Request, project_id: str, task_id: str):
        files = scope(request, project_id, task_id)
        return {"runtime": files.store.runtime(task_id), "deliverables": project_workspace.deliverables(files.store, project_id, task_id)}

    @router.get(prefix + "/manifest")
    def manifest(request: Request, project_id: str, task_id: str):
        return scope(request, project_id, task_id).manifest(task_id)

    @router.post(prefix + "/files", status_code=201)
    async def upload(request: Request, project_id: str, task_id: str, name: str = Query(max_length=125)):
        files = await run_in_threadpool(scope, request, project_id, task_id)
        received = await read_upload(request)
        try:
            record = await run_in_threadpool(files.write, task_id, "inputs/" + name, received,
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
    async def preview(request: Request, project_id: str, task_id: str, file_id: str):
        info, content = await run_in_threadpool(require_file, request, project_id, task_id, file_id)
        media = info["media_type"]
        if media == "image/svg+xml":
            try:
                return Response(safe_svg(content), media_type=media, headers={
                    "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
                })
            except FilePolicyError as error:
                raise HTTPException(422, str(error)) from error
        if media.startswith("image/"):
            return Response(content, media_type=media, headers={"X-Content-Type-Options": "nosniff"})
        if media in {"text/csv", "text/tab-separated-values"}:
            try:
                rows, truncated = csv_rows(content, 50, "\t" if media == "text/tab-separated-values" else ",")
            except FilePolicyError as error:
                raise HTTPException(422, str(error)) from error
            return {"kind": "csv", "rows": rows, "truncated": truncated}
        if media == "application/pdf":
            try:
                async with asyncio.timeout(8):
                    result = await pdf_text(content)
                return {"kind": "text", **result.model_dump()}
            except (FilePolicyError, TimeoutError) as error:
                raise HTTPException(422, "PDF 无法提取文本，可以下载原文件查看") from error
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
