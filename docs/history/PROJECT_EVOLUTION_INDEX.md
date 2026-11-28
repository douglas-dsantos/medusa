# MEDUSA Project Evolution & Chat History Index

Generated at: `2026-11-13T21:38:20.281273+00:00`

## Honest Retrieval & Coverage Boundary

- Total project conversations cataloged: **9** (`chat_00_base` through `chat_08`)
- Verbatim transcript currently on disk: **1** (`chat_08` via shared snapshot `6af77cae-61e8-83e9-ad9e-7aa6489a6a6d`)
- Conversations ingested from OpenAI `conversations.json`: **0**
- Saved browser files ingested from `--html-dir`: **0**
- Remaining unretrieved `/share/...` links (`7` distinct URLs across 8 submitted links, with `6af77e0d-e8c4-83e8-9c87-832d84a30afd` pasted twice) were **not** auto-fetched after Cloudflare `challenge-platform` blocked link #2. They are cataloged without fabricated transcripts.

## Chronological ChatGPT Conversations (Base -> 8)

| Slot | Title | Retrieval Status | Observed Milestone / Boundary | Private / Share Reference |
| --- | --- | --- | --- | --- |
| `chat_00_base` | Informações sobre chimpanzé fêmea | `milestone_summary_only_from_user_prompt` | MEDUSA V3.3.2 — Longitudinal Statistical Foundation (preceding continuation header) | redacted-private-thread |
| `chat_01` | Informações sobre chimpanzé fêmea (1) | `milestone_summary_only_from_user_prompt` | MEDUSA V3.9.0 — External Reference Adapters & Versioned Source Synchronization | redacted-private-thread |
| `chat_02` | Informações sobre chimpanzé fêmea (2) | `milestone_summary_only_from_user_prompt` | MEDUSA V4.18.0 — Synthesis Input Package & Preflight Validation | redacted-private-thread |
| `chat_03` | Informações sobre chimpanzé fêmea (3) | `milestone_summary_only_from_user_prompt` | MEDUSA V4.27.0 | redacted-private-thread |
| `chat_04` | Informações sobre chimpanzé fêmea (4) | `milestone_summary_only_from_user_prompt` | MEDUSA V4.35.0 | redacted-private-thread |
| `chat_05` | Informações sobre chimpanzé fêmea (5) | `milestone_summary_only_from_user_prompt` | MEDUSA V4.84.0–V4.93.0 — Specific Mechanism Research Credibility Gate | redacted-private-thread |
| `chat_06` | Informações sobre chimpanzé fêmea (6) | `milestone_summary_only_from_user_prompt` | MEDUSA V5.73.0 — audit and consolidation (flagged V4.64–V4.93 archive/doc gap) | redacted-private-thread |
| `chat_07` | Informações sobre chimpanzé fêmea (7) | `milestone_summary_only_from_user_prompt` | MEDUSA V4.93 RI4 OPS1 — Complete Operational Distribution & Source Code | redacted-private-thread |
| `chat_08` | Informações sobre chimpanzé fêmea (8) | `retrieved_verbatim` | MEDUSA V4.93 RI4 OPS1 split archive guidance & request for full conversations.json history | https://chatgpt.com/share/6af77cae-61e8-83e9-ad9e-7aa6489a6a6d |

## Supplied Public Share URLs

| Share ID | Status | Mapped Slot | Notes |
| --- | --- | --- | --- |
| `6af77cae-61e8-83e9-ad9e-7aa6489a6a6d` | `retrieved_verbatim` | `chat_08` | Retrieved in full; title confirmed as 'Informações sobre chimpanzé fêmea (8)'. |
| `6af77df9-afe8-83e9-b09a-61f2be31af2d` | `blocked_cloudflare_challenge_platform` | `unverified_due_to_antibot` | Probed via agent-browser and halted immediately when Cloudflare ['challenge-platform'] was detected. |
| `6af77e0d-e8c4-83e8-9c87-832d84a30afd` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Submitted twice by user; not probed after anti-bot challenge block on peer share URL. |
| `6af77e65-5fa4-83e8-b2b8-398110b475e8` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |
| `6af77e87-ba78-83e8-899c-6d206eab1c8d` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |
| `6af77ec9-cdcc-83e9-9234-88c467abeac4` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |
| `6af77ee0-c8dc-83e9-9258-f868b659f79a` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |
| `6af77f02-0a6c-83e9-881e-4bea8053c613` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |
| `6af77f1a-4734-83ea-8a75-8e61b99fb658` | `not_probed_after_challenge_platform_block` | `unverified_due_to_antibot` | Pending user OpenAI conversations.json export or manual browser save. |

## Antigravity Local Continuation Milestones

- **4.93.0-RI4 (Executed Empirical Run)**: Downloaded PRJNA555779/GSE134986 FASTQs, indexed Ensembl 97 human transcriptome, executed Salmon 0.14.1, tximport 1.8.0, and R 3.5.1 / DESeq2 1.20.0 across 28 samples (5 pairwise contrasts + 3 factorial interaction contrasts).
- **4.94.0-RI5**: Added opt-in multi-contrast ORA, perturbation attenuation directional checks, and append-only TranscriptomicsInterpretiveAudit linking RNA-seq contrasts with coupled MQC-mtUPR ODE runs.
- **4.95.0-RI6**: Consolidated retrieved ChatGPT history, added opt-in allow_unmatched_differential_gene_ids for real GSE134986 DE tables, added coupled MQC-mtUPR-ISR paired perturbation-probe endpoint, built GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip, and executed real end-to-end API ingestion + 3 perturbation interpretive audits.

## Importing Chats 00–07 Without Bypassing Cloudflare

Export your ChatGPT history (`Settings -> Data controls -> Export data`) or save each thread manually from an authenticated browser session, then run:

```bash
python scripts/consolidate_chat_history.py --conversations-json /path/to/conversations.json
# or, for manually saved .html/.txt files:
python scripts/consolidate_chat_history.py --html-dir /path/to/saved_chats/
```
