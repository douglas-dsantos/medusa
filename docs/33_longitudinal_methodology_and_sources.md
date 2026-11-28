# Longitudinal methodology, interpretation, and sources

## Design principles

The V3.3.1 Longitudinal Engine is intentionally a small, transparent first method. It calculates participant-level descriptive linear trends from observations with real timestamps. It does not claim to solve longitudinal statistical modeling.

### Why repeated observations must remain clustered

Repeated observations from a single participant are generally correlated. Treating them as independent observations can produce incorrect variance estimates. Longitudinal analysis needs a method that accounts for participant-level clustering; mixed-effects models are one established option. The V3.3.1 engine avoids treating visits as independent by fitting one slope per participant and summarizing the distribution of slopes. This does not replace a mixed-effects model when the scientific question requires a population-average or conditional model.

### Why no imputation is implemented

Longitudinal data often have missed visits and dropout. Handling missing data requires assumptions about the missingness process and methods compatible with the substantive analysis. V3.3.1 does not have visit schedules, missingness reason codes, or a prespecified missingness model. It therefore does not impute absent values. It uses recorded valid observations only and explicitly states that missingness cannot be inferred from the measurement table.

### Why the first engine is not an aging clock

McDonald describes individual differences and notes that even long-running longitudinal studies did not produce a universal biomarker of aging. Organ systems within one person may show different trajectories. The engine therefore labels its output as a trend in a selected variable, never as biological aging, health, or rejuvenation.

## Supplied textbook basis

1. McDonald RB. *Biology of Aging*. 2nd ed. CRC Press; 2019. Chapter 2, “Measuring Biological Aging,” especially pp. 44–48, describes longitudinal studies, cohort effects, and the highly individual nature of age-related functional change.
2. Hall JE, Hall ME. *Guyton and Hall Textbook of Medical Physiology*. 15th ed. Elsevier; 2026. Chapter 1 introduces homeostasis and integrated control systems; the text explains how compensations can obscure primary changes.
3. Alberts B, Heald R, Johnson A, et al. *Molecular Biology of the Cell*. 7th ed. W. W. Norton; 2022. Chapter 8, “Analyzing Cells, Molecules, and Systems,” covers dynamic regulatory motifs and stochastic cell-to-cell variability.
4. Nelson DL, Cox MM, Hoskins AA. *Lehninger Principles of Biochemistry*. 8th ed. Macmillan Learning; 2021. Provides biochemical context for variable-specific interpretation; this release does not estimate metabolic flux or mitochondrial function.
5. Atala A, Lanza R, Mikos AG, Nerem R, eds. *Principles of Regenerative Medicine*. 3rd ed. Elsevier; 2019. The text distinguishes biological/structural repair from functional restoration; the longitudinal engine measures neither regeneration nor therapeutic efficacy.
6. Klipp E, Liebermeister W, Wierling C, Kowald A, Lehrach H, Herwig R. *Systems Biology: A Textbook*. Wiley-VCH; 2009. Provides the systems-modeling context. The uploaded PDF was image-heavy and its full searchable text was not available, so this implementation does not claim a chapter-by-chapter extraction of this title.

## External methodological references

- Wijesuriya R, Moreno-Betancur M, Carlin JB, White IR, Quartagno M, Lee KJ. Multiple Imputation for Longitudinal Data: A Tutorial. *Statistics in Medicine*. 2025;44(3–4):e10274. DOI: 10.1002/sim.10274. Discusses repeated-measure correlation, participant clustering, and imputation-model compatibility.
- “Longitudinal omics data analysis: approaches and applications.” *Computational and Structural Biotechnology Journal*. 2026;31:301–315. DOI: 10.1016/j.csbj.2026.01.001. Reviews imbalance, high-dimensionality, non-Gaussian measurements, LMM/GLMM and related longitudinal omics approaches.
- Preston SP, Wilkinson RD, Clayton RH, Chappell MJ, Mirams GR. Think before you fit: Parameter identifiability, sensitivity and uncertainty in systems biology models. *Current Opinion in Systems Biology*. 2025;42:100563. DOI: 10.1016/j.coisb.2025.100563. Explains why identifiability and parameter uncertainty must be assessed before interpreting mechanistic dynamic models.
- Collins GS, et al. TRIPOD+AI Statement. *BMJ*. 2024. Guidance for transparent reporting of prediction model studies; relevant to later predictive-model development, not a validation claim for this descriptive engine.

## Release-specific rationale

The engine's simple OLS fit is chosen for transparency and testability, not because OLS is necessarily the best method for biological longitudinal data. A next release should select models based on the intended estimand and data structure, then add checks for nonlinearity, repeated-measure correlation, missingness, time-varying confounding, and between-participant heterogeneity.
