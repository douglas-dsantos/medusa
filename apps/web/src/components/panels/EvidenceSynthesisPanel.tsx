import { useEffect, useState } from "react";
import type { MedusaApiClient } from "../../api/client";
import type {
  BiologicalNetworkGraphPayload,
  EvidenceClaimItem,
  EvidenceSourceItem,
  RReferenceChecksPayload,
  ResearchStudyItem,
  SynthesisBenchmarkItem,
} from "../../types/medusa";
import { EpistemicBadge } from "../EpistemicBadge";

function formatPackageMap(pkgs: Record<string, string>): string {
  const entries = Object.entries(pkgs);
  if (entries.length === 0) return "none";
  return entries.map(([k, v]) => `${k} (${v})`).join(", ");
}

function rStatusClass(status: string): string {
  if (status === "ready_or_verified") return "gate-status gate-status--passed";
  if (status === "blocked_missing_packages" || status === "r_unavailable") {
    return "gate-status gate-status--blocked";
  }
  return "chip mono";
}

function rStatusLabel(status: string): string {
  if (status === "ready_or_verified") return "VERIFIED / READY";
  if (status === "blocked_missing_packages") return "BLOCKED (MISSING PKG)";
  if (status === "r_unavailable") return "R UNAVAILABLE";
  return status.toUpperCase();
}

