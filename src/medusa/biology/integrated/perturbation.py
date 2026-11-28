"""Paired pathway-attenuation probe utilities for the coupled MQC-mtUPR-ISR model."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import math
from typing import Any

from .coupled import (
    CoupledInitialState,
    CoupledInputs,
    CoupledParameters,
    simulate_coupled,
)

PROBE_STATE_PROXIES: tuple[str, ...] = (
    "isr_activity",
    "mtupr_program",
    "translation_brake",
    "import_competence",
    "proteotoxic_burden",
    "damaged_fraction",
    "energy_capacity",
)


@dataclass(frozen=True)
class AttenuationModifiers:
    """Scale factors in [0, 1] attenuating coupled stress-to-ISR/mtUPR couplings in silico."""

    stress_to_isr_scale: float = 1.0
    isr_activation_scale: float = 1.0
    mtupr_activation_scale: float = 1.0
    damage_to_import_scale: float = 1.0

    def __post_init__(self) -> None:
        for field_name in (
            "stress_to_isr_scale",
            "isr_activation_scale",
            "mtupr_activation_scale",
            "damage_to_import_scale",
        ):
            val = float(getattr(self, field_name))
            if not math.isfinite(val) or val < 0.0 or val > 1.0:
                raise ValueError(f"{field_name} must be a finite float within [0, 1]")


def apply_attenuation_modifiers(
    parameters: CoupledParameters,
    modifiers: AttenuationModifiers,
) -> CoupledParameters:
    """Return a copy of CoupledParameters with multiplicative attenuation scales applied."""
    return replace(
        parameters,
        stress_to_isr_coupling=parameters.stress_to_isr_coupling * float(modifiers.stress_to_isr_scale),
        isr_activation_rate=parameters.isr_activation_rate * float(modifiers.isr_activation_scale),
        mtupr_activation_rate=parameters.mtupr_activation_rate * float(modifiers.mtupr_activation_scale),
        damage_to_import_coupling=parameters.damage_to_import_coupling * float(modifiers.damage_to_import_scale),
    )


def _final_proxy_map(sim_result: dict[str, Any]) -> dict[str, float]:
    trajectory = sim_result.get("trajectory") or []
    last_point = trajectory[-1] if trajectory else {}
    final_state = sim_result.get("final_state") or {}
    merged: dict[str, float] = {}
    for source in (last_point, final_state):
        if isinstance(source, dict):
            for key, value in source.items():
                if key == "time":
                    continue
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    merged[key] = float(value)
    if "damaged_fraction" not in merged and "healthy_pool" in merged and "damaged_pool" in merged:
        total_pool = merged["healthy_pool"] + merged["damaged_pool"]
        merged["damaged_fraction"] = (merged["damaged_pool"] / total_pool) if total_pool > 1e-12 else 0.0
    return merged


def simulate_paired_attenuation_probe(
    *,
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    modifiers: AttenuationModifiers,
    duration: float = 10.0,
    dt: float = 0.01,
    max_output_points: int = 501,
) -> dict[str, Any]:
    """Run paired baseline vs attenuated coupled ODE simulations and summarize proxy deltas."""
    baseline_result = simulate_coupled(
        initial,
        parameters,
        inputs,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )
    perturbed_parameters = apply_attenuation_modifiers(parameters, modifiers)
    perturbed_result = simulate_coupled(
        initial,
        perturbed_parameters,
        inputs,
        duration=duration,
        dt=dt,
        max_output_points=max_output_points,
    )

    base_final = _final_proxy_map(baseline_result)
    pert_final = _final_proxy_map(perturbed_result)
    state_deltas: dict[str, dict[str, float | None]] = {}
    for proxy in PROBE_STATE_PROXIES:
        if proxy in base_final and proxy in pert_final:
            base_val = base_final[proxy]
            pert_val = pert_final[proxy]
            delta = pert_val - base_val
            rel = (delta / base_val) if abs(base_val) > 1e-12 else None
            state_deltas[proxy] = {
                "baseline": round(base_val, 8),
                "perturbed": round(pert_val, 8),
                "delta": round(delta, 8),
                "relative_change": round(rel, 8) if rel is not None else None,
            }

    return {
        "baseline_result": baseline_result,
        "perturbed_result": perturbed_result,
        "perturbed_parameters": asdict(perturbed_parameters),
        "attenuation_summary": {
            "schema": "medusa.biology.coupled_attenuation_probe.v1",
            "modifiers": asdict(modifiers),
            "state_deltas": state_deltas,
            "scientific_scope": {
                "calibration_performed": False,
                "biological_validation_claimed": False,
                "clinical_use_authorized": False,
                "simulated_outputs_are_not_measurements": True,
            },
        },
    }

