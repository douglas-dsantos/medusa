# Next Milestone — MEDUSA V4.7.0

## Operational SLOs, Alert Delivery & Scheduled Backup Policies

Recommended scope:

1. Define measurable operational objectives for API availability, promotion completion, backup age and restore-drill recency.
2. Add configurable alert thresholds with explicit warning/critical states.
3. Expose Prometheus-compatible counters and histograms without publishing sensitive identifiers.
4. Add a scheduler integration contract rather than embedding an unbounded background worker into the API process.
5. Record backup schedules, outcomes and retention policy changes as immutable operational evidence.
6. Support encrypted/off-host backup targets after selecting and validating a storage backend.
7. Add a PostgreSQL multiworker HTTP concurrency test using isolated test data.

No alert threshold should imply biological quality or clinical readiness. Scheduled backups and notifications must be configured explicitly by the operator.
