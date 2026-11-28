"""Restricted SBML L3V2 Core bridge for MEDUSA mass-action models.

Supports only constant-volume, non-boundary species and irreversible reactions
whose kinetic law is a product of one parameter and reactant species powers.
It is deliberately not a general SBML implementation; use libSBML for full validation.
"""
from __future__ import annotations
import math
import xml.etree.ElementTree as ET
from typing import Any

CORE = "http://www.sbml.org/sbml/level3/version2/core"
MATH = "http://www.w3.org/1998/Math/MathML"
ET.register_namespace("", CORE)
ET.register_namespace("math", MATH)


def _tag(name: str) -> str:
    return f"{{{CORE}}}{name}"


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def import_sbml(xml_text: str) -> dict[str, Any]:
    if len(xml_text.encode("utf-8")) > 1_000_000:
        raise ValueError("SBML document exceeds 1 MB limit")
    if "<!DOCTYPE" in xml_text.upper() or "<!ENTITY" in xml_text.upper():
        raise ValueError("DTD and entity declarations are not accepted")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML: {exc}") from exc
    if _local(root) != "sbml" or root.attrib.get("level") != "3" or root.attrib.get("version") != "2":
        raise ValueError("only SBML Level 3 Version 2 Core is supported")
    model = root.find(_tag("model"))
    if model is None:
        raise ValueError("SBML model element is required")
    compartments = model.find(_tag("listOfCompartments"))
    if compartments is not None:
        for compartment in compartments.findall(_tag("compartment")):
            if compartment.attrib.get("constant", "true") != "true":
                raise ValueError("dynamic compartments are outside the supported subset")
    species_list = model.find(_tag("listOfSpecies"))
    if species_list is None:
        raise ValueError("at least one species is required")
    states = []
    for sp in species_list.findall(_tag("species")):
        if sp.attrib.get("boundaryCondition", "false") == "true" or sp.attrib.get("constant", "false") == "true":
            raise ValueError("boundary/constant species are outside the supported subset")
        states.append({"name": sp.attrib["id"], "unit": "a.u." if sp.attrib.get("substanceUnits") == "medusa_amount" else sp.attrib.get("substanceUnits", "a.u."), "description": "Imported from SBML"})
    plist = model.find(_tag("listOfParameters"))
    if plist is None:
        raise ValueError("global kinetic parameters are required")
    params = []
    for p in plist.findall(_tag("parameter")):
        if p.attrib.get("constant", "true") != "true":
            raise ValueError("non-constant parameters are outside the supported subset")
        value = float(p.attrib.get("value", "nan"))
        if not math.isfinite(value) or value <= 0:
            raise ValueError("kinetic parameters must be finite positive numbers")
        params.append({"name": p.attrib["id"], "unit": "1/time" if p.attrib.get("units") == "medusa_per_time" else p.attrib.get("units", "1/time"), "default_value": value,
                       "lower_bound": value * 0.01, "upper_bound": value * 100, "description": "Imported from SBML"})
    pmap = {p["name"]: p for p in params}
    reactions = []
    rlist = model.find(_tag("listOfReactions"))
    if rlist is None:
        raise ValueError("listOfReactions is required")
    for rx in rlist.findall(_tag("reaction")):
        if rx.attrib.get("reversible", "false") == "true":
            raise ValueError("reversible reactions are outside the supported subset")
        reactants, stoich = {}, {}
        reactant_list = rx.find(_tag("listOfReactants"))
        for item in (list(reactant_list) if reactant_list is not None else []):
            sid = item.attrib["species"]; n = int(float(item.attrib.get("stoichiometry", "1")))
            if n < 1 or n > 3: raise ValueError("reactant stoichiometry must be an integer from 1 to 3")
            reactants[sid] = n; stoich[sid] = -n
        product_list = rx.find(_tag("listOfProducts"))
        for item in (list(product_list) if product_list is not None else []):
            sid = item.attrib["species"]; n = int(float(item.attrib.get("stoichiometry", "1")))
            if n < 1 or n > 3: raise ValueError("product stoichiometry must be an integer from 1 to 3")
            stoich[sid] = stoich.get(sid, 0) + n
        stoich = {k: v for k, v in stoich.items() if v}
        kl = rx.find(_tag("kineticLaw"))
        math_node = kl.find(f"{{{MATH}}}math") if kl is not None else None
        if math_node is None or len(math_node) != 1: raise ValueError("reaction requires supported MathML kineticLaw")
        expr = math_node[0]
        if _local(expr) != "apply" or len(expr) < 3 or _local(expr[0]) != "times":
            raise ValueError("only multiplicative mass-action MathML is supported")
        factors = list(expr)[1:]
        factor_names = []
        for factor in factors:
            if _local(factor) == "ci" and factor.text:
                factor_names.append(factor.text.strip())
            elif _local(factor) == "apply" and len(factor) == 3 and _local(factor[0]) == "power" and _local(factor[1]) == "ci" and _local(factor[2]) == "cn":
                try:
                    raw_exp = float(factor[2].text or "")
                    if not math.isfinite(raw_exp):
                        raise ValueError("non-finite exponent")
                    exponent = int(raw_exp)
                except (ValueError, OverflowError) as exc:
                    raise ValueError("species powers must be integer values") from exc
                if exponent < 1 or exponent > 3: raise ValueError("species powers must be between 1 and 3")
                factor_names.extend([factor[1].text.strip()] * exponent)
            else:
                raise ValueError("unsupported kineticLaw MathML factor")
        rates = [name for name in factor_names if name in pmap]
        if len(rates) != 1: raise ValueError("kineticLaw must contain exactly one global rate parameter")
        rate = rates[0]
        species_factors = [name for name in factor_names if name != rate]
        expected_factors = [name for name, order in reactants.items() for _ in range(order)]
        if sorted(species_factors) != sorted(expected_factors):
            raise ValueError("kineticLaw species terms must match reaction reactants")
        reactions.append({"reaction_id": rx.attrib["id"], "rate_parameter": rate, "reactants": reactants, "stoichiometry": stoich})
    if not reactions: raise ValueError("at least one reaction is required")
    return {"model_id": model.attrib.get("id", "sbml_import_model"), "name": model.attrib.get("name", model.attrib.get("id", "Imported SBML model")),
            "version": "1.0.0", "purpose": "Restricted SBML Level 3 Version 2 Core import for synthetic research and software verification.",
            "states": states, "parameters": params, "reactions": reactions, "time_unit": "s",
            "linked_mechanism_codes": [], "reference_notes": "Imported from SBML L3V2 Core; subset parser, not full SBML semantic validation."}


