from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

EventName = Literal[
    "agent_started", "agent_progress", "agent_completed", "agent_failed", "tool_started",
    "tool_completed", "tool_failed", "model_fallback", "clarification_required", "message_delta", "task_resumed", "terminal",
]


class WorkflowEvent(BaseModel):
    event: EventName
    task_id: str
    agent_name: str
    status: str
    timestamp: str
    detail: str
    uid: str = Field(default_factory=lambda: uuid4().hex)
    run_id: str | None = None
    call_id: str | None = None
    snapshot: dict | None = None
    tool: str | None = None
    text: str | None = None

    @classmethod
    def create(cls, event: EventName, task_id: str, agent: str, status: str, detail: str, **fields):
        return cls(
            event=event, task_id=task_id, agent_name=agent, status=status,
            timestamp=datetime.now(timezone.utc).isoformat(), detail=detail, **fields,
        )