function BenchmarkCard({
  title,
  items,
  emptyLabel,
  onInspect,
}: {
  title: string;
  items: SynthesisBenchmarkItem[];
  emptyLabel: string;
  onInspect: (title: string, item: SynthesisBenchmarkItem) => void;
}) {
  return (
    <div className="card">
      <div className="card__header">
        <h2 className="card__title">
          {title} ({items.length})
        </h2>
        <EpistemicBadge level="simulated" customLabel="Synthetic Only · Pooling Blocked" />
      </div>
      {items.length === 0 ? (
        <p style={{ fontSize: "0.86rem", color: "#475569" }}>{emptyLabel}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Benchmark ID</th>
                <th>Method &amp; Status</th>
                <th>Digest &amp; Gates</th>
                <th>Software Pins</th>
                <th>Inspect</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.benchmark_id}>
                  <td className="mono">
                    <strong>{item.benchmark_id}</strong>
                  </td>
                  <td className="mono">
                    <div>{item.method_version}</div>
                    <div style={{ fontSize: "0.75rem", color: "#475569" }}>
                      status={item.benchmark_status} &middot; immutable={String(item.immutable)}
                    </div>
                  </td>
                  <td className="mono" style={{ fontSize: "0.78rem" }}>
                    <div>
                      digest_valid={String(item.benchmark_digest_valid)} (
                      {item.benchmark_digest.slice(0, 10)}...)
                    </div>
                    <div style={{ color: "#7f1d1d" }}>
                      clinical={String(item.clinical_use_authorized)} &middot; pooling=
                      {String(item.production_pooling_authorized)}
                    </div>
                  </td>
                  <td className="mono" style={{ fontSize: "0.76rem" }}>
                    {formatPackageMap(item.software_versions)}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn--sm"
                      onClick={() => onInspect(title, item)}
                    >
                      Benchmark JSON
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function EvidenceSynthesisPanel({
  client,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [studies, setStudies] = useState<ResearchStudyItem[]>([]);
  const [sources, setSources] = useState<EvidenceSourceItem[]>([]);
  const [claims, setClaims] = useState<EvidenceClaimItem[]>([]);
  const [graph, setGraph] = useState<BiologicalNetworkGraphPayload | null>(null);
  const [vcBenchmarks, setVcBenchmarks] = useState<SynthesisBenchmarkItem[]>([]);
  const [plBenchmarks, setPlBenchmarks] = useState<SynthesisBenchmarkItem[]>([]);
  const [rChecks, setRChecks] = useState<RReferenceChecksPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setLoadError(null);
    Promise.all([
      client.listStudies(),
      client.listEvidenceSources(),
      client.listEvidenceClaims(),
      client.getBiologicalNetworkGraph(),
      client.listVarianceComponentBenchmarks(),
      client.listProfileLikelihoodBenchmarks(),
      client.getRReferenceChecks(),
    ])
      .then(([st, src, cl, gr, vc, pl, rref]) => {
        if (!active) return;
        setStudies(st.items);
        setSources(src.items);
        setClaims(cl.items);
        setGraph(gr);
        setVcBenchmarks(vc.items);
        setPlBenchmarks(pl.items);
        setRChecks(rref);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : "Failed to load Marco 2 Evidence, Network Graph & Statistical Synthesis data.",
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [client]);

  if (loadError) {
    return <div className="alert alert--danger">{loadError}</div>;
  }

  if (isLoading) {
    return <div className="card">Loading Marco 2 Evidence Registry, Network Graph &amp; Synthesis Checks...</div>;
  }

  return (
    <section
      aria-labelledby="synthesis-heading"
      style={{ display: "flex", flexDirection: "column", gap: "18px" }}
    >
      <div className="panel-header">
        <div>
          <h1 id="synthesis-heading">Evidence Registry, Causal Network &amp; Statistical Synthesis (Marco 2)</h1>
          <p>
            Adjudicated scientific claims, candidate pathway graph, synthetic REML / profile-likelihood
            synthesis benchmarks, and external R reference verification status.
          </p>
        </div>
        <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
          <EpistemicBadge level="observed" customLabel="Studies & Sources" />
          <EpistemicBadge level="estimated" customLabel="REML & Profile CI" />
          <EpistemicBadge level="hypothesis" customLabel="Candidate Network" />
          <EpistemicBadge level="governance" customLabel="Non-Clinical Only" />
        </div>
      </div>

      <div className="alert alert--danger" role="note" data-testid="synthesis-boundary-banner">
        <strong>Evidence Synthesis &amp; Causal Non-Transfer Guardrail:</strong>{" "}
        {graph?.interpretation ??
          "Directed biological network links represent mechanistic candidate routes rather than established human causal therapy chains."}
        {" · "}
        <span className="mono">
          synthetic_only=true &middot; production_pooling_authorized=false &middot; clinical_use_authorized=false
        </span>
      </div>

      <div className="card">
        <div className="card__header">
          <h2 className="card__title">
            Research Studies ({studies.length}), Sources ({sources.length}) &amp; Evidence Claims ({claims.length})
          </h2>
          <EpistemicBadge level="observed" customLabel="Curated Governance Registry" />
        </div>

        <div className="grid-2" style={{ marginBottom: 14 }}>
          <div>
            <h3 style={{ fontSize: "0.86rem", marginBottom: 8 }}>Registered Studies</h3>
            {studies.length === 0 ? (
              <p style={{ fontSize: "0.84rem", color: "#475569" }}>No studies seeded in database.</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Study ID</th>
                      <th>Type &amp; Species</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {studies.map((st) => (
                      <tr key={st.study_id}>
                        <td className="mono">
                          <strong>{st.study_id}</strong>
                          <div style={{ fontSize: "0.74rem", color: "#475569" }}>{st.title}</div>
                        </td>
                        <td className="mono" style={{ fontSize: "0.78rem" }}>
                          {st.study_type} &middot; {st.species ?? "n/a"}
                        </td>
                        <td className="mono">{st.study_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div>
            <h3 style={{ fontSize: "0.86rem", marginBottom: 8 }}>Evidence Sources</h3>
            {sources.length === 0 ? (
              <p style={{ fontSize: "0.84rem", color: "#475569" }}>No evidence sources seeded in database.</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Source ID</th>
                      <th>Type &amp; Year</th>
                      <th>Reference</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sources.map((src) => (
                      <tr key={src.source_id}>
                        <td className="mono">
                          <strong>{src.source_id}</strong>
                        </td>
                        <td className="mono" style={{ fontSize: "0.78rem" }}>
                          {src.source_type} ({src.publication_year ?? "n/a"})
                        </td>
                        <td style={{ fontSize: "0.78rem" }}>
                          <div>{src.title}</div>
                          <div className="mono" style={{ color: "#475569" }}>
                            {src.doi ? `DOI ${src.doi}` : src.pmid ? `PMID ${src.pmid}` : "internal fixture"}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <h3 style={{ fontSize: "0.86rem", marginBottom: 8 }}>Adjudicated Evidence Claims</h3>
        {claims.length === 0 ? (
          <p style={{ fontSize: "0.84rem", color: "#475569" }}>No evidence claims recorded yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Claim ID</th>
                  <th>Classification &amp; Status</th>
                  <th>Statement &amp; Limitations</th>
                  <th>Context</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody>
                {claims.map((cl) => (
                  <tr key={cl.claim_id}>
                    <td className="mono">
                      <strong>{cl.claim_id}</strong>
                    </td>
                    <td className="mono" style={{ fontSize: "0.76rem" }}>
                      <div>{cl.claim_type}</div>
                      <div>
                        level={cl.evidence_level} &middot; {cl.claim_status}
                      </div>
                    </td>
                    <td style={{ fontSize: "0.8rem" }}>
                      <div>{cl.statement}</div>
                      {cl.limitations && (
                        <div style={{ color: "#7f1d1d", marginTop: 4 }}>
                          <strong>Limitations:</strong> {cl.limitations}
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: "0.76rem" }}>
                      <div>{cl.species ?? "n/a"}</div>
                      <div>{cl.tissue_or_context ?? "n/a"}</div>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn--sm"
                        onClick={() =>
                          onOpenArtifact(
                            `Evidence Claim — ${cl.claim_id}`,
                            JSON.stringify(cl, null, 2),
                            `${cl.claim_id}.json`,
                            `${cl.claim_type} · ${cl.claim_status}`,
                          )
                        }
                      >
                        Claim JSON
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {graph && (
        <div className="card" data-testid="biological-network-card">
          <div className="card__header">
            <h2 className="card__title">
              Biological Network Graph ({graph.nodes.length} Nodes · {graph.edges.length} Candidate Edges)
            </h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <EpistemicBadge level="hypothesis" customLabel={graph.interpretation} />
              <button
                type="button"
                className="btn btn--sm"
                onClick={() =>
                  onOpenArtifact(
                    "Biological Network Graph",
                    JSON.stringify(graph, null, 2),
                    "biological-network-graph.json",
                    graph.interpretation,
                  )
                }
              >
                Inspect Graph JSON
              </button>
            </div>
          </div>

          <div className="grid-2">
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Node ID</th>
                    <th>Label &amp; Type</th>
                    <th>Domains</th>
                  </tr>
                </thead>
                <tbody>
                  {graph.nodes.map((node) => (
                    <tr key={node.node_id}>
                      <td className="mono">
                        <strong>{node.node_id}</strong>
                      </td>
                      <td>
                        <strong>{node.label}</strong>{" "}
                        <span className="chip mono">{node.node_type}</span>
                        {node.description && (
                          <div style={{ fontSize: "0.75rem", color: "#475569" }}>{node.description}</div>
                        )}
                      </td>
                      <td className="mono" style={{ fontSize: "0.76rem" }}>
                        {node.domain_codes.join(", ") || "n/a"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Candidate Route</th>
                    <th>Polarity &amp; Causal Status</th>
                    <th>Source &amp; Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {graph.edges.map((edge) => (
                    <tr key={edge.edge_id}>
                      <td className="mono" style={{ fontSize: "0.78rem" }}>
                        <strong>
                          {edge.source_node_id} &rarr; {edge.target_node_id}
                        </strong>
                        <div style={{ color: "#475569" }}>{edge.relation_type}</div>
                      </td>
                      <td className="mono" style={{ fontSize: "0.76rem" }}>
                        <div>polarity={edge.effect_polarity}</div>
                        <div style={{ color: "#92400e" }}>{edge.causal_status}</div>
                      </td>
                      <td className="mono" style={{ fontSize: "0.76rem" }}>
                        <div>conf={edge.confidence.toFixed(2)}</div>
                        <div>{edge.source_reference}</div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      <div className="grid-2">
        <BenchmarkCard
          title="Variance-Component Benchmarks (REML V4.27)"
          items={vcBenchmarks}
          emptyLabel="No variance-component REML benchmarks saved in database."
          onInspect={(title, item) =>
            onOpenArtifact(
              `${title} — ${item.benchmark_id}`,
              JSON.stringify(item, null, 2),
              `${item.benchmark_id}.json`,
              `digest ${item.benchmark_digest.slice(0, 16)}...`,
            )
          }
        />
        <BenchmarkCard
          title="Profile-Likelihood Benchmarks (CI V4.28)"
          items={plBenchmarks}
          emptyLabel="No profile-likelihood CI benchmarks saved in database."
          onInspect={(title, item) =>
            onOpenArtifact(
              `${title} — ${item.benchmark_id}`,
              JSON.stringify(item, null, 2),
              `${item.benchmark_id}.json`,
              `digest ${item.benchmark_digest.slice(0, 16)}...`,
            )
          }
        />
      </div>

      {rChecks && (
        <div className="card" data-testid="r-reference-checks-card">
          <div className="card__header">
            <h2 className="card__title">External R Reference Validation Matrix (Track 1)</h2>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <EpistemicBadge
                level="derived"
                customLabel={`${rChecks.summary.ready_or_verified} Verified · ${rChecks.summary.blocked_missing_packages} Missing Pkg`}
              />
              <button
                type="button"
                className="btn btn--sm"
                onClick={() =>
                  onOpenArtifact(
                    "External R Reference Checks Matrix",
                    JSON.stringify(rChecks, null, 2),
                    "r-reference-checks.json",
                    `total=${rChecks.summary.total_scripts}`,
                  )
                }
              >
                Inspect R Matrix JSON
              </button>
            </div>
          </div>

          {rChecks.summary.blocked_missing_packages === 0 && rChecks.summary.r_unavailable === 0 ? (
            <div className="alert alert--success" style={{ marginBottom: 12 }}>
              <strong>All R Reference Checks Verified:</strong>{" "}
              <span className="mono">
                {rChecks.summary.ready_or_verified} / {rChecks.summary.total_scripts}
              </span>{" "}
              pinned CRAN/Bioconductor/GitHub reference scripts passed verification (<span className="mono">metafor</span>,{" "}
              <span className="mono">clubSandwich</span>, <span className="mono">pimeta</span>,{" "}
              <span className="mono">cdmeta</span>, <span className="mono">edgemeta</span>,{" "}
              <span className="mono">seqcomp</span>, <span className="mono">DESeq2</span>,{" "}
              <span className="mono">tximport</span>). Benchmarks remain strictly synthetic/exploratory.
            </div>
          ) : (
            <div className="alert alert--warning" style={{ marginBottom: 12 }}>
              <strong>Honest Package &amp; Dependency Reporting:</strong> Scripts whose pinned CRAN/GitHub R
              packages are absent locally (for example <span className="mono">clubSandwich 0.7.0</span>,{" "}
              <span className="mono">edgemeta</span>, <span className="mono">seqcomp 0.3.0</span>) remain
              explicitly flagged as <span className="mono">blocked_missing_packages</span> rather than skipped.
            </div>
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Script ID</th>
                  <th>Environment</th>
                  <th>Status</th>
                  <th>Installed vs Missing Packages</th>
                  <th>Verification Note</th>
                </tr>
              </thead>
              <tbody>
                {rChecks.scripts.map((sc) => (
                  <tr key={sc.script_id}>
                    <td className="mono">
                      <strong>{sc.script_id}</strong>
                      <div style={{ fontSize: "0.74rem", color: "#475569" }}>{sc.relative_path}</div>
                    </td>
                    <td className="mono" style={{ fontSize: "0.76rem" }}>
                      <div>{sc.env_key}</div>
                      <div>{sc.r_version ?? "R missing"}</div>
                    </td>
                    <td>
                      <span className={rStatusClass(sc.status)}>{rStatusLabel(sc.status)}</span>
                    </td>
                    <td className="mono" style={{ fontSize: "0.76rem" }}>
                      <div>installed: {formatPackageMap(sc.installed_packages)}</div>
                      {sc.missing_packages.length > 0 && (
                        <div style={{ color: "#991b1b", fontWeight: 700 }}>
                          missing: {sc.missing_packages.join(", ")}
                        </div>
                      )}
                    </td>
                    <td style={{ fontSize: "0.78rem" }}>{sc.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

