import re

import yaml
from pydantic import BaseModel

from backend.config import ROOT
from backend.schemas import Action, AgentKey, Community, DesignRequest, ExecutionPlan, Intent, KnowledgeTopic, Preference, Scenario
from backend.simulation import SIMULATION, SimulationConfig
from backend.tools.computation import SCENARIOS
from backend.tools.knowledge import catalog


class DemoRules(BaseModel):
    scene_terms: dict[Scenario, list[str]]
    action_terms: dict[Action, list[str]]
    preference_terms: dict[Preference, list[str]]
    knowledge_terms: dict[KnowledgeTopic, list[str]]


RULES = DemoRules.model_validate(yaml.safe_load((ROOT / "backend/demo_intent.yaml").read_text(encoding="utf-8")))
DESIGN_AGENTS: list[AgentKey] = ["literature", "strain", "interaction", "prediction", "optimization", "review"]
SIZES = {"两": 2, "二": 2, "三": 3, "四": 4, "2": 2, "3": 3, "4": 4}
REMOVAL_PATTERN = "|".join(re.escape(term) for term in RULES.action_terms["remove"])
NO_REMOVAL = re.compile(r"(?:不要|不用|不需要|不想|别|不|do not|don't|never)\s*(?:" + REMOVAL_PATTERN + r")")


def inherited_preference(previous: Intent | None, config: SimulationConfig) -> Preference:
    if not previous:
        return "balanced"
    return min(config.preferences, key=lambda key: abs(config.preferences[key] - previous.stability_weight))


def knowledge_topic(text: str) -> KnowledgeTopic:
    content = text.lower()
    return next((key for key, words in RULES.knowledge_terms.items() if any(w in content for w in words)), "ecology")


def design_exclusions(text: str) -> bool:
    return any(term in text for term in ("设计", "构建", "新建", "design")) and any(
        term in text for term in ("排除", "不包含", "不含", "exclude", "without")
    )


def fallback_request(
    text: str, previous: Intent | None, pending: DesignRequest | None,
    config: SimulationConfig = SIMULATION,
) -> DesignRequest:
    content = text.lower()
    scene = next((key for key, words in RULES.scene_terms.items() if any(w in content for w in words)), None)
    action = next((key for key, words in RULES.action_terms.items() if any(w in content for w in words)), None)
    if design_exclusions(content):
        action = "design"
    preference = next(
        (key for key, words in RULES.preference_terms.items() if any(w in content for w in words)), None,
    )
    size = re.search(r"(?<![0-9])([0-9]{1,3}|[一两二三四五六七八九十])\s*(?:个|株|种)?\s*(?:菌株|成员|模块)", content)
    member_count = SIZES.get(size.group(1)) if size else (pending.member_count if pending else None)
    invalid_size = size is not None and member_count is None
    return DesignRequest(
        action=action or (pending.action if pending else "design"),
        scenario=scene or (pending.scenario if pending else None) or (previous.scenario if previous else None),
        target_function=pending.target_function if pending else "",
        application_context=pending.application_context if pending else "",
        member_count=member_count,
        stability_preference=preference or (pending.stability_preference if pending else inherited_preference(previous, config)),
        constraints=pending.constraints if pending else [],
        excluded_strains=[], needs_clarification=invalid_size, clarification_question="成员数" if invalid_size else None,
        agents=(["literature", "review"] if any(term in content for term in ("文献", "出处", "doi")) else ["review"])
        if action == "knowledge" else [key for key in DESIGN_AGENTS if not (
            action == "alternative" and previous and key == "literature"
        )],
        knowledge_topic=knowledge_topic(text) if action == "knowledge" else None,
    )


