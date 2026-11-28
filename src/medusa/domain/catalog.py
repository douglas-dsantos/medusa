from dataclasses import dataclass


@dataclass(frozen=True)
class BiologicalDomain:
    id: str
    name: str
    category: str
    description: str


DOMAINS: tuple[BiologicalDomain, ...] = (
    BiologicalDomain("DOM-001", "Central nervous system", "system", "Neural and cognitive function, structure, and support."),
    BiologicalDomain("DOM-002", "Cardiovascular — heart", "organ_domain", "Cardiac pumping, rhythm, structure, and reserve."),
    BiologicalDomain("DOM-003", "Vascular system", "system", "Perfusion, vascular structure, and endothelial function."),
    BiologicalDomain("DOM-004", "Respiratory system", "system", "Ventilation, gas exchange, and respiratory mechanics."),
    BiologicalDomain("DOM-005", "Hepatobiliary/liver", "organ_domain", "Metabolic, synthetic, and clearance functions."),
    BiologicalDomain("DOM-006", "Renal/urinary", "system", "Filtration, tubular function, and fluid-electrolyte regulation."),
    BiologicalDomain("DOM-007", "Pancreatic/endocrine-metabolic", "organ_domain", "Endocrine and exocrine pancreatic functions."),
    BiologicalDomain("DOM-008", "Gastrointestinal and gut barrier", "system", "Digestion, absorption, motility, barrier, and microbiome context."),
    BiologicalDomain("DOM-009", "Skeletal muscle", "tissue_domain", "Strength, mass, metabolic function, and repair."),
    BiologicalDomain("DOM-010", "Bone and cartilage", "tissue_domain", "Density, architecture, remodeling, and joint function."),
    BiologicalDomain("DOM-011", "Skin and integument", "system", "Barrier integrity, matrix, and wound repair."),
    BiologicalDomain("DOM-012", "Immune/lymphatic", "system", "Immune function, surveillance, and inflammation."),
    BiologicalDomain("DOM-013", "Endocrine network", "system", "Hormonal axes and feedback regulation."),
    BiologicalDomain("DOM-014", "Reproductive system", "system", "Gonadal, endocrine, and reproductive function."),
    BiologicalDomain("DOM-015", "Sensory systems", "system", "Vision, hearing, olfaction, and related structures."),
    BiologicalDomain("DOM-016", "Hematopoietic system", "system", "Blood composition, marrow function, and clonal/immune context."),
)

DOMAIN_BY_ID = {domain.id: domain for domain in DOMAINS}


def get_domain(domain_id: str) -> BiologicalDomain | None:
    return DOMAIN_BY_ID.get(domain_id)
