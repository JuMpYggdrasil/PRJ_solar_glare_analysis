import { useState } from "react";

interface IncidenceRiskCounts {
  Exempt: number;
  RG1: number;
  RG2: number;
  RG3: number;
}

interface IncidenceBin {
  angle_start_deg: number;
  count: number;
  risk_counts: IncidenceRiskCounts;
}

interface GlareIncidence {
  minimum_deg: number | null;
  maximum_deg: number | null;
  event_count: number;
  risk_counts: IncidenceRiskCounts;
  bins: IncidenceBin[];
}

export interface ReflectivityCurve {
  array_id: string;
  glass_type: "smooth" | "smooth_arc";
  glass_index: number;
  substrate_refractive_index: number;
  design_wavelength_nm: number;
  angles_deg: number[];
  reflectivity: number[];
  glare_incidence?: GlareIncidence;
}

const COLORS = ["#176b57", "#2874a6", "#b26a1b", "#7c3aed", "#c14b3d"];
const RISK_COLORS = {
  Exempt: "#65a30d",
  RG1: "#facc15",
  RG2: "#f97316",
  RG3: "#b91c1c",
} as const;

function pathForCurve(
  curve: ReflectivityCurve,
  x: (angle: number) => number,
  y: (value: number) => number,
): string {
  return curve.angles_deg.map((angle, index) => (
    `${index === 0 ? "M" : "L"} ${x(angle).toFixed(2)} ${y(curve.reflectivity[index]).toFixed(2)}`
  )).join(" ");
}

