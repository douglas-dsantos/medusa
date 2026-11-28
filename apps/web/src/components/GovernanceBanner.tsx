import type { HealthPayload } from "../types/medusa";

export function GovernanceBanner({ health }: { health: HealthPayload | null }) {
  return (
    <header className="gov-strip" role="banner" aria-label="Regulatory Governance Strip">
      <div className="gov-strip__title">
        <span aria-hidden="true">[NON-CLINICAL LOCK]</span>
        <span>MEDUSA Research Workbench — Not For Clinical Diagnosis, Prescription, or Biological Age Scoring</span>
      </div>
      <div className="gov-strip__pills">
        <span className="gov-pill" data-testid="clinical-use-pill">
          clinical_use: {health ? String(health.clinical_use) : "false"}
        </span>
        <span className="gov-pill">release: {health?.integration_release ?? "4.104.0-RI15"}</span>
        <span className="gov-pill">calibration_gate: blocked</span>
        <span className="gov-pill">G5: permanently blocked (ANVISA RDC 657/2022 SaMD)</span>
      </div>
    </header>
  );
}

