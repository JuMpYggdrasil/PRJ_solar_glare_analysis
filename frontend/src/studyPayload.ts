import type { MapFeature } from "./geojson";

export interface StudyReceptorPayload {
  id: string;
  name: string;
  latitude_deg: number;
  longitude_deg: number;
  height_agl_m: number;
  ground_elevation_m: number;
  aperture_width_m: number;
  aperture_height_m: number;
}

export function buildReceptorPayload(
  receptors: MapFeature[],
  defaultHeightAglM: string,
): StudyReceptorPayload[] {
  return receptors.map((feature) => {
    const fallbackHeight = defaultHeightAglM.trim() === ""
      ? Number.NaN
      : Number(defaultHeightAglM);
    const height = feature.heightAglM ?? fallbackHeight;
    if (!Number.isFinite(height) || height < 0) {
      throw new Error(`Enter a valid height for receptor '${feature.name}'.`);
    }
    return {
      id: feature.id,
      name: feature.name,
      latitude_deg: feature.point[0],
      longitude_deg: feature.point[1],
      height_agl_m: height,
      ground_elevation_m: feature.groundElevationM ?? 0,
      aperture_width_m: feature.apertureWidthM ?? 0.01,
      aperture_height_m: feature.apertureHeightM ?? 0.01,
    };
  });
}
