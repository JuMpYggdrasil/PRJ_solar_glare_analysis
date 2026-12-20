import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/geojson.ts", import.meta.url), "utf8");
const javascript = ts.transpile(source, {
  module: ts.ModuleKind.ES2022,
  target: ts.ScriptTarget.ES2020,
});
const { parseGeoJsonFeatures, toGeoJson, boxFootprint, cylinderFootprint, validateObstacleFeature } = await import(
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

test("box GeoJSON round-trips dimensions and rotated footprint", () => {
  const feature = {
    kind: "obstacle", id: "box-1", name: "Box", point: [0, 0],
    obstacle: {
      shape: "box", baseHeightAglM: 0, groundElevationM: 0,
      widthM: 4, lengthM: 10, heightM: 6, yawDeg: 90,
    },
  };
  const [parsed] = parseGeoJsonFeatures(JSON.parse(toGeoJson([feature])));
  assert.deepEqual(parsed.obstacle, feature.obstacle);
  const footprint = boxFootprint(parsed.point, parsed.obstacle, 0);
  const toMetres = Math.PI * 6371000 / 180;
  const latitudes = footprint.map((point) => point[0] * toMetres);
  const longitudes = footprint.map((point) => point[1] * toMetres);
  assert.ok(Math.abs(Math.max(...latitudes) - Math.min(...latitudes) - 4) < 1e-8);
  assert.ok(Math.abs(Math.max(...longitudes) - Math.min(...longitudes) - 10) < 1e-8);
  const rotated = boxFootprint([0, 0], { ...parsed.obstacle, yawDeg: 30 }, 0);
  const expectedEast = 2 * Math.cos(Math.PI / 6) + 5 * Math.sin(Math.PI / 6);
  const expectedNorth = -2 * Math.sin(Math.PI / 6) + 5 * Math.cos(Math.PI / 6);
  assert.ok(rotated.some(([lat, lon]) =>
    Math.abs(lat * toMetres - expectedNorth) < 1e-8 &&
    Math.abs(lon * toMetres - expectedEast) < 1e-8
  ));
  feature.obstacle.heightM = 0;
  assert.throws(() => parseGeoJsonFeatures(JSON.parse(toGeoJson([feature]))), /outside supported ranges/);
});

test("GeoJSON without complete per-PV settings is rejected", () => {
  assert.throws(() => parseGeoJsonFeatures({
    type: "FeatureCollection",
    features: [{
      type: "Feature",
      properties: { kind: "panel", name: "incomplete-panel" },
      geometry: { type: "Point", coordinates: [101, 12] },
    }],
  }), /missing PV settings/);
});

test("cylinder GeoJSON and footprint preserve diameter and location", () => {
  const feature = {
    kind: "obstacle", id: "cylinder-1", name: "Cylinder", point: [0, 0],
    obstacle: {
      shape: "cylinder", baseHeightAglM: 2, groundElevationM: 3,
      diameterM: 4, heightM: 6,
    },
  };
  const [parsed] = parseGeoJsonFeatures(JSON.parse(toGeoJson([feature])));
  assert.deepEqual(parsed.obstacle, feature.obstacle);
  const footprint = cylinderFootprint(parsed.point, parsed.obstacle, 0);
  assert.equal(footprint.length, 64);
  const toMetres = Math.PI * 6371000 / 180;
  assert.ok(Math.abs(footprint[0][1] * toMetres - 2) < 1e-8);
  assert.ok(Math.abs(footprint[16][0] * toMetres - 2) < 1e-8);
  validateObstacleFeature({ ...parsed, id: "cylinder-1" }, 0);
  feature.obstacle.diameterM = 0;
  assert.throws(() => parseGeoJsonFeatures(JSON.parse(toGeoJson([feature]))), /outside supported ranges/);
});

test("obstacle validation rejects invalid editor coordinates and names", () => {
  const box = {
    kind: "obstacle", id: "box-1", name: "Box", point: [13, 100],
    obstacle: {
      shape: "box", baseHeightAglM: 0, groundElevationM: 0,
      widthM: 4, lengthM: 10, heightM: 6, yawDeg: 90,
    },
  };
  assert.doesNotThrow(() => validateObstacleFeature(box, 0));
  assert.throws(() => validateObstacleFeature({ ...box, name: " " }, 0), /name/);
  assert.throws(() => validateObstacleFeature({ ...box, name: "x".repeat(201) }, 0), /name/);
  assert.throws(() => validateObstacleFeature({ ...box, point: [91, 100] }, 0), /coordinates/);
  assert.throws(() => validateObstacleFeature({ ...box, point: [13, Number.NaN] }, 0), /coordinates/);
  assert.throws(() => validateObstacleFeature({
    ...box, obstacle: { ...box.obstacle, widthM: 0 },
  }, 0), /outside supported ranges/);
});
