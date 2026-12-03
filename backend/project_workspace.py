"""Project-owned views and private data. Public science ingestion is separate."""

import csv
from hashlib import sha256
from io import StringIO
import json
from uuid import uuid4

from backend.database import now
from backend.research_files import FilePolicyError, file_path, MAX_FILE


METADATA = "dataset_id,project_id,name,version,media_type,sha256,created_at,quality,length(content) AS size"
PRIVATE_FORMATS = {".csv": "text/csv", ".tsv": "text/tab-separated-values", ".json": "application/json"}


def parse_dataset(content, suffix):
    if not content or len(content) > MAX_FILE:
        raise FilePolicyError("数据文件大小须为 1 字节至 2 MiB")
    try:
        text = content.decode("utf-8-sig")
        if "\0" in text:
            raise ValueError
        if suffix == ".json":
            def invalid_number(_value):
                raise ValueError("Invalid JSON number")

            items = json.loads(text, parse_constant=invalid_number)
            if not isinstance(items, list) or not items or not all(isinstance(row, dict) for row in items):
                raise ValueError
            columns = list(dict.fromkeys(key for row in items for key in row))
            rows = [[row.get(key) for key in columns] for row in items]
        else:
            delimiter = "\t" if suffix == ".tsv" else ","
            reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
            columns = [cell.strip() for cell in next(reader)]
            rows = list(reader)
        if (not columns or not rows or len(rows) > 10000 or len(columns) > 100 or
                any(not col or len(col) > 160 for col in columns) or
                len({col.casefold() for col in columns}) != len(columns)):
            raise ValueError
        if any(len(row) != len(columns) for row in rows):
            raise ValueError
        if any(isinstance(cell, (dict, list)) or (isinstance(cell, str) and len(cell) > 4000)
               for row in rows for cell in row):
            raise ValueError
        distinct = list({json.dumps(row, ensure_ascii=False, allow_nan=False): row for row in rows}.values())
    except (ValueError, StopIteration, RecursionError, csv.Error) as error:
        raise FilePolicyError("数据须为可解析的 UTF-8 表格，包含唯一列名和一致的列结构") from error
    return {"columns": columns, "rows": len(rows), "unique_rows": len(distinct),
            "duplicate_rows": len(rows) - len(distinct),
            "missing_cells": sum(value is None or value == "" for row in distinct for value in row),
            "sample": distinct[:20]}


def dataset_metadata(row):
    return {**dict(row), "quality": json.loads(row["quality"]), "visibility": "project_private",
            "status": "quality_checked", "training_eligible": False}


def import_dataset(store, project_id, filename, content):
    path = file_path("inputs/" + filename)
    suffix = path.suffix.lower()
    if suffix not in PRIVATE_FORMATS:
        raise FilePolicyError("项目数据集支持 CSV、TSV 和 JSON")
    quality = parse_dataset(content, suffix)
    digest = sha256(content).hexdigest()
    with store.connect(write=True) as conn:
        latest = conn.execute(f"SELECT {METADATA} FROM project_datasets WHERE project_id=? AND name=? ORDER BY version DESC LIMIT 1",
                              (project_id, filename)).fetchone()
        if latest and latest["sha256"] == digest:
            return dataset_metadata(latest)
        count, used = conn.execute("SELECT COUNT(*),COALESCE(SUM(length(content)),0) FROM project_datasets WHERE project_id=?",
                                   (project_id,)).fetchone()
        if count >= 100 or used + len(content) > 32 * 1024 * 1024:
            raise FilePolicyError("已达到项目数据容量上限")
        key = uuid4().hex
        conn.execute("INSERT INTO project_datasets VALUES (?,?,?,?,?,?,?,?,?)", (
            key, project_id, filename, latest["version"] + 1 if latest else 1, PRIVATE_FORMATS[suffix],
            digest, now(), json.dumps(quality, ensure_ascii=False), content,
        ))
        return dataset_metadata(conn.execute(f"SELECT {METADATA} FROM project_datasets WHERE dataset_id=?", (key,)).fetchone())


def private_datasets(store, project_id):
    with store.connect() as conn:
        return [dataset_metadata(row) for row in conn.execute(
            f"SELECT {METADATA} FROM project_datasets WHERE project_id=? ORDER BY created_at DESC", (project_id,),
        )]


def private_dataset(store, project_id, dataset_id):
    with store.connect() as conn:
        row = conn.execute(f"SELECT {METADATA},content FROM project_datasets WHERE project_id=? AND dataset_id=?",
                           (project_id, dataset_id)).fetchone()
    if not row:
        raise KeyError(dataset_id)
    metadata = dataset_metadata(row)
    content = metadata.pop("content")
    if sha256(content).hexdigest() != metadata["sha256"]:
        raise FilePolicyError("数据集内容校验失败")
    return metadata, content


def project_tasks(store, project_id):
    with store.connect() as conn:
        rows = conn.execute("""SELECT t.data,t.status FROM tasks t JOIN sessions s USING(session_id)
            WHERE s.project_id=? ORDER BY t.created_at DESC LIMIT 100""", (project_id,))
        return [dict(task_id=task.task_id, session_id=task.session_id, user_requirement=task.user_requirement,
                     task_status=task.task_status, created_at=task.created_at, finished_at=task.finished_at,
                     route=task.intermediate_results.get("execution_plan", {}).get("route"))
                for task in map(store._task, rows)]


def deliverables(store, project_id, task_id=None):
    with store.connect() as conn:
        rows = conn.execute("""SELECT a.artifact_id,a.task_id,a.run_id,a.name,a.kind,a.created_at,
                   r.agent_name, f.file_id,f.logical_path,f.media_type,f.version,f.sha256,f.source,length(f.content) AS size
            FROM artifacts a JOIN tasks t USING(task_id) JOIN sessions s USING(session_id)
            LEFT JOIN research_files f ON f.file_id=a.artifact_id AND f.task_id=a.task_id
            LEFT JOIN agent_runs r ON r.run_id=a.run_id AND r.task_id=a.task_id
            WHERE s.project_id=? AND (? IS NULL OR a.task_id=?)
            AND ((a.kind='research_file' AND (f.logical_path LIKE 'results/%' OR f.logical_path LIKE 'figures/%'))
              OR (a.kind='report' AND NOT EXISTS (
                  SELECT 1 FROM artifacts fa JOIN research_files ff ON ff.file_id=fa.artifact_id
                  WHERE fa.task_id=a.task_id AND ff.logical_path LIKE 'results/%.md')))
            ORDER BY a.created_at DESC,a.rowid LIMIT 200""", (project_id, task_id, task_id))
        files = []
        for row in rows:
            item = dict(row)
            media = item["media_type"] or "text/markdown"
            category = ("report" if media == "text/markdown" else "figure" if media.startswith("image/") else
                        "dataset" if media == "application/json" else "table" if media == "text/csv" else "file")
            files.append({**item, "category": category, "verification": "published"})
        return files
