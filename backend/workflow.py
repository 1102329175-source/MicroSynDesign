import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from typing_extensions import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from pydantic import TypeAdapter

from backend.agents.registry import AGENTS
from backend.agents.runner import AgentRun
from backend.config import Settings
from backend.llm.client import LLMClient
from backend import research_workflow, strain_workflow
from backend.schemas import (
    AgentKey, Candidate, Community, DesignRequest, ExecutionPlan, Intent, Interaction,
    LiteratureResult, RemovalComparison, ResearchDomain, ReviewResult, Scores, Strain,
)
from backend.simulation import SimulationConfig, get_simulation_profile, historical_profile
from backend.tools.computation import RELATIONS, SCENARIOS, analyze_metabolic_interaction, preference_sensitivity, weight_grid
from backend.tools.intent import fallback_request, prepare_request
from backend.tools.knowledge import answer_knowledge, catalog, eligible_strains
from backend.trace import input_summary, output_summary


class DesignState(TypedDict, total=False):
    task_id: str
    requirement: str
    source_task_id: str
    previous_intent: Intent | None
    previous_literature: LiteratureResult
    previous_strains: list[Strain]
    previous_interactions: list[Interaction]
    previous_scoring_config: dict
    conversation: list[dict[str, str]]
    pending_request: DesignRequest
    pending_task_id: str
    pending_requirement: str
    focus: Community | None
    design_request: DesignRequest
    decision_source: str
    intent: Intent
    agent_plan: list[AgentKey]
    execution_plan: ExecutionPlan
    removed_target: str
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
    scoring_config: dict
    search_range: dict
    sensitivity: dict
    removal_comparison: RemovalComparison
    reply: str
    report: str
    research_mode: bool
    strain_research: bool
    research_domain: ResearchDomain | None
    strain_draft: dict
    research_plan: dict
    research_draft: dict
    research: dict


NODE_OUTPUT = TypeAdapter(DesignState)


async def master(run: AgentRun):
    state = run.state
    text = state["requirement"]
    config = state["simulation"]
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
        "conversation": state.get("conversation", []),
        "catalog_capacity": {scene: len(eligible_strains(scene)) for scene in SCENARIOS},
    })
    selected_by = "model" if proposed else "fallback" if run.client else "rules"
    proposed = proposed or fallback_request(text, previous, pending, config)
    run.emit("agent_progress", "running", "正在核对执行计划与会话约束")
    request, intent, plan, target = prepare_request(
        proposed, text, combined, previous, focus, pending, selected_by,
        bool(state.get("previous_literature")),
        config,
    )
    result = {"design_request": request, "agent_plan": plan.agents, "execution_plan": plan, "decision_source": selected_by}
    if plan.route == "chat":
        reply = request.chat_reply.strip()
        await emit_answer(run, reply.split("\n\n"))
        return {**result, "reply": reply}, "已回复对话"
    if not intent:
        question = request.clarification_question or "请补充模拟设计需求。"
        run.emit("clarification_required", "clarification", question)
        run.emit("message_delta", "running", question, text=question)
        return {**result, "reply": question}, "等待用户补充需求"
    result["intent"] = intent
    if intent.action != "knowledge":
        previous_config = state.get("previous_scoring_config", {})
        if intent.action == "explain":
            result["scoring_config"] = previous_config
        elif intent.action == "remove" and historical_profile(previous_config):
            result["scoring_config"] = previous_config
        else:
            result["scoring_config"] = config.model_dump()
    if target:
        result["removed_target"] = target
    if plan.evidence == "reuse":
        result["literature"] = state.get("previous_literature", LiteratureResult(papers=[], retrieval="local"))
    elif plan.evidence == "none":
        result["literature"] = LiteratureResult(papers=[], retrieval="local")
    return result, f"已确定执行路径 {plan.route} · {selected_by}"


async def literature(run: AgentRun):
    intent = run.state["intent"]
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
            + (f" · 模拟通路 {'、'.join(item.pathways)}" if item.pathways else "")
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


