from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, Field

from backend.schemas import OptimizationResult, SearchKeyword, StructuredOutput
from backend.tools.computation import (
    SimulationOptimizer, analyze_metabolic_interaction, compare_removal, evaluate_baseline, optimize_community,
)
from backend.tools.knowledge import DEFAULT_KEYWORDS, extract_strain_features, query_strain, search_literature
from backend.tools.report import generate_design_report, review

OPTIMIZER: SimulationOptimizer = optimize_community


class NoArgs(StructuredOutput):
    pass


class SearchArgs(StructuredOutput):
    keywords: list[SearchKeyword] = Field(default_factory=list, max_length=4)


@dataclass(frozen=True)
class ToolSpec:
    description: str
    function: Callable
    arguments: type[BaseModel] = NoArgs
    model_visible: bool = True
    merge_arguments: Callable | None = None

    def schema(self, name: str) -> dict:
        return {
            "type": "function", "function": {
                "name": name, "description": self.description, "parameters": self.arguments.model_json_schema(),
            },
        }


def merge_search_arguments(searches: list[SearchArgs]) -> dict:
    keywords = list(dict.fromkeys(word for search in searches for word in search.keywords))
    return {"keywords": keywords[:4]}


async def literature_search(state, args: SearchArgs):
    scenario = state["intent"].scenario
    allowed = set(DEFAULT_KEYWORDS[scenario]) | {
        "functional diversity", "community assembly", "ecological modeling", "community dynamics",
        "reproducibility",
    }
    selected = [word for word in dict.fromkeys(args.keywords) if word in allowed]
    # Keep scene-specific context when a generic vocabulary is selected by the model.
    keywords = list(dict.fromkeys([DEFAULT_KEYWORDS[scenario][0], *selected])) if selected else DEFAULT_KEYWORDS[scenario]
    return await search_literature(state["literature_online"], keywords)


def optimize(state, _args):
    intent, focus = state["intent"], state.get("focus")
    avoid = {m.strain_id for m in focus.members} if focus and intent.action == "alternative" else set()
    plans, evaluations = OPTIMIZER(state["strains"], state["interactions"], intent, avoid, config=state["simulation"])
    return OptimizationResult(plans=plans, evaluations=evaluations)


def report(state, _args):
    requirement = "\n".join(filter(None, (state.get("pending_requirement"), state["requirement"])))
    return generate_design_report(
        state["task_id"], requirement, state["intent"], state["strains"], state["plans"],
        state["literature"], state["audit"], state["evaluations"], state["comparison"],
        state.get("source_task_id"), state.get("candidates", []), state.get("interaction_explanation", ""),
        state.get("design_request"), state["scoring_config"], state["sensitivity"],
        state.get("removal_comparison"), state.get("search_range"),
    )


TOOLS = {
    "search_literature": ToolSpec(
        "使用公共生态学主题词检索 Europe PMC 并返回带出处的摘要元数据。",
        literature_search, SearchArgs, merge_arguments=merge_search_arguments,
    ),
    "query_strain": ToolSpec("根据当前设计约束读取虚构 SIM 档案。",
                            lambda state, _: query_strain(state["intent"])),
    "extract_strain_features": ToolSpec("从已检索的 SIM 档案提取抽象输入、输出与角色。",
                                        lambda state, _: extract_strain_features(state["strains"]), model_visible=False),
    "analyze_metabolic_interaction": ToolSpec("用 Python 规则计算模拟实体的有向匹配和共同输入。",
                                            lambda state, _: analyze_metabolic_interaction(state["strains"])),
    "predict_community_function": ToolSpec("计算等权评分基线及历史对照。",
                                          lambda state, _: evaluate_baseline(
                                              state["intent"], state["strains"], state.get("focus"), state["interactions"],
                                              state["simulation"],
                                          ), model_visible=False),
    "compare_removal": ToolSpec("对指定 SIM 成员执行移除权重重算。",
                                          lambda state, _: compare_removal(
                                              state["focus"], state["removed_target"], state["strains"],
                                              state["interactions"], state["intent"], state["simulation"],
                                          ),
                                          model_visible=False),
    "optimize_community": ToolSpec("枚举模拟组合和相对权重。", optimize, model_visible=False),
    "review": ToolSpec("核对模拟档案、边、比例和独立文献证据。",
                       lambda state, _: review(
                           state.get("strains", []), state.get("plans", []), state["literature"],
                           state.get("interactions", []), state["intent"], state.get("focus"),
                           state.get("removal_comparison"),
                           config=state.get("report_simulation"),
                       ), model_visible=False),
    "generate_design_report": ToolSpec("按已审核的结构化结果生成 Markdown。", report, model_visible=False),
}
