export type EpistemicLevel =
  | "observed"
  | "derived"
  | "estimated"
  | "simulated"
  | "hypothesis"
  | "governance";

export type GateStatus = "passed" | "blocked";

export type PanelId =
  | "overview"
  | "atlas"
  | "simulators"
  | "omics"
  | "interventions"
  | "validation"
  | "synthesis";

export interface AuthSession {
  accessToken: string;
  username: string;
  role: string;
  expiresIn: number;
}

export interface HealthPayload {
  project: string;
  version: string;
  integration_release: string;
  alembic_head: string;
  component: string;
  status: string;
  clinical_use: boolean;
}

export interface FairStatusPayload {
  component: string;
  ro_crate_profile: string;
  prov_vocabulary: string;
  supported_prov_formats: string[];
  core_version: string;
  integration_release: string;
  clinical_use_authorized: boolean;
  requested_by: string;
}

export interface DomainItem {
  id: string;
  name: string;
  category: string;
  description: string;
}

export interface MechanismItem {
  mechanism_code: string;
  name: string;
  description: string;
  taxonomy_reference: string;
  taxonomy_version: string;
}

export interface DatasetItem {
  dataset_id: string;
  name: string;
  version: string;
  source_type: string;
  access_status: string;
  created_at: string;
}

export interface ValidationProtocolItem {
  protocol_id: string;
  title: string;
  objective: string;
  model_version_id: string;
  study_id: string;
  evaluation_dataset_id: string;
  task_type: string;
  validation_type: string;
  split_strategy: string;
  evaluation_partition: string;
  outcome_name: string;
  primary_metric: string;
  secondary_metrics: string[];
  min_sample_size: number;
}

export interface ValidationRunItem {
  validation_run_id: string;
  protocol_id: string;
  model_version_id: string;
  run_status: string;
  sample_count: number;
  sample_size_status: string;
  leakage_report?: {
    overall_status?: string;
    checks?: Record<string, { status?: string }>;
  };
  metrics?: Record<string, unknown>;
  created_by: string;
  created_at: string;
}

export interface OrganVisualAsset {
  repo_relative_path: string;
  desktop_source_filename: string;
  media_type: string;
  width_px: number;
  height_px: number;
  byte_size: number;
  expected_sha256: string;
  api_url: string;
}

export interface OrganAtlasEntry {
  organ_id: string;
  organ_code: string;
  module_code: string;
  name: string;
  primary_domains: Array<{ domain_id: string; name: string; category: string }>;
  companion_domains: Array<{ domain_id: string; name: string; category: string }>;
  hallmark_codes: string[];
  system_dimensions: string[];
  physiological_focus: string;
  compensatory_masking_risk: string;
  safety_risk_focus: string[];
  functional_units: string[];
  annotated_structures: string[];
  domain_state_descriptors: Record<string, string>;
  visual_asset: OrganVisualAsset;
}

export interface OrganAtlasPayload {
  atlas_version: string;
  total_organs: number;
  domain_state_axes: string[];
  domain_state_definitions: Record<string, string>;
  catalog_domain_coverage: {
    total_registered_domains: number;
    covered_domain_ids: string[];
    uncovered_domain_ids: string[];
    all_16_domains_mapped: boolean;
  };
  visual_integrity: {
    total_visuals: number;
    all_verified: boolean;
    visuals?: Array<Record<string, unknown>>;
  };
  organs: OrganAtlasEntry[];
  epistemic_limits: {
    prohibits_organ_age_estimate: boolean;
    prohibits_composite_organ_health_score: boolean;
    clinical_use_authorized: boolean;
  };
}

export interface DomainStateSlotReport {
  axis: string;
  observed_status: "observed" | "not_measured";
  observed_value: number | string;
  simulated_proxy: number | string;
  provenance_separation: string;
  silent_zero_conversion_prohibited: boolean;
}

