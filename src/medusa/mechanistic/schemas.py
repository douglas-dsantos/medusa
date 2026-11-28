from __future__ import annotations

import math
import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from medusa.mechanistic.units import validate_model_units

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")


class StateVariableSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    unit: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=240)

    @model_validator(mode="after")
    def valid_name(self):
        if not _NAME.fullmatch(self.name):
            raise ValueError("state variable name must be an identifier (letters, digits, underscore)")
        return self


class ParameterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=40)
    unit: str = Field(min_length=1, max_length=40)
    default_value: float = Field(gt=0, allow_inf_nan=False)
    lower_bound: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    upper_bound: float = Field(default=1e6, gt=0, allow_inf_nan=False)
    description: str = Field(default="", max_length=240)

    @model_validator(mode="after")
    def valid_parameter(self):
        if not _NAME.fullmatch(self.name):
            raise ValueError("parameter name must be an identifier (letters, digits, underscore)")
        if not self.lower_bound < self.default_value < self.upper_bound:
            raise ValueError("default_value must lie strictly inside parameter bounds")
        return self


class ReactionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reaction_id: str = Field(min_length=2, max_length=60)
    rate_parameter: str = Field(min_length=1, max_length=40)
    reactants: dict[str, Annotated[int, Field(ge=1, le=3)]] = Field(default_factory=dict)
    stoichiometry: dict[str, Annotated[int, Field(ge=-3, le=3)]]

    @model_validator(mode="after")
    def validate_reaction(self):
        if not self.stoichiometry or any(v == 0 for v in self.stoichiometry.values()):
            raise ValueError("stoichiometry must contain non-zero coefficients")
        if not any(v < 0 for v in self.stoichiometry.values()):
            raise ValueError("each reaction must consume at least one state variable")
        if not self.reaction_id.replace("_", "").replace("-", "").isalnum():
            raise ValueError("reaction_id may contain letters, digits, underscore and hyphen")
        return self


class MechanisticModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    model_id: str = Field(min_length=4, max_length=120)
    name: str = Field(min_length=3, max_length=200)
    version: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=10, max_length=500)
    states: list[StateVariableSpec] = Field(min_length=1, max_length=10)
    parameters: list[ParameterSpec] = Field(min_length=1, max_length=12)
    reactions: list[ReactionSpec] = Field(min_length=1, max_length=30)
    time_unit: str = Field(default="time", min_length=1, max_length=20)
    linked_mechanism_codes: list[str] = Field(default_factory=list, max_length=12)
    reference_notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_graph(self):
        state_names = [x.name for x in self.states]
        parameter_names = [x.name for x in self.parameters]
        reaction_ids = [x.reaction_id for x in self.reactions]
        if len(set(state_names)) != len(state_names):
            raise ValueError("state variable names must be unique")
        if len(set(parameter_names)) != len(parameter_names):
            raise ValueError("parameter names must be unique")
        if len(set(reaction_ids)) != len(reaction_ids):
            raise ValueError("reaction IDs must be unique")
        if len(set(self.linked_mechanism_codes)) != len(self.linked_mechanism_codes):
            raise ValueError("linked_mechanism_codes must be unique")
        state_set, parameter_set = set(state_names), set(parameter_names)
        for reaction in self.reactions:
            if reaction.rate_parameter not in parameter_set:
                raise ValueError(f"unknown rate parameter: {reaction.rate_parameter}")
            referenced = set(reaction.reactants) | set(reaction.stoichiometry)
            unknown = referenced - state_set
            if unknown:
                raise ValueError(f"unknown state variables in {reaction.reaction_id}: {sorted(unknown)}")
        for parameter in self.parameters:
            if not math.isfinite(parameter.default_value):
                raise ValueError("parameter values must be finite")
        try:
            validate_model_units({
                "states": [x.model_dump() for x in self.states],
                "parameters": [x.model_dump() for x in self.parameters],
                "reactions": [x.model_dump() for x in self.reactions],
                "time_unit": self.time_unit,
            })
        except ValueError as exc:
            raise ValueError(f"unit validation failed: {exc}") from exc
        return self


class MechanisticRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    run_id: str = Field(min_length=4, max_length=120)
    model_id: str = Field(min_length=4, max_length=120)
    dataset_id: str = Field(min_length=3, max_length=120)
    initial_conditions: dict[str, Annotated[float, Field(ge=0, allow_inf_nan=False)]]
    parameter_values: dict[str, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(default_factory=dict)
    timepoints: list[Annotated[float, Field(ge=0, allow_inf_nan=False)]] = Field(min_length=3, max_length=200)
    relative_perturbation: float = Field(default=0.01, gt=0, le=0.2, allow_inf_nan=False)
    rtol: float = Field(default=1e-7, gt=0, le=1e-2, allow_inf_nan=False)
    atol: float = Field(default=1e-9, gt=0, le=1e-3, allow_inf_nan=False)
    global_sensitivity_trajectories: int = Field(default=0, ge=0, le=100)
    global_sensitivity_levels: int = Field(default=4, ge=4, le=8)
    global_sensitivity_seed: int = Field(default=2026, ge=0, le=4294967295)
    uncertainty_samples: int = Field(default=0, ge=0, le=2000)
    uncertainty_seed: int = Field(default=2026, ge=0, le=4294967295)

    @model_validator(mode="after")
    def validate_times(self):
        if any(b <= a for a, b in zip(self.timepoints, self.timepoints[1:])):
            raise ValueError("timepoints must be strictly increasing")
        if self.timepoints[0] != 0:
            raise ValueError("timepoints must start at zero")
        if self.global_sensitivity_trajectories not in (0,) and self.global_sensitivity_trajectories < 5:
            raise ValueError("global_sensitivity_trajectories must be 0 or between 5 and 100")
        if self.global_sensitivity_levels % 2:
            raise ValueError("global_sensitivity_levels must be even")
        if self.uncertainty_samples not in (0,) and self.uncertainty_samples < 50:
            raise ValueError("uncertainty_samples must be 0 or between 50 and 2000")
        return self
