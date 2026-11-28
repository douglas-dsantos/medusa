"""Restricted CellML 2.0 interoperability bridge for MEDUSA mass-action ODE models.

Supports deterministic export and import of MEDUSA's restricted ODE subset:
constant-compartment state variables coupled via mass-action reaction flux
definitions (`flux_<reaction_id> = k * prod(reactants^power)`) and linear
stoichiometric differential equations (`d(state)/d(time) = sum(c * flux)`).
This is a subset bridge rather than a general CellML 2.0 solver or validator.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any

from medusa.mechanistic.units import parse_unit, validate_model_units

CELLML_NS = "http://www.cellml.org/cellml/2.0#"
MATH_NS = "http://www.w3.org/1998/Math/MathML"
MAX_CELLML_BYTES = 1_000_000

ET.register_namespace("", CELLML_NS)
ET.register_namespace("math", MATH_NS)

_UNIT_EXPORT_META = {
    "time": {"cellml_id": "medusa_time", "base": "second", "exponent": "1"},
    "s": {"cellml_id": "medusa_time", "base": "second", "exponent": "1"},
    "sec": {"cellml_id": "medusa_time", "base": "second", "exponent": "1"},
    "second": {"cellml_id": "medusa_time", "base": "second", "exponent": "1"},
    "min": {"cellml_id": "medusa_minute", "base": "second", "exponent": "1", "multiplier": "60"},
    "minute": {"cellml_id": "medusa_minute", "base": "second", "exponent": "1", "multiplier": "60"},
    "h": {"cellml_id": "medusa_hour", "base": "second", "exponent": "1", "multiplier": "3600"},
    "hr": {"cellml_id": "medusa_hour", "base": "second", "exponent": "1", "multiplier": "3600"},
    "hour": {"cellml_id": "medusa_hour", "base": "second", "exponent": "1", "multiplier": "3600"},
    "day": {"cellml_id": "medusa_day", "base": "second", "exponent": "1", "multiplier": "86400"},
    "d": {"cellml_id": "medusa_day", "base": "second", "exponent": "1", "multiplier": "86400"},
}


def _ctag(name: str) -> str:
    return f"{{{CELLML_NS}}}{name}"


def _mtag(name: str) -> str:
    return f"{{{MATH_NS}}}{name}"


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _unit_id_for(expr: str, used: dict[str, str]) -> str:
    if expr in used:
        return used[expr]
    safe = f"medusa_u_{len(used) + 1}"
    used[expr] = safe
    return safe


_CELLML_DIM_MAP = {
    "T": "second",
    "N": "mole",
    "L": "metre",
    "V": "litre",
    "M": "kilogram",
    "Q": "dimensionless",
}


def _append_unit_definition(model_el: ET.Element, unit_id: str, unit_expr: str) -> None:
    units_el = ET.SubElement(model_el, _ctag("units"), {"name": unit_id, "medusa_unit": unit_expr})
    if unit_expr in _UNIT_EXPORT_META:
        meta = _UNIT_EXPORT_META[unit_expr]
        attrs = {"units": meta["base"], "exponent": meta["exponent"]}
        if "multiplier" in meta:
            attrs["multiplier"] = meta["multiplier"]
        ET.SubElement(units_el, _ctag("unit"), attrs)
        return
    parsed = parse_unit(unit_expr)
    if not parsed.dimensions:
        ET.SubElement(units_el, _ctag("unit"), {"units": "dimensionless", "exponent": "1"})
        return
    for idx, (dim_key, exponent) in enumerate(parsed.dimensions):
        attrs = {"units": _CELLML_DIM_MAP.get(dim_key, "dimensionless"), "exponent": str(exponent)}
        if idx == 0 and not math.isclose(parsed.scale, 1.0, rel_tol=1e-12):
            attrs["multiplier"] = f"{parsed.scale:g}"
        ET.SubElement(units_el, _ctag("unit"), attrs)


def _build_flux_math(math_root: ET.Element, reaction: dict[str, Any]) -> None:
    rx_id = reaction["reaction_id"]
    flux_name = f"flux_{rx_id}"
    eq = ET.SubElement(math_root, _mtag("apply"))
    ET.SubElement(eq, _mtag("eq"))
    ET.SubElement(eq, _mtag("ci")).text = flux_name

    reactants = reaction.get("reactants", {})
    if not reactants:
        ET.SubElement(eq, _mtag("ci")).text = reaction["rate_parameter"]
        return

    times = ET.SubElement(eq, _mtag("apply"))
    ET.SubElement(times, _mtag("times"))
    ET.SubElement(times, _mtag("ci")).text = reaction["rate_parameter"]
    for sp, order in reactants.items():
        if order == 1:
            ET.SubElement(times, _mtag("ci")).text = sp
        else:
            pw = ET.SubElement(times, _mtag("apply"))
            ET.SubElement(pw, _mtag("power"))
            ET.SubElement(pw, _mtag("ci")).text = sp
            ET.SubElement(pw, _mtag("cn")).text = str(order)


def _append_scaled_flux(parent: ET.Element, coeff: int, rx_id: str) -> None:
    flux_name = f"flux_{rx_id}"
    if coeff == 1:
        ET.SubElement(parent, _mtag("ci")).text = flux_name
        return
    if coeff == -1:
        minus = ET.SubElement(parent, _mtag("apply"))
        ET.SubElement(minus, _mtag("minus"))
        ET.SubElement(minus, _mtag("ci")).text = flux_name
        return
    times = ET.SubElement(parent, _mtag("apply"))
    ET.SubElement(times, _mtag("times"))
    ET.SubElement(times, _mtag("cn")).text = str(coeff)
    ET.SubElement(times, _mtag("ci")).text = flux_name


def _build_state_ode_math(math_root: ET.Element, state_name: str, reactions: list[dict[str, Any]]) -> None:
    eq = ET.SubElement(math_root, _mtag("apply"))
    ET.SubElement(eq, _mtag("eq"))
    diff = ET.SubElement(eq, _mtag("apply"))
    ET.SubElement(diff, _mtag("diff"))
    bvar = ET.SubElement(diff, _mtag("bvar"))
    ET.SubElement(bvar, _mtag("ci")).text = "time"
    ET.SubElement(diff, _mtag("ci")).text = state_name

    terms = [
        (rx["reaction_id"], int(rx["stoichiometry"][state_name]))
        for rx in reactions
        if state_name in rx.get("stoichiometry", {}) and rx["stoichiometry"][state_name] != 0
    ]
    if not terms:
        ET.SubElement(eq, _mtag("cn")).text = "0"
    elif len(terms) == 1:
        rx_id, coeff = terms[0]
        _append_scaled_flux(eq, coeff, rx_id)
    else:
        plus = ET.SubElement(eq, _mtag("apply"))
        ET.SubElement(plus, _mtag("plus"))
        for rx_id, coeff in terms:
            _append_scaled_flux(plus, coeff, rx_id)


def export_cellml(model_id: str, name: str, definition: dict[str, Any]) -> str:
    """Export a restricted MEDUSA mass-action model definition to CellML 2.0 XML."""
    time_unit = definition.get("time_unit", "time")
    root = ET.Element(_ctag("model"), {"name": model_id, "medusa_name": name})

    unit_map: dict[str, str] = {}
    time_uid = _unit_id_for(time_unit, unit_map)
    state_uids = {s["name"]: _unit_id_for(s["unit"], unit_map) for s in definition["states"]}
    param_uids = {p["name"]: _unit_id_for(p["unit"], unit_map) for p in definition["parameters"]}
    flux_expr = f"{definition['states'][0]['unit']}/{time_unit}" if definition["states"] else f"1/{time_unit}"
    flux_uid = _unit_id_for(flux_expr, unit_map)

    for expr, uid in unit_map.items():
        _append_unit_definition(root, uid, expr)

    env_comp = ET.SubElement(root, _ctag("component"), {"name": "environment"})
    ET.SubElement(env_comp, _ctag("variable"), {"name": "time", "units": time_uid, "interface": "public"})

    kin_comp = ET.SubElement(root, _ctag("component"), {"name": "kinetics"})
    ET.SubElement(kin_comp, _ctag("variable"), {"name": "time", "units": time_uid, "interface": "public"})
    for s in definition["states"]:
        ET.SubElement(
            kin_comp,
            _ctag("variable"),
            {
                "name": s["name"],
                "units": state_uids[s["name"]],
                "initial_value": "1",
            },
        )
    for p in definition["parameters"]:
        ET.SubElement(
            kin_comp,
            _ctag("variable"),
            {
                "name": p["name"],
                "units": param_uids[p["name"]],
                "initial_value": str(p["default_value"]),
            },
        )
    for rx in definition["reactions"]:
        ET.SubElement(
            kin_comp,
            _ctag("variable"),
            {"name": f"flux_{rx['reaction_id']}", "units": flux_uid},
        )

    math_root = ET.SubElement(kin_comp, _mtag("math"))
    for rx in definition["reactions"]:
        _build_flux_math(math_root, rx)
    for s in definition["states"]:
        _build_state_ode_math(math_root, s["name"], definition["reactions"])

    conn = ET.SubElement(root, _ctag("connection"), {"component_1": "environment", "component_2": "kinetics"})
    ET.SubElement(conn, _ctag("map_variables"), {"variable_1": "time", "variable_2": "time"})

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _parse_flux_rhs(rhs: ET.Element, parameter_names: set[str], state_names: set[str]) -> tuple[str, dict[str, int]]:
    local = _local(rhs)
    if local == "ci":
        name = (rhs.text or "").strip()
        if name not in parameter_names:
            raise ValueError(f"zeroth-order flux expression must reference a declared parameter, got {name!r}")
        return name, {}
    if local != "apply" or len(rhs) < 3 or _local(rhs[0]) != "times":
        raise ValueError("only multiplicative mass-action flux expressions are supported in CellML import")
    factors: list[str] = []
    for factor in list(rhs)[1:]:
        floc = _local(factor)
        if floc == "ci" and factor.text:
            factors.append(factor.text.strip())
        elif floc == "apply" and len(factor) == 3 and _local(factor[0]) == "power" and _local(factor[1]) == "ci" and _local(factor[2]) == "cn":
            try:
                exponent = int(float((factor[2].text or "").strip()))
            except ValueError as exc:
                raise ValueError("species powers in CellML must be integers") from exc
            if not 1 <= exponent <= 3:
                raise ValueError("species powers in CellML must be between 1 and 3")
            sp_name = (factor[1].text or "").strip()
            factors.extend([sp_name] * exponent)
        else:
            raise ValueError("unsupported factor in CellML flux MathML")

    rates = [name for name in factors if name in parameter_names]
    if len(rates) != 1:
        raise ValueError("each CellML reaction flux must include exactly one constant rate parameter")
    reactants: dict[str, int] = {}
    for name in factors:
        if name == rates[0]:
            continue
        if name not in state_names:
            raise ValueError(f"unknown species {name!r} referenced in CellML flux expression")
        reactants[name] = reactants.get(name, 0) + 1
    return rates[0], reactants


def _parse_scaled_flux_term(term: ET.Element, flux_names: set[str]) -> tuple[str, int]:
    loc = _local(term)
    if loc == "ci":
        fname = (term.text or "").strip()
        if fname not in flux_names:
            raise ValueError(f"unknown flux variable {fname!r} in CellML ODE")
        return fname[5:], 1
    if loc == "apply" and len(term) == 2 and _local(term[0]) == "minus" and _local(term[1]) == "ci":
        fname = (term[1].text or "").strip()
        if fname not in flux_names:
            raise ValueError(f"unknown flux variable {fname!r} in CellML ODE")
        return fname[5:], -1
    if loc == "apply" and len(term) == 3 and _local(term[0]) == "times":
        a, b = term[1], term[2]
        if _local(a) == "cn" and _local(b) == "ci":
            coeff_raw, fname = (a.text or "").strip(), (b.text or "").strip()
        elif _local(a) == "ci" and _local(b) == "cn":
            fname, coeff_raw = (a.text or "").strip(), (b.text or "").strip()
        else:
            raise ValueError("unsupported stoichiometric scaling term in CellML ODE")
        if fname not in flux_names:
            raise ValueError(f"unknown flux variable {fname!r} in CellML ODE")
        try:
            coeff = int(float(coeff_raw))
        except ValueError as exc:
            raise ValueError("stoichiometric coefficients in CellML must be integers") from exc
        if coeff == 0 or not -3 <= coeff <= 3:
            raise ValueError("stoichiometric coefficients in CellML must be non-zero integers in [-3, 3]")
        return fname[5:], coeff
    raise ValueError("unsupported ODE right-hand-side term in CellML import")


def _parse_ode_terms(rhs: ET.Element, flux_names: set[str]) -> list[tuple[str, int]]:
    if _local(rhs) == "cn" and float((rhs.text or "nan").strip()) == 0.0:
        return []
    if _local(rhs) == "apply" and len(rhs) >= 2 and _local(rhs[0]) == "plus":
        return [_parse_scaled_flux_term(child, flux_names) for child in list(rhs)[1:]]
    return [_parse_scaled_flux_term(rhs, flux_names)]


def import_cellml(xml_text: str) -> dict[str, Any]:
    """Import a restricted CellML 2.0 XML document into MEDUSA mechanistic schema format."""
    if len(xml_text.encode("utf-8")) > MAX_CELLML_BYTES:
        raise ValueError("CellML document exceeds 1 MB limit")
    upper = xml_text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("DTD and entity declarations are not accepted")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML: {exc}") from exc

    if root.tag != _ctag("model"):
        raise ValueError("only CellML 2.0 (http://www.cellml.org/cellml/2.0#) <model> documents are supported")
    if root.findall(_ctag("import")):
        raise ValueError("external CellML <import> components are outside the supported subset")

    unit_expr_by_id: dict[str, str] = {
        "medusa_time": "time",
        "medusa_amount": "a.u.",
        "medusa_per_time": "1/time",
    }
    for u_el in root.findall(_ctag("units")):
        uid = u_el.attrib.get("name", "")
        med_u = u_el.attrib.get("medusa_unit")
        if uid and med_u:
            unit_expr_by_id[uid] = med_u

    kin_comp = None
    for comp in root.findall(_ctag("component")):
        if comp.attrib.get("name") == "kinetics":
            kin_comp = comp
            break
    if kin_comp is None:
        comps = [c for c in root.findall(_ctag("component")) if c.find(_mtag("math")) is not None]
        if len(comps) == 1:
            kin_comp = comps[0]
    if kin_comp is None:
        raise ValueError("CellML model must declare a kinetics component with MathML equations")

    math_root = kin_comp.find(_mtag("math"))
    if math_root is None:
        raise ValueError("CellML kinetics component requires a MathML <math> element")

    variables: dict[str, dict[str, str]] = {}
    for var_el in kin_comp.findall(_ctag("variable")):
        vname = var_el.attrib.get("name", "")
        if vname:
            variables[vname] = dict(var_el.attrib)

    time_uid = variables.get("time", {}).get("units", "medusa_time")
    time_unit = unit_expr_by_id.get(time_uid, "time")

    diff_states: list[str] = []
    flux_equations: dict[str, ET.Element] = {}
    ode_equations: dict[str, ET.Element] = {}

    for stmt in list(math_root):
        if _local(stmt) != "apply" or len(stmt) != 3 or _local(stmt[0]) != "eq":
            raise ValueError("CellML MathML statements must be <apply><eq/>lhs rhs</apply> equations")
        lhs, rhs = stmt[1], stmt[2]
        if _local(lhs) == "ci":
            vname = (lhs.text or "").strip()
            if not vname.startswith("flux_") or len(vname) <= 5:
                raise ValueError(f"unsupported algebraic variable assignment {vname!r}; expected 'flux_<reaction_id>'")
            flux_equations[vname] = rhs
        elif _local(lhs) == "apply" and len(lhs) == 3 and _local(lhs[0]) == "diff":
            bvar = lhs[1]
            target = lhs[2]
            if _local(bvar) != "bvar" or len(bvar) != 1 or _local(bvar[0]) != "ci" or _local(target) != "ci":
                raise ValueError("CellML differential must have form d(state)/d(time)")
            if (bvar[0].text or "").strip() != "time":
                raise ValueError("CellML integration independent variable must be 'time'")
            st_name = (target.text or "").strip()
            if st_name not in diff_states:
                diff_states.append(st_name)
            ode_equations[st_name] = rhs
        else:
            raise ValueError("unsupported MathML left-hand side in CellML import")

    if not diff_states:
        raise ValueError("CellML model must define at least one state differential equation")
    if not flux_equations:
        raise ValueError("CellML model must define at least one reaction flux equation ('flux_<id>')")

    flux_names = set(flux_equations)
    state_names_set = set(diff_states)
    reserved = {"time"} | state_names_set | flux_names

    parameters: list[dict[str, Any]] = []
    for vname, attrs in variables.items():
        if vname in reserved:
            continue
        raw_val = attrs.get("initial_value")
        if raw_val is None:
            raise ValueError(f"kinetic parameter {vname!r} in CellML requires initial_value")
        try:
            val = float(raw_val)
        except ValueError as exc:
            raise ValueError(f"non-numeric initial_value for CellML parameter {vname!r}") from exc
        if not math.isfinite(val) or val <= 0:
            raise ValueError(f"CellML rate parameter {vname!r} must have a finite positive initial_value")
        u_raw = attrs.get("units", "medusa_per_time")
        parameters.append({
            "name": vname,
            "unit": unit_expr_by_id.get(u_raw, u_raw if u_raw != "medusa_per_time" else "1/time"),
            "default_value": val,
            "lower_bound": val * 0.01,
            "upper_bound": val * 100.0,
            "description": "Imported from CellML 2.0",
        })
    if not parameters:
        raise ValueError("CellML model must declare at least one positive kinetic parameter")
    parameter_names_set = {p["name"] for p in parameters}

    states: list[dict[str, Any]] = []
    for st_name in diff_states:
        attrs = variables.get(st_name)
        if attrs is None:
            raise ValueError(f"differential state variable {st_name!r} is missing a <variable> declaration")
        u_raw = attrs.get("units", "medusa_amount")
        states.append({
            "name": st_name,
            "unit": unit_expr_by_id.get(u_raw, "a.u." if u_raw == "medusa_amount" else u_raw),
            "description": "Imported from CellML 2.0",
        })

    rx_stoich: dict[str, dict[str, int]] = {fn[5:]: {} for fn in flux_equations}
    for st_name, rhs in ode_equations.items():
        for rx_id, coeff in _parse_ode_terms(rhs, flux_names):
            rx_stoich[rx_id][st_name] = rx_stoich[rx_id].get(st_name, 0) + coeff

    reactions: list[dict[str, Any]] = []
    for flux_var, rhs in flux_equations.items():
        rx_id = flux_var[5:]
        rate_param, reactants = _parse_flux_rhs(rhs, parameter_names_set, state_names_set)
        stoich = {k: v for k, v in rx_stoich[rx_id].items() if v != 0}
        if not stoich or not any(v < 0 for v in stoich.values()):
            raise ValueError(f"CellML reaction {rx_id!r} must consume at least one state variable")
        reactions.append({
            "reaction_id": rx_id,
            "rate_parameter": rate_param,
            "reactants": reactants,
            "stoichiometry": stoich,
        })

    candidate = {
        "model_id": root.attrib.get("name", "cellml_import_model"),
        "name": root.attrib.get("medusa_name", root.attrib.get("name", "Imported CellML model")),
        "version": "1.0.0",
        "purpose": "Restricted CellML 2.0 import for synthetic research modeling and verification.",
        "states": states,
        "parameters": parameters,
        "reactions": reactions,
        "time_unit": time_unit,
        "linked_mechanism_codes": [],
        "reference_notes": "Imported from CellML 2.0 restricted ODE subset; not a general CellML biological validator.",
    }
    validate_model_units(candidate)
    return candidate
