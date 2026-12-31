import { useEffect, useMemo, useState } from "react";
import FigureGallery from "./FigureGallery";
import ObstacleEditor from "./ObstacleEditor";
import ReflectivityView from "./ReflectivityView";
import type { ReflectivityCurve } from "./ReflectivityView";
import { countAxisScale } from "./chartAxes";
import {
  generateContourReceptors,
  panelSubPanelFootprintsLocal,
  pointFromLocal,
} from "./contourGrid";
import type { ContourGridResult } from "./contourGrid";
import {
  buildContourLayers,
  CONTOUR_RISK_COLOR,
} from "./contourVisualization";
import { buildReceptorPayload } from "./studyPayload";
import {
  CircleMarker,
  MapContainer,
  Polygon,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";
import type { LatLngTuple } from "leaflet";
import {
  createConfigBundleArchive,
  validateConfigBundle,
} from "./configBundle";
import type { StudySettings, WorkspaceConfigBundle } from "./configBundle";
import {
  createReceptorGroupColors,
  receptorGroupColor,
  receptorGroupName,
} from "./receptorGroupColors";
import {
  DEFAULT_PANEL_HEIGHT_AGL_M,
  DEFAULT_PANEL_PLACEMENT,
  DEFAULT_BOX_PLACEMENT,
  DEFAULT_CYLINDER_PLACEMENT,
  DEFAULT_OBSTACLE_PLACEMENT,
  boxFootprint,
  cylinderFootprint,
  validateObstacleFeature,
  parseGeoJsonFeatures,
  toGeoJson,
} from "./geojson";
import type {
  MapFeature,
  MapFeatureKind,
  BoxObstaclePlacement,
  CylinderObstaclePlacement,
  MeshObstaclePlacement,
  PanelPlacement,
} from "./geojson";

interface ApiAsset {
  id: string;
  file_name: string;
  format: "glb" | "gltf";
  size_bytes: number;
}

interface ImportedConfigBundle {
  bundle: WorkspaceConfigBundle;
  asset: ApiAsset | null;
}

interface PairSummary {
  case: string;
  array_id: string;
  receptor_id: string;
  glare_minutes: number;
  peak_reflected_irradiance_w_m2: number;
  peak_timestamp: string | null;
  panel_center_distance_m: number;
  sub_panel_groups?: number;
  sub_panel_length_m?: number;
  sub_panel_glare_minutes?: number[];
  iec_worst_risk?: string | null;
  iec_risk_counts?: Record<string, number>;
  iec_blue_branch_counts?: Record<string, number>;
  iec_min_tmax_thermal_s?: number | null;
  iec_min_tmax_blue_s?: number | null;
  iec_tmax_blue_status?: "finite" | "unbounded" | "not_applicable";
  iec_blue_tmax_unbounded_event_count?: number;
  iec_peak_thermal_radiance_w_sr_m2?: number | null;
  icnirp_peak_thermal_elv_ratio?: number | null;
  icnirp_thermal_elv_exceeded?: boolean;
}

interface DailyEventCount {
  date: string;
  count: number;
}

interface CalendarHeatmapCell {
  date: string;
  half_hour: number;
  count: number;
}

interface CalendarIecHeatmapCell {
  date: string;
  half_hour: number;
  risk: (typeof IEC_RISK_GROUPS)[number];
  risk_counts: Record<(typeof IEC_RISK_GROUPS)[number], number>;
}

interface SunPathPoint {
  timestamp: string;
  day_of_year: number;
  azimuth_deg: number;
  elevation_deg: number;
}

interface SunPathReferenceDay {
  date: string;
  points: SunPathPoint[];
}

const SUN_PATH_REFERENCE_COLORS = ["#176b57", "#c14b3d", "#4c65a8"] as const;

interface IecSpectralPlot {
  wavelength_nm: number[];
  direct_spectrum_w_m2_nm: number[];
  blue_weight: number[];
  thermal_weight: number[];
  blue_weighted_spectrum: number[];
  thermal_weighted_spectrum: number[];
  weights: {
    k_blue: number;
    k_thermal_iec: number;
    k_thermal_icnirp: number;
  };
}

interface IecAssessment {
  edition: string;
  reference_spectrum: string;
  reflectance_model: string;
  clear_sky_dni_model: {
    name: string;
    linke_turbidity: number | null;
    linke_turbidity_source: string;
  };
  icnirp_crosscheck: string;
  risk_group_counts_by_case: Record<string, Record<string, number>>;
  spectral_plot: IecSpectralPlot;
}

interface JobSummary {
  model_version: string;
  event_count: number;
  sample_count: number;
  hourly_event_counts: number[];
  daily_event_counts?: DailyEventCount[];
  calendar_heatmap?: CalendarHeatmapCell[];
  calendar_heatmap_iec?: CalendarIecHeatmapCell[];
  sun_path_points?: SunPathPoint[];
  sun_path_reference_days?: SunPathReferenceDay[];
  sun_position_counts?: number[][];
  pairs: PairSummary[];
  iec_assessment?: IecAssessment;
  reflectivity_curves?: ReflectivityCurve[];
  limitations: string[];
}

interface ApiJob {
  id: string;
  study_id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  progress: number;
  error: string | null;
  summary: JobSummary | null;
}

interface ContourSettings {
  spacingM: string;
  marginM: string;
  receiverHeightM: string;
  maxReceptors: string;
  excludeInsidePanels: boolean;
}

interface GlareEvent {
  timestamp: string;
  case: string;
  array_id: string;
  receptor_id: string;
  solar_azimuth_deg: number;
  solar_elevation_deg: number;
  dni_w_m2: number;
  incidence_deg: number;
  reflectivity: number;
  atmospheric_transmittance: number;
  reflected_irradiance_w_m2: number;
  distance_m: number;
  sub_panel_index?: number;
  iec_risk_eye?: string;
  iec_blue_branch?: "small_source_irradiance" | "extended_source_radiance";
  iec_tmax_thermal_s?: number;
  iec_tmax_blue_s?: number | null;
  iec_tmax_blue_status?: "finite" | "unbounded";
  icnirp_thermal_elv_ratio?: number;
}

type ResultsTab =
  | "overview"
  | "site-map"
  | "contour-map"
  | "sub-panels"
  | "time-patterns"
  | "sun-position"
  | "events"
  | "iec"
  | "reflectivity"
  | "figure-gallery"
  | "model-notes";

type WorkspaceTab = "map" | "results";
type MapTool = "select" | MapFeatureKind;

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
const INITIAL_CENTER: LatLngTuple = [13.7563, 100.5018];
const EARTH_RADIUS_M = 6_371_000;
const RESULTS_TABS: Array<{ id: ResultsTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "site-map", label: "Site map" },
  { id: "sub-panels", label: "Sub-panels" },
  { id: "time-patterns", label: "Time patterns" },
  { id: "sun-position", label: "Sun position" },
  { id: "events", label: "Events" },
  { id: "iec", label: "IEC / ICNIRP" },
  { id: "reflectivity", label: "Reflectivity" },
  { id: "figure-gallery", label: "Figures 01–04" },
  { id: "model-notes", label: "Model notes" },
];

const IEC_RISK_GROUPS = ["Exempt", "RG1", "RG2", "RG3"] as const;
const IEC_RISK_COLORS: Record<(typeof IEC_RISK_GROUPS)[number], string> = {
  Exempt: "#4b8f65",
  RG1: "#9acd32",
  RG2: "#ffd700",
  RG3: "#b83232",
};

function exposureTimeLabel(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return "—";
  if (seconds < 1) return `${seconds.toPrecision(2)} s`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

function blueBranchLabel(branch: GlareEvent["iec_blue_branch"]): string {
  if (branch === "small_source_irradiance") return "Small source · E_B";
  if (branch === "extended_source_radiance") return "Extended source · L_B";
  return "—";
}

function blueTmaxLabel(
  seconds: number | null | undefined,
  status: GlareEvent["iec_tmax_blue_status"] | PairSummary["iec_tmax_blue_status"],
): string {
  if (status === "unbounded") return "No finite limit";
  return exposureTimeLabel(seconds);
}

function chartLinePath(
  wavelengths: number[],
  values: number[],
  xMin: number,
  xMax: number,
  yMax: number,
): string {
  const left = 42;
  const top = 12;
  const width = 620;
  const height = 190;
  const points = wavelengths.flatMap((wavelength, index) => {
    const value = values[index];
    if (
      wavelength < xMin ||
      wavelength > xMax ||
      !Number.isFinite(value)
    ) return [];
    const x = left + ((wavelength - xMin) / (xMax - xMin)) * width;
    const y = top + height - (Math.min(value, yMax) / yMax) * height;
    return [`${x.toFixed(1)},${y.toFixed(1)}`];
  });
  return points.length ? `M${points.join(" L")}` : "";
}

function chartLogLinePath(
  wavelengths: number[],
  values: number[],
  xMin: number,
  xMax: number,
  logMin: number,
  logMax: number,
): string {
  const left = 42;
  const top = 12;
  const width = 620;
  const height = 190;
  const points = wavelengths.flatMap((wavelength, index) => {
    const value = values[index];
    if (
      wavelength < xMin ||
      wavelength > xMax ||
      !Number.isFinite(value)
    ) return [];
    const logValue = value > 0
      ? Math.max(logMin, Math.min(logMax, Math.log10(value)))
      : logMin;
    const x = left + ((wavelength - xMin) / (xMax - xMin)) * width;
    const y = top + height -
      ((logValue - logMin) / Math.max(1, logMax - logMin)) * height;
    return [`${x.toFixed(1)},${y.toFixed(1)}`];
  });
  return points.length ? `M${points.join(" L")}` : "";
}

function spectralLogRange(series: number[][], forcedMinimum?: number) {
  const positiveValues = series.flatMap((values) => values.filter((value) => value > 0));
  const maximum = Math.max(1e-12, ...positiveValues);
  const minimum = Math.min(maximum, ...positiveValues);
  const logMaximum = Math.ceil(Math.log10(maximum));
  const logMinimum = forcedMinimum ?? Math.min(
    logMaximum - 1,
    Math.floor(Math.log10(Math.max(1e-300, minimum))),
  );
  const step = Math.max(1, Math.ceil((logMaximum - logMinimum) / 4));
  const ticks: number[] = [];
  for (let exponent = logMaximum; exponent >= logMinimum; exponent -= step) {
    ticks.push(exponent);
  }
  if (ticks[ticks.length - 1] !== logMinimum) ticks.push(logMinimum);
  return { logMinimum, logMaximum, ticks };
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    let detail = `API returned ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      detail = `API returned ${response.status}`;
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

async function apiBytes(path: string): Promise<Uint8Array> {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    let detail = `API returned ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      detail = `API returned ${response.status}`;
    }
    throw new Error(detail);
  }
  return new Uint8Array(await response.arrayBuffer());
}

function siteTimestamp(value: string, timezone: string): string {
  const [year, month, day, hour, minute] = value.split(/[-T:]/).map(Number);
  const targetUtc = Date.UTC(year, month - 1, day, hour, minute);
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  let epoch = targetUtc;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const parts = Object.fromEntries(
      formatter.formatToParts(new Date(epoch)).map((part) => [part.type, part.value]),
    );
    const localAsUtc = Date.UTC(
      Number(parts.year),
      Number(parts.month) - 1,
      Number(parts.day),
      Number(parts.hour),
      Number(parts.minute),
    );
    epoch = targetUtc - (localAsUtc - epoch);
  }
  return new Date(epoch).toISOString();
}

function caseLabel(baseName: string, panelCount: number, index: number): string {
  if (panelCount === 1) return baseName;
  if (baseName === "Case 1") return `Case ${index + 1}`;
  return `${baseName} ${index + 1}`;
}

function featureGroupName(kind: MapFeatureKind, name: string): string {
  return kind === "receptor" ? receptorGroupName(name) : receptorGroupName(name);
}

function receptorHeightValue(feature: MapFeature, fallback: string): number {
  if (feature.heightAglM != null) return feature.heightAglM;
  const fallbackValue = fallback.trim() === "" ? NaN : Number(fallback);
  return fallbackValue;
}

function receptorHeightLabel(height: number): string {
  return Number.isFinite(height) && height >= 0
    ? `${height} m AGL`
    : "Enter a valid height";
}

function featureHeightValue(
  feature: MapFeature,
  fallback: string,
): number {
  return receptorHeightValue(feature, fallback);
}

function panelPlacementValue(feature: MapFeature): PanelPlacement {
  if (!feature.panel) throw new Error(`PV location '${feature.name}' is missing panel settings.`);
  return feature.panel;
}

function obstacleFootprint(feature: MapFeature, referenceLatitude: number): LatLngTuple[] | null {
  const placement = feature.obstacle;
  if (placement?.shape === "box") return boxFootprint(feature.point, placement, referenceLatitude);
  if (placement?.shape === "cylinder") return cylinderFootprint(feature.point, placement, referenceLatitude);
  return null;
}

function panelLongAxisEndpoints(
  center: LatLngTuple,
  lengthM: number,
  azimuthDeg: number,
  tiltDeg: number,
): [LatLngTuple, LatLngTuple] | null {
  if (
    !Number.isFinite(lengthM) ||
    lengthM <= 0 ||
    !Number.isFinite(azimuthDeg) ||
    !Number.isFinite(tiltDeg)
  ) return null;
  const azimuth = azimuthDeg * Math.PI / 180;
  const eastAxis = Math.abs(tiltDeg) <= 1e-12 ? 0 : Math.cos(azimuth);
  const northAxis = Math.abs(tiltDeg) <= 1e-12 ? 1 : -Math.sin(azimuth);
  const halfLength = lengthM / 2;
  const latitude = center[0] * Math.PI / 180;
  const metersToLatitude = 180 / (Math.PI * EARTH_RADIUS_M);
  const metersToLongitude = 180 / (Math.PI * EARTH_RADIUS_M * Math.cos(latitude));
  const offsetLatitude = northAxis * halfLength * metersToLatitude;
  const offsetLongitude = eastAxis * halfLength * metersToLongitude;
  return [
    [center[0] - offsetLatitude, center[1] - offsetLongitude],
    [center[0] + offsetLatitude, center[1] + offsetLongitude],
  ];
}

function PanelSubPanelLayout({
  feature,
  referenceLatitude,
  referenceLongitude,
  keyPrefix,
}: {
  feature: MapFeature;
  referenceLatitude: number;
  referenceLongitude: number;
  keyPrefix: string;
}) {
  if (feature.kind !== "panel" || !feature.panel) return null;
  let footprints: [number, number][][];
  try {
    footprints = panelSubPanelFootprintsLocal(
      feature,
      referenceLatitude,
      referenceLongitude,
    );
  } catch {
    return null;
  }
  return (
    <>
      {footprints.map((footprint, index) => {
        const positions = footprint.map((point) =>
          pointFromLocal(point, referenceLatitude, referenceLongitude),
        );
        return (
          <Polygon
            key={`${keyPrefix}-${feature.id}-sub-panel-${index}`}
            positions={positions}
            pathOptions={{
              color: "#8a5a0a",
              fillColor: index % 2 === 0 ? "#facc15" : "#fde68a",
              fillOpacity: 0.24,
              opacity: 0.95,
              weight: 2,
              interactive: false,
            }}
          >
            {(index === 0 || index === footprints.length - 1) && (
              <Tooltip
                permanent
                direction="center"
                className="sub-panel-label"
                opacity={0.9}
              >
                SP{index + 1}
              </Tooltip>
            )}
          </Polygon>
        );
      })}
    </>
  );
}