export interface DomainStateEvalResponse {
  organ_id: string;
  organ_code: string;
  primary_domain_ids: string[];
  state_axes: string[];
  slots: Record<string, DomainStateSlotReport>;
  missing_observed_axes: string[];
  longitudinal_perturbation_present: boolean;
  status: "blocked" | "domain_state_recorded_research_only";
  blockers: string[];
  warnings: string[];
  prohibited_outputs: {
    organ_age_estimate: null;
    biological_age: null;
    composite_organ_health_score: null;
  };
  clinical_use_authorized: boolean;
}

export interface StructuralGraphNode {
  id: string;
  label?: string;
  role?: string;
  kind?: string;
}

export interface StructuralGraphEdge {
  source: string;
  target: string;
  effect?: string;
  polarity?: string;
  mechanism?: string;
}

export interface SimulationModuleSpec {
  module_code: string;
  scale_level?: "cellular" | "tissue" | "organ" | "interorgan";
  endpoint: string;
  module_version: string;
  model_version_id: string;
  model_name: string;
  title: string;
  description: string;
  literature_basis: string;
  mechanism_codes: string[];
  default_domain_ids: string[];
  layers: string[];
  compartments?: string[];
  state_names?: string[];
  state_units?: Record<string, string>;
  state_bounds?: Record<string, [number, number]>;
  default_initial?: Record<string, number>;
  default_parameters?: Record<string, number>;
  parameter_bounds?: Record<string, [number, number]>;
  default_inputs?: Record<string, number>;
  input_bounds?: Record<string, [number, number]>;
  structural_nodes?: StructuralGraphNode[];
  structural_edges?: StructuralGraphEdge[];
  mechanistic_template?: {
    compartments?: Array<{ id: string }>;
    species?: Array<{ id: string; units?: string }>;
    reactions?: Array<{ id: string; equation?: string }>;
  };
  required_calibration_data?: string[];
  calibration_block_reason?: string;
  code_digest?: string;
}

export interface SensitivityRankingItem {
  parameter: string;
  baseline_value: number;
  endpoint_sensitivity_l2: number;
  primary_target_state?: string;
  primary_state_sensitivity?: number;
  per_state_normalized_sensitivities?: Record<string, number>;
}

export interface TrajectoryPoint {
  time: number;
  [stateName: string]: number;
}

export interface SimulationRunRecord {
  run_id: string;
  module_code: string;
  module_version: string;
  run_status: string;
  run_digest: string;
  digest_valid: boolean;
  created_by: string;
  created_at: string;
  immutable: boolean;
  clinical_use_authorized: boolean;
  provenance: Record<string, unknown>;
  result: {
    module_code: string;
    scale_level?: string;
    organ_id?: string | null;
    clinical_use_authorized: boolean;
    calibration_gate?: {
      status: string;
      reason?: string;
      required_calibration_data?: string[];
    };
    layers: {
      layer_1_structural_context: Record<string, unknown>;
      layer_2_mechanistic_dynamics: {
        epistemological_status: string;
        simulated_outputs_are_not_measurements: boolean;
        trajectory: TrajectoryPoint[];
        initial_state: Record<string, number>;
        final_state: Record<string, number>;
        state_units?: Record<string, string>;
        conservation_and_balance?: Record<string, unknown>;
        local_sensitivity_screen?: {
          method?: string;
          practical_identifiability_assessed?: boolean;
          note?: string;
          parameter_ranking: SensitivityRankingItem[];
        };
        domain_state_projection?: Record<string, unknown>;
        mechanistic_interoperability?: {
          sbml_export_endpoint?: string;
          cellml_export_endpoint?: string;
        };
        interchange_formats?: {
          sbml_l3v2?: string;
          cellml_2_0?: string;
        };
      };
      layer_3_evidence_and_assay_qc: {
        epistemological_status: string;
        status: string;
        blockers: string[];
        warnings: string[];
        intended_use?: string;
      };
      layer_4_governance_and_fair: {
        epistemological_status: string;
        calibration_gate: {
          status: string;
          reason?: string;
          required_calibration_data?: string[];
        };
        fair_endpoints?: {
          prov_jsonld: string;
          prov_turtle: string;
          ro_crate: string;
        };
        fair_exports?: {
          prov_jsonld: string;
          prov_turtle: string;
          ro_crate: string;
          atlas_ro_crate?: string;
        };
        lineage_endpoint?: string;
      };
    };
  };
}