async def load_focus(state: DesignState) -> dict:
    focus = state["focus"]
    if focus is None:
        raise ValueError("Validated plan requires a historical community")
    ids = {member.strain_id for member in focus.members}
    known = {item.strain_id: item for item in catalog()}
    previous = {item.strain_id: item for item in state.get("previous_strains", [])}
    strains = [previous.get(member.strain_id, known[member.strain_id]) for member in focus.members]
    network = state.get("previous_interactions")
    if network is None:
        network = analyze_metabolic_interaction(strains)
    edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
    return {"strains": strains, "interactions": edges}


async def explain_focus(state: DesignState) -> dict:
    focus = state["focus"]
    data = await load_focus(state)
    roles = "、".join(f"{m.name}承担{m.role}" for m in focus.members)
    return {
        **data, "plans": [focus], "evaluations": 0,
        "comparison": f"所选方案包含 {roles}。{focus.design_rationale}本轮沿用该方案的权重和原评分。",
    }


async def prediction(run: AgentRun):
    result = await run.invoke("predict_community_function")
    baseline = result.baseline
    note = f"等权基线综合分 {baseline.overall:.2f}" if baseline else "当前样本池不足以构造等权基线"
    return {"baseline": baseline, "comparison": result.comparison}, note


async def removal(run: AgentRun):
    run.state.update(await load_focus(run.state))
    comparison = await run.invoke("compare_removal")
    return {
        "strains": run.state["strains"], "interactions": run.state["interactions"],
        "removal_comparison": comparison, "comparison": comparison.comparison,
        "plans": [comparison.after], "evaluations": 0,
    }, "已重算原成员与移除后成员，未启动组合枚举"


async def optimization(run: AgentRun):
    result = await run.invoke("optimize_community")
    plans, count = result.plans, result.evaluations
    intent, config, focus = (run.state.get(key) for key in ("intent", "simulation", "focus"))
    scope = {
        "member_count": intent.member_count,
        "excluded": sorted(intent.excluded),
        "avoid_members": sorted(m.strain_id for m in focus.members) if focus and intent.action == "alternative" else [],
        "candidate_count": len(run.state["strains"]),
        "grid_size": len(weight_grid(intent.member_count, config)),
        "result_limit": config.result_limit,
    }
    return {"plans": plans, "evaluations": count, "search_range": scope}, (
        f"评估 {count} 个权重组合 · 保留 {len(plans)} 个方案"
    )


async def finalize(run: AgentRun):
    state = run.state
    intent, plans = state["intent"], state.get("plans", [])
    audit = await run.invoke("review")
    state["audit"] = audit
    if intent.action == "knowledge":
        reply = answer_knowledge(state["design_request"].knowledge_topic, state["literature"])
        await emit_answer(run, reply.split("\n\n"))
        return {"audit": audit, "reply": reply}, "已校验参考资料并返回概念说明"
    annotation = await run.annotate({
        "plan_count": len(plans), "scoring_version": state["simulation"].version, "audit": audit,
    }) if intent.action in {"design", "alternative"} else None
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
        summary = (f"当前{top.name}由 {members} 组成。" if intent.action in {"explain", "remove"} else
                   f"本轮得到 {len(plans)} 个模拟方案。综合分最高的方案由 {members} 组成。{top.design_rationale}")
        paragraphs += [
            summary,
            f"功能规则分 **{top.predicted_function.function:.2f}**，"
            f"稳定性指标 **{top.predicted_function.stability:.2f}**。完整计算和方法背景见设计报告。",
        ]
    else:
        paragraphs.append("当前模拟样本池无法满足该成员数及排除条件。可以减少成员数或切换演示情景。")
    await emit_answer(run, paragraphs)
    scoring = state["scoring_config"]
    config = state["report_simulation"]
    sensitivity = preference_sensitivity(plans, config) if config else {}
    state.update(scoring_config=scoring, sensitivity=sensitivity)
    report = await run.invoke("generate_design_report")
    return {
        "audit": audit, "audit_emphasis": topics, "report": report, "reply": "\n\n".join(paragraphs),
        "scoring_version": scoring.get("version", "unrecorded"), "scoring_config": scoring,
        "sensitivity": sensitivity,
    }, "已核对证据标签并生成 Markdown"


