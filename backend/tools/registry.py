from dataclasses import dataclass, replace
from typing import Callable

from pydantic import BaseModel, Field, TypeAdapter

from backend.schemas import (
    BaselineResult, Interaction, LiteratureResult, OptimizationResult, RemovalComparison, ReviewResult,
    SearchKeyword, Strain, StructuredOutput,
)
from backend.tools import research, strain_research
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
    output: object = dict
    timeout: float = 12
    scope: str = "workflow"
    repeatable: bool = False
    redact_arguments: tuple[str, ...] = ()

    def schema(self, name: str) -> dict:
        return {
            "type": "function", "function": {
                "name": name, "description": self.description, "parameters": self.arguments.model_json_schema(),
            },
        }

    def validate_output(self, value):
        return TypeAdapter(self.output).validate_python(value)


def merge_search_arguments(searches: list[SearchArgs]) -> dict:
    keywords = list(dict.fromkeys(word for search in searches for word in search.keywords))
    return {"keywords": keywords[:4]}


async def literature_search(state, args: SearchArgs):
    if state.get("research_mode"):
        return await search_literature(state["literature_online"], ["community assembly", "reproducibility"])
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

for name, output in {
    "search_literature": LiteratureResult, "query_strain": list[Strain], "analyze_metabolic_interaction": list[Interaction],
    "predict_community_function": BaselineResult, "compare_removal": RemovalComparison,
    "optimize_community": OptimizationResult, "review": ReviewResult, "generate_design_report": str,
}.items():
    TOOLS[name] = replace(TOOLS[name], output=output, timeout=20 if name == "search_literature" else 12)


def scoped(description, function, args=NoArgs, output=dict, *, timeout=8, redact=()):
    return ToolSpec(description, function, args, model_visible=False, output=output, timeout=timeout,
                    scope="research", repeatable=True, redact_arguments=redact)


TOOLS.update({
    "get_publication_metadata": scoped("读取指定版本的文献标识及书目", research.metadata, research.PublicationRef),
    "read_literature": scoped("读取带原文位置的文献审阅记录", research.evidence, research.PublicationRef, list[dict]),
    "query_scientific_database": scoped("检索审核过的科学目录", research.query, research.CatalogueQuery, list[dict]),
    "list_datasets": scoped("列出数据集版本及许可", research.datasets, output=list[dict]),
    "inspect_dataset": scoped("核对数据集快照和实体数量", research.inspect_dataset, research.DatasetRef, research.DatasetResult),
    "list_files": scoped("列出当前任务的文件版本", research.list_files, output=list[research.FileResult]),
    "read_text": scoped("读取任务内 UTF-8 文档", research.read_text, research.FileRef, research.TextResult),
    "read_pdf": scoped("从任务内 PDF 提取前五页文本", research.read_pdf, research.FileRef, research.TextResult),
    "read_table": scoped("读取任务内 CSV", research.read_table, research.FileRef, research.TableResult),
    "write_file": scoped("保存带版本的任务文件", research.write_file, research.WriteFile, research.FileResult, redact=("text",)),
    "create_artifact": scoped("确认产物文件及执行归属", research.create_artifact, research.FileRef, research.FileResult),
    "validate_citation": scoped("核对快照中的引文标识及证据位置", research.validate_citation,
                                research.PublicationRef, research.CitationResult),
    "validate_dataset": scoped("校验数据集版本完整性", research.inspect_dataset, research.DatasetRef, research.DatasetResult),
    "summarize_table": scoped("统计 CSV 指定列的频数", research.summarize, research.SummaryArgs, research.SummaryResult),
    "plot_chart": scoped("以实际 CSV 频数生成 PNG 柱状图", research.plot, research.ChartArgs, research.FileResult),
})

for name, description, function, arguments, output, timeout in (
    ("search_strain_catalogue", "按领域和标识查询已核验的菌株档案", strain_research.search_catalogue,
     strain_research.StrainSearch, list[dict], 8),
    ("fetch_strain_record", "查看指定版本菌株的来源和关联资料", strain_research.detail, strain_research.RecordRef, dict, 8),
    ("query_taxonomy", "读取独立的 Taxonomy 记录", strain_research.query_taxonomy, strain_research.RecordRef, dict, 8),
    ("get_genome_metadata", "读取已核验的组装档案元数据", strain_research.genome_metadata,
     strain_research.RecordRef, list[dict], 8),
    ("query_strain_evidence", "读取明确关联到该菌株的文献和证据", strain_research.query_evidence,
     strain_research.RecordRef, dict, 8),
    ("validate_strain_identity", "核对菌株分类关联及来源", strain_research.validate_identity,
     strain_research.RecordRef, strain_research.EvidenceReview, 8),
    ("validate_strain_evidence", "核对证据的菌株与文献归属", strain_research.validate_evidence,
     strain_research.RecordRef, strain_research.EvidenceReview, 8),
    ("discover_strain_metadata", "为已登记身份查询官方候选资料", strain_research.acquire_public_identity,
     strain_research.RecordRef, list[dict], 32),
):
    TOOLS[name] = replace(scoped(description, function, arguments, output, timeout=timeout), scope="strain_research")