export interface BiologicalContextInput {
  species: string;
  tissue: string;
  cell_type: string;
  model_system: string;
  condition: string;
}

export interface BioinformaticsModality {
  modality_id: string;
  display_name: string;
  biological_level: string;
  investigates: string;
  feature_namespaces: string[];
  ontology_standards: string[];
  valid_data_levels: string[];
  required_reference_fields: string[];
  qc_requirements: string[];
  prohibited_inferences: string[];
  implementation_status: string;
  pilot_studies: string[];
}

export interface BioinformaticsWorkflowsPayload {
  etapa: string;
  total_modalities: number;
  operational_modalities: string[];
  operational_pilots: string[];
  operational_adapters: string[];
  contract_ready_modalities: string[];
  gse134986_pilot: {
    workdir_present: boolean;
    dossier_status?: string;
    unmet_requirements?: string[];
    analysis_modes?: Record<string, Record<string, unknown>>;
    mode_comparison_report_present?: boolean;
    fair_crate_exported?: boolean;
    published_reference_statuses?: Record<string, string>;
  };
  clinical_use_authorized: boolean;
}

export interface MultiOmicsAnalysisItem {
  analysis_id: string;
  dataset_id: string;
  modality: string;
  analysis_status: string;
  data_scope: string;
  study_accession?: string;
  created_by?: string;
  created_at?: string;
}

export interface TranscriptomicsStatusPayload {
  integration_release: string;
  milestone_extension: string;
  latest_extension: string;
  statistics_computed_by_medusa: boolean;
  parameter_calibration_performed: boolean;
  clinical_use_authorized: boolean;
}

export interface TranscriptomicsAnalysisItem {
  analysis_id: string;
  dataset_id: string;
  analysis_status: string;
  data_scope: string;
  analysis_digest: string;
  created_by: string;
  created_at: string;
}

export interface TranscriptomicsAuditItem {
  audit_id: string;
  analysis_id: string;
  dataset_id: string;
  audit_status: string;
  data_scope: string;
  baseline_contrast_id: string;
  perturbed_contrast_id: string;
  interaction_contrast_id: string;
  audit_digest: string;
  created_by: string;
  created_at: string;
}

export interface InterventionModalitySpec {
  modality_code: string;
  title: string;
  description: string;
  primary_mechanism_codes: string[];
  mandatory_risk_codes: string[];
  expected_pleiotropy_axes: string[];
  required_orthogonal_readouts: string[];
  known_negative_evidence_warnings: string[];
}

export interface SafetyRiskDomainSpec {
  risk_code: string;
  title: string;
  description: string;
  default_mandatory: boolean;
}

export interface ValidationLayerSpec {
  layer_id: string;
  title: string;
  requirement: string;
}

export interface PromotionGateSpec {
  gate: string;
  name: string;
  criterion: string;
}

export interface InterventionCatalogPayload {
  milestone: string;
  integration_release: string;
  clinical_use_authorized: boolean;
  therapeutic_recommendation_authorized: boolean;
  rejuvenation_claim_authorized: boolean;
  modalities: InterventionModalitySpec[];
  safety_risk_domains: SafetyRiskDomainSpec[];
  validation_layers: ValidationLayerSpec[];
  promotion_gates: PromotionGateSpec[];
}

