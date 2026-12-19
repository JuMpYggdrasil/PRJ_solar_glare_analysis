export type MapFeatureKind = "receptor" | "panel" | "obstacle";

export interface ObstaclePlacement {
  baseHeightAglM: number;
  groundElevationM: number;
  scaleFactor: number;
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
}

export interface PanelPlacement {
  lengthM: number;
  widthM: number;
  groundElevationM: number;
  azimuthDeg: number;
  tiltDeg: number;
  glassType: "smooth" | "smooth_arc";
  glassIndex: number;
  substrateIndex: number;
  designWavelengthNm: number;
  subPanelGroups: number;
  slopeErrorRad: number;
}

export const DEFAULT_PANEL_HEIGHT_AGL_M = 12.5;
export const DEFAULT_PANEL_PLACEMENT: PanelPlacement = {
  lengthM: 100,
  widthM: 2,
  groundElevationM: 0,
  azimuthDeg: 98,
  tiltDeg: 15,
  glassType: "smooth_arc",
  glassIndex: 1.3,
  substrateIndex: 1.526,
  designWavelengthNm: 600,
  subPanelGroups: 5,
  slopeErrorRad: 0,
};

export interface MapFeature {
  kind: MapFeatureKind;
  point: [latitude: number, longitude: number];
  id: string;
  name: string;
  heightAglM?: number | null;
  groundElevationM?: number | null;
  apertureWidthM?: number | null;
  apertureHeightM?: number | null;
  panel?: PanelPlacement;
  obstacle?: ObstaclePlacement;
}

export const DEFAULT_OBSTACLE_PLACEMENT: ObstaclePlacement = {
  baseHeightAglM: 0,
  groundElevationM: 0,
  scaleFactor: 1,
  yawDeg: 0,
  pitchDeg: 0,
  rollDeg: 0,
};

export function parseGeoJsonFeatures(input: unknown): Array<Omit<MapFeature, "id">> {
  if (!input || typeof input !== "object") {
    throw new Error("GeoJSON must be an object.");
  }
  const collection = input as { type?: unknown; features?: unknown };
  if (collection.type !== "FeatureCollection" || !Array.isArray(collection.features)) {
    throw new Error("Expected a GeoJSON FeatureCollection.");
  }

  return collection.features.map((feature, index) => {
    if (!feature || typeof feature !== "object") {
      throw new Error(`Feature ${index + 1} is invalid.`);
    }
    const item = feature as {
      type?: unknown;
      geometry?: { type?: unknown; coordinates?: unknown } | null;
      properties?: {
        kind?: unknown;
        id?: unknown;
        name?: unknown;
        heightAglM?: unknown;
        groundElevationM?: unknown;
        apertureWidthM?: unknown;
        apertureHeightM?: unknown;
        panel?: unknown;
        obstacle?: unknown;
      } | null;
    };
    if (item.type !== "Feature" || item.geometry?.type !== "Point") {
      throw new Error(`Feature ${index + 1} must be a Point.`);
    }
    const coordinates = item.geometry.coordinates;
    if (
      !Array.isArray(coordinates) ||
      typeof coordinates[0] !== "number" ||
      typeof coordinates[1] !== "number" ||
      !Number.isFinite(coordinates[0]) ||
      !Number.isFinite(coordinates[1]) ||
      coordinates[0] < -180 ||
      coordinates[0] > 180 ||
      coordinates[1] < -90 ||
      coordinates[1] > 90
    ) {
      throw new Error(`Feature ${index + 1} has invalid WGS84 coordinates.`);
    }
    const kind = item.properties?.kind;
    if (kind !== "receptor" && kind !== "panel" && kind !== "obstacle") {
      throw new Error(`Feature ${index + 1} has an unsupported map feature kind.`);
    }
    const name = item.properties?.name;
    if (name !== undefined && (typeof name !== "string" || name.trim().length === 0)) {
      throw new Error(`Feature ${index + 1} has an invalid name.`);
    }
    const point: [number, number] = [coordinates[1], coordinates[0]];
    const obstacle = kind === "obstacle"
      ? parseObstaclePlacement(item.properties?.obstacle, index)
      : undefined;
    const panel = kind === "panel"
      ? parsePanelPlacement(item.properties?.panel, index)
      : undefined;
    const heightAglM = parseReceptorHeight(item.properties?.heightAglM, kind, index);
    if ((kind === "panel" || kind === "receptor") && heightAglM == null) {
      throw new Error(`Feature ${index + 1} is missing AGL height.`);
    }
    const groundElevationM = parseReceptorNumber(
      item.properties?.groundElevationM,
      "ground elevation",
      kind,
      index,
    );
    const apertureWidthM = parseReceptorNumber(
      item.properties?.apertureWidthM,
      "aperture width",
      kind,
      index,
      true,
    );
    const apertureHeightM = parseReceptorNumber(
      item.properties?.apertureHeightM,
      "aperture height",
      kind,
      index,
      true,
    );
    return {
      kind,
      point,
      name: typeof name === "string" ? name : `${kind} ${index + 1}`,
      heightAglM,
      groundElevationM,
      apertureWidthM,
      apertureHeightM,
      panel,
      obstacle,
    };
  });
}

