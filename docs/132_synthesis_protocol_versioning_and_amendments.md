# 132 — Protocol versioning and amendments

Each protocol version is an immutable record identified by `protocol_version_id`, logical `protocol_id` and numeric semantic version. The same logical protocol cannot branch without an explicit `supersedes_protocol_version_id`; a successor version must be greater than its predecessor.

A superseding version requires:

- reason and reason category;
- timing relative to screening/results access (`before_screening`, `after_screening_started`, `after_results_access`, `unknown`);
- a non-empty list of changed fields.

The API creates an immutable amendment record linked to predecessor and successor versions. Historical versions remain queryable. Digests cover the structured question, criteria, outcomes, study designs, domains, status and registration metadata. A digest is an integrity checksum, not a cryptographic signature by a trusted authority.

The workflow intentionally does not mutate a draft version into a registered version. Instead, a new version records the change and its rationale, preserving chronology.