def export_sbml(model_id: str, name: str, definition: dict[str, Any]) -> str:
    root = ET.Element(_tag("sbml"), {"level": "3", "version": "2"})
    model = ET.SubElement(root, _tag("model"), {"id": model_id, "name": name})
    unit_list = ET.SubElement(model, _tag("listOfUnitDefinitions"))
    ud = ET.SubElement(unit_list, _tag("unitDefinition"), {"id": "medusa_amount"})
    ul = ET.SubElement(ud, _tag("listOfUnits")); ET.SubElement(ul, _tag("unit"), {"kind": "dimensionless", "exponent": "1", "scale": "0", "multiplier": "1"})
    ud = ET.SubElement(unit_list, _tag("unitDefinition"), {"id": "medusa_per_time"})
    ul = ET.SubElement(ud, _tag("listOfUnits")); ET.SubElement(ul, _tag("unit"), {"kind": "second", "exponent": "-1", "scale": "0", "multiplier": "1"})
    comps = ET.SubElement(model, _tag("listOfCompartments"))
    ET.SubElement(comps, _tag("compartment"), {"id": "default_compartment", "constant": "true", "size": "1"})
    sl = ET.SubElement(model, _tag("listOfSpecies"))
    for s in definition["states"]:
        ET.SubElement(sl, _tag("species"), {"id": s["name"], "compartment": "default_compartment", "initialAmount": "1", "hasOnlySubstanceUnits": "true", "boundaryCondition": "false", "constant": "false", "substanceUnits": "medusa_amount"})
    pl = ET.SubElement(model, _tag("listOfParameters"))
    for p in definition["parameters"]:
        ET.SubElement(pl, _tag("parameter"), {"id": p["name"], "value": str(p["default_value"]), "units": "medusa_per_time", "constant": "true"})
    rl = ET.SubElement(model, _tag("listOfReactions"))
    for r in definition["reactions"]:
        rx = ET.SubElement(rl, _tag("reaction"), {"id": r["reaction_id"], "reversible": "false", "fast": "false"})
        rct = ET.SubElement(rx, _tag("listOfReactants"))
        for sid, n in r["reactants"].items(): ET.SubElement(rct, _tag("speciesReference"), {"species": sid, "stoichiometry": str(n), "constant": "true"})
        prod = ET.SubElement(rx, _tag("listOfProducts"))
        for sid, coeff in r["stoichiometry"].items():
            if coeff > 0: ET.SubElement(prod, _tag("speciesReference"), {"species": sid, "stoichiometry": str(coeff), "constant": "true"})
        kl = ET.SubElement(rx, _tag("kineticLaw")); math_el = ET.SubElement(kl, f"{{{MATH}}}math")
        app = ET.SubElement(math_el, f"{{{MATH}}}apply"); ET.SubElement(app, f"{{{MATH}}}times")
        ET.SubElement(app, f"{{{MATH}}}ci").text = r["rate_parameter"]
        for sid, power in r["reactants"].items():
            if power == 1: ET.SubElement(app, f"{{{MATH}}}ci").text = sid
            else:
                pow_el = ET.SubElement(app, f"{{{MATH}}}apply"); ET.SubElement(pow_el, f"{{{MATH}}}power")
                ET.SubElement(pow_el, f"{{{MATH}}}ci").text = sid
                ET.SubElement(pow_el, f"{{{MATH}}}cn").text = str(power)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
