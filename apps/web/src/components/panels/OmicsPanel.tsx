import { useEffect, useState } from "react";
import type { MedusaApiClient } from "../../api/client";
import type {
  BioinformaticsModality,
  BioinformaticsWorkflowsPayload,
  Gse134986RiReportsPayload,
  MultiOmicsAnalysisItem,
  TranscriptomicsAnalysisItem,
  TranscriptomicsAuditItem,
  TranscriptomicsStatusPayload,
} from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { EpistemicBadge } from "../EpistemicBadge";

function formatHighlightEntry(key: string, value: unknown): string {
  if (typeof value === "number") {
    return `${key}: ${Number.isInteger(value) ? value : value.toPrecision(4)}`;
  }
  if (typeof value === "boolean") {
    return `${key}: ${value ? "yes" : "no"}`;
  }
  if (typeof value === "string") {
    return `${key}: ${value.length > 22 ? `${value.slice(0, 12)}...${value.slice(-6)}` : value}`;
  }
  return `${key}: ${String(value)}`;
}

function countModalityRecords(
  modalityId: string,
  moAnalyses: MultiOmicsAnalysisItem[],
  txAnalyses: TranscriptomicsAnalysisItem[],
): number {
  const normalized = modalityId.toLowerCase();
  const moCount = moAnalyses.filter((a) => a.modality.toLowerCase() === normalized).length;
  if (normalized === "transcriptomics") {
    return moCount + txAnalyses.length;
  }
  return moCount;
}

