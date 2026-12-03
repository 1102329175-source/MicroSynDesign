"""Task-scoped versioned files with a restorable SQLite source of truth."""

import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path, PurePosixPath
import re
import stat
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree

from PIL import Image

from backend.database import now


DIRECTORIES = ("inputs", "literature", "scripts", "intermediate", "results", "figures", "reviews", "logs")
MAX_FILE = 2 * 1024 * 1024
MAX_TASK_BYTES = 32 * 1024 * 1024
MEDIA = {
    ".md": "text/markdown", ".txt": "text/plain", ".csv": "text/csv",
    ".tsv": "text/tab-separated-values", ".py": "text/plain", ".r": "text/plain", ".sql": "text/plain",
    ".json": "application/json", ".pdf": "application/pdf", ".png": "image/png",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml",
}
SIGNATURES = {".pdf": b"%PDF-", ".png": bytes.fromhex("89504e470d0a1a0a"),
              ".jpg": bytes.fromhex("ffd8ff"), ".jpeg": bytes.fromhex("ffd8ff")}
IDENTITY = re.compile(r"[a-f0-9]{32}")
SAFE_NAME = re.compile(r"[\w][\w .()-]{0,118}[\w)]\.[a-zA-Z]{1,5}|[\w]\.[a-zA-Z]{1,5}")
COLUMNS = "file_id,task_id,run_id,logical_path,version,sha256,media_type,source,created_at,length(content) AS size"


class FilePolicyError(ValueError):
    pass


def file_path(value: str):
    parts = value.split("/")
    if len(parts) != 2 or parts[0] not in DIRECTORIES or not SAFE_NAME.fullmatch(parts[1]):
        raise FilePolicyError("文件路径必须由受控目录和受支持的文件名组成")
    stem = parts[1].split(".")[0].strip().upper()
    if stem in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(COM|LPT)[1-9¹²³]", stem):
        raise FilePolicyError("文件名是保留名称")
    return PurePosixPath(value)


def validate_content(path, content):
    suffix = path.suffix.lower()
    if suffix not in MEDIA:
        raise FilePolicyError("不支持该文件类型")
    if not content or len(content) > MAX_FILE:
        raise FilePolicyError("文件大小须为 1 字节至 2 MiB")
    if suffix in SIGNATURES:
        if not content.startswith(SIGNATURES[suffix]):
            raise FilePolicyError("文件内容与扩展名不一致")
        if MEDIA[suffix].startswith("image/"):
            try:
                with Image.open(BytesIO(content), formats=["PNG" if suffix == ".png" else "JPEG"]) as source:
                    if source.width * source.height > 15_000_000:
                        raise ValueError("Image dimensions exceed preview budget")
                    source.verify()
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
                raise FilePolicyError("图片内容无效或超过尺寸限制") from error
    elif suffix == ".svg":
        safe_svg(content)
    else:
        try:
            value = content.decode("utf-8-sig")
            if "\0" in value:
                raise ValueError
            if suffix == ".json":
                json.loads(value)
        except (ValueError, RecursionError) as error:
            raise FilePolicyError("文本必须为 UTF-8，JSON 必须可解析") from error
    return MEDIA[suffix]


SVG_NAMESPACE = "http://www.w3.org/2000/svg"
SVG_TAGS = {"svg", "g", "path", "line", "polyline", "polygon", "rect", "circle", "ellipse", "text", "tspan", "title", "desc"}
SVG_ATTRIBUTES = {"viewBox", "width", "height", "x", "y", "dx", "dy", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx",
                  "ry", "d", "points", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-opacity",
                  "stroke-dasharray", "fill", "fill-rule", "fill-opacity", "opacity", "transform", "font-size",
                  "font-family", "font-weight", "text-anchor", "dominant-baseline", "preserveAspectRatio"}


def safe_svg(content):
    try:
        text = content.decode("utf-8-sig")
        text = re.sub(r"^\s*<\?xml[^?]*\?>", "", text, count=1)
        if "<!" in text or "<?" in text:
            raise ValueError("Unsupported SVG markup")
        root = ElementTree.fromstring(text)
        if root.tag != f"{{{SVG_NAMESPACE}}}svg":
            raise ValueError("Invalid SVG namespace")
        for index, element in enumerate(root.iter()):
            if (index >= 1500 or element.tag.removeprefix(f"{{{SVG_NAMESPACE}}}") not in SVG_TAGS or
                    not element.tag.startswith(f"{{{SVG_NAMESPACE}}}")):
                raise ValueError("Unsupported SVG element")
            for key, value in element.attrib.items():
                if key not in SVG_ATTRIBUTES or len(value) > 8000 or re.search(r"url\s*\(|\\|[<>]", value, re.I):
                    raise ValueError("Unsupported SVG attribute")
        return ElementTree.tostring(root, encoding="utf-8")
    except (ValueError, ElementTree.ParseError, RecursionError) as error:
        raise FilePolicyError("SVG 需要使用受支持的静态图形元素和属性") from error


def csv_rows(content: bytes, limit=200, delimiter=","):
    reader = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True, delimiter=delimiter)
    rows = []
    try:
        for row in reader:
            if len(rows) >= limit:
                return rows, True
            if len(row) > 100 or any(len(value) > 4096 for value in row):
                raise FilePolicyError("CSV 列数或单元格长度超出预览范围")
            rows.append(row)
    except csv.Error as error:
        raise FilePolicyError("CSV 格式无效") from error
    return rows, False


