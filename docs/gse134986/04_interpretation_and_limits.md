# MEDUSA RI4 — evidence interpretation, limits and decision boundaries

## 1. What RI4 can establish

When executed on verified inputs, RI4 can establish:

- whether all expected GEO sample records were recovered;
- whether the GEO sample-to-ENA run crosswalk is complete and unambiguous;
- whether downloaded FASTQ files match ENA byte-size and MD5 metadata and pass gzip integrity checks;
- whether the historical reference files and software versions match the declared workflow;
- whether the five paper-linked contrasts were computed by the recorded software environment;
- how closely computed log2 fold changes and significant-gene sets compare with the corresponding published supplementary tables;
- whether candidate expression signatures are present in the submitted normalized expression matrix under the declared transformation and reference condition.

These are computational/reproducibility checks. They do not by themselves establish a universal biological mechanism, organ function, or causal effect outside the studied cell model and conditions.

## 2. What RI4 does not establish

- It does not show that RNA abundance equals protein abundance or activity.
- It does not directly measure DELE1 cleavage, cytosolic localization, HRI kinase activity, eIF2α phosphorylation or ATF4 translation.
- It does not measure mitochondrial respiration, ATP/ADP, membrane potential, ROS or mitophagic flux.
- It does not validate the low-dimensional MQC/mtUPR model or its parameters.
- It does not demonstrate that a transcriptomic score is an aging measure, rejuvenation marker, therapeutic response or clinical biomarker.
- It does not validate the same pathway in every cell type, tissue, animal or human population.

## 3. Biological context and specificity

The primary study was conducted in defined cellular contexts, including HEK293T cells, and reports oligomycin-associated stress and pathway perturbations. The OMA1-DELE1-HRI relay is a context-specific mechanism demonstrated by the paper's experiments. RI4 retains the paper's sample metadata and perturbation context; it does not generalize the pathway to every organ or every stressor.

The paper also reports that the studied oligomycin exposure did not measurably increase ROS in a cited experiment. Therefore, RI4 must not automatically infer ROS-mediated activation from the oligomycin condition or use ROS as a proxy for all mitochondrial stress.

## 4. Control labeling

The GEO sample title prefix `WT` is a submitter label. At least one record identifies a non-targeting control. RI4 therefore labels this analysis stratum `control` and preserves the reported perturbation characteristic. The final report must not call these samples unmanipulated wild-type cells unless individual metadata supports that statement.

## 5. Reproduction versus reanalysis

A reproduction attempts to match the published processing and contrasts as closely as the available methods permit. A reanalysis changes or extends assumptions, software versions, design, filtering or estimand. The 24-sample factorial interaction model is a MEDUSA secondary reanalysis and must not be represented as a reproduction of the five pairwise supplementary tables.

Even if the reproduction metrics are highly concordant, this does not prove biological validity. Differences can arise from software versions, annotation, file availability, sample mapping, quantification, transcript-to-gene mapping, filtering, independent filtering and model design. RI4 records discrepancies rather than altering thresholds to force agreement.

## 6. Calibration gate

Transcriptomic data alone do not authorize calibration of mitochondrial pools, energetic capacity, proteostasis, mitophagy, or ISR/mtUPR kinetic parameters. Before any calibration, define the observation equations and units, identify functional readouts that directly measure the modeled quantities, establish practical/structural identifiability, quantify observation and parameter uncertainty, predeclare the objective and reserve independent validation data.

## 7. Data and governance

GSE134986 is publicly deposited, and the paper's data availability statement reports no restrictions on the RNA-seq data. MEDUSA's own Data Core still requires explicit dataset registration, approval and authorization/license provenance before non-synthetic data can enter its API. This application-level governance is not replaced by the existence of a public GEO record.

No human participant or patient-identifying data are needed for this research workflow. Clinical use, diagnosis, prognosis, treatment decisions and patient monitoring are outside scope.
