import type { EpistemicLevel } from "../types/medusa";

const LABELS: Record<
  EpistemicLevel,
  { prefix: string; label: string; title: string }
> = {
  observed: {
    prefix: "OBS",
    label: "Observed Measurement",
    title: "Empirical measurement recorded in a dataset/assay — never imputed as zero when absent.",
  },
  derived: {
    prefix: "DRV",
    label: "Derived Statistic / QC",
    title: "Deterministic statistical output, differential abundance, or Layer 3 audit result.",
  },
  estimated: {
    prefix: "EST",
    label: "Estimated Parameter / CI",
    title: "Inferred value with bounded uncertainty; uncalibrated against human cohorts.",
  },
  simulated: {
    prefix: "SIM",
    label: "Simulated Model Output",
    title: "Synthetic ODE/mechanistic model trajectory — NOT a biological or clinical measurement.",
  },
  hypothesis: {
    prefix: "HYP",
    label: "Mechanistic Hypothesis",
    title: "Exploratory intervention/mechanistic conjecture awaiting orthogonal replication.",
  },
  governance: {
    prefix: "GOV",
    label: "Governance / Gate",
    title: "Regulatory, calibration, anti-leakage, or safety boundary state.",
  },
};

export function EpistemicBadge({
  level,
  customLabel,
}: {
  level: EpistemicLevel;
  customLabel?: string;
}) {
  const meta = LABELS[level];
  return (
    <span
      className={`epi-badge epi-badge--${level}`}
      title={meta.title}
      data-epistemic-level={level}
    >
      <span aria-hidden="true">[{meta.prefix}]</span>
      <span>{customLabel ?? meta.label}</span>
    </span>
  );
}

