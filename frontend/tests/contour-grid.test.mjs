import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/contourGrid.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("module", "exports", javascript)(module, module.exports);
const {
  generateContourReceptors,
  panelFootprintLocal,
  panelSubPanelFootprintsLocal,
  pointInPolygon,
  pointFromLocal,
  pointToLocal,
} = module.exports;

function panel(overrides = {}) {
  return {
    kind: "panel",
    id: "pv-1",
    name: "PV 1",
    point: [13, 100],
    heightAglM: 12.5,
    panel: {
      lengthM: 100,
      widthM: 20,
      groundElevationM: 0,
      azimuthDeg: 90,
      tiltDeg: 0,
      glassType: "smooth_arc",
      glassIndex: 1.3,
      substrateIndex: 1.526,
      designWavelengthNm: 600,
      subPanelGroups: 5,
      slopeErrorRad: 0,
      ...overrides,
    },
  };
}

const options = {
  spacingM: 25,
  marginM: 10,
  receiverHeightM: 1.7,
  maxReceptors: 2500,
  excludeInsidePanels: false,
};

test("local coordinate conversion round-trips WGS84 points", () => {
  const original = [13.123, 100.456];
  const local = pointToLocal(original, 13, 100);
  const restored = pointFromLocal(local, 13, 100);
  assert.ok(Math.abs(restored[0] - original[0]) < 1e-10);
  assert.ok(Math.abs(restored[1] - original[1]) < 1e-10);
});

test("zero-tilt panel footprint keeps full dimensions with north-south length", () => {
  const footprint = panelFootprintLocal(panel(), 13, 100);
  const east = footprint.map(([x]) => x);
  const north = footprint.map(([, y]) => y);
  assert.ok(Math.abs(Math.max(...east) - Math.min(...east) - 20) < 1e-8);
  assert.ok(Math.abs(Math.max(...north) - Math.min(...north) - 100) < 1e-8);
});

test("tilted panel footprint uses projected width and rotated axes", () => {
  const footprint = panelFootprintLocal(
    panel({ azimuthDeg: 90, tiltDeg: 60 }),
    13,
    100,
  );
  const east = footprint.map(([x]) => x);
  const north = footprint.map(([, y]) => y);
  assert.ok(Math.abs(Math.max(...east) - Math.min(...east) - 10) < 1e-8);
  assert.ok(Math.abs(Math.max(...north) - Math.min(...north) - 100) < 1e-8);
});

test("sub-panel footprints split the PV length into contiguous ordered groups", () => {
  const groups = panelSubPanelFootprintsLocal(panel(), 13, 100);
  assert.equal(groups.length, 5);
  for (const group of groups) {
    const east = group.map(([x]) => x);
    const north = group.map(([, y]) => y);
    assert.ok(Math.abs(Math.max(...east) - Math.min(...east) - 20) < 1e-8);
    assert.ok(Math.abs(Math.max(...north) - Math.min(...north) - 20) < 1e-8);
  }
  assert.ok(Math.abs(groups[0][0][1] - (-50)) < 1e-8);
  assert.ok(Math.abs(groups[4][3][1] - 50) < 1e-8);
  assert.throws(
    () => panelSubPanelFootprintsLocal(panel({ subPanelGroups: 0 }), 13, 100),
    /invalid sub-panel groups/,
  );
});

test("orthogonal grid uses margin, deterministic IDs, and receptor parameters", () => {
  const result = generateContourReceptors([panel()], 13, 100, options);
  assert.equal(result.receptors.length, 10);
  assert.equal(result.candidateCount, 10);
  assert.equal(result.excludedCount, 0);
  assert.equal(result.receptors[0].id, "contour-receptor-1-1");
  assert.equal(result.receptors[0].name, "contour_r1_c1");
  assert.equal(result.receptors[0].heightAglM, 1.7);
  assert.equal(result.receptors[0].groundElevationM, 0);
});

test("inside/on-edge PV points are excluded independently for every footprint", () => {
  const result = generateContourReceptors(
    [panel(), panel({ lengthM: 20, widthM: 20, azimuthDeg: 0, tiltDeg: 0 })],
    13,
    100,
    { ...options, spacingM: 20, marginM: 20, excludeInsidePanels: true },
  );
  assert.ok(result.excludedCount > 0);
  for (const receptor of result.receptors) {
    const point = pointToLocal(receptor.point, 13, 100);
    for (const panelFeature of [
      panel(),
      panel({ lengthM: 20, widthM: 20, azimuthDeg: 0, tiltDeg: 0 }),
    ]) {
      assert.equal(
        pointInPolygon(
          point,
          panelFootprintLocal(panelFeature, 13, 100),
        ),
        false,
      );
    }
  }
});

test("grid rejects excessive point counts with actionable guidance", () => {
  assert.throws(
    () => generateContourReceptors(
      [panel({ lengthM: 1000, widthM: 1000 })],
      13,
      100,
      { ...options, spacingM: 10, marginM: 10, maxReceptors: 20 },
    ),
    /above the limit.*Increase spacing or reduce margin/,
  );
});