async def emit_answer(run: AgentRun, paragraphs: list[str]) -> None:
    for index, paragraph in enumerate(paragraphs):
        text = paragraph if index == 0 else "\n\n" + paragraph
        run.emit("message_delta", "running", text, text=text)
        await asyncio.sleep(0)


Node = Callable[[AgentRun], Awaitable[tuple[dict, str]]]


def traced(key: AgentKey, node: Node, settings: Settings, client: LLMClient | None, config: SimulationConfig,
           research_context=None):
    async def execute(state: DesignState):
        active_client = client if key == "master" or (
            state.get("intent") is not None and state["intent"].selected_by == "model"
        ) else None
        snapshot = historical_profile(state.get("scoring_config", {}))
        context = {
            **state, "literature_online": settings.literature_online,
            "simulation": snapshot or config, "report_simulation": snapshot,
        }
        if state.get("research_mode"):
            context.update(research_context or {})
        run = AgentRun(key, context, get_stream_writer(), active_client)
        run.emit("agent_started", "running", run.config.description, snapshot=input_summary(state))
        try:
            result, detail = await node(run)
            result = NODE_OUTPUT.validate_python(result)
        except Exception:
            run.emit("agent_failed", "failed", "节点执行失败")
            raise
        run.emit("agent_completed", "completed", detail, snapshot=output_summary(result))
        return result

    return execute


def build_graph(settings: Settings, checkpointer, client: LLMClient | None = None, *, research_context=None):
    graph = StateGraph(DesignState)
    config = get_simulation_profile(settings.scoring_profile)
    nodes = {
        "master": master, "literature": literature, "strain": strain, "interaction": interaction,
        "prediction": prediction, "optimization": optimization, "review": finalize,
    }
    for key, node in nodes.items():
        graph.add_node(key, traced(key, node, settings, client, config))
    graph.add_node("strain_reused", traced("strain", strain, settings, client, config))
    graph.add_node("knowledge_literature", traced("literature", literature, settings, client, config))
    graph.add_node("explain_focus", explain_focus)
    graph.add_node("removal", traced("prediction", removal, settings, client, config))
    graph.add_node("research_plan", traced("master", research_workflow.plan, settings, None, config, research_context))
    graph.add_node("research_literature", traced("literature", research_workflow.literature, settings, None, config, research_context))
    graph.add_node("research_review", traced("review", research_workflow.review, settings, None, config, research_context))
    for node, key, step in (("strain_plan", "master", strain_workflow.plan),
                            ("strain_lookup", "strain", strain_workflow.strain),
                            ("strain_review", "review", strain_workflow.review)):
        graph.add_node(node, traced(key, step, settings, None, config, research_context))

    def entry(state):
        if state.get("strain_research"):
            return "strain_plan"
        return "research_plan" if state.get("research_mode") else "master"

    graph.add_conditional_edges(START, entry, {node: node for node in ("strain_plan", "research_plan", "master")})
    graph.add_edge("strain_plan", "strain_lookup")
    graph.add_edge("strain_lookup", "strain_review")
    graph.add_edge("strain_review", END)
    graph.add_edge("research_plan", "research_literature")
    graph.add_edge("research_literature", "research_review")
    graph.add_edge("research_review", END)

    def route(state: DesignState):
        plan = state["execution_plan"]
        if plan.route in {"clarification", "chat"}:
            return ["stop"]
        if plan.route == "explain":
            return ["explain_focus"]
        if plan.route == "remove":
            return ["removal"]
        if plan.route == "knowledge":
            return ["knowledge_literature" if plan.evidence == "search" else "review"]
        return ["strain_reused"] if plan.evidence == "reuse" else ["literature", "strain"]

    graph.add_conditional_edges(
        "master", route, {"stop": END, **{key: key for key in (
            "explain_focus", "removal", "knowledge_literature", "review", "strain_reused", "literature", "strain",
        )}},
    )
    graph.add_edge(["literature", "strain"], "interaction")
    graph.add_edge("strain_reused", "interaction")
    for node in ("explain_focus", "removal", "knowledge_literature"):
        graph.add_edge(node, "review")
    graph.add_edge("interaction", "prediction")
    graph.add_edge("prediction", "optimization")
    graph.add_edge("optimization", "review")
    graph.add_edge("review", END)
    return graph.compile(checkpointer=checkpointer)
