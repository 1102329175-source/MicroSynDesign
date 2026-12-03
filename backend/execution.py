"""Single-workspace LangGraph worker. Business state and launch inputs survive the process."""
import asyncio
import logging

from fastapi.encoders import jsonable_encoder

from backend.agents.registry import AGENTS
from backend.events import WorkflowEvent
from backend.research_files import FilePolicyError
from backend.schemas import Community, DesignRequest, Intent, Interaction, LiteratureResult, Strain, Task, TaskInput
from backend.tools.member_count import requested_count
from backend.workflow import DesignState

logger = logging.getLogger(__name__)


def graph_input(task, request, previous, pending):
    inputs: DesignState = {"task_id": task.task_id, "requirement": request.user_requirement}
    if request.task_kind in {"literature_review", "strain_research"}:
        inputs["research_mode"] = True
        if request.task_kind == "strain_research":
            inputs["strain_research"] = True
            inputs["research_domain"] = request.research_domain
        return inputs
    focus_id = request.focus_community_id
    if pending:
        context = pending.intermediate_results
        inputs["pending_requirement"] = context.get("request_context", pending.user_requirement)
        parsed = DesignRequest.model_validate(context["design_request"])
        # Older workspaces stored a default of three after rejecting a clear size.
        if "两个、三个还是四个" in (parsed.clarification_question or ""):
            original = requested_count(inputs["pending_requirement"])
            if original is not None:
                parsed = parsed.model_copy(update={"member_count": original})
        inputs["pending_request"] = parsed
        inputs["pending_task_id"] = pending.task_id
        focus_id = focus_id or context.get("focus_community_id")
    if previous:
        inputs["source_task_id"] = previous.task_id
        results = previous.intermediate_results
        if results.get("intent") and results["intent"]["action"] != "knowledge":
            inputs["previous_intent"] = Intent.model_validate(results["intent"])
        if "literature" in results:
            inputs["previous_literature"] = LiteratureResult.model_validate(results["literature"])
        inputs["previous_strains"] = [Strain.model_validate(item) for item in results.get("strains", [])]
        if "interactions" in results:
            inputs["previous_interactions"] = [Interaction.model_validate(item) for item in results["interactions"]]
        inputs["previous_scoring_config"] = results.get("scoring_config") or (
            {"version": results["scoring_version"]} if results.get("scoring_version") else {}
        )
        plans = results.get("plans", [])
        plan = next(
            (p for p in plans if p["community_id"] == focus_id),
            plans[0] if plans else None,
        )
        inputs["focus"] = Community.model_validate(plan) if plan else None
    return inputs


class ExecutionService:
    def __init__(self, store, graph, settings, research_files=None):
        self.store = store
        self.graph = graph
        self.settings = settings
        self.research_files = research_files
        self.workers = {}
        self.closing = False

    def configuration(self):
        return {"mode": self.settings.mode, "provider": self.settings.provider, "model": self.settings.model,
                "profile": self.settings.scoring_profile}

    def schedule(self, task, launch, recovering=False):
        worker = asyncio.create_task(self.run(task, launch, recovering))
        self.workers[task.task_id] = worker
        worker.add_done_callback(lambda _: self.workers.pop(task.task_id, None))

    def recover(self):
        for task in self.store.list_tasks(status="running"):
            launch = self.store.prepare_recovery(task.task_id, self.configuration())
            if launch is None:
                self.store.finish(task.task_id, "failed", error="上次运行缺少匹配的启动配置，可在此会话重新提交。")
            else:
                self.schedule(task, launch, recovering=True)

    async def close(self):
        self.closing = True
        workers = list(self.workers.values())
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    def cancel(self, task_id):
        result = self.store.finish(task_id, "cancelled", error="任务已中断")
        worker = self.workers.get(task_id)
        if worker:
            worker.cancel()
        return result

    async def run(self, task: Task, launch: dict, recovering: bool):
        db = self.store
        try:
            if self.research_files:
                self.research_files.initialize(task.task_id)
            request = TaskInput.model_validate(launch["request"])
            previous = db.get_task(task.source_task_id) if task.source_task_id else None
            pending = db.get_task(launch["pending"]) if launch.get("pending") else None
            inputs = graph_input(task, request, previous, pending)
            inputs["conversation"] = launch.get("conversation", [])
            config = {"configurable": {"thread_id": task.task_id}}
            checkpoint = await self.graph.aget_state(config) if recovering else None
            final = checkpoint.values if checkpoint and checkpoint.values else {}
            if not final or (checkpoint is not None and checkpoint.next):
                async for channel, value in self.graph.astream(
                    None if final else inputs, config, stream_mode=["custom", "values"], durability="sync",
                ):
                    if channel == "custom":
                        event = WorkflowEvent.model_validate(value)
                        agent = AGENTS.get(event.agent_name)
                        db.record(event, agent.public() if agent else None)
                    else:
                        final = value
            self.complete(task, request, inputs, final)
        except asyncio.CancelledError:
            if not self.closing:
                db.finish(task.task_id, "cancelled", error="任务已中断")
            raise
        except Exception:
            logger.exception("Design workflow failed for %s", task.task_id)
            db.finish(task.task_id, "failed", error="工作流执行失败。可在会话中查看执行记录或重新提交。")

    def complete(self, task, request, inputs, final):
        db = self.store
        keys = ("design_request", "decision_source", "agent_plan", "execution_plan", "intent", "literature", "strains", "features",
                "candidates", "interactions", "interaction_explanation", "baseline", "comparison",
                "plans", "evaluations", "audit", "audit_emphasis", "scoring_version",
                "scoring_config", "sensitivity", "removal_comparison", "search_range", "research", "research_plan")
        intermediate = {key: jsonable_encoder(final[key]) for key in keys if key in final}
        if final["execution_plan"].route in {"chat", "knowledge"}:
            intermediate["pending_task_id"] = inputs.get("pending_task_id")
            focus = inputs.get("focus")
            intermediate["focus_community_id"] = focus.community_id if focus else None
        if final.get("design_request") and final["design_request"].needs_clarification:
            focus = inputs.get("focus")
            prior = inputs.get("pending_requirement", "")
            intermediate["request_context"] = (prior + "\n" + request.user_requirement).strip()[-4800:]
            intermediate["focus_community_id"] = focus.community_id if focus else None
            db.finish(task.task_id, "clarification", intermediate_results=intermediate, reply=final["reply"])
            return
        report = final.get("report")
        saved = db.finish(
            task.task_id, "completed", intermediate_results=intermediate,
            final_report=report, reply=final["reply"],
        )
        if self.research_files and saved.task_status == "completed":
            try:
                self.research_files.refresh(task.task_id)
            except (OSError, FilePolicyError):
                logger.warning("Research workspace mirror could not be refreshed for task %s", task.task_id)
        if report and saved.task_status == "completed":
            # The API always serves the transactionally published report in SQLite.
            path = db.reports / f"{task.task_id}.md"
            temporary = path.with_suffix(".tmp")
            try:
                temporary.write_text(report, encoding="utf-8")
                temporary.replace(path)
            except OSError:
                logger.warning("Markdown file could not be written for task %s", task.task_id)
