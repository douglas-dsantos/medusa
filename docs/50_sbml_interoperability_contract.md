# MEDUSA V3.4.1 — SBML interoperability contract

## Scope

The bridge targets SBML Level 3 Version 2 Core Release 2 as an interchange format, but implements only a deliberately narrow subset compatible with MEDUSA's existing irreversible mass-action ODE representation.

## Import subset

- SBML root must declare Level 3, Version 2 and the Core namespace.
- XML input maximum: 1 MB. DTD and entity declarations are rejected.
- Compartments must be constant.
- Species must be dynamic (not boundary or constant).
- Kinetic parameters must be global, constant, finite and positive.
- Reactions must be irreversible and include reactants/products.
- Kinetic law MathML must be a multiplicative expression containing exactly one global rate parameter and reactant species factors/powers (integer powers 1–3).
- Imported content is passed through MEDUSA Pydantic and dimensional-unit validation before persistence.

## Export subset

Exports MEDUSA states, global rate parameters and irreversible mass-action reactions. It emits unit definitions for MEDUSA arbitrary quantities and inverse-time parameters. The export uses synthetic initial amounts solely to make a structurally complete interchange document; these values are not inferred from experiments and are not the model's simulation initial conditions.

## API

- `GET /mechanistic-models/{model_id}/sbml`
- `POST /mechanistic-models/import-sbml` with `Content-Type: application/xml`

Both routes require authentication. Import registers a new immutable model with an `-SBML-IMPORT` identifier suffix.

## Explicit non-goals

This is not a complete SBML parser, writer, validator, or semantic equivalence proof. Events, rules, reversible reactions, dynamic compartments, boundary/constant species, Level 3 packages, arbitrary MathML and annotations are not supported. Full independent validation should use libSBML and/or the official SBML validation tools. Import/export round-trip tests establish preservation only for the supported MEDUSA subset.
