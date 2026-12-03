"""Bounded tools for catalogue records and task-scoped documents."""

import asyncio
from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import sys
from typing import Annotated, Literal

from PIL import Image, ImageDraw
from pydantic import Field

from backend.research_files import FilePolicyError, csv_rows
from backend.schemas import StructuredOutput
from backend.scientific_data import Entity, Identifier, RECORD, Snapshot


FileID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class CatalogueQuery(StructuredOutput):
    entity: Entity | None = None
    dataset_id: Identifier | None = None
    version: Identifier | None = None
    term: str = Field(default="", max_length=120)
    limit: int = Field(default=50, ge=1, le=200)


class DatasetRef(StructuredOutput):
    dataset_id: Identifier
    version: Identifier


class PublicationRef(StructuredOutput):
    publication_id: Identifier
    dataset_id: Identifier
    version: Identifier


class FileRef(StructuredOutput):
    file_id: FileID


class WriteFile(StructuredOutput):
    path: str = Field(max_length=125)
    text: str = Field(max_length=60000)


class SummaryArgs(FileRef):
    column: str = Field(min_length=1, max_length=50)


class ChartArgs(SummaryArgs):
    output_path: str = Field(max_length=125, pattern=r"^figures/.*\.png$")


class DatasetResult(StructuredOutput):
    dataset: dict
    entities: dict[str, int]
    missing_values: int
    verified: bool


class TextResult(StructuredOutput):
    text: str
    truncated: bool


class TableResult(StructuredOutput):
    rows: list[list[str]]
    truncated: bool


class SummaryResult(StructuredOutput):
    column: str
    counts: dict[str, int]
    missing: int
    rows: int


class CitationResult(StructuredOutput):
    publication_id: str
    verified: bool
    dois: list[str]
    pmids: list[str]
    evidence: int


class FileResult(StructuredOutput):
    file_id: FileID
    task_id: FileID
    run_id: FileID | None
    logical_path: str
    version: int
    sha256: str
    media_type: str
    source: str
    created_at: str
    size: int


def query(state, args):
    return state["science"].query(**args.model_dump())


def datasets(state, _args):
    return state["science"].datasets()


def inspect_dataset(state, args):
    science = state["science"]
    row = next((r for r in science.datasets() if (r["dataset_id"], r["version"]) == (args.dataset_id, args.version)), None)
    if row is None:
        raise FilePolicyError("找不到该数据集版本")
    with closing(science.connect()) as conn:
        snapshot = conn.execute("SELECT snapshot FROM dataset_versions WHERE dataset_id=? AND version=?",
                                (args.dataset_id, args.version)).fetchone()[0]
        contents = list(conn.execute("SELECT entity, data FROM scientific_records WHERE dataset_id=? AND version=?",
                                     (args.dataset_id, args.version)))
    expected = {(entry.entity, entry.record_id): entry.model_dump(mode="json")
                for entry in Snapshot.model_validate_json(snapshot).records}
    actual = {}
    for saved in contents:
        record = RECORD.validate_json(saved["data"]).model_dump(mode="json")
        actual[(saved["entity"], record["record_id"])] = record
    return DatasetResult(dataset=row, entities=dict(Counter(item["entity"] for item in contents)),
                         missing_values=sum(value is None for item in actual.values() for value in item.values()),
                         verified=sha256(snapshot).hexdigest() == row["sha256"] and actual == expected)


def metadata(state, args):
    rows = state["science"].query("publications", args.dataset_id, args.version, record_id=args.publication_id, limit=1)
    if not rows:
        raise FilePolicyError("数据集版本中找不到文献标识")
    return rows[0]


def evidence(state, args):
    metadata(state, args)
    return state["science"].query("evidence_claims", args.dataset_id, args.version,
                                  publication_id=args.publication_id, limit=200)


def validate_citation(state, args):
    row = metadata(state, args)
    claims = evidence(state, args)
    return CitationResult(publication_id=args.publication_id, dois=[row["doi"]], pmids=[row["pmid"]],
                          evidence=len(claims), verified=row["url"] == "https://doi.org/" + row["doi"] and all(
                              claim["locator"] and claim["scope"] and claim["url"].startswith("https://") for claim in claims
                          ))


