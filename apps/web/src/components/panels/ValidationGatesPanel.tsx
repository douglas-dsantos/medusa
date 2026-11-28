import { useEffect, useState, type FormEvent } from "react";
import type { MedusaApiClient } from "../../api/client";
import type {
  InterventionCatalogPayload,
  Marco6RunRecord,
  ValidationProtocolItem,
  ValidationRunItem,
} from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { EpistemicBadge } from "../EpistemicBadge";

export function ValidationGatesPanel({
  client,
  canWrite,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  canWrite: boolean;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [catalog, setCatalog] = useState<InterventionCatalogPayload | null>(null);
  const [gateRuns, setGateRuns] = useState<Marco6RunRecord[]>([]);
  const [interventionRuns, setInterventionRuns] = useState<Marco6RunRecord[]>([]);
  const [protocols, setProtocols] = useState<ValidationProtocolItem[]>([]);
  const [valRuns, setValRuns] = useState<ValidationRunItem[]>([]);
  const [selectedRun, setSelectedRun] = useState<Marco6RunRecord | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Evaluation form state
  const [subjectLabel, setSubjectLabel] = useState("UI Validation Adjudication — Marco 6");
  const [objective, setObjective] = useState(
    "Verify internal anti-leakage (Layer 3), orthogonal biological assays (Layer 4), and G0-G5 gates.",
  );
  const [modelVersionId, setModelVersionId] = useState("MEDUSA-CELL-AUTOPHAGY-1.0.0");
  const [knownModelVersionIds, setKnownModelVersionIds] = useState<string[]>([
    "MEDUSA-CELL-AUTOPHAGY-1.0.0",
    "MEDUSA-INTV-HYPOTHESIS-1.0.0",
    "MOD-TISSUE-MICROENV-M5",
  ]);
  const [linkedInterventionId, setLinkedInterventionId] = useState("");
  const [splitUnit, setSplitUnit] = useState<"participant" | "study_or_institution" | "row_or_sample_only" | "none">("participant");
  const [syntheticSource, setSyntheticSource] = useState(true);
  const [externalDistinct, setExternalDistinct] = useState(false);
  const [orthogonalType, setOrthogonalType] = useState<
    "protein_abundance_or_activity" | "physiological_functional_assay" | "mrna_only_proxy"
  >("mrna_only_proxy");
  const [independentCohorts, setIndependentCohorts] = useState(0);
  const [submitBusy, setSubmitBusy] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact, inspectTextArtifact } = useArtifactAction(onOpenArtifact);

  const loadData = async () => {
    const [cat, m6, vProt, vRuns, cellMods, physMods] = await Promise.all([
      client.getInterventionsCatalog(),
      client.listMarco6Runs(),
      client.listValidationProtocols(),
      client.listValidationRuns(),
      client.listCellularModules(),
      client.listPhysiologyModules(),
    ]);
    setCatalog(cat);
    setGateRuns(m6.items.filter((r) => r.module_code === "validation_layers_3_4_gate"));
    const intv = m6.items.filter((r) => r.module_code === "intervention_hypothesis_registry");
    setInterventionRuns(intv);
    if (!linkedInterventionId && intv.length > 0) {
      const preferred =
        intv.find(
          (r) => r.result?.layers?.layer_3_safety_selectivity_and_negative_evidence?.status !== "blocked",
        ) ?? intv[0];
      setLinkedInterventionId(preferred.run_id);
    }
    const discoveredModels = Array.from(
      new Set([
        "MEDUSA-INTV-HYPOTHESIS-1.0.0",
        ...cellMods.modules.map((m) => m.model_version_id),
        ...physMods.modules.map((m) => m.model_version_id),
      ]),
    );
    if (discoveredModels.length > 0) {
      setKnownModelVersionIds(discoveredModels);
    }
    setProtocols(vProt.items);
    setValRuns(vRuns.items);
  };

  useEffect(() => {
    let active = true;
    setLoadError(null);
    loadData().catch((err) => {
      if (active) setLoadError(err instanceof Error ? err.message : "Failed to load Validation Gates workspace.");
    });
    return () => {
      active = false;
    };
  }, [client]);

  const handleEvaluate = async (ev: FormEvent) => {
    ev.preventDefault();
    setSubmitError(null);
    setSubmitBusy(true);
    try {
      const ctx = {
        species: "Homo sapiens",
        tissue: "primary_skeletal_muscle",
        cell_type: "myofiber",
        model_system: "cohort_biopsy",
        condition: "exploratory_validation",
      };
      const out = await client.evaluateValidationLayers34({
        subject_label: subjectLabel,
        objective,
        intended_use: "research_exploration",
        model_version_id: modelVersionId.trim(),
        intervention_run_id: linkedInterventionId || null,
        layer1_2_internal_verified: true,
        layer3_internal_checks: {
          split_unit: splitUnit,
          repeated_measures_present: true,
          preprocessing_fitted_on_training_only: true,
          external_dataset_distinct_from_training: externalDistinct,
          calibration_assessed: true,
          residual_and_failure_modes_documented: true,
          out_of_distribution_bounds_declared: true,
          synthetic_only_source: syntheticSource,
          notes: "Submitted from MEDUSA Web UI Etapa 14 workbench.",
        },
        layer4_external_biological: {
          target_context: ctx,
          protein_or_functional_assays: [
            {
              assay_id: "UI-ORTHO-01",
              readout_type: orthogonalType,
              context: ctx,
              expected_direction: "increase",
              observed_direction: "increase",
              effect_size_reported: 0.42,
              sample_size: 24,
              independent_cohort_or_lab: independentCohorts > 0,
              negative_or_contradictory: false,
              limitations: "Single panel exploratory bench check.",
            },
          ],
          independent_external_cohorts_count: independentCohorts,
          independent_labs_count: independentCohorts > 0 ? 1 : 0,
          cross_species_or_platform_compatibility_assessed: true,
          subgroup_fairness_or_heterogeneity_assessed: true,
        },
        g5_utility_safety: {
          benefit_risk_dossier_present: false,
          clinical_certification_authorized: false,
        },
        evidence_records: [
          {
            source_id: "UI-EV-01",
            evidence_kind: independentCohorts > 0 ? "independent_validation" : "observational",
            context: ctx,
            assay_or_design: "Orthogonal protein/functional assay",
            result_summary: "Direction consistent under research-only evaluation.",
            limitations: "Not clinically validated.",
            independent: independentCohorts > 0,
          },
        ],
        claims: [],
      });
      setSelectedRun(out);
      await loadData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Validation Layers 3-4 evaluation failed.");
    } finally {
      setSubmitBusy(false);
    }
  };

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  const displayed = selectedRun ?? gateRuns[0] ?? null;
  const gates = displayed?.result?.promotion_gates;
  const calGate = displayed?.result?.calibration_gate;
  const fairExports = displayed?.result?.governance_and_fair?.fair_exports;

  return (
    <section aria-labelledby="validation-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="validation-heading">Etapa 14 — Validation Layers 3–4 &amp; Promotion Gates (G0–G5)</h1>
          <p>
            Strict separation between predictive internal validation (Layer 3 / anti-leakage) and external orthogonal
            protein/functional replication (Layer 4). Gate <span className="mono">G5</span> stays permanently blocked.
          </p>
        </div>
        <EpistemicBadge level="governance" customLabel="G0–G5 Adjudication" />
      </div>

      {actionError && (
        <div className="alert alert--danger" role="alert">
          {actionError}
        </div>
      )}

      {catalog && (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Four Validation Layers &amp; Permanent G5 Lock</h2>
            <EpistemicBadge level="governance" customLabel="ANVISA RDC 657/2022" />
          </div>
          <div className="grid-2">
            {catalog.validation_layers.map((layer) => (
              <div
                key={layer.layer_id}
                style={{
                  border: "1px solid #cbd5e1",
                  borderRadius: 8,
                  padding: 12,
                  background: "#f8fafc",
                }}
              >
                <div style={{ fontWeight: 700, fontSize: "0.9rem" }}>{layer.title}</div>
                <div style={{ fontSize: "0.82rem", color: "#334155", marginTop: 4 }}>
                  {layer.requirement}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Execute Layers 3–4 Adjudication</h2>
            <EpistemicBadge level="derived" customLabel="POST /biology/validation-layers/evaluate" />
          </div>
          <form onSubmit={handleEvaluate} style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="val-subject">Subject Label</label>
                <input id="val-subject" value={subjectLabel} onChange={(e) => setSubjectLabel(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="val-mv">Target Model Version ID</label>
                <input
                  id="val-mv"
                  list="medusa-model-versions"
                  value={modelVersionId}
                  onChange={(e) => setModelVersionId(e.target.value)}
                  required
                />
                <datalist id="medusa-model-versions">
                  {knownModelVersionIds.map((mv) => (
                    <option key={mv} value={mv} />
                  ))}
                </datalist>
              </div>
            </div>

            <div className="field">
              <label htmlFor="val-objective">Objective</label>
              <input id="val-objective" value={objective} onChange={(e) => setObjective(e.target.value)} required />
            </div>

            <div className="form-grid">
              <div className="field">
                <label htmlFor="val-intv">Linked Intervention Run (optional)</label>
                <select
                  id="val-intv"
                  value={linkedInterventionId}
                  onChange={(e) => setLinkedInterventionId(e.target.value)}
                >
                  <option value="">None</option>
                  {interventionRuns.map((ir) => (
                    <option key={ir.run_id} value={ir.run_id}>
                      {ir.run_id} ({ir.result.hypothesis_code ?? "hyp"})
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="val-split">Layer 3 Split Unit (Anti-Leakage)</label>
                <select
                  id="val-split"
                  value={splitUnit}
                  onChange={(e) => setSplitUnit(e.target.value as typeof splitUnit)}
                >
                  <option value="participant">participant (leakage-safe)</option>
                  <option value="study_or_institution">study_or_institution (leakage-safe)</option>
                  <option value="row_or_sample_only">row_or_sample_only (blocks when repeated)</option>
                  <option value="none">none (undeclared — blocks G3)</option>
                </select>
              </div>
            </div>

            <div className="form-grid">
              <div className="field">
                <label htmlFor="val-ortho">Layer 4 Assay Readout Type</label>
                <select
                  id="val-ortho"
                  value={orthogonalType}
                  onChange={(e) => setOrthogonalType(e.target.value as typeof orthogonalType)}
                >
                  <option value="mrna_only_proxy">mrna_only_proxy (insufficient for G4!)</option>
                  <option value="protein_abundance_or_activity">protein_abundance_or_activity (orthogonal)</option>
                  <option value="physiological_functional_assay">physiological_functional_assay (orthogonal)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="val-cohorts">Independent External Cohorts</label>
                <input
                  id="val-cohorts"
                  type="number"
                  min={0}
                  max={20}
                  value={independentCohorts}
                  onChange={(e) => setIndependentCohorts(Number(e.target.value))}
                />
              </div>
            </div>

            <label className="check-row">
              <input
                type="checkbox"
                checked={syntheticSource}
                onChange={(e) => setSyntheticSource(e.target.checked)}
              />
              synthetic_only_source=true (synthetic simulations can never pass Layer 4 / G4)
            </label>

            <label className="check-row">
              <input
                type="checkbox"
                checked={externalDistinct}
                onChange={(e) => setExternalDistinct(e.target.checked)}
              />
              External dataset strictly distinct from training partition
            </label>

            {submitError && <div className="alert alert--danger">{submitError}</div>}
            <div>
              <button type="submit" className="btn btn--primary" disabled={!canWrite || submitBusy}>
                {submitBusy ? "Evaluating G0–G5..." : "Evaluate Layers 3–4 & Promotion Gates"}
              </button>
            </div>
          </form>
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
          <div className="card__header" style={{ marginBottom: 0 }}>
            <h2 className="card__title">Validation Lab &amp; Adjudicated Runs</h2>
            <span className="mono chip">
              {protocols.length} protocols &middot; {valRuns.length} runs &middot; {gateRuns.length} G0–G5
            </span>
          </div>

          {gateRuns.length === 0 ? (
            <p style={{ fontSize: "0.86rem", color: "#475569" }}>
              No Etapa 14 adjudications submitted yet. Submit an evaluation to inspect live G0–G5 gate blockers.
            </p>
          ) : (
            <div className="table-wrap" style={{ maxHeight: 220, overflowY: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run ID</th>
                    <th>Status</th>
                    <th>Strength</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {gateRuns.map((gr) => (
                    <tr key={gr.run_id}>
                      <td className="mono">{gr.run_id}</td>
                      <td className="mono">{gr.result.calibration_gate?.status ?? "-"}</td>
                      <td className="mono">{gr.result.evidence_strength ?? "-"}</td>
                      <td>
                        <button type="button" className="btn btn--sm" onClick={() => setSelectedRun(gr)}>
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {valRuns.length > 0 && (
            <div className="table-wrap" style={{ maxHeight: 160, overflowY: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Validation Run</th>
                    <th>Status</th>
                    <th>Leakage</th>
                  </tr>
                </thead>
                <tbody>
                  {valRuns.map((vr) => (
                    <tr key={vr.validation_run_id}>
                      <td className="mono">{vr.validation_run_id}</td>
                      <td className="mono">{vr.run_status}</td>
                      <td className="mono">{vr.leakage_report?.overall_status ?? "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {displayed && gates && (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">
              Promotion Gate Matrix (G0–G5) — <span className="mono">{displayed.run_id}</span>
            </h2>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <EpistemicBadge
                level="governance"
                customLabel={`G0–G4: ${calGate?.g0_through_g4_passed ? "Passed (Research Only)" : "Blocked"}`}
              />
              <EpistemicBadge level="governance" customLabel={`G5: ${calGate?.g5_status ?? "blocked"}`} />
            </div>
          </div>

          {calGate?.regulatory_boundary && (
            <div className="alert alert--danger" style={{ marginBottom: 12 }}>
              <strong>Regulatory Boundary:</strong> {calGate.regulatory_boundary}
            </div>
          )}

          <div className="grid-3">
            {["G0", "G1", "G2", "G3", "G4", "G5"].map((gateKey) => {
              const g = gates[gateKey];
              if (!g) return null;
              return (
                <div key={gateKey} className={`gate-card gate-card--${g.status}`} data-testid={`gate-${gateKey}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong className="mono">{gateKey}: {g.name}</strong>
                    <span className={`gate-status gate-status--${g.status}`}>{g.status}</span>
                  </div>
                  {g.blockers.length === 0 ? (
                    <div style={{ fontSize: "0.8rem", color: "#065f46" }}>All criteria satisfied.</div>
                  ) : (
                    <ul style={{ margin: 0, paddingLeft: 18, fontSize: "0.78rem", color: "#991b1b" }}>
                      {g.blockers.map((b) => (
                        <li key={b} className="mono">
                          {b}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>

          {fairExports && (
            <div style={{ marginTop: 14, display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `val-lin-${displayed.run_id}`}
                onClick={() =>
                  inspectJsonArtifact(
                    `val-lin-${displayed.run_id}`,
                    `Data Core Lineage — ${displayed.run_id}`,
                    `${displayed.run_id}.lineage.json`,
                    () => client.getMarco6RunLineage(displayed.run_id),
                  )
                }
              >
                Inspect Data Core Lineage
              </button>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `val-prov-${displayed.run_id}`}
                onClick={() =>
                  inspectJsonArtifact(
                    `val-prov-${displayed.run_id}`,
                    `PROV-O JSON-LD — ${displayed.run_id}`,
                    `${displayed.run_id}.prov.jsonld`,
                    () => client.requestJson<unknown>(fairExports.prov_jsonld),
                  )
                }
              >
                PROV-O (JSON-LD)
              </button>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `val-ttl-${displayed.run_id}`}
                onClick={() =>
                  inspectTextArtifact(
                    `val-ttl-${displayed.run_id}`,
                    `PROV-O Turtle — ${displayed.run_id}`,
                    `${displayed.run_id}.prov.ttl`,
                    () => client.requestText(fairExports.prov_turtle),
                  )
                }
              >
                PROV-O (Turtle)
              </button>
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === `val-crate-${displayed.run_id}`}
                onClick={() =>
                  inspectJsonArtifact(
                    `val-crate-${displayed.run_id}`,
                    `RO-Crate 1.1 — ${displayed.run_id}`,
                    `${displayed.run_id}.ro-crate.json`,
                    () => client.requestJson<unknown>(fairExports.ro_crate),
                  )
                }
              >
                RO-Crate 1.1
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
