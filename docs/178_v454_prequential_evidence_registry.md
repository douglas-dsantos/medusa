# MEDUSA V4.54.0 — Prequential Evidence Registry & Filtration Integrity

## Objective
Create an append-only, hash-chained registry for hypotheses and evidence streams. The registry records when an evidence value became available, the hypothesis it concerns, the information-set digest, and the common filtration identifier. This is the prequential provenance substrate for the later online multiplicity procedures.

## Method
- Hypotheses, null specifications, and the protocol digest must be declared before evidence events.
- Each stream has a strictly increasing integer time index.
- Events from multiple hypotheses share one declared filtration identifier.
- Every event carries a digest of its information set and an upstream conditional-validity attestation.
- A SHA-256 chain links events and detects mutation, reordering, and truncation.
- The module reports the running maximum of each e-process and the Ville transform `min(1, 1 / max E_t)` as an anytime p-value process.

## Statistical scope
The module does **not** prove that an upstream process is an e-process. It checks provenance, chronology, and integrity only. The anytime p-value interpretation requires the upstream e-process validity under the relevant null and filtration. The common filtration requirement is material when multiple processes are later combined.

## Validation
Tests cover append/verify, invalid ordering, unregistered hypotheses, filtration mismatch, tampering, and invalid preregistration. Synthetic-only; no patient data or clinical inference.

## References
- Shafer et al. (2011), *Test Martingales, Bayes Factors and p-Values*, Statistical Science, DOI: 10.1214/10-STS347.
- Ramdas & Wang (2024), *Hypothesis Testing with E-values*, arXiv:2410.23614.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
