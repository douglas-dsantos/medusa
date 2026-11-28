import { useEffect, useState, type FormEvent } from "react";
import type { MedusaApiClient } from "../../api/client";
import type { SimulationModuleSpec, SimulationRunRecord } from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { EpistemicBadge } from "../EpistemicBadge";
import { TrajectoryChart } from "../TrajectoryChart";

export function SimulatorsPanel({
  client,
  canWrite,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  canWrite: boolean;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [modules, setModules] = useState<SimulationModuleSpec[]>([]);
  const [selectedCode, setSelectedCode] = useState<string>("");
  const [activeSpec, setActiveSpec] = useState<SimulationModuleSpec | null>(null);
  const [runs, setRuns] = useState<SimulationRunRecord[]>([]);
  const [lastRun, setLastRun] = useState<SimulationRunRecord | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [duration, setDuration] = useState(12);
  const [dt, setDt] = useState(0.05);
  const [species, setSpecies] = useState("Homo sapiens");
  const [tissue, setTissue] = useState("in_silico_synthetic_cohort");
  const [paramValues, setParamValues] = useState<Record<string, number>>({});
  const [inputValues, setInputValues] = useState<Record<string, number>>({});
  const [runBusy, setRunBusy] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact, inspectTextArtifact } = useArtifactAction(onOpenArtifact);

  const refreshCatalogAndRuns = async () => {
    const [cellMod, physMod, cellRuns, physRuns] = await Promise.all([
      client.listCellularModules(),
      client.listPhysiologyModules(),
      client.listCellularRuns(),
      client.listPhysiologyRuns(),
    ]);
    const merged: SimulationModuleSpec[] = [
      ...cellMod.modules.map((m) => ({ ...m, scale_level: "cellular" as const })),
      ...physMod.modules,
    ];
    setModules(merged);
    setRuns([...physRuns.items, ...cellRuns.items]);
    if (!selectedCode && merged.length > 0) {
      setSelectedCode(merged[0].module_code);
    }
  };

  useEffect(() => {
    let active = true;
    setLoadError(null);
    refreshCatalogAndRuns().catch((err) => {
      if (active) setLoadError(err instanceof Error ? err.message : "Failed to load simulator modules.");
    });
    return () => {
      active = false;
    };
  }, [client]);

  useEffect(() => {
    const baseSpec = modules.find((m) => m.module_code === selectedCode);
    if (!baseSpec) {
      setActiveSpec(null);
      return;
    }
    let active = true;
    const applySpec = (spec: SimulationModuleSpec) => {
      setActiveSpec(spec);
      setParamValues({ ...(spec.default_parameters ?? {}) });
      setInputValues({ ...(spec.default_inputs ?? {}) });
    };

    if (baseSpec.state_names && baseSpec.default_parameters) {
      applySpec(baseSpec);
    } else {
      const fetchDetail =
        baseSpec.scale_level && baseSpec.scale_level !== "cellular"
          ? client.getPhysiologyModule(baseSpec.module_code)
          : client.getCellularModule(baseSpec.module_code);
      fetchDetail
        .then((fullSpec) => {
          if (active) applySpec({ ...baseSpec, ...fullSpec });
        })
        .catch(() => {
          if (active) applySpec(baseSpec);
        });
    }
    return () => {
      active = false;
    };
  }, [client, modules, selectedCode]);

  const handleRunSimulation = async (ev: FormEvent) => {
    ev.preventDefault();
    if (!activeSpec) return;
    setRunError(null);
    setRunBusy(true);
    try {
      const payload = {
        data_scope: "synthetic_only" as const,
        context: {
          species,
          tissue,
          cell_type: activeSpec.scale_level === "cellular" ? "synthetic_cell_population" : "multicellular_tissue",
          model_system: "rk4_in_silico",
          condition: "exploratory_synthetic_baseline",
        },
        duration,
        dt,
        max_output_points: 121,
        initial_state: activeSpec.default_initial ?? {},
        parameters: paramValues,
        inputs: inputValues,
        intended_use: "research_exploration",
        claims: [],
      };
      const endpointPath = activeSpec.endpoint.replace(/^(GET|POST|PUT|PATCH|DELETE)\s+/i, "").trim();
      const created = await client.runSimulation(endpointPath, payload);
      setLastRun(created);
      await refreshCatalogAndRuns();
    } catch (err) {
      setRunError(err instanceof Error ? err.message : "Simulation execution failed.");
    } finally {
      setRunBusy(false);
    }
  };

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  const displayedRun = lastRun ?? runs[0] ?? null;
  const layer2 = displayedRun?.result?.layers?.layer_2_mechanistic_dynamics;
  const layer3 = displayedRun?.result?.layers?.layer_3_evidence_and_assay_qc;
  const layer4 = displayedRun?.result?.layers?.layer_4_governance_and_fair;

  const isPhysiology =
    activeSpec?.scale_level && activeSpec.scale_level !== "cellular";
  const sbmlUrl = activeSpec
    ? isPhysiology
      ? `/biology/physiology/modules/${encodeURIComponent(activeSpec.module_code)}/sbml`
      : `/biology/cellular/modules/${encodeURIComponent(activeSpec.module_code)}/sbml`
    : null;
  const cellmlUrl = activeSpec
    ? isPhysiology
      ? `/biology/physiology/modules/${encodeURIComponent(activeSpec.module_code)}/cellml`
      : `/biology/cellular/modules/${encodeURIComponent(activeSpec.module_code)}/cellml`
    : null;

  const fairLinks = layer4?.fair_exports ?? layer4?.fair_endpoints;

  return (
    <section aria-labelledby="simulators-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="simulators-heading">4-Layer Mechanistic Simulators (Cellular &amp; Physiology)</h1>
          <p>
            Deterministic fixed-step RK4 ODE integration across Marco 4 cellular mechanisms and Marco 5
            tissue/organ/inter-organ physiology. Outputs remain strictly <span className="mono">synthetic_only</span>{" "}
            and uncalibrated.
          </p>
        </div>
        <EpistemicBadge level="simulated" />
      </div>

      {actionError && (
        <div className="alert alert--danger" role="alert">
          {actionError}
        </div>
      )}

      <div className="grid-2">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
          <div className="card__header" style={{ marginBottom: 0 }}>
            <h2 className="card__title">Module Selection &amp; Parameterization</h2>
            {activeSpec && (
              <span className="mono chip">
                {activeSpec.scale_level ?? "cellular"} &middot; {activeSpec.module_version}
              </span>
            )}
          </div>

          <div className="field">
            <label htmlFor="sim-module-select">Select 4-Layer Mechanistic Module ({modules.length} available)</label>
            <select
              id="sim-module-select"
              value={selectedCode}
              onChange={(e) => setSelectedCode(e.target.value)}
            >
              {modules.map((m) => (
                <option key={m.module_code} value={m.module_code}>
                  [{m.scale_level ?? "cellular"}] {m.title} ({m.module_code})
                </option>
              ))}
            </select>
          </div>

          {activeSpec && (
            <>
              <div style={{ fontSize: "0.86rem", color: "#334155" }}>
                <div>{activeSpec.description}</div>
                <div style={{ marginTop: 4, color: "#475569" }}>
                  <strong>Literature basis:</strong> {activeSpec.literature_basis}
                </div>
              </div>

              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                {sbmlUrl && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={busyKey === `sbml-${activeSpec.module_code}`}
                    onClick={() =>
                      inspectTextArtifact(
                        `sbml-${activeSpec.module_code}`,
                        `SBML L3v2 Export — ${activeSpec.module_code}`,
                        `${activeSpec.module_code}.sbml.xml`,
                        () => client.requestText(sbmlUrl),
                        activeSpec.model_version_id,
                      )
                    }
                  >
                    Inspect SBML L3v2
                  </button>
                )}
                {cellmlUrl && (
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={busyKey === `cellml-${activeSpec.module_code}`}
                    onClick={() =>
                      inspectTextArtifact(
                        `cellml-${activeSpec.module_code}`,
                        `CellML 2.0 Export — ${activeSpec.module_code}`,
                        `${activeSpec.module_code}.cellml.xml`,
                        () => client.requestText(cellmlUrl),
                        activeSpec.model_version_id,
                      )
                    }
                  >
                    Inspect CellML 2.0
                  </button>
                )}
              </div>

              <form onSubmit={handleRunSimulation} style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                <div className="form-grid">
                  <div className="field">
                    <label htmlFor="sim-duration">Duration (normalized time)</label>
                    <input
                      id="sim-duration"
                      type="number"
                      min={1}
                      max={365}
                      step="1"
                      value={duration}
                      onChange={(e) => setDuration(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="sim-dt">RK4 Step (dt &lt;= 0.05)</label>
                    <input
                      id="sim-dt"
                      type="number"
                      min={0.005}
                      max={0.05}
                      step="0.005"
                      value={dt}
                      onChange={(e) => setDt(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="sim-species">Biological Context Species</label>
                    <input id="sim-species" value={species} onChange={(e) => setSpecies(e.target.value)} />
                  </div>
                  <div className="field">
                    <label htmlFor="sim-tissue">Tissue / Model Context</label>
                    <input id="sim-tissue" value={tissue} onChange={(e) => setTissue(e.target.value)} />
                  </div>
                </div>

                {Object.keys(paramValues).length > 0 && (
                  <div>
                    <strong style={{ fontSize: "0.84rem" }}>Parameters (bounded in-silico ranges):</strong>
                    <div className="form-grid" style={{ marginTop: 6 }}>
                      {Object.entries(paramValues).map(([key, val]) => {
                        const bounds = activeSpec.parameter_bounds?.[key];
                        return (
                          <div className="field" key={key}>
                            <label htmlFor={`param-${key}`}>
                              <span className="mono">{key}</span>{" "}
                              {bounds ? `[${bounds[0]}, ${bounds[1]}]` : ""}
                            </label>
                            <input
                              id={`param-${key}`}
                              type="number"
                              step="any"
                              min={bounds?.[0]}
                              max={bounds?.[1]}
                              value={val}
                              onChange={(e) =>
                                setParamValues((p) => ({ ...p, [key]: Number(e.target.value) }))
                              }
                            />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {Object.keys(inputValues).length > 0 && (
                  <div>
                    <strong style={{ fontSize: "0.84rem" }}>Forcing Inputs:</strong>
                    <div className="form-grid" style={{ marginTop: 6 }}>
                      {Object.entries(inputValues).map(([key, val]) => {
                        const bounds = activeSpec.input_bounds?.[key];
                        return (
                          <div className="field" key={key}>
                            <label htmlFor={`input-${key}`}>
                              <span className="mono">{key}</span>{" "}
                              {bounds ? `[${bounds[0]}, ${bounds[1]}]` : ""}
                            </label>
                            <input
                              id={`input-${key}`}
                              type="number"
                              step="any"
                              min={bounds?.[0]}
                              max={bounds?.[1]}
                              value={val}
                              onChange={(e) =>
                                setInputValues((p) => ({ ...p, [key]: Number(e.target.value) }))
                              }
                            />
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {!canWrite && (
                  <div className="alert alert--info">
                    Read-only role cannot persist new simulation runs.
                  </div>
                )}
                {runError && <div className="alert alert--danger">{runError}</div>}

                <div>
                  <button type="submit" className="btn btn--primary" disabled={!canWrite || runBusy}>
                    {runBusy ? "Integrating RK4..." : `Execute Synthetic Simulation (${activeSpec.module_code})`}
                  </button>
                </div>
              </form>
            </>
          )}
        </div>

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
          <div className="card__header" style={{ marginBottom: 0 }}>
            <h2 className="card__title">Persisted Simulation Runs ({runs.length})</h2>
            <EpistemicBadge level="governance" customLabel="SHA-256 Digest Verified" />
          </div>
          {runs.length === 0 ? (
            <p style={{ fontSize: "0.88rem", color: "#475569" }}>
              No simulation runs recorded yet. Execute a Cellular or Physiology module to visualize trajectories.
            </p>
          ) : (
            <div className="table-wrap" style={{ maxHeight: 360, overflowY: "auto" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run ID</th>
                    <th>Module</th>
                    <th>Digest</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => (
                    <tr key={r.run_id}>
                      <td className="mono">{r.run_id}</td>
                      <td className="mono">{r.module_code}</td>
                      <td className="mono">{r.digest_valid ? "valid" : "mismatch"}</td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--sm"
                          onClick={() => setLastRun(r)}
                        >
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

      {displayedRun && layer2 && (
        <>
          <TrajectoryChart
            trajectory={layer2.trajectory ?? []}
            stateUnits={layer2.state_units}
            title={`${displayedRun.module_code} — Run ${displayedRun.run_id}`}
          />

          <div className="grid-2">
            <div className="card">
              <div className="card__header">
                <h3 className="card__title">Local Sensitivity Screen</h3>
                <EpistemicBadge level="estimated" customLabel="Synthetic Bounds Only" />
              </div>
              {layer2.local_sensitivity_screen?.note && (
                <p style={{ fontSize: "0.82rem", color: "#475569", marginTop: 0 }}>
                  {layer2.local_sensitivity_screen.note}
                </p>
              )}
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Parameter</th>
                      <th>Baseline</th>
                      <th>Endpoint L2</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(layer2.local_sensitivity_screen?.parameter_ranking ?? []).map((item) => (
                      <tr key={item.parameter}>
                        <td className="mono">{item.parameter}</td>
                        <td className="mono">{item.baseline_value}</td>
                        <td className="mono">{item.endpoint_sensitivity_l2}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card card--blocked">
              <div className="card__header">
                <h3 className="card__title">Layer 3 QC &amp; Layer 4 Calibration Gate</h3>
                <EpistemicBadge level="governance" customLabel={layer4?.calibration_gate.status ?? "blocked"} />
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: "8px", fontSize: "0.86rem" }}>
                <div>
                  <strong>Layer 3 Status:</strong> <span className="mono">{layer3?.status}</span>
                </div>
                {layer3?.blockers?.length ? (
                  <div className="alert alert--danger">
                    <strong>Layer 3 Blockers:</strong> {layer3.blockers.join(", ")}
                  </div>
                ) : null}
                {layer3?.warnings?.length ? (
                  <div className="alert alert--warning">
                    <strong>Layer 3 Warnings:</strong> {layer3.warnings.join(", ")}
                  </div>
                ) : null}
                {layer4?.calibration_gate.reason && (
                  <div className="alert alert--danger">
                    <strong>Calibration Block:</strong> {layer4.calibration_gate.reason}
                  </div>
                )}
                {fairLinks && (
                  <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={busyKey === `sim-prov-${displayedRun.run_id}`}
                      onClick={() =>
                        inspectJsonArtifact(
                          `sim-prov-${displayedRun.run_id}`,
                          `W3C PROV-O JSON-LD — ${displayedRun.run_id}`,
                          `${displayedRun.run_id}.prov.jsonld`,
                          () => client.requestJson<unknown>(fairLinks.prov_jsonld),
                        )
                      }
                    >
                      PROV-O (JSON-LD)
                    </button>
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={busyKey === `sim-ttl-${displayedRun.run_id}`}
                      onClick={() =>
                        inspectTextArtifact(
                          `sim-ttl-${displayedRun.run_id}`,
                          `W3C PROV-O Turtle — ${displayedRun.run_id}`,
                          `${displayedRun.run_id}.prov.ttl`,
                          () => client.requestText(fairLinks.prov_turtle),
                        )
                      }
                    >
                      PROV-O (Turtle)
                    </button>
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={busyKey === `sim-crate-${displayedRun.run_id}`}
                      onClick={() =>
                        inspectJsonArtifact(
                          `sim-crate-${displayedRun.run_id}`,
                          `RO-Crate 1.1 — ${displayedRun.run_id}`,
                          `${displayedRun.run_id}.ro-crate.json`,
                          () => client.requestJson<unknown>(fairLinks.ro_crate),
                        )
                      }
                    >
                      RO-Crate 1.1
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}

