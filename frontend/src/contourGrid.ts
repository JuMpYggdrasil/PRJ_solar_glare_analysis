import type { MapFeature } from "./geojson";

const EARTH_RADIUS_M = 6_371_000;

type LocalPoint = [eastM: number, northM: number];

export interface ContourGridOptions {
  spacingM: number;
  marginM: number;
  receiverHeightM: number;
  maxReceptors: number;
  excludeInsidePanels: boolean;
}

export interface ContourGridResult {
  receptors: MapFeature[];
  candidateCount: number;
  excludedCount: number;
}

export function pointToLocal(
  point: [latitude: number, longitude: number],
  referenceLatitude: number,
  referenceLongitude: number,
): LocalPoint {
  const latitude = referenceLatitude * Math.PI / 180;
  return [
    EARTH_RADIUS_M * Math.cos(latitude) * (
      (point[1] - referenceLongitude) * Math.PI / 180
    ),
    EARTH_RADIUS_M * (
      (point[0] - referenceLatitude) * Math.PI / 180
    ),
  ];
}

export function pointFromLocal(
  point: LocalPoint,
  referenceLatitude: number,
  referenceLongitude: number,
): [number, number] {
  const latitude = referenceLatitude * Math.PI / 180;
  const metresToDegrees = 180 / (Math.PI * EARTH_RADIUS_M);
  return [
    referenceLatitude + point[1] * metresToDegrees,
    referenceLongitude + point[0] * metresToDegrees / Math.cos(latitude),
  ];
}

export function panelFootprintLocal(
  feature: MapFeature,
  referenceLatitude: number,
  referenceLongitude: number,
): LocalPoint[] {
  if (feature.kind !== "panel" || !feature.panel) {
    throw new Error(`Feature '${feature.name}' is not a configured PV location.`);
  }
  const panel = feature.panel;
  if (
    !Number.isFinite(panel.lengthM) ||
    panel.lengthM <= 0 ||
    !Number.isFinite(panel.widthM) ||
    panel.widthM <= 0 ||
    !Number.isFinite(panel.azimuthDeg) ||
    !Number.isFinite(panel.tiltDeg)
  ) {
    throw new Error(`PV location '${feature.name}' has invalid dimensions.`);
  }
  const center = pointToLocal(
    feature.point,
    referenceLatitude,
    referenceLongitude,
  );
  const azimuth = panel.azimuthDeg * Math.PI / 180;
  const tilt = panel.tiltDeg * Math.PI / 180;
  const lengthAxis: LocalPoint = panel.tiltDeg <= 1e-12
    ? [0, 1]
    : [Math.cos(azimuth), -Math.sin(azimuth)];
  const widthAxis: LocalPoint = panel.tiltDeg <= 1e-12
    ? [1, 0]
    : [-Math.sin(azimuth), -Math.cos(azimuth)];
  const halfLength = panel.lengthM / 2;
  const halfWidth = panel.widthM * Math.cos(tilt) / 2;
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(
    ([widthSign, lengthSign]) => [
      center[0]
        + widthSign * halfWidth * widthAxis[0]
        + lengthSign * halfLength * lengthAxis[0],
      center[1]
        + widthSign * halfWidth * widthAxis[1]
        + lengthSign * halfLength * lengthAxis[1],
    ],
  );
}

function pointOnSegment(
  point: LocalPoint,
  first: LocalPoint,
  second: LocalPoint,
): boolean {
  const cross = (
    point[0] - first[0]
  ) * (
    second[1] - first[1]
  ) - (
    point[1] - first[1]
  ) * (
    second[0] - first[0]
  );
  const scale = Math.max(
    1,
    Math.abs(second[0] - first[0]),
    Math.abs(second[1] - first[1]),
  );
  if (Math.abs(cross) > 1e-9 * scale) return false;
  const dot = (
    point[0] - first[0]
  ) * (
    point[0] - second[0]
  ) + (
    point[1] - first[1]
  ) * (
    point[1] - second[1]
  );
  return dot <= 0;
}

export function panelSubPanelFootprintsLocal(
  feature: MapFeature,
  referenceLatitude: number,
  referenceLongitude: number,
): LocalPoint[][] {
  if (!feature.panel) {
    throw new Error(`PV location '${feature.name}' is missing panel settings.`);
  }
  const groupCount = feature.panel.subPanelGroups;
  if (!Number.isInteger(groupCount) || groupCount < 1) {
    throw new Error(`PV location '${feature.name}' has invalid sub-panel groups.`);
  }
  const footprint = panelFootprintLocal(
    feature,
    referenceLatitude,
    referenceLongitude,
  );
  return Array.from({ length: groupCount }, (_, index) => {
    const start = index / groupCount;
    const end = (index + 1) / groupCount;
    const pointAt = (first: LocalPoint, second: LocalPoint, ratio: number): LocalPoint => [
      first[0] + (second[0] - first[0]) * ratio,
      first[1] + (second[1] - first[1]) * ratio,
    ];
    return [
      pointAt(footprint[0], footprint[3], start),
      pointAt(footprint[1], footprint[2], start),
      pointAt(footprint[1], footprint[2], end),
      pointAt(footprint[0], footprint[3], end),
    ];
  });
}

