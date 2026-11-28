import { useCallback, useEffect, useMemo, useState } from "react";
import { loadStoredSession, MedusaApiClient, saveStoredSession } from "./api/client";
import { ArtifactModal } from "./components/ArtifactModal";
import { GovernanceBanner } from "./components/GovernanceBanner";
import { EvidenceSynthesisPanel } from "./components/panels/EvidenceSynthesisPanel";
import { InterventionsPanel } from "./components/panels/InterventionsPanel";
import { OmicsPanel } from "./components/panels/OmicsPanel";
import { OrganAtlasPanel } from "./components/panels/OrganAtlasPanel";
import { OverviewPanel } from "./components/panels/OverviewPanel";
import { SimulatorsPanel } from "./components/panels/SimulatorsPanel";
import { ValidationGatesPanel } from "./components/panels/ValidationGatesPanel";
import type { AuthSession, HealthPayload, PanelId } from "./types/medusa";

const NAV_ITEMS: Array<{ id: PanelId; label: string; hint: string }> = [
  { id: "overview", label: "1. Overview & Auth", hint: "Health, JWT & Epistemology" },
  { id: "atlas", label: "2. 8-Organ Atlas", hint: "DOM-001..016 & DomainState(t)" },
  { id: "simulators", label: "3. 4-Layer Simulators", hint: "Cellular & Physiology RK4" },
  { id: "omics", label: "4. Multi-Omics & GEO", hint: "8 Modalities & GSE134986" },
  { id: "interventions", label: "5. Interventions (E13)", hint: "Spillover, Risks & Contra" },
  { id: "validation", label: "6. Validation & Gates", hint: "Layers 3–4, G0–G5 & FAIR" },
  { id: "synthesis", label: "7. Evidence & Synthesis (M2)", hint: "Claims, Graph, REML & R Audits" },
];

export function App({ initialClient }: { initialClient?: MedusaApiClient } = {}) {
  const [activePanel, setActivePanel] = useState<PanelId>("overview");
  const [session, setSession] = useState<AuthSession | null>(() => loadStoredSession());
  const [health, setHealth] = useState<HealthPayload | null>(null);
  const [modalState, setModalState] = useState<{
    title: string;
    content: string;
    filename: string;
    subtitle?: string;
  } | null>(null);

  const handleUnauthorized = useCallback(() => {
    saveStoredSession(null);
    setSession(null);
    setModalState(null);
    setActivePanel("overview");
  }, []);

  const client = useMemo(() => {
    if (initialClient) {
      initialClient.setToken(session?.accessToken ?? null);
      return initialClient;
    }
    return new MedusaApiClient({
      token: session?.accessToken ?? null,
      onUnauthorized: handleUnauthorized,
    });
  }, [initialClient, session?.accessToken, handleUnauthorized]);

  useEffect(() => {
    let active = true;
    client
      .getHealth()
      .then((h) => {
        if (active) setHealth(h);
      })
      .catch(() => {
        if (active) setHealth(null);
      });
    return () => {
      active = false;
    };
  }, [client]);

  const handleAuthenticated = (next: AuthSession) => {
    client.setToken(next.accessToken);
    saveStoredSession(next);
    setSession(next);
  };

  const handleLogout = () => {
    client.setToken(null);
    saveStoredSession(null);
    setSession(null);
    setModalState(null);
    setActivePanel("overview");
  };

  const openArtifact = (title: string, content: string, filename: string, subtitle?: string) => {
    setModalState({ title, content, filename, subtitle });
  };

  const canWrite = Boolean(
    session && ["researcher", "curator", "admin"].includes(session.role.toLowerCase()),
  );

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-workbench">
        Skip to workbench content
      </a>

      <GovernanceBanner health={health} />

      <div className="workspace-grid">
        <aside className="sidebar" aria-label="MEDUSA Platform Navigation">
          <div className="brand-box">
            <div className="brand-box__kicker">Etapa 15 · Marco 7</div>
            <div className="brand-box__title">MEDUSA Workbench</div>
            <p className="brand-box__sub">Mechanistic &amp; Epistemological Research Platform</p>
          </div>

          <nav aria-label="Scientific Workspaces">
            <ul className="nav-list">
              {NAV_ITEMS.map((item) => {
                const isActive = activePanel === item.id;
                const locked = !session && item.id !== "overview";
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      className={`nav-btn ${isActive ? "nav-btn--active" : ""}`}
                      onClick={() => setActivePanel(item.id)}
                      aria-current={isActive ? "page" : undefined}
                    >
                      <span className="nav-btn__label">
                        {item.label} {locked ? "(Auth)" : ""}
                      </span>
                      <span className="nav-btn__hint">{item.hint}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>

          <div className="session-box" aria-label="Session Status">
            <div>
              <strong>Session:</strong>{" "}
              <span className="mono">{session ? `${session.username} (${session.role})` : "anonymous"}</span>
            </div>
            <div>
              <strong>Alembic:</strong>{" "}
              <span className="mono">{health?.alembic_head ?? "0044_multiomics_bioinformatics_registry"}</span>
            </div>
            {session && (
              <button type="button" className="btn btn--inverse btn--sm" onClick={handleLogout}>
                Sign out
              </button>
            )}
          </div>
        </aside>

        <main id="main-workbench" className="main-content" tabIndex={-1}>
          {activePanel !== "overview" && !session ? (
            <div className="card">
              <div className="card__header">
                <h1 className="card__title">Authentication Required</h1>
              </div>
              <p style={{ margin: "0 0 12px" }}>
                Sign in with a valid JWT session on the Overview panel before querying protected biological,
                multi-omics, simulation, or validation endpoints.
              </p>
              <button type="button" className="btn btn--primary" onClick={() => setActivePanel("overview")}>
                Go to Sign-in Panel
              </button>
            </div>
          ) : (
            <>
              {activePanel === "overview" && (
                <OverviewPanel
                  client={client}
                  health={health}
                  session={session}
                  onAuthenticated={handleAuthenticated}
                  onLogout={handleLogout}
                  onOpenArtifact={openArtifact}
                />
              )}
              {activePanel === "atlas" && (
                <OrganAtlasPanel
                  client={client}
                  canWrite={canWrite}
                  onOpenArtifact={openArtifact}
                />
              )}
              {activePanel === "simulators" && (
                <SimulatorsPanel
                  client={client}
                  canWrite={canWrite}
                  onOpenArtifact={openArtifact}
                />
              )}
              {activePanel === "omics" && (
                <OmicsPanel client={client} onOpenArtifact={openArtifact} />
              )}
              {activePanel === "interventions" && (
                <InterventionsPanel
                  client={client}
                  canWrite={canWrite}
                  onOpenArtifact={openArtifact}
                />
              )}
              {activePanel === "validation" && (
                <ValidationGatesPanel
                  client={client}
                  canWrite={canWrite}
                  onOpenArtifact={openArtifact}
                />
              )}
              {activePanel === "synthesis" && (
                <EvidenceSynthesisPanel client={client} onOpenArtifact={openArtifact} />
              )}
            </>
          )}
        </main>
      </div>

      {modalState && (
        <ArtifactModal
          title={modalState.title}
          subtitle={modalState.subtitle}
          content={modalState.content}
          filename={modalState.filename}
          onClose={() => setModalState(null)}
        />
      )}
    </div>
  );
}

export default App;