export interface InterventionHypothesisRequest {
  hypothesis_code: string;
  title: string;
  scientific_question: string;
  estimand_or_target_outcome: string;
  modality_code: string;
  intended_use: string;
  context: BiologicalContextInput;
  target_mechanism_codes: string[];
  target_organ_ids: string[];
  target_domain_ids: string[];
  off_target_organ_ids: string[];
  off_target_domain_ids: string[];
  selectivity_hypothesis: {
    expected_selectivity_rationale: string;
    selectivity_index_assumption: number;
    pleiotropy_concerns: string[];
    compensatory_feedback_routes: string[];
    cell_identity_safeguard_assessed: boolean;
    durability_follow_up_planned: boolean;
  };
  safety_risk_assessments: Array<{
    risk_code: string;
    severity: "none" | "low" | "moderate" | "high" | "unknown";
    mitigation_or_monitoring: string;
    evidence_basis: string;
  }>;
  negative_and_contradictory_evidence: Array<{
    source_id: string;
    summary: string;
    context_match: "direct_context" | "analogous_species_or_tissue" | "cross_context";
    resolution_status: "unresolved" | "partially_explained" | "replicated_null_or_adverse";
  }>;
  evidence_records?: Array<{
    source_id: string;
    evidence_kind:
      | "review"
      | "observational"
      | "perturbation"
      | "genetic_perturbation"
      | "pharmacological_perturbation"
      | "rescue"
      | "independent_validation";
    context: BiologicalContextInput;
    assay_or_design: string;
    result_summary: string;
    limitations: string;
    independent: boolean;
  }>;
  physiology_or_cellular_model_code?: string | null;
  counterfactual_parameter_multipliers: Record<string, number>;
  counterfactual_input_multipliers: Record<string, number>;
  duration: number;
  dt: number;
  claims: string[];
}

export interface ValidationLayersEvaluateRequest {
  subject_label: string;
  objective: string;
  intended_use: string;
  model_version_id: string;
  dataset_id?: string | null;
  intervention_run_id?: string | null;
  baseline_simulation_run_id?: string | null;
  validation_run_id?: string | null;
  layer1_2_internal_verified: boolean;
  layer3_internal_checks: {
    split_unit: "participant" | "study_or_institution" | "row_or_sample_only" | "none";
    repeated_measures_present: boolean;
    preprocessing_fitted_on_training_only: boolean;
    external_dataset_distinct_from_training: boolean;
    calibration_assessed: boolean;
    residual_and_failure_modes_documented: boolean;
    out_of_distribution_bounds_declared: boolean;
    synthetic_only_source: boolean;
    notes: string;
  };
  layer4_external_biological: {
    target_context: BiologicalContextInput;
    protein_or_functional_assays: Array<{
      assay_id: string;
      readout_type:
        | "protein_abundance_or_activity"
        | "physiological_functional_assay"
        | "histopathology_or_imaging"
        | "survival_or_resilience_endpoint"
        | "mrna_only_proxy"
        | "simulated_proxy_only";
      context: BiologicalContextInput;
      expected_direction: "increase" | "decrease" | "stabilize";
      observed_direction: "increase" | "decrease" | "unchanged" | "mixed" | "opposite";
      effect_size_reported: number | null;
      sample_size: number;
      independent_cohort_or_lab: boolean;
      dataset_or_accession?: string | null;
      negative_or_contradictory: boolean;
      limitations: string;
    }>;
    independent_external_cohorts_count: number;
    independent_labs_count: number;
    cross_species_or_platform_compatibility_assessed: boolean;
    subgroup_fairness_or_heterogeneity_assessed: boolean;
  };
  g5_utility_safety: {
    benefit_risk_dossier_present: boolean;
    ethics_and_regulatory_approval_id?: string | null;
    clinical_certification_authorized: boolean;
  };
  evidence_records: Array<{
    source_id: string;
    evidence_kind:
      | "review"
      | "observational"
      | "perturbation"
      | "genetic_perturbation"
      | "pharmacological_perturbation"
      | "rescue"
      | "independent_validation";
    context: BiologicalContextInput;
    assay_or_design: string;
    result_summary: string;
    limitations: string;
    independent: boolean;
  }>;
  claims: string[];
}

