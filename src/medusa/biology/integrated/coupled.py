from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

ENGINE_VERSION = "1.0.0"
MODEL_SCOPE = "dimensionless_research_hypothesis"


def _finite_nonnegative(name: str, value: float, *, maximum: float = 5.0) -> None:
    if not math.isfinite(float(value)) or value < 0 or value > maximum:
        raise ValueError(f"{name} must be finite and within [0, {maximum}]")


def _unit_interval(name: str, value: float) -> None:
    if not math.isfinite(float(value)) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be finite and within [0, 1]")


def _clip01(value: float) -> float:
    return min(1.0, max(0.0, value))


@dataclass(frozen=True)
class CoupledInitialState:
    """Dimensionless initial state; mitochondrial pools are arbitrary units."""

    healthy_pool: float = 1.0
    damaged_pool: float = 0.15
    fragmentation_proxy: float = 0.35
    energy_capacity: float = 0.8
    precursor_pressure: float = 0.1
    import_competence: float = 0.9
    proteotoxic_burden: float = 0.1
    isr_activity: float = 0.1
    mtupr_program: float = 0.1
    proteostasis_capacity: float = 0.65
    translation_brake: float = 0.05
    mitophagy_engagement: float = 0.1

    def __post_init__(self) -> None:
        for name in ("healthy_pool", "damaged_pool"):
            _finite_nonnegative(name, getattr(self, name), maximum=1_000_000.0)
        for name in (
            "fragmentation_proxy", "energy_capacity", "precursor_pressure",
            "import_competence", "proteotoxic_burden", "isr_activity",
            "mtupr_program", "proteostasis_capacity", "translation_brake",
            "mitophagy_engagement",
        ):
            _unit_interval(name, getattr(self, name))


@dataclass(frozen=True)
class CoupledInputs:
    """Constant external forcing for one synthetic simulation scenario."""

    environmental_stress: float = 0.2
    precursor_load: float = 0.2
    protein_synthesis_load: float = 0.25

    def __post_init__(self) -> None:
        for name in ("environmental_stress", "precursor_load", "protein_synthesis_load"):
            _unit_interval(name, getattr(self, name))


@dataclass(frozen=True)
class CoupledParameters:
    """Dimensionless kinetic coefficients; values are not biological estimates."""

    biogenesis_rate: float = 0.12
    damage_rate: float = 0.08
    repair_rate: float = 0.05
    mitophagy_rate: float = 0.06
    fission_rate: float = 0.10
    fusion_rate: float = 0.08
    energy_recovery_rate: float = 0.20
    energy_damage_sensitivity: float = 0.15
    precursor_clearance_rate: float = 0.15
    import_recovery_rate: float = 0.12
    import_impairment_rate: float = 0.20
    burden_generation_rate: float = 0.25
    chaperone_clearance_rate: float = 0.15
    degradation_clearance_rate: float = 0.12
    isr_activation_rate: float = 0.30
    isr_deactivation_rate: float = 0.15
    mtupr_activation_rate: float = 0.25
    mtupr_deactivation_rate: float = 0.10
    proteostasis_induction_rate: float = 0.20
    proteostasis_baseline_rate: float = 0.02
    proteostasis_decay_rate: float = 0.05
    translation_activation_rate: float = 0.35
    translation_recovery_rate: float = 0.12
    mitophagy_activation_rate: float = 0.20
    mitophagy_recovery_rate: float = 0.08
    damage_to_import_coupling: float = 0.30
    stress_to_isr_coupling: float = 0.35
    isr_to_mitophagy_coupling: float = 0.25
    upr_to_mitophagy_coupling: float = 0.20

    def __post_init__(self) -> None:
        for name, value in asdict(self).items():
            _finite_nonnegative(name, value)


STATE_NAMES = (
    "healthy_pool", "damaged_pool", "fragmentation_proxy", "energy_capacity",
    "precursor_pressure", "import_competence", "proteotoxic_burden",
    "isr_activity", "mtupr_program", "proteostasis_capacity",
    "translation_brake", "mitophagy_engagement",
)

