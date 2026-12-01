from math import isclose
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from backend.config import ROOT
from backend.schemas import Preference, Relation

Unit = Annotated[float, Field(ge=0, le=1)]


class SimulationConfig(BaseModel):
    version: str
    function_weights: dict[Literal["activity", "diversity", "interaction"], Unit]
    stability_weights: dict[Literal["minimum_weight", "interaction"], Unit]
    affinity: dict[Relation, Annotated[float, Field(ge=-1, le=1)]]
    preferences: dict[Preference, Unit]
    grid_units: int = Field(gt=0)
    grid_partitions: dict[int, list[list[Annotated[int, Field(gt=0)]]]]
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


SIMULATION = SimulationConfig.model_validate(
    yaml.safe_load((ROOT / "backend/simulation.yaml").read_text(encoding="utf-8"))
)
