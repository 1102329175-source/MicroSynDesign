"""Public workbench records. Scientific result snapshots keep their existing schemas."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from backend.schemas import Task

ShortName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2400)]
RunStatus = Literal["pending", "running", "completed", "failed", "cancelled", "skipped"]


class ProjectInput(BaseModel):
    name: ShortName
    description: str = Field(default="", max_length=1000)


class Project(ProjectInput):
    project_id: str
    created_at: str
    updated_at: str


class SessionInput(BaseModel):
    project_id: str = "default"
    title: ShortName = "新建研究会话"


class SessionRename(BaseModel):
    title: ShortName


class NoteInput(BaseModel):
    content: NoteText


class Message(BaseModel):
    message_id: str
    session_id: str
    task_id: str | None
    role: Literal["user", "assistant"]
    message_type: Literal["request", "answer", "clarification", "error", "note"]
    content: str
    created_at: str


class ToolCall(BaseModel):
    call_id: str
    run_id: str
    tool_name: str
    arguments: dict
    result_summary: dict
    status: Literal["running", "completed", "failed", "cancelled"]
    started_at: str | None
    finished_at: str | None
    duration_ms: int | None
    error: str | None


class RunRecord(BaseModel):
    run_id: str
    task_id: str
    agent_name: str
    status: RunStatus
    input_snapshot: dict
    output_snapshot: dict
    detail: str
    started_at: str | None
    finished_at: str | None
    duration_ms: int | None
    error: str | None
    tool_calls: list[ToolCall] = Field(default_factory=list)


class Artifact(BaseModel):
    artifact_id: str
    task_id: str
    run_id: str | None
    kind: Literal["execution_plan", "literature", "strains", "interactions", "baseline", "plans", "audit", "report", "research_file"]
    name: str
    path: str
    created_at: str


class RuntimeSnapshot(BaseModel):
    task: Task
    cursor: int
    messages: list[Message]
    runs: list[RunRecord]
    artifacts: list[Artifact]
