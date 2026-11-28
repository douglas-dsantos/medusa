# Next milestone — MEDUSA V3.8.0

Recommended scope: **Ontology-aware Identity and Cross-Reference Validation**. Build a controlled layer for cross-reference validation against declared namespaces, taxon-aware entity checks, identifier versioning, canonical synonym sets, and explicit ambiguous-match adjudication.

Suggested order:
1. Add namespace registry and permitted entity types per namespace.
2. Add taxon and organism compatibility checks for mapped genes/proteins.
3. Add canonical external identifier records with release/version metadata.
4. Add alias/synonym records while retaining original identifiers.
5. Add conflict reports for one source identifier mapping to several canonical entities or vice versa.
6. Add optional, rate-limited external lookup adapters only after each source's API and terms are reviewed.

No fuzzy match should auto-promote. No cross-species equivalence should be presumed.
