import type {
  AuthSession,
  BioinformaticsModality,
  BioinformaticsWorkflowsPayload,
  BiologicalContextInput,
  BiologicalNetworkGraphPayload,
  DatasetItem,
  DomainItem,
  DomainStateEvalResponse,
  EvidenceClaimItem,
  EvidenceSourceItem,
  FairStatusPayload,
  Gse134986RiReportDetailPayload,
  Gse134986RiReportsPayload,
  HealthPayload,
  InterventionCatalogPayload,
  InterventionHypothesisRequest,
  Marco6RunRecord,
  MechanismItem,
  MultiOmicsAnalysisItem,
  OrganAtlasEntry,
  OrganAtlasPayload,
  RReferenceChecksPayload,
  ResearchStudyItem,
  RunLineageResponse,
  SimulationModuleSpec,
  SimulationRunRecord,
  SynthesisBenchmarkItem,
  TranscriptomicsAnalysisItem,
  TranscriptomicsAuditItem,
  TranscriptomicsStatusPayload,
  ValidationLayersEvaluateRequest,
  ValidationProtocolItem,
  ValidationRunItem,
} from "../types/medusa";

export class MedusaApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "MedusaApiError";
    this.status = status;
    this.detail = detail;
  }
}

const SESSION_STORAGE_KEY = "medusa.auth.session";

export function loadStoredSession(): AuthSession | null {
  try {
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    return parsed?.accessToken ? parsed : null;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: AuthSession | null): void {
  try {
    if (!session) {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
    }
  } catch {
    // Ignore storage quota or SSR environments without sessionStorage.
  }
}

function normalizePath(path: string): string {
  return path.startsWith("/") ? path : `/${path}`;
}

function parseErrorDetail(body: unknown, fallback: string): string {
  if (typeof body === "string" && body.trim()) return body;
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    return JSON.stringify(detail);
  }
  return fallback;
}

export class MedusaApiClient {
  private readonly baseUrl: string;
  private token: string | null = null;
  private readonly onUnauthorized?: () => void;

  constructor(options?: { baseUrl?: string; token?: string | null; onUnauthorized?: () => void }) {
    const configured =
      options?.baseUrl ??
      (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
      "/api";
    this.baseUrl = configured.replace(/\/+$/, "");
    this.token = options?.token ?? null;
    this.onUnauthorized = options?.onUnauthorized;
  }

  setToken(token: string | null): void {
    this.token = token;
  }

  private buildUrl(path: string): string {
    return `${this.baseUrl}${normalizePath(path)}`;
  }

  private authHeaders(extra?: Record<string, string>): HeadersInit {
    const headers: Record<string, string> = { ...(extra || {}) };
    if (this.token) {
      headers.Authorization = `Bearer ${this.token}`;
    }
    return headers;
  }

  async requestJson<T>(
    path: string,
    init?: RequestInit & { skipAuthCallback?: boolean },
  ): Promise<T> {
    const response = await fetch(this.buildUrl(path), {
      ...init,
      headers: this.authHeaders({
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers as Record<string, string> | undefined),
      }),
    });

    if (!response.ok) {
      let body: unknown = null;
      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        body = await response.json().catch(() => null);
      } else {
        body = await response.text().catch(() => null);
      }
      if (response.status === 401 && !init?.skipAuthCallback && this.onUnauthorized) {
        this.onUnauthorized();
      }
      throw new MedusaApiError(
        response.status,
        parseErrorDetail(body, `HTTP ${response.status} (${response.statusText})`),
        body,
      );
    }

