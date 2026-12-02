import re

import yaml
from pydantic import BaseModel

from backend.config import ROOT
from backend.schemas import Action, AgentKey, Community, DesignRequest, ExecutionPlan, Intent, KnowledgeTopic, Preference, Scenario
from backend.simulation import SIMULATION, SimulationConfig
from backend.tools.computation import SCENARIOS
from backend.tools.knowledge import catalog, eligible_strains
from backend.tools.member_count import requested_count


class DemoRules(BaseModel):
    scene_terms: dict[Scenario, list[str]]
    action_terms: dict[Action, list[str]]
    preference_terms: dict[Preference, list[str]]
    knowledge_terms: dict[KnowledgeTopic, list[str]]


RULES = DemoRules.model_validate(yaml.safe_load((ROOT / "backend/demo_intent.yaml").read_text(encoding="utf-8")))
DESIGN_AGENTS: list[AgentKey] = ["literature", "strain", "interaction", "prediction", "optimization", "review"]
REMOVAL_PATTERN = "|".join(re.escape(term) for term in RULES.action_terms["remove"])
NO_REMOVAL = re.compile(r"(?:不要|不用|不需要|不想|别|不|do not|don't|never)\s*(?:" + REMOVAL_PATTERN + r")")


def inherited_preference(previous: Intent | None, config: SimulationConfig) -> Preference:
    if not previous:
        return "balanced"
    return min(config.preferences, key=lambda key: abs(config.preferences[key] - previous.stability_weight))


def knowledge_topic(text: str) -> KnowledgeTopic | None:
    content = text.lower()
    return next((key for key, words in RULES.knowledge_terms.items() if any(w in content for w in words)), None)


def design_exclusions(text: str) -> bool:
    exclusions = re.search(r"排除|不包含|不含|exclude|without", text)
    return bool(exclusions and (
        any(term in text for term in ("设计", "构建", "新建", "design")) or
        requested_count(text[:exclusions.start()]) is not None
    ))


def capacity_question(scene: Scenario, size: int, excluded: set[str], alternative: Community | None) -> str | None:
    available = {strain.strain_id for strain in eligible_strains(scene, excluded)}
    count = len(available)
    label = SCENARIOS[scene][0]
    if count < 2:
        return f"{label}按当前排除条件还剩 {count} 个 SIM 成员，组成群落至少需要 2 个。可以取消排除条件，或换一个场景。"
    if size < 2 or size > count:
        message = f"你指定了 {size} 个成员。{label}在当前条件下有 {count} 个可用 SIM 成员，可选 2 到 {count} 个。"
        message += f"可以回复“改成 {max(2, min(size, count))} 个”"
        if scene != "general" and count < size <= len(eligible_strains("general", excluded)):
            message += f"，也可以说“保持 {size} 个，换成通用场景”"
        return message + "。"
    if alternative and size == count and available == {member.strain_id for member in alternative.members}:
        return f"这 {count} 个候选已经全部在所选方案中，同人数只有这一组成员。可以调整成员数或切换场景再比较。"
    return None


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
    base = pending.member_count if pending else previous.member_count if previous else None
    member_count = requested_count(text, context_size=base)
    topic = knowledge_topic(text)
    if action == "knowledge" and topic is None:
        action = "chat"
    if action == "explain" and not topic and not any(term in content for term in (
        "方案", "组合", "成员", "选", "这组", "上一", "刚才", "它们", "这个", "为什么这样",
    )):
        action = "chat"
    if pending and pending.action == "remove" and not action and member_count is not None:
        action = "design"
    continuing = (pending or previous) and any(term in content for term in (
        "继续", "按原", "按刚才", "改", "就用", "换成", "之前", "就是", "保留", "sim-", "取消排除",
    ))
    design = scene or member_count is not None or preference or continuing or any(
        term in content for term in ("设计", "群落", "组合", "成员", "菌株", "design", "community")
    )
    action = action or ((pending.action if pending else "design") if design else "chat")
    return DesignRequest(
        action=action,
        scenario=scene or (pending.scenario if pending else None) or (previous.scenario if previous else None),
        target_function=pending.target_function if pending else "",
        application_context=pending.application_context if pending else "",
        member_count=member_count,
        stability_preference=preference or (pending.stability_preference if pending else inherited_preference(previous, config)),
        constraints=pending.constraints if pending else [],
        excluded_strains=[], needs_clarification=False,
        chat_reply=("当前使用本地规则，开放式回答需要连接语言模型。你仍然可以设计模拟群落、改变成员数，"
                    "或问我工作台怎样评分。") if action == "chat" else None,
        agents=(["literature", "review"] if any(term in content for term in ("文献", "出处", "doi")) else ["review"])
        if action == "knowledge" else [key for key in DESIGN_AGENTS if not (
            action == "alternative" and previous and key == "literature"
        )],
        knowledge_topic=topic if action == "knowledge" else None,
    )