OUTPUT_UNITS = {
    "healthy_pool": "a.u.",
    "damaged_pool": "a.u.",
    "fragmentation_proxy": "a.u.",
    "energy_capacity": "a.u.",
    "precursor_pressure": "a.u.",
    "import_competence": "a.u.",
    "proteotoxic_burden": "a.u.",
    "isr_activity": "a.u.",
    "mtupr_program": "a.u.",
    "proteostasis_capacity": "a.u.",
    "translation_brake": "a.u.",
    "mitophagy_engagement": "a.u.",
}


def _rhs(y: list[float], p: CoupledParameters, u: CoupledInputs) -> list[float]:
    h, d, frag, energy, precursor, import_ok, burden, isr, upr, proteostasis, brake, mito_eng = y
    # Bounded values are clipped for evaluating intermediate RK4 stages only.
    frag, energy, precursor, import_ok, burden, isr, upr, proteostasis, brake, mito_eng = map(
        _clip01, (frag, energy, precursor, import_ok, burden, isr, upr, proteostasis, brake, mito_eng)
    )
    total = max(h + d, 1e-12)
    damaged_fraction = _clip01(d / total)
    healthy_fraction = _clip01(h / total)

    import_stress = _clip01(
        0.55 * (1.0 - import_ok)
        + p.damage_to_import_coupling * damaged_fraction
        + 0.25 * burden
        + u.environmental_stress * 0.25
    )
    integrated_stress = _clip01(
        0.30 * precursor + 0.25 * (1.0 - import_ok) + 0.25 * burden
        + p.stress_to_isr_coupling * u.environmental_stress
    )

    # Mitochondrial pool balance: biogenesis adds healthy pool; damage transfers
    # healthy -> damaged; repair transfers damaged -> healthy; mitophagy removes
    # damaged pool. Fission/fusion alter topology, not mitochondrial mass.
    biogenesis = p.biogenesis_rate * energy * proteostasis
    damage_flux = p.damage_rate * (u.environmental_stress + import_stress) * h
    repair_flux = p.repair_rate * proteostasis * d
    mitophagy_flux = p.mitophagy_rate * mito_eng * d
    dh = biogenesis - damage_flux + repair_flux
    dd = damage_flux - repair_flux - mitophagy_flux
    dfrag = p.fission_rate * damaged_fraction * (1.0 - frag) - p.fusion_rate * healthy_fraction * frag
    denergy = p.energy_recovery_rate * (healthy_fraction - energy) - p.energy_damage_sensitivity * damaged_fraction * energy

    precursor_generation = (u.precursor_load * (1.0 - brake)) + 0.12 * import_stress
    dprecursor = p.precursor_clearance_rate * (precursor_generation - precursor)
    dimport = p.import_recovery_rate * (1.0 - import_ok) - p.import_impairment_rate * import_stress * import_ok
    dburden = (
        p.burden_generation_rate * (u.protein_synthesis_load * (1.0 - brake) + 0.25 * precursor)
        - p.chaperone_clearance_rate * proteostasis * burden
        - p.degradation_clearance_rate * burden
    )
    disr = p.isr_activation_rate * integrated_stress * (1.0 - isr) - p.isr_deactivation_rate * isr
    dupr = p.mtupr_activation_rate * _clip01(0.45 * isr + 0.30 * burden + 0.25 * (1.0 - import_ok)) * (1.0 - upr) - p.mtupr_deactivation_rate * upr
    dproteostasis = (
        (p.proteostasis_baseline_rate + p.proteostasis_induction_rate * upr) * (1.0 - proteostasis)
        - p.proteostasis_decay_rate * burden * proteostasis
    )
    dbrake = p.translation_activation_rate * isr * (1.0 - brake) - p.translation_recovery_rate * brake
    mito_drive = _clip01(damaged_fraction + p.isr_to_mitophagy_coupling * isr + p.upr_to_mitophagy_coupling * upr)
    dmito = p.mitophagy_activation_rate * mito_drive * (1.0 - mito_eng) - p.mitophagy_recovery_rate * mito_eng

    return [dh, dd, dfrag, denergy, dprecursor, dimport, dburden, disr, dupr,
            dproteostasis, dbrake, dmito]


