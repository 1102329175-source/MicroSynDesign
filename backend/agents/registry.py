import yaml
from pydantic import BaseModel, Field, TypeAdapter

from backend.config import ROOT
from backend.schemas import (
    AgentKey, BaselineResult, DesignRequest, InteractionAnnotation, LiteratureAnnotation,
    OptimizationResult, ReviewAnnotation, StrainAnnotation,
)
from backend.tools.registry import TOOLS

OUTPUTS = {
    "DesignRequest": DesignRequest,
    "LiteratureAnnotation": LiteratureAnnotation,
    "StrainAnnotation": StrainAnnotation,
    "InteractionAnnotation": InteractionAnnotation,
    "ReviewAnnotation": ReviewAnnotation,
    "BaselineResult": BaselineResult,
    "OptimizationResult": OptimizationResult,
}


class AgentConfig(BaseModel):
    name: AgentKey
    label: str
    description: str
    system_prompt: str
    tools: list[str]
    output_schema: str
    max_iterations: int = Field(ge=0, le=6)

    def public(self) -> dict:
        return {
            "agent": self.name, "label": self.label, "description": self.description,
            "tool": " + ".join(self.tools),
        }


def load_agents() -> dict[AgentKey, AgentConfig]:
    raw = yaml.safe_load((ROOT / "backend/agents.yaml").read_text(encoding="utf-8"))
    configs = TypeAdapter(list[AgentConfig]).validate_python(raw)
    registry = {}
    for config in configs:
        if config.name in registry or len(config.tools) != len(set(config.tools)) or set(config.tools) - TOOLS.keys():
            raise ValueError(f"Invalid agent or tool declaration: {config.name}")
        if config.output_schema not in OUTPUTS:
            raise ValueError(f"Unknown output schema: {config.output_schema}")
        registry[config.name] = config
    return registry


AGENTS = load_agents()
