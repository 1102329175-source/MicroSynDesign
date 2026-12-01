import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from backend.agents.registry import AGENTS
from backend.agents.runner import AgentRun
from backend.config import Settings
from backend.llm.client import LLMClient
from backend.schemas import (
    AgentKey, Candidate, Community, DesignRequest, Intent, Interaction,
    LiteratureResult, ReviewResult, Scores, Strain,
)
from backend.simulation import SIMULATION
from backend.tools.computation import RELATIONS, SCENARIOS
from backend.tools.intent import fallback_request, prepare_request


class DesignState(TypedDict, total=False):
    task_id: str
    requirement: str
    source_task_id: str
    previous_intent: Intent | None
    previous_literature: LiteratureResult
    pending_request: DesignRequest
    pending_requirement: str
    focus: Community | None
    design_request: DesignRequest
    decision_source: str
    intent: Intent
    agent_plan: list[AgentKey]
    literature: LiteratureResult
    strains: list[Strain]
    candidates: list[Candidate]
    features: dict
    interactions: list[Interaction]
    interaction_explanation: str
    baseline: Scores | None
    comparison: str
    plans: list[Community]
    evaluations: int
    audit: ReviewResult
    audit_emphasis: list[str]
    scoring_version: str
    reply: str
    report: str


async def master(run: AgentRun):
    state = run.state
    text = state["requirement"]
    previous, focus, pending = (state.get(key) for key in ("previous_intent", "focus", "pending_request"))
    combined = state.get("pending_requirement", "")
    combined = combined + "\n" + text if combined else text
    proposed = await run.annotate({
        "user_requirement": text,
        "previous_intent": previous,
        "focus": {"members": focus.members, "scenario": focus.application_context} if focus else None,
        "pending_request": pending,
        "pending_requirement": state.get("pending_requirement"),
        "can_reuse_papers": bool(state.get("previous_literature")),
    })
    selected_by = "model" if proposed else "fallback" if run.client else "rules"
    proposed = proposed or fallback_request(text, previous, pending)
    prior_scene = previous.scenario if previous else None
    request, intent, plan = prepare_request(
        proposed, text, combined, previous, focus, pending, selected_by,
        bool(state.get("previous_literature") and (proposed.scenario or prior_scene) == prior_scene),
    )
    result = {"design_request": request, "agent_plan": plan, "decision_source": selected_by}
    if not intent:
        question = request.clarification_question or "请补充模拟设计需求。"
        run.emit("clarification_required", "clarification", question)
        run.emit("message_delta", "running", question, text=question)
        return {**result, "reply": question}, "等待用户补充需求"
    return {**result, "intent": intent}, (
        f"已解析 {SCENARIOS[intent.scenario][0]} · {intent.member_count} 位成员 · {selected_by}"
    )


async def literature(run: AgentRun):
    intent = run.state["intent"]
    if "literature" not in run.state["agent_plan"]:
        return {"literature": run.state["previous_literature"]}, "复用同情景已保存的文献记录"
    annotation = await run.annotate({
        "scenario": intent.scenario, "target": SCENARIOS[intent.scenario][1],
    }, "search_literature")
    evidence = await run.invoke("search_literature")
    if annotation:
        indices = list(dict.fromkeys(i for i in annotation.paper_indices if 0 <= i < len(evidence.papers)))
        evidence = evidence.model_copy(update={"highlighted": indices})
    source = {"local": "本地书目", "online": "Europe PMC", "fallback": "在线检索回退到本地书目"}[evidence.retrieval]
    return {"literature": evidence}, f"{source} · {len(evidence.papers)} 条资料"


async def strain(run: AgentRun):
    intent = run.state["intent"]
    annotation = await run.annotate({"intent": intent}, "query_strain")
    pool = await run.invoke("query_strain")
    run.state["strains"] = pool
    features = await run.invoke("extract_strain_features")
    priority = set(annotation.priority_ids) if annotation else set()
    candidates = [
        Candidate(strain=item, prioritized=item.strain_id in priority, reason=(
            ("当前情景角色" if item.scenario == intent.scenario else "跨情景共享角色"
             if item.scenario == "general" else "通用情景可用角色") + f" · {item.role} · Simulation"
        ))
        for item in pool
    ]
    return {"strains": pool, "candidates": candidates, "features": features}, f"读取 {len(pool)} 个模拟档案"


