from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

Scenario = Literal["soil", "water", "general"]
ResearchDomain = Literal["probiotics", "agriculture", "food_fermentation", "environment", "industry", "synthetic_communities"]
Action = Literal["design", "explain", "remove", "alternative", "knowledge", "chat"]
Relation = Literal["exchange", "complement", "competition", "antagonism", "unknown"]
TaskStatus = Literal["running", "completed", "cancelled", "failed", "clarification"]
AgentKey = Literal["master", "literature", "strain", "interaction", "prediction", "optimization", "review"]
ModelStrainID = Annotated[str, Field(pattern=r"^SIM-[0-9]{3}$")]
Preference = Literal["balanced", "stability_first", "function_first"]
EvidenceTopic = Literal["source", "interaction", "weights", "simulation"]
KnowledgeTopic = Literal["simulation", "scoring", "interaction", "evidence", "workflow", "modeling", "ecology"]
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
    # Capture the requested number even when the catalog cannot fulfill it.
    member_count: int | None = None
    stability_preference: Preference | None = None
    constraints: list[Annotated[str, Field(max_length=180)]] = Field(default_factory=list, max_length=8)
    excluded_strains: list[ModelStrainID] = Field(default_factory=list, max_length=10)
    needs_clarification: bool
    clarification_question: str | None = Field(default=None, max_length=240)
    agents: list[AgentKey] = Field(default_factory=list, max_length=7)
    knowledge_topic: KnowledgeTopic | None = None
    chat_reply: str | None = Field(default=None, max_length=6000)

    @model_validator(mode="after")
    def require_chat_answer(self):
        if self.action == "chat" and not (self.chat_reply and self.chat_reply.strip()):
            raise ValueError("A conversational turn requires an answer")
        return self

    @field_validator("constraints", "excluded_strains", "agents", mode="before")
    @classmethod
    def empty_optional_list(cls, value):
        return [] if value is None else value


class ExecutionPlan(StructuredOutput):
    route: Literal["design", "explain", "remove", "alternative", "knowledge", "chat", "clarification", "research", "strain_research"]
    agents: list[AgentKey]
    evidence: Literal["search", "reuse", "none"]

    @model_validator(mode="after")
    def enforce_route(self):
        if self.route in {"design", "alternative"}:
            if self.evidence not in ({"search"} if self.route == "design" else {"search", "reuse"}):
                raise ValueError("Invalid design evidence path")
            expected = (["literature"] if self.evidence == "search" else []) + [
                "strain", "interaction", "prediction", "optimization", "review",
            ]
        elif self.route in {"clarification", "chat"}:
            expected = []
            if self.evidence != "none":
                raise ValueError("This route has no research tools")
        elif self.route in {"research", "strain_research"}:
            if self.evidence != "search":
                raise ValueError("Research requires a recorded evidence search")
            expected = ["strain" if self.route == "strain_research" else "literature", "review"]
        elif self.route == "knowledge":
            if self.evidence == "reuse":
                raise ValueError("Knowledge cannot inherit design evidence")
            expected = (["literature"] if self.evidence == "search" else []) + ["review"]
        else:
            if self.evidence != "reuse":
                raise ValueError("Historical comparisons need source evidence")
            expected = (["prediction"] if self.route == "remove" else []) + ["review"]
        if self.agents != expected:
            raise ValueError("Agent sequence is inconsistent with the validated route")
        return self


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
    inhibits: list[ModelStrainID] = Field(default_factory=list)
    is_simulation: Literal[True] = True
    evidence_level: Literal["simulation"] = "simulation"


class LiteratureVerification(BaseModel):
    level: Literal["metadata_and_abstract"]
    checked_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    abstract_url: str = Field(pattern=r"^https://pubmed\.ncbi\.nlm\.nih\.gov/\d+/$")


class Paper(BaseModel):
    title: str
    doi: str
    url: str
    year: str
    source: str
    abstract: str = ""
    abstract_format: Literal["provider_excerpt", "curated_summary", "unavailable"] = "unavailable"
    publication: str = ""
    verification: LiteratureVerification | None = None
    study_object: str = ""
    study_type: Literal["method_background", "review", "methods", "perspective", "original_research",
                        "experimental_abstract", "unverified"] = "method_background"
    study_type_basis: Literal["curated", "metadata", "heuristic", "unknown"] = "curated"
    evidence_note: str = ""
    evidence_level: Literal["literature_background"] = "literature_background"

    @computed_field
    @property
    def evidence_source(self) -> str:
        return self.source

    @computed_field
    @property
    def original_url(self) -> str:
        return self.url

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if (parsed.scheme != "https" or parsed.netloc not in {"doi.org", "europepmc.org"}
                or not parsed.path.strip("/") or parsed.fragment):
            raise ValueError("Unsupported reference URL")
        return value


class LiteratureResult(BaseModel):
    papers: list[Paper]
    retrieval: Literal["local", "online", "fallback"]
    keywords: list[SearchKeyword] = Field(default_factory=list)
    query: str | None = None
    highlighted: list[int] = Field(default_factory=list)
    retrieval_issue: Literal["timeout", "http_error", "invalid_response", "empty_results", "network"] | None = None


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
    relation_basis: Literal["simulation_rule"] = "simulation_rule"


class Intent(BaseModel):
    scenario: Scenario = "general"
    action: Action = "design"
    member_count: int = Field(default=3, ge=1)
    stability_weight: float = Field(default=0.45, ge=0, le=1)
    excluded: list[str] = Field(default_factory=list)
    selected_by: Literal["rules", "model", "fallback"] = "rules"

    @model_validator(mode="after")
    def design_needs_multiple_members(self):
        if self.action in {"design", "alternative"} and self.member_count < 2:
            raise ValueError("A design needs at least two members")
        return self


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


class ScoreInputs(BaseModel):
    version: str
    activity_by_member: dict[str, float]
    weighted_activity: float
    role_diversity: float
    interaction_index: float
    minimum_weight: float
    stability_weight: float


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
    score_inputs: ScoreInputs | None = None


class RemovalComparison(BaseModel):
    removed: ModelStrainID
    before: Community
    after: Community
    comparison: str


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
    focus_community_id: str | None = Field(default=None, max_length=256)
    task_kind: Literal["standard", "literature_review", "strain_research"] = "standard"
    research_domain: ResearchDomain | None = None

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
    model_fallbacks: list[dict] = Field(default_factory=list)
    intermediate_results: dict = Field(default_factory=dict)
    final_report: str | None = None
    created_at: str
    finished_at: str | None = None
    reply: str | None = None
    error: str | None = None
    mode: Literal["demo", "model"] = "demo"
