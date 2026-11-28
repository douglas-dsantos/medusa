# MEDUSA V4.42.0 — Next methodological milestone

## Recommended V4.43.0

**Moment-Bound Sensitivity, Endpoint-Specific Governance & External Replication**

Priorities:

1. Allow defensible, endpoint-specific conditional moment bounds rather than one common bound across every scenario, candidate and metric.
2. Add pre-analysis sensitivity grids for plausible moment bounds and show how confidence-sequence widths and stopping decisions change. Never select a bound after inspecting observed paired outcomes.
3. Validate finite-variance Catoni and p-Catoni implementations against an independently coded mathematical reference and, where available, the published `catoni-confseq` implementation. Record tolerances and package versions.
4. Compare time-uniform crossing behaviour against exact finite-sample null designs where available, and increase independent streams enough to obtain useful Monte Carlo uncertainty for false-signal rates.
5. Explore conditional/non-identically distributed streams while retaining explicit assumptions on the conditional central-moment bound.

The next version should not infer a moment bound from the same observed score stream. A bound must be fixed before outcome inspection and justified by design, analytic distributional knowledge, or external data. If no defensible bound is available, MEDUSA should continue to offer fixed-horizon descriptive or robust analyses, not a Catoni time-uniform guarantee.

All work remains synthetic-only. Mathematical calibration does not establish biological validity, clinical utility, or authorization for patient-level inference or production evidence pooling.