function MapEditor({
  onAdd,
  enabled,
}: {
  onAdd: (point: [number, number]) => void;
  enabled: boolean;
}) {
  useMapEvents({
    click(event) {
      const target = event.originalEvent.target;
      if (
        enabled &&
        (!(target instanceof Element) ||
          !target.closest(".leaflet-interactive"))
      ) {
        onAdd([event.latlng.lat, event.latlng.lng]);
      }
    },
  });
  return null;
}

function MapVisibility({ active }: { active: boolean }) {
  const map = useMap();
  useEffect(() => {
    if (!active) return;
    const frame = window.requestAnimationFrame(() => map.invalidateSize());
    return () => window.cancelAnimationFrame(frame);
  }, [active, map]);
  return null;
}

function MapFocus({
  center,
  features,
  revision,
}: {
  center: LatLngTuple;
  features: MapFeature[];
  revision: number;
}) {
  const map = useMap();
  useEffect(() => {
    if (revision > 0) {
      if (features.length > 0) {
        const footprintPoints = features.flatMap((feature) =>
          feature.kind === "panel"
            ? (() => {
                const panel = panelPlacementValue(feature);
                return (
                  panelLongAxisEndpoints(
                    feature.point,
                    panel.lengthM,
                    panel.azimuthDeg,
                    panel.tiltDeg,
                  ) ?? [feature.point]
                );
              })()
            : [feature.point],
        );
        map.fitBounds(
          [center, ...footprintPoints],
          { padding: [40, 40], maxZoom: 13 },
        );
      } else {
        map.setView(center, 14);
      }
    }
  }, [map, revision]);
  return null;
}

function settingDefaults(): StudySettings {
  return {
    projectName: "Synthetic az098 E903 demonstration",
    caseName: "az098_e903_t15",
    latitude: "13.7563",
    longitude: "100.5018",
    siteAltitudeM: "10",
    siteTemperatureC: "25",
    linkeTurbidity: "3.5",
    timezone: "Asia/Bangkok",
    start: "2025-01-01T00:00",
    end: "2026-01-01T00:00",
    minimumDni: "10",
    attenuation: "beer_lambert",
    visibility: "20",
    attenuationWavelength: "550",
    receptorHeight: "40",
  };
}

function contourSettingDefaults(): ContourSettings {
  return {
    spacingM: "200",
    marginM: "2000",
    receiverHeightM: "0",
    maxReceptors: "2500",
    excludeInsidePanels: true,
  };
}

function contourNumber(value: string): number {
  return value.trim() === "" ? Number.NaN : Number(value);
}

