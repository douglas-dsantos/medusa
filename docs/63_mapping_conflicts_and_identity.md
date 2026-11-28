# Mapping conflicts and canonical identity

The suggestion engine reports exact identifier matches, duplicate exact matches, label candidates, and unmatched records. Labels are not stable identifiers. Even an exact identifier match can be wrong when namespace, taxon, isoform, organism, source release, or entity type is mis-specified.

`ambiguous`, `unmapped`, and `conflict` proposals cannot be approved. Curators should create a new, corrected proposal rather than editing an immutable proposal. A new proposal receives a new mapping ID and retains the prior proposal and review history.

For matched mappings, the target canonical record must already exist. For new mappings, the proposed canonical payload is validated with the same Pydantic contract as the ordinary biological registry endpoint. Edges are promoted only when endpoint nodes exist; evidence is promoted only when its referenced edge exists. The transaction rolls back if dependencies cannot be satisfied.

The implementation does not perform fuzzy similarity scoring, synonym expansion, ontology reasoning, sequence alignment, orthology inference, or cross-species equivalence resolution.
