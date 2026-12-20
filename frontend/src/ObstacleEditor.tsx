import { useState } from "react";
import type {
  BoxObstaclePlacement,
  CylinderObstaclePlacement,
  MapFeature,
  MeshObstaclePlacement,
  ObstaclePlacement,
} from "./geojson";

type PlacementKey = Exclude<keyof BoxObstaclePlacement | keyof CylinderObstaclePlacement | keyof MeshObstaclePlacement, "shape">;
type NumericKey = "latitude" | "longitude" | PlacementKey;
type FieldKey = "name" | NumericKey;
type Values = Record<FieldKey, string>;

interface NumericField {
  key: NumericKey;
  label: string;
  min?: number;
  max?: number;
  exclusiveMin?: boolean;
  exclusiveMax?: boolean;
}

const commonFields: NumericField[] = [
  { key: "latitude", label: "Latitude", min: -90, max: 90 },
  { key: "longitude", label: "Longitude", min: -180, max: 180 },
  { key: "baseHeightAglM", label: "Base height AGL (m)", min: 0 },
  { key: "groundElevationM", label: "Ground elevation, local reference (m)" },
];
const boxFields: NumericField[] = [
  { key: "widthM", label: "Width (m)", min: 0, exclusiveMin: true },
  { key: "lengthM", label: "Length (m)", min: 0, exclusiveMin: true },
  { key: "heightM", label: "Height (m)", min: 0, exclusiveMin: true },
];
const cylinderFields: NumericField[] = [
  { key: "diameterM", label: "Diameter (m)", min: 0, exclusiveMin: true },
  { key: "heightM", label: "Height (m)", min: 0, exclusiveMin: true },
];
const meshFields: NumericField[] = [
  { key: "scaleFactor", label: "Scale factor", min: 0, exclusiveMin: true },
];
const yawField: NumericField = {
  key: "yawDeg", label: "Yaw (°)", min: 0, max: 360, exclusiveMax: true,
};
const meshRotationFields: NumericField[] = [
  { key: "pitchDeg", label: "Pitch (°)", min: -180, max: 180 },
  { key: "rollDeg", label: "Roll (°)", min: -180, max: 180 },
];

function numberText(value: number): string {
  return Number.isFinite(value) ? String(value) : "";
}

function initialValues(feature: MapFeature, placement: ObstaclePlacement): Values {
  return {
    name: feature.name,
    latitude: numberText(feature.point[0]),
    longitude: numberText(feature.point[1]),
    baseHeightAglM: numberText(placement.baseHeightAglM),
    groundElevationM: numberText(placement.groundElevationM),
    yawDeg: placement.shape !== "cylinder" ? numberText(placement.yawDeg) : "",
    widthM: placement.shape === "box" ? numberText(placement.widthM) : "",
    lengthM: placement.shape === "box" ? numberText(placement.lengthM) : "",
    diameterM: placement.shape === "cylinder" ? numberText(placement.diameterM) : "",
    heightM: placement.shape !== undefined ? numberText(placement.heightM) : "",
    scaleFactor: placement.shape === undefined ? numberText(placement.scaleFactor) : "",
    pitchDeg: placement.shape === undefined ? numberText(placement.pitchDeg) : "",
    rollDeg: placement.shape === undefined ? numberText(placement.rollDeg) : "",
  };
}

function numericError(value: string, field: NumericField): string | undefined {
  const parsed = Number(value);
  if (
    !value.trim() || !Number.isFinite(parsed) ||
    (field.min !== undefined && (field.exclusiveMin ? parsed <= field.min : parsed < field.min)) ||
    (field.max !== undefined && (field.exclusiveMax ? parsed >= field.max : parsed > field.max))
  ) {
    const min = field.min === undefined ? "" : `${field.exclusiveMin ? " > " : " ≥ "}${field.min}`;
    const max = field.max === undefined ? "" : `${field.exclusiveMax ? " < " : " ≤ "}${field.max}`;
    return `Enter a finite number${min}${max}.`;
  }
  return undefined;
}

export default function ObstacleEditor({
  feature,
  placement,
  onNameChange,
  onCoordinateChange,
  onPlacementChange,
  onClose,
}: {
  feature: MapFeature;
  placement: ObstaclePlacement;
  onNameChange: (value: string) => void;
  onCoordinateChange: (axis: 0 | 1, value: number) => void;
  onPlacementChange: (key: PlacementKey, value: string) => void;
  onClose: () => void;
}) {
  const [values, setValues] = useState(() => initialValues(feature, placement));
  const numericFields = [
    ...commonFields,
    ...(placement.shape === "box" ? boxFields : placement.shape === "cylinder" ? cylinderFields : meshFields),
    ...(placement.shape === "cylinder" ? [] : [yawField]),
    ...(placement.shape === undefined ? meshRotationFields : []),
  ];
  const nameError = !values.name.trim() || values.name.length > 200
    ? "Enter a name of 1–200 characters."
    : undefined;
  const errors = numericFields.map((field) => numericError(values[field.key], field));
  const valid = !nameError && errors.every((error) => !error);

  function changeNumeric(field: NumericField, value: string) {
    setValues((current) => ({ ...current, [field.key]: value }));
    if (numericError(value, field)) return;
    if (field.key === "latitude" || field.key === "longitude") {
      onCoordinateChange(field.key === "latitude" ? 0 : 1, Number(value));
    } else {
      onPlacementChange(field.key, value);
    }
  }

  function close() {
    if (valid) onClose();
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) close();
    }}>
      <section className="receptor-editor" role="dialog" aria-modal="true" aria-labelledby="obstacle-editor-title">
        <div className="receptor-editor-header">
          <div>
            <p className="section-label">OBSTACLE PARAMETERS</p>
            <h2 id="obstacle-editor-title">{feature.name}</h2>
          </div>
          <button className="modal-close" onClick={close} disabled={!valid} aria-label="Close obstacle editor">×</button>
        </div>
        <label className="receptor-id-field">
          Internal ID
          <input value={feature.id} readOnly />
        </label>
        <div className="receptor-editor-grid">
          <label>Name
            <input
              value={values.name}
              aria-invalid={Boolean(nameError)}
              aria-describedby={nameError ? "obstacle-name-error" : undefined}
              onChange={(event) => {
                const name = event.target.value;
                setValues((current) => ({ ...current, name }));
                if (name.trim() && name.length <= 200) onNameChange(name);
              }}
            />
            {nameError && <span className="error-message" id="obstacle-name-error">{nameError}</span>}
          </label>
          {numericFields.map((field, index) => (
            <label key={field.key}>{field.label}
              <input
                type="number"
                min={field.min}
                max={field.max}
                step="any"
                value={values[field.key]}
                aria-invalid={Boolean(errors[index])}
                aria-describedby={errors[index] ? `obstacle-${field.key}-error` : undefined}
                onChange={(event) => changeNumeric(field, event.target.value)}
              />
              {errors[index] && <span className="error-message" id={`obstacle-${field.key}-error`}>{errors[index]}</span>}
            </label>
          ))}
        </div>
        <p className="receptor-editor-note">
          {placement.shape === "box"
            ? "The map point is the center of the box base; yaw 0° points its length north."
            : placement.shape === "cylinder"
              ? "The map point is the center of the vertical cylinder base."
              : "Mesh obstacles share the file uploaded in the sidebar."}{" "}
          Changes apply to the draft and the next analysis, not completed results.
        </p>
        <div className="modal-actions">
          <button className="primary" onClick={close} disabled={!valid}>Done</button>
        </div>
      </section>
    </div>
  );
}