export function pointInPolygon(
  point: LocalPoint,
  polygon: LocalPoint[],
): boolean {
  let inside = false;
  for (let index = 0, previous = polygon.length - 1; index < polygon.length; previous = index++) {
    const currentPoint = polygon[index];
    const previousPoint = polygon[previous];
    if (pointOnSegment(point, previousPoint, currentPoint)) return true;
    const intersects = (
      currentPoint[1] > point[1]
    ) !== (
      previousPoint[1] > point[1]
    ) && point[0] < (
      previousPoint[0] - currentPoint[0]
    ) * (
      point[1] - currentPoint[1]
    ) / (
      previousPoint[1] - currentPoint[1]
    ) + currentPoint[0];
    if (intersects) inside = !inside;
  }
  return inside;
}

function validateOptions(options: ContourGridOptions): void {
  if (!Number.isFinite(options.spacingM) || options.spacingM <= 0) {
    throw new Error("Contour receptor spacing must be a positive number.");
  }
  if (!Number.isFinite(options.marginM) || options.marginM < 0) {
    throw new Error("Contour margin must be zero or a positive number.");
  }
  if (!Number.isFinite(options.receiverHeightM) || options.receiverHeightM < 0) {
    throw new Error("Contour receiver height must be zero or a positive number.");
  }
  if (!Number.isInteger(options.maxReceptors) || options.maxReceptors <= 0) {
    throw new Error("Contour max receptors must be a positive integer.");
  }
}

export function generateContourReceptors(
  panels: MapFeature[],
  referenceLatitude: number,
  referenceLongitude: number,
  options: ContourGridOptions,
): ContourGridResult {
  validateOptions(options);
  if (!Number.isFinite(referenceLatitude) || !Number.isFinite(referenceLongitude)) {
    throw new Error("Enter valid site coordinates before running contour analysis.");
  }
  if (Math.abs(Math.cos(referenceLatitude * Math.PI / 180)) < 1e-12) {
    throw new Error("Contour receptor conversion is not supported at the poles.");
  }
  if (panels.length === 0) {
    throw new Error("Add at least one PV location before running contour analysis.");
  }
  const footprints = panels.map((panel) => (
    panelFootprintLocal(panel, referenceLatitude, referenceLongitude)
  ));
  const points = footprints.flat();
  const minEast = Math.min(...points.map((point) => point[0])) - options.marginM;
  const maxEast = Math.max(...points.map((point) => point[0])) + options.marginM;
  const minNorth = Math.min(...points.map((point) => point[1])) - options.marginM;
  const maxNorth = Math.max(...points.map((point) => point[1])) + options.marginM;
  const columnCount = Math.floor((maxEast - minEast) / options.spacingM) + 1;
  const rowCount = Math.floor((maxNorth - minNorth) / options.spacingM) + 1;
  const candidateCount = columnCount * rowCount;
  if (!Number.isSafeInteger(candidateCount) || candidateCount > options.maxReceptors) {
    throw new Error(
      `Contour grid would create ${candidateCount.toLocaleString()} receptor points, above the limit of ${options.maxReceptors.toLocaleString()}. Increase spacing or reduce margin.`,
    );
  }

  const receptors: MapFeature[] = [];
  let excludedCount = 0;
  for (let row = 0; row < rowCount; row += 1) {
    const north = minNorth + row * options.spacingM;
    for (let column = 0; column < columnCount; column += 1) {
      const localPoint: LocalPoint = [
        minEast + column * options.spacingM,
        north,
      ];
      const excluded = options.excludeInsidePanels
        && footprints.some((footprint) => pointInPolygon(localPoint, footprint));
      if (excluded) {
        excludedCount += 1;
        continue;
      }
      const idSuffix = `${row + 1}-${column + 1}`;
      receptors.push({
        kind: "receptor",
        id: `contour-receptor-${idSuffix}`,
        name: `contour_r${row + 1}_c${column + 1}`,
        point: pointFromLocal(
          localPoint,
          referenceLatitude,
          referenceLongitude,
        ),
        heightAglM: options.receiverHeightM,
        groundElevationM: 0,
        apertureWidthM: 0.01,
        apertureHeightM: 0.01,
      });
    }
  }
  if (receptors.length === 0) {
    throw new Error("Contour settings produce no receptor points outside the PV footprints.");
  }
  return { receptors, candidateCount, excludedCount };
}
