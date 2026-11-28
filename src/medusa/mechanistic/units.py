"""Small, strict unit parser for the restricted mass-action model contract.

This is intentionally not a general-purpose units package. It accepts a compact
set of base/derived unit expressions and rejects unknown syntax rather than
silently treating an arbitrary label as dimensionless.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Mapping


@dataclass(frozen=True)
class Unit:
    scale: float
    dimensions: tuple[tuple[str, int], ...]

    @classmethod
    def build(cls, scale: float, dimensions: Mapping[str, int]) -> "Unit":
        cleaned = tuple(sorted((key, int(value)) for key, value in dimensions.items() if value))
        return cls(float(scale), cleaned)

    def multiply(self, other: "Unit", sign: int = 1) -> "Unit":
        dims = dict(self.dimensions)
        for key, exponent in other.dimensions:
            dims[key] = dims.get(key, 0) + sign * exponent
        return Unit.build(self.scale * (other.scale ** sign), dims)

    def power(self, exponent: int) -> "Unit":
        return Unit.build(self.scale ** exponent, {key: value * exponent for key, value in self.dimensions})


# Dimensions: Q = abstract quantity, N = amount of substance, V = volume,
# T = time, L = length, M = mass. Scale factors are relative to base units.
_UNIT_ATOMS: dict[str, Unit] = {
    "1": Unit.build(1.0, {}),
    "a.u.": Unit.build(1.0, {"Q": 1}),
    "arbitrary_unit": Unit.build(1.0, {"Q": 1}),
    "unit": Unit.build(1.0, {"Q": 1}),
    "time": Unit.build(1.0, {"T": 1}),
    "s": Unit.build(1.0, {"T": 1}),
    "sec": Unit.build(1.0, {"T": 1}),
    "second": Unit.build(1.0, {"T": 1}),
    "min": Unit.build(60.0, {"T": 1}),
    "minute": Unit.build(60.0, {"T": 1}),
    "h": Unit.build(3600.0, {"T": 1}),
    "hr": Unit.build(3600.0, {"T": 1}),
    "hour": Unit.build(3600.0, {"T": 1}),
    "day": Unit.build(86400.0, {"T": 1}),
    "d": Unit.build(86400.0, {"T": 1}),
    "mol": Unit.build(1.0, {"N": 1}),
    "mmol": Unit.build(1e-3, {"N": 1}),
    "umol": Unit.build(1e-6, {"N": 1}),
    "µmol": Unit.build(1e-6, {"N": 1}),
    "nmol": Unit.build(1e-9, {"N": 1}),
    "L": Unit.build(1.0, {"V": 1}),
    "l": Unit.build(1.0, {"V": 1}),
    "mL": Unit.build(1e-3, {"V": 1}),
    "uL": Unit.build(1e-6, {"V": 1}),
    "µL": Unit.build(1e-6, {"V": 1}),
    "m": Unit.build(1.0, {"L": 1}),
    "cm": Unit.build(1e-2, {"L": 1}),
    "mm": Unit.build(1e-3, {"L": 1}),
    "kg": Unit.build(1.0, {"M": 1}),
    "g": Unit.build(1e-3, {"M": 1}),
    "mg": Unit.build(1e-6, {"M": 1}),
}

_TOKEN = re.compile(r"a\.u\.|arbitrary_unit|µmol|µL|[A-Za-z]+|1|\*|/|\^|\(|\)|-?\d+")


class _Parser:
    def __init__(self, expression: str):
        normalized = expression.strip().replace("·", "*").replace("²", "^2").replace("³", "^3")
        self.tokens = _TOKEN.findall(normalized)
        if not self.tokens or "".join(self.tokens) != re.sub(r"\s+", "", normalized):
            raise ValueError(f"unsupported unit expression: {expression!r}")
        self.position = 0

    def peek(self) -> str | None:
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def take(self) -> str:
        token = self.peek()
        if token is None:
            raise ValueError("unexpected end of unit expression")
        self.position += 1
        return token

    def parse(self) -> Unit:
        value = self.expression()
        if self.peek() is not None:
            raise ValueError(f"unexpected token in unit expression: {self.peek()}")
        return value

    def expression(self) -> Unit:
        result = self.factor()
        while self.peek() in {"*", "/"}:
            operator = self.take()
            result = result.multiply(self.factor(), 1 if operator == "*" else -1)
        return result

    def factor(self) -> Unit:
        token = self.take()
        if token == "(":
            value = self.expression()
            if self.take() != ")":
                raise ValueError("unbalanced parentheses in unit expression")
        else:
            if token not in _UNIT_ATOMS:
                raise ValueError(f"unknown unit atom: {token}")
            value = _UNIT_ATOMS[token]
        if self.peek() == "^":
            self.take()
            exponent_token = self.take()
            if not re.fullmatch(r"-?\d+", exponent_token):
                raise ValueError("unit exponents must be integers")
            exponent = int(exponent_token)
            if not -6 <= exponent <= 6:
                raise ValueError("unit exponent outside supported range")
            value = value.power(exponent)
        return value


def parse_unit(expression: str) -> Unit:
    if not isinstance(expression, str) or not expression.strip():
        raise ValueError("unit expression must be a non-empty string")
    return _Parser(expression).parse()


def _same_dimensions(left: Unit, right: Unit) -> bool:
    return left.dimensions == right.dimensions


def _same_scale(left: Unit, right: Unit) -> bool:
    return math.isclose(left.scale, right.scale, rel_tol=1e-10, abs_tol=1e-15)


def validate_model_units(definition: dict) -> dict:
    """Validate state, time and mass-action rate dimensions and return a report."""
    states = definition.get("states", [])
    parameters = definition.get("parameters", [])
    reactions = definition.get("reactions", [])
    time_unit_name = definition.get("time_unit", "time")
    time_unit = parse_unit(time_unit_name)
    if time_unit.dimensions != (("T", 1),):
        raise ValueError("time_unit must be a supported time unit such as time, s, min, h or day")

    state_units = {item["name"]: parse_unit(item["unit"]) for item in states}
    if state_units:
        first_name = next(iter(state_units))
        first_unit = state_units[first_name]
        for name, unit in state_units.items():
            if not _same_dimensions(first_unit, unit) or not _same_scale(first_unit, unit):
                raise ValueError(
                    "all state variables must use dimensionally compatible units with the same scale; "
                    f"{first_name}={states[[x['name'] for x in states].index(first_name)]['unit']!r}, "
                    f"{name} has an incompatible unit"
                )
    parameter_units = {item["name"]: parse_unit(item["unit"]) for item in parameters}
    checked_reactions: list[dict] = []
    for reaction in reactions:
        total_order = sum(int(order) for order in reaction.get("reactants", {}).values())
        state_unit = next(iter(state_units.values()))
        expected_dimensions = dict(state_unit.dimensions)
        expected_dimensions = {key: exponent * (1 - total_order) for key, exponent in expected_dimensions.items()}
        expected_dimensions["T"] = expected_dimensions.get("T", 0) - 1
        expected = Unit.build((state_unit.scale ** (1 - total_order)) / time_unit.scale, expected_dimensions)
        actual = parameter_units[reaction["rate_parameter"]]
        if not _same_dimensions(actual, expected) or not _same_scale(actual, expected):
            raise ValueError(
                f"rate parameter {reaction['rate_parameter']} has unit {next(x['unit'] for x in parameters if x['name'] == reaction['rate_parameter'])!r}; "
                f"reaction {reaction['reaction_id']} of order {total_order} requires a dimensionally consistent rate unit"
            )
        checked_reactions.append({
            "reaction_id": reaction["reaction_id"],
            "rate_parameter": reaction["rate_parameter"],
            "total_reaction_order": total_order,
            "expected_rate_unit_dimensions": dict(expected.dimensions),
        })

    return {
        "time_unit": time_unit_name,
        "state_unit_dimensions": dict(next(iter(state_units.values())).dimensions) if state_units else {},
        "state_units_share_scale": True,
        "reaction_rate_units_checked": len(checked_reactions),
        "reactions": checked_reactions,
        "unit_validation": "passed",
    }
