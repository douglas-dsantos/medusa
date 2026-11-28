from dataclasses import dataclass


@dataclass(frozen=True)
class Mechanism:
    code: str
    name: str
    description: str


# Canonical 12 Hallmarks taxonomy used as a research classification, not a diagnosis.
MECHANISMS: tuple[Mechanism, ...] = (
    Mechanism("AGE-01", "Genomic instability", "Accumulation of genetic damage and genome-maintenance failures."),
    Mechanism("AGE-02", "Telomere attrition", "Progressive telomere shortening or dysfunction."),
    Mechanism("AGE-03", "Epigenetic alterations", "Age-associated changes in chromatin and epigenetic regulation."),
    Mechanism("AGE-04", "Loss of proteostasis", "Impaired protein folding, maintenance, and clearance."),
    Mechanism("AGE-05", "Disabled macroautophagy", "Impairment of macroautophagy and cellular recycling."),
    Mechanism("AGE-06", "Deregulated nutrient-sensing", "Altered nutrient-sensing and growth-regulatory pathways."),
    Mechanism("AGE-07", "Mitochondrial dysfunction", "Alterations in mitochondrial function, signaling, and quality control."),
    Mechanism("AGE-08", "Cellular senescence", "Stable cell-cycle arrest with context-dependent phenotypic effects."),
    Mechanism("AGE-09", "Stem cell exhaustion", "Reduced stem/progenitor cell capacity or function."),
    Mechanism("AGE-10", "Altered intercellular communication", "Changes in signaling between cells and tissues."),
    Mechanism("AGE-11", "Chronic inflammation", "Persistent, dysregulated inflammatory activity."),
    Mechanism("AGE-12", "Dysbiosis", "Age-associated microbiome alterations in relevant contexts."),
)
