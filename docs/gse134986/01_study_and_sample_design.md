# MEDUSA RI4 — GSE134986 study and sample design

**Workflow release:** `4.93.0-RI4`  
**Study:** GSE134986 / BioProject PRJNA557038 / SRA study SRP216602  
**Primary publication:** Guo et al., *Nature* 579, 427–432 (2020), DOI: `10.1038/s41586-020-2078-2`  
**Scope:** research-only transcriptomics reproduction. No clinical interpretation or patient data.

## 1. Study question and biological context

The study investigates a mitochondrial-stress relay involving OMA1, DELE1 and HRI, and the integrated stress response (ISR). The published mechanistic chain describes stress-associated OMA1-dependent DELE1 cleavage, cytosolic DELE1 interaction with HRI, eIF2α phosphorylation and ATF4 translation. The paper also reports an alternative stress response after blockade of this pathway.

RNA expression is only one layer of the study. It does not directly quantify OMA1 protease activity, DELE1 cleavage/translocation, HRI kinase activity, eIF2α phosphorylation, ATF4 translation, respiration, mitochondrial membrane potential or mitophagic flux.

## 2. Expected GEO sample inventory

The versioned accession/title contract in `study.py` contains 28 GSM records:

- 24 samples in the principal factorial design: four perturbation strata (`control`, `DELE1_KD`, `HRI_KD`, `OMA1_KD`) × two conditions (`untreated`, `oligomycin`) × three biological replicates.
- Four additional control samples for DOX (`DOX_0` and `DOX_50`, two biological replicates per group). These are not part of the 24-sample oligomycin factorial design.

The title-to-accession map is validated against the GEO SOFT records at runtime. The sample manifest additionally stores BioSample and SRA experiment accessions when reported, treatment characteristics, cell type, organism, and the submitter-reported gene perturbation.

## 3. Control nomenclature caveat

The sample title prefix `WT` is retained as the GEO submitter's label but is not treated as proof of an unmanipulated wild-type line. For example, the GEO record for GSM3983150 describes a non-targeting control. The workflow therefore maps the `WT` title stratum to the analysis label `control`, preserves the reported knockdown/guide characteristic, and emits `control_interpretation` (`non_targeting_control`, `reported_gene_perturbation`, or `title_label_only_unverified`). Analysts must inspect per-sample metadata before making biological claims about the control condition.

## 4. Drug exposure metadata

The principal stress contrast is oligomycin versus untreated in HEK293T cells. The publication reports 1.25 ng/mL oligomycin for 16 h in the relevant experiments. The workflow preserves the actual GEO characteristics and does not substitute publication text for missing sample-level metadata. If the sample SOFT does not include dose or duration, the manifest leaves those fields empty and the study-level protocol retains the publication-level value separately.

The four DOX samples are represented as separate `dox_0` and `dox_50` conditions; they are not pooled into the oligomycin factorial model.

## 5. GSM ↔ SRA/ENA crosswalk

The pipeline resolves GEO sample records to sequencing runs using exact identifiers, in priority order:

1. BioSample accession (`SAMN...`) exact match.
2. Secondary BioSample accession exact match.
3. SRA experiment accession (`SRX...`) exact match.
4. ENA `sample_alias` exact GSM match.

A GEO sample may map to more than one run; no one-GSM/one-SRR assumption is made. No accession-number arithmetic, sample-title fuzzy matching or proximity matching is allowed. Every run accession must be unique, and every expected GSM must map to at least one run before the crosswalk gate passes.

## 6. Biological replication

The principal design has three biological replicates per perturbation-condition cell. DOX comparisons have two biological replicates per condition. Technical replicates, sequencing lanes and runs must not be counted as independent biological replicates. If ENA returns multiple runs for one GSM, the pipeline aggregates their FASTQ files for that biological sample before quantification.

## 7. Intended estimands

The five paper-linked comparisons are run separately and correspond to the study's published supplementary tables:

- Supplementary Table 1: DOX 50 vs DOX 0 in the control stratum (n=2 per condition).
- Supplementary Table 2: oligomycin vs untreated in the control stratum (n=3 per condition).
- Supplementary Table 5: oligomycin vs untreated in OMA1-KD (n=3 per condition).
- Supplementary Table 6: oligomycin vs untreated in DELE1-KD (n=3 per condition).
- Supplementary Table 7: oligomycin vs untreated in HRI-KD (n=3 per condition).

An additional 24-sample `perturbation × condition` factorial model is generated as a secondary MEDUSA reanalysis. It estimates interaction terms and is explicitly not described as the same estimand as the five separate paper-linked two-group comparisons.
