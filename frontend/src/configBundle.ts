import { strToU8, zipSync } from "fflate";
import type { MapFeature } from "./geojson";

export interface StudySettings {
  projectName: string;
  caseName: string;
  latitude: string;
  longitude: string;
  siteAltitudeM: string;
  siteTemperatureC: string;
  linkeTurbidity?: string;
  timezone: string;
  start: string;
  end: string;
  minimumDni: string;
  attenuation: "none" | "beer_lambert";
  visibility: string;
  attenuationWavelength: string;
  receptorHeight: string;
}

export interface BundleMesh {
  fileName: string;
  format: "glb" | "gltf";
}

export interface WorkspaceConfigBundle {
  format: "solarglare-study-config";
  schemaVersion: 2;
  settings: StudySettings;
  features: MapFeature[];
  mesh: BundleMesh | null;
}

function isValidLocalDateTime(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 16) === value;
}

export function validateConfigBundle(bundle: WorkspaceConfigBundle): void {
  if (bundle.format !== "solarglare-study-config" || bundle.schemaVersion !== 2) {
    throw new Error("Only study configuration bundle version 2 is supported.");
  }
  const { settings } = bundle;
  if (!settings.projectName.trim() || !settings.caseName.trim()) {
    throw new Error("Project and case names are required.");
  }
  const numericRanges: Array<[keyof StudySettings, number, number, boolean, boolean]> = [
    ["latitude", -90, 90, false, false],
    ["longitude", -180, 180, false, false],
    ["siteAltitudeM", -500, 10000, false, false],
    ["siteTemperatureC", -100, 100, false, false],
    ["minimumDni", 0, Number.POSITIVE_INFINITY, false, false],
    ["visibility", 0, Number.POSITIVE_INFINITY, true, false],
    ["attenuationWavelength", 0, Number.POSITIVE_INFINITY, true, false],
    ["receptorHeight", 0, Number.POSITIVE_INFINITY, false, false],
  ];
  for (const [field, minimum, maximum, exclusiveMinimum, exclusiveMaximum] of numericRanges) {
    const value = Number(settings[field]);
    if (
      !Number.isFinite(value) ||
      (exclusiveMinimum ? value <= minimum : value < minimum) ||
      (exclusiveMaximum ? value >= maximum : value > maximum)
    ) {
      throw new Error(`Setting '${field}' is outside its supported range.`);
    }
    if (settings.linkeTurbidity?.trim()) {
      const value = Number(settings.linkeTurbidity);
      if (!Number.isFinite(value) || value <= 0) {
        throw new Error("Linke turbidity must be a positive number or blank for the pvlib lookup.");
      }
    }
  }
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: settings.timezone });
  } catch {
    throw new Error(`Unknown IANA timezone '${settings.timezone}'.`);
  }
  if (
    !isValidLocalDateTime(settings.start) ||
    !isValidLocalDateTime(settings.end) ||
    settings.end <= settings.start
  ) {
    throw new Error("Study interval must use valid local times with end after start.");
  }
  const ids = new Set<string>();
  for (const feature of bundle.features) {
    if (ids.has(feature.id)) throw new Error("Map feature IDs must be unique.");
    ids.add(feature.id);
    if (
      !feature.name.trim() ||
      !Number.isFinite(feature.point[0]) ||
      !Number.isFinite(feature.point[1]) ||
      feature.point[0] < -90 ||
      feature.point[0] > 90 ||
      feature.point[1] < -180 ||
      feature.point[1] > 180
    ) {
      throw new Error(`Map feature '${feature.name}' has invalid details.`);
    }
    if (
      feature.kind === "panel" &&
      (feature.heightAglM == null || feature.panel == null)
    ) {
      throw new Error(`PV location '${feature.name}' requires complete panel settings.`);
    }
    if (
      feature.kind === "receptor" &&
      (
        feature.heightAglM == null ||
        feature.groundElevationM == null ||
        feature.apertureWidthM == null ||
        feature.apertureHeightM == null
      )
    ) {
      throw new Error(`Receptor '${feature.name}' requires complete receptor settings.`);
    }
    if (
      (feature.kind === "receptor" || feature.kind === "panel") &&
      feature.heightAglM != null &&
      (!Number.isFinite(feature.heightAglM) || feature.heightAglM < 0)
    ) {
      throw new Error(`Feature '${feature.name}' has an invalid AGL height.`);
    }
    if (feature.kind === "receptor") {
      if (
        feature.groundElevationM != null &&
        !Number.isFinite(feature.groundElevationM)
      ) {
        throw new Error(`Receptor '${feature.name}' has an invalid ground elevation.`);
      }
      if (
        (feature.apertureWidthM != null &&
          (!Number.isFinite(feature.apertureWidthM) || feature.apertureWidthM <= 0)) ||
        (feature.apertureHeightM != null &&
          (!Number.isFinite(feature.apertureHeightM) || feature.apertureHeightM <= 0))
      ) {
        throw new Error(`Receptor '${feature.name}' has invalid aperture dimensions.`);
      }
    }
    if (feature.kind === "obstacle") {
      const placement = feature.obstacle;
      if (!placement) throw new Error(`Obstacle '${feature.name}' has no placement settings.`);
      if (
        !Number.isFinite(placement.baseHeightAglM) ||
        placement.baseHeightAglM < 0 ||
        !Number.isFinite(placement.groundElevationM) ||
        !Number.isFinite(placement.scaleFactor) ||
        placement.scaleFactor <= 0 ||
        !Number.isFinite(placement.yawDeg) ||
        placement.yawDeg < 0 ||
        placement.yawDeg >= 360 ||
        !Number.isFinite(placement.pitchDeg) ||
        placement.pitchDeg < -180 ||
        placement.pitchDeg > 180 ||
        !Number.isFinite(placement.rollDeg) ||
        placement.rollDeg < -180 ||
        placement.rollDeg > 180
      ) {
        throw new Error(`Obstacle '${feature.name}' has invalid placement settings.`);
      }
    }
    if (feature.kind === "panel" && feature.panel) {
      const panel = feature.panel;
      if (
        !Number.isFinite(panel.lengthM) ||
        panel.lengthM <= 0 ||
        !Number.isFinite(panel.widthM) ||
        panel.widthM <= 0 ||
        !Number.isFinite(panel.groundElevationM) ||
        !Number.isFinite(panel.azimuthDeg) ||
        panel.azimuthDeg < 0 ||
        panel.azimuthDeg >= 360 ||
        !Number.isFinite(panel.tiltDeg) ||
        panel.tiltDeg < 0 ||
        panel.tiltDeg > 90 ||
        (panel.glassType !== "smooth" && panel.glassType !== "smooth_arc") ||
        !Number.isFinite(panel.glassIndex) ||
        panel.glassIndex <= 0 ||
        !Number.isFinite(panel.substrateIndex) ||
        panel.substrateIndex <= 0 ||
        !Number.isFinite(panel.designWavelengthNm) ||
        panel.designWavelengthNm <= 0 ||
        !Number.isInteger(panel.subPanelGroups) ||
        panel.subPanelGroups < 1 ||
        !Number.isFinite(panel.slopeErrorRad) ||
        panel.slopeErrorRad < 0 ||
        panel.slopeErrorRad > 0.1
      ) {
        throw new Error(`PV location '${feature.name}' has invalid settings.`);
      }
    }
  }
  if (bundle.features.some((feature) => feature.kind === "obstacle") && !bundle.mesh) {
    throw new Error("An obstacle mesh must be included with obstacle placements.");
  }
  if (
    bundle.mesh &&
    (bundle.mesh.fileName.includes("/") ||
      bundle.mesh.fileName.includes("\\") ||
      /[\u0000-\u001f\u007f]/.test(bundle.mesh.fileName) ||
      !bundle.mesh.fileName.toLowerCase().endsWith(`.${bundle.mesh.format}`))
  ) {
    throw new Error("Obstacle mesh metadata is invalid.");
  }
}

export function createConfigBundleArchive(
  bundle: WorkspaceConfigBundle,
  meshBytes?: Uint8Array,
): Uint8Array {
  validateConfigBundle(bundle);
  if (Boolean(bundle.mesh) !== Boolean(meshBytes)) {
    throw new Error("The bundle mesh metadata and mesh file must be provided together.");
  }
  const files: Record<string, Uint8Array> = {
    "manifest.json": strToU8(JSON.stringify(bundle, null, 2)),
  };
  if (bundle.mesh && meshBytes) {
    files[`assets/obstacle.${bundle.mesh.format}`] = meshBytes;
  }
  return zipSync(files, { level: 6 });
}
