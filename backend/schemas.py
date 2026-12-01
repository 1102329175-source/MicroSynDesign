from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

Scenario = Literal["soil", "water", "general"]
Action = Literal["design", "explain", "remove", "alternative"]
Relation = Literal["exchange", "complement", "competition", "antagonism", "unknown"]
TaskStatus = Literal["running", "completed", "cancelled", "failed", "clarification"]
AgentKey = Literal["master", "literature", "strain", "interaction", "prediction", "optimization", "review"]
ModelStrainID = Annotated[str, Field(pattern=r"^SIM-[0-9]{3}$")]
Preference = Literal["balanced", "stability_first", "function_first"]
EvidenceTopic = Literal["source", "interaction", "weights", "simulation"]
SearchKeyword = Literal[
    "soil ecology", "nutrient cycling", "aquatic ecology", "functional diversity",
    "community assembly", "ecological modeling", "community dynamics", "reproducibility",
]


class StructuredOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DesignRequest(StructuredOutput):
    action: Action
    scenario: Scenario | None = None
    target_function: str | None = Field(default=None, max_length=180)
    application_context: str | None = Field(default=None, max_length=180)
    member_count: int | None = Field(default=None, ge=2, le=4)
    stability_preference: Preference | None = None
    constraints: list[Annotated[str, Field(max_length=180)]] = Field(default_factory=list, max_length=8)
    excluded_strains: list[ModelStrainID] = Field(default_factory=list, max_length=10)
    needs_clarification: bool
    clarification_question: str | None = Field(default=None, max_length=240)
    agents: list[AgentKey] = Field(default_factory=list, max_length=7)

    @field_validator("constraints", "excluded_strains", "agents", mode="before")
    @classmethod
    def empty_optional_list(cls, value):
        return [] if value is None else value


class LiteratureAnnotation(StructuredOutput):
    paper_indices: list[int] = Field(default_factory=list, max_length=6)


class StrainAnnotation(StructuredOutput):
    priority_ids: list[ModelStrainID] = Field(default_factory=list, max_length=10)


class InteractionAnnotation(StructuredOutput):
    focus: list[Relation] = Field(default_factory=list, max_length=5)


class ReviewAnnotation(StructuredOutput):
    emphasis: list[EvidenceTopic] = Field(default_factory=list, max_length=4)


class StrainFeatures(BaseModel):
    consumes: list[str]
    produces: list[str]


class Strain(BaseModel):
    strain_id: str = Field(pattern=r"^SIM-[0-9]{3}$")
    name: str
    taxonomy: str
    source: str
    role: str
    scenario: Scenario
    activity: float = Field(ge=0, le=1)
    functions: list[str]
    metabolic_features: StrainFeatures
    pathways: list[str]
    literature_refs: list[str]
    evidence_level: Literal["simulation"] = "simulation"


class Paper(BaseModel):
    title: str
    doi: str
    url: str
    year: str
    source: str
    abstract: str = ""
    study_object: str = ""
    study_type: Literal["method_background", "experimental_abstract", "unverified"] = "method_background"
    evidence_note: str = ""
    evidence_level: Literal["literature_background"] = "literature_background"

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or parsed.hostname not in {"doi.org", "europepmc.org"}:
            raise ValueError("Unsupported reference URL")
        return value


class LiteratureResult(BaseModel):
    papers: list[Paper]
    retrieval: Literal["local", "online", "fallback"]
    keywords: list[SearchKeyword] = Field(default_factory=list)
    query: str | None = None
    highlighted: list[int] = Field(default_factory=list)


class Candidate(BaseModel):
    strain: Strain
    reason: str
    prioritized: bool = False


class Interaction(BaseModel):
    source_strain: str
    target_strain: str
    interaction_type: Relation
    metabolite: str
    evidence: str
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence_level: Literal["simulation"] = "simulation"


class Intent(BaseModel):
    scenario: Scenario = "general"
    action: Action = "design"
    member_count: int = Field(default=3, ge=2, le=4)
    stability_weight: float = Field(default=0.45, ge=0, le=1)
    excluded: list[str] = Field(default_factory=list)
    selected_by: Literal["rules", "model", "fallback"] = "rules"


class Member(BaseModel):
    strain_id: str
    name: str
    role: str
    weight: float = Field(gt=0, le=1)


class Scores(BaseModel):
    function: float = Field(ge=0, le=100)
    stability: float = Field(ge=0, le=100)
    overall: float = Field(ge=0, le=100)
    evidence_level: Literal["simulation"] = "simulation"


class Community(BaseModel):
    community_id: str
    name: str
    target_function: str
    application_context: Scenario
    members: list[Member]
    interaction_network: list[Interaction]
    predicted_function: Scores
    stability_assessment: str
    design_rationale: str
    evidence_level: Literal["simulation"] = "simulation"


class BaselineResult(StructuredOutput):
    baseline: Scores | None
    comparison: str


class OptimizationResult(StructuredOutput):
    plans: list[Community]
    evaluations: int = Field(ge=0)


class ReviewResult(BaseModel):
    checks: list[str]
    limitations: list[str]


class TaskInput(BaseModel):
    user_requirement: str = Field(min_length=1, max_length=2400)
    source_task_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    focus_community_id: str | None = Field(default=None, max_length=64)

    @field_validator("user_requirement")
    @classmethod
    def trim_requirement(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请输入设计需求")
        return value


class Task(BaseModel):
    task_id: str
    session_id: str
    source_task_id: str | None = None
    user_requirement: str
    task_status: TaskStatus
    agent_steps: list[dict] = Field(default_factory=list)
    tool_events: list[dict] = Field(default_factory=list)
    intermediate_results: dict = Field(default_factory=dict)
    final_report: str | None = None
    created_at: str
    reply: str | None = None
    error: str | None = None
    mode: Literal["demo", "model"] = "demo"