export interface Marco6RunRecord {
  run_id: string;
  module_code: string;
  module_version: string;
  run_status: string;
  run_digest: string;
  digest_valid: boolean;
  created_by: string;
  created_at: string;
  clinical_use_authorized: boolean;
  result: {
    module_code: string;
    milestone: string;
    clinical_use_authorized: boolean;
    epistemological_status?: string;
    hypothesis_code?: string;
    title?: string;
    modality_code?: string;
    subject_label?: string;
    objective?: string;
    promotion_gates?: Record<
      string,
      { name: string; status: GateStatus; blockers: string[]; warnings?: string[] }
    >;
    calibration_gate?: {
      status: string;
      g0_through_g4_passed?: boolean;
      g5_status?: string;
      clinical_use_authorized: boolean;
      evidence_strength?: string;
      regulatory_boundary?: string;
    };
    evidence_strength?: string;
    layer_3_internal_validation?: Record<string, unknown>;
    layer_4_external_biological_validation?: Record<string, unknown>;
    governance_and_fair?: {
      validator_model_version_id?: string;
      datacore_linkage?: { link_count: number; link_manifest_digest: string };
      fair_exports: { prov_jsonld: string; prov_turtle: string; ro_crate: string };
    };
    layers?: {
      layer_1_hypothesis_scope_and_selectivity_map?: {
        target_mechanisms: Array<{ code: string; name: string }>;
        target_organ_ids: string[];
        target_domain_ids?: string[];
        declared_off_target_organ_ids?: string[];
        coupled_spillover_organs_to_monitor: string[];
        selectivity_hypothesis: Record<string, unknown>;
      };
      layer_2_counterfactual_in_silico_screen?: Record<string, unknown>;
      layer_3_safety_selectivity_and_negative_evidence?: {
        status: string;
        blockers: string[];
        warnings: string[];
        forbidden_claim_violations: string[];
        safety_risk_matrix?: Record<string, unknown>;
        negative_and_contradictory_evidence?: Record<string, unknown>;
      };
      layer_4_governance_and_fair?: {
        calibration_gate: { status: string; promotion_authorized: boolean; reason: string };
        fair_exports: { prov_jsonld: string; prov_turtle: string; ro_crate: string };
      };
    };
  };
}

export interface RunLineageResponse {
  run_id: string;
  module_code: string;
  link_count: number;
  linkage_manifest_sha256: string;
  linkage_manifest_valid: boolean;
  links: Array<{
    link_id: string;
    link_kind: string;
    model_version_id: string | null;
    variable_code: string | null;
    measurement_id: string | null;
    claim_id: string | null;
    relation: string;
    note?: string | null;
  }>;
  clinical_use_authorized: boolean;
}

export interface Gse134986RiReportEntry {
  stage: string;
  title: string;
  filename: string;
  focus: string;
  available: boolean;
  file_sha256: string | null;
  size_bytes?: number;
  integration_release?: string | null;
  schema?: string | null;
  calibration_gate: {
    status: string;
    eligible_for_parameter_calibration?: boolean;
    reason?: string;
    [key: string]: unknown;
  };
  highlights: Record<string, unknown>;
}

export interface Gse134986ModeComparisonContrast {
  contrast_id: string;
  significant_baseline_count?: number;
  significant_comparison_count?: number;
  significant_jaccard?: number;
  spearman_log2fc?: number;
  max_abs_log2fc_delta?: number;
  [key: string]: unknown;
}

export interface Gse134986RiReportsPayload {
  schema: string;
  study: string;
  bundle: {
    filename: string;
    present: boolean;
    sha256: string | null;
    expected_frozen_sha256: string;
    frozen_integrity_verified: boolean;
  };
  available_report_count: number;
  total_report_count: number;
  ri_reports: Gse134986RiReportEntry[];
  mode_comparison: {
    filename: string;
    file_sha256: string;
    baseline_mode: string;
    comparison_mode: string;
    baseline_software_versions?: Record<string, string>;
    comparison_software_versions?: Record<string, string>;
    fdr_threshold?: number;
    all_contrasts_compared?: boolean;
    contrasts_compared_count?: number;
    min_spearman_rho?: number;
    min_significant_jaccard?: number;
    max_abs_log2fc_delta_across_contrasts?: number;
    contrasts?: Gse134986ModeComparisonContrast[];
  } | null;
  research_dossier: Record<string, unknown> | null;
  epistemic_boundaries: {
    clinical_use_authorized: boolean;
    parameter_calibration_authorized: boolean;
    calibration_gate: {
      status: string;
      eligible_for_parameter_calibration: boolean;
      reason: string;
    };
    model_system_boundary: string;
  };
}

