# MEDUSA Biological Domain Atlas

The former label “16 organs” was imprecise because the list mixed anatomical organs, organ systems, tissues, and functional groupings. V3.2 uses **biological domains**. A future ontology can map domains to FMA/Uberon anatomical entities and tissue/cell ontologies.

| ID | Domain | Main assessment dimensions |
|---|---|---|
| DOM-001 | Central nervous system | cognition, neural function, structure, vascular/metabolic support |
| DOM-002 | Cardiovascular — heart | pumping, rhythm, structure, reserve |
| DOM-003 | Vascular system | perfusion, vascular structure, endothelial function |
| DOM-004 | Respiratory system | ventilation, gas exchange, mechanics |
| DOM-005 | Hepatobiliary/liver | metabolism, synthesis, clearance, structure |
| DOM-006 | Renal/urinary | filtration, tubular function, fluid/electrolyte control |
| DOM-007 | Pancreatic/endocrine-metabolic | endocrine and exocrine function |
| DOM-008 | Gastrointestinal and gut barrier | digestion, absorption, motility, barrier, microbiome context |
| DOM-009 | Skeletal muscle | strength, mass, metabolic and regenerative function |
| DOM-010 | Bone and cartilage | density, architecture, remodeling, joint function |
| DOM-011 | Skin and integument | barrier, matrix, wound repair |
| DOM-012 | Immune/lymphatic | innate/adaptive function, immune surveillance, inflammation |
| DOM-013 | Endocrine network | hormonal axes and feedback regulation |
| DOM-014 | Reproductive system | gonadal/endocrine and reproductive function |
| DOM-015 | Sensory systems | vision, hearing, olfaction and related structures |
| DOM-016 | Hematopoietic system | blood composition, marrow function, clonal/immune context |

## Standard domain profile

Each domain has a vector, not a forced scalar score:

`DomainState(t) = {F, S, M, C, ECM, H, R, Q}`

- `F`: function
- `S`: structure
- `M`: molecular state
- `C`: cellular composition/state
- `ECM`: extracellular matrix and microenvironment
- `H`: homeostatic/feedback regulation
- `R`: resilience/recovery trajectory
- `Q`: quality and uncertainty of evidence

Fields can be `observed`, `derived`, `estimated`, `simulated`, or `not_measured`. Missing data must never be silently converted to normal values.

`R` cannot be reliably inferred from a single isolated measurement. It requires longitudinal data or a defined, ethically approved observational/experimental context.
