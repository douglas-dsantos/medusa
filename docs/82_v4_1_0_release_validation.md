# MEDUSA V4.1.0 — Release Validation

## Release summary

- Version: `4.1.0`
- Release: Snapshot-to-Mapping Workflow Orchestration
- Alembic head: `0014_snapshot_mapping_workflow_orchestration`
- Base: MEDUSA V4.0.0
- Workflow engine: `1.0.0`

## Validation results

| Check | Result |
|---|---|
| Automated tests | 163 passed |
| Python compileall | Passed |
| Fresh SQLite migration to head | Passed |
| Upgrade from V4.0.0 revision 0013 to head | Passed |
| Existing canonical-node preservation during upgrade | Passed |
| Alembic metadata check | No pending operations |
| SQLite append-only UPDATE/DELETE triggers | Verified blocking both operations |
| ZIP CRC/integrity | Passed |

## Added test coverage

- Exact identifier mapping to a compatible canonical node.
- Snapshot JSON is re-hashed before staging orchestration and compared with the stored fetch/bridge digest.
- New canonical-node draft creation without canonical insertion.
- Repeated workflow execution skips already proposed records with the same digest.
- Node-type conflict and label-only ambiguity are surfaced separately.
- Snapshot comparison identifies a field-level JSON path within a response list.
- Workflow and bridge read endpoints.
- Promotion rejects a proposal if its source-record digest does not match the current staged record.
- Canonical registry remains unchanged by orchestration.

## Limitations and unverified environments

- PostgreSQL was not exercised against a live server; its trigger path follows the project's existing immutable-record function contract but remains unverified in this release run.
- Live HGNC, UniProtKB and Reactome HTTP calls were not performed; adapter fixtures remain synthetic.
- No external biological validation or semantic ontology reasoning was performed.
- The digest is an integrity checksum, not a signature by the external source.
- The workflow does not prove biological identity, causation, interaction, relevance, or clinical utility.
- The engine does not automatically assess source licenses; the existing separate curator process remains required.

## Safety and scope

V4.1.0 is a research software prototype using synthetic software fixtures. It is not validated for diagnosis, prognosis, treatment, patient monitoring or clinical decision-making.
