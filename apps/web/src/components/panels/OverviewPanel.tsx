import { useEffect, useState, type FormEvent } from "react";
import type { MedusaApiClient } from "../../api/client";
import type {
  AuthSession,
  DatasetItem,
  DomainItem,
  FairStatusPayload,
  HealthPayload,
  MechanismItem,
} from "../../types/medusa";
import { useArtifactAction } from "../../hooks/useArtifactAction";
import { EpistemicBadge } from "../EpistemicBadge";

export function OverviewPanel({
  client,
  health,
  session,
  onAuthenticated,
  onLogout,
  onOpenArtifact,
}: {
  client: MedusaApiClient;
  health: HealthPayload | null;
  session: AuthSession | null;
  onAuthenticated: (nextSession: AuthSession) => void;
  onLogout: () => void;
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  const [fairStatus, setFairStatus] = useState<FairStatusPayload | null>(null);
  const [domains, setDomains] = useState<DomainItem[]>([]);
  const [mechanisms, setMechanisms] = useState<MechanismItem[]>([]);
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [registryError, setRegistryError] = useState<string | null>(null);
  const { actionError, busyKey, inspectJsonArtifact } = useArtifactAction(onOpenArtifact);

  useEffect(() => {
    if (!session) {
      setFairStatus(null);
      setDomains([]);
      setMechanisms([]);
      setDatasets([]);
      return;
    }
    let active = true;
    setRegistryError(null);
    Promise.all([
      client.getFairStatus(),
      client.listDomains(),
      client.listMechanisms(),
      client.listDatasets(),
    ])
      .then(([fair, doms, mechs, ds]) => {
        if (!active) return;
        setFairStatus(fair);
        setDomains(doms);
        setMechanisms(mechs);
        setDatasets(ds.items);
      })
      .catch((err) => {
        if (!active) return;
        setRegistryError(err instanceof Error ? err.message : "Failed to load Data Core registry.");
      });
    return () => {
      active = false;
    };
  }, [client, session]);

  const handleLogin = async (ev: FormEvent) => {
    ev.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const next = await client.login(username.trim(), password);
      onAuthenticated(next);
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  };

  return (
    <section aria-labelledby="overview-heading" style={{ display: "flex", flexDirection: "column", gap: "18px" }}>
      <div className="panel-header">
        <div>
          <h1 id="overview-heading">MEDUSA Research Platform Overview</h1>
          <p>
            Archival non-clinical workbench enforcing strict epistemological boundaries between observed
            biological measurements, derived statistical audits, estimated parameters, simulated trajectories,
            and speculative hypotheses.
          </p>
        </div>
        <EpistemicBadge level="governance" customLabel="Research Exploration Only" />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Backend API Telemetry</h2>
            <EpistemicBadge level="governance" customLabel={health ? "Online" : "Checking"} />
          </div>
          {health ? (
            <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "160px 1fr", gap: "6px 12px", fontSize: "0.88rem" }}>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Project</dt>
              <dd style={{ margin: 0 }} className="mono">{health.project} ({health.component})</dd>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Core Version</dt>
              <dd style={{ margin: 0 }} className="mono">{health.version}</dd>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Integration</dt>
              <dd style={{ margin: 0 }} className="mono">{health.integration_release}</dd>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Alembic Head</dt>
              <dd style={{ margin: 0 }} className="mono">{health.alembic_head}</dd>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Status</dt>
              <dd style={{ margin: 0 }} className="mono">{health.status}</dd>
              <dt style={{ color: "#475569", fontWeight: 600 }}>Clinical Use</dt>
              <dd style={{ margin: 0 }} className="mono">{String(health.clinical_use)} (hard-locked)</dd>
            </dl>
          ) : (
            <div className="alert alert--warning">
              Waiting for FastAPI backend response on configured endpoint (<span className="mono">/api</span>).
            </div>
          )}
        </div>

        <div className="card">
          <div className="card__header">
            <h2 className="card__title">API Authentication Session (JWT)</h2>
            <EpistemicBadge
              level={session ? "observed" : "governance"}
              customLabel={session ? `Role: ${session.role}` : "Unauthenticated"}
            />
          </div>
          {session ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "10px", fontSize: "0.9rem" }}>
              <div className="alert alert--success">
                Authenticated as <strong className="mono">{session.username}</strong> with role{" "}
                <strong className="mono">{session.role}</strong>. All requests carry Bearer JWT authorization
                into the Data Core audit trail.
              </div>
              <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
                <button type="button" className="btn btn--sm" onClick={onLogout}>
                  Sign out
                </button>
              </div>
            </div>
          ) : (
            <form onSubmit={handleLogin} style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
              <p style={{ margin: 0, fontSize: "0.86rem", color: "#475569" }}>
                Sign in against <span className="mono">POST /auth/token</span> using a local account created via{" "}
                <span className="mono">scripts/create_user.py</span>.
              </p>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="login-username">Username</label>
                  <input
                    id="login-username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="researcher"
                    autoComplete="username"
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="login-password">Password</label>
                  <input
                    id="login-password"
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    required
                  />
                </div>
              </div>
              {authError && <div className="alert alert--danger">{authError}</div>}
              <div>
                <button type="submit" className="btn btn--primary" disabled={authBusy}>
                  {authBusy ? "Signing in..." : "Sign in to MEDUSA"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card__header">
          <h2 className="card__title">Five Epistemological Knowledge Types (docs/229)</h2>
          <EpistemicBadge level="governance" customLabel="Mandatory Visual Separation" />
        </div>
        <div className="grid-3">
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="observed" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Raw assay or cohort measurement. Missing observations stay <span className="mono">not_measured</span>{" "}
              — never silently zeroed.
            </p>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="derived" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Differential expression contrasts, ORA enrichment, VIF/dispersion audits, and Layer 3 QC results.
            </p>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="estimated" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Model parameterizations and uncertainty intervals without claiming clinical biological age.
            </p>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="simulated" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Synthetic RK4 ODE trajectories (Cellular, Tissue, Organ, Inter-Organ). Explicitly labeled as NOT
              biological measurements.
            </p>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="hypothesis" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Etapa 13 candidate interventions with mandatory spillover checks, safety risks, and unresolved
              negative evidence.
            </p>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
            <EpistemicBadge level="governance" />
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#334155" }}>
              Promotion Gates <span className="mono">G0–G5</span> and calibration locks. <span className="mono">G5</span>{" "}
              is permanently blocked under ANVISA RDC 657/2022.
            </p>
          </div>
        </div>
      </div>

      {session && (
        <div className="card">
          <div className="card__header">
            <h2 className="card__title">Data Core Scientific Registry Snapshot</h2>
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <EpistemicBadge level="observed" customLabel={`${datasets.length} Datasets`} />
              <EpistemicBadge level="derived" customLabel={`${domains.length} Domains · ${mechanisms.length} Mechanisms`} />
            </div>
          </div>
          {registryError && <div className="alert alert--danger">{registryError}</div>}
          {actionError && <div className="alert alert--danger" role="alert">{actionError}</div>}
          {fairStatus && (
            <div className="alert alert--info" style={{ marginBottom: "12px" }}>
              FAIR Stack active: <span className="mono">{fairStatus.ro_crate_profile}</span> &middot;{" "}
              <span className="mono">{fairStatus.prov_vocabulary}</span>
            </div>
          )}
          <div className="grid-2">
            <div>
              <h3 style={{ margin: "0 0 8px", fontSize: "0.95rem" }}>Biological Domains (DOM-001..016)</h3>
              <div className="table-wrap" style={{ maxHeight: 260, overflowY: "auto" }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Domain</th>
                      <th>Category</th>
                    </tr>
                  </thead>
                  <tbody>
                    {domains.map((d) => (
                      <tr key={d.id}>
                        <td className="mono">{d.id}</td>
                        <td>{d.name}</td>
                        <td className="mono">{d.category}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h3 style={{ margin: "0 0 8px", fontSize: "0.95rem" }}>Registered Datasets & FAIR Crates</h3>
              {datasets.length === 0 ? (
                <p style={{ fontSize: "0.86rem", color: "#475569" }}>
                  No datasets registered yet in this database. Run <span className="mono">scripts/seed_demo.py</span>{" "}
                  or register via API.
                </p>
              ) : (
                <div className="table-wrap" style={{ maxHeight: 260, overflowY: "auto" }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Dataset</th>
                        <th>Source</th>
                        <th>Status</th>
                        <th>FAIR</th>
                      </tr>
                    </thead>
                    <tbody>
                      {datasets.map((ds) => (
                        <tr key={ds.dataset_id}>
                          <td>
                            <div className="mono">{ds.dataset_id}</div>
                            <div style={{ fontSize: "0.78rem", color: "#475569" }}>{ds.name}</div>
                          </td>
                          <td className="mono">{ds.source_type}</td>
                          <td className="mono">{ds.access_status}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn--sm"
                              disabled={busyKey === `ds-${ds.dataset_id}`}
                              onClick={() =>
                                inspectJsonArtifact(
                                  `ds-${ds.dataset_id}`,
                                  `RO-Crate 1.1 — ${ds.dataset_id}`,
                                  `${ds.dataset_id}-ro-crate.json`,
                                  () =>
                                    client.requestJson<unknown>(
                                      `/fair/datasets/${encodeURIComponent(ds.dataset_id)}/ro-crate`,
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
          </div>
        </div>
      )}
    </section>
  );
}
