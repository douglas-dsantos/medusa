import { useEffect, useState, type FormEvent } from "react";
import type { MedusaApiClient } from "../../api/client";
import type {
  InterventionCatalogPayload,
  Marco6RunRecord,
  OrganAtlasEntry,
} from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { EpistemicBadge } from "../EpistemicBadge";

export function InterventionsPanel({
  client,
  canWrite,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  canWrite: boolean;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [catalog, setCatalog] = useState<InterventionCatalogPayload | null>(null);
  const [organs, setOrgans] = useState<OrganAtlasEntry[]>([]);
  const [runs, setRuns] = useState<Marco6RunRecord[]>([]);
  const [activeRun, setActiveRun] = useState<Marco6RunRecord | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Builder state
  const [hypothesisCode, setHypothesisCode] = useState("HYP-UI-MET-01");
  const [title, setTitle] = useState("Exploratory mTOR/autophagy modulation screening hypothesis");
  const [question, setQuestion] = useState(
    "Evaluate mechanistic pleiotropy and organ spillover bounds prior to external validation.",
  );
  const [estimand, setEstimand] = useState("autophagy flux marker shift and systemic compensatory load");
  const [modalityCode, setModalityCode] = useState("metabolic_nutrient_modulation");
  const [targetOrganIds, setTargetOrganIds] = useState<string[]>(["ORG-LIVER"]);
  const [offTargetOrganIds, setOffTargetOrganIds] = useState<string[]>(["ORG-IMMUNE"]);
  const [selectivityIndex, setSelectivityIndex] = useState(3.2);
  const [rationale, setRationale] = useState(
    "Hypothesized differential pathway sensitivity with systemic metabolic-immune coupling monitoring.",
  );
  const [counterfactualModel, setCounterfactualModel] = useState("autophagy_flux");
  const [includeMandatoryRisks, setIncludeMandatoryRisks] = useState(true);
  const [includeNegativeEvidence, setIncludeNegativeEvidence] = useState(true);
  const [forbiddenClaimTest, setForbiddenClaimTest] = useState("");
  const [submitBusy, setSubmitBusy] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact } = useArtifactAction(onOpenArtifact);

  const loadData = async () => {
    const [cat, atlas, rList] = await Promise.all([
      client.getInterventionsCatalog(),
      client.getOrgansAtlas(),
      client.listMarco6Runs(),
    ]);
    setCatalog(cat);
    setOrgans(atlas.organs);
    if (atlas.organs.length > 0 && !atlas.organs.some((o) => targetOrganIds.includes(o.organ_id))) {
      setTargetOrganIds([atlas.organs[0].organ_id]);
    }
    setRuns(rList.items.filter((r) => r.module_code === "intervention_hypothesis_registry"));
  };

  useEffect(() => {
    let active = true;
    setLoadError(null);
    loadData().catch((err) => {
      if (active) setLoadError(err instanceof Error ? err.message : "Failed to load Etapa 13 catalog.");
    });
    return () => {
      active = false;
    };
  }, [client]);

  const selectedModality = catalog?.modalities.find((m) => m.modality_code === modalityCode);

  const handleSubmit = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!selectedModality) return;
    setSubmitError(null);
    setSubmitBusy(true);
    try {
      const mandatorySet = new Set<string>(selectedModality.mandatory_risk_codes);
      for (const risk of catalog?.safety_risk_domains ?? []) {
        if (risk.default_mandatory) mandatorySet.add(risk.risk_code);
      }
      if (targetOrganIds.includes("ORG-HEART") || offTargetOrganIds.includes("ORG-HEART")) {
        mandatorySet.add("arrhythmogenesis");
      }
      if (
        targetOrganIds.some((id) =>
          ["ORG-LUNGS", "ORG-KIDNEYS", "ORG-LIVER", "ORG-BRAIN"].includes(id),
        )
      ) {
        mandatorySet.add("impaired_barrier_or_vascular_integration");
      }
      const riskCodes = includeMandatoryRisks ? Array.from(mandatorySet).sort() : [];
      const context = {
        species: "Homo sapiens",
        tissue: "multicellular_research_model",
        cell_type: "mixed",
        model_system: "in_silico_hypothesis",
        condition: "exploratory_counterfactual",
      };
      const payload = {
        hypothesis_code: hypothesisCode,
        title,
        scientific_question: question,
        estimand_or_target_outcome: estimand,
        modality_code: modalityCode,
        intended_use: "research_exploration",
        context,
        target_mechanism_codes: selectedModality.primary_mechanism_codes.slice(0, 2),
        target_organ_ids: targetOrganIds.length ? targetOrganIds : ["ORG-LIVER"],
        target_domain_ids: ["DOM-002", "DOM-009"],
        off_target_organ_ids: offTargetOrganIds,
        off_target_domain_ids: [],
        selectivity_hypothesis: {
          expected_selectivity_rationale: rationale,
          selectivity_index_assumption: selectivityIndex,
          pleiotropy_concerns: selectedModality.expected_pleiotropy_axes,
          compensatory_feedback_routes: ["HPA/autonomic stress counter-regulation"],
          cell_identity_safeguard_assessed: true,
          durability_follow_up_planned: true,
        },
        safety_risk_assessments: riskCodes.map((code) => ({
          risk_code: code,
          severity: "moderate" as const,
          mitigation_or_monitoring: "Mandatory longitudinal biomarker and pathology guardrails.",
          evidence_basis: "mechanistic_literature_prior",
        })),
        negative_and_contradictory_evidence: includeNegativeEvidence
          ? [
              {
                source_id: "LIT-CONTRA-01",
                summary:
                  selectedModality.known_negative_evidence_warnings[0] ??
                  "Context-dependent null or adverse metabolic tradeoff reported in literature.",
                context_match: "analogous_species_or_tissue" as const,
                resolution_status: "unresolved" as const,
              },
            ]
          : [],
        evidence_records: includeMandatoryRisks
          ? [
              {
                source_id: "UI-HYP-PRIOR-01",
                evidence_kind: "perturbation" as const,
                context,
                assay_or_design: "Exploratory counterfactual sensitivity & selectivity prior",
                result_summary: "Directional mechanism hypothesis documented prior to Layer 4 experimental testing.",
                limitations: "Exploratory in-silico hypothesis only; awaiting independent protein/functional validation.",
                independent: false,
              },
            ]
          : [],
        physiology_or_cellular_model_code: counterfactualModel || null,
        counterfactual_parameter_multipliers: {},
        counterfactual_input_multipliers: {},
        duration: 10,
        dt: 0.05,
        claims: forbiddenClaimTest.trim() ? [forbiddenClaimTest.trim()] : [],
      };
      const created = await client.runInterventionHypothesis(payload);
      setActiveRun(created);
      await loadData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Hypothesis submission failed.");
    } finally {
      setSubmitBusy(false);
    }
  };

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  const displayed = activeRun ?? runs[0] ?? null;
  const layer1 = displayed?.result?.layers?.layer_1_hypothesis_scope_and_selectivity_map;
  const layer3 = displayed?.result?.layers?.layer_3_safety_selectivity_and_negative_evidence;
  const layer4 = displayed?.result?.layers?.layer_4_governance_and_fair;

  return (
    <section aria-labelledby="interventions-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="interventions-heading">Etapa 13 — Intervention Hypotheses &amp; Safety Matrix</h1>
          <p>
            Exploratory intervention hypothesis modeling with mandatory selectivity disclosure, 11 systemic risk
            domains (<span className="mono">docs/07</span>), coupled organ spillover detection, and negative-evidence
            tracking.
          </p>
        </div>
        <EpistemicBadge level="hypothesis" customLabel="Speculative Research Only" />
      </div>

      {actionError && (
        <div className="alert alert--danger" role="alert">
          {actionError}
        </div>
      )}

      {catalog && (
        <div className="alert alert--danger">
          <strong>Hard Authorizations:</strong> therapeutic_recommendation_authorized=
          <span className="mono">{String(catalog.therapeutic_recommendation_authorized)}</span> &middot;
          rejuvenation_claim_authorized=
          <span className="mono">{String(catalog.rejuvenation_claim_authorized)}</span> &middot; clinical_use_authorized=
          <span className="mono">{String(catalog.clinical_use_authorized)}</span>.
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Submit Intervention Hypothesis</h2>
            <EpistemicBadge level="hypothesis" />
          </div>

          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="hyp-code">Hypothesis Code</label>
                <input
                  id="hyp-code"
                  value={hypothesisCode}
                  onChange={(e) => setHypothesisCode(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="hyp-modality">Modality ({catalog?.modalities.length ?? 6} classes)</label>
                <select
                  id="hyp-modality"
                  value={modalityCode}
                  onChange={(e) => setModalityCode(e.target.value)}
                >
                  {(catalog?.modalities ?? []).map((m) => (
                    <option key={m.modality_code} value={m.modality_code}>
                      {m.title}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="field">
              <label htmlFor="hyp-title">Hypothesis Title</label>
              <input id="hyp-title" value={title} onChange={(e) => setTitle(e.target.value)} required />
            </div>

            <div className="form-grid">
              <div className="field">
                <label htmlFor="hyp-target-organ">Primary Target Organ</label>
                <select
                  id="hyp-target-organ"
                  value={targetOrganIds[0] ?? "ORG-LIVER"}
                  onChange={(e) => setTargetOrganIds([e.target.value])}
                >
                  {organs.map((o) => (
                    <option key={o.organ_id} value={o.organ_id}>
                      {o.name} ({o.organ_id})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="hyp-off-organ">Explicit Off-Target Organ Monitor</label>
                <select
                  id="hyp-off-organ"
                  value={offTargetOrganIds[0] ?? "ORG-IMMUNE"}
                  onChange={(e) => setOffTargetOrganIds([e.target.value])}
                >
                  {organs.map((o) => (
                    <option key={o.organ_id} value={o.organ_id}>
                      {o.name} ({o.organ_id})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="form-grid">
              <div className="field">
                <label htmlFor="hyp-sel-idx">Selectivity Index Assumption (prior only)</label>
                <input
                  id="hyp-sel-idx"
                  type="number"
                  min={0}
                  max={100}
                  step="0.1"
                  value={selectivityIndex}
                  onChange={(e) => setSelectivityIndex(Number(e.target.value))}
                />
              </div>
              <div className="field">
                <label htmlFor="hyp-cf-model">Counterfactual Simulator Module (optional)</label>
                <select
                  id="hyp-cf-model"
                  value={counterfactualModel}
                  onChange={(e) => setCounterfactualModel(e.target.value)}
                >
                  <option value="">None (Hypothesis Structure Only)</option>
                  <option value="autophagy_flux">autophagy_flux (Cellular Autophagy)</option>
                  <option value="dna_repair_ddr">dna_repair_ddr (DNA Damage &amp; Repair)</option>
                  <option value="epigenetic_remodeling">epigenetic_remodeling (Epigenetic State)</option>
                  <option value="stem_cell_dynamics">stem_cell_dynamics (Stem Cell Niche)</option>
                  <option value="tissue_microenvironment">tissue_microenvironment (Tissue &amp; ECM)</option>
                </select>
              </div>
            </div>

            <div className="field">
              <label htmlFor="hyp-question">Scientific Question &amp; Estimand</label>
              <textarea
                id="hyp-question"
                rows={2}
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="hyp-rationale">Selectivity Rationale</label>
              <textarea
                id="hyp-rationale"
                rows={2}
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
              />
            </div>

            <div className="field">
              <label htmlFor="hyp-estimand">Target Estimand</label>
              <input id="hyp-estimand" value={estimand} onChange={(e) => setEstimand(e.target.value)} />
            </div>

            <label className="check-row">
              <input
                type="checkbox"
                checked={includeMandatoryRisks}
                onChange={(e) => setIncludeMandatoryRisks(e.target.checked)}
              />
              Populate all mandatory safety risks &amp; baseline exploratory evidence record (uncheck to test blockers)
            </label>

            <label className="check-row">
              <input
                type="checkbox"
                checked={includeNegativeEvidence}
                onChange={(e) => setIncludeNegativeEvidence(e.target.checked)}
              />
              Document known negative / contradictory literature evidence
            </label>

            <div className="field">
              <label htmlFor="hyp-claim-test">Optional Claim String (test forbidden phrase blocking, e.g. &quot;biological rejuvenation&quot;)</label>
              <input
                id="hyp-claim-test"
                placeholder="Leave blank for neutral exploratory scope"
                value={forbiddenClaimTest}
                onChange={(e) => setForbiddenClaimTest(e.target.value)}
              />
            </div>

            {submitError && <div className="alert alert--danger">{submitError}</div>}
            <div>
              <button type="submit" className="btn btn--primary" disabled={!canWrite || submitBusy}>
                {submitBusy ? "Evaluating Hypothesis..." : "Evaluate & Record Hypothesis"}
              </button>
            </div>
          </form>
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
          <div className="card__header" style={{ marginBottom: 0 }}>
            <h2 className="card__title">Safety Domains ({catalog?.safety_risk_domains.length ?? 11}) &amp; Past Runs</h2>
            <EpistemicBadge level="governance" customLabel={`${runs.length} Persisted`} />
          </div>

          <div className="table-wrap" style={{ maxHeight: 210, overflowY: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Risk Code</th>
                  <th>Domain</th>
                  <th>Mandatory</th>
                </tr>
              </thead>
              <tbody>
                {(catalog?.safety_risk_domains ?? []).map((r) => (
                  <tr key={r.risk_code}>
                    <td className="mono">{r.risk_code}</td>
                    <td>{r.title}</td>
                    <td className="mono">{String(r.default_mandatory)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {runs.length > 0 && (
            <div className="table-wrap" style={{ maxHeight: 200, overflowY: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run ID</th>
                    <th>Hypothesis</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.run_id}>
                      <td className="mono">{r.run_id}</td>
                      <td className="mono">{r.result.hypothesis_code ?? "-"}</td>
                      <td className="mono">
                        {r.result.layers?.layer_3_safety_selectivity_and_negative_evidence?.status ?? "-"}
                      </td>
                      <td>
                        <button type="button" className="btn btn--sm" onClick={() => setActiveRun(r)}>
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {displayed && layer3 && layer4 && (
        <div className={`card ${layer3.status === "blocked" ? "card--blocked" : ""}`}>
          <div className="card__header">
            <h2 className="card__title">
              Adjudicated Hypothesis — <span className="mono">{displayed.run_id}</span>
            </h2>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <EpistemicBadge level="governance" customLabel={`Layer 3: ${layer3.status}`} />
              <EpistemicBadge level="governance" customLabel={`Calibration: ${layer4.calibration_gate.status}`} />
            </div>
          </div>

          {layer3.blockers.length > 0 && (
            <div className="alert alert--danger" style={{ marginBottom: 10 }}>
              <strong>Safety / Governance Blockers:</strong> {layer3.blockers.join(", ")}
            </div>
          )}

          {layer3.warnings.length > 0 && (
            <div className="alert alert--warning" style={{ marginBottom: 10 }}>
              <strong>Warnings:</strong> {layer3.warnings.join(", ")}
            </div>
          )}

          <div className="grid-2">
            <div>
              <strong>Coupled Spillover Organs To Monitor:</strong>
              <div className="chip-list" style={{ marginTop: 6 }}>
                {(layer1?.coupled_spillover_organs_to_monitor ?? []).map((o) => (
                  <span key={o} className="chip mono">
                    {o}
                  </span>
                ))}
              </div>
            </div>
            <div style={{ display: "flex", gap: "8px", alignItems: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `intv-prov-${displayed.run_id}`}
                onClick={() =>
                  inspectJsonArtifact(
                    `intv-prov-${displayed.run_id}`,
                    `PROV-O JSON-LD — ${displayed.run_id}`,
                    `${displayed.run_id}.prov.jsonld`,
                    () => client.requestJson<unknown>(layer4.fair_exports.prov_jsonld),
                  )
                }
              >
                PROV-O (JSON-LD)
              </button>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `intv-crate-${displayed.run_id}`}
                onClick={() =>
                  inspectJsonArtifact(
                    `intv-crate-${displayed.run_id}`,
                    `RO-Crate 1.1 — ${displayed.run_id}`,
                    `${displayed.run_id}.ro-crate.json`,
                    () => client.requestJson<unknown>(layer4.fair_exports.ro_crate),
                  )
                }
              >
                RO-Crate 1.1
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
