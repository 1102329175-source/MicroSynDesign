import asyncio
import inspect
import json
import logging
from uuid import uuid4

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError

from backend.agents.registry import AGENTS, OUTPUTS
from backend.events import EventName, WorkflowEvent
from backend.llm.client import LLMClient, ModelError
from backend.schemas import AgentKey
from backend.tools.registry import TOOLS
from backend.research_files import FilePolicyError
from backend.trace import tool_summary

logger = logging.getLogger(__name__)


class AgentRun:
    def __init__(self, key: AgentKey, state: dict, writer, client: LLMClient | None):
        self.config = AGENTS[key]
        self.state = dict(state)
        self.writer = writer
        self.client = client
        self.run_id = uuid4().hex
        self.state["run_id"] = self.run_id
        self.tool_results = {}
        self.tool_arguments = {}
        self.research_results = {}

    def emit(self, event: EventName, status: str, detail: str, **fields):
        record = WorkflowEvent.create(event, self.state["task_id"], self.config.name, status, detail, run_id=self.run_id, **fields)
        self.writer(record.model_dump())

    def parameters(self, name: str, args: dict | None):
        if name not in self.config.tools:
            raise ModelError("模型请求了未注册到当前 Agent 的工具")
        spec = TOOLS[name]
        if spec.scope == "research" and not self.state.get("research_mode"):
            raise ModelError("工具仅可在研究任务中执行")
        if spec.scope == "strain_research" and not self.state.get("strain_research"):
            raise ModelError("工具仅可在菌株档案调查中执行")
        if self.state.get("strain_research") and spec.scope == "workflow":
            raise ModelError("菌株档案调查使用其独立研究工具")
        try:
            return spec.arguments.model_validate(args or {})
        except ValidationError as exc:
            raise ModelError("模型工具参数校验失败") from exc

    async def invoke(self, name: str, args: dict | None = None):
        parameters = self.parameters(name, args)
        spec = TOOLS[name]
        args_snapshot = parameters.model_dump()
        request_key = (name, parameters.model_dump_json())
        if spec.repeatable and request_key in self.research_results:
            return self.research_results[request_key]
        if not spec.repeatable and name in self.tool_results:
            if args is not None and self.tool_arguments[name] != parameters:
                raise ModelError("同一节点已用其他参数执行该工具")
            return self.tool_results[name]
        call_id = uuid4().hex
        public_input = {key: value for key, value in args_snapshot.items() if key not in spec.redact_arguments}
        self.emit("tool_started", "running", spec.description, tool=name, call_id=call_id, snapshot=public_input)
        try:
            async with asyncio.timeout(spec.timeout):
                if spec.scope != "workflow" and not inspect.iscoroutinefunction(spec.function):
                    output = await asyncio.to_thread(spec.function, self.state, parameters)
                else:
                    output = spec.function(self.state, parameters)
                    if inspect.isawaitable(output):
                        output = await output
                output = spec.validate_output(output)
        except Exception as error:
            detail = "工具执行超时" if isinstance(error, TimeoutError) else (
                str(error) if isinstance(error, FilePolicyError) else "工具执行或结果校验失败"
            )
            self.emit("tool_failed", "failed", detail, tool=name, call_id=call_id)
            raise
        if spec.repeatable:
            self.research_results[request_key] = output
        else:
            self.tool_results[name] = output
            self.tool_arguments[name] = parameters
        self.emit("tool_completed", "completed", spec.description, tool=name, call_id=call_id, snapshot=tool_summary(output))
        return output

    async def decide(self, payload: dict, *, required_tool: str | None = None):
        if not self.client:
            return None
        schema = OUTPUTS[self.config.output_schema]
        fields = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        system = self.config.system_prompt + "\n最终响应使用 JSON 对象，遵循 Schema：\n" + fields
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(jsonable_encoder(payload), ensure_ascii=False)},
        ]
        visible = {name: TOOLS[name] for name in self.config.tools if TOOLS[name].model_visible}
        for turn in range(self.config.max_iterations):
            self.emit("agent_progress", "running", f"正在请求模型，第 {turn + 1} 轮")
            force = required_tool if turn == 0 else None
            response = await self.client.complete(
                messages, tools=[tool.schema(name) for name, tool in visible.items()],
                choice={"type": "function", "function": {"name": force}} if force else "none",
                json_output=not force, agent=self.config.name, task_id=self.state["task_id"],
                on_response=lambda: self.emit("agent_progress", "running", "已接收到模型响应"),
            )
            if not response.calls:
                if force:
                    raise ModelError("模型未调用必需工具")
                try:
                    return schema.model_validate_json(response.content)
                except ValidationError as exc:
                    errors = [
                        (item["loc"][0] if item["loc"] and item["loc"][0] in schema.model_fields else "(root)", item["type"])
                        for item in exc.errors(include_input=False, include_context=False, include_url=False)
                    ]
                    logger.info("agent.validation task=%s agent=%s fields=%s", self.state["task_id"], self.config.name, errors)
                    raise ModelError("结构化模型输出校验失败") from exc
            names = {call.name for call in response.calls}
            if len(response.calls) > 4 or len({call.id for call in response.calls}) != len(response.calls) or names - visible.keys():
                raise ModelError("模型返回了未授权的工具调用")
            if force and force not in names:
                raise ModelError("模型未调用必需工具")
            if not force:
                raise ModelError("模型在输出校验阶段请求了工具")
            messages.append({
                "role": "assistant", "content": response.content or None,
                "tool_calls": [call.message() for call in response.calls],
            })
            arguments_by_name = {}
            validated = []
            for call in response.calls:
                try:
                    arguments = json.loads(call.arguments)
                    if not isinstance(arguments, dict):
                        raise ValueError("Expected an object")
                except ValueError as exc:
                    raise ModelError("模型工具参数格式错误") from exc
                parameters = self.parameters(call.name, arguments)
                validated.append((call, parameters))
                arguments_by_name.setdefault(call.name, []).append(parameters)
            for call, parameters in validated:
                merge = visible[call.name].merge_arguments
                arguments = merge(arguments_by_name[call.name]) if merge else parameters.model_dump()
                output = await self.invoke(call.name, arguments)
                messages.append({
                    "role": "tool", "tool_call_id": call.id,
                    "content": json.dumps(jsonable_encoder(output), ensure_ascii=False),
                })
        raise ModelError("模型超过当前 Agent 的迭代上限")

    async def annotate(self, payload: dict, required_tool: str | None = None):
        try:
            return await self.decide(payload, required_tool=required_tool)
        except ModelError as error:
            logger.warning("agent.fallback task=%s agent=%s reason=%s", self.state["task_id"], self.config.name, error)
            self.emit("model_fallback", "running", f"{error}，使用本地结果")
            return None
