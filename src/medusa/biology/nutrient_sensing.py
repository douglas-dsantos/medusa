from __future__ import annotations
from dataclasses import dataclass
from enum import Enum

class Signal(str, Enum):
    LOW = "low"
    ADEQUATE = "adequate"
    HIGH = "high"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class NutrientSensingInputs:
    energy_status: Signal
    nutrient_status: Signal
    growth_factor_status: Signal
    oxygen_status: Signal = Signal.UNKNOWN
    stress_status: Signal = Signal.UNKNOWN

@dataclass(frozen=True)
class NutrientSensingInterpretation:
    ampk_state: str
    mtorc1_state: str
    rationale: tuple[str, ...]
    scope: str = "qualitative_contextual_hypothesis"


def interpret(inputs: NutrientSensingInputs) -> NutrientSensingInterpretation:
    notes=[]
    if inputs.energy_status == Signal.LOW:
        ampk="elevated_proxy"
        notes.append("low energy-status input is consistent with AMPK engagement")
    elif inputs.energy_status == Signal.HIGH:
        ampk="reduced_proxy"
        notes.append("high energy-status input is not, by itself, evidence of AMPK activation")
    elif inputs.energy_status == Signal.ADEQUATE:
        ampk="basal_or_context_dependent"
    else:
        ampk="indeterminate"
    if inputs.energy_status == Signal.LOW or inputs.stress_status == Signal.HIGH or inputs.oxygen_status == Signal.LOW:
        mtor="reduced_or_suppressed_proxy"
        notes.append("energy/stress/oxygen constraints can restrain mTORC1 despite nutrient abundance")
    elif inputs.energy_status == Signal.ADEQUATE and inputs.nutrient_status == Signal.HIGH and inputs.growth_factor_status in {Signal.HIGH, Signal.ADEQUATE}:
        mtor="elevated_proxy"
        notes.append("nutrient and growth-factor inputs are compatible with mTORC1 activation in this simplified context")
    elif inputs.nutrient_status == Signal.LOW or inputs.growth_factor_status == Signal.LOW:
        mtor="reduced_or_context_dependent_proxy"
    else:
        mtor="indeterminate"
    return NutrientSensingInterpretation(ampk, mtor, tuple(notes))