export default function App() {
  const [tool, setTool] = useState<MapTool>("select");
  const [obstacleShape, setObstacleShape] = useState<"box" | "cylinder" | "mesh">("box");
  const [features, setFeatures] = useState<MapFeature[]>([]);
  const [settings, setSettings] = useState<StudySettings>(settingDefaults);
  const [contourSettings, setContourSettings] = useState<ContourSettings>(
    contourSettingDefaults,
  );
  const [apiStatus, setApiStatus] = useState("Checking API…");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [asset, setAsset] = useState<ApiAsset | null>(null);
  const [job, setJob] = useState<ApiJob | null>(null);
  const [contourResultReceptors, setContourResultReceptors] = useState<MapFeature[]>(
    [],
  );
  const [contourResultSpacingM, setContourResultSpacingM] = useState<number | null>(
    null,
  );
  const [events, setEvents] = useState<GlareEvent[]>([]);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [resultsTab, setResultsTab] = useState<ResultsTab>("overview");
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>("map");
  const [editingReceptorId, setEditingReceptorId] = useState<string | null>(null);
  const [editingPanelId, setEditingPanelId] = useState<string | null>(null);
  const [editingObstacleId, setEditingObstacleId] = useState<string | null>(null);
  const [mapCaseFilter, setMapCaseFilter] = useState("all");
  const [subPanelCaseFilter, setSubPanelCaseFilter] = useState("all");
  const [subPanelArrayFilter, setSubPanelArrayFilter] = useState("all");
  const [subPanelReceptorFilter, setSubPanelReceptorFilter] = useState("all");
  const [mapRevision, setMapRevision] = useState(0);
  const center = useMemo<LatLngTuple>(
    () => [Number(settings.latitude), Number(settings.longitude)],
    [settings.latitude, settings.longitude],
  );

  const receptors = features.filter((feature) => feature.kind === "receptor");
  const panels = features.filter((feature) => feature.kind === "panel");
  const obstacles = features.filter((feature) => feature.kind === "obstacle");
  const contourPreview = useMemo<{
    result: ContourGridResult | null;
    error: string;
  }>(() => {
    try {
      return {
        result: generateContourReceptors(
          panels,
          Number(settings.latitude),
          Number(settings.longitude),
          {
            spacingM: contourNumber(contourSettings.spacingM),
            marginM: contourNumber(contourSettings.marginM),
            receiverHeightM: contourNumber(contourSettings.receiverHeightM),
            maxReceptors: contourNumber(contourSettings.maxReceptors),
            excludeInsidePanels: contourSettings.excludeInsidePanels,
          },
        ),
        error: "",
      };
    } catch (reason) {
      return {
        result: null,
        error: reason instanceof Error
          ? reason.message
          : "Could not create contour receptors.",
      };
    }
  }, [
    features,
    settings.latitude,
    settings.longitude,
    contourSettings.spacingM,
    contourSettings.marginM,
    contourSettings.receiverHeightM,
    contourSettings.maxReceptors,
    contourSettings.excludeInsidePanels,
  ]);
  const resultFeatures = useMemo(
    () => contourResultReceptors.length > 0
      ? [
          ...features.filter((feature) => feature.kind !== "receptor"),
          ...contourResultReceptors,
        ]
      : features,
    [contourResultReceptors, features],
  );
  const contourResultReceptorIds = useMemo(
    () => new Set(contourResultReceptors.map((receptor) => receptor.id)),
    [contourResultReceptors],
  );
  const availableResultTabs = useMemo(
    () => contourResultReceptors.length > 0
      ? [
          ...RESULTS_TABS.slice(0, 2),
          { id: "contour-map" as const, label: "Contour map" },
          ...RESULTS_TABS.slice(2),
        ]
      : RESULTS_TABS,
    [contourResultReceptors.length],
  );
  const receptorGroups = useMemo(() => {
    const groups = new Map<string, MapFeature[]>();
    for (const receptor of receptors) {
      const group = receptorGroupName(receptor.name);
      groups.set(group, [...(groups.get(group) ?? []), receptor]);
    }
    return [...groups.entries()].map(([name, members]) => ({ name, members }));
  }, [features]);
  const receptorGroupColors = useMemo(
    () => createReceptorGroupColors(receptors.map((receptor) => receptor.name)),
    [features],
  );
  const panelGroups = useMemo(() => {
    const groups = new Map<string, MapFeature[]>();
    for (const panel of panels) {
      const group = featureGroupName(panel.kind, panel.name);
      groups.set(group, [...(groups.get(group) ?? []), panel]);
    }
    return [...groups.entries()].map(([name, members]) => ({ name, members }));
  }, [features]);
  const editingReceptor = editingReceptorId === null
    ? undefined
    : features.find(
        (feature) =>
          feature.id === editingReceptorId && feature.kind === "receptor",
      );
  const editingPanel = editingPanelId === null
    ? undefined
    : features.find(
        (feature) =>
          feature.id === editingPanelId && feature.kind === "panel",
      );
  const editingObstacle = editingObstacleId === null
    ? undefined
    : features.find(
        (feature) =>
          feature.id === editingObstacleId && feature.kind === "obstacle",
      );

  const hourlyCounts = useMemo(() => {
    if (job?.summary) return job.summary.hourly_event_counts;
    const counts = Array.from({ length: 24 }, () => 0);
    for (const event of events) {
      counts[new Date(event.timestamp).getHours()] += 1;
    }
    return counts;
  }, [events, job?.summary]);
  const maxHourlyCount = Math.max(1, ...hourlyCounts);
  const resultCases = useMemo(
    () => [...new Set((job?.summary?.pairs ?? []).map((pair) => pair.case))],
    [job?.summary?.pairs],
  );
  const resultArrays = useMemo(
    () => [...new Set((job?.summary?.pairs ?? []).map((pair) => pair.array_id))],
    [job?.summary?.pairs],
  );
  const subPanelResultReceptors = useMemo(
    () => [
      ...new Set(
        (job?.summary?.pairs ?? [])
          .filter(
            (pair) =>
              pair.glare_minutes > 0 &&
              (subPanelCaseFilter === "all" || pair.case === subPanelCaseFilter) &&
              (subPanelArrayFilter === "all" || pair.array_id === subPanelArrayFilter),
          )
          .map((pair) => pair.receptor_id),
      ),
    ],
    [
      job?.summary?.pairs,
      subPanelArrayFilter,
      subPanelCaseFilter,
    ],
  );
  const mapReceptorMinutes = useMemo(() => {
    const counts = new Map<string, number>();
    for (const pair of job?.summary?.pairs ?? []) {
      if (mapCaseFilter !== "all" && pair.case !== mapCaseFilter) continue;
      counts.set(pair.receptor_id, (counts.get(pair.receptor_id) ?? 0) + pair.glare_minutes);
    }
    return counts;
  }, [job?.summary?.pairs, mapCaseFilter]);
  const contourLayers = useMemo(
    () => buildContourLayers(
      contourResultReceptors,
      job?.summary?.pairs ?? [],
      mapCaseFilter,
      contourResultSpacingM ?? 0,
      Number(settings.latitude),
    ),
    [
      contourResultReceptors,
      contourResultSpacingM,
      job?.summary?.pairs,
      mapCaseFilter,
      settings.latitude,
    ],
  );
  const selectedSubPanelPairs = useMemo(
    () =>
      (job?.summary?.pairs ?? []).filter(
        (pair) =>
          (subPanelCaseFilter === "all" || pair.case === subPanelCaseFilter) &&
          (subPanelArrayFilter === "all" || pair.array_id === subPanelArrayFilter) &&
          (subPanelReceptorFilter === "all" || pair.receptor_id === subPanelReceptorFilter),
      ),
    [
      job?.summary?.pairs,
      subPanelArrayFilter,
      subPanelCaseFilter,
      subPanelReceptorFilter,
    ],
  );
  const subPanelGroupCount = Math.max(
    1,
    ...selectedSubPanelPairs.map((pair) => pair.sub_panel_groups ?? 1),
  );
  const subPanelMinutes = Array.from({ length: subPanelGroupCount }, (_, index) =>
    selectedSubPanelPairs.reduce(
      (total, pair) => total + (pair.sub_panel_glare_minutes?.[index] ?? 0),
      0,
    ),
  );
  const subPanelMaxMinutes = Math.max(1, ...subPanelMinutes);
  const subPanelTotalMinutes = subPanelMinutes.reduce((total, count) => total + count, 0);
  const selectedPanelLength = selectedSubPanelPairs[0]?.sub_panel_length_m ?? 0;
  const dailyCounts = job?.summary?.daily_event_counts ?? [];
  const maxDailyCount = Math.max(1, ...dailyCounts.map((day) => day.count));
  const dailyAxis = countAxisScale(maxDailyCount);
  const heatmapCells = job?.summary?.calendar_heatmap ?? [];
  const maxHeatmapCount = Math.max(1, ...heatmapCells.map((cell) => cell.count));
  const iecHeatmapCells = job?.summary?.calendar_heatmap_iec ?? [];
  const heatmapPlotWidth = Math.max(500, dailyCounts.length * 2);
  const heatmapCellWidth = heatmapPlotWidth / Math.max(1, dailyCounts.length);
  const sunPositionCounts = job?.summary?.sun_position_counts ?? [];
  const maxSunPositionCount = Math.max(1, ...sunPositionCounts.flat());
  const iecAssessment = job?.summary?.iec_assessment;
  const iecPairs = job?.summary?.pairs.filter((pair) => pair.glare_minutes > 0) ?? [];
  const icnirpMaxRatio = Math.max(
    1.1,
    ...iecPairs.map((pair) => (pair.icnirp_peak_thermal_elv_ratio ?? 0) * 1.1),
  );
  const icnirpThresholdPercent = 100 / icnirpMaxRatio;
  const spectralPlot = iecAssessment?.spectral_plot;
  const spectralMax = Math.max(
    1e-12,
    ...(spectralPlot?.direct_spectrum_w_m2_nm ?? []),
  );
  const weightLogRange = spectralLogRange(
    [spectralPlot?.blue_weight ?? [], spectralPlot?.thermal_weight ?? []],
  );
  const weightedLogRange = spectralLogRange(
    [
      spectralPlot?.blue_weighted_spectrum ?? [],
      spectralPlot?.thermal_weighted_spectrum ?? [],
    ],
    -3,
  );
  const tmaxPosition = (seconds: number | null | undefined) => {
    const clamped = Math.max(0.001, Math.min(10000, seconds ?? 0.001));
    return ((Math.log10(clamped) + 3) / 7) * 100;
  };

  useEffect(() => {
    void apiRequest<{ status: string }>("/health")
      .then(() => setApiStatus("API connected"))
      .catch(() => setApiStatus("API unavailable"));
  }, []);

  useEffect(() => {
    if (
      subPanelReceptorFilter !== "all" &&
      !subPanelResultReceptors.includes(subPanelReceptorFilter)
    ) {
      setSubPanelReceptorFilter("all");
    }
  }, [subPanelReceptorFilter, subPanelResultReceptors]);

  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let active = true;
    const poll = async () => {
      try {
        const latest = await apiRequest<ApiJob>(`/api/v1/jobs/${job.id}`);
        if (active) setJob(latest);
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "Could not read job status.");
      }
    };
    const timer = window.setInterval(() => void poll(), 900);
    void poll();
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [job?.id, job?.status]);

  useEffect(() => {
    if (!job || job.status !== "completed") return;
    let active = true;
    apiRequest<{ events: GlareEvent[] }>(`/api/v1/jobs/${job.id}/results?limit=250`)
      .then((result) => {
        if (active) setEvents(result.events);
      })
      .catch((reason) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load results.");
      });
    return () => {
      active = false;
    };
  }, [job?.id, job?.status]);

  function updateSetting<K extends keyof StudySettings>(key: K, value: StudySettings[K]) {
    setSettings((current) => ({ ...current, [key]: value }));
  }

  function updateContourSetting<K extends keyof ContourSettings>(
    key: K,
    value: ContourSettings[K],
  ) {
    setContourSettings((current) => ({ ...current, [key]: value }));
  }

  function addFeature(point: [number, number]) {
    if (tool === "select") return;
    setFeatures((current) => [
      ...current,
      {
        kind: tool,
        point,
        id: crypto.randomUUID(),
        name: `${tool} ${current.filter((feature) => feature.kind === tool).length + 1}`,
        ...(tool === "receptor" || tool === "panel"
          ? {
              heightAglM: (tool === "receptor"
                ? settings.receptorHeight
                : String(DEFAULT_PANEL_HEIGHT_AGL_M)).trim() === ""
                ? Number.NaN
                : Number(
                    tool === "receptor"
                      ? settings.receptorHeight
                      : DEFAULT_PANEL_HEIGHT_AGL_M,
                  ),
            }
          : {}),
        ...(tool === "receptor"
          ? {
              groundElevationM: 0,
              apertureWidthM: 0.01,
              apertureHeightM: 0.01,
            }
          : {}),
        ...(tool === "panel"
          ? {
              panel: { ...DEFAULT_PANEL_PLACEMENT },
            }
          : {}),
        ...(tool === "obstacle"
          ? { obstacle: obstacleShape === "box"
              ? { ...DEFAULT_BOX_PLACEMENT }
              : obstacleShape === "cylinder"
                ? { ...DEFAULT_CYLINDER_PLACEMENT }
                : { ...DEFAULT_OBSTACLE_PLACEMENT } }
          : {}),
      },
    ]);
  }

  function updateReceptorGroupHeight(groupName: string, value: string) {
    const heightAglM = value === "" ? Number.NaN : Number(value);
    setFeatures((current) =>
      current.map((feature) =>
        feature.kind === "receptor" && receptorGroupName(feature.name) === groupName
          ? { ...feature, heightAglM }
          : feature,
      ),
    );
  }

  function updateFeatureGroupHeight(
    kind: MapFeatureKind,
    groupName: string,
    value: string,
  ) {
    const heightAglM = value === "" ? Number.NaN : Number(value);
    setFeatures((current) =>
      current.map((feature) =>
        feature.kind === kind &&
        featureGroupName(feature.kind, feature.name) === groupName
          ? { ...feature, heightAglM }
          : feature,
      ),
    );
  }

  function updateReceptor(
    featureId: string,
    patch: Partial<
      Pick<
        MapFeature,
        | "name"
        | "point"
        | "heightAglM"
        | "groundElevationM"
        | "apertureWidthM"
        | "apertureHeightM"
      >
    >,
  ) {
    setFeatures((current) =>
      current.map((feature) =>
        feature.id === featureId && feature.kind === "receptor"
          ? { ...feature, ...patch }
          : feature,
      ),
    );
  }

  function updatePanel(
    featureId: string,
    patch: {
      name?: string;
      point?: MapFeature["point"];
      heightAglM?: number;
      panel?: Partial<PanelPlacement>;
    },
  ) {
    setFeatures((current) =>
      current.map((feature) => {
        if (feature.id !== featureId || feature.kind !== "panel") return feature;
        const { panel: panelPatch, ...featurePatch } = patch;
        return {
          ...feature,
          ...featurePatch,
          panel: {
            ...panelPlacementValue(feature),
            ...panelPatch,
          },
        };
      }),
    );
  }

  function closeReceptorEditor() {
    setEditingReceptorId(null);
    setMapRevision((revision) => revision + 1);
  }

  function closePanelEditor() {
    setEditingPanelId(null);
    setMapRevision((revision) => revision + 1);
  }

  function updateObstacleFeature(
    featureId: string,
    patch: Partial<Pick<MapFeature, "name">>,
  ) {
    setFeatures((current) =>
      current.map((feature) =>
        feature.id === featureId && feature.kind === "obstacle"
          ? { ...feature, ...patch }
          : feature,
      ),
    );
  }

  function updateObstacleCoordinate(featureId: string, axis: 0 | 1, value: number) {
    setFeatures((current) =>
      current.map((feature) => {
        if (feature.id !== featureId || feature.kind !== "obstacle") return feature;
        const point: MapFeature["point"] = [...feature.point];
        point[axis] = value;
        return { ...feature, point };
      }),
    );
  }

  function closeObstacleEditor() {
    setEditingObstacleId(null);
    setMapRevision((revision) => revision + 1);
  }

  function updateObstaclePlacement(
    featureId: string,
    key: keyof BoxObstaclePlacement | keyof CylinderObstaclePlacement | keyof MeshObstaclePlacement,
    value: string,
  ) {
    const numericValue = value === "" ? Number.NaN : Number(value);
    setFeatures((current) =>
      current.map((feature) =>
        feature.id === featureId && feature.kind === "obstacle"
          ? {
              ...feature,
              obstacle: {
                ...(feature.obstacle ?? DEFAULT_OBSTACLE_PLACEMENT),
                [key]: numericValue,
              },
            }
          : feature,
      ),
    );
  }

  function exportGeoJson() {
    const blob = new Blob([toGeoJson(features)], { type: "application/geo+json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "study-features.geojson";
    link.click();
    URL.revokeObjectURL(url);
  }

  async function importGeoJson(file?: File) {
    if (!file) return;
    try {
      const imported = parseGeoJsonFeatures(JSON.parse(await file.text()));
      setFeatures((current) => [
        ...current,
        ...imported.map((feature) => ({ ...feature, id: crypto.randomUUID() })),
      ]);
      setMessage(`Imported ${imported.length} map features.`);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not read GeoJSON file.");
    }
  }

  async function saveConfigBundle() {
    setBusy(true);
    setError("");
    try {
      const bundle: WorkspaceConfigBundle = {
        format: "solarglare-study-config",
        schemaVersion: 2,
        settings,
        features,
        mesh: asset ? { fileName: asset.file_name, format: asset.format } : null,
      };
      if (obstacles.some((feature) => feature.obstacle?.shape === undefined) && !asset) {
        throw new Error("Upload the obstacle mesh before saving this configuration.");
      }
      validateConfigBundle(bundle);
      const meshBytes = asset
        ? await apiBytes(`/api/v1/assets/${encodeURIComponent(asset.id)}/content`)
        : undefined;
      const archive = createConfigBundleArchive(bundle, meshBytes);
      const archiveBuffer = new ArrayBuffer(archive.byteLength);
      new Uint8Array(archiveBuffer).set(archive);
      const url = URL.createObjectURL(new Blob([archiveBuffer], { type: "application/zip" }));
      const link = document.createElement("a");
      const fileName = settings.projectName
        .trim()
        .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_") || "solar-glare-study";
      link.href = url;
      link.download = `${fileName}.sgap`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage(`Saved configuration bundle ${link.download}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save configuration bundle.");
    } finally {
      setBusy(false);
    }
  }

  async function importConfigBundle(file?: File) {
    if (!file) return;
    const hasCurrentDraft =
      features.length > 0 ||
      asset !== null ||
      job !== null ||
      JSON.stringify(settings) !== JSON.stringify(settingDefaults());
    if (hasCurrentDraft && !window.confirm("Loading a bundle replaces the current map and settings. Continue?")) {
      return;
    }
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.append("file", file);
      const imported = await apiRequest<ImportedConfigBundle>(
        "/api/v1/config-bundles/import",
        { method: "POST", body },
      );
      validateConfigBundle(imported.bundle);
      if (Boolean(imported.bundle.mesh) !== Boolean(imported.asset)) {
        throw new Error("The imported mesh metadata and asset are inconsistent.");
      }
      setSettings({
        ...settingDefaults(),
        ...imported.bundle.settings,
        linkeTurbidity: imported.bundle.settings.linkeTurbidity ?? "",
      });
      setFeatures(imported.bundle.features);
      setAsset(imported.asset);
      setTool("select");
      setJob(null);
      setContourResultReceptors([]);
      setContourResultSpacingM(null);
      setContourSettings(contourSettingDefaults());
      setEvents([]);
      setMapRevision((revision) => revision + 1);
      setMessage(`Loaded configuration bundle ${file.name}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load configuration bundle.");
    } finally {
      setBusy(false);
    }
  }

  async function uploadObstacle(file?: File) {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const body = new FormData();
      body.append("file", file);
      const uploaded = await apiRequest<ApiAsset>("/api/v1/assets", { method: "POST", body });
      setAsset(uploaded);
      setMessage(`Uploaded ${uploaded.file_name}; all mesh obstacles use this file.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload obstacle mesh.");
    } finally {
      setBusy(false);
    }
  }

  async function loadMoreEvents() {
    if (!job || eventsLoading || events.length >= (job.summary?.event_count ?? 0)) return;
    setEventsLoading(true);
    setError("");
    try {
      const result = await apiRequest<{ events: GlareEvent[] }>(
        `/api/v1/jobs/${job.id}/results?offset=${events.length}&limit=250`,
      );
      setEvents((current) => [...current, ...result.events]);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load more events.");
    } finally {
      setEventsLoading(false);
    }
  }

  async function cancelAnalysis() {
    if (!job || !["queued", "running"].includes(job.status)) return;
    setBusy(true);
    setError("");
    try {
      const cancelled = await apiRequest<ApiJob>(
        `/api/v1/jobs/${job.id}/cancel`,
        { method: "POST" },
      );
      setJob(cancelled);
      setMessage("Analysis cancelled. The partial result artifact was discarded.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not cancel analysis.");
    } finally {
      setBusy(false);
    }
  }

  async function submitAnalysis(
    receptorsForJob: MapFeature[],
    mode: "standard" | "contour",
  ) {
    if (panels.length === 0 || receptorsForJob.length === 0) {
      setError(
        mode === "contour"
          ? "Generate at least one contour receptor before running."
          : "Add at least one PV location and one receptor to the map.",
      );
      return;
    }
    if (obstacles.some((feature) => feature.obstacle?.shape === undefined) && !asset) {
      setError("Upload a GLB/GLTF obstacle mesh before placing obstacles.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      obstacles.forEach(validateObstacleFeature);
      setEvents([]);
      setResultsTab("overview");
      const project = await apiRequest<{ id: string }>("/api/v1/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: settings.projectName }),
      });
      const arrays = panels.map((feature) => {
        const height = featureHeightValue(feature, String(DEFAULT_PANEL_HEIGHT_AGL_M));
        const panel = panelPlacementValue(feature);
        if (!Number.isFinite(height) || height < 0) {
          throw new Error(`Enter a valid height for PV location '${feature.name}'.`);
        }
        return {
          id: feature.id,
          latitude_deg: feature.point[0],
          longitude_deg: feature.point[1],
          length_m: panel.lengthM,
          width_m: panel.widthM,
          height_agl_m: height,
          ground_elevation_m: panel.groundElevationM,
          azimuth_deg: panel.azimuthDeg,
          tilt_deg: panel.tiltDeg,
          glass_type: panel.glassType,
          glass_index: panel.glassIndex,
          substrate_refractive_index: panel.substrateIndex,
          design_wavelength_nm: panel.designWavelengthNm,
          sub_panel_groups: panel.subPanelGroups,
          slope_error_rad: panel.slopeErrorRad,
        };
      });
      const configuration = {
        name: settings.projectName,
        site: {
          latitude_deg: Number(settings.latitude),
          longitude_deg: Number(settings.longitude),
          timezone: settings.timezone,
          altitude_m: Number(settings.siteAltitudeM),
          temperature_c: Number(settings.siteTemperatureC),
          linke_turbidity: settings.linkeTurbidity?.trim()
            ? Number(settings.linkeTurbidity)
            : null,
        },
        interval: {
          start: siteTimestamp(settings.start, settings.timezone),
          end: siteTimestamp(settings.end, settings.timezone),
        },
        minimum_dni_w_m2: Number(settings.minimumDni),
        atmospheric_attenuation: settings.attenuation,
        visibility_km: Number(settings.visibility),
        attenuation_wavelength_nm: Number(settings.attenuationWavelength),
        arrays,
        receptors: buildReceptorPayload(
          receptorsForJob,
          settings.receptorHeight,
        ),
        obstacles: obstacles.map((feature) => {
          if (!feature.obstacle) {
            throw new Error(`Obstacle '${feature.name}' is missing placement settings.`);
          }
          const placement = feature.obstacle;
          const common = {
            id: feature.id,
            name: feature.name,
            latitude_deg: feature.point[0],
            longitude_deg: feature.point[1],
            base_height_agl_m: placement.baseHeightAglM,
            ground_elevation_m: placement.groundElevationM,
          };
          if (placement.shape === "box") {
            return { ...common, shape: "box", width_m: placement.widthM,
              length_m: placement.lengthM, height_m: placement.heightM, yaw_deg: placement.yawDeg };
          }
          if (placement.shape === "cylinder") {
            return { ...common, shape: "cylinder", diameter_m: placement.diameterM,
              height_m: placement.heightM };
          }
          if (!asset) throw new Error("Upload a mesh for mesh obstacles.");
          return { ...common, asset_id: asset.id, scale_factor: placement.scaleFactor,
            yaw_deg: placement.yawDeg, pitch_deg: placement.pitchDeg, roll_deg: placement.rollDeg };
        }),
        cases: arrays.map((array, index) => ({
          name: caseLabel(settings.caseName, panels.length, index),
          array_id: array.id,
          azimuth_deg: array.azimuth_deg,
          tilt_deg: array.tilt_deg,
        })),
      };
      const study = await apiRequest<{ id: string }>(
        `/api/v1/projects/${project.id}/studies`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(configuration),
        },
      );
      const submitted = await apiRequest<ApiJob>(`/api/v1/studies/${study.id}/jobs`, {
        method: "POST",
      });
      setJob(submitted);
      setContourResultReceptors(
        mode === "contour" ? receptorsForJob : [],
      );
      setContourResultSpacingM(
        mode === "contour" ? contourNumber(contourSettings.spacingM) : null,
      );
      setMapRevision((revision) => revision + 1);
      setWorkspaceTab("results");
      setMessage(
        mode === "contour"
          ? `Contour grid submitted with ${receptorsForJob.length} receptors. Manual receptors were not included.`
          : "Analysis submitted. Results will appear here when the job completes.",
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not submit analysis.");
    } finally {
      setBusy(false);
    }
  }

  async function runAnalysis() {
    await submitAnalysis(receptors, "standard");
  }

  async function runContour() {
    if (!contourPreview.result) {
      setError(contourPreview.error);
      return;
    }
    await submitAnalysis(contourPreview.result.receptors, "contour");
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <svg
            className="brand-logo"
            viewBox="0 0 48 48"
            role="img"
            aria-label="Abstract solar glare logo"
          >
            <circle cx="12" cy="11" r="5" fill="currentColor" />
            <path d="M17 15 27 26 39 16" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M14 30h21l6 12H8Z" fill="#24633d" />
          </svg>
          <div>
            <p className="eyebrow">SOLAR GLARE ANALYSIS</p>
            <h1>Study workspace</h1>
          </div>
        </div>
        <span className={apiStatus === "API connected" ? "api-status good" : "api-status"}>
          {apiStatus}
        </span>
      </header>
      <div className="workspace">
        <aside className="sidebar">
          <section>
            <p className="section-label">MAP EDITOR</p>
            <h2>Study geometry</h2>
            <p className="muted">Use Select / pan to inspect the map, or choose a feature and click to place it.</p>
            <div className="tool-row">
              <button className={tool === "select" ? "active" : ""} onClick={() => setTool("select")} disabled={busy}>
                Select / pan
              </button>
              <button className={tool === "receptor" ? "active" : ""} onClick={() => setTool("receptor")} disabled={busy}>
                + Receptor
              </button>
              <button className={tool === "panel" ? "active" : ""} onClick={() => setTool("panel")} disabled={busy}>
                + PV location
              </button>
              <button
                className={tool === "obstacle" ? "active" : ""}
                onClick={() => setTool("obstacle")}
                disabled={(obstacleShape === "mesh" && !asset) || busy}
                title={obstacleShape === "mesh" && !asset ? "Upload a mesh first" : ""}
              >
                + Obstacle
              </button>
            </div>
            <label className="upload-row">
              <span>Obstacle shape</span>
              <select
                value={obstacleShape}
                disabled={busy}
                onChange={(event) => {
                  const shape = event.target.value;
                  if (shape !== "box" && shape !== "cylinder" && shape !== "mesh") {
                    setError("Unsupported obstacle shape.");
                    return;
                  }
                  setObstacleShape(shape);
                  setTool("select");
                }}
              >
                <option value="box">Opaque box</option>
                <option value="cylinder">Opaque cylinder</option>
                <option value="mesh">Uploaded mesh</option>
              </select>
            </label>
            <p className="message">Obstacles block intersecting sample rays completely. Box and cylinder map points mark the base center; box yaw 0° points its length north.</p>
            <div className="file-row">
              <button onClick={exportGeoJson} disabled={features.length === 0 || busy}>Export GeoJSON</button>
              <label className="file-button">
                Import GeoJSON
                <input
                  type="file"
                  accept=".json,.geojson,application/geo+json,application/json"
                  onChange={(event) => {
                    void importGeoJson(event.currentTarget.files?.[0]);
                    event.currentTarget.value = "";
                  }}
                  disabled={busy}
                />
              </label>
            </div>
            <div className="file-row">
              <button onClick={() => void saveConfigBundle()} disabled={busy || editingObstacleId !== null}>Save config</button>
              <label className="file-button">
                Load config
                <input
                  type="file"
                  accept=".sgap,.zip,application/zip"
                  onChange={(event) => {
                    void importConfigBundle(event.currentTarget.files?.[0]);
                    event.currentTarget.value = "";
                  }}
                  disabled={busy}
                />
              </label>
              <a className="file-button" href={`${import.meta.env.BASE_URL}examples/synthetic-example.sgap`} download>
                Download example
              </a>
            </div>
            <label className="upload-row">
              <span>Obstacle mesh (GLB/GLTF)</span>
              <input
                type="file"
                accept=".glb,.gltf,model/gltf-binary,model/gltf+json"
                onChange={(event) => {
                  void uploadObstacle(event.currentTarget.files?.[0]);
                  event.currentTarget.value = "";
                }}
                disabled={busy}
              />
            </label>
            {asset && <p className="message">Asset ready: {asset.file_name}</p>}
            {message && <p className="message" role="status">{message}</p>}
            {error && <p className="error-message" role="alert">{error}</p>}
          </section>
          <section className="counts">
            <div><span className="dot receptor-dot" /> Receptors <strong>{receptors.length}</strong></div>
            <div><span className="dot panel-dot" /> PV locations <strong>{panels.length}</strong></div>
            <div><span className="dot obstacle-dot" /> Obstacles <strong>{obstacles.length}</strong></div>
            {receptorGroups.map((group) => {
              const heights = [...new Set(group.members.map(
                (feature) => receptorHeightValue(feature, settings.receptorHeight),
              ))];
              const commonHeight = heights.length === 1 ? heights[0] : undefined;
              const groupColor = receptorGroupColors.get(group.name) ?? "#1d4ed8";
              return (
                <div className="receptor-group" key={group.name}>
                  <div className="receptor-group-header">
                    <strong>
                      <span
                        className="receptor-group-color"
                        style={{ backgroundColor: groupColor }}
                      />
                      {group.members.length > 1 ? `${group.name}_*` : group.name}
                    </strong>
                    <span>{group.members.length} receptor{group.members.length === 1 ? "" : "s"}</span>
                  </div>
                  <label>
                    Height AGL (m)
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={commonHeight !== undefined && Number.isFinite(commonHeight)
                        ? commonHeight
                        : ""}
                      placeholder={heights.length > 1 ? "Mixed heights" : undefined}
                      onChange={(event) => updateReceptorGroupHeight(group.name, event.target.value)}
                      disabled={busy}
                    />
                  </label>
                  <div className="receptor-members">
                    {group.members.map((feature) => (
                      <div className="feature-item receptor-member" key={feature.id}>
                        <button
                          className="feature-name-button"
                          onClick={() => setEditingReceptorId(feature.id)}
                          disabled={busy}
                        >
                          {feature.name}
                        </button>
                        <button
                          aria-label={`Remove ${feature.name}`}
                          onClick={() => setFeatures((current) => current.filter((item) => item.id !== feature.id))}
                          disabled={busy}
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
            {panelGroups.map((group) => {
              const heights = [...new Set(group.members.map(
                (feature) => featureHeightValue(feature, String(DEFAULT_PANEL_HEIGHT_AGL_M)),
              ))];
              const commonHeight = heights.length === 1 ? heights[0] : undefined;
              return (
                <div className="receptor-group" key={`panel-${group.name}`}>
                  <div className="receptor-group-header">
                    <strong>
                      {group.members.length > 1 ? `${group.name}_*` : group.name}
                    </strong>
                    <span>{group.members.length} PV location{group.members.length === 1 ? "" : "s"}</span>
                  </div>
                  <label>
                    Height AGL (m)
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={commonHeight !== undefined && Number.isFinite(commonHeight)
                        ? commonHeight
                        : ""}
                      placeholder={heights.length > 1 ? "Mixed heights" : undefined}
                      onChange={(event) =>
                        updateFeatureGroupHeight("panel", group.name, event.target.value)
                      }
                      disabled={busy}
                    />
                  </label>
                  <div className="receptor-members">
                    {group.members.map((feature) => (
                      <div className="feature-item receptor-member" key={feature.id}>
                        <button
                          className="feature-name-button"
                          onClick={() => setEditingPanelId(feature.id)}
                          disabled={busy}
                        >
                          {feature.name}
                        </button>
                        <button
                          aria-label={`Remove ${feature.name}`}
                          onClick={() => setFeatures((current) => current.filter((item) => item.id !== feature.id))}
                          disabled={busy}
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
            {obstacles.map((feature, index) => (
              <div className="feature-item" key={feature.id}>
                <span>{feature.name || `${feature.kind} ${index + 1}`} ({feature.obstacle?.shape ?? "mesh"})</span>
                <button
                  aria-label={`Remove ${feature.kind} ${index + 1}`}
                  onClick={() => setFeatures((current) => current.filter((item) => item.id !== feature.id))}
                  disabled={busy}
                >
                  Remove
                </button>
                {feature.kind === "obstacle" && feature.obstacle && (
                  <div className="obstacle-fields">
                    <label>Base height AGL (m)
                      <input
                        type="number"
                        min="0"
                        step="any"
                        value={Number.isFinite(feature.obstacle.baseHeightAglM) ? feature.obstacle.baseHeightAglM : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "baseHeightAglM", event.target.value)}
                        disabled={busy}
                      />
                    </label>
                    <label>Ground elevation (m)
                      <input
                        type="number"
                        step="any"
                        value={Number.isFinite(feature.obstacle.groundElevationM) ? feature.obstacle.groundElevationM : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "groundElevationM", event.target.value)}
                        disabled={busy}
                      />
                    </label>
                    {feature.obstacle.shape === "box" ? (
                      ((box: BoxObstaclePlacement) => <>
                        {(["widthM", "lengthM", "heightM"] as const).map((field) => (
                          <label key={field}>{field === "widthM" ? "Width" : field === "lengthM" ? "Length" : "Height"} (m)
                            <input type="number" min="0.000001" step="any"
                              value={Number.isFinite(box[field]) ? box[field] : ""}
                              onChange={(event) => updateObstaclePlacement(feature.id, field, event.target.value)}
                              disabled={busy} />
                          </label>
                        ))}
                      </>)(feature.obstacle)
                    ) : feature.obstacle.shape === "cylinder" ? (
                      ((cylinder: CylinderObstaclePlacement) => <>
                        {(["diameterM", "heightM"] as const).map((field) => (
                          <label key={field}>{field === "diameterM" ? "Diameter" : "Height"} (m)
                            <input type="number" min="0.000001" step="any"
                              value={Number.isFinite(cylinder[field]) ? cylinder[field] : ""}
                              onChange={(event) => updateObstaclePlacement(feature.id, field, event.target.value)}
                              disabled={busy} />
                          </label>
                        ))}
                      </>)(feature.obstacle)
                    ) : <label>Scale factor
                      <input
                        type="number"
                        min="0.000001"
                        step="any"
                        value={Number.isFinite(feature.obstacle.scaleFactor) ? feature.obstacle.scaleFactor : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "scaleFactor", event.target.value)}
                        disabled={busy}
                      />
                    </label>}
                    {feature.obstacle.shape !== "cylinder" && <label>Yaw (°)
                      <input
                        type="number"
                        min="0"
                        max="359.999"
                        step="any"
                        value={Number.isFinite(feature.obstacle.yawDeg) ? feature.obstacle.yawDeg : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "yawDeg", event.target.value)}
                        disabled={busy}
                      />
                    </label>}
                    {feature.obstacle.shape === undefined && <><label>Pitch (°)
                      <input
                        type="number"
                        min="-180"
                        max="180"
                        step="any"
                        value={Number.isFinite(feature.obstacle.pitchDeg) ? feature.obstacle.pitchDeg : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "pitchDeg", event.target.value)}
                        disabled={busy}
                      />
                    </label>
                    <label>Roll (°)
                      <input
                        type="number"
                        min="-180"
                        max="180"
                        step="any"
                        value={Number.isFinite(feature.obstacle.rollDeg) ? feature.obstacle.rollDeg : ""}
                        onChange={(event) => updateObstaclePlacement(feature.id, "rollDeg", event.target.value)}
                        disabled={busy}
                      />
                    </label></>}
                  </div>
                )}
              </div>
            ))}
          </section>
          <section>
            <p className="section-label">ANALYSIS</p>
            <h2>Study settings</h2>
            <fieldset className="settings-fieldset" disabled={busy}>
              <div className="settings-grid">
              <label>Project name<input value={settings.projectName} onChange={(event) => updateSetting("projectName", event.target.value)} /></label>
              <label>Design case name<input value={settings.caseName} onChange={(event) => updateSetting("caseName", event.target.value)} /></label>
              <label>Site latitude<input type="number" step="any" value={settings.latitude} onChange={(event) => updateSetting("latitude", event.target.value)} /></label>
              <label>Site longitude<input type="number" step="any" value={settings.longitude} onChange={(event) => updateSetting("longitude", event.target.value)} /></label>
              <label>Site altitude (m)<input type="number" step="any" value={settings.siteAltitudeM} onChange={(event) => updateSetting("siteAltitudeM", event.target.value)} /></label>
              <label>Timezone (IANA)<input value={settings.timezone} onChange={(event) => updateSetting("timezone", event.target.value)} /></label>
              <label>Start (site time)<input type="datetime-local" value={settings.start} onChange={(event) => updateSetting("start", event.target.value)} /></label>
              <label>End (exclusive)<input type="datetime-local" value={settings.end} onChange={(event) => updateSetting("end", event.target.value)} /></label>
              </div>
              <details className="advanced-settings">
                <summary>Advanced settings</summary>
                <div className="settings-grid">
                  <label>Air temperature (°C)<input type="number" step="any" value={settings.siteTemperatureC} onChange={(event) => updateSetting("siteTemperatureC", event.target.value)} /></label>
                  <label>Linke turbidity (optional; blank uses pvlib lookup)<input type="number" min="0.001" step="any" value={settings.linkeTurbidity ?? ""} onChange={(event) => updateSetting("linkeTurbidity", event.target.value)} /></label>
                  <label>Minimum DNI (W/m²)<input type="number" min="0" step="any" value={settings.minimumDni} onChange={(event) => updateSetting("minimumDni", event.target.value)} /></label>
                  <label>Atmospheric attenuation
                    <select
                      value={settings.attenuation}
                      aria-describedby="attenuation-model-help"
                      onChange={(event) => updateSetting("attenuation", event.target.value as StudySettings["attenuation"])}
                    >
                      <option value="none">None</option>
                      <option value="beer_lambert">Beer–Lambert</option>
                      <option value="spectral_beer_lambert">Spectral Beer–Lambert</option>
                    </select>
                    <small className="attenuation-model-help" id="attenuation-model-help">
                      <span><strong>None:</strong> No atmospheric loss after reflection.</span>
                      <span><strong>Beer–Lambert:</strong> Uses visibility and one selected wavelength. Fast, simple, and closest to the original calculation.</span>
                      <span><strong>Spectral Beer–Lambert:</strong> Applies the same Kruse–Kim Beer–Lambert model across 320–2500 nm and weights the result by the packaged solar spectrum.</span>
                    </small>
                  </label>
                  <label>Visibility (km)<input type="number" min="0.01" step="any" value={settings.visibility} onChange={(event) => updateSetting("visibility", event.target.value)} /></label>
                  <label>Attenuation wavelength (nm)
                    <input
                      type="number"
                      min="0.01"
                      step="any"
                      value={settings.attenuationWavelength}
                      disabled={settings.attenuation === "spectral_beer_lambert"}
                      onChange={(event) => updateSetting("attenuationWavelength", event.target.value)}
                    />
                    {settings.attenuation === "spectral_beer_lambert" && (
                      <small className="field-guidance">Not used: spectral mode integrates all wavelengths from 320–2500 nm.</small>
                    )}
                  </label>
                  <label>Default receptor height AGL (m)<input type="number" min="0" step="any" value={settings.receptorHeight} onChange={(event) => updateSetting("receptorHeight", event.target.value)} /></label>
                </div>
              </details>
            </fieldset>
            <button className="primary run-button" onClick={() => void runAnalysis()} disabled={busy || editingObstacleId !== null || apiStatus !== "API connected"}>
              {busy ? "Working…" : "Run analysis"}
            </button>
            <button className="primary run-button contour-run-button" onClick={() => void runContour()} disabled={busy || editingObstacleId !== null || apiStatus !== "API connected"}>
              {busy ? "Working…" : "Run contour"}
            </button>
            <details className="contour-settings">
              <summary>Contour settings</summary>
              <fieldset className="settings-fieldset" disabled={busy}>
                <div className="settings-grid">
                  <label>Contour receptor spacing (m)<input type="number" min="0.000001" step="any" value={contourSettings.spacingM} onChange={(event) => updateContourSetting("spacingM", event.target.value)} /></label>
                  <label>Contour margin around PVs (m)<input type="number" min="0" step="any" value={contourSettings.marginM} onChange={(event) => updateContourSetting("marginM", event.target.value)} /></label>
                  <label>Contour receiver height AGL (m)<input type="number" min="0" step="any" value={contourSettings.receiverHeightM} onChange={(event) => updateContourSetting("receiverHeightM", event.target.value)} /></label>
                  <label>Maximum contour receptors<input type="number" min="1" step="1" value={contourSettings.maxReceptors} onChange={(event) => updateContourSetting("maxReceptors", event.target.value)} /></label>
                  <label className="checkbox-label"><input type="checkbox" checked={contourSettings.excludeInsidePanels} onChange={(event) => updateContourSetting("excludeInsidePanels", event.target.checked)} />Exclude points inside PV footprints</label>
                </div>
              </fieldset>
            </details>
            <p className="contour-note" role="status">
              {contourPreview.result
                ? `${contourPreview.result.receptors.length} contour receptors (${contourPreview.result.excludedCount} points excluded). Manual receptors are ignored for this run.`
                : contourPreview.error}
            </p>
            {job && (
              <div className="job-status" role="status">
                <strong>{job.status}</strong> · {Math.round(job.progress * 100)}%
                {job.status === "running" && <progress max={1} value={job.progress} />}
                {job.status === "failed" && job.error && <p className="error-message">{job.error}</p>}
                {["queued", "running"].includes(job.status) && (
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => void cancelAnalysis()}
                    disabled={busy}
                  >
                    Cancel analysis
                  </button>
                )}
              </div>
            )}
            <p className="footnote">Screening only: IEC-derived retinal blue-light and thermal results are not a full IEC classification. Reflected sunlight is outside IEC 62471's stated scope, and source size/spectral inputs are approximate.</p>
          </section>
          <footer>Map tiles © OpenStreetMap contributors</footer>
        </aside>
        <div className="right-pane">
          <nav className="workspace-tabs" role="tablist" aria-label="Workspace views">
            <button
              className={workspaceTab === "map" ? "workspace-tab active" : "workspace-tab"}
              role="tab"
              aria-selected={workspaceTab === "map"}
              onClick={() => setWorkspaceTab("map")}
            >
              Map
            </button>
            <button
              className={workspaceTab === "results" ? "workspace-tab active" : "workspace-tab"}
              role="tab"
              aria-selected={workspaceTab === "results"}
              onClick={() => setWorkspaceTab("results")}
            >
              Results{job ? ` · ${job.status}` : ""}
            </button>
          </nav>
          <section className="map-panel" aria-label="Study map" hidden={workspaceTab !== "map"}>
            <div className="map-legend">
              <span><i className="legend-receptor" /> Receptor outline by group</span>
              <span><i className="legend-panel" /> PV footprint and sub-panel groups</span>
              <span><i className="legend-obstacle" /> Obstacle</span>
            </div>
            <MapContainer center={center} zoom={14} scrollWheelZoom className="map">
              <MapVisibility active={workspaceTab === "map"} />
              <MapFocus
                center={center}
                features={features}
                revision={mapRevision}
              />
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <MapEditor onAdd={addFeature} enabled={!busy && tool !== "select"} />
              {panels.map((feature) => {
                return (
                  <PanelSubPanelLayout
                    key={`${feature.id}-layout`}
                    feature={feature}
                    referenceLatitude={center[0]}
                    referenceLongitude={center[1]}
                    keyPrefix="map"
                  />
                );
              })}
              {obstacles.map((feature) => {
                const footprint = obstacleFootprint(feature, center[0]);
                return footprint && <Polygon key={`${feature.id}-footprint`} positions={footprint}
                  pathOptions={{ color: "#7c3aed", fillOpacity: 0.2, bubblingMouseEvents: false }}
                  eventHandlers={{
                    click: (event) => {
                      event.originalEvent.stopPropagation();
                      setEditingObstacleId(feature.id);
                    },
                  }} />;
              })}
              {features.map((feature, index) => {
                const color = feature.kind === "receptor"
                  ? [receptorGroupColor(feature.name, receptorGroupColors), "#60a5fa"]
                  : feature.kind === "panel"
                    ? ["#a16207", "#facc15"]
                    : ["#7c3aed", "#c4b5fd"];
                return (
                  <CircleMarker
                    key={feature.id}
                    center={feature.point}
                    radius={feature.kind === "receptor" ? 7 : 9}
                    pathOptions={{
                      color: color[0],
                      fillColor: color[1],
                      fillOpacity: 0.9,
                      bubblingMouseEvents: false,
                    }}
                    eventHandlers={feature.kind === "receptor"
                      ? contourResultReceptors.some(
                          (receptor) => receptor.id === feature.id,
                        )
                        ? {
                            click: (event) => {
                              event.originalEvent.stopPropagation();
                            },
                          }
                        : {
                          click: (event) => {
                            event.originalEvent.stopPropagation();
                            setEditingReceptorId(feature.id);
                          },
                        }
                      : feature.kind === "panel"
                        ? {
                            click: (event) => {
                              event.originalEvent.stopPropagation();
                              setEditingPanelId(feature.id);
                            },
                          }
                        : {
                            click: (event) => {
                              event.originalEvent.stopPropagation();
                              setEditingObstacleId(feature.id);
                            },
                          }}
                  >
                    <Tooltip>
                      {feature.name || `${feature.kind} ${index + 1}`}
                      {feature.kind === "receptor" &&
                        ` · ${receptorHeightLabel(receptorHeightValue(feature, settings.receptorHeight))}`}
                      {feature.kind === "panel" &&
                        ` · ${receptorHeightLabel(featureHeightValue(feature, String(DEFAULT_PANEL_HEIGHT_AGL_M)))}`}
                    </Tooltip>
                  </CircleMarker>
                );
              })}
            </MapContainer>
          </section>
          <section
            className="results-panel"
            aria-live="polite"
            hidden={workspaceTab !== "results"}
          >
            <div className="results-header">
              <div>
                <p className="section-label">RESULTS</p>
                <h2>{job?.status === "completed" ? "Glare screening results" : "Analysis results"}</h2>
              </div>
              {job?.status === "completed" && (
                <div className="result-downloads">
                  <a className="download-button" href={`${API_BASE}/api/v1/jobs/${job.id}/results.csv`}>
                    Download CSV
                  </a>
                  <a className="download-button" href={`${API_BASE}/api/v1/jobs/${job.id}/results.jsonl.gz`}>
                    Raw events
                  </a>
                  <a className="download-button" href={`${API_BASE}/api/v1/jobs/${job.id}/assessment-evidence`}>
                    Evidence dossier (JSON)
                  </a>
                </div>
              )}
              {job && ["queued", "running"].includes(job.status) && (
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void cancelAnalysis()}
                  disabled={busy}
                >
                  Cancel analysis
                </button>
              )}
            </div>
            {job?.status === "completed" && job.summary && (
              <>
                <nav className="results-tabs" role="tablist" aria-label="Analysis result views">
                  {availableResultTabs.map((tab) => (
                    <button
                      key={tab.id}
                      id={`results-tab-${tab.id}`}
                      className={resultsTab === tab.id ? "results-tab active" : "results-tab"}
                      role="tab"
                      aria-selected={resultsTab === tab.id}
                      aria-controls={`results-panel-${tab.id}`}
                      onClick={() => setResultsTab(tab.id)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </nav>

                {resultsTab === "overview" && (
                  <div id="results-panel-overview" role="tabpanel" aria-labelledby="results-tab-overview">
                    <div className="result-metrics">
                      <div><strong>{job.summary.event_count}</strong><span>glare events across case/receptor pairs</span></div>
                      <div><strong>{job.summary.sample_count.toLocaleString()}</strong><span>minute samples</span></div>
                      <div><strong>{job.summary.model_version}</strong><span>calculation model</span></div>
                    </div>
                    <div className="chart-card">
                      <h3>Events by site-local clock hour</h3>
                      <div className="hour-chart" role="img" aria-label="Glare event count by local hour">
                        {hourlyCounts.map((count, hour) => (
                          <div className="hour-bar-wrap" key={hour} title={`${hour}:00 — ${count} events`}>
                            <div className="hour-bar" style={{ height: `${Math.max(count === 0 ? 1 : 4, count / maxHourlyCount * 100)}%` }} />
                            {hour % 3 === 0 && <small>{hour}</small>}
                          </div>
                        ))}
                      </div>
                    </div>
                    <div className="pair-results">
                      <h3>Receptor summary</h3>
                      <div className="table-scroll">
                        <table>
                          <thead><tr><th>Case</th><th>Array</th><th>Receptor</th><th>Glare minutes</th><th>Peak reflected irradiance</th></tr></thead>
                          <tbody>
                            {job.summary.pairs.map((pair) => (
                              <tr key={`${pair.case}-${pair.array_id}-${pair.receptor_id}`}>
                                <td>{pair.case}</td>
                                <td>{pair.array_id}</td>
                                <td>{pair.receptor_id}</td>
                                <td>{pair.glare_minutes}</td>
                                <td>{pair.peak_reflected_irradiance_w_m2.toFixed(3)} W/m²</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                )}

                {resultsTab === "site-map" && (
                  <div id="results-panel-site-map" role="tabpanel" aria-labelledby="results-tab-site-map">
                    <div className="chart-card">
                      <div className="chart-title-row">
                        <div>
                          <h3>Glare minutes by receptor</h3>
                          <p className="muted">Marker colour and size show the selected case's annual minutes.</p>
                        </div>
                        <label className="chart-filter">Case
                          <select value={mapCaseFilter} onChange={(event) => setMapCaseFilter(event.target.value)}>
                            <option value="all">All cases</option>
                            {resultCases.map((caseName) => <option key={caseName} value={caseName}>{caseName}</option>)}
                          </select>
                        </label>
                      </div>
                      <div className="result-map-wrap">
                        <MapContainer center={center} zoom={13} scrollWheelZoom className="result-map">
                          <MapVisibility active={workspaceTab === "results"} />
                          <MapFocus
                            center={center}
                            features={resultFeatures}
                            revision={mapRevision}
                          />
                          <TileLayer
                            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                          />
                          {panels.map((feature) => {
                            return (
                              <PanelSubPanelLayout
                                key={`${feature.id}-result-layout`}
                                feature={feature}
                                referenceLatitude={center[0]}
                                referenceLongitude={center[1]}
                                keyPrefix="result"
                              />
                            );
                          })}
                          {obstacles.map((feature) => {
                            const footprint = obstacleFootprint(feature, center[0]);
                            return footprint && <Polygon key={`${feature.id}-result-footprint`} positions={footprint}
                              pathOptions={{ color: "#7c3aed", fillOpacity: 0.2, bubblingMouseEvents: false }}
                              eventHandlers={{
                                click: (event) => {
                                  event.originalEvent.stopPropagation();
                                  setEditingObstacleId(feature.id);
                                },
                              }} />;
                          })}
                          {resultFeatures.map((feature) => {
                            const minutes = feature.kind === "receptor"
                              ? mapReceptorMinutes.get(feature.id) ?? 0
                              : 0;
                            const intensity = Math.min(1, minutes / Math.max(1, ...mapReceptorMinutes.values()));
                            const color = feature.kind === "panel"
                              ? ["#a16207", "#facc15"]
                              : feature.kind === "obstacle"
                                ? ["#7c3aed", "#c4b5fd"]
                                : minutes > 0
                                  ? [receptorGroupColor(feature.name, receptorGroupColors), `hsl(${350 - 35 * intensity} 78% ${54 - 12 * intensity}%)`]
                                  : [receptorGroupColor(feature.name, receptorGroupColors), "#60a5fa"];
                            return (
                              <CircleMarker
                                key={feature.id}
                                center={feature.point}
                                radius={feature.kind === "receptor" ? 6 + 7 * intensity : feature.kind === "panel" ? 9 : 7}
                                pathOptions={{
                                  color: color[0],
                                  fillColor: color[1],
                                  fillOpacity: 0.9,
                                  bubblingMouseEvents: false,
                                }}
                                eventHandlers={feature.kind === "receptor"
                                  ? contourResultReceptorIds.has(feature.id)
                                    ? {
                                        click: (event) => {
                                          event.originalEvent.stopPropagation();
                                        },
                                      }
                                    : {
                                        click: () => setEditingReceptorId(feature.id),
                                      }
                                  : feature.kind === "panel"
                                    ? {
                                        click: () => setEditingPanelId(feature.id),
                                      }
                                    : {
                                        click: (event) => {
                                          event.originalEvent.stopPropagation();
                                          setEditingObstacleId(feature.id);
                                        },
                                      }}
                              >
                                <Tooltip>
                                  {feature.name}{feature.kind === "receptor" ? ` · ${minutes} glare minutes` : ""}
                                </Tooltip>
                              </CircleMarker>
                            );
                          })}
                        </MapContainer>
                      </div>
                    </div>
                  </div>
                )}

                {resultsTab === "contour-map" && contourResultReceptors.length > 0 && (
                  <div id="results-panel-contour-map" role="tabpanel" aria-labelledby="results-tab-contour-map">
                    <div className="chart-card">
                      <div className="chart-title-row">
                        <div>
                          <h3>IEC risk contours by receptor grid</h3>
                          <p className="muted">Transparent cells and contour lines use the worst IEC risk across the selected case's PV/receptor pairs.</p>
                        </div>
                        <label className="chart-filter">Case
                          <select value={mapCaseFilter} onChange={(event) => setMapCaseFilter(event.target.value)}>
                            <option value="all">All cases</option>
                            {resultCases.map((caseName) => <option key={caseName} value={caseName}>{caseName}</option>)}
                          </select>
                        </label>
                      </div>
                      <div className="contour-legend" aria-label="Contour risk legend">
                        {(["Exempt", "RG1", "RG2", "RG3"] as const).map((risk) => (
                          <span key={risk}>
                            <i style={{ background: CONTOUR_RISK_COLOR[risk] }} />
                            {risk}
                          </span>
                        ))}
                      </div>
                      <div className="result-map-wrap">
                        <MapContainer center={center} zoom={13} scrollWheelZoom className="result-map">
                          <MapVisibility active={workspaceTab === "results" && resultsTab === "contour-map"} />
                          <MapFocus
                            center={center}
                            features={resultFeatures}
                            revision={mapRevision}
                          />
                          <TileLayer
                            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                          />
                          {contourLayers.cells.map((cell) => (
                            <Polygon
                              key={`contour-cell-${cell.receptorId}`}
                              positions={cell.polygon}
                              pathOptions={{
                                color: CONTOUR_RISK_COLOR[cell.risk],
                                fillColor: CONTOUR_RISK_COLOR[cell.risk],
                                fillOpacity: 0.22,
                                stroke: false,
                                interactive: false,
                              }}
                            />
                          ))}
                          {contourLayers.lines.map((line, index) => (
                            <Polyline
                              key={`contour-line-${line.level}-${index}`}
                              positions={line.positions}
                              pathOptions={{
                                color: CONTOUR_RISK_COLOR[line.risk],
                                opacity: 0.95,
                                weight: line.level === 3 ? 3.5 : 2.5,
                                interactive: false,
                              }}
                            />
                          ))}
                          {panels.map((feature) => {
                            return (
                              <PanelSubPanelLayout
                                key={`${feature.id}-contour-layout`}
                                feature={feature}
                                referenceLatitude={center[0]}
                                referenceLongitude={center[1]}
                                keyPrefix="contour"
                              />
                            );
                          })}
                          {obstacles.map((feature) => {
                            const footprint = obstacleFootprint(feature, center[0]);
                            return footprint && (
                              <Polygon
                                key={`${feature.id}-contour-footprint`}
                                positions={footprint}
                                pathOptions={{
                                  color: "#7c3aed",
                                  fillOpacity: 0.2,
                                  bubblingMouseEvents: false,
                                }}
                                eventHandlers={{
                                  click: (event) => {
                                    event.originalEvent.stopPropagation();
                                    setEditingObstacleId(feature.id);
                                  },
                                }}
                              />
                            );
                          })}
                          {resultFeatures.map((feature) => {
                            if (feature.kind !== "receptor") {
                              const color = feature.kind === "panel"
                                ? ["#a16207", "#facc15"]
                                : ["#7c3aed", "#c4b5fd"];
                              return (
                                <CircleMarker
                                  key={feature.id}
                                  center={feature.point}
                                  radius={feature.kind === "panel" ? 9 : 7}
                                  pathOptions={{
                                    color: color[0],
                                    fillColor: color[1],
                                    fillOpacity: 0.9,
                                    bubblingMouseEvents: false,
                                  }}
                                >
                                  <Tooltip>{feature.name}</Tooltip>
                                </CircleMarker>
                              );
                            }
                            const risk = contourLayers.riskByReceptor.get(feature.id) ?? "Exempt";
                            return (
                              <CircleMarker
                                key={feature.id}
                                center={feature.point}
                                radius={4}
                                pathOptions={{
                                  color: receptorGroupColor(feature.name, receptorGroupColors),
                                  fillColor: CONTOUR_RISK_COLOR[risk],
                                  fillOpacity: 0.9,
                                  bubblingMouseEvents: false,
                                }}
                              >
                                <Tooltip>{feature.name} · {risk}</Tooltip>
                              </CircleMarker>
                            );
                          })}
                        </MapContainer>
                      </div>
                      <p className="muted">Boundaries are drawn between the categorical receptor samples. They are visualization aids, not interpolated exposure boundaries or a safety classification.</p>
                    </div>
                  </div>
                )}

                {resultsTab === "sub-panels" && (
                  <div id="results-panel-sub-panels" role="tabpanel" aria-labelledby="results-tab-sub-panels">
                    <div className="chart-card">
                      <div className="chart-title-row">
                        <div>
                          <h3>Glare attribution by PV sub-panel</h3>
                          <p className="muted">The row is divided along its length; each pair-minute is assigned once to the brightest intersecting segment.</p>
                        </div>
                        <div className="chart-filters">
                          <label className="chart-filter">Case
                            <select value={subPanelCaseFilter} onChange={(event) => setSubPanelCaseFilter(event.target.value)}>
                              <option value="all">All cases</option>
                              {resultCases.map((caseName) => <option key={caseName} value={caseName}>{caseName}</option>)}
                            </select>
                          </label>
                          <label className="chart-filter">PV array
                            <select value={subPanelArrayFilter} onChange={(event) => setSubPanelArrayFilter(event.target.value)}>
                              <option value="all">All arrays</option>
                              {resultArrays.map((arrayId) => <option key={arrayId} value={arrayId}>{arrayId}</option>)}
                            </select>
                          </label>
                          <label className="chart-filter">Receptor
                            <select value={subPanelReceptorFilter} onChange={(event) => setSubPanelReceptorFilter(event.target.value)}>
                              <option value="all">All receptors</option>
                              {subPanelResultReceptors.map((receptorId) => <option key={receptorId} value={receptorId}>{receptorId}</option>)}
                            </select>
                          </label>
                        </div>
                      </div>
                      <p className="subpanel-summary">
                        {subPanelGroupCount} segments · {selectedPanelLength.toFixed(2)} m per segment · {subPanelTotalMinutes} attributed pair-minutes
                      </p>
                      {subPanelMinutes.length > 0 && (
                        <>
                          <div className="subpanel-axis-labels">
                            <span>Group 0 · row start</span>
                            <span>Along PV row →</span>
                            <span>Group {subPanelGroupCount - 1} · row end</span>
                          </div>
                          <div className="subpanel-strip" role="img" aria-label="PV row divided into sub-panels and coloured by attributed glare minutes">
                            {subPanelMinutes.map((count, index) => {
                              const ratio = count / subPanelMaxMinutes;
                              const background = count === 0
                                ? "#dce4dd"
                                : `hsl(${145 - ratio * 105} 56% ${52 - ratio * 12}%)`;
                              return (
                                <div
                                  key={index}
                                  className="subpanel-segment"
                                  style={{ backgroundColor: background }}
                                  title={`Sub-panel #${index}: ${count} glare minutes`}
                                >
                                  <span>{index}</span>
                                </div>
                              );
                            })}
                          </div>
                          <div className="subpanel-bars">
                            {subPanelMinutes.map((count, index) => (
                              <div className="subpanel-bar-row" key={index}>
                                <span>#{index}</span>
                                <div className="subpanel-bar-track">
                                  <div
                                    className="subpanel-bar"
                                    style={{
                                      width: `${count === 0 ? 0 : Math.max(1, count / subPanelMaxMinutes * 100)}%`,
                                      backgroundColor: count === 0
                                        ? "#dce4dd"
                                        : `hsl(${145 - (count / subPanelMaxMinutes) * 105} 56% 45%)`,
                                    }}
                                  />
                                </div>
                                <strong>{count}</strong>
                              </div>
                            ))}
                          </div>
                        </>
                      )}
                      <p className="muted">With all receptors or cases selected, this attribution total sums pair-level minutes and can exceed unique site-time minutes.</p>
                    </div>
                  </div>
                )}

                {resultsTab === "time-patterns" && (
                  <div id="results-panel-time-patterns" role="tabpanel" aria-labelledby="results-tab-time-patterns">
                    <div className="chart-card">
                      <h3>Occurrence heatmap · date × local time</h3>
                      <p className="muted">Each cell represents a 30-minute local-time bin; darker cells contain more pair-events.</p>
                      {dailyCounts.length > 0 ? (
                        <>
                          <div className="heatmap-scroll">
                            <svg
                              className="calendar-heatmap"
                              viewBox={`0 0 ${58 + heatmapPlotWidth} 160`}
                              role="img"
                              aria-label="Glare events by date and half-hour of local time"
                            >
                              {[0, 6, 12, 18, 24].map((hour) => {
                                const y = 8 + (24 - hour) * 6;
                                return (
                                  <g key={hour}>
                                    <line
                                      x1="48"
                                      x2={50 + heatmapPlotWidth}
                                      y1={y}
                                      y2={y}
                                      className="heatmap-grid-line"
                                    />
                                    <text
                                      x="42"
                                      y={y + 3}
                                      textAnchor="end"
                                      className="heatmap-y-label"
                                    >
                                      {String(hour).padStart(2, "0")}:00
                                    </text>
                                  </g>
                                );
                              })}
                              <text
                                x="8"
                                y="80"
                                textAnchor="middle"
                                className="heatmap-y-title"
                                transform="rotate(-90 8 80)"
                              >
                                Local time
                              </text>
                              {heatmapCells.map((cell) => {
                                const dayIndex = dailyCounts.findIndex((day) => day.date === cell.date);
                                if (dayIndex < 0) return null;
                                const ratio = Math.log1p(cell.count) / Math.log1p(maxHeatmapCount);
                                return (
                                  <rect
                                    key={`${cell.date}-${cell.half_hour}`}
                                    x={50 + dayIndex * heatmapCellWidth}
                                    y={8 + (47 - cell.half_hour) * 3}
                                    width={heatmapCellWidth}
                                    height="3"
                                    fill={`hsl(215 58% ${90 - ratio * 52}%)`}
                                  >
                                    <title>{cell.date} · {String(Math.floor(cell.half_hour / 2)).padStart(2, "0")}:{cell.half_hour % 2 ? "30" : "00"} · {cell.count} events</title>
                                  </rect>
                                );
                              })}
                            </svg>
                          </div>
                          <div
                            className="heatmap-x-axis"
                            style={{ gridTemplateColumns: `repeat(${Math.max(1, dailyCounts.length)}, minmax(0, 1fr))` }}
                          >
                            {dailyCounts.map((day) => {
                              const date = new Date(`${day.date}T00:00:00`);
                              return (
                                <span key={day.date}>
                                  {date.getDate() === 1
                                    ? date.toLocaleString("en-US", { month: "short" })
                                    : ""}
                                </span>
                              );
                            })}
                          </div>
                          <p className="axis-caption">X: date · Y: site-local time in 30-minute bins · color: 0–{maxHeatmapCount.toLocaleString()} pair-events per bin</p>
                        </>
                      ) : <p className="muted">No time-pattern data is available.</p>}
                    </div>
                    <div className="chart-card">
                      <h3>IEC risk heatmap · date × local time</h3>
                      <p className="muted">Each cell shows the worst IEC-derived risk that actually occurred in that 30-minute local-time bin.</p>
                      {dailyCounts.length > 0 && iecHeatmapCells.length > 0 ? (
                        <>
                          <div className="heatmap-scroll">
                            <svg
                              className="calendar-heatmap"
                              viewBox={`0 0 ${58 + heatmapPlotWidth} 160`}
                              role="img"
                              aria-label="Worst IEC-derived risk by date and half-hour of local time"
                            >
                              {[0, 6, 12, 18, 24].map((hour) => {
                                const y = 8 + (24 - hour) * 6;
                                return (
                                  <g key={hour}>
                                    <line
                                      x1="48"
                                      x2={50 + heatmapPlotWidth}
                                      y1={y}
                                      y2={y}
                                      className="heatmap-grid-line"
                                    />
                                    <text
                                      x="42"
                                      y={y + 3}
                                      textAnchor="end"
                                      className="heatmap-y-label"
                                    >
                                      {String(hour).padStart(2, "0")}:00
                                    </text>
                                  </g>
                                );
                              })}
                              <text
                                x="8"
                                y="80"
                                textAnchor="middle"
                                className="heatmap-y-title"
                                transform="rotate(-90 8 80)"
                              >
                                Local time
                              </text>
                              {iecHeatmapCells.map((cell) => {
                                const dayIndex = dailyCounts.findIndex((day) => day.date === cell.date);
                                if (dayIndex < 0) return null;
                                return (
                                  <rect
                                    key={`${cell.date}-${cell.half_hour}`}
                                    x={50 + dayIndex * heatmapCellWidth}
                                    y={8 + (47 - cell.half_hour) * 3}
                                    width={heatmapCellWidth}
                                    height="3"
                                    fill={IEC_RISK_COLORS[cell.risk]}
                                  >
                                    <title>
                                      {`${cell.date} · ${String(Math.floor(cell.half_hour / 2)).padStart(2, "0")}:${cell.half_hour % 2 ? "30" : "00"} · worst ${cell.risk} · Exempt ${cell.risk_counts.Exempt}, RG1 ${cell.risk_counts.RG1}, RG2 ${cell.risk_counts.RG2}, RG3 ${cell.risk_counts.RG3}`}
                                    </title>
                                  </rect>
                                );
                              })}
                            </svg>
                          </div>
                          <div
                            className="heatmap-x-axis"
                            style={{ gridTemplateColumns: `repeat(${Math.max(1, dailyCounts.length)}, minmax(0, 1fr))` }}
                          >
                            {dailyCounts.map((day) => {
                              const date = new Date(`${day.date}T00:00:00`);
                              return (
                                <span key={day.date}>
                                  {date.getDate() === 1
                                    ? date.toLocaleString("en-US", { month: "short" })
                                    : ""}
                                </span>
                              );
                            })}
                          </div>
                          <div className="iec-heatmap-legend" aria-label="IEC risk colors">
                            {IEC_RISK_GROUPS.map((risk) => (
                              <span key={risk}><i style={{ background: IEC_RISK_COLORS[risk] }} />{risk}</span>
                            ))}
                          </div>
                          <p className="axis-caption">X: date · Y: site-local time in 30-minute bins · color: worst IEC-derived risk in each populated bin</p>
                        </>
                      ) : <p className="muted">No IEC risk heatmap data is available. Rerun the analysis to generate it.</p>}
                    </div>
                    <div className="chart-card">
                      <h3>Daily glare duration</h3>
                      {dailyCounts.length > 0 ? (
                        <>
                          <div className="daily-chart-frame">
                            <div className="chart-y-title">Pair-minutes per day</div>
                            <div className="daily-y-axis" aria-hidden="true">
                              {dailyAxis.ticks.map((tick) => (
                                <span key={tick}>{tick.toLocaleString()}</span>
                              ))}
                            </div>
                            <div className="daily-chart-plot">
                              <div className="daily-grid-lines" aria-hidden="true">
                                {dailyAxis.ticks.map((tick) => <i key={tick} />)}
                              </div>
                              <div className="daily-chart" role="img" aria-label={`Daily glare pair-minutes; vertical axis from 0 to ${dailyAxis.maximum}`}>
                                {dailyCounts.map((day) => {
                                  const height = day.count === 0
                                    ? 0
                                    : Math.max(2, day.count / dailyAxis.maximum * 100);
                                  const date = new Date(`${day.date}T00:00:00`);
                                  const monthLabel = date.getDate() === 1
                                    ? date.toLocaleString("en-US", { month: "short" })
                                    : "";
                                  return (
                                    <div className="daily-bar-wrap" key={day.date} title={`${day.date}: ${day.count} pair-minutes`}>
                                      <div className="daily-bar" style={{ height: `${height}%` }} />
                                      {monthLabel && <small>{monthLabel}</small>}
                                    </div>
                                  );
                                })}
                              </div>
                            </div>
                          </div>
                          <p className="axis-caption">X: day in the study period · Y: event minutes summed across case/receptor pairs</p>
                        </>
                      ) : <p className="muted">No daily event summary is available.</p>}
                    </div>
                  </div>
                )}

                {resultsTab === "sun-position" && (
                  <div id="results-panel-sun-position" role="tabpanel" aria-labelledby="results-tab-sun-position">
                    <div className="chart-card">
                      <h3>Annual sun path</h3>
                      <p className="muted">Annual positions are coloured through the year. Overlay curves show the three reference dates in local site time.</p>
                      <svg className="sun-path-chart" viewBox="0 0 420 390" role="img" aria-label="Annual solar path">
                        {[38, 77, 116, 155].map((radius, index) => (
                          <g key={radius}>
                            <circle cx="210" cy="190" r={radius} fill="none" stroke="#dce4dd" strokeWidth="1" />
                            <text x="216" y={190 - radius + 12} className="sun-grid-label">
                              {[90, 60, 30, 0][index]}°
                            </text>
                          </g>
                        ))}
                        <line x1="55" x2="365" y1="190" y2="190" className="sun-axis-line" />
                        <line x1="210" x2="210" y1="35" y2="345" className="sun-axis-line" />
                        <text x="210" y="18" textAnchor="middle" className="sun-compass-label">N</text>
                        <text x="386" y="194" textAnchor="middle" className="sun-compass-label">E</text>
                        <text x="210" y="374" textAnchor="middle" className="sun-compass-label">S</text>
                        <text x="34" y="194" textAnchor="middle" className="sun-compass-label">W</text>
                        {job.summary.sun_path_points?.map((point) => {
                          const radians = point.azimuth_deg * Math.PI / 180;
                          const radius = (90 - point.elevation_deg) / 90 * 155;
                          const x = 210 + Math.sin(radians) * radius;
                          const y = 190 - Math.cos(radians) * radius;
                          const hue = (point.day_of_year / 365) * 360;
                          return (
                            <circle
                              key={point.timestamp}
                              cx={x}
                              cy={y}
                              r="1.7"
                              fill={`hsl(${hue} 58% 45%)`}
                              opacity="0.7"
                            >
                              <title>{point.timestamp} · azimuth {point.azimuth_deg.toFixed(1)}° · elevation {point.elevation_deg.toFixed(1)}°</title>
                            </circle>
                          );
                        })}
                        {job.summary.sun_path_reference_days?.map((referenceDay, index) => {
                          const points = referenceDay.points.map((point) => {
                            const radians = point.azimuth_deg * Math.PI / 180;
                            const radius = (90 - point.elevation_deg) / 90 * 155;
                            const x = 210 + Math.sin(radians) * radius;
                            const y = 190 - Math.cos(radians) * radius;
                            return `${x},${y}`;
                          });
                          if (points.length < 2) return null;
                          return (
                            <polyline
                              key={referenceDay.date}
                              points={points.join(" ")}
                              fill="none"
                              stroke={SUN_PATH_REFERENCE_COLORS[index % SUN_PATH_REFERENCE_COLORS.length]}
                              strokeWidth="2.5"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                              aria-label={`${referenceDay.date} sun path`}
                            />
                          );
                        })}
                      </svg>
                      <ul className="sun-path-reference-legend" aria-label="Reference date curves">
                        {job.summary.sun_path_reference_days?.map((referenceDay, index) => (
                          <li key={referenceDay.date}>
                            <span
                              className="sun-path-reference-swatch"
                              style={{ borderTopColor: SUN_PATH_REFERENCE_COLORS[index % SUN_PATH_REFERENCE_COLORS.length] }}
                              aria-hidden="true"
                            />
                            <span>{referenceDay.date}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div className="chart-card">
                      <h3>Glare events by sun position</h3>
                      <p className="muted">Event count by 15° azimuth and 5° elevation bins. This is not an IEC risk classification.</p>
                      <div className="sun-grid">
                        {(sunPositionCounts.length ? [...sunPositionCounts].reverse() : []).map((row, rowIndex) => {
                          const elevationBin = sunPositionCounts.length - rowIndex - 1;
                          return (
                            <div className="sun-grid-row" key={elevationBin}>
                              <span>{elevationBin * 5}°</span>
                              <div className="sun-grid-cells">
                                {Array.from({ length: 24 }, (_, azimuthBin) => {
                                  const count = row[azimuthBin] ?? 0;
                                  const ratio = Math.log1p(count) / Math.log1p(maxSunPositionCount);
                                  return (
                                    <span
                                      key={azimuthBin}
                                      style={{ backgroundColor: count === 0 ? "#f0f3f0" : `hsl(28 78% ${91 - ratio * 48}%)` }}
                                      title={`${azimuthBin * 15}°–${azimuthBin * 15 + 15}° azimuth, ${elevationBin * 5}°–${elevationBin * 5 + 5}° elevation: ${count} events`}
                                    />
                                  );
                                })}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                      <div className="sun-grid-axis"><span>North · 0°</span><span>East · 90°</span><span>South · 180°</span><span>West · 270°</span></div>
                    </div>
                  </div>
                )}

                {resultsTab === "events" && (
                  <div id="results-panel-events" role="tabpanel" aria-labelledby="results-tab-events">
                    <div className="pair-results">
                      <div className="chart-title-row">
                        <div>
                          <h3>Glare events</h3>
                          <p className="muted">Showing {events.length.toLocaleString()} of {job.summary.event_count.toLocaleString()} case/receptor events.</p>
                        </div>
                      </div>
                      {events.length === 0 ? <p className="muted">No glare events met the current DNI and geometry criteria.</p> : (
                        <div className="table-scroll">
                          <table>
                            <thead><tr><th>Time</th><th>Case / receptor</th><th>Sub-panel</th><th>Solar azimuth / elevation</th><th>DNI</th><th>Reflected irradiance</th><th>IEC-derived retinal group</th><th>Blue-light branch</th><th>Thermal tmax</th><th>Blue tmax</th><th>ICNIRP thermal ELV</th></tr></thead>
                            <tbody>
                              {events.map((event, index) => (
                                <tr key={`${event.timestamp}-${event.array_id}-${event.receptor_id}-${index}`}>
                                  <td>{new Date(event.timestamp).toLocaleString()}</td>
                                  <td>{event.case} / {event.receptor_id}</td>
                                  <td>#{event.sub_panel_index ?? 0}</td>
                                  <td>{event.solar_azimuth_deg.toFixed(1)}° / {event.solar_elevation_deg.toFixed(1)}°</td>
                                  <td>{event.dni_w_m2.toFixed(1)} W/m²</td>
                                  <td>{event.reflected_irradiance_w_m2.toFixed(3)} W/m²</td>
                                  <td>{event.iec_risk_eye ?? "—"}</td>
                                  <td>{blueBranchLabel(event.iec_blue_branch)}</td>
                                  <td>{exposureTimeLabel(event.iec_tmax_thermal_s)}</td>
                                  <td>{blueTmaxLabel(event.iec_tmax_blue_s, event.iec_tmax_blue_status)}</td>
                                  <td>{event.icnirp_thermal_elv_ratio === undefined ? "—" : `${event.icnirp_thermal_elv_ratio.toFixed(2)}×`}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                      {events.length < job.summary.event_count && (
                        <button className="load-more-button" onClick={() => void loadMoreEvents()} disabled={eventsLoading}>
                          {eventsLoading ? "Loading…" : "Load more events"}
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {resultsTab === "reflectivity" && (
                  <div id="results-panel-reflectivity" role="tabpanel" aria-labelledby="results-tab-reflectivity">
                    <ReflectivityView curves={job.summary.reflectivity_curves} />
                  </div>
                )}

                {resultsTab === "iec" && (
                  <div id="results-panel-iec" role="tabpanel" aria-labelledby="results-tab-iec">
                    {!iecAssessment ? (
                      <div className="chart-card">
                        <h3>IEC / ICNIRP assessment unavailable</h3>
                        <p className="muted">This job was calculated before IEC screening was added. Run a new analysis to generate IEC 62471 and ICNIRP comparison results.</p>
                      </div>
                    ) : (
                      <>
                        <div className="chart-card">
                          <h3>IEC-derived retinal screening (blue-light and thermal)</h3>
                          <p className="muted">{iecAssessment.edition} · IEC 62471 is scoped to electrically powered broadband sources; reflected sunlight from PV is outside that stated scope. These groups are screening analogies, not an IEC classification or safety conclusion. Only the retinal blue-light and thermal channels are modeled.</p>
                          <p className="muted">The source angular extent is estimated from parent-array geometry rather than measured from the reflected apparent source. Spectral reflectance and atmospheric attenuation are also approximations; see Model limitations.</p>
                          <p className="muted">DNI: {iecAssessment.clear_sky_dni_model.name}; Linke turbidity {iecAssessment.clear_sky_dni_model.linke_turbidity ?? "pvlib lookup"} ({iecAssessment.clear_sky_dni_model.linke_turbidity_source}).</p>
                          <div className="iec-legend" aria-label="IEC risk-group legend">
                            {IEC_RISK_GROUPS.map((group) => (
                              <span key={group}><i style={{ backgroundColor: IEC_RISK_COLORS[group] }} />{group}</span>
                            ))}
                          </div>
                          <div className="iec-risk-list">
                            {Object.entries(iecAssessment.risk_group_counts_by_case).map(([caseName, counts]) => {
                              const total = IEC_RISK_GROUPS.reduce((sum, group) => sum + (counts[group] ?? 0), 0);
                              return (
                                <div className="iec-risk-row" key={caseName}>
                                  <span>{caseName}</span>
                                  <div className="iec-risk-track" role="img" aria-label={`${caseName}: ${IEC_RISK_GROUPS.map((group) => `${group} ${counts[group] ?? 0}`).join(", ")}`}>
                                    {IEC_RISK_GROUPS.map((group) => {
                                      const count = counts[group] ?? 0;
                                      return count > 0 ? (
                                        <span
                                          key={group}
                                          className="iec-risk-segment"
                                          style={{ width: `${count / Math.max(1, total) * 100}%`, backgroundColor: IEC_RISK_COLORS[group] }}
                                          title={`${group}: ${count} events`}
                                        />
                                      ) : null;
                                    })}
                                  </div>
                                  <strong>{total}</strong>
                                </div>
                              );
                            })}
                          </div>
                        </div>

                        <div className="chart-card">
                          <h3>Modeled exposure-time estimates (tmax)</h3>
                          <p className="muted">Per case/receptor minimum from IEC retinal-thermal and blue-light calculations. Blue-light results use the source-size branch and duration-dependent averaging. A no-finite-limit result is shown at the 10,000 s plot cap and labeled explicitly; the cap is not a physical exposure limit.</p>
                          {iecPairs.length === 0 ? <p className="muted">No glare events to assess for this study.</p> : (
                            <>
                              <div className="iec-legend">
                                <span><i className="iec-thermal-key" />Thermal</span>
                                <span><i className="iec-blue-key" />Blue light</span>
                                {(["RG1", "RG2", "RG3"] as const).map((group) => (
                                  <span key={group}>
                                    <i
                                      className="iec-tmax-risk-key"
                                      style={{ backgroundColor: IEC_RISK_COLORS[group] }}
                                    />
                                    {group} background
                                  </span>
                                ))}
                              </div>
                              <p className="iec-tmax-background-note">
                                Background bands: red below 0.25 s · yellow from 0.25–10 s · yellow-green above 10 s. Marker position remains the calculated tmax.
                              </p>
                              <div className="iec-tmax-axis"><span>0.001 s</span><span>1 s</span><span>10,000 s</span></div>
                              <div className="iec-tmax-list">
                                {iecPairs.map((pair) => (
                                  (() => {
                                    const blueUnbounded = pair.iec_tmax_blue_status === "unbounded";
                                    const blueLabel = blueUnbounded
                                      ? "No limit (plot cap 10,000 s)"
                                      : blueTmaxLabel(pair.iec_min_tmax_blue_s, pair.iec_tmax_blue_status);
                                    const branchCounts = pair.iec_blue_branch_counts;
                                    const smallCount = branchCounts?.small_source_irradiance ?? 0;
                                    const extendedCount = branchCounts?.extended_source_radiance ?? 0;
                                    return (
                                      <div className="iec-tmax-row" key={`${pair.case}-${pair.array_id}-${pair.receptor_id}`}>
                                        <span>{pair.case} / {pair.receptor_id}{branchCounts && <small>{smallCount} small-source / {extendedCount} extended-source events</small>}</span>
                                        <div
                                          className="iec-tmax-track"
                                          role="img"
                                          aria-label={`${pair.case} ${pair.receptor_id}: worst risk ${pair.iec_worst_risk ?? "not available"}, thermal ${exposureTimeLabel(pair.iec_min_tmax_thermal_s)}, blue ${blueLabel}`}
                                        >
                                          <i className="iec-thermal-marker" style={{ left: `${tmaxPosition(pair.iec_min_tmax_thermal_s)}%` }} />
                                          <i className="iec-blue-marker" style={{ left: `${blueUnbounded ? 100 : tmaxPosition(pair.iec_min_tmax_blue_s)}%` }} />
                                        </div>
                                        <strong>{exposureTimeLabel(pair.iec_min_tmax_thermal_s)} / {blueLabel}</strong>
                                      </div>
                                    );
                                  })()
                                ))}
                              </div>
                            </>
                          )}
                        </div>

                        <div className="chart-card">
                          <h3>ICNIRP 2013 retinal-thermal ELV cross-check</h3>
                          <p className="muted">Peak ICNIRP-weighted thermal radiance divided by its steady-state limit (2.8 × 10⁴ / α). A ratio above 1 indicates an exceedance in this limited cross-check, not a complete exposure assessment. It shares the unvalidated source-size estimate and does not model exposure duration; ICNIRP does not define IEC risk groups.</p>
                          <p className="muted">{iecAssessment.icnirp_crosscheck}</p>
                          {iecPairs.length === 0 ? <p className="muted">No glare events to compare with the ICNIRP ELV.</p> : (
                            <>
                              <div className="icnirp-threshold-label">1× ELV threshold</div>
                              <div className="icnirp-list">
                                {iecPairs.map((pair) => {
                                  const ratio = pair.icnirp_peak_thermal_elv_ratio ?? 0;
                                  return (
                                    <div className="icnirp-row" key={`${pair.case}-${pair.array_id}-${pair.receptor_id}`}>
                                      <span>{pair.case} / {pair.receptor_id}</span>
                                      <div className="icnirp-track" role="img" aria-label={`${pair.case} ${pair.receptor_id}: ${ratio.toFixed(2)} times the ICNIRP steady-state ELV`}>
                                        <i className="icnirp-threshold" style={{ left: `${icnirpThresholdPercent}%` }} />
                                        <i
                                          className={pair.icnirp_thermal_elv_exceeded ? "icnirp-value exceeded" : "icnirp-value"}
                                          style={{ width: `${Math.min(100, ratio / icnirpMaxRatio * 100)}%` }}
                                        />
                                      </div>
                                      <strong>{ratio.toFixed(2)}×</strong>
                                    </div>
                                  );
                                })}
                              </div>
                            </>
                          )}
                        </div>

                        {spectralPlot && (
                          <>
                            <div className="chart-card">
                              <h3>IEC spectral weighting functions</h3>
                              <p className="muted">Blue-light B(λ) and retinal-thermal R(λ), applied to the IEC 60904-3:2019 direct reference spectrum.</p>
                              <div className="iec-svg-scroll">
                                <svg className="iec-spectral-chart" viewBox="0 0 700 230" role="img" aria-label="IEC blue-light and retinal thermal spectral weighting curves">
                                  <text x="10" y="120" textAnchor="middle" transform="rotate(-90 10 120)" className="iec-axis-label">Weight (log₁₀)</text>
                                  {weightLogRange.ticks.map((exponent) => {
                                    const y = 202 - (exponent - weightLogRange.logMinimum) / Math.max(1, weightLogRange.logMaximum - weightLogRange.logMinimum) * 190;
                                    return <g key={exponent}><line x1="42" x2="662" y1={y} y2={y} className="iec-grid-line" /><text x="34" y={y + 3} textAnchor="end" className="iec-axis-label">10^{exponent}</text></g>;
                                  })}
                                  {[300, 500, 700, 900, 1100, 1300].map((value) => {
                                    const x = 42 + (value - 280) / 1120 * 620;
                                    return <text key={value} x={x} y="218" textAnchor="middle" className="iec-axis-label">{value}</text>;
                                  })}
                                  <path d={chartLogLinePath(spectralPlot.wavelength_nm, spectralPlot.blue_weight, 280, 1400, weightLogRange.logMinimum, weightLogRange.logMaximum)} className="iec-blue-line" />
                                  <path d={chartLogLinePath(spectralPlot.wavelength_nm, spectralPlot.thermal_weight, 280, 1400, weightLogRange.logMinimum, weightLogRange.logMaximum)} className="iec-thermal-line" />
                                </svg>
                              </div>
                              <div className="iec-legend">
                                <span><i className="iec-blue-key" />B(λ) · k={spectralPlot.weights.k_blue.toFixed(4)}</span>
                                <span><i className="iec-thermal-key" />R(λ) · k={spectralPlot.weights.k_thermal_iec.toFixed(4)}</span>
                                <span>ICNIRP R(λ) · k={spectralPlot.weights.k_thermal_icnirp.toFixed(4)}</span>
                              </div>
                            </div>
                            <div className="chart-card">
                              <h3>Hazard-weighted solar spectra</h3>
                              <p className="muted">B(λ) and R(λ)-weighted spectra in W·m⁻²·nm⁻¹. The log Y axis starts at 10⁻³ and the wavelength range is 280–1400 nm.</p>
                              <div className="iec-svg-scroll">
                                <svg className="iec-spectral-chart" viewBox="0 0 700 230" role="img" aria-label="IEC blue and thermal weighted spectra">
                                  <text x="10" y="120" textAnchor="middle" transform="rotate(-90 10 120)" className="iec-axis-label">W·m⁻²·nm⁻¹ (log₁₀)</text>
                                  {weightedLogRange.ticks.map((exponent) => {
                                    const y = 202 - (exponent - weightedLogRange.logMinimum) / Math.max(1, weightedLogRange.logMaximum - weightedLogRange.logMinimum) * 190;
                                    return <g key={exponent}><line x1="42" x2="662" y1={y} y2={y} className="iec-grid-line" /><text x="34" y={y + 3} textAnchor="end" className="iec-axis-label">10^{exponent}</text></g>;
                                  })}
                                  {[300, 500, 700, 900, 1100, 1300].map((value) => {
                                    const x = 42 + (value - 280) / 1120 * 620;
                                    return <text key={value} x={x} y="218" textAnchor="middle" className="iec-axis-label">{value}</text>;
                                  })}
                                  <path d={chartLogLinePath(spectralPlot.wavelength_nm, spectralPlot.blue_weighted_spectrum, 280, 1400, weightedLogRange.logMinimum, weightedLogRange.logMaximum)} className="iec-blue-line" />
                                  <path d={chartLogLinePath(spectralPlot.wavelength_nm, spectralPlot.thermal_weighted_spectrum, 280, 1400, weightedLogRange.logMinimum, weightedLogRange.logMaximum)} className="iec-thermal-line" />
                                </svg>
                              </div>
                              <div className="iec-legend">
                                <span><i className="iec-blue-key" />B-weighted</span>
                                <span><i className="iec-thermal-key" />R-weighted</span>
                              </div>
                              <p className="muted">Reflectance model: {iecAssessment.reflectance_model}. IEC reflectance is evaluated independently from the existing monochromatic glare output.</p>
                            </div>
                            <div className="chart-card">
                              <h3>Direct reference solar spectrum</h3>
                              <p className="muted">IEC 60904-3:2019 direct reference spectrum in W·m⁻²·nm⁻¹ using a linear Y axis from zero.</p>
                              <div className="iec-svg-scroll">
                                <svg className="iec-spectral-chart" viewBox="0 0 700 230" role="img" aria-label="Direct reference solar spectrum">
                                  <text x="10" y="120" textAnchor="middle" transform="rotate(-90 10 120)" className="iec-axis-label">W·m⁻²·nm⁻¹</text>
                                  {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
                                    const y = 202 - ratio * 190;
                                    return <g key={ratio}><line x1="42" x2="662" y1={y} y2={y} className="iec-grid-line" /><text x="34" y={y + 3} textAnchor="end" className="iec-axis-label">{(spectralMax * ratio).toPrecision(2)}</text></g>;
                                  })}
                                  {[300, 500, 700, 900, 1100, 1300].map((value) => {
                                    const x = 42 + (value - 280) / 1120 * 620;
                                    return <text key={value} x={x} y="218" textAnchor="middle" className="iec-axis-label">{value}</text>;
                                  })}
                                  <path d={chartLinePath(spectralPlot.wavelength_nm, spectralPlot.direct_spectrum_w_m2_nm, 280, 1400, spectralMax)} className="iec-spectrum-line" />
                                </svg>
                              </div>
                              <div className="iec-legend">
                                <span><i className="iec-spectrum-key" />Direct reference</span>
                              </div>
                            </div>
                          </>
                        )}
                      </>
                    )}
                  </div>
                )}

                {resultsTab === "figure-gallery" && (
                  <div id="results-panel-figure-gallery" role="tabpanel" aria-labelledby="results-tab-figure-gallery">
                    <FigureGallery apiBase={API_BASE} studyId={job.study_id} summary={job.summary} />
                  </div>
                )}

                {resultsTab === "model-notes" && (
                  <div id="results-panel-model-notes" role="tabpanel" aria-labelledby="results-tab-model-notes">
                    <div className="chart-card">
                      <h3>Figure coverage</h3>
                      <ul className="coverage-list">
                        <li><strong>Included:</strong> site/receptor glare map, per-sub-panel attribution and pair risk summary. The gallery displays Figures 01–04.</li>
                        <li><strong>Not included:</strong> 3D worst-case ray rendering or calculated spatial IEC risk surfaces. Categorical contour samples are available separately. IEC 62471 risk/exposure screening, spectral figures, and a separate ICNIRP steady-state ELV comparison remain available in the IEC / ICNIRP tab; they are not certified safety assessments.</li>
                        <li><strong>Sub-panel counts:</strong> each case/receptor minute is assigned once to the brightest intersecting segment. Summing across receptors or cases counts pair-minutes, not unique site-wide minutes.</li>
                      </ul>
                    </div>
                    <div className="chart-card">
                      <h3>Model limitations</h3>
                      <ul className="limitations">
                        {job.summary.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}
                      </ul>
                    </div>
                  </div>
                )}
              </>
            )}
            {!job && <p className="muted">Add map features and run an analysis to view results here.</p>}
            {job && ["queued", "running"].includes(job.status) && <p className="muted">Calculating solar position and receptor geometry…</p>}
            {job?.status === "failed" && <p className="error-message">{job.error ?? "Analysis failed."}</p>}
            {job?.status === "cancelled" && <p className="muted">{job.error ?? "Analysis cancelled."}</p>}
          </section>
        </div>
      </div>
      {editingPanel && (() => {
        const placement = panelPlacementValue(editingPanel);
        return (
          <div
            className="modal-backdrop"
            role="presentation"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) closePanelEditor();
            }}
          >
            <section
              className="receptor-editor"
              role="dialog"
              aria-modal="true"
              aria-labelledby="panel-editor-title"
            >
              <div className="receptor-editor-header">
                <div>
                  <p className="section-label">PV LOCATION PARAMETERS</p>
                  <h2 id="panel-editor-title">{editingPanel.name}</h2>
                </div>
                <button
                  className="modal-close"
                  onClick={closePanelEditor}
                  aria-label="Close PV editor"
                >
                  ×
                </button>
              </div>
              <label className="receptor-id-field">
                Internal ID
                <input value={editingPanel.id} readOnly />
              </label>
              <div className="receptor-editor-grid">
                <label>Name
                  <input
                    value={editingPanel.name}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, { name: event.target.value })
                    }
                  />
                </label>
                <label>Latitude
                  <input
                    type="number"
                    min="-90"
                    max="90"
                    step="any"
                    value={Number.isFinite(editingPanel.point[0])
                      ? editingPanel.point[0]
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        point: [
                          event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                          editingPanel.point[1],
                        ],
                      })
                    }
                  />
                </label>
                <label>Longitude
                  <input
                    type="number"
                    min="-180"
                    max="180"
                    step="any"
                    value={Number.isFinite(editingPanel.point[1])
                      ? editingPanel.point[1]
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        point: [
                          editingPanel.point[0],
                          event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        ],
                      })
                    }
                  />
                </label>
                <label>Length (m)
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={Number.isFinite(placement.lengthM) ? placement.lengthM : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          lengthM: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Width (m)
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={Number.isFinite(placement.widthM) ? placement.widthM : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          widthM: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Height AGL (m)
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={Number.isFinite(
                      featureHeightValue(editingPanel, String(DEFAULT_PANEL_HEIGHT_AGL_M)),
                    )
                      ? featureHeightValue(editingPanel, String(DEFAULT_PANEL_HEIGHT_AGL_M))
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        heightAglM: event.target.value === ""
                          ? Number.NaN
                          : Number(event.target.value),
                      })
                    }
                  />
                </label>
                <label>Ground elevation, local reference (m)
                  <input
                    type="number"
                    step="any"
                    value={Number.isFinite(placement.groundElevationM)
                      ? placement.groundElevationM
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          groundElevationM: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Azimuth (°)
                  <input
                    type="number"
                    min="0"
                    max="359.999"
                    step="any"
                    value={Number.isFinite(placement.azimuthDeg)
                      ? placement.azimuthDeg
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          azimuthDeg: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Tilt (°)
                  <input
                    type="number"
                    min="0"
                    max="90"
                    step="any"
                    value={Number.isFinite(placement.tiltDeg) ? placement.tiltDeg : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          tiltDeg: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Glass type
                  <select
                    value={placement.glassType}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          glassType: event.target.value as PanelPlacement["glassType"],
                        },
                      })
                    }
                  >
                    <option value="smooth">Smooth glass</option>
                    <option value="smooth_arc">Smooth glass with ARC</option>
                  </select>
                </label>
                <label>ARC refractive index
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={Number.isFinite(placement.glassIndex)
                      ? placement.glassIndex
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          glassIndex: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Glass substrate index
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={Number.isFinite(placement.substrateIndex)
                      ? placement.substrateIndex
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          substrateIndex: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Design wavelength (nm)
                  <input
                    type="number"
                    min="0.01"
                    step="any"
                    value={Number.isFinite(placement.designWavelengthNm)
                      ? placement.designWavelengthNm
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          designWavelengthNm: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
                <label>Sub-panel groups
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={Number.isFinite(placement.subPanelGroups)
                      ? placement.subPanelGroups
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          subPanelGroups: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                  <small className="field-guidance">
                    Set enough groups so each sub-panel is shorter than 4% of the
                    nearest receptor-to-PV distance: PV length ÷ groups &lt; 0.04 ×
                    nearest distance.
                  </small>
                </label>
                <label>Slope error (rad)
                  <input
                    type="number"
                    min="0"
                    max="0.1"
                    step="any"
                    value={Number.isFinite(placement.slopeErrorRad)
                      ? placement.slopeErrorRad
                      : ""}
                    onChange={(event) =>
                      updatePanel(editingPanel.id, {
                        panel: {
                          slopeErrorRad: event.target.value === ""
                            ? Number.NaN
                            : Number(event.target.value),
                        },
                      })
                    }
                  />
                </label>
              </div>
              <div className="modal-actions">
                <button className="primary" onClick={closePanelEditor}>Done</button>
              </div>
            </section>
          </div>
        );
      })()}
      {editingObstacle?.obstacle && (
        <ObstacleEditor
          key={editingObstacle.id}
          feature={editingObstacle}
          placement={editingObstacle.obstacle}
          onNameChange={(name) => updateObstacleFeature(editingObstacle.id, { name })}
          onCoordinateChange={(axis, value) => updateObstacleCoordinate(editingObstacle.id, axis, value)}
          onPlacementChange={(key, value) => updateObstaclePlacement(editingObstacle.id, key, value)}
          onClose={closeObstacleEditor}
        />
      )}
      {editingReceptor && (
        <div
          className="modal-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeReceptorEditor();
          }}
        >
          <section
            className="receptor-editor"
            role="dialog"
            aria-modal="true"
            aria-labelledby="receptor-editor-title"
          >
            <div className="receptor-editor-header">
              <div>
                <p className="section-label">RECEPTOR PARAMETERS</p>
                <h2 id="receptor-editor-title">{editingReceptor.name}</h2>
              </div>
              <button
                className="modal-close"
                onClick={closeReceptorEditor}
                aria-label="Close receptor editor"
              >
                ×
              </button>
            </div>
            <label className="receptor-id-field">
              Internal ID
              <input value={editingReceptor.id} readOnly />
            </label>
            <div className="receptor-editor-grid">
              <label>Name
                <input
                  value={editingReceptor.name}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, { name: event.target.value })
                  }
                />
              </label>
              <label>Latitude
                <input
                  type="number"
                  min="-90"
                  max="90"
                  step="any"
                  value={Number.isFinite(editingReceptor.point[0])
                    ? editingReceptor.point[0]
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      point: [
                        event.target.value === ""
                          ? Number.NaN
                          : Number(event.target.value),
                        editingReceptor.point[1],
                      ],
                    })
                  }
                />
              </label>
              <label>Longitude
                <input
                  type="number"
                  min="-180"
                  max="180"
                  step="any"
                  value={Number.isFinite(editingReceptor.point[1])
                    ? editingReceptor.point[1]
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      point: [
                        editingReceptor.point[0],
                        event.target.value === ""
                          ? Number.NaN
                          : Number(event.target.value),
                      ],
                    })
                  }
                />
              </label>
              <label>Height AGL (m)
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={Number.isFinite(
                    receptorHeightValue(editingReceptor, settings.receptorHeight),
                  )
                    ? receptorHeightValue(editingReceptor, settings.receptorHeight)
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      heightAglM: event.target.value === ""
                        ? Number.NaN
                        : Number(event.target.value),
                    })
                  }
                />
              </label>
              <label>Ground elevation, local reference (m)
                <input
                  type="number"
                  step="any"
                  value={Number.isFinite(editingReceptor.groundElevationM ?? 0)
                    ? (editingReceptor.groundElevationM ?? 0)
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      groundElevationM: event.target.value === ""
                        ? Number.NaN
                        : Number(event.target.value),
                    })
                  }
                />
              </label>
              <label>Aperture width (m)
                <input
                  type="number"
                  min="0.000001"
                  step="any"
                  value={Number.isFinite(editingReceptor.apertureWidthM ?? 0.01)
                    ? (editingReceptor.apertureWidthM ?? 0.01)
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      apertureWidthM: event.target.value === ""
                        ? Number.NaN
                        : Number(event.target.value),
                    })
                  }
                />
              </label>
              <label>Aperture height (m)
                <input
                  type="number"
                  min="0.000001"
                  step="any"
                  value={Number.isFinite(editingReceptor.apertureHeightM ?? 0.01)
                    ? (editingReceptor.apertureHeightM ?? 0.01)
                    : ""}
                  onChange={(event) =>
                    updateReceptor(editingReceptor.id, {
                      apertureHeightM: event.target.value === ""
                        ? Number.NaN
                        : Number(event.target.value),
                    })
                  }
                />
              </label>
            </div>
            <p className="receptor-editor-note">
              Ground elevation is relative to this study's local reference, not
              sea level. Aperture dimensions are stored but the current calculation
              still treats the receptor as a point.
            </p>
            <div className="modal-actions">
              <button className="primary" onClick={closeReceptorEditor}>Done</button>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}
