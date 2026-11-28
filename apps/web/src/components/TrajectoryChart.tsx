import { useEffect, useState } from "react";
import type { TrajectoryPoint } from "../types/medusa";
import { EpistemicBadge } from "./EpistemicBadge";

const SERIES_COLORS = [
  "#6d28d9",
  "#0f766e",
  "#1d4ed8",
  "#b45309",
  "#be185d",
  "#334155",
  "#047857",
];

export function TrajectoryChart({
  trajectory,
  stateUnits,
  title,
}: {
  trajectory: TrajectoryPoint[];
  stateUnits?: Record<string, string>;
  title: string;
}) {
  const [hiddenStates, setHiddenStates] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setHiddenStates({});
  }, [title]);

  if (!trajectory.length) {
    return <div className="alert alert--warning">No simulated trajectory points returned.</div>;
  }

  const stateNames = Object.keys(trajectory[0]).filter((k) => k !== "time");

  const visibleStates = stateNames.filter((s) => !hiddenStates[s]);
  const times = trajectory.map((p) => p.time);
  const tMin = Math.min(...times);
  const tMax = Math.max(...times);
  const tSpan = tMax - tMin || 1;

  const allYValues = trajectory.flatMap((pt) =>
    visibleStates.map((s) => (Number.isFinite(pt[s]) ? pt[s] : 0)),
  );
  const yMin = allYValues.length ? Math.min(0, ...allYValues) : 0;
  const rawYMax = allYValues.length ? Math.max(...allYValues) : 1;
  const yMax = rawYMax === yMin ? yMin + 1 : rawYMax * 1.06;
  const ySpan = yMax - yMin || 1;

  const width = 760;
  const height = 270;
  const padL = 52;
  const padR = 18;
  const padT = 18;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const xOf = (t: number) => padL + ((t - tMin) / tSpan) * plotW;
  const yOf = (v: number) => padT + plotH - ((v - yMin) / ySpan) * plotH;

  const toggleState = (stateName: string) => {
    setHiddenStates((prev) => ({ ...prev, [stateName]: !prev[stateName] }));
  };

  return (
    <div className="card card--simulated" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
      <div className="simulated-watermark" role="note" data-testid="simulated-watermark">
        <span>SIMULATED TRAJECTORY — NOT A BIOLOGICAL MEASUREMENT</span>
        <EpistemicBadge level="simulated" />
      </div>

      <div className="card__header" style={{ marginBottom: 0 }}>
        <h3 className="card__title">{title}</h3>
        <span className="mono" style={{ fontSize: "0.78rem", color: "#475569" }}>
          t in [{tMin.toFixed(1)}, {tMax.toFixed(1)}] ({trajectory.length} points)
        </span>
      </div>

      <div className="chip-list" aria-label="Toggle simulated state variables">
        {stateNames.map((name, idx) => {
          const color = SERIES_COLORS[idx % SERIES_COLORS.length];
          const hidden = Boolean(hiddenStates[name]);
          const unit = stateUnits?.[name] ? ` (${stateUnits[name]})` : "";
          return (
            <button
              key={name}
              type="button"
              className="btn btn--sm"
              onClick={() => toggleState(name)}
              aria-pressed={!hidden}
              style={{
                borderColor: color,
                opacity: hidden ? 0.45 : 1,
                background: hidden ? "#f8fafc" : "#ffffff",
              }}
            >
              <span
                aria-hidden="true"
                style={{
                  display: "inline-block",
                  width: 10,
                  height: 10,
                  borderRadius: "50%",
                  backgroundColor: color,
                }}
              />
              <span className="mono">{name}</span>
              {unit && <span style={{ color: "#64748b", fontWeight: 400 }}>{unit}</span>}
            </button>
          );
        })}
      </div>

      <div style={{ width: "100%", overflowX: "auto" }}>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          width="100%"
          height={height}
          role="img"
          aria-label={`Simulated RK4 ODE chart for ${title}. Simulated values are not biological measurements.`}
          style={{ background: "#fcfaff", border: "1px solid #ddd6fe", borderRadius: 8 }}
        >
          {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
            const val = yMin + frac * ySpan;
            const y = yOf(val);
            return (
              <g key={frac}>
                <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="#ede9fe" strokeWidth={1} />
                <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="10" fill="#475569">
                  {val.toFixed(2)}
                </text>
              </g>
            );
          })}

          <line x1={padL} y1={padT + plotH} x2={width - padR} y2={padT + plotH} stroke="#94a3b8" />
          <line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke="#94a3b8" />

          {[0, 0.5, 1].map((frac) => {
            const tVal = tMin + frac * tSpan;
            const x = xOf(tVal);
            return (
              <text key={frac} x={x} y={height - 10} textAnchor="middle" fontSize="10" fill="#475569">
                t={tVal.toFixed(1)}
              </text>
            );
          })}

          {stateNames.map((name, idx) => {
            if (hiddenStates[name]) return null;
            const color = SERIES_COLORS[idx % SERIES_COLORS.length];
            const d = trajectory
              .map((pt, pIdx) => `${pIdx === 0 ? "M" : "L"}${xOf(pt.time).toFixed(2)},${yOf(pt[name] ?? 0).toFixed(2)}`)
              .join(" ");
            return <path key={name} d={d} fill="none" stroke={color} strokeWidth={2.2} />;
          })}
        </svg>
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>State</th>
              <th>Initial (t={trajectory[0].time})</th>
              <th>Final (t={trajectory[trajectory.length - 1].time})</th>
              <th>Net Delta (Simulated)</th>
            </tr>
          </thead>
          <tbody>
            {stateNames.map((name) => {
              const s0 = trajectory[0][name] ?? 0;
              const sEnd = trajectory[trajectory.length - 1][name] ?? 0;
              const delta = sEnd - s0;
              return (
                <tr key={name}>
                  <td className="mono">{name}</td>
                  <td className="mono">{s0.toFixed(4)}</td>
                  <td className="mono">{sEnd.toFixed(4)}</td>
                  <td className="mono">
                    {delta >= 0 ? `+${delta.toFixed(4)}` : delta.toFixed(4)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

