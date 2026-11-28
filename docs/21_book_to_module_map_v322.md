# Supplied Books → MEDUSA V3.2.2 Design Map

This map describes which concepts from the six supplied books inform engineering choices. It is a selective mapping, not a claim that every page has been exhaustively reviewed.

| Book | Relevant themes | MEDUSA use |
|---|---|---|
| McDonald, *Biology of Aging*, 2nd ed. | Individual variability; measuring biological aging; cross-sectional vs longitudinal designs; systems biology and quantitative biology; cellular aging; functional loss | Longitudinal subject trajectories; avoid a universal age score; keep phenotype and environmental context; require validation of biomarkers |
| Hall & Hall, *Guyton and Hall*, 15th ed. | Homeostasis; feedback control; physiological variability; integrated action of cells/organs; compensatory changes | Biological-domain atlas; network engine; distinguish primary impairment from compensation; record context and time |
| Nelson, Cox & Hoskins, *Lehninger*, 8th ed. | Bioenergetics; oxidative phosphorylation; mitochondrial roles in metabolism, thermogenesis, steroid synthesis and apoptosis | Avoid reducing mitochondrial function to one ATP metric; define molecular variables with methods and units |
| Alberts et al., *Molecular Biology of the Cell*, 7th ed. | Cell-cycle regulation; DNA damage; apoptosis; cancer; stochastic variability; gene circuits and mathematical analysis | Cell-state heterogeneity; safety annotations; input/output tracing; statistical and mechanistic models separated |
| Atala et al., *Principles of Regenerative Medicine*, 3rd ed. | Stem-cell heterogeneity; pluripotency; genomic stability; ECM and biomaterials; tissue engineering; biocompatibility; preclinical/clinical translation | Research study registry; regeneration endpoints; microenvironment fields; translational and safety evidence separated |
| Klipp et al., *Systems Biology: A Textbook* | Model scope and assumptions; biochemical reaction models; ODE systems; parameter estimation/identifiability; model fitting; high-throughput data; stochastic systems; networks and dynamics | ModelVersion/ModelRun separation; parameter digest; environment manifest; random seed; reproducibility requirements; later quantitative network engines |

## Interpretation limits

- A textbook provides a conceptual foundation, not the latest complete clinical evidence.
- The Systems Biology PDF supplied is a scanned copy with limited text extraction. Its table of contents and opening pages were inspected visually; detailed chapter review may require a searchable copy or page-image inspection.
- Clinical claims must be checked against current primary literature and guidelines before any translation.