def prepare_request(
    proposed: DesignRequest, text: str, combined_text: str, previous: Intent | None, focus: Community | None,
    pending: DesignRequest | None, selected_by: str, evidence_available: bool,
    config: SimulationConfig = SIMULATION,
) -> tuple[DesignRequest, Intent | None, ExecutionPlan, str | None]:
    stripped = text.lower()
    if proposed.action == "chat":
        plan = ExecutionPlan(route="chat", agents=[], evidence="none")
        return proposed.model_copy(update={
            "agents": [], "needs_clarification": False, "clarification_question": None,
            "member_count": None, "excluded_strains": [],
        }), None, plan, None
    clear_exclusions = any(term in stripped for term in ("取消排除", "清除排除", "解除排除", "不再排除"))
    exclusions_in_design = design_exclusions(stripped) or clear_exclusions
    removal = not exclusions_in_design and any(term in stripped for term in RULES.action_terms["remove"])
    base = pending.member_count if pending and pending.member_count is not None else (
        len(focus.members) if focus else previous.member_count if previous else None
    )
    explicit_count = requested_count(text, context_size=base)
    action = "remove" if removal or (
        pending and pending.action == "remove" and proposed.action in {"design", "remove"}
        and explicit_count is None and not any(term in stripped for term in ("设计", "design"))
    ) else proposed.action
    if action == "remove" and (exclusions_in_design or (not removal and explicit_count is not None)):
        action = "design"
    if action == "knowledge":
        search = "literature" in proposed.agents
        plan = ExecutionPlan(route=action, agents=["literature", "review"] if search else ["review"],
                             evidence="search" if search else "none")
        request = proposed.model_copy(update={
            "scenario": proposed.scenario or "general", "member_count": None, "excluded_strains": [],
            "needs_clarification": False, "clarification_question": None,
            "knowledge_topic": proposed.knowledge_topic or knowledge_topic(text) or "ecology", "agents": plan.agents,
        })
        return request, Intent(scenario=request.scenario, action=action, selected_by=selected_by), plan, None
    scene = proposed.scenario or (pending.scenario if pending else None) or (previous.scenario if previous else None)
    if focus and action in {"explain", "remove"}:
        scene = focus.application_context
    size = next(n for n in (explicit_count, proposed.member_count, base, 3) if n is not None)
    if pending and pending.member_count is not None and explicit_count is None and any(
        term in stripped for term in ("继续", "数量不变", "保持数量", "按原", "按刚才")
    ):
        size = pending.member_count
    if action in {"remove", "explain"}:
        size = len(focus.members) if focus else 3
    reference = {m.strain_id: m.name for m in focus.members} if focus else {}
    explicit = set(re.findall(r"(?<![A-Z0-9-])SIM-[0-9]{3}(?![A-Z0-9-])", text.upper()))
    explicit.update(key for key, name in reference.items() if name in text)
    excluded = set(previous.excluded if previous and previous.scenario == scene else [])
    if pending:
        excluded.update(pending.excluded_strains)
    if clear_exclusions:
        excluded = excluded - explicit if explicit else set()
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
        if clear_exclusions:
            requested = set()
        known = {item.strain_id for item in catalog()}
        if requested - known:
            question = "请确认排除编号。名单中含有未找到的 SIM 编号。"
        else:
            excluded.update(requested)
        if action in {"explain", "alternative"} and not focus:
            question = "请先选择一个已有的模拟方案，再发起这项对照。"
    if not scene:
        question = question or "你想模拟土壤养分转化、水环境循环，还是通用互补？"
    elif not question and action in {"design", "alternative"}:
        question = capacity_question(scene, size, excluded, focus if action == "alternative" else None)
    if not question and proposed.needs_clarification:
        if not (action in {"remove", "explain", "alternative"} and focus):
            hint = proposed.clarification_question
            count_question = hint and any(term in hint for term in ("成员", "菌株数", "几株", "数量", "几个"))
            if not (count_question and (explicit_count is not None or base is not None)):
                question = hint or "你想比较哪个情景，或者希望调整哪项条件？"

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
    inherited = (pending.stability_preference if pending else None) or inherited_preference(previous, config)
    preference = proposed.stability_preference or inherited
    if base is not None and explicit_count is not None and not any(
        word in stripped for word in ("稳", "功能", "均衡", "平衡", "兼顾", "优先", "偏好", "stability", "function", "balanced")
    ):
        preference = inherited
    request = proposed.model_copy(update={
        "action": action, "scenario": scene, "member_count": size,
        "target_function": proposed.target_function if proposed.target_function and proposed.target_function in combined_text else (
            SCENARIOS[scene][1] if scene else ""
        ),
        "application_context": proposed.application_context if proposed.application_context and proposed.application_context in combined_text else (
            SCENARIOS[scene][0] if scene else ""
        ),
        "constraints": [item for item in proposed.constraints if item and item in combined_text],
        "stability_preference": preference,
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
