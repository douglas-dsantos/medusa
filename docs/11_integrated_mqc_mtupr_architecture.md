# MEDUSA V4.93.0-RI2 — integrated MQC and mtUPR/ISR models

## Release identity and source fidelity

- Application core: `4.63.0` (historical core is preserved).
- Biological branch: reconstructed `4.84.0-R` through `4.93.0-R`.
- Integration release: `4.93.0-RI2`.
- Integrated model engine: `1.0.0`.
- The original V5.14–V5.73 source archives were not available in the active project files. RI2 is therefore a **specification-led reimplementation** of the documented MQC/mtUPR concepts, not a literal source-code port of those historical packages.

## Scientific rationale

Mitochondrial quality control (MQC) is represented as a network of interdependent processes rather than one biomarker or one pathway. Recent reviews describe its major components as mitochondrial proteostasis, dynamics (fusion/fission), biogenesis and mitophagy. The mammalian mitochondrial unfolded-protein response (mtUPR) is likewise treated as a multilayered stress-response circuit connected to protein import, ISR signaling, translational control and proteostasis.

References used to guide the architecture:

- Picca A, Ferrucci L. *Mitochondrial quality control in human ageing and longevity*. Nature Metabolism. 2026. DOI: `10.1038/s42255-026-01563-3`.
- Creus A et al. *Mitochondrial quality control in health and disease: mechanisms and therapeutic targets*. Signal Transduction and Targeted Therapy. 2026. DOI: `10.1038/s41392-026-02813-2`.
- Czechowicz A et al. *A multilayered stress-response circuit: The mammalian mitochondrial UPR*. FEBS Journal. 2026. DOI: `10.1111/febs.70607`.

These sources motivate the network structure. They do **not** calibrate the coefficients or validate MEDUSA's equations.

## Model state contract

All states except mitochondrial pools are dimensionless proxies bounded to `[0, 1]`. Healthy and damaged mitochondrial pools use arbitrary units (`a.u.`).

| State | Meaning in this model | Important non-equivalence |
|---|---|---|
| `healthy_pool` | Aggregate healthy mitochondrial pool | Not mitochondrial mass measured by microscopy |
| `damaged_pool` | Aggregate damaged pool | Not a directly measured fraction of defective mitochondria |
| `fragmentation_proxy` | Aggregate network fragmentation proxy | Not a direct DRP1/MFN/OPA1 measurement |
| `energy_capacity` | Functional energy-capacity proxy | Not ATP concentration, OCR or membrane potential |
| `precursor_pressure` | Mitochondrial precursor/import pressure proxy | Not a TOM/TIM flux measurement |
| `import_competence` | Aggregate import-competence proxy | Not a direct protein-import assay |
| `proteotoxic_burden` | Aggregate misfolded/precursor burden proxy | Not a proteomic aggregate measurement |
| `isr_activity` | Aggregate ISR activation proxy | Not phospho-eIF2α or ATF4 protein abundance |
| `mtupr_program` | Aggregate mtUPR transcriptional program proxy | Not ATF5/CHOP/chaperone expression measured in cells |
| `proteostasis_capacity` | Aggregate folding/degradation capacity proxy | Not a direct chaperone/protease activity assay |
| `translation_brake` | Aggregate translational attenuation proxy | Not measured global translation rate |
| `mitophagy_engagement` | Aggregate mitophagy-engagement proxy | Not mitophagic flux or lysosomal delivery measurement |

## Process structure

The model includes:

1. **MQC mass balance:** biogenesis adds to the healthy pool; damage and repair transfer mass between pools; mitophagy removes damaged pool.
2. **Network remodeling:** fission/fusion alter the fragmentation proxy but do not create or remove mitochondrial mass.
3. **Energy coupling:** the energy-capacity proxy relaxes toward the healthy-pool fraction and is penalized by damaged-pool fraction.
4. **Import-gated stress:** precursor pressure and impaired import contribute to an aggregate mitochondrial stress signal.
5. **ISR/mtUPR response:** stress and proteotoxic burden drive aggregate ISR and mtUPR proxies.
6. **Proteostasis response:** the mtUPR proxy increases aggregate proteostasis capacity; proteotoxic burden consumes that capacity.
7. **Translational attenuation:** ISR proxy increases the translation-brake proxy, which reduces effective precursor and protein-synthesis load.
8. **Mitophagy engagement:** damaged-pool fraction plus ISR/mtUPR proxies contribute to mitophagy engagement.

