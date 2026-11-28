# Next milestone after V4.3.0

## MEDUSA V4.4.0 — Promotion Execution Ledger & Reconciliation

Recommended scope:

1. Persist an execution plan derived from an approved readiness evaluation.
2. Bind the plan to the exact evaluation digest, mapping IDs, policy version, and source payload digest.
3. Provide a pre-execution recheck so approvals that became stale after the dry run cannot be used.
4. Improve idempotent handling and reconciliation of interrupted or partially completed promotion attempts.
5. Expose a promotion ledger linking evaluation → execution → canonical entities → provenance lineage.
6. Add explicit rollback strategy documentation without deleting append-only audit/lineage records.

The next release should not add automatic approval or automatic promotion.
