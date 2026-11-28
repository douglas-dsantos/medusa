import { useEffect, useState, type FormEvent } from "react";
import type { MedusaApiClient } from "../../api/client";
import type { DomainStateEvalResponse, OrganAtlasEntry, OrganAtlasPayload } from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { AuthenticatedImage } from "../AuthenticatedImage";
import { EpistemicBadge } from "../EpistemicBadge";

export function OrganAtlasPanel({
  client,
  canWrite,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  canWrite: boolean;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [atlas, setAtlas] = useState<OrganAtlasPayload | null>(null);
  const [selectedOrganId, setSelectedOrganId] = useState<string>("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact } = useArtifactAction(onOpenArtifact);

  const [observedInputs, setObservedInputs] = useState<Record<string, string>>({ F: "", S: "", H: "" });
  const [simulatedInputs, setSimulatedInputs] = useState<Record<string, string>>({ M: "0.62", ECM: "0.41" });
  const [longitudinal, setLongitudinal] = useState(false);
  const [testForbiddenAgeClaim, setTestForbiddenAgeClaim] = useState(false);
  const [evalBusy, setEvalBusy] = useState(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [evalResult, setEvalResult] = useState<DomainStateEvalResponse | null>(null);

  useEffect(() => {
    let active = true;
    setLoadError(null);
    client
      .getOrgansAtlas()
      .then((data) => {
        if (!active) return;
        setAtlas(data);
        if (data.organs.length && !selectedOrganId) {
          setSelectedOrganId(data.organs[0].organ_id);
        }
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err instanceof Error ? err.message : "Failed to load 8-Organ Atlas.");
      });
    return () => {
      active = false;
    };
  }, [client]);

  const selectedOrgan: OrganAtlasEntry | undefined =
    atlas?.organs.find((o) => o.organ_id === selectedOrganId) ?? atlas?.organs[0];

  const handleEvaluateDomainState = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!selectedOrgan) return;
    setEvalError(null);
    setEvalBusy(true);
    try {
      const observedSlots: Record<string, number> = {};
      for (const [axis, raw] of Object.entries(observedInputs)) {
        const parsed = Number(raw);
        if (raw.trim() !== "" && Number.isFinite(parsed)) {
          observedSlots[axis] = parsed;
        }
      }
      const simulatedSlots: Record<string, number> = {};
      for (const [axis, raw] of Object.entries(simulatedInputs)) {
        const parsed = Number(raw);
        if (raw.trim() !== "" && Number.isFinite(parsed)) {
          simulatedSlots[axis] = parsed;
        }
      }
      const res = await client.evaluateDomainState({
        organ_id: selectedOrgan.organ_id,
        observed_slots: observedSlots,
        simulated_slots: simulatedSlots,
        longitudinal_perturbation_present: longitudinal,
        claims_organ_age_or_composite_score: testForbiddenAgeClaim,
      });
      setEvalResult(res);
    } catch (err) {
      setEvalError(err instanceof Error ? err.message : "DomainState(t) evaluation failed.");
    } finally {
      setEvalBusy(false);
    }
  };

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  if (!atlas) {
    return <div className="card">Loading 8-Organ Atlas and DOM-001..016 mapping...</div>;
  }

  return (
    <section aria-labelledby="atlas-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="atlas-heading">8-Organ Atlas &amp; DomainState(t) Provenance</h1>
          <p>
            Canonical coverage across all {atlas.catalog_domain_coverage.total_registered_domains} registered
            biological domains. Missing observations stay explicitly <span className="mono">not_measured</span> and
            never convert into synthetic zeros.
          </p>
        </div>
        <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
          <EpistemicBadge
            level="observed"
            customLabel={`Visuals SHA-256 (${atlas.visual_integrity.total_visuals}/${atlas.total_organs}): ${atlas.visual_integrity.all_verified ? "Verified" : "Check Failed"}`}
          />
          <button
            type="button"
            className="btn btn--sm"
            disabled={busyKey === "atlas-rocrate"}
            onClick={() =>
              inspectJsonArtifact(
                "atlas-rocrate",
                "8-Organ Atlas RO-Crate 1.1",
                "medusa-organ-atlas-ro-crate.json",
                () => client.requestJson<unknown>("/fair/organs/atlas/ro-crate"),
              )
            }
          >
            Inspect Atlas RO-Crate
          </button>
        </div>
      </div>

      {actionError && (
        <div className="alert alert--danger" role="alert">
          {actionError}
        </div>
      )}

      <div className="organ-grid" role="list" aria-label="8-Organ Atlas Plates">
        {atlas.organs.map((organ) => {
          const isSelected = selectedOrgan?.organ_id === organ.organ_id;
          return (
            <button
              key={organ.organ_id}
              type="button"
              role="listitem"
              onClick={() => {
                setSelectedOrganId(organ.organ_id);
                setEvalResult(null);
              }}
              className={`organ-card ${isSelected ? "organ-card--selected" : ""}`}
              aria-pressed={isSelected}
            >
              <AuthenticatedImage
                client={client}
                apiUrl={organ.visual_asset.api_url}
                alt={`Anatomical plate for ${organ.name}`}
                className="organ-card__media"
              />
              <div className="organ-card__body">
                <div className="organ-card__title">{organ.name}</div>
                <div className="organ-card__meta mono">
                  {organ.organ_id} &middot; {organ.primary_domains.map((d) => d.domain_id).join(", ")}
                </div>
                <div className="organ-card__meta">
                  Hallmarks: {organ.hallmark_codes.slice(0, 4).join(", ")}
                  {organ.hallmark_codes.length > 4 ? ` +${organ.hallmark_codes.length - 4}` : ""}
                </div>
              </div>
            </button>
          );
        })}
      </div>

      {selectedOrgan && (
        <div className="grid-2">
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
            <div className="card__header" style={{ marginBottom: 0 }}>
              <h2 className="card__title">{selectedOrgan.name}</h2>
              <span className="mono chip">{selectedOrgan.organ_id}</span>
            </div>

            <div className="alert alert--warning" style={{ margin: 0 }}>
              <strong>Compensatory Masking Risk (Guyton):</strong> {selectedOrgan.compensatory_masking_risk}
            </div>

            <div>
              <strong>Physiological Focus:</strong> {selectedOrgan.physiological_focus}
            </div>

            <div>
              <strong>Primary Domains:</strong>{" "}
              <span className="chip-list" style={{ marginTop: 4 }}>
                {selectedOrgan.primary_domains.map((d) => (
                  <span key={d.domain_id} className="chip mono">
                    {d.domain_id}: {d.name}
                  </span>
                ))}
                {selectedOrgan.companion_domains.map((d) => (
                  <span key={d.domain_id} className="chip mono">
                    +{d.domain_id}: {d.name}
                  </span>
                ))}
              </span>
            </div>

            <div>
              <strong>Annotated Anatomical Structures ({selectedOrgan.annotated_structures.length}):</strong>
              <div className="chip-list" style={{ marginTop: 4 }}>
                {selectedOrgan.annotated_structures.map((s) => (
                  <span key={s} className="chip">
                    {s}
                  </span>
                ))}
              </div>
            </div>

            <div>
              <strong>Safety Risk Focus:</strong>{" "}
              <span className="mono" style={{ fontSize: "0.84rem" }}>
                {selectedOrgan.safety_risk_focus.join(", ")}
              </span>
            </div>
          </div>

          <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
            <div className="card__header" style={{ marginBottom: 0 }}>
              <h2 className="card__title">Evaluate DomainState(t) Vector</h2>
              <div style={{ display: "flex", gap: "6px" }}>
                <EpistemicBadge level="observed" customLabel="Observed Slots" />
                <EpistemicBadge level="simulated" customLabel="Simulated Proxy" />
              </div>
            </div>

            <form onSubmit={handleEvaluateDomainState} style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              <div className="form-grid">
                {atlas.domain_state_axes.map((axis) => (
                  <div className="field" key={axis} style={{ background: "#f8fafc", padding: "8px", borderRadius: 6, border: "1px solid #e2e8f0" }}>
                    <label htmlFor={`obs-${axis}`} title={atlas.domain_state_definitions[axis]}>
                      Axis <span className="mono">{axis}</span> — Observed
                    </label>
                    <input
                      id={`obs-${axis}`}
                      type="number"
                      step="0.01"
                      placeholder="not_measured"
                      value={observedInputs[axis] ?? ""}
                      onChange={(e) => setObservedInputs((p) => ({ ...p, [axis]: e.target.value }))}
                    />
                    <label htmlFor={`sim-${axis}`} style={{ marginTop: 4 }}>
                      Simulated Proxy ({axis})
                    </label>
                    <input
                      id={`sim-${axis}`}
                      type="number"
                      step="0.01"
                      placeholder="not_simulated"
                      value={simulatedInputs[axis] ?? ""}
                      onChange={(e) => setSimulatedInputs((p) => ({ ...p, [axis]: e.target.value }))}
                    />
                  </div>
                ))}
              </div>

              <label className="check-row">
                <input
                  type="checkbox"
                  checked={longitudinal}
                  onChange={(e) => setLongitudinal(e.target.checked)}
                />
                Longitudinal perturbation protocol present (required before resilience axis R interpretation)
              </label>

              <label className="check-row">
                <input
                  type="checkbox"
                  checked={testForbiddenAgeClaim}
                  onChange={(e) => setTestForbiddenAgeClaim(e.target.checked)}
                />
                Test epistemic guardrail: assert organ biological age / composite health score (must trigger blocker)
              </label>

              {!canWrite && (
                <div className="alert alert--info">
                  Current role is read-only. Researcher, curator, or admin role is required to submit evaluations.
                </div>
              )}
              {evalError && <div className="alert alert--danger">{evalError}</div>}

              <div>
                <button type="submit" className="btn btn--primary" disabled={!canWrite || evalBusy}>
                  {evalBusy ? "Evaluating..." : `Evaluate DomainState(t) for ${selectedOrgan.organ_id}`}
                </button>
              </div>
            </form>

            {evalResult && (
              <div className={`card ${evalResult.status === "blocked" ? "card--blocked" : ""}`} style={{ padding: 12 }}>
                <div className="card__header">
                  <span className="mono" style={{ fontWeight: 700 }}>
                    status: {evalResult.status}
                  </span>
                  <EpistemicBadge
                    level="governance"
                    customLabel={`prohibited_outputs.organ_age_estimate: ${String(evalResult.prohibited_outputs.organ_age_estimate)}`}
                  />
                </div>
                {evalResult.blockers.length > 0 && (
                  <div className="alert alert--danger" style={{ marginBottom: 8 }}>
                    <strong>Blockers:</strong> {evalResult.blockers.join(", ")}
                  </div>
                )}
                {evalResult.warnings.length > 0 && (
                  <div className="alert alert--warning" style={{ marginBottom: 8 }}>
                    <strong>Warnings:</strong> {evalResult.warnings.join(", ")}
                  </div>
                )}
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Axis</th>
                        <th>Observed Status</th>
                        <th>Observed Value</th>
                        <th>Simulated Proxy</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evalResult.state_axes.map((axis) => {
                        const slot = evalResult.slots[axis];
                        return (
                          <tr key={axis}>
                            <td className="mono">{axis}</td>
                            <td className="mono">{slot.observed_status}</td>
                            <td className="mono">{String(slot.observed_value)}</td>
                            <td className="mono">{String(slot.simulated_proxy)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

