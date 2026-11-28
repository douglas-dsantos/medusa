# Study-design-specific appraisal profiles — V4.15.0

## Purpose

V4.15.0 adds immutable study appraisal records attached to one evidence record and one explicit target result. Profiles constrain study-design compatibility and the expected domain set. They do not infer study design from study titles or free text.

## Profile families

| Profile | Framework relationship | Output kind | Boundary |
|---|---|---|---|
| Observational cohort / case-control / cross-sectional | STROBE | Reporting completeness | STROBE is reporting guidance, not a risk-of-bias tool |
| Randomized parallel-group trial | RoB 2 reference capture | External risk-of-bias result capture | Reviewer supplies exact external version and trial variant; MEDUSA does not implement RoB 2 algorithms |
| Non-randomized intervention follow-up cohort | ROBINS-I V2 reference capture | External risk-of-bias result capture | The 20 Nov 2025 release is a draft subject to change; reviewer confirms applicability and exact target result |
| Animal in-vivo reporting | ARRIVE 2.0 Essential 10 / Recommended Set | Reporting completeness | Reporting completion is not a risk-of-bias certification |
| Systematic review | PRISMA 2020 | Reporting completeness | PRISMA is a reporting guideline, not an appraisal score |
| In-vitro experiment | MEDUSA internal signals | Methodological appraisal | Internal descriptive profile, not externally validated |
| Computational study | MEDUSA internal signals | Reproducibility appraisal | Internal descriptive profile, not externally validated |

## External tools and intellectual-property boundary

The API returns official references and descriptive metadata. It does not store or reproduce external signalling questions, item wording, decision algorithms, spreadsheets, or scoring logic. External results are entered by reviewers with their exact version and, when relevant, tool variant. The stored value `external_judgement` preserves the wording the reviewer entered; `judgement` is a coarse MEDUSA-normalized category used only for comparison/sensitivity summaries.

ROBINS-I V2 dated 20 November 2025 is explicitly labelled a draft, not a final validated release. The profile is restricted to non-randomized intervention follow-up cohort studies as described by the external source. RoB 2 capture is result-specific and requires the reviewer to select an appropriate individually randomized, cluster-randomized, or crossover variant.

## Record contract

Each appraisal stores:

- evidence ID and registered study design / claim scope at assessment time;
- profile code and profile version;
- framework code, framework version/status and official reference URL;
- target result (effect/outcome/time point);
- reviewer-entered domain judgements and rationales;
- external framework judgement text, where relevant;
- contextual evidence digests;
- input digest, reviewer and timestamp.

The input digest binds the appraisal to evidence metadata and the contextual evidence records that existed when it was created. Historical assessments are immutable; a changed context requires a new appraisal.

## Endpoints

- `GET /biological-network/appraisal/profiles?study_design=observational`
- `POST /biological-network/evidence/{evidence_id}/appraisals`
- `GET /biological-network/evidence/{evidence_id}/appraisals`
- `GET /biological-network/study-appraisals/{assessment_id}`

Only curators/admins can create an appraisal. An evidence author cannot appraise their own evidence. Readers can retrieve immutable appraisals.
