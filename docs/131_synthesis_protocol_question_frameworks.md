# 131 — Synthesis protocol question frameworks

V4.17.0 stores a scientific review question as structured data. Supported frameworks:

- **PICO** — population, intervention/exposure, comparator, outcome.
- **PECO** — population, exposure, comparator, outcome.
- **PCC** — population, concept, context.
- **SPIDER** — sample, phenomenon of interest, design, evaluation, research type.
- **PICo** — population, phenomenon of interest, context.
- **other** — custom `question_text`.

The API validates required fields for the selected framework. These structures are question templates, not an assertion that all review questions fit one framework. The protocol also stores review type, eligibility criteria, target outcomes, eligible study designs and biological domains.

Protocol status is immutable: `draft`, `registered`, or `finalized_without_registration`. A registered version must include a registration reference. Draft versions cannot be screened or frozen. Status changes require a new protocol version with an explicit amendment record.
