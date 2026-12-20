export type MapFeatureKind = "receptor" | "panel" | "obstacle";

export interface MeshObstaclePlacement {
  shape?: never;
  baseHeightAglM: number;
  groundElevationM: number;
  scaleFactor: number;
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
}

export interface BoxObstaclePlacement {
  shape: "box";
  baseHeightAglM: number;
  groundElevationM: number;
  widthM: number;
  lengthM: number;
  heightM: number;
  yawDeg: number;
}

export interface CylinderObstaclePlacement {
  shape: "cylinder";
  baseHeightAglM: number;
  groundElevationM: number;
  diameterM: number;
  heightM: number;
}

export type ObstaclePlacement = MeshObstaclePlacement | BoxObstaclePlacement | CylinderObstaclePlacement;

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

export const DEFAULT_OBSTACLE_PLACEMENT: MeshObstaclePlacement = {
  baseHeightAglM: 0,
  groundElevationM: 0,
  scaleFactor: 1,
  yawDeg: 0,
  pitchDeg: 0,
  rollDeg: 0,
};

export const DEFAULT_BOX_PLACEMENT: BoxObstaclePlacement = {
  shape: "box",
  baseHeightAglM: 0,
  groundElevationM: 0,
  widthM: 10,
  lengthM: 10,
  heightM: 10,
  yawDeg: 0,
};

export const DEFAULT_CYLINDER_PLACEMENT: CylinderObstaclePlacement = {
  shape: "cylinder",
  baseHeightAglM: 0,
  groundElevationM: 0,
  diameterM: 10,
  heightM: 10,
};

export function boxFootprint(
  point: [number, number],
  box: BoxObstaclePlacement,
  referenceLatitude: number,
): [number, number][] | null {
  const { widthM, lengthM, yawDeg } = box;
  const cosineLatitude = Math.cos(referenceLatitude * Math.PI / 180);
  if (
    ![...point, widthM, lengthM, yawDeg, referenceLatitude].every(Number.isFinite) ||
    widthM <= 0 || lengthM <= 0 || Math.abs(cosineLatitude) < 1e-12
  ) return null;
  const angle = yawDeg * Math.PI / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const metresToDegrees = 180 / (Math.PI * 6_371_000);
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => {
    const east = x * widthM / 2 * cos + y * lengthM / 2 * sin;
    const north = -x * widthM / 2 * sin + y * lengthM / 2 * cos;
    return [point[0] + north * metresToDegrees, point[1] + east * metresToDegrees / cosineLatitude];
  });
}

export function cylinderFootprint(
  point: [number, number],
  cylinder: CylinderObstaclePlacement,
  referenceLatitude: number,
): [number, number][] | null {
  const cosineLatitude = Math.cos(referenceLatitude * Math.PI / 180);
  if (
    ![...point, cylinder.diameterM, referenceLatitude].every(Number.isFinite) ||
    cylinder.diameterM <= 0 || Math.abs(cosineLatitude) < 1e-12
  ) return null;
  const metresToDegrees = 180 / (Math.PI * 6_371_000);
  const radius = cylinder.diameterM / 2;
  // Match CYLINDER_SECTIONS in the calculation engine.
  return Array.from({ length: 64 }, (_, index) => {
    const angle = 2 * Math.PI * index / 64;
    return [
      point[0] + radius * Math.sin(angle) * metresToDegrees,
      point[1] + radius * Math.cos(angle) * metresToDegrees / cosineLatitude,
    ];
  });
}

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

export function parseObstaclePlacement(value: unknown, index: number): ObstaclePlacement {
  if (value === undefined) return { ...DEFAULT_OBSTACLE_PLACEMENT };
  if (!value || typeof value !== "object") {
    throw new Error(`Feature ${index + 1} has invalid obstacle settings.`);
  }
  const placement = value as Record<string, unknown>;
  const readNumber = (field: string): number => {
    const number = placement[field];
    if (typeof number !== "number" || !Number.isFinite(number)) {
      throw new Error(`Feature ${index + 1} has invalid obstacle setting '${field}'.`);
    }
    return number;
  };
  if (placement.shape === "box") {
    const box: BoxObstaclePlacement = {
      shape: "box",
      baseHeightAglM: readNumber("baseHeightAglM"),
      groundElevationM: readNumber("groundElevationM"),
      widthM: readNumber("widthM"),
      lengthM: readNumber("lengthM"),
      heightM: readNumber("heightM"),
      yawDeg: readNumber("yawDeg"),
    };
    if (
      box.baseHeightAglM < 0 || box.widthM <= 0 || box.lengthM <= 0 ||
      box.heightM <= 0 || box.yawDeg < 0 || box.yawDeg >= 360
    ) {
      throw new Error(`Feature ${index + 1} has obstacle settings outside supported ranges.`);
    }
    return box;
  }
  if (placement.shape === "cylinder") {
    const cylinder: CylinderObstaclePlacement = {
      shape: "cylinder",
      baseHeightAglM: readNumber("baseHeightAglM"),
      groundElevationM: readNumber("groundElevationM"),
      diameterM: readNumber("diameterM"),
      heightM: readNumber("heightM"),
    };
    if (cylinder.baseHeightAglM < 0 || cylinder.diameterM <= 0 || cylinder.heightM <= 0) {
      throw new Error(`Feature ${index + 1} has obstacle settings outside supported ranges.`);
    }
    return cylinder;
  }
  if (placement.shape !== undefined) {
    throw new Error(`Feature ${index + 1} has an unsupported obstacle shape.`);
  }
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

export function validateObstacleFeature(feature: MapFeature, index: number): void {
  if (!feature.name.trim() || feature.name.length > 200) {
    throw new Error(`Obstacle ${index + 1} must have a name of 1–200 characters.`);
  }
  const [latitude, longitude] = feature.point;
  if (
    !Number.isFinite(latitude) || latitude < -90 || latitude > 90 ||
    !Number.isFinite(longitude) || longitude < -180 || longitude > 180
  ) {
    throw new Error(`Obstacle '${feature.name}' has invalid coordinates.`);
  }
  if (!feature.obstacle) throw new Error(`Obstacle '${feature.name}' has no placement settings.`);
  parseObstaclePlacement(feature.obstacle, index);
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