def _rk4_step(y: list[float], p: CoupledParameters, u: CoupledInputs, h: float) -> list[float]:
    k1 = _rhs(y, p, u)
    k2 = _rhs([y[i] + 0.5 * h * k1[i] for i in range(len(y))], p, u)
    k3 = _rhs([y[i] + 0.5 * h * k2[i] for i in range(len(y))], p, u)
    k4 = _rhs([y[i] + h * k3[i] for i in range(len(y))], p, u)
    return [y[i] + h * (k1[i] + 2*k2[i] + 2*k3[i] + k4[i]) / 6.0 for i in range(len(y))]


def simulate_coupled(
    initial: CoupledInitialState,
    parameters: CoupledParameters,
    inputs: CoupledInputs,
    *,
    duration: float,
    dt: float = 0.01,
    max_output_points: int = 2001,
) -> dict[str, Any]:
    if not math.isfinite(duration) or duration <= 0 or duration > 3650:
        raise ValueError("duration must be finite and within (0, 3650]")
    if not math.isfinite(dt) or dt <= 0 or dt > 0.05:
        raise ValueError("dt must be finite and within (0, 0.05]")
    if not 2 <= max_output_points <= 5000:
        raise ValueError("max_output_points must be within [2, 5000]")

    steps = math.ceil(duration / dt)
    if steps > 100_000:
        raise ValueError("duration/dt would exceed 100,000 integration steps")
    step = duration / steps
    stride = max(1, math.ceil(steps / (max_output_points - 1)))

    y = [float(getattr(initial, name)) for name in STATE_NAMES]
    trajectory: list[dict[str, float]] = []

    def record(index: int, state: list[float]) -> None:
        row = {"time": index * step}
        row.update({name: float(state[i]) for i, name in enumerate(STATE_NAMES)})
        row["total_mitochondrial_pool"] = float(state[0] + state[1])
        row["damaged_fraction"] = float(state[1] / max(state[0] + state[1], 1e-12))
        trajectory.append(row)

    record(0, y)
    for index in range(1, steps + 1):
        y = _rk4_step(y, parameters, inputs, step)
        if not all(math.isfinite(value) for value in y):
            raise ArithmeticError(f"non-finite state encountered at integration step {index}")
        if y[0] < -1e-8 or y[1] < -1e-8:
            raise ArithmeticError("negative mitochondrial pool; reduce dt or inspect parameters")
        # Only numerical round-off is clipped. Material excursions are rejected.
        for i in range(2, len(y)):
            if y[i] < -1e-6 or y[i] > 1.0 + 1e-6:
                raise ArithmeticError(
                    f"bounded state '{STATE_NAMES[i]}' left [0, 1] at step {index}; reduce dt"
                )
        y[0] = max(0.0, y[0])
        y[1] = max(0.0, y[1])
        for i in range(2, len(y)):
            y[i] = _clip01(y[i])
        if index % stride == 0 or index == steps:
            record(index, y)

    final = trajectory[-1]
    return {
        "engine_version": ENGINE_VERSION,
        "model_scope": MODEL_SCOPE,
        "time_unit": "arbitrary_time_unit",
        "state_units": OUTPUT_UNITS,
        "integration": {"method": "fixed_step_RK4", "requested_dt": dt, "actual_dt": step,
                        "integration_steps": steps, "output_points": len(trajectory),
                        "output_stride": stride},
        "trajectory": trajectory,
        "initial_state": trajectory[0],
        "final_state": final,
        "mass_balance_note": (
            "Biogenesis adds to the healthy pool; damage and repair transfer between pools; "
            "mitophagy removes damaged pool; fission/fusion change topology but do not create mass."
        ),
        "interpretation": (
            "dimensionless synthetic mechanistic hypothesis; parameters are not biological estimates; "
            "not calibrated, not experimentally validated and not a clinical model"
        ),
    }