The model is intentionally low-dimensional. OMA1 cleavage of DELE1, cytosolic DELE1/HRI interaction, eIF2α phosphorylation, ATF4/ATF5 protein translation, specific chaperones/proteases, PINK1/Parkin, FUNDC1, mitochondrial-derived vesicles, mtDNA stress, cristae dynamics, ATP/ADP, ROS and membrane potential are **not individually represented** in RI2.

## Numerical method

- Fixed-step classical fourth-order Runge–Kutta (RK4).
- Time unit is `arbitrary_time_unit`.
- Requested `dt` is at most `0.05`; integration is limited to 100,000 steps.
- Output trajectory is decimated to a maximum of 5,000 points (default 501) while retaining the final time point.
- Non-finite values and material negative mitochondrial pools are rejected.
- Bounded proxies leaving `[0,1]` beyond numerical tolerance are rejected; only tiny numerical round-off is clipped.
- No adaptive step-size, stiffness detection, event handling, parameter estimation or automatic calibration is implemented.

## Parameter contract

All rate and coupling coefficients are dimensionless numerical parameters on an abstract time scale, bounded by the API to `[0,5]`. Their defaults are demonstration values only. They must not be interpreted as biological rate constants, fitted human parameters or intervention effect sizes.

## Data Core integration

Each integrated run can optionally link:

- `ModelVersion` records for MQC, mtUPR/ISR and the coupled model;
- registered `VariableDefinition` records for selected output proxies;
- approved synthetic `Measurement` records as provenance references, or as explicitly bound inputs;
- `EvidenceClaim` records from the Evidence Registry.

A measurement is **not** consumed by the equations merely because it is listed. To use one as an input, the request must include an explicit `measurement_bindings` mapping from that measurement ID (also listed in `input_measurement_ids`) to one supported normalized input: `environmental_stress`, `precursor_load`, or `protein_synthesis_load`. The mapped measurement must be valid, observed/derived, belong to an approved synthetic dataset, use `a.u.`/`arbitrary_unit`, and have a value in `[0,1]`. Unmapped measurements are recorded as context references only. The effective input values are returned and included in the immutable run payload.

The links are stored in the append-only `biological_run_links` table and are covered by a linkage-manifest SHA-256 that is incorporated into the run digest.

**Important:** linking a simulated output to a `VariableDefinition` does not create a `Measurement` row. A researcher must not represent a simulated proxy as an observed biological measurement. Input measurements are accepted only when they are valid observed/derived records in an approved synthetic dataset in this release. Only explicit, unit/range-checked bindings affect model inputs; reference-only links do not.

Evidence links are provenance/context associations only. RI2 does not automatically promote a claim, decide that evidence supports a model output, or infer causality. Context mismatches are reported for review.

## API

- `GET /biology/integrated-models`
- `POST /biology/models/coupled-mqc-mtupr/simulate`
- `GET /biology/runs/{run_id}/lineage`

All execution remains authenticated and researcher/curator/admin restricted. Data scope is `synthetic_only`.

## Reproducibility and limitations

The source digest for each registered model version is computed from the packaged implementation source files. Each biological run stores input, output, provenance, model links, optional data/evidence links, and a canonical SHA-256 digest. This detects content drift but does not establish scientific truth or actor non-repudiation.

No PostgreSQL live migration, load test, biological dataset calibration, external validation, or clinical validation was performed for RI2. The historical full test suite did not complete within the available 300-second execution window. RI2 was verified with its focused tests and selected compatibility suites only.
