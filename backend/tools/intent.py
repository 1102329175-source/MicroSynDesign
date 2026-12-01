import re

import yaml
from pydantic import BaseModel

from backend.config import ROOT
from backend.schemas import Action, AgentKey, Community, DesignRequest, Intent, Preference, Scenario
from backend.simulation import SIMULATION
from backend.tools.computation import SCENARIOS


class DemoRules(BaseModel):
    scene_terms: dict[Scenario, list[str]]
    action_terms: dict[Action, list[str]]
    preference_terms: dict[Preference, list[str]]


RULES = DemoRules.model_validate(yaml.safe_load((ROOT / "backend/demo_intent.yaml").read_text(encoding="utf-8")))
DESIGN_AGENTS: list[AgentKey] = ["literature", "strain", "interaction", "prediction", "optimization", "review"]
SIZES = {"两": 2, "二": 2, "三": 3, "四": 4, "2": 2, "3": 3, "4": 4}
REMOVAL_PATTERN = "|".join(re.escape(term) for term in RULES.action_terms["remove"])
NO_REMOVAL = re.compile(r"(?:不要|不用|不需要|不想|别|不|do not|don't|never)\s*(?:" + REMOVAL_PATTERN + r")")


def inherited_preference(previous: Intent | None) -> Preference:
    if not previous:
        return "balanced"
    return min(SIMULATION.preferences, key=lambda key: abs(SIMULATION.preferences[key] - previous.stability_weight))


def fallback_request(
    text: str, previous: Intent | None, pending: DesignRequest | None,
) -> DesignRequest:
    content = text.lower()
    scene = next((key for key, words in RULES.scene_terms.items() if any(w in content for w in words)), None)
    action = next((key for key, words in RULES.action_terms.items() if any(w in content for w in words)), None)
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
        stability_preference=preference or (pending.stability_preference if pending else inherited_preference(previous)),
        constraints=pending.constraints if pending else [],
        excluded_strains=[], needs_clarification=invalid_size, clarification_question="成员数" if invalid_size else None,
        agents=list(DESIGN_AGENTS),
    )


def prepare_request(
    proposed: DesignRequest, text: str, combined_text: str, previous: Intent | None, focus: Community | None,
    pending: DesignRequest | None, selected_by: str, reuse_available: bool,
) -> tuple[DesignRequest, Intent | None, list[AgentKey]]:
    stripped = text.lower()
    removal = any(term in stripped for term in RULES.action_terms["remove"])
    action = "remove" if removal or (pending and pending.action == "remove") else proposed.action
    scene = proposed.scenario or (pending.scenario if pending else None) or (previous.scenario if previous else None)
    size = proposed.member_count or (pending.member_count if pending else None) or (previous.member_count if previous else 3)
    reference = {m.strain_id: m.name for m in focus.members} if focus else {}
    explicit = set(re.findall(r"(?<![A-Z0-9-])SIM-[0-9]{3}(?![A-Z0-9-])", text.upper()))
    explicit.update(key for key, name in reference.items() if name in text)
    inherit = previous.excluded if previous and previous.scenario == scene else []
    excluded = set(inherit)
    question = None
    if action == "remove":
        if NO_REMOVAL.search(stripped):
            question = "请确认要保留当前成员，还是指定一个成员做移除对照？"
        elif len(explicit) != 1 or not explicit <= reference.keys():
            choices = "、".join(f"{name}（{key}）" for key, name in reference.items())
            question = f"请告诉我要从所选模拟方案移除哪一个成员。可选成员为 {choices}。" if choices else (
                "请先选定一个已完成的模拟方案，并写明要移除的成员名称或 SIM 编号。"
            )
        else:
            excluded.update(explicit)
    else:
        excluded.update(explicit & set(proposed.excluded_strains))
    if not scene:
        question = question or "你想模拟土壤养分转化、水环境循环，还是通用互补？"
    if not question and proposed.needs_clarification:
        # Natural-language detail stays in request metadata. Questions sent to the user
        # use the workspace's simulation vocabulary.
        if not (action == "remove" and explicit and scene):
            hint = proposed.clarification_question or ""
            if any(term in hint for term in ("成员数", "几个成员", "几位成员", "多少成员", "几株")):
                question = "你希望方案包含两个、三个还是四个模拟成员？"
            elif "偏好" in hint or "优先" in hint:
                question = "你想优先比较功能分、稳定性指标，还是两者兼顾？"
            else:
                question = "请补充演示目标或限制，例如情景、成员数量或功能与稳定性的偏好。"

    required = list(DESIGN_AGENTS)
    if action in {"explain", "remove", "alternative"} and reuse_available and "literature" not in proposed.agents:
        required.remove("literature")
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
        ) or inherited_preference(previous),
        "excluded_strains": sorted(excluded), "needs_clarification": bool(question),
        "clarification_question": question, "agents": [] if question else required,
    })
    if question:
        return request, None, []
    intent = Intent(
        scenario=scene, action=action, member_count=size, selected_by=selected_by,
        stability_weight=SIMULATION.preferences[request.stability_preference], excluded=sorted(excluded),
    )
    return request, intent, required
