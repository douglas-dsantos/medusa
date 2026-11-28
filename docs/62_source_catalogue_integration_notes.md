# Source catalogue integration notes

This release provides a generic, manually controlled ingestion seam. The catalogue list is not a statement that MEDUSA has connected to, downloaded from, or licensed any source.

- **Reactome:** the Content Service exposes REST endpoints and an OpenAPI description. Store the Reactome release identifier and exact source reference with imported data. See the [Reactome Content Service](https://release.reactome.org/ContentService/).
- **STRING:** identifier mapping is an explicit step before downstream protein-network queries. Its functional association network should not be silently treated as an experimentally demonstrated physical interaction or a causal relation. Prefer version-specific endpoints and retain the data release. See the [STRING API documentation](https://en.string-db.org/help/api/).
- **KEGG:** the REST service states that access is available for academic use by academic users, and sets a request-rate limit. Non-academic use has separate guidance. Do not enable a live connector until institutional eligibility and use terms are confirmed. See the [KEGG REST API](https://www.genome.jp/kegg/rest/).
- **Gene Ontology:** annotations and ontology files are versioned independently; the GO project advises retaining the GAF header date, ontology version, and download URL for reproducibility. See [GO annotation downloads](https://www.geneontology.org/page/downloads) and the [file-format FAQ](https://www.geneontology.org/faq/what-obo-file-format).
- **BioGRID:** this release accepts staged generic records tagged with `biogrid`, but does not claim a live API integration. Before implementation, confirm the current API authentication, licensing, attribution, release and download requirements from BioGRID's official documentation.

The import provenance digest is a cryptographic checksum of the staged JSON record. It does not establish source authenticity, scientific correctness, licensing compliance, or identity equivalence.
