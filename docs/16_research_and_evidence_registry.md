# Research and Evidence Registry

## Purpose

The registry turns the literature base into traceable records. It is not a literature-review engine and does not automatically decide whether an article is correct.

## ResearchStudy

A study record captures:

- objective and study type (`in_silico`, `observational`, `interventional`, `preclinical`, `review`, `validation`);
- status (`planned`, `active`, `completed`, `suspended`, `archived`);
- species and population description;
- protocol version and optional protocol digest;
- registration reference;
- declared ethics status and reference;
- inclusion/exclusion criteria;
- dataset linkage.

Ethics metadata is declarative. The API validates some missing-field combinations but cannot verify an ethics committee decision, consent, legal basis, or institutional permission. Human study activation must remain outside this prototype unless the institutional workflow is separately approved and verified.

## EvidenceSource

Source types: article, book, guideline, dataset, report, preprint, other. A source must contain at least one locator: DOI, PMID, ISBN, or URL. DOI/PMID/ISBN duplicates are rejected.

The initial migration seeds the six supplied books and the 2023 Hallmarks paper. Source seeding stores bibliographic metadata only; it does not imply that a chapter has been exhaustively reviewed or that every statement has been captured.

## EvidenceClaim

A claim records an atomic scientific statement and its source, optional study, optional mechanism/domain, species, tissue/context, study design, population, outcome, and limitations.

- `draft`: captured but not internally curated.
- `curated`: requires curator/admin role, a non-E0 level, and reviewer notes.
- `retired`: retained in the registry but no longer treated as current.

Claims are immutable. A revised claim creates a new ID with `supersedes_claim_id` pointing to the prior claim. This preserves the original assertion and review history.

## Internal E0–E6 convention

| Level | Internal meaning |
|---|---|
| E0 | Hypothesis/theory without supporting empirical evidence recorded |
| E1 | Observational association |
| E2 | Cellular/in-vitro experimental evidence |
| E3 | Animal/preclinical experimental evidence |
| E4 | Human observational evidence |
| E5 | Human interventional evidence in the studied context |
| E6 | Replicated/independently validated evidence in a defined context |

This is a MEDUSA indexing convention. It is not GRADE, an official regulatory classification, or a universal evidence hierarchy. Evidence must be attached to a specific claim, not assigned globally to a broad mechanism. A randomized clinical trial can still have low certainty for a particular claim, and study design alone does not guarantee validity.

## Scientific content rules

1. Record positive, negative, and contradictory findings.
2. Do not convert association into causation.
3. Store species, tissue, population, method, outcome, and limitations.
4. Distinguish book-derived background from primary-study evidence.
5. Do not call `curated` equivalent to peer review or clinical validation.
6. Record source publication date separately from the date the MEDUSA team reviewed it.
