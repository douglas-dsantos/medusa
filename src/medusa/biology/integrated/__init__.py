"""Integrated research-only biological models for the MEDUSA core."""

from .coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
    simulate_coupled,
)
from .perturbation import (
    AttenuationModifiers,
    PROBE_STATE_PROXIES,
    apply_attenuation_modifiers,
    simulate_paired_attenuation_probe,
)

__all__ = [
    "AttenuationModifiers",
    "CoupledInitialState",
    "CoupledInputs",
    "CoupledParameters",
    "PROBE_STATE_PROXIES",
    "apply_attenuation_modifiers",
    "simulate_coupled",
    "simulate_paired_attenuation_probe",
]
