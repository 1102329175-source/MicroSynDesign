import asyncio
import json
import logging
import time
from collections.abc import Callable

import httpx
from pydantic import BaseModel, Field

from backend.config import Settings

logger = logging.getLogger("uvicorn.error.microsyn.model")
MAX_RESPONSE_SIZE = 250_000


class ModelError(Exception):
    """A safe error message suitable for delivery as an agent event."""


class FunctionCall(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    arguments: str

    def message(self) -> dict:
        return {
            "id": self.id, "type": "function",
            "function": {"name": self.name, "arguments": self.arguments},
        }


class Completion(BaseModel):
    content: str = ""
    calls: list[FunctionCall] = Field(default_factory=list)


class LLMClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient):
        self.settings = settings
        self.http = http

    async def complete(
        self, messages: list[dict], *, tools: list[dict], choice: dict | str | None,
        json_output: bool, agent: str, task_id: str, on_response: Callable[[], None],
    ) -> Completion:
        settings = self.settings
        start = time.monotonic()
        payload = {
            "model": settings.model, "messages": messages, "stream": True,
            settings.provider_spec.token_field: 2048, **settings.model_options,
        }
        if json_output:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = tools
            if choice:
                payload["tool_choice"] = choice
        logger.info("model.start task=%s agent=%s provider=%s model=%s", task_id, agent, settings.provider, settings.model)
        try:
            async with asyncio.timeout(settings.llm_timeout):
                async with self.http.stream(
                    "POST", settings.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {},
                    json=payload,
                ) as response:
                    response.raise_for_status()
                    result = await self._read(response, on_response)
        except (httpx.TimeoutException, TimeoutError) as exc:
            error = ModelError("模型请求超时")
            logger.warning("model.timeout task=%s agent=%s", task_id, agent)
            raise error from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.warning("model.http_error task=%s agent=%s status=%s", task_id, agent, status)
            raise ModelError(f"模型服务返回 HTTP {status}") from exc
        except (httpx.HTTPError, ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:
            logger.warning("model.protocol_error task=%s agent=%s kind=%s", task_id, agent, type(exc).__name__)
            raise ModelError("模型连接或响应格式异常") from exc
        logger.info(
            "model.complete task=%s agent=%s elapsed_ms=%d tool_calls=%d",
            task_id, agent, (time.monotonic() - start) * 1000, len(result.calls),
        )
        return result

    @staticmethod
    async def _read(response: httpx.Response, notify: Callable[[], None]) -> Completion:
        content = []
        calls = {}
        size = 0
        if "text/event-stream" not in response.headers.get("content-type", ""):
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > MAX_RESPONSE_SIZE:
                    raise ValueError("Oversized model response")
                body.extend(chunk)
            row = json.loads(body)["choices"][0]
            if row.get("finish_reason") not in {None, "stop", "tool_calls"}:
                raise ValueError("Incomplete completion")
            message = row["message"]
            notify()
            return Completion(content=message.get("content") or "", calls=[
                FunctionCall(id=item["id"], **item["function"]) for item in message.get("tool_calls") or []
            ])

        finished = False
        notified = False
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            size += len(data)
            if size > MAX_RESPONSE_SIZE:
                raise ValueError("Oversized model response")
            rows = json.loads(data).get("choices", [])
            if not rows:
                continue
            row = rows[0]
            delta = row.get("delta") or {}
            if row.get("finish_reason") in {"length", "content_filter"}:
                raise ValueError("Incomplete completion")
            if row.get("finish_reason") in {"stop", "tool_calls"}:
                finished = True
            if not notified and (delta.get("content") or delta.get("tool_calls")):
                notify()
                notified = True
            if delta.get("content"):
                content.append(delta["content"])
            for item in delta.get("tool_calls") or []:
                entry = calls.setdefault(item["index"], {"id": "", "name": "", "arguments": ""})
                entry["id"] += item.get("id") or ""
                for key in ("name", "arguments"):
                    entry[key] += (item.get("function") or {}).get(key) or ""
        if not finished:
            raise ValueError("Incomplete model stream")
        return Completion(content="".join(content), calls=[FunctionCall(**calls[i]) for i in sorted(calls)])