def safe_component(path, directory):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if reparse or not valid:
        raise FilePolicyError("工作区拒绝链接、重解析点及非普通文件")
    return True


def atomic_write(destination, content):
    safe_component(destination, False)
    temporary = destination.with_name("." + uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(content)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


class ResearchFiles:
    def __init__(self, store):
        self.store = store

    def project_id(self, task_id, requested_project=None):
        with self.store.connect() as conn:
            row = conn.execute("""SELECT s.project_id FROM tasks t JOIN sessions s USING(session_id)
                WHERE t.task_id=?""", (task_id,)).fetchone()
        if row is None or (requested_project is not None and row[0] != requested_project):
            raise KeyError("找不到此项目中的任务")
        return row[0]

    def initialize(self, task_id, requested_project=None):
        project = self.project_id(task_id, requested_project)
        if not IDENTITY.fullmatch(task_id) or not (project == "default" or IDENTITY.fullmatch(project)):
            raise FilePolicyError("工作区身份无效")
        root = self.store.root.resolve()
        for segment in ("projects", project, "runs", task_id):
            root = root / segment
            if not safe_component(root, True):
                root.mkdir(exist_ok=True)
                safe_component(root, True)
        for folder in DIRECTORIES:
            directory = root / folder
            if not safe_component(directory, True):
                directory.mkdir(exist_ok=True)
                safe_component(directory, True)
        return root

    def write(self, task_id, logical_path, content, source, run_id=None, project=None):
        path = file_path(logical_path)
        media = validate_content(path, content)
        root = self.initialize(task_id, project)
        digest = sha256(content).hexdigest()
        with self.store.connect(write=True) as conn:
            last = conn.execute(f"""SELECT {COLUMNS} FROM research_files
                WHERE task_id=? AND logical_path=? ORDER BY version DESC LIMIT 1""",
                (task_id, logical_path)).fetchone()
            if last and last["sha256"] == digest:
                self.materialize(root, path, last["file_id"], content)
                return dict(last)
            n, used = conn.execute("""SELECT COUNT(*),COALESCE(SUM(length(content)),0)
                FROM research_files WHERE task_id=?""", (task_id,)).fetchone()
            if n >= 100 or used + len(content) > MAX_TASK_BYTES:
                raise FilePolicyError("已达到任务文件容量上限")
            file_id = uuid4().hex
            version = last["version"] + 1 if last else 1
            stamp = now()
            self.materialize(root, path, file_id, content)
            conn.execute("INSERT INTO research_files VALUES (?,?,?,?,?,?,?,?,?,?)", (
                file_id, task_id, run_id, logical_path, version, digest, media, source, stamp, content,
            ))
            return dict(conn.execute(f"SELECT {COLUMNS} FROM research_files WHERE file_id=?", (file_id,)).fetchone())

    @staticmethod
    def materialize(root, path, file_id, content):
        safe_component(root / path.parent.name, True)
        atomic_write(root / path.parent.name / (file_id + "-" + path.name), content)

    def list(self, task_id):
        with self.store.connect() as conn:
            return [dict(row) for row in conn.execute(f"""SELECT {COLUMNS} FROM research_files
                WHERE task_id=? ORDER BY logical_path,version DESC""", (task_id,))]

    def read(self, task_id, file_id):
        with self.store.connect() as conn:
            row = conn.execute(f"SELECT {COLUMNS},content FROM research_files WHERE task_id=? AND file_id=?",
                               (task_id, file_id)).fetchone()
        if row is None:
            raise KeyError("找不到任务文件")
        info = dict(row)
        content = info.pop("content")
        if sha256(content).hexdigest() != info["sha256"]:
            raise FilePolicyError("文件校验值不一致")
        return info, content

    def manifest(self, task_id):
        runtime = self.store.runtime(task_id)
        if runtime is None:
            raise KeyError("找不到任务")
        data = runtime["task"].intermediate_results
        research = data.get("research", {})
        return {
            "task_id": task_id, "project_id": self.project_id(task_id),
            "status": runtime["task"].task_status, "files": self.list(task_id),
            "sources": research.get("sources", []), "methods": research.get("methods", []),
            "scoring_version": data.get("scoring_version"),
            "tool_calls": [dict(call, agent=run["agent_name"]) for run in runtime["runs"] for call in run["tool_calls"]],
            "artifacts": runtime["artifacts"],
        }

    def refresh(self, task_id):
        root = self.initialize(task_id)
        manifest = self.manifest(task_id)
        for row in manifest["files"]:
            path = file_path(row["logical_path"])
            destination = root / path.parent.name / (row["file_id"] + "-" + path.name)
            if not safe_component(destination, False):
                self.materialize(root, path, row["file_id"], self.read(task_id, row["file_id"])[1])
        atomic_write(root / "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode())
        task = self.store.get_task(task_id)
        if task.final_report:
            atomic_write(root / "report.md", task.final_report.encode())

    def export(self, task_id):
        manifest = self.manifest(task_id)
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for row in manifest["files"]:
                path = file_path(row["logical_path"])
                archive.writestr(f"{path.parent}/v{row['version']}-{path.name}", self.read(task_id, row["file_id"])[1])
            task = self.store.get_task(task_id)
            if task.final_report:
                archive.writestr("report.md", task.final_report)
        return buffer.getvalue()
