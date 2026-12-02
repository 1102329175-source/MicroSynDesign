from math import isclose
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.config import ROOT
from backend.schemas import Preference, Relation

Unit = Annotated[float, Field(ge=0, le=1)]


class SimulationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: str = Field(pattern=r"^simulation-v[0-9]+(?:-[a-z0-9-]+)?$")
    function_weights: dict[Literal["activity", "diversity", "interaction"], Unit]
    stability_weights: dict[Literal["minimum_weight", "interaction"], Unit]
    affinity: dict[Relation, Annotated[float, Field(ge=-1, le=1)]]
    preferences: dict[Preference, Unit]
    grid_units: int = Field(gt=0)
    grid_partitions: dict[int, list[list[Annotated[int, Field(gt=0)]]]]
    extended_grid: Literal["equal-transfer-v1"] | None = None
    result_limit: int = Field(ge=1, le=10)

    @model_validator(mode="after")
    def validate_grid(self):
        if (
            set(self.function_weights) != {"activity", "diversity", "interaction"}
            or set(self.stability_weights) != {"minimum_weight", "interaction"}
            or set(self.affinity) != {"exchange", "complement", "competition", "antagonism", "unknown"}
            or set(self.preferences) != {"balanced", "stability_first", "function_first"}
            or not isclose(sum(self.function_weights.values()), 1)
            or not isclose(sum(self.stability_weights.values()), 1)
            or set(self.grid_partitions) != {2, 3, 4}
            or any(not grid or any(len(p) != size or sum(p) != self.grid_units for p in grid)
                   for size, grid in self.grid_partitions.items())
        ):
            raise ValueError("Invalid simulation weights or grid")
        return self


def load_simulation_profiles() -> dict[str, SimulationConfig]:
    paths = [ROOT / "backend/simulation.yaml", *sorted((ROOT / "backend/simulation_profiles").glob("*.yaml"))]
    profiles = {}
    for path in paths:
        config = SimulationConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if config.version in profiles:
            raise ValueError(f"Duplicate scoring profile: {config.version}")
        profiles[config.version] = config
    return profiles


SIMULATION_PROFILES = load_simulation_profiles()
SIMULATION = SIMULATION_PROFILES["simulation-v1"]


def get_simulation_profile(version: str) -> SimulationConfig:
    if version not in SIMULATION_PROFILES:
        raise ValueError(f"Unknown scoring profile. Choose one of: {', '.join(SIMULATION_PROFILES)}")
    return SIMULATION_PROFILES[version]


def historical_profile(snapshot: dict) -> SimulationConfig | None:
    # Early records saved only the version label. Do not substitute current coefficients.
    if set(snapshot) <= {"version"}:
        return None
    return SimulationConfig.model_validate(snapshot)