export function OmicsPanel({
  client,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [modalities, setModalities] = useState<BioinformaticsModality[]>([]);
  const [workflows, setWorkflows] = useState<BioinformaticsWorkflowsPayload | null>(null);
  const [moAnalyses, setMoAnalyses] = useState<MultiOmicsAnalysisItem[]>([]);
  const [txStatus, setTxStatus] = useState<TranscriptomicsStatusPayload | null>(null);
  const [txAnalyses, setTxAnalyses] = useState<TranscriptomicsAnalysisItem[]>([]);
  const [txAudits, setTxAudits] = useState<TranscriptomicsAuditItem[]>([]);
  const [riReports, setRiReports] = useState<Gse134986RiReportsPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact } = useArtifactAction(onOpenArtifact);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setLoadError(null);
    Promise.all([
      client.listOmicsModalities(),
      client.getOmicsWorkflows(),
      client.listMultiOmicsAnalyses(),
      client.getTranscriptomicsStatus(),
      client.listTranscriptomicsAnalyses(),
      client.listTranscriptomicsAudits(),
      client.getGse134986RiReports().catch(() => null),
    ])
      .then(([mods, wf, mo, txs, txa, audits, gseReports]) => {
        if (!active) return;
        setModalities(mods.items);
        setWorkflows(wf);
        setMoAnalyses(mo.items);
        setTxStatus(txs);
        setTxAnalyses(txa.items);
        setTxAudits(audits.items);
        setRiReports(gseReports);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err instanceof Error ? err.message : "Failed to load Multi-Omics & Transcriptomics data.");
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [client]);

  const populatedModalityCount = modalities.filter(
    (m) => countModalityRecords(m.modality_id, moAnalyses, txAnalyses) > 0,
  ).length;

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  if (isLoading) {
    return <div className="card">Loading Multi-Omics &amp; GSE134986 Transcriptomics workspace...</div>;
  }

  return (
    <section aria-labelledby="omics-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="omics-heading">Multi-Omics Registry &amp; GSE134986 Transcriptomics</h1>
          <p>
            Etapa 7 &amp; Marco 3 8-modality bioinformatics catalog alongside external-statistics ingestion and
            interpretive confounding/bifurcation audits.
          </p>
        </div>
        <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
          <EpistemicBadge level="observed" customLabel="Manifest & Matrix Intake" />
          <EpistemicBadge level="derived" customLabel="External DiffStats / Audits" />
        </div>
      </div>

      <div className="alert alert--danger" role="note" data-testid="hek-warning-banner">
        <strong>Strict Context &amp; Statistics Boundary:</strong>{" "}
        <span className="mono">HEK293T cell-line data != human organs or clinical physiology</span>.{" "}
        MEDUSA records externally computed statistics (<span className="mono">statistics_computed_by_medusa: {String(txStatus?.statistics_computed_by_medusa ?? false)}</span>)
        and does not perform clinical parameter calibration (
        <span className="mono">parameter_calibration_performed: {String(txStatus?.parameter_calibration_performed ?? false)}</span>).
      </div>

      {workflows && (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Bioinformatics Workflows &amp; GSE134986 Pilot</h2>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <EpistemicBadge level="derived" customLabel={`${workflows.total_modalities} Modalities`} />
              <button
                type="button"
                className="btn btn--sm"
                disabled={busyKey === "gse-pilot-crate"}
                onClick={() =>
                  inspectJsonArtifact(
                    "gse-pilot-crate",
                    "GSE134986 Pilot RO-Crate 1.1",
                    "GSE134986-ro-crate.json",
                    () => client.requestJson<unknown>("/fair/gse134986/ro-crate"),
                  )
                }
              >
                Inspect GSE134986 RO-Crate
              </button>
            </div>
          </div>

          <div className="grid-3">
            <div>
              <div style={{ fontSize: "0.8rem", color: "#475569", fontWeight: 700 }}>OPERATIONAL PILOTS</div>
              <div className="mono" style={{ fontSize: "0.88rem", marginTop: 4 }}>
                {workflows.operational_pilots.join(", ") || "none"}
              </div>
            </div>
            <div>
              <div style={{ fontSize: "0.8rem", color: "#475569", fontWeight: 700 }}>OPERATIONAL ADAPTERS</div>
              <div className="mono" style={{ fontSize: "0.88rem", marginTop: 4 }}>
                {workflows.operational_adapters.join(", ") || "none"}
              </div>
            </div>
            <div>
              <div style={{ fontSize: "0.8rem", color: "#475569", fontWeight: 700 }}>GSE134986 WORKDIR STATUS</div>
              <div className="mono" style={{ fontSize: "0.88rem", marginTop: 4 }}>
                present={String(workflows.gse134986_pilot.workdir_present)} &middot;{" "}
                {workflows.gse134986_pilot.dossier_status ?? "n/a"}
              </div>
            </div>
          </div>
        </div>
      )}

      {actionError && <div className="alert alert--danger" role="alert">{actionError}</div>}

      <div className="card">
        <div className="card__header">
          <h2 className="card__title">Eight Bioinformatics Modalities (Etapa 7)</h2>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            <EpistemicBadge
              level="observed"
              customLabel={`${populatedModalityCount} / ${modalities.length || 8} DB Populated`}
            />
            <EpistemicBadge level="governance" customLabel="Strict Non-Interchange Rules" />
          </div>
        </div>
        <div className="grid-2">
          {modalities.map((m) => {
            const dbCount = countModalityRecords(m.modality_id, moAnalyses, txAnalyses);
            return (
              <article
                key={m.modality_id}
                style={{
                  border: "1px solid #cbd5e1",
                  borderRadius: 8,
                  padding: 12,
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                  background: "#f8fafc",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <strong>{m.display_name}</strong>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <span className="chip mono">{dbCount} seeded</span>
                    <span className="chip mono">{m.implementation_status}</span>
                  </div>
                </div>
                <div style={{ fontSize: "0.82rem", color: "#334155" }}>{m.investigates}</div>
                <div style={{ fontSize: "0.78rem", color: "#475569" }}>
                  <strong>Namespaces:</strong> <span className="mono">{m.feature_namespaces.join(", ")}</span>
                </div>
                <div style={{ fontSize: "0.78rem", color: "#7f1d1d" }}>
                  <strong>Prohibited inferences:</strong> {m.prohibited_inferences.join(" | ")}
                </div>
              </article>
            );
          })}
        </div>
      </div>

      {riReports && (
        <div className="card" data-testid="gse134986-ri-pipeline-card">
          <div className="card__header">
            <h2 className="card__title">GSE134986 Empirical Pipeline (RI6–RI15 &amp; Historical vs Modern)</h2>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <EpistemicBadge
                level="derived"
                customLabel={`${riReports.available_report_count} / ${riReports.total_report_count} RI Reports`}
              />
              <EpistemicBadge
                level="governance"
                customLabel={
                  riReports.bundle.frozen_integrity_verified
                    ? "RI5 Bundle SHA-256 Verified"
                    : "RI5 Bundle Check Pending"
                }
              />
            </div>
          </div>

          <div className="alert alert--warning" style={{ marginBottom: 12 }}>
            <strong>Model-System &amp; Calibration Guardrail:</strong> {riReports.epistemic_boundaries.model_system_boundary}{" "}
            <span className="mono">
              calibration_gate={riReports.epistemic_boundaries.calibration_gate.status} &middot;
              clinical_use_authorized={String(riReports.epistemic_boundaries.clinical_use_authorized)}
            </span>
          </div>

          {riReports.mode_comparison && (
            <div
              style={{
                border: "1px solid #cbd5e1",
                borderRadius: 8,
                padding: 12,
                background: "#f8fafc",
                marginBottom: 14,
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  flexWrap: "wrap",
                  gap: 8,
                  marginBottom: 8,
                }}
              >
                <strong>
                  Reproducibility Comparison:{" "}
                  <span className="mono">
                    {riReports.mode_comparison.baseline_mode} vs {riReports.mode_comparison.comparison_mode}
                  </span>
                </strong>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn btn--sm"
                    disabled={busyKey === "gse-mode-cmp"}
                    onClick={() =>
                      inspectJsonArtifact(
                        "gse-mode-cmp",
                        "GSE134986 Historical-Strict vs Modern-Reanalysis",
                        riReports.mode_comparison?.filename ?? "mode_comparison.json",
                        () => client.getGse134986RiReportDetail("MODE_COMPARISON"),
                        "All contrasts R 3.5.1 / DESeq2 1.20.0 vs R 4.5.3 / DESeq2 1.50.2",
                      )
                    }
                  >
                    Inspect Mode Comparison
                  </button>
                  {riReports.research_dossier && (
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={busyKey === "gse-dossier"}
                      onClick={() =>
                        inspectJsonArtifact(
                          "gse-dossier",
                          "GSE134986 Research Dossier",
                          "research_dossier.json",
                          () => client.getGse134986RiReportDetail("DOSSIER"),
                          "BioProject & Governance Dossier",
                        )
                      }
                    >
                      Inspect Research Dossier
                    </button>
                  )}
                </div>
              </div>
              <div className="grid-4">
                <div>
                  <div style={{ fontSize: "0.75rem", color: "#475569", fontWeight: 700 }}>CONTRASTS COMPARED</div>
                  <div className="mono" style={{ fontSize: "0.9rem" }}>
                    {riReports.mode_comparison.contrasts_compared_count ?? "n/a"} (all=
                    {String(riReports.mode_comparison.all_contrasts_compared ?? false)})
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "0.75rem", color: "#475569", fontWeight: 700 }}>MIN SPEARMAN RHO</div>
                  <div className="mono" style={{ fontSize: "0.9rem" }}>
                    {typeof riReports.mode_comparison.min_spearman_rho === "number"
                      ? riReports.mode_comparison.min_spearman_rho.toFixed(9)
                      : "n/a"}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "0.75rem", color: "#475569", fontWeight: 700 }}>MIN FDR JACCARD</div>
                  <div className="mono" style={{ fontSize: "0.9rem" }}>
                    {typeof riReports.mode_comparison.min_significant_jaccard === "number"
                      ? riReports.mode_comparison.min_significant_jaccard.toFixed(6)
                      : "n/a"}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: "0.75rem", color: "#475569", fontWeight: 700 }}>FROZEN RI5 SHA-256</div>
                  <div className="mono" style={{ fontSize: "0.82rem" }}>
                    {riReports.bundle.sha256 ? `${riReports.bundle.sha256.slice(0, 12)}...` : "missing"}
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Scope &amp; Focus</th>
                  <th>Highlights</th>
                  <th>Calibration Gate</th>
                  <th>SHA-256</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody>
                {riReports.ri_reports.map((rep) => {
                  const highlightChips = Object.entries(rep.highlights)
                    .filter(([, value]) => value !== null && value !== undefined && typeof value !== "object")
                    .slice(0, 4);
                  return (
                    <tr key={rep.stage}>
                      <td className="mono">
                        <strong>{rep.stage}</strong>
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{rep.title}</div>
                        <div style={{ fontSize: "0.78rem", color: "#475569" }}>{rep.focus}</div>
                      </td>
                      <td>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                          {highlightChips.map(([k, v]) => (
                            <span key={k} className="chip mono">
                              {formatHighlightEntry(k, v)}
                            </span>
                          ))}
                        </div>
                      </td>
                      <td className="mono">
                        {rep.calibration_gate.status} (calib=
                        {String(Boolean(rep.calibration_gate.eligible_for_parameter_calibration))})
                      </td>
                      <td className="mono">
                        {rep.file_sha256 ? `${rep.file_sha256.slice(0, 10)}...` : "missing"}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--sm"
                          disabled={!rep.available || busyKey === `gse-ri-${rep.stage}`}
                          onClick={() =>
                            inspectJsonArtifact(
                              `gse-ri-${rep.stage}`,
                              `GSE134986 ${rep.stage} — ${rep.title}`,
                              rep.filename,
                              () => client.getGse134986RiReportDetail(rep.stage),
                              `SHA-256 ${rep.file_sha256?.slice(0, 16) ?? "n/a"}...`,
                            )
                          }
                        >
                          Inspect Report
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Multi-Omics Analyses ({moAnalyses.length})</h2>
            <EpistemicBadge level="observed" customLabel="Intake Records" />
          </div>
          {moAnalyses.length === 0 ? (
            <p style={{ fontSize: "0.86rem", color: "#475569" }}>
              No multi-omics analyses ingested in the current database.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Modality</th>
                    <th>Dataset</th>
                    <th>Status</th>
                    <th>FAIR</th>
                  </tr>
                </thead>
                <tbody>
                  {moAnalyses.map((a) => (
                    <tr key={a.analysis_id}>
                      <td className="mono">{a.analysis_id}</td>
                      <td className="mono">{a.modality}</td>
                      <td className="mono">{a.dataset_id}</td>
                      <td className="mono">{a.analysis_status}</td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--sm"
                          disabled={busyKey === `mo-${a.analysis_id}`}
                          onClick={() =>
                            inspectJsonArtifact(
                              `mo-${a.analysis_id}`,
                              `Multi-Omics RO-Crate — ${a.analysis_id}`,
                              `${a.analysis_id}.ro-crate.json`,
                              () =>
                                client.requestJson<unknown>(
                                  `/fair/bioinformatics/analyses/${encodeURIComponent(a.analysis_id)}/ro-crate`,
                                ),
                            )
                          }
                        >
                          RO-Crate
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card__header">
            <h2 className="card__title">
              Transcriptomics ({txAnalyses.length}) &amp; Interpretive Audits ({txAudits.length})
            </h2>
            <EpistemicBadge level="derived" customLabel="ORA / Dispersion / VIF Audits" />
          </div>
          {txAnalyses.length === 0 && txAudits.length === 0 ? (
            <p style={{ fontSize: "0.86rem", color: "#475569" }}>
              No transcriptomics packages ingested yet in this session database.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>ID</th>
                    <th>Dataset</th>
                    <th>Status</th>
                    <th>Inspect / FAIR</th>
                  </tr>
                </thead>
                <tbody>
                  {txAnalyses.map((t) => (
                    <tr key={t.analysis_id}>
                      <td>Analysis</td>
                      <td className="mono">{t.analysis_id}</td>
                      <td className="mono">{t.dataset_id}</td>
                      <td className="mono">{t.analysis_status}</td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--sm"
                          disabled={busyKey === `tx-${t.analysis_id}`}
                          onClick={() =>
                            inspectJsonArtifact(
                              `tx-${t.analysis_id}`,
                              `Transcriptomics RO-Crate — ${t.analysis_id}`,
                              `${t.analysis_id}.ro-crate.json`,
                              () =>
                                client.requestJson<unknown>(
                                  `/fair/transcriptomics/analyses/${encodeURIComponent(t.analysis_id)}/ro-crate`,
                                ),
                            )
                          }
                        >
                          RO-Crate
                        </button>
                      </td>
                    </tr>
                  ))}
                  {txAudits.map((au) => (
                    <tr key={au.audit_id}>
                      <td>Audit</td>
                      <td className="mono">{au.audit_id}</td>
                      <td className="mono">{au.dataset_id}</td>
                      <td className="mono">{au.audit_status}</td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--sm"
                          onClick={() =>
                            onOpenArtifact(
                              `Transcriptomics Audit — ${au.audit_id}`,
                              JSON.stringify(au, null, 2),
                              `${au.audit_id}.json`,
                              `Contrast ${au.interaction_contrast_id}`,
                            )
                          }
                        >
                          Audit JSON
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
    </section>
  );
}

