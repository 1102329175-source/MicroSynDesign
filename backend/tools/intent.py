import json
import re

import httpx

from backend.config import Settings
from backend.schemas import Community, Intent

SCENE_TERMS = {
    "soil": ("土壤", "养分转化", "soil"),
    "water": ("水环境", "水体", "水循环", "water"),
    "general": ("通用互补",),
}
REMOVE_TERMS = ("去掉", "移除", "排除", "删掉", "remove", "exclude")
ALTERNATIVE_TERMS = ("另一个", "另外", "替代", "alternative", "换一组")
EXPLAIN_TERMS = ("为什么", "理由", "解释", "why")
SIZES = {"两": 2, "二": 2, "三": 3, "四": 4, "2": 2, "3": 3, "4": 4}


async def interpret(
    text: str, settings: Settings, previous: Intent | None, focus: Community | None,
) -> Intent:
    content = text.lower()
    scenario = next((scene for scene, terms in SCENE_TERMS.items() if any(t in content for t in terms)), None)
    action = "design"
    if any(t in content for t in REMOVE_TERMS):
        action = "remove"
    elif any(t in content for t in ALTERNATIVE_TERMS):
        action = "alternative"
    elif any(t in content for t in EXPLAIN_TERMS):
        action = "explain"

    routed_by = "rules"
    if settings.mode == "model" and scenario is None and action == "design":
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.post(
                    settings.base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {settings.api_key}"},
                    json={
                        "model": settings.model,
                        "messages": [
                            {"role": "system", "content": "仅为虚构界面情景分类。返回 JSON，"
                             "只有 scenario 字段，值限 soil、water、general。"},
                            {"role": "user", "content": text},
                        ],
                    },
                )
                response.raise_for_status()
                choice = json.loads(response.json()["choices"][0]["message"]["content"])["scenario"]
                if choice not in SCENE_TERMS:
                    raise ValueError("Invalid scenario")
                scenario, routed_by = choice, "model"
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
            routed_by = "fallback"

    inherited = previous or Intent()
    changed_scene = scenario is not None and scenario != inherited.scenario
    exclusions = [] if changed_scene else list(inherited.excluded)
    if action == "remove":
        explicit = re.findall(r"(?<![A-Z0-9-])SIM-[0-9]{3}(?![A-Z0-9-])", text.upper())
        named = [member.strain_id for member in focus.members if member.name in text] if focus else []
        target = explicit or named or ([focus.members[-1].strain_id] if focus else [])
        exclusions = list(dict.fromkeys(exclusions + target))
    size = re.search(r"([两二三四234])\s*(?:个|株|种)?\s*(?:菌株|成员|模块)", content)
    stability = 0.7 if "稳定" in content else 0.25 if "功能优先" in content else inherited.stability_weight
    return Intent(
        scenario=scenario or inherited.scenario, action=action,
        member_count=SIZES[size.group(1)] if size else inherited.member_count,
        stability_weight=stability, excluded=exclusions, selected_by=routed_by,
    )