def list_files(state, _args):
    return state["research_files"].list(state["task_id"])


def lookup_file(state, args):
    try:
        return state["research_files"].read(state["task_id"], args.file_id)
    except KeyError as error:
        raise FilePolicyError("当前任务找不到该文件") from error


def read_text(state, args):
    row, content = lookup_file(state, args)
    if not (row["media_type"].startswith("text/") or row["media_type"] == "application/json"):
        raise FilePolicyError("文件类型无法作为文本读取")
    return TextResult(text=content[:60000].decode("utf-8-sig", errors="replace"), truncated=len(content) > 60000)


PDF_READER = """from pypdf import PdfReader
from io import BytesIO
import json
import sys
reader = PdfReader(BytesIO(sys.stdin.buffer.read()), strict=True)
if reader.is_encrypted:
    raise ValueError("encrypted PDF")
page_count = len(reader.pages)
pages = [reader.pages[i].extract_text() for i in range(min(page_count, 5))]
text = "\\n".join(page[:5000] for page in pages)
result = {"text": text, "truncated": page_count > 5 or any(len(page) > 5000 for page in pages)}
sys.stdout.buffer.write(json.dumps(result).encode("utf-8"))
"""


async def read_pdf(state, args):
    row, content = lookup_file(state, args)
    if row["media_type"] != "application/pdf":
        raise FilePolicyError("该文件不是 PDF")
    return await pdf_text(content)


async def pdf_text(content):
    child = await asyncio.create_subprocess_exec(sys.executable, "-I", "-c", PDF_READER,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        output, _ = await child.communicate(content)
    finally:
        if child.returncode is None:
            child.kill()
            await child.wait()
    if child.returncode:
        raise FilePolicyError("PDF 无法解析或已加密")
    return TextResult.model_validate_json(output)


def read_table(state, args):
    row, content = lookup_file(state, args)
    delimiters = {"text/csv": ",", "text/tab-separated-values": "\t"}
    if row["media_type"] not in delimiters:
        raise FilePolicyError("仅支持 CSV 和 TSV 表格")
    rows, truncated = csv_rows(content, delimiter=delimiters[row["media_type"]])
    return TableResult(rows=rows, truncated=truncated)


def summarize(state, args):
    table = read_table(state, args)
    if not table.rows or table.rows[0].count(args.column) != 1 or table.truncated:
        raise FilePolicyError("需要完整的小型 CSV 和唯一列名")
    header, *rows = table.rows
    index = header.index(args.column)
    values = [row[index].strip() if index < len(row) else "" for row in rows]
    return SummaryResult(column=args.column, rows=len(rows), counts=dict(Counter(v for v in values if v)),
                         missing=values.count(""))


def write_file(state, args):
    if args.path.startswith("inputs/"):
        raise FilePolicyError("任务输入由用户上传")
    return store_output(state, args.path, args.text.encode(), "agent-output")


def store_output(state, path, content, source):
    return state["research_files"].write(state["task_id"], path, content, source, state["run_id"])


def create_artifact(state, args):
    info, _ = lookup_file(state, args)
    if info["run_id"] is None:
        raise FilePolicyError("先由研究工具生成产物")
    return info


def plot(state, args):
    counts = summarize(state, args).counts
    if not counts or len(counts) > 12 or any(len(label) > 45 for label in counts):
        raise FilePolicyError("柱状图需要 1–12 个类别，标签最多 45 字符")
    image = Image.new("RGB", (760, 105 + 55 * len(counts)), "#f6f8f9")
    draw = ImageDraw.Draw(image)
    draw.text((22, 20), "Evidence records by " + args.column, fill="#132b42", font_size=22)
    for index, (name, count) in enumerate(sorted(counts.items())):
        y = 65 + 55 * index
        draw.text((22, y + 5), name, fill="#132b42", font_size=15)
        width = round(count / max(counts.values()) * 360)
        draw.rounded_rectangle((320, y, 320 + width, y + 30), radius=5, fill="#158774")
        draw.text((330 + width, y + 4), str(count), fill="#132b42", font_size=16)
    content = BytesIO()
    image.save(content, "PNG")
    return store_output(state, args.output_path, content.getvalue(), "frequency-counts@1.0")
