import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/geojson.ts", import.meta.url), "utf8");
const javascript = ts.transpile(source, {
  module: ts.ModuleKind.ES2022,
  target: ts.ScriptTarget.ES2020,
});
const { parseGeoJsonFeatures, toGeoJson } = await import(
  `data:text/javascript;base64,${Buffer.from(javascript).toString("base64")}`
);

test("PV settings round-trip independently through GeoJSON", () => {
  const input = {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: {
          kind: "panel",
          id: "pv-1",
          name: "PV-A",
          heightAglM: 12.5,
          panel: {
            lengthM: 250,
            widthM: 3,
            groundElevationM: 5,
            azimuthDeg: 90,
            tiltDeg: 20,
            glassType: "smooth_arc",
            glassIndex: 1.3,
            substrateIndex: 1.526,
            designWavelengthNm: 600,
            subPanelGroups: 5,
            slopeErrorRad: 0.01,
          },
        },
        geometry: { type: "Point", coordinates: [101.1, 12.6] },
      },
    ],
  };

  const [panel] = parseGeoJsonFeatures(input);
  assert.equal(panel.panel.lengthM, 250);
  assert.equal(panel.panel.azimuthDeg, 90);

  const encoded = JSON.parse(toGeoJson([{ ...panel, id: "pv-1" }]));
  assert.equal(encoded.features[0].properties.panel.lengthM, 250);
  assert.equal(encoded.features[0].properties.panel.groundElevationM, 5);
});

test("GeoJSON without complete per-PV settings is rejected", () => {
  assert.throws(() => parseGeoJsonFeatures({
    type: "FeatureCollection",
    features: [{
      type: "Feature",
      properties: { kind: "panel", name: "legacy-panel" },
      geometry: { type: "Point", coordinates: [101, 12] },
    }],
  }), /missing PV settings/);
});
