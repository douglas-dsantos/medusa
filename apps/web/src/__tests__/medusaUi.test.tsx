import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MedusaApiClient } from "../api/client";
import { EpistemicBadge } from "../components/EpistemicBadge";
import { TrajectoryChart } from "../components/TrajectoryChart";
import { EvidenceSynthesisPanel } from "../components/panels/EvidenceSynthesisPanel";
import { App } from "../App";

function createMockFetch() {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method || "GET").toUpperCase();

    if (url.endsWith("/api/") && method === "GET") {
      return new Response(
        JSON.stringify({
          project: "MEDUSA",
          version: "4.63.0",
          integration_release: "4.104.0-RI15",
          alembic_head: "0044_multiomics_bioinformatics_registry",
          component: "synthesis-eligibility-adjudication",
          status: "research-prototype",
          clinical_use: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/auth/token") && method === "POST") {
      return new Response(
        JSON.stringify({
          access_token: "test-jwt-token",
          token_type: "bearer",
          expires_in: 3600,
          role: "researcher",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/fair/status")) {
      return new Response(
        JSON.stringify({
          component: "fair-provenance-ro-crate",
          ro_crate_profile: "https://w3id.org/ro/crate/1.1",
          prov_vocabulary: "http://www.w3.org/ns/prov#",
          supported_prov_formats: ["jsonld", "turtle"],
          core_version: "4.63.0",
          integration_release: "4.104.0-RI15",
          clinical_use_authorized: false,
          requested_by: "researcher",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/domains")) {
      return new Response(
        JSON.stringify([
          { id: "DOM-001", name: "Nervous System & Cognition", category: "organ", description: "CNS" },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/mechanisms")) {
      return new Response(
        JSON.stringify([
          {
            mechanism_code: "HALLMARK-AUTOPHAGY",
            name: "Disabled Macroautophagy",
            description: "Autophagy pathway",
            taxonomy_reference: "López-Otín 2023",
            taxonomy_version: "2023.1",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/datasets")) {
      return new Response(JSON.stringify({ total_returned: 0, items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/biology/organs/atlas")) {
      return new Response(
        JSON.stringify({
          atlas_version: "5.0.0-M5",
          total_organs: 1,
          domain_state_axes: ["F", "S", "M", "C", "ECM", "H", "R", "Q"],
          domain_state_definitions: {
            F: "Functional capacity",
            S: "Structural integrity",
            M: "Metabolic state",
            C: "Cellular composition",
            ECM: "ECM stiffness",
            H: "Homeostasis",
            R: "Resilience",
            Q: "Quality",
          },
          catalog_domain_coverage: {
            total_registered_domains: 16,
            covered_domain_ids: ["DOM-001"],
            uncovered_domain_ids: [],
            all_16_domains_mapped: true,
          },
          visual_integrity: { total_visuals: 1, all_verified: true, visuals: [] },
          organs: [
            {
              organ_id: "ORG-BRAIN",
              organ_code: "brain",
              module_code: "organ_brain",
              name: "Brain & Central Nervous System",
              primary_domains: [{ domain_id: "DOM-001", name: "CNS", category: "organ" }],
              companion_domains: [],
              hallmark_codes: ["AGE-07"],
              system_dimensions: ["SYS-01"],
              physiological_focus: "Cerebral perfusion autoregulation",
              compensatory_masking_risk: "Autoregulation masks early decline",
              safety_risk_focus: ["barrier_breakdown"],
              functional_units: ["neurovascular unit"],
              annotated_structures: ["Frontal Lobe", "Hippocampus"],
              domain_state_descriptors: { F: "Functional" },
              visual_asset: {
                repo_relative_path: "assets/organs/brain.jpeg",
                desktop_source_filename: "cerebro.jpeg",
                media_type: "image/jpeg",
                width_px: 1200,
                height_px: 1040,
                byte_size: 113418,
                expected_sha256: "abc",
                api_url: "/biology/organs/atlas/ORG-BRAIN/visual",
              },
            },
          ],
          epistemic_limits: {
            prohibits_organ_age_estimate: true,
            prohibits_composite_organ_health_score: true,
            clinical_use_authorized: false,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/organs/atlas/ORG-BRAIN/visual")) {
      return new Response(new Uint8Array([0xff, 0xd8, 0xff]), {
        status: 200,
        headers: { "Content-Type": "image/jpeg" },
      });
    }

    if (url.endsWith("/api/biology/organs/domain-state/evaluate") && method === "POST") {
      return new Response(
        JSON.stringify({
          organ_id: "ORG-BRAIN",
          organ_code: "brain",
          primary_domain_ids: ["DOM-001"],
          state_axes: ["F", "S", "M", "C", "ECM", "H", "R", "Q"],
          slots: {
            F: {
              axis: "F",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            S: {
              axis: "S",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            M: {
              axis: "M",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: 0.62,
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            C: {
              axis: "C",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            ECM: {
              axis: "ECM",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: 0.41,
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            H: {
              axis: "H",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            R: {
              axis: "R",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
            Q: {
              axis: "Q",
              observed_status: "not_measured",
              observed_value: "not_measured",
              simulated_proxy: "not_simulated",
              provenance_separation: "strict_observed_vs_simulated",
              silent_zero_conversion_prohibited: true,
            },
          },
          missing_observed_axes: ["F", "S", "M", "C", "ECM", "H", "R", "Q"],
          longitudinal_perturbation_present: false,
          status: "domain_state_recorded_research_only",
          blockers: [],
          warnings: ["functional_capacity_F_not_measured_molecular_cannot_substitute"],
          prohibited_outputs: {
            organ_age_estimate: null,
            biological_age: null,
            composite_organ_health_score: null,
          },
          clinical_use_authorized: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/cellular/modules")) {
      return new Response(
        JSON.stringify({
          modules: [
            {
              module_code: "autophagy_flux",
              module_version: "1.0.0",
              model_version_id: "MEDUSA-CELL-AUTOPHAGY-1.0.0",
              model_name: "Autophagy Flux",
              mechanism_codes: ["AGE-05"],
              default_domain_ids: ["DOM-002"],
              endpoint: "POST /biology/cellular/autophagy/run",
              title: "Autophagy & Proteostasis",
              description: "4-layer cellular autophagy flux model",
              literature_basis: "Klionsky 2021",
              layers: ["layer_1_structural_context", "layer_2_mechanistic_dynamics"],
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/cellular/modules/autophagy_flux")) {
      return new Response(
        JSON.stringify({
          module_code: "autophagy_flux",
          endpoint: "/biology/cellular/autophagy/run",
          module_version: "1.0.0",
          model_version_id: "MEDUSA-CELL-AUTOPHAGY-1.0.0",
          model_name: "Autophagy Flux",
          title: "Autophagy & Proteostasis",
          description: "4-layer cellular autophagy flux model",
          literature_basis: "Klionsky 2021",
          mechanism_codes: ["AGE-05"],
          default_domain_ids: ["DOM-002"],
          layers: ["layer_1_structural_context"],
          state_names: ["autophagosomes", "protein_aggregates"],
          state_units: { autophagosomes: "norm", protein_aggregates: "norm" },
          default_initial: { autophagosomes: 0.3, protein_aggregates: 0.25 },
          default_parameters: { k_clear: 0.4 },
          parameter_bounds: { k_clear: [0.05, 1.5] },
          default_inputs: { nutrient_stress: 0.2 },
          input_bounds: { nutrient_stress: [0.0, 1.0] },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/cellular/modules/autophagy_flux/sbml")) {
      return new Response("<sbml xmlns='http://www.sbml.org/sbml/level3/version2/core'><model id='autophagy'/></sbml>", {
        status: 200,
        headers: { "Content-Type": "application/sbml+xml" },
      });
    }

    if (url.endsWith("/api/biology/physiology/modules")) {
      return new Response(JSON.stringify({ modules: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.includes("/api/biology/cellular/runs") || url.includes("/api/biology/physiology/runs")) {
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/biology/cellular/autophagy/run") && method === "POST") {
      return new Response(
        JSON.stringify({
          run_id: "CELL-UI-TEST-01",
          module_code: "autophagy_proteostasis",
          module_version: "1.0.0",
          run_status: "completed",
          run_digest: "deadbeef",
          digest_valid: true,
          created_by: "researcher",
          created_at: "2026-11-14T22:30:00+00:00",
          immutable: true,
          clinical_use_authorized: false,
          provenance: {},
          result: {
            module_code: "autophagy_proteostasis",
            clinical_use_authorized: false,
            layers: {
              layer_1_structural_context: {},
              layer_2_mechanistic_dynamics: {
                epistemological_status: "simulated",
                simulated_outputs_are_not_measurements: true,
                state_units: { autophagosomes: "norm", protein_aggregates: "norm" },
                initial_state: { time: 0, autophagosomes: 0.3, protein_aggregates: 0.25 },
                final_state: { time: 12, autophagosomes: 0.48, protein_aggregates: 0.19 },
                trajectory: [
                  { time: 0, autophagosomes: 0.3, protein_aggregates: 0.25 },
                  { time: 6, autophagosomes: 0.4, protein_aggregates: 0.21 },
                  { time: 12, autophagosomes: 0.48, protein_aggregates: 0.19 },
                ],
                local_sensitivity_screen: {
                  parameter_ranking: [{ parameter: "k_clear", baseline_value: 0.4, endpoint_sensitivity_l2: 0.12 }],
                },
              },
              layer_3_evidence_and_assay_qc: {
                epistemological_status: "derived",
                status: "exploratory_review_ready",
                blockers: [],
                warnings: ["no_evidence_records_attached"],
              },
              layer_4_governance_and_fair: {
                epistemological_status: "governance",
                calibration_gate: { status: "blocked", reason: "Uncalibrated research model" },
                fair_endpoints: {
                  prov_jsonld: "/fair/cellular/runs/CELL-UI-TEST-01/prov?format=jsonld",
                  prov_turtle: "/fair/cellular/runs/CELL-UI-TEST-01/prov?format=turtle",
                  ro_crate: "/fair/cellular/runs/CELL-UI-TEST-01/ro-crate",
                },
              },
            },
          },
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/bioinformatics/modalities")) {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              modality_id: "transcriptomics",
              display_name: "Transcriptomics (Bulk RNA-seq)",
              biological_level: "RNA abundance",
              investigates: "Differential transcription",
              feature_namespaces: ["HGNC", "Ensembl_Gene"],
              ontology_standards: ["GO"],
              valid_data_levels: ["count_matrix"],
              required_reference_fields: ["genome_build"],
              qc_requirements: ["RIN > 7"],
              prohibited_inferences: ["mRNA changes != organ physiological function"],
              implementation_status: "operational_pilot",
              pilot_studies: ["GSE134986"],
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/bioinformatics/workflows")) {
      return new Response(
        JSON.stringify({
          etapa: "Etapa 7 / Marco 3",
          total_modalities: 8,
          operational_modalities: ["transcriptomics"],
          operational_pilots: ["transcriptomics"],
          operational_adapters: ["proteomics"],
          contract_ready_modalities: ["spatial_omics"],
          gse134986_pilot: { workdir_present: true, dossier_status: "exploratory_complete" },
          clinical_use_authorized: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (
      url.endsWith("/api/bioinformatics/analyses") ||
      url.endsWith("/api/biology/transcriptomics/analyses") ||
      url.endsWith("/api/biology/transcriptomics/audits")
    ) {
      return new Response(JSON.stringify({ total: 0, total_returned: 0, items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.endsWith("/api/biology/transcriptomics")) {
      return new Response(
        JSON.stringify({
          integration_release: "4.93.0-RI3",
          milestone_extension: "4.94.0-RI5",
          latest_extension: "4.104.0-RI15",
          statistics_computed_by_medusa: false,
          parameter_calibration_performed: false,
          clinical_use_authorized: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/interventions/catalog")) {
      return new Response(
        JSON.stringify({
          milestone: "Marco 6",
          integration_release: "4.104.0-RI15",
          clinical_use_authorized: false,
          therapeutic_recommendation_authorized: false,
          rejuvenation_claim_authorized: false,
          modalities: [
            {
              modality_code: "metabolic_nutrient_modulation",
              title: "Metabolic / Nutrient-Sensing Modulation",
              description: "mTOR/AMPK pathway perturbation",
              primary_mechanism_codes: ["HALLMARK-AUTOPHAGY"],
              mandatory_risk_codes: ["RISK_METABOLIC_HYPOGLYCEMIA_CATABOLISM"],
              expected_pleiotropy_axes: ["Immune/hepatic insulin trade-off"],
              required_orthogonal_readouts: ["Proteomic autophagy flux"],
              known_negative_evidence_warnings: ["Chronic inhibition may impair immune competence."],
            },
          ],
          safety_risk_domains: [
            {
              risk_code: "RISK_METABOLIC_HYPOGLYCEMIA_CATABOLISM",
              title: "Hypoglycemia / Catabolism",
              description: "Metabolic stress risk",
              default_mandatory: true,
            },
          ],
          validation_layers: [
            {
              layer_id: "layer_3_internal_anti_leakage",
              title: "Layer 3: Internal Predictive Validation & Anti-Leakage",
              requirement: "Participant-level split · Training-only preprocessing",
            },
            {
              layer_id: "layer_4_external_biological_replication",
              title: "Layer 4: Orthogonal Protein/Functional Concordance & External Independent Replication",
              requirement: "Orthogonal confirmation · Independent cohort",
            },
          ],
          promotion_gates: [
            {
              gate: "G0",
              name: "Scope",
              criterion: "Scientific question, estimand, population/model, and bounds pre-declared.",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.includes("/api/biology/interventions/runs")) {
      return new Response(
        JSON.stringify({
          total: 1,
          items: [
            {
              run_id: "VAL4-TEST-01",
              module_code: "validation_layers_3_4_gate",
              module_version: "1.0.0",
              run_status: "completed",
              run_digest: "cafebabe",
              digest_valid: true,
              created_by: "researcher",
              created_at: "2026-11-14T22:30:00+00:00",
              clinical_use_authorized: false,
              result: {
                module_code: "validation_layers_3_4_gate",
                milestone: "Marco 6 / Etapa 14",
                clinical_use_authorized: false,
                evidence_strength: "weak_or_insufficient",
                promotion_gates: {
                  G0: { name: "Scope", status: "passed", blockers: [] },
                  G1: { name: "Data Integrity", status: "passed", blockers: [] },
                  G2: { name: "Computational", status: "passed", blockers: [] },
                  G3: { name: "Internal Validation", status: "passed", blockers: [] },
                  G4: {
                    name: "External Biological",
                    status: "blocked",
                    blockers: ["synthetic_outputs_cannot_pass_layer4_external_biological_validation"],
                  },
                  G5: {
                    name: "Utility & Regulatory",
                    status: "blocked",
                    blockers: ["clinical_utility_ethics_and_regulatory_compliance_not_authorized_in_research_release"],
                  },
                },
                calibration_gate: {
                  status: "blocked",
                  g0_through_g4_passed: false,
                  g5_status: "blocked",
                  clinical_use_authorized: false,
                  regulatory_boundary: "ANVISA RDC 657/2022 SaMD regularization required.",
                },
              },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/biology/interventions/hypotheses/run") && method === "POST") {
      return new Response(
        JSON.stringify({
          run_id: "INTV-UI-TEST-01",
          module_code: "intervention_hypothesis_registry",
          module_version: "1.0.0",
          run_status: "completed",
          run_digest: "beefcafe",
          digest_valid: true,
          created_by: "researcher",
          created_at: "2026-11-14T22:30:00+00:00",
          clinical_use_authorized: false,
          result: {
            module_code: "intervention_hypothesis_registry",
            milestone: "Marco 6 / Etapa 13",
            clinical_use_authorized: false,
            layers: {
              layer_1_hypothesis_scope_and_selectivity_map: {
                target_mechanisms: [{ code: "AGE-05", name: "Disabled Macroautophagy" }],
                target_organ_ids: ["ORG-LIVER"],
                coupled_spillover_organs_to_monitor: ["ORG-HEART", "ORG-IMMUNE"],
                selectivity_hypothesis: {},
              },
              layer_3_safety_selectivity_and_negative_evidence: {
                status: "blocked",
                blockers: ["forbidden_rejuvenation_or_age_claim_in_hypothesis:biological rejuvenation"],
                warnings: [],
                forbidden_claim_violations: ["biological rejuvenation"],
              },
              layer_4_governance_and_fair: {
                calibration_gate: {
                  status: "blocked",
                  promotion_authorized: false,
                  reason: "Awaiting Etapa 14 validation",
                },
                fair_exports: {
                  prov_jsonld: "/fair/interventions/runs/INTV-UI-TEST-01/prov?format=jsonld",
                  prov_turtle: "/fair/interventions/runs/INTV-UI-TEST-01/prov?format=turtle",
                  ro_crate: "/fair/interventions/runs/INTV-UI-TEST-01/ro-crate",
                },
              },
            },
          },
        }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.endsWith("/api/validation-protocols") || url.endsWith("/api/validation-runs")) {
      return new Response(JSON.stringify({ total_returned: 0, items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    const pathname = url.split("?")[0];

    if (pathname.endsWith("/api/biology/transcriptomics/gse134986/ri-reports")) {
      return new Response(
        JSON.stringify({
          schema: "medusa.gse134986.ri-reports-summary.v1",
          study: "GSE134986",
          bundle: {
            filename: "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip",
            present: true,
            sha256: "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc",
            expected_frozen_sha256: "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc",
            frozen_integrity_verified: true,
          },
          available_report_count: 10,
          total_report_count: 10,
          ri_reports: [
            {
              stage: "RI6",
              title: "Empirical multi-contrast transcriptomics ingestion & probe audits",
              filename: "empirical_ri6_audit_summary.json",
              focus: "ORA universe 16,115 genes",
              available: true,
              file_sha256: "aaaa1111bbbb2222cccc3333dddd4444",
              calibration_gate: {
                status: "blocked",
                eligible_for_parameter_calibration: false,
              },
              highlights: {
                contrast_count: 8,
                enrichment_universe_gene_count: 16115,
              },
            },
            {
              stage: "RI14",
              title: "Residual bifurcation, LOSO sensitivity & robust GLS washout design",
              filename: "empirical_ri14_bifurcation_and_robust_gls.json",
              focus: "Full 28-sample vs LOSO outlier bifurcation",
              available: true,
              file_sha256: "eeee5555ffff66660000111122223333",
              calibration_gate: {
                status: "blocked",
                eligible_for_parameter_calibration: false,
              },
              highlights: {
                bundle_source_sha256_matches_frozen: true,
              },
            },
          ],
          mode_comparison: {
            filename: "mode_comparison_historical-strict_vs_modern-reanalysis.json",
            file_sha256: "deadbeef1234",
            baseline_mode: "historical-strict",
            comparison_mode: "modern-reanalysis",
            contrasts_compared_count: 8,
            all_contrasts_compared: true,
            min_spearman_rho: 0.999999985,
            min_significant_jaccard: 1.0,
            max_abs_log2fc_delta_across_contrasts: 1.2e-5,
          },
          research_dossier: { filename: "research_dossier.json", status: "governed_exploratory" },
          epistemic_boundaries: {
            clinical_use_authorized: false,
            parameter_calibration_authorized: false,
            calibration_gate: {
              status: "blocked",
              eligible_for_parameter_calibration: false,
              reason: "GSE134986 is HEK293T bulk mRNA only",
            },
            model_system_boundary: "HEK293T immortalized cell line bulk RNA-seq; non-interchangeable with primary human organs.",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.includes("/api/biology/transcriptomics/gse134986/ri-reports/")) {
      const stage = pathname.split("/").pop() ?? "RI6";
      return new Response(
        JSON.stringify({
          stage,
          filename: `empirical_${stage.toLowerCase()}.json`,
          file_sha256: "aaaa1111bbbb2222cccc3333dddd4444",
          size_bytes: 2048,
          clinical_use_authorized: false,
          parameter_calibration_authorized: false,
          payload: { stage, mock_verified: true },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/studies")) {
      return new Response(
        JSON.stringify({
          total_returned: 1,
          items: [
            {
              study_id: "STUDY-SYN-MQC-01",
              title: "Synthetic Multi-Contrast Mitochondrial ISR Benchmark Study",
              study_type: "in_silico_benchmark",
              study_status: "verified",
              species: "Homo sapiens (HEK293T reference)",
              protocol_version: "4.104.0",
              ethics_status: "non_clinical_public_geo",
              dataset_id: "DATASET-SYN-001",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/evidence-sources")) {
      return new Response(
        JSON.stringify({
          total_returned: 1,
          items: [
            {
              source_id: "SRC-GUO-2020-GSE134986",
              source_type: "journal_article",
              title: "Mitochondrial stress is relayed to the cytosol by an OMA1-DELE1-HRI pathway",
              authors: ["Guo X", "Aviles G"],
              publication_year: 2020,
              doi: "10.1038/s41586-020-2078-2",
              pmid: "32132707",
              isbn: null,
              url: null,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/evidence-claims")) {
      return new Response(
        JSON.stringify({
          total_returned: 1,
          items: [
            {
              claim_id: "CLAIM-GUO-ISR-01",
              statement: "CCCP triggers OMA1 cleavage of DELE1 to activate HRI-eIF2a ISR in HEK293T cells.",
              claim_type: "mechanistic_pathway",
              evidence_level: "cell_line_empirical",
              claim_status: "adjudicated_scoped",
              source_id: "SRC-GUO-2020-GSE134986",
              supersedes_claim_id: null,
              study_id: "STUDY-SYN-MQC-01",
              mechanism_code: "AGE-09",
              domain_id: "DOM-002",
              species: "Homo sapiens",
              tissue_or_context: "HEK293T",
              outcome: "ATF4/CHOP induction",
              limitations: "HEK293T cell line only; non-interchangeable with human organs.",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/biological-network/graph")) {
      return new Response(
        JSON.stringify({
          nodes: [
            {
              node_id: "BIO-NODE-OMA1",
              label: "OMA1",
              node_type: "protease",
              organism_code: "human",
              taxon_id: "9606",
              identifiers: { hgnc: "OMA1" },
              domain_codes: ["DOM-002"],
              description: "Mitochondrial inner membrane stress protease",
              synthetic: false,
              created_by: "researcher",
              created_at: "2026-11-15T18:00:00+00:00",
            },
            {
              node_id: "BIO-NODE-DELE1",
              label: "DELE1",
              node_type: "signaling_adaptor",
              organism_code: "human",
              taxon_id: "9606",
              identifiers: { hgnc: "DELE1" },
              domain_codes: ["DOM-002"],
              description: "OMA1 cleavage substrate relaying mitochondrial stress",
              synthetic: false,
              created_by: "researcher",
              created_at: "2026-11-15T18:00:00+00:00",
            },
          ],
          edges: [
            {
              edge_id: "BIO-EDGE-OMA1-DELE1",
              source_node_id: "BIO-NODE-OMA1",
              target_node_id: "BIO-NODE-DELE1",
              relation_type: "proteolytic_cleavage",
              directed: true,
              effect_polarity: "positive",
              evidence_class: "cell_line_perturbation",
              causal_status: "candidate_route_only",
              confidence: 0.91,
              source_type: "journal_article",
              source_reference: "SRC-GUO-2020-GSE134986",
              evidence_note: "HEK293T genetic epistasis",
              context: { system: "HEK293T" },
              created_by: "researcher",
              created_at: "2026-11-15T18:00:00+00:00",
            },
          ],
          interpretation: "candidate_route_only_not_causal_chain",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/biological-network/evidence-synthesis/variance-component-benchmarks")) {
      return new Response(
        JSON.stringify({
          total_returned: 1,
          items: [
            {
              benchmark_id: "VARCOMP-DEV-SYN-01",
              benchmark_status: "completed",
              method_version: "reml_v427_harville_aligned",
              parameters: { n_obs: 72 },
              software_versions: { metafor: "5.2-1", scipy: "1.14.0" },
              benchmark_digest: "11223344556677889900",
              benchmark_digest_valid: true,
              created_by: "researcher",
              created_at: "2026-11-15T18:00:00+00:00",
              immutable: true,
              synthetic_only: true,
              clinical_use_authorized: false,
              production_pooling_authorized: false,
              result: { max_abs_diff: 2.77e-6 },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/biological-network/evidence-synthesis/profile-likelihood-benchmarks")) {
      return new Response(
        JSON.stringify({
          total_returned: 1,
          items: [
            {
              benchmark_id: "PROFILE-DEV-SYN-01",
              benchmark_status: "completed",
              method_version: "profile_likelihood_v428",
              parameters: { grid_points: 41 },
              software_versions: { metafor: "5.2-1", scipy: "1.14.0" },
              benchmark_digest: "aabbccddeeff00112233",
              benchmark_digest_valid: true,
              created_by: "researcher",
              created_at: "2026-11-15T18:00:00+00:00",
              immutable: true,
              synthetic_only: true,
              clinical_use_authorized: false,
              production_pooling_authorized: false,
              result: { max_curve_diff: 3.59e-10 },
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (pathname.endsWith("/api/biological-network/evidence-synthesis/r-reference-checks")) {
      return new Response(
        JSON.stringify({
          schema: "medusa.r-reference-checks-summary.v1",
          summary: {
            total_scripts: 2,
            ready_or_verified: 1,
            blocked_missing_packages: 1,
            r_unavailable: 0,
          },
          environments: {
            r_ref: {
              available: true,
              path: "/opt/r_ref/bin/Rscript",
              r_version: "4.5.3",
              packages: { metafor: "5.2.1" },
              error: null,
            },
          },
          scripts: [
            {
              script_id: "V4.27",
              title: "REML independence & compound-symmetry metafor::rma.mv cross-check",
              relative_path: "scripts/validate_reml_metafor_v427.R",
              script_exists: true,
              category: "evidence_synthesis",
              env_key: "r_ref",
              rscript_available: true,
              r_version: "4.5.3",
              required_packages: { metafor: "5.2-1" },
              installed_packages: { metafor: "5.2.1" },
              missing_packages: [],
              version_mismatches: [],
              status: "ready_or_verified",
              note: "Harville REML log-likelihood aligned by -0.5*log|X'X| matches metafor 5.2-1.",
            },
            {
              script_id: "V4.26",
              title: "Club-sandwich CR2 small-sample variance cross-check",
              relative_path: "scripts/validate_cr2_clubsandwich_v426.R",
              script_exists: true,
              category: "evidence_synthesis",
              env_key: "r_ref",
              rscript_available: true,
              r_version: "4.5.3",
              required_packages: { clubSandwich: "0.7.0", jsonlite: "*" },
              installed_packages: { jsonlite: "2.0.0" },
              missing_packages: ["clubSandwich"],
              version_mismatches: [],
              status: "blocked_missing_packages",
              note: "Requires optional CRAN package clubSandwich 0.7.0.",
            },
          ],
          v437_external_reference_status: { status: "partial_env" },
          synthetic_only: true,
          clinical_use_authorized: false,
          production_pooling_authorized: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    return new Response(JSON.stringify({ detail: `Unmocked endpoint: ${method} ${url}` }), { status: 404 });
  });
}

describe("MEDUSA Web Workbench (Marco 7)", () => {
  it("renders all five epistemic knowledge badges with explicit provenance tags", () => {
    render(
      <div>
        <EpistemicBadge level="observed" />
        <EpistemicBadge level="derived" />
        <EpistemicBadge level="estimated" />
        <EpistemicBadge level="simulated" />
        <EpistemicBadge level="hypothesis" />
        <EpistemicBadge level="governance" />
      </div>,
    );

    expect(screen.getByText("Observed Measurement")).toBeInTheDocument();
    expect(screen.getByText("Derived Statistic / QC")).toBeInTheDocument();
    expect(screen.getByText("Estimated Parameter / CI")).toBeInTheDocument();
    expect(screen.getByText("Simulated Model Output")).toBeInTheDocument();
    expect(screen.getByText("Mechanistic Hypothesis")).toBeInTheDocument();
    expect(screen.getByText("Governance / Gate")).toBeInTheDocument();
  });

  it("enforces permanent non-clinical strip, requires JWT for protected panels, and runs interactive panels", async () => {
    vi.stubGlobal("fetch", createMockFetch());
    const client = new MedusaApiClient({ baseUrl: "/api" });

    render(<App initialClient={client} />);

    // Regulatory strip visible at all times
    expect(screen.getByTestId("clinical-use-pill")).toHaveTextContent("clinical_use: false");
    await waitFor(() => {
      expect(screen.getByText(/0044_multiomics_bioinformatics_registry/)).toBeInTheDocument();
    });

    // Protected panel prompts for sign-in before authentication
    fireEvent.click(screen.getByRole("button", { name: /2\. 8-Organ Atlas/ }));
    expect(screen.getByText("Authentication Required")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Go to Sign-in Panel" }));

    // Sign in via JWT
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "researcher" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret123" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in to MEDUSA" }));

    await waitFor(() => {
      expect(screen.getByText(/Role: researcher/)).toBeInTheDocument();
    });

    // Navigate to 8-Organ Atlas & run DomainState(t) evaluator
    fireEvent.click(screen.getByRole("button", { name: /2\. 8-Organ Atlas/ }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Brain & Central Nervous System" })).toBeInTheDocument();
      expect(screen.getByText(/Visuals SHA-256 \(1\/1\): Verified/)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Evaluate DomainState\(t\)/ }));
    await waitFor(() => {
      expect(screen.getByText(/prohibited_outputs\.organ_age_estimate: null/)).toBeInTheDocument();
    });

    // Navigate to Simulators, test SBML modal, & execute RK4 run -> chart carries SIMULATED watermark
    fireEvent.click(screen.getByRole("button", { name: /3\. 4-Layer Simulators/ }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Execute Synthetic Simulation/ })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Inspect SBML L3v2" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /SBML L3v2 Export/ })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    fireEvent.click(screen.getByRole("button", { name: /Execute Synthetic Simulation/ }));
    await waitFor(() => {
      expect(screen.getByTestId("simulated-watermark")).toHaveTextContent(
        "SIMULATED TRAJECTORY — NOT A BIOLOGICAL MEASUREMENT",
      );
    });

    // Navigate to Multi-Omics -> HEK293T caveat banner + RI6-RI15 pipeline card shown
    fireEvent.click(screen.getByRole("button", { name: /4\. Multi-Omics & GEO/ }));
    await waitFor(() => {
      expect(screen.getByTestId("hek-warning-banner")).toHaveTextContent(
        "HEK293T cell-line data != human organs or clinical physiology",
      );
      expect(screen.getByTestId("gse134986-ri-pipeline-card")).toHaveTextContent(
        "10 / 10 RI Reports",
      );
      expect(screen.getByTestId("gse134986-ri-pipeline-card")).toHaveTextContent(
        "RI5 Bundle SHA-256 Verified",
      );
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Inspect Report" })[0]);
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /GSE134986 RI6/ })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));

    // Navigate to Interventions (Etapa 13) -> test forbidden claim blocker & coupled spillover display
    fireEvent.click(screen.getByRole("button", { name: /5\. Interventions \(E13\)/ }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Evaluate & Record Hypothesis" })).toBeInTheDocument();
    });
    fireEvent.change(screen.getByLabelText(/Optional Claim String/), {
      target: { value: "claims biological rejuvenation" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate & Record Hypothesis" }));
    await waitFor(() => {
      expect(screen.getByText(/forbidden_rejuvenation_or_age_claim_in_hypothesis/)).toBeInTheDocument();
      expect(screen.getByText("ORG-HEART")).toBeInTheDocument();
    });

    // Navigate to Validation & Gates -> G5 permanently blocked
    fireEvent.click(screen.getByRole("button", { name: /6\. Validation & Gates/ }));
    await waitFor(() => {
      expect(screen.getByTestId("gate-G5")).toHaveTextContent("blocked");
      expect(screen.getByTestId("gate-G4")).toHaveTextContent(
        "synthetic_outputs_cannot_pass_layer4_external_biological_validation",
      );
    });

    // Navigate to Evidence & Synthesis (Marco 2) -> claims, candidate network, REML/PL benchmarks & R checks
    fireEvent.click(screen.getByRole("button", { name: /7\. Evidence & Synthesis \(M2\)/ }));
    await waitFor(() => {
      expect(screen.getByTestId("synthesis-boundary-banner")).toHaveTextContent(
        "candidate_route_only_not_causal_chain",
      );
      expect(screen.getByText("STUDY-SYN-MQC-01")).toBeInTheDocument();
      expect(screen.getByText("CLAIM-GUO-ISR-01")).toBeInTheDocument();
      expect(screen.getByTestId("biological-network-card")).toHaveTextContent("BIO-NODE-OMA1");
      expect(screen.getByText("VARCOMP-DEV-SYN-01")).toBeInTheDocument();
      expect(screen.getByText("PROFILE-DEV-SYN-01")).toBeInTheDocument();
      expect(screen.getByTestId("r-reference-checks-card")).toHaveTextContent("VERIFIED / READY");
      expect(screen.getByTestId("r-reference-checks-card")).toHaveTextContent("BLOCKED (MISSING PKG)");
      expect(screen.getByTestId("r-reference-checks-card")).toHaveTextContent("missing: clubSandwich");
    });
    fireEvent.click(screen.getByRole("button", { name: "Inspect Graph JSON" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: /Biological Network Graph/ })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
  });

  it("captures failed artifact inspection requests in an accessible alert without throwing", async () => {
    window.sessionStorage.clear();
    const baseFetch = createMockFetch();
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/biology/cellular/modules/autophagy_flux/sbml")) {
        return new Response(JSON.stringify({ detail: "SBML export temporarily unavailable" }), {
          status: 500,
          headers: { "Content-Type": "application/json" },
        });
      }
      return baseFetch(input, init);
    });

    const client = new MedusaApiClient({ baseUrl: "/api" });
    render(<App initialClient={client} />);
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "researcher" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "secret123" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in to MEDUSA" }));

    await waitFor(() => {
      expect(screen.getByText(/Role: researcher/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /3\. 4-Layer Simulators/ }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Inspect SBML L3v2" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Inspect SBML L3v2" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("SBML export temporarily unavailable");
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("handles TrajectoryChart empty-to-populated rerenders and shows verified R banner when 0 packages are missing", async () => {
    const { rerender } = render(
      <TrajectoryChart trajectory={[]} title="autophagy_flux — Run EMPTY" />,
    );
    expect(screen.getByText("No simulated trajectory points returned.")).toBeInTheDocument();

    rerender(
      <TrajectoryChart
        trajectory={[
          { time: 0, autophagy_pool: 0.4 },
          { time: 1, autophagy_pool: 0.6 },
        ]}
        stateUnits={{ autophagy_pool: "a.u." }}
        title="autophagy_flux — Run LIVE"
      />,
    );
    expect(screen.getByTestId("simulated-watermark")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /autophagy_pool/ })).toBeInTheDocument();

    const baseFetch = createMockFetch();
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/biological-network/evidence-synthesis/r-reference-checks")) {
        return new Response(
          JSON.stringify({
            schema: "medusa.r-reference-checks-summary.v1",
            summary: { total_scripts: 8, ready_or_verified: 8, blocked_missing_packages: 0, r_unavailable: 0 },
            environments: {},
            scripts: [],
            v437_external_reference_status: { status: "ready" },
            synthetic_only: true,
            clinical_use_authorized: false,
            production_pooling_authorized: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return baseFetch(input, init);
    });

    const client = new MedusaApiClient({ baseUrl: "/api", token: "tok" });
    render(<EvidenceSynthesisPanel client={client} onOpenArtifact={() => {}} />);
    await waitFor(() => {
      expect(screen.getByText(/All R Reference Checks Verified:/)).toBeInTheDocument();
      expect(screen.getByText(/8 \/ 8/)).toBeInTheDocument();
    });
  });
});
