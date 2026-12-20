import { useEffect, useMemo, useState } from "react";

interface Pair {
  case: string;
  array_id: string;
  receptor_id: string;
  glare_minutes: number;
  sub_panel_glare_minutes?: number[];
  iec_risk_counts?: Record<string, number>;
}

interface Summary {
  pairs: Pair[];
}

interface SitePoint {
  id: string;
  name?: string;
  latitude_deg: number;
  longitude_deg: number;
}

interface StudyConfiguration {
  arrays: SitePoint[];
  receptors: SitePoint[];
}

const riskGroups = ["Exempt", "RG1", "RG2", "RG3"];
const riskColors = ["#4c956c", "#9acd32", "#ffd700", "#ad3131"];

function Figure({ number, title, children }: {
  number: string;
  title: string;
  children: React.ReactNode;
}) {
  return <article className="figure-gallery-card">
    <h3>Figure {number} · {title}</h3>
    {children}
  </article>;
}

function Chart({ title, children }: { title: string; children: React.ReactNode }) {
  return <svg className="figure-svg" viewBox="0 0 360 330" role="img" aria-label={title}>
    {children}
  </svg>;
}

export default function FigureGallery({ apiBase, studyId, summary }: {
  apiBase: string;
  studyId: string;
  summary: Summary;
}) {
  const [study, setStudy] = useState<StudyConfiguration | null>(null);
  const [error, setError] = useState("");
  const [selectedCase, setSelectedCase] = useState("");
  const [selectedArray, setSelectedArray] = useState("all");
  const [selectedReceptor, setSelectedReceptor] = useState("all");

  useEffect(() => {
    const controller = new AbortController();
    setStudy(null);
    setError("");
    async function read<T>(path: string): Promise<T> {
      const response = await fetch(`${apiBase}${path}`, { signal: controller.signal });
      if (!response.ok) throw new Error(`Request failed (${response.status}): ${path}`);
      return response.json() as Promise<T>;
    }
    async function load() {
      const studyResponse = await read<{ configuration: StudyConfiguration }>(`/api/v1/studies/${studyId}`);
      setStudy(studyResponse.configuration);
    }
    void load().catch((reason: unknown) => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not load figure data.");
    });
    return () => controller.abort();
  }, [apiBase, studyId]);

  const cases = useMemo(() => [...new Set(summary.pairs.map((pair) => pair.case))], [summary.pairs]);
  const activeCase = cases.includes(selectedCase) ? selectedCase : cases[0] ?? "";
  const casePairs = summary.pairs.filter((pair) => pair.case === activeCase);
  const arrays = [...new Set(casePairs.map((pair) => pair.array_id))];
  const activeArray = arrays.includes(selectedArray) ? selectedArray : "all";
  const arrayPairs = casePairs.filter((pair) => activeArray === "all" || pair.array_id === activeArray);
  const receptors = [...new Set(arrayPairs.map((pair) => pair.receptor_id))];
  const activeReceptor = receptors.includes(selectedReceptor) ? selectedReceptor : "all";
  const pairs = arrayPairs.filter((pair) => activeReceptor === "all" || pair.receptor_id === activeReceptor);
  const points = study ? [...study.arrays, ...study.receptors] : [];
  const minLat = Math.min(...points.map((point) => point.latitude_deg));
  const maxLat = Math.max(...points.map((point) => point.latitude_deg));
  const minLon = Math.min(...points.map((point) => point.longitude_deg));
  const maxLon = Math.max(...points.map((point) => point.longitude_deg));
  function siteXY(point: SitePoint): [number, number] {
    return [
      30 + (point.longitude_deg - minLon) / Math.max(1e-9, maxLon - minLon) * 300,
      285 - (point.latitude_deg - minLat) / Math.max(1e-9, maxLat - minLat) * 250,
    ];
  }
  const minutesByReceptor = new Map<string, number>();
  for (const pair of pairs) minutesByReceptor.set(pair.receptor_id, (minutesByReceptor.get(pair.receptor_id) ?? 0) + pair.glare_minutes);
  const maxMinutes = Math.max(1, ...minutesByReceptor.values());
  const glarePairs = pairs.filter((pair) => pair.glare_minutes > 0);
  const subPanels = glarePairs.flatMap((pair) => pair.sub_panel_glare_minutes ?? []);
  const subCount = subPanels.reduce((max, count) => Math.max(max, count), 1);
  return <div className="figure-gallery-grid">
    <div className="chart-card figure-controls">
      <p className="muted">Figures use the selected job's calculated results. IEC results are screening estimates, not safety certification.</p>
      <label className="chart-filter">Case <select value={activeCase} onChange={(event) => setSelectedCase(event.target.value)}>{cases.map((item) => <option key={item}>{item}</option>)}</select></label>
      <label className="chart-filter">Array <select value={activeArray} onChange={(event) => setSelectedArray(event.target.value)}><option value="all">All arrays</option>{arrays.map((item) => <option key={item}>{item}</option>)}</select></label>
      <label className="chart-filter">Receptor <select value={activeReceptor} onChange={(event) => setSelectedReceptor(event.target.value)}><option value="all">All receptors</option>{receptors.map((item) => <option key={item}>{item}</option>)}</select></label>
      {error && <p className="error-message" role="alert">{error}</p>}
      {!study && !error && <p role="status">Loading study geometry…</p>}
    </div>
    <Figure number="01" title="Site map">
      {!study ? <p className="muted">Study geometry unavailable.</p> : <Chart title="Study site geometry">
        {study.arrays.map((point) => { const [x, y] = siteXY(point); return <rect key={point.id} x={x - 5} y={y - 5} width="10" height="10" fill="#176b57"><title>{point.id}</title></rect>; })}
        {study.receptors.map((point) => { const [x, y] = siteXY(point); return <circle key={point.id} cx={x} cy={y} r="4" fill="#c14b3d"><title>{point.name ?? point.id}</title></circle>; })}
      </Chart>}
      <p className="muted">Green squares: arrays · red circles: receptors. North is up; latitude and longitude axes are scaled independently.</p>
    </Figure>
    <Figure number="02" title="Glare minutes by receptor">
      {!study ? <p className="muted">Study geometry unavailable.</p> : <Chart title="Glare minutes by receptor">
        {study.receptors.map((point) => { const [x, y] = siteXY(point); const count = minutesByReceptor.get(point.id) ?? 0; return <circle key={point.id} cx={x} cy={y} r={4 + 8 * count / maxMinutes} fill={count ? "#c14b3d" : "#b8c5bb"}><title>{point.name ?? point.id}: {count} pair-minutes</title></circle>; })}
      </Chart>}
      <p className="muted">Maximum: {maxMinutes === 1 && ![...minutesByReceptor.values()].some(Boolean) ? 0 : maxMinutes} pair-minutes.</p>
    </Figure>
    <Figure number="03" title="Glare-producing sub-panels">
      {glarePairs.length === 0 ? <p className="muted">No glare-producing pair for this selection.</p> : glarePairs.map((pair) => <div key={`${pair.array_id}-${pair.receptor_id}`}>
        <p className="muted">{pair.array_id} / {pair.receptor_id}</p>
        {pair.sub_panel_glare_minutes ? <div className="subpanel-strip">{pair.sub_panel_glare_minutes.map((count, index) => <span className="subpanel-segment" key={index} title={`Sub-panel ${index}: ${count} minutes`} style={{ backgroundColor: count ? `hsl(35 75% ${65 - 35 * count / subCount}%)` : "#a8b7ac" }}>{index}</span>)}</div> : <p className="muted">Sub-panel data unavailable; rerun the analysis.</p>}
      </div>)}
    </Figure>
    <Figure number="04" title="IEC-derived risk summary">
      {glarePairs.length === 0 ? <p className="muted">No glare-producing pair for this selection.</p> : glarePairs.map((pair) => <div className="figure-risk-row" key={`${pair.array_id}-${pair.receptor_id}`}>
        <span>{pair.receptor_id} / {pair.array_id}</span>
        {pair.iec_risk_counts ? <div className="iec-risk-track">{riskGroups.map((group, index) => <span key={group} title={`${group}: ${pair.iec_risk_counts?.[group] ?? 0}`} style={{ width: `${(pair.iec_risk_counts?.[group] ?? 0) / Math.max(1, pair.glare_minutes) * 100}%`, background: riskColors[index] }} />)}</div> : <span>Risk data unavailable</span>}
        <strong>{pair.glare_minutes} min</strong>
      </div>)}
      <p className="muted">Green: Exempt · yellow-green: RG1 · yellow: RG2 · red: RG3.</p>
    </Figure>
  </div>;
}