export default function ReflectivityView({
  curves,
}: {
  curves: ReflectivityCurve[] | undefined;
}) {
  const [selectedCurveId, setSelectedCurveId] = useState(
    curves?.[0]?.array_id ?? "",
  );
  if (!curves?.length) {
    return (
      <div className="chart-card">
        <h3>Reflectivity versus angle of incidence unavailable</h3>
        <p className="muted">Run a new analysis to calculate the reflectivity curves with the current model.</p>
      </div>
    );
  }

  const width = 720;
  const height = 500;
  const left = 58;
  const right = 20;
  const top = 22;
  const chartBottom = 58;
  const chartHeight = 275;
  const histogramTop = 365;
  const histogramBottom = 448;
  const selectedCurve = curves.find(
    (curve) => curve.array_id === selectedCurveId,
  ) ?? curves[0];
  const glareIncidence = selectedCurve.glare_incidence;
  const maxBinCount = Math.max(
    1,
    ...(glareIncidence?.bins.map((bin) => bin.count) ?? [0]),
  );
  const x = (angle: number) => (
    left + angle / 89 * (width - left - right)
  );
  const y = (value: number) => (
    top + (1 - value) * (chartHeight - top)
  );
  const histogramY = (value: number) => (
    histogramBottom
      - value / maxBinCount * (histogramBottom - histogramTop)
  );
  const minimumX = glareIncidence?.minimum_deg === null
    || glareIncidence?.minimum_deg === undefined
    ? null
    : x(glareIncidence.minimum_deg);
  const maximumX = glareIncidence?.maximum_deg === null
    || glareIncidence?.maximum_deg === undefined
    ? null
    : x(glareIncidence.maximum_deg);
  const xTicks = [0, 15, 30, 45, 60, 75, 89];
  const yTicks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <>
      <div className="chart-card">
        <h3>Reflectivity versus angle of incidence</h3>
        <p className="muted">Solar-weighted PV reflectivity used by the current event calculation. The angle is measured between the sun-facing ray and the PV surface normal.</p>
        <label className="reflectivity-selection">Glare incidence PV
          <select
            value={selectedCurve.array_id}
            onChange={(event) => setSelectedCurveId(event.target.value)}
          >
            {curves.map((curve) => (
              <option key={curve.array_id} value={curve.array_id}>
                {curve.array_id}
              </option>
            ))}
          </select>
        </label>
        {glareIncidence ? (
          <p className="reflectivity-range">
            {glareIncidence.event_count > 0
              ? `${selectedCurve.array_id}: ${glareIncidence.event_count.toLocaleString()} glare events at ${glareIncidence.minimum_deg?.toFixed(2)}°–${glareIncidence.maximum_deg?.toFixed(2)}°`
              : `${selectedCurve.array_id}: No glare events`}
          </p>
        ) : (
          <p className="reflectivity-range">Glare angle aggregate is unavailable for this older job; rerun the analysis to add it.</p>
        )}
        <div className="reflectivity-chart-scroll">
          <svg
            className="reflectivity-chart"
            viewBox={`0 0 ${width} ${height}`}
            role="img"
            aria-label="Solar-weighted PV reflectivity versus angle of incidence"
          >
            {yTicks.map((tick) => (
              <g key={`y-${tick}`}>
                <line className="reflectivity-grid-line" x1={left} x2={width - right} y1={y(tick)} y2={y(tick)} />
                <text className="reflectivity-axis-label" x={left - 9} y={y(tick) + 3} textAnchor="end">{tick.toFixed(2)}</text>
              </g>
            ))}
            {xTicks.map((tick) => (
              <g key={`x-${tick}`}>
                <line className="reflectivity-grid-line" x1={x(tick)} x2={x(tick)} y1={top} y2={chartHeight} />
                <text className="reflectivity-axis-label" x={x(tick)} y={chartHeight + 18} textAnchor="middle">{tick}°</text>
              </g>
            ))}
            {minimumX !== null && maximumX !== null && (
              <g>
                <rect
                  className="reflectivity-glare-band"
                  x={minimumX}
                  y={top}
                  width={Math.max(2, maximumX - minimumX)}
                  height={chartHeight - top}
                >
                  <title>{`Glare incidence range: ${glareIncidence?.minimum_deg?.toFixed(2)}°–${glareIncidence?.maximum_deg?.toFixed(2)}°`}</title>
                </rect>
                <line className="reflectivity-glare-boundary" x1={minimumX} x2={minimumX} y1={top} y2={chartHeight} />
                <line className="reflectivity-glare-boundary" x1={maximumX} x2={maximumX} y1={top} y2={chartHeight} />
              </g>
            )}
            <line className="reflectivity-axis" x1={left} x2={left} y1={top} y2={chartHeight} />
            <line className="reflectivity-axis" x1={left} x2={width - right} y1={chartHeight} y2={chartHeight} />
            <text className="reflectivity-axis-title" x={(left + width - right) / 2} y={chartHeight + 38} textAnchor="middle">Angle of incidence, θi</text>
            <text className="reflectivity-axis-title" transform={`translate(15 ${(top + chartHeight) / 2}) rotate(-90)`} textAnchor="middle">Solar-weighted reflectivity</text>
            {curves.map((curve, index) => (
              <path
                key={curve.array_id}
                d={pathForCurve(curve, x, y)}
                fill="none"
                stroke={COLORS[index % COLORS.length]}
                strokeWidth="2.5"
              />
            ))}
            {glareIncidence?.event_count ? (
              <>
                <text className="reflectivity-histogram-title" x={left} y={histogramTop - 12}>Glare events per 1° bin · {selectedCurve.array_id}</text>
                <line className="reflectivity-axis" x1={left} x2={width - right} y1={histogramBottom} y2={histogramBottom} />
                {glareIncidence.bins.map((bin) => {
                  const binWidth = (width - left - right) / 90;
                  let stacked = 0;
                  return (
                    <g key={bin.angle_start_deg}>
                      {(["Exempt", "RG1", "RG2", "RG3"] as const).map((risk) => {
                        const count = bin.risk_counts[risk];
                        const segmentStart = stacked;
                        stacked += count;
                        return count > 0 ? (
                          <rect
                            key={risk}
                            x={x(bin.angle_start_deg)}
                            y={histogramY(stacked)}
                            width={Math.max(1, binWidth - 0.6)}
                            height={histogramY(segmentStart) - histogramY(stacked)}
                            fill={RISK_COLORS[risk]}
                          >
                            <title>{`${bin.angle_start_deg}°–${bin.angle_start_deg + 1}°: ${bin.count} events (Exempt ${bin.risk_counts.Exempt}, RG1 ${bin.risk_counts.RG1}, RG2 ${bin.risk_counts.RG2}, RG3 ${bin.risk_counts.RG3})`}</title>
                          </rect>
                        ) : null;
                      })}
                    </g>
                  );
                })}
                {xTicks.map((tick) => (
                  <text key={`hist-${tick}`} className="reflectivity-axis-label" x={x(tick)} y={histogramBottom + 18} textAnchor="middle">{tick}°</text>
                ))}
                <text className="reflectivity-axis-label" x={left - 8} y={histogramTop + 4} textAnchor="end">{maxBinCount}</text>
                <text className="reflectivity-axis-label" x={left - 8} y={histogramBottom + 3} textAnchor="end">0</text>
              </>
            ) : null}
          </svg>
        </div>
        <div className="reflectivity-legend">
          {curves.map((curve, index) => (
            <span key={curve.array_id}>
              <i style={{ background: COLORS[index % COLORS.length] }} />
              {curve.array_id} · {curve.glass_type === "smooth_arc" ? "ARC" : "smooth"} · glass/coating n={curve.glass_index.toFixed(4)} · substrate n={curve.substrate_refractive_index.toFixed(4)}
            </span>
          ))}
          <span className="reflectivity-risk-key">
            {(["Exempt", "RG1", "RG2", "RG3"] as const).map((risk) => (
              <span key={risk}><i style={{ background: RISK_COLORS[risk] }} />{risk}</span>
            ))}
          </span>
        </div>
      </div>

      <div className="chart-card reflectivity-explanation">
        <div>
          <h3>How incidence angle and reflectivity relate</h3>
          <ul className="coverage-list">
            <li>The normal is perpendicular to the PV surface. Incidence angle θi is measured from that normal, not from the panel surface.</li>
            <li>For specular reflection, θr equals θi. The plotted value is reflectivity, not a refractive index; the legend shows the configured indices for context.</li>
            <li>Reflectivity generally increases toward grazing incidence. The curve uses the current solar-weighted Fresnel/ARC model from 320–2500 nm.</li>
            <li>The solar-weighted implementation uses the configured ARC index/design wavelength for smooth_arc and wavelength-dispersive Cauchy substrate data rather than the scalar configured substrate index.</li>
          </ul>
        </div>
        <svg
          className="reflectivity-diagram"
          viewBox="0 0 420 260"
          role="img"
          aria-label="Incident and reflected ray with incidence and reflection angles measured from the PV surface normal"
        >
          <defs>
            <marker id="reflectivity-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto">
              <path d="M 0 0 L 8 3.5 L 0 7 Z" fill="#2874a6" />
            </marker>
          </defs>
          <rect x="62" y="192" width="296" height="22" rx="5" fill="#526457" />
          <text x="210" y="235" textAnchor="middle" className="reflectivity-diagram-label">PV reflecting surface</text>
          <line x1="210" y1="190" x2="210" y2="38" stroke="#344a3b" strokeWidth="2" strokeDasharray="7 6" />
          <text x="220" y="48" className="reflectivity-diagram-label">surface normal</text>
          <line x1="66" y1="54" x2="210" y2="190" stroke="#2874a6" strokeWidth="3" markerEnd="url(#reflectivity-arrow)" />
          <line x1="210" y1="190" x2="354" y2="54" stroke="#b26a1b" strokeWidth="3" markerEnd="url(#reflectivity-arrow)" />
          <path d="M 210 122 A 68 68 0 0 0 175 134" fill="none" stroke="#344a3b" strokeWidth="2" />
          <path d="M 210 122 A 68 68 0 0 1 245 134" fill="none" stroke="#344a3b" strokeWidth="2" />
          <text x="165" y="119" className="reflectivity-diagram-angle">θi</text>
          <text x="245" y="119" className="reflectivity-diagram-angle">θr</text>
          <text x="88" y="105" fill="#2874a6" className="reflectivity-diagram-label">incident ray</text>
          <text x="274" y="105" fill="#b26a1b" className="reflectivity-diagram-label">reflected ray</text>
          <text x="210" y="174" textAnchor="middle" className="reflectivity-diagram-label">θi = θr</text>
        </svg>
      </div>
    </>
  );
}