export interface Gse134986RiReportDetailPayload {
  stage: string;
  filename: string;
  file_sha256: string;
  size_bytes: number;
  clinical_use_authorized: boolean;
  parameter_calibration_authorized: boolean;
  payload: Record<string, unknown>;
}

export interface ResearchStudyItem {
  study_id: string;
  title: string;
  study_type: string;
  study_status: string;
  species: string | null;
  protocol_version: string | null;
  ethics_status: string | null;
  dataset_id: string | null;
}

export interface EvidenceSourceItem {
  source_id: string;
  source_type: string;
  title: string;
  authors: string[];
  publication_year: number | null;
  doi: string | null;
  pmid: string | null;
  isbn: string | null;
  url: string | null;
}

export interface EvidenceClaimItem {
  claim_id: string;
  statement: string;
  claim_type: string;
  evidence_level: string;
  claim_status: string;
  source_id: string;
  supersedes_claim_id: string | null;
  study_id: string | null;
  mechanism_code: string | null;
  domain_id: string | null;
  species: string | null;
  tissue_or_context: string | null;
  outcome: string | null;
  limitations: string | null;
}

export interface BiologicalNetworkNodeItem {
  node_id: string;
  label: string;
  node_type: string;
  organism_code: string | null;
  taxon_id: string | null;
  identifiers: Record<string, unknown>;
  domain_codes: string[];
  description: string | null;
  synthetic: boolean;
  created_by: string;
  created_at: string;
}

export interface BiologicalNetworkEdgeItem {
  edge_id: string;
  source_node_id: string;
  target_node_id: string;
  relation_type: string;
  directed: boolean;
  effect_polarity: string;
  evidence_class: string;
  causal_status: string;
  confidence: number;
  source_type: string;
  source_reference: string;
  evidence_note: string | null;
  context: Record<string, unknown>;
  created_by: string;
  created_at: string;
}

export interface BiologicalNetworkGraphPayload {
  nodes: BiologicalNetworkNodeItem[];
  edges: BiologicalNetworkEdgeItem[];
  interpretation: string;
}

export interface SynthesisBenchmarkItem {
  benchmark_id: string;
  benchmark_status: string;
  method_version: string;
  parameters: Record<string, unknown>;
  software_versions: Record<string, string>;
  benchmark_digest: string;
  benchmark_digest_valid: boolean;
  created_by: string;
  created_at: string;
  immutable: boolean;
  synthetic_only: boolean;
  clinical_use_authorized: boolean;
  production_pooling_authorized: boolean;
  result: Record<string, unknown>;
}

export interface RReferenceScriptStatusItem {
  script_id: string;
  title: string;
  relative_path: string;
  script_exists: boolean;
  category: string;
  env_key: string;
  rscript_available: boolean;
  r_version: string | null;
  required_packages: Record<string, string>;
  installed_packages: Record<string, string>;
  missing_packages: string[];
  version_mismatches: string[];
  status: string;
  note: string;
}

export interface RReferenceChecksPayload {
  schema: string;
  summary: {
    total_scripts: number;
    ready_or_verified: number;
    blocked_missing_packages: number;
    r_unavailable: number;
  };
  environments: Record<
    string,
    {
      available: boolean;
      path: string | null;
      r_version: string | null;
      packages: Record<string, string>;
      error: string | null;
    }
  >;
  scripts: RReferenceScriptStatusItem[];
  v437_external_reference_status: Record<string, unknown> | null;
  synthetic_only: boolean;
  clinical_use_authorized: boolean;
  production_pooling_authorized: boolean;
}