    return (await response.json()) as T;
  }

  async requestText(path: string): Promise<string> {
    const response = await fetch(this.buildUrl(path), {
      headers: this.authHeaders(),
    });
    if (!response.ok) {
      const msg = await response.text().catch(() => response.statusText);
      if (response.status === 401 && this.onUnauthorized) {
        this.onUnauthorized();
      }
      throw new MedusaApiError(response.status, msg || `HTTP ${response.status}`);
    }
    return response.text();
  }

  async requestBlob(path: string): Promise<Blob> {
    const response = await fetch(this.buildUrl(path), {
      headers: this.authHeaders(),
    });
    if (!response.ok) {
      if (response.status === 401 && this.onUnauthorized) {
        this.onUnauthorized();
      }
      throw new MedusaApiError(response.status, `Asset request failed (${response.status})`);
    }
    return response.blob();
  }

  // Public health & Authentication
  getHealth(): Promise<HealthPayload> {
    return this.requestJson<HealthPayload>("/", { skipAuthCallback: true });
  }

  async login(username: string, password: string): Promise<AuthSession> {
    const payload = await this.requestJson<{
      access_token: string;
      token_type: string;
      expires_in: number;
      role: string;
    }>("/auth/token", {
      method: "POST",
      body: JSON.stringify({ username, password }),
      skipAuthCallback: true,
    });
    this.token = payload.access_token;
    return {
      accessToken: payload.access_token,
      username,
      role: payload.role,
      expiresIn: payload.expires_in,
    };
  }

  getMe(): Promise<{ username: string; role: string }> {
    return this.requestJson<{ username: string; role: string }>("/auth/me");
  }

  // System & Core Registry
  getFairStatus(): Promise<FairStatusPayload> {
    return this.requestJson<FairStatusPayload>("/fair/status");
  }

  listDomains(): Promise<DomainItem[]> {
    return this.requestJson<DomainItem[]>("/domains");
  }

  listMechanisms(): Promise<MechanismItem[]> {
    return this.requestJson<MechanismItem[]>("/mechanisms");
  }

  listDatasets(): Promise<{ total_returned: number; items: DatasetItem[] }> {
    return this.requestJson<{ total_returned: number; items: DatasetItem[] }>("/datasets");
  }

  // Atlas & DomainState(t)
  getOrgansAtlas(): Promise<OrganAtlasPayload> {
    return this.requestJson<OrganAtlasPayload>("/biology/organs/atlas");
  }

  getOrganDetail(organKey: string): Promise<OrganAtlasEntry> {
    return this.requestJson<OrganAtlasEntry>(`/biology/organs/atlas/${encodeURIComponent(organKey)}`);
  }

  evaluateDomainState(payload: {
    organ_id: string;
    observed_slots: Record<string, number | string>;
    simulated_slots: Record<string, number | string>;
    longitudinal_perturbation_present: boolean;
    claims_organ_age_or_composite_score: boolean;
  }): Promise<DomainStateEvalResponse> {
    return this.requestJson<DomainStateEvalResponse>("/biology/organs/domain-state/evaluate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  // Simulators: Cellular (Marco 4) & Physiology (Marco 5)
  listCellularModules(): Promise<{ modules: SimulationModuleSpec[] }> {
    return this.requestJson<{ modules: SimulationModuleSpec[] }>("/biology/cellular/modules");
  }

  getCellularModule(moduleCode: string): Promise<SimulationModuleSpec> {
    return this.requestJson<SimulationModuleSpec>(
      `/biology/cellular/modules/${encodeURIComponent(moduleCode)}`,
    );
  }

  listPhysiologyModules(): Promise<{ modules: SimulationModuleSpec[] }> {
    return this.requestJson<{ modules: SimulationModuleSpec[] }>("/biology/physiology/modules");
  }

  getPhysiologyModule(moduleCode: string): Promise<SimulationModuleSpec> {
    return this.requestJson<SimulationModuleSpec>(
      `/biology/physiology/modules/${encodeURIComponent(moduleCode)}`,
    );
  }

  listCellularRuns(): Promise<{ items: SimulationRunRecord[] }> {
    return this.requestJson<{ items: SimulationRunRecord[] }>("/biology/cellular/runs?limit=25");
  }

  listPhysiologyRuns(): Promise<{ items: SimulationRunRecord[] }> {
    return this.requestJson<{ items: SimulationRunRecord[] }>("/biology/physiology/runs?limit=25");
  }

  runSimulation(
    endpoint: string,
    payload: {
      data_scope: "synthetic_only";
      context: BiologicalContextInput;
      duration: number;
      dt: number;
      max_output_points: number;
      initial_state: Record<string, number>;
      parameters: Record<string, number>;
      inputs: Record<string, number>;
      intended_use: string;
      claims: string[];
      assay_qc?: Record<string, unknown>;
    },
  ): Promise<SimulationRunRecord> {
    const cleanPath = endpoint.replace(/^(GET|POST|PUT|PATCH|DELETE)\s+/i, "").trim();
    return this.requestJson<SimulationRunRecord>(cleanPath, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  // Multi-Omics & Transcriptomics (Marco 3)
  listOmicsModalities(): Promise<{ total: number; items: BioinformaticsModality[] }> {
    return this.requestJson<{ total: number; items: BioinformaticsModality[] }>(
      "/bioinformatics/modalities",
    );
  }

  getOmicsWorkflows(): Promise<BioinformaticsWorkflowsPayload> {
    return this.requestJson<BioinformaticsWorkflowsPayload>("/bioinformatics/workflows");
  }

  listMultiOmicsAnalyses(): Promise<{ total: number; items: MultiOmicsAnalysisItem[] }> {
    return this.requestJson<{ total: number; items: MultiOmicsAnalysisItem[] }>(
      "/bioinformatics/analyses",
    );
  }

  getTranscriptomicsStatus(): Promise<TranscriptomicsStatusPayload> {
    return this.requestJson<TranscriptomicsStatusPayload>("/biology/transcriptomics");
  }

  listTranscriptomicsAnalyses(): Promise<{
    total_returned: number;
    items: TranscriptomicsAnalysisItem[];
  }> {
    return this.requestJson<{ total_returned: number; items: TranscriptomicsAnalysisItem[] }>(
      "/biology/transcriptomics/analyses",
    );
  }

  listTranscriptomicsAudits(): Promise<{
    total_returned: number;
    items: TranscriptomicsAuditItem[];
  }> {
    return this.requestJson<{ total_returned: number; items: TranscriptomicsAuditItem[] }>(
      "/biology/transcriptomics/audits",
    );
  }

  // Interventions & Validation Layers 3-4 (Marco 6)
  getInterventionsCatalog(): Promise<InterventionCatalogPayload> {
    return this.requestJson<InterventionCatalogPayload>("/biology/interventions/catalog");
  }

  runInterventionHypothesis(
    payload: InterventionHypothesisRequest,
  ): Promise<Marco6RunRecord> {
    return this.requestJson<Marco6RunRecord>("/biology/interventions/hypotheses/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  evaluateValidationLayers34(
    payload: ValidationLayersEvaluateRequest,
  ): Promise<Marco6RunRecord> {
    return this.requestJson<Marco6RunRecord>("/biology/validation-layers/evaluate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listMarco6Runs(): Promise<{ total: number; items: Marco6RunRecord[] }> {
    return this.requestJson<{ total: number; items: Marco6RunRecord[] }>(
      "/biology/interventions/runs?limit=30",
    );
  }

  getMarco6RunLineage(runId: string): Promise<RunLineageResponse> {
    return this.requestJson<RunLineageResponse>(
      `/biology/interventions/runs/${encodeURIComponent(runId)}/lineage`,
    );
  }

  listValidationProtocols(): Promise<{ total_returned: number; items: ValidationProtocolItem[] }> {
    return this.requestJson<{ total_returned: number; items: ValidationProtocolItem[] }>(
      "/validation-protocols",
    );
  }

  listValidationRuns(): Promise<{ total_returned: number; items: ValidationRunItem[] }> {
    return this.requestJson<{ total_returned: number; items: ValidationRunItem[] }>(
      "/validation-runs",
    );
  }

  getGse134986RiReports(): Promise<Gse134986RiReportsPayload> {
    return this.requestJson<Gse134986RiReportsPayload>(
      "/biology/transcriptomics/gse134986/ri-reports",
    );
  }

  getGse134986RiReportDetail(stage: string): Promise<Gse134986RiReportDetailPayload> {
    return this.requestJson<Gse134986RiReportDetailPayload>(
      `/biology/transcriptomics/gse134986/ri-reports/${encodeURIComponent(stage)}`,
    );
  }

  listStudies(limit = 100): Promise<{ total_returned: number; items: ResearchStudyItem[] }> {
    return this.requestJson<{ total_returned: number; items: ResearchStudyItem[] }>(
      `/studies?limit=${limit}`,
    );
  }

  listEvidenceSources(limit = 100): Promise<{ total_returned: number; items: EvidenceSourceItem[] }> {
    return this.requestJson<{ total_returned: number; items: EvidenceSourceItem[] }>(
      `/evidence-sources?limit=${limit}`,
    );
  }

  listEvidenceClaims(limit = 100): Promise<{ total_returned: number; items: EvidenceClaimItem[] }> {
    return this.requestJson<{ total_returned: number; items: EvidenceClaimItem[] }>(
      `/evidence-claims?limit=${limit}`,
    );
  }

  getBiologicalNetworkGraph(): Promise<BiologicalNetworkGraphPayload> {
    return this.requestJson<BiologicalNetworkGraphPayload>("/biological-network/graph");
  }

  listVarianceComponentBenchmarks(
    limit = 50,
  ): Promise<{ total_returned: number; items: SynthesisBenchmarkItem[] }> {
    return this.requestJson<{ total_returned: number; items: SynthesisBenchmarkItem[] }>(
      `/biological-network/evidence-synthesis/variance-component-benchmarks?limit=${limit}`,
    );
  }

  listProfileLikelihoodBenchmarks(
    limit = 50,
  ): Promise<{ total_returned: number; items: SynthesisBenchmarkItem[] }> {
    return this.requestJson<{ total_returned: number; items: SynthesisBenchmarkItem[] }>(
      `/biological-network/evidence-synthesis/profile-likelihood-benchmarks?limit=${limit}`,
    );
  }

  getRReferenceChecks(): Promise<RReferenceChecksPayload> {
    return this.requestJson<RReferenceChecksPayload>(
      "/biological-network/evidence-synthesis/r-reference-checks",
    );
  }
}