function parsePanelPlacement(
  value: unknown,
  index: number,
): PanelPlacement | undefined {
  if (value === undefined || value === null) {
    throw new Error(`Feature ${index + 1} is missing PV settings.`);
  }
  if (!value || typeof value !== "object") {
    throw new Error(`Feature ${index + 1} has invalid PV settings.`);
  }
  const placement = value as Record<string, unknown>;
  const readNumber = (field: keyof PanelPlacement): number => {
    const number = placement[field];
    if (typeof number !== "number" || !Number.isFinite(number)) {
      throw new Error(`Feature ${index + 1} has invalid PV setting '${field}'.`);
    }
    return number;
  };
  const glassType = placement.glassType;
  if (glassType !== "smooth" && glassType !== "smooth_arc") {
    throw new Error(`Feature ${index + 1} has invalid PV glass type.`);
  }
  const parsed = {
    lengthM: readNumber("lengthM"),
    widthM: readNumber("widthM"),
    groundElevationM: readNumber("groundElevationM"),
    azimuthDeg: readNumber("azimuthDeg"),
    tiltDeg: readNumber("tiltDeg"),
    glassType: glassType as PanelPlacement["glassType"],
    glassIndex: readNumber("glassIndex"),
    substrateIndex: readNumber("substrateIndex"),
    designWavelengthNm: readNumber("designWavelengthNm"),
    subPanelGroups: readNumber("subPanelGroups"),
    slopeErrorRad: readNumber("slopeErrorRad"),
  };
  if (
    parsed.lengthM <= 0 ||
    parsed.widthM <= 0 ||
    parsed.azimuthDeg < 0 ||
    parsed.azimuthDeg >= 360 ||
    parsed.tiltDeg < 0 ||
    parsed.tiltDeg > 90 ||
    parsed.glassIndex <= 0 ||
    parsed.substrateIndex <= 0 ||
    parsed.designWavelengthNm <= 0 ||
    !Number.isInteger(parsed.subPanelGroups) ||
    parsed.subPanelGroups < 1 ||
    parsed.slopeErrorRad < 0 ||
    parsed.slopeErrorRad > 0.1
  ) {
    throw new Error(`Feature ${index + 1} has PV settings outside supported ranges.`);
  }
  return parsed;
}

function parseReceptorNumber(
  value: unknown,
  field: string,
  kind: MapFeatureKind,
  index: number,
  positive = false,
): number | undefined {
  if (kind !== "receptor") return undefined;
  if (value === undefined || value === null) {
    throw new Error(`Feature ${index + 1} is missing ${field}.`);
  }
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    (positive && value <= 0)
  ) {
    throw new Error(`Feature ${index + 1} has an invalid ${field}.`);
  }
  return value;
}

function parseReceptorHeight(
  value: unknown,
  kind: MapFeatureKind,
  index: number,
): number | undefined {
  if (kind !== "receptor" && kind !== "panel") return undefined;
  if (value === undefined || value === null) {
    throw new Error(`Feature ${index + 1} is missing AGL height.`);
  }
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    throw new Error(`Feature ${index + 1} has an invalid AGL height.`);
  }
  return value;
}

function parseObstaclePlacement(value: unknown, index: number): ObstaclePlacement {
  if (value === undefined) return { ...DEFAULT_OBSTACLE_PLACEMENT };
  if (!value || typeof value !== "object") {
    throw new Error(`Feature ${index + 1} has invalid obstacle settings.`);
  }
  const placement = value as Record<string, unknown>;
  const readNumber = (field: keyof ObstaclePlacement): number => {
    const number = placement[field];
    if (typeof number !== "number" || !Number.isFinite(number)) {
      throw new Error(`Feature ${index + 1} has invalid obstacle setting '${field}'.`);
    }
    return number;
  };
  const parsed = {
    baseHeightAglM: readNumber("baseHeightAglM"),
    groundElevationM: readNumber("groundElevationM"),
    scaleFactor: readNumber("scaleFactor"),
    yawDeg: readNumber("yawDeg"),
    pitchDeg: readNumber("pitchDeg"),
    rollDeg: readNumber("rollDeg"),
  };
  if (
    parsed.baseHeightAglM < 0 ||
    parsed.scaleFactor <= 0 ||
    parsed.yawDeg < 0 ||
    parsed.yawDeg >= 360 ||
    parsed.pitchDeg < -180 ||
    parsed.pitchDeg > 180 ||
    parsed.rollDeg < -180 ||
    parsed.rollDeg > 180
  ) {
    throw new Error(`Feature ${index + 1} has obstacle settings outside supported ranges.`);
  }
  return parsed;
}

export function toGeoJson(features: MapFeature[]): string {
  return JSON.stringify(
    {
      type: "FeatureCollection",
      features: features.map((feature) => ({
        type: "Feature",
        properties: {
          kind: feature.kind,
          id: feature.id,
          name: feature.name,
          ...((feature.kind === "receptor" || feature.kind === "panel") &&
          feature.heightAglM != null
            ? { heightAglM: feature.heightAglM }
            : {}),
          ...(feature.kind === "receptor"
            ? {
                groundElevationM: feature.groundElevationM ?? 0,
                apertureWidthM: feature.apertureWidthM ?? 0.01,
                apertureHeightM: feature.apertureHeightM ?? 0.01,
              }
            : {}),
          ...(feature.kind === "panel" && feature.panel
            ? { panel: feature.panel }
            : {}),
          ...(feature.kind === "obstacle" ? { obstacle: feature.obstacle } : {}),
        },
        geometry: {
          type: "Point",
          coordinates: [feature.point[1], feature.point[0]],
        },
      })),
    },
    null,
    2,
  );
}
