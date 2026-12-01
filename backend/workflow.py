from collections.abc import Awaitable, Callable
from functools import partial
from typing import TypedDict

import yaml
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, TypeAdapter

from backend.config import ROOT, Settings
from backend.schemas import (
    AgentKey, Community, Intent, Interaction, LiteratureResult, ReviewResult, Scores, Strain,
)
from backend.tools.computation import (
    SCENARIOS, analyze_metabolic_interaction, optimize_community, predict_community_function,
)
from backend.tools.intent import interpret
from backend.tools.knowledge import extract_strain_features, query_strain, search_literature
from backend.tools.report import generate_design_report, review


class AgentConfig(BaseModel):
    label: str
    tool: str
    description: str


AGENTS = TypeAdapter(dict[AgentKey, AgentConfig]).validate_python(
    yaml.safe_load((ROOT / "backend/agents.yaml").read_text(encoding="utf-8"))
)


class DesignState(TypedDict, total=False):
    task_id: str
    source_task_id: str
    requirement: str
    previous_intent: Intent | None
    focus: Community | None
    intent: Intent
    literature: LiteratureResult
    strains: list[Strain]
    features: dict
    interactions: list[Interaction]
    baseline: Scores | None
    comparison: str
    plans: list[Community]
    evaluations: int
    audit: ReviewResult
    reply: str
    report: str


async def master(state: DesignState, settings: Settings):
    intent = await interpret(state["requirement"], settings, state.get("previous_intent"), state.get("focus"))
    return {"intent": intent}, f"识别情景：{SCENARIOS[intent.scenario][0]} · 成员数 {intent.member_count} · 路由 {intent.selected_by}"


async def literature(_state: DesignState, settings: Settings):
    evidence = await search_literature(settings.literature_online)
    source = {"local": "本地书目", "online": "Europe PMC", "fallback": "在线检索回退到本地书目"}[evidence.retrieval]
    return {"literature": evidence}, f"{source} · {len(evidence.papers)} 条背景文献"


async def strain(state: DesignState):
    pool = query_strain(state["intent"])
    return {"strains": pool, "features": extract_strain_features(pool)}, f"载入 {len(pool)} 个模拟实体"


async def interaction(state: DesignState):
    edges = analyze_metabolic_interaction(state["strains"])
    return {"interactions": edges}, f"计算 {len(edges)} 条模拟关联"


async def prediction(state: DesignState):
    intent, pool = state["intent"], state["strains"]
    focus = state.get("focus")
    baseline = None
    comparison = ""
    if focus and intent.action == "remove" and focus.application_context == intent.scenario:
        by_id = {strain.strain_id: strain for strain in query_strain(intent.model_copy(update={"excluded": []}))}
        prior = [m for m in focus.members if m.strain_id in by_id]
        remaining = [m for m in prior if m.strain_id not in intent.excluded]
        lost = [m.strain_id for m in prior if m.strain_id in intent.excluded]

        def evaluate(members):
            entities = [by_id[m.strain_id] for m in members]
            total = sum(m.weight for m in members)
            weights = tuple(m.weight / total for m in members)
            return predict_community_function(entities, weights, analyze_metabolic_interaction(entities), intent)

        if lost and remaining:
            before, after = evaluate(prior), evaluate(remaining)
            comparison = (
                f"从所选模拟方案移除 { '、'.join(lost) } 后，按剩余权重重新归一化。"
                f"规则功能分 {before.function:.2f} → {after.function:.2f}，"
                f"稳定性指标 {before.stability:.2f} → {after.stability:.2f}。"
                "下方方案按当前成员数重新枚举。"
            )
        elif lost:
            comparison = "所选方案的成员均被排除，剩余方案无法评分。"
        else:
            comparison = "排除编号在所选方案中未命中。下方方案按更新后的样本池重新枚举。"
    elif focus and intent.action == "explain":
        roles = "、".join(f"{m.name}承担{m.role}" for m in focus.members)
        comparison = f"所选方案包含 {roles}。{focus.design_rationale}相对权重来自规则综合分的网格搜索。"
    elif focus and intent.action == "alternative":
        comparison = "替代搜索排除了所选方案的完整成员组合，保留当前情景和约束。"
    if len(pool) >= intent.member_count:
        group = pool[:intent.member_count]
        size = len(group)
        baseline = predict_community_function(group, (1 / size,) * size, analyze_metabolic_interaction(group), intent)
    note = f"等权基线综合分 {baseline.overall:.2f}" if baseline else "当前样本池不足以构造等权基线"
    return {"baseline": baseline, "comparison": comparison}, note


async def optimization(state: DesignState):
    intent, focus = state["intent"], state.get("focus")
    avoid = {m.strain_id for m in focus.members} if focus and intent.action == "alternative" else set()
    plans, count = optimize_community(state["strains"], state["interactions"], intent, avoid)
    return {"plans": plans, "evaluations": count}, f"评估 {count} 个权重组合 · 保留 {len(plans)} 个方案"


async def finalize(state: DesignState):
    intent, plans, pool = state["intent"], state["plans"], state["strains"]
    evidence = state["literature"]
    audit = review(pool, plans, evidence)
    report = generate_design_report(
        state["task_id"], state["requirement"], intent, pool, plans, evidence,
        audit, state["evaluations"], state["comparison"], state.get("source_task_id"),
    )
    scene = SCENARIOS[intent.scenario][0]
    intro = f"**Simulation · {scene}**\n\n"
    comparison = state["comparison"]
    if plans:
        top = plans[0]
        members = "、".join(f"{m.name}（{m.strain_id}，{m.weight:.0%}）" for m in top.members)
        conclusion = (
            f"本轮得到 {len(plans)} 个模拟方案。综合分最高的方案由 {members} 组成。"
            f"{top.design_rationale}\n\n"
            f"功能规则分 **{top.predicted_function.function:.2f}**，"
            f"稳定性指标 **{top.predicted_function.stability:.2f}**。完整计算和方法背景见设计报告。"
        )
    else:
        conclusion = "当前模拟样本池无法满足该成员数及排除条件。可以减少成员数或切换演示情景。"
    reply = intro + (comparison + "\n\n" if comparison else "") + conclusion
    return {"audit": audit, "report": report, "reply": reply}, "已核对证据标签并生成 Markdown"


Node = Callable[[DesignState], Awaitable[tuple[dict, str]]]


def traced(key: AgentKey, node: Node):
    async def run(state: DesignState):
        writer = get_stream_writer()
        config = AGENTS[key].model_dump()
        writer({"agent": key, **config, "status": "running", "detail": config["description"]})
        data, detail = await node(state)
        writer({"agent": key, **config, "status": "completed", "detail": detail})
        return data

    return run


def build_graph(settings: Settings, checkpointer):
    graph = StateGraph(DesignState)
    nodes = {
        "master": partial(master, settings=settings),
        "literature": partial(literature, settings=settings),
        "strain": strain, "interaction": interaction, "prediction": prediction,
        "optimization": optimization, "review": finalize,
    }
    previous = START
    for name, node in nodes.items():
        graph.add_node(name, traced(name, node))
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=checkpointer)