def prepare_request(
    proposed: DesignRequest, text: str, combined_text: str, previous: Intent | None, focus: Community | None,
    pending: DesignRequest | None, selected_by: str, evidence_available: bool,
    config: SimulationConfig = SIMULATION,
) -> tuple[DesignRequest, Intent | None, ExecutionPlan, str | None]:
    stripped = text.lower()
    exclusions_in_design = design_exclusions(stripped)
    removal = not exclusions_in_design and any(term in stripped for term in RULES.action_terms["remove"])
    action = "remove" if removal or (
        pending and pending.action == "remove" and proposed.action != "knowledge"
        and not any(term in stripped for term in ("重新设计", "新建设计", "new design"))
    ) else proposed.action
    if exclusions_in_design and action == "remove":
        action = "design"
    if action == "knowledge":
        search = "literature" in proposed.agents
        plan = ExecutionPlan(route=action, agents=["literature", "review"] if search else ["review"],
                             evidence="search" if search else "none")
        request = proposed.model_copy(update={
            "scenario": proposed.scenario or "general", "member_count": None, "excluded_strains": [],
            "needs_clarification": False, "clarification_question": None,
            "knowledge_topic": proposed.knowledge_topic or knowledge_topic(text), "agents": plan.agents,
        })
        return request, Intent(scenario=request.scenario, action=action, selected_by=selected_by), plan, None
    scene = proposed.scenario or (pending.scenario if pending else None) or (previous.scenario if previous else None)
    if focus and action in {"explain", "remove"}:
        scene = focus.application_context
    size = proposed.member_count or (pending.member_count if pending else None) or (previous.member_count if previous else 3)
    reference = {m.strain_id: m.name for m in focus.members} if focus else {}
    explicit = set(re.findall(r"(?<![A-Z0-9-])SIM-[0-9]{3}(?![A-Z0-9-])", text.upper()))
    explicit.update(key for key, name in reference.items() if name in text)
    inherit = previous.excluded if previous and previous.scenario == scene else []
    excluded = set(inherit)
    question = None
    target = None
    if action == "remove":
        if NO_REMOVAL.search(stripped) or (not removal and any(
            term in stripped for term in ("保留", "不是", "并非", "keep", "retain")
        )):
            question = "请确认要保留当前成员，还是指定一个成员做移除对照？"
        elif len(explicit) != 1 or not explicit <= reference.keys():
            choices = "、".join(f"{name}（{key}）" for key, name in reference.items())
            question = f"请告诉我要从所选模拟方案移除哪一个成员。可选成员为 {choices}。" if choices else (
                "请先选定一个已完成的模拟方案，并写明要移除的成员名称或 SIM 编号。"
            )
        elif len(reference) == 1:
            question = "所选对照只剩一位成员。请选择包含至少两位成员的历史方案。"
        else:
            target = next(iter(explicit))
            excluded.add(target)
    else:
        requested = explicit if exclusions_in_design else explicit & set(proposed.excluded_strains)
        known = {item.strain_id for item in catalog()}
        if requested - known:
            question = "请确认排除编号。名单中含有未找到的 SIM 编号。"
        else:
            excluded.update(requested)
        if action in {"explain", "alternative"} and not focus:
            question = "请先选择一个已有的模拟方案，再发起这项对照。"
    if not scene:
        question = question or "你想模拟土壤养分转化、水环境循环，还是通用互补？"
    if not question and proposed.needs_clarification:
        # Natural-language detail stays in request metadata. Questions sent to the user
        # use the workspace's simulation vocabulary.
        if not (action in {"remove", "explain", "alternative"} and focus):
            hint = proposed.clarification_question or ""
            if any(term in hint for term in ("成员数", "几个成员", "几位成员", "多少成员", "几株")):
                question = "你希望方案包含两个、三个还是四个模拟成员？"
            elif "偏好" in hint or "优先" in hint:
                question = "你想优先比较功能分、稳定性指标，还是两者兼顾？"
            else:
                question = "请补充演示目标或限制，例如情景、成员数量或功能与稳定性的偏好。"

    if question:
        plan = ExecutionPlan(route="clarification", agents=[], evidence="none")
    elif action in {"explain", "remove"}:
        plan = ExecutionPlan(route=action, agents=(["prediction"] if action == "remove" else []) + ["review"],
                             evidence="reuse")
    else:
        reuse = (action == "alternative" and previous and previous.scenario == scene
                 and evidence_available and "literature" not in proposed.agents)
        plan = ExecutionPlan(route=action, agents=[key for key in DESIGN_AGENTS if key != "literature" or not reuse],
                             evidence="reuse" if reuse else "search")
    request = proposed.model_copy(update={
        "action": action, "scenario": scene, "member_count": size,
        "target_function": proposed.target_function if proposed.target_function and proposed.target_function in combined_text else (
            SCENARIOS[scene][1] if scene else ""
        ),
        "application_context": proposed.application_context if proposed.application_context and proposed.application_context in combined_text else (
            SCENARIOS[scene][0] if scene else ""
        ),
        "constraints": [item for item in proposed.constraints if item and item in combined_text],
        "stability_preference": proposed.stability_preference or (
            pending.stability_preference if pending else None
        ) or inherited_preference(previous, config),
        "excluded_strains": sorted(excluded), "needs_clarification": bool(question),
        "clarification_question": question, "agents": plan.agents,
    })
    if question:
        return request, None, plan, None
    intent = Intent(
        scenario=scene, action=action, member_count=size, selected_by=selected_by,
        stability_weight=previous.stability_weight if previous and action in {"remove", "explain"} else (
            config.preferences[request.stability_preference]
        ), excluded=sorted(excluded),
    )
    return request, intent, plan, target