async def interaction(run: AgentRun):
    annotation = await run.annotate({"candidate_count": len(run.state["strains"])}, "analyze_metabolic_interaction")
    edges = await run.invoke("analyze_metabolic_interaction")
    counts = Counter(e.interaction_type for e in edges)
    focus = list(dict.fromkeys(annotation.focus)) if annotation else []
    ordered = [kind for kind in dict.fromkeys([*focus, *counts]) if counts[kind]]
    explanation = "候选池抽象规则产生 " + "、".join(f"{RELATIONS[kind]} {counts[kind]} 条" for kind in ordered) + "。"
    if not ordered:
        explanation = "当前候选池没有可比较的模拟互作。"
    return {"interactions": edges, "interaction_explanation": explanation}, explanation


async def prediction(run: AgentRun):
    result = await run.invoke("predict_community_function")
    baseline = result.baseline
    note = f"等权基线综合分 {baseline.overall:.2f}" if baseline else "当前样本池不足以构造等权基线"
    return {"baseline": baseline, "comparison": result.comparison}, note


async def optimization(run: AgentRun):
    result = await run.invoke("optimize_community")
    plans, count = result.plans, result.evaluations
    return {"plans": plans, "evaluations": count}, f"评估 {count} 个权重组合 · 保留 {len(plans)} 个方案"


async def finalize(run: AgentRun):
    state = run.state
    intent, plans = state["intent"], state["plans"]
    annotation = await run.annotate({"plan_count": len(plans), "scoring_version": SIMULATION.version}, "review")
    audit = await run.invoke("review")
    state["audit"] = audit
    emphasis = {
        "source": "来源可追溯", "interaction": "边来自确定性规则",
        "weights": "成员权重归一化", "simulation": "明确 Simulation 与文献证据边界",
    }
    topics = [emphasis[topic] for topic in dict.fromkeys(annotation.emphasis)] if annotation else []
    if topics:
        audit = audit.model_copy(update={"checks": [*audit.checks, "审核关注项为 " + "、".join(topics) + "。"]})
        state["audit"] = audit

    scene = SCENARIOS[intent.scenario][0]
    paragraphs = [f"**Simulation · {scene}**"]
    if state["comparison"]:
        paragraphs.append(state["comparison"])
    if plans:
        top = plans[0]
        members = "、".join(f"{m.name}（{m.strain_id}，{m.weight:.0%}）" for m in top.members)
        paragraphs += [
            f"本轮得到 {len(plans)} 个模拟方案。综合分最高的方案由 {members} 组成。{top.design_rationale}",
            f"功能规则分 **{top.predicted_function.function:.2f}**，"
            f"稳定性指标 **{top.predicted_function.stability:.2f}**。完整计算和方法背景见设计报告。",
        ]
    else:
        paragraphs.append("当前模拟样本池无法满足该成员数及排除条件。可以减少成员数或切换演示情景。")
    for index, paragraph in enumerate(paragraphs):
        text = paragraph if index == 0 else "\n\n" + paragraph
        run.emit("message_delta", "running", text, text=text)
        await asyncio.sleep(0)
    report = await run.invoke("generate_design_report")
    return {
        "audit": audit, "audit_emphasis": topics, "report": report, "reply": "\n\n".join(paragraphs),
        "scoring_version": SIMULATION.version,
    }, "已核对证据标签并生成 Markdown"


Node = Callable[[AgentRun], Awaitable[tuple[dict, str]]]


def traced(key: AgentKey, node: Node, settings: Settings, client: LLMClient | None):
    async def execute(state: DesignState):
        active_client = client if key == "master" or (
            state.get("intent") is not None and state["intent"].selected_by == "model"
        ) else None
        run = AgentRun(key, {**state, "literature_online": settings.literature_online}, get_stream_writer(), active_client)
        run.emit("agent_started", "running", run.config.description)
        try:
            result, detail = await node(run)
        except Exception:
            run.emit("agent_failed", "failed", "节点执行失败")
            raise
        run.emit("agent_completed", "completed", detail)
        return result

    return execute


def build_graph(settings: Settings, checkpointer, client: LLMClient | None = None):
    graph = StateGraph(DesignState)
    nodes = {
        "master": master, "literature": literature, "strain": strain, "interaction": interaction,
        "prediction": prediction, "optimization": optimization, "review": finalize,
    }
    for key, node in nodes.items():
        graph.add_node(key, traced(key, node, settings, client))
    graph.add_edge(START, "master")
    graph.add_conditional_edges(
        "master", lambda state: ["stop"] if state["design_request"].needs_clarification else ["literature", "strain"],
        {"stop": END, "literature": "literature", "strain": "strain"},
    )
    graph.add_edge(["literature", "strain"], "interaction")
    graph.add_edge("interaction", "prediction")
    graph.add_edge("prediction", "optimization")
    graph.add_edge("optimization", "review")
    graph.add_edge("review", END)
    return graph.compile(checkpointer=checkpointer)
