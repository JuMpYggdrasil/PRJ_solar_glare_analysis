import type { LatLngTuple } from "leaflet";
import type { MapFeature } from "./geojson";

export type ContourRisk = "Exempt" | "RG1" | "RG2" | "RG3";

interface ContourPair {
  case: string;
  receptor_id: string;
  iec_worst_risk?: string | null;
}

export interface ContourCell {
  receptorId: string;
  risk: ContourRisk;
  polygon: LatLngTuple[];
}

export interface ContourLine {
  level: 1 | 2 | 3;
  risk: Exclude<ContourRisk, "Exempt">;
  positions: [LatLngTuple, LatLngTuple];
}

export interface ContourLayers {
  cells: ContourCell[];
  lines: ContourLine[];
  riskByReceptor: Map<string, ContourRisk>;
}

export const CONTOUR_RISK_RANK: Record<ContourRisk, number> = {
  Exempt: 0,
  RG1: 1,
  RG2: 2,
  RG3: 3,
};

export const CONTOUR_RISK_COLOR: Record<ContourRisk, string> = {
  Exempt: "#65a30d",
  RG1: "#facc15",
  RG2: "#f97316",
  RG3: "#b91c1c",
};

function normalizeRisk(value: string | null | undefined): ContourRisk {
  return value === "RG1" || value === "RG2" || value === "RG3"
    ? value
    : "Exempt";
}

function parseGridPosition(receptor: MapFeature): [number, number] | null {
  const match = /^contour-receptor-(\d+)-(\d+)$/.exec(receptor.id);
  if (!match) return null;
  return [Number(match[1]), Number(match[2])];
}

function midpoint(first: LatLngTuple, second: LatLngTuple): LatLngTuple {
  return [
    (first[0] + second[0]) / 2,
    (first[1] + second[1]) / 2,
  ];
}

function edgeSegments(
  threshold: 1 | 2 | 3,
  corners: [LatLngTuple, LatLngTuple, LatLngTuple, LatLngTuple],
  ranks: [number, number, number, number],
): Array<[LatLngTuple, LatLngTuple]> {
  const edges: Array<[LatLngTuple, LatLngTuple]> = [
    [corners[0], corners[1]],
    [corners[1], corners[2]],
    [corners[2], corners[3]],
    [corners[3], corners[0]],
  ];
  const crossings = edges.flatMap(([first, second], index) => {
    const secondRank = ranks[(index + 1) % 4];
    return (ranks[index] >= threshold) !== (secondRank >= threshold)
      ? [midpoint(first, second)]
      : [];
  });
  if (crossings.length === 2) return [[crossings[0], crossings[1]]];
  if (crossings.length === 4) {
    return [[crossings[0], crossings[1]], [crossings[2], crossings[3]]];
  }
  return [];
}

export function buildContourLayers(
  receptors: MapFeature[],
  pairs: ContourPair[],
  caseFilter: string,
  spacingM: number,
  referenceLatitude: number,
): ContourLayers {
  if (!Number.isFinite(spacingM) || spacingM <= 0) {
    return { cells: [], lines: [], riskByReceptor: new Map() };
  }
  const riskByReceptor = new Map<string, ContourRisk>(
    receptors.map((receptor) => [receptor.id, "Exempt"]),
  );
  for (const pair of pairs) {
    if (caseFilter !== "all" && pair.case !== caseFilter) continue;
    const current = riskByReceptor.get(pair.receptor_id);
    if (current === undefined) continue;
    const candidate = normalizeRisk(pair.iec_worst_risk);
    if (CONTOUR_RISK_RANK[candidate] > CONTOUR_RISK_RANK[current]) {
      riskByReceptor.set(pair.receptor_id, candidate);
    }
  }

  const degreesPerMetre = 180 / (Math.PI * 6_371_000);
  const halfLatitude = spacingM * degreesPerMetre / 2;
  const halfLongitude = halfLatitude / Math.max(
    1e-12,
    Math.cos(referenceLatitude * Math.PI / 180),
  );
  const cells = receptors.map((receptor) => ({
    receptorId: receptor.id,
    risk: riskByReceptor.get(receptor.id) ?? "Exempt",
    polygon: [
      [receptor.point[0] - halfLatitude, receptor.point[1] - halfLongitude],
      [receptor.point[0] - halfLatitude, receptor.point[1] + halfLongitude],
      [receptor.point[0] + halfLatitude, receptor.point[1] + halfLongitude],
      [receptor.point[0] + halfLatitude, receptor.point[1] - halfLongitude],
    ] as LatLngTuple[],
  }));

  const grid = new Map<string, { feature: MapFeature; row: number; column: number }>();
  for (const receptor of receptors) {
    const position = parseGridPosition(receptor);
    if (position) {
      grid.set(`${position[0]}:${position[1]}`, {
        feature: receptor,
        row: position[0],
        column: position[1],
      });
    }
  }
  const lines: ContourLine[] = [];
  for (const { row, column } of grid.values()) {
    const bottomLeft = grid.get(`${row}:${column}`);
    const bottomRight = grid.get(`${row}:${column + 1}`);
    const topLeft = grid.get(`${row + 1}:${column}`);
    const topRight = grid.get(`${row + 1}:${column + 1}`);
    if (!bottomLeft || !bottomRight || !topLeft || !topRight) continue;
    const corners: [LatLngTuple, LatLngTuple, LatLngTuple, LatLngTuple] = [
      topLeft.feature.point,
      topRight.feature.point,
      bottomRight.feature.point,
      bottomLeft.feature.point,
    ];
    const ranks: [number, number, number, number] = [
      CONTOUR_RISK_RANK[riskByReceptor.get(topLeft.feature.id) ?? "Exempt"],
      CONTOUR_RISK_RANK[riskByReceptor.get(topRight.feature.id) ?? "Exempt"],
      CONTOUR_RISK_RANK[riskByReceptor.get(bottomRight.feature.id) ?? "Exempt"],
      CONTOUR_RISK_RANK[riskByReceptor.get(bottomLeft.feature.id) ?? "Exempt"],
    ];
    for (const level of [1, 2, 3] as const) {
      for (const positions of edgeSegments(level, corners, ranks)) {
        lines.push({
          level,
          risk: level === 1 ? "RG1" : level === 2 ? "RG2" : "RG3",
          positions,
        });
      }
    }
  }
  return { cells, lines, riskByReceptor };
}
