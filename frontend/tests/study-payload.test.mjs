import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/studyPayload.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("module", "exports", javascript)(module, module.exports);
const { buildReceptorPayload } = module.exports;

test("contour receptors use their own height and do not mutate manual receptors", () => {
  const manual = {
    kind: "receptor",
    id: "manual-1",
    name: "Manual",
    point: [13, 100],
    heightAglM: 40,
    groundElevationM: 3,
  };
  const contour = {
    kind: "receptor",
    id: "contour-receptor-1-1",
    name: "contour_r1_c1",
    point: [13.01, 100.01],
    heightAglM: 1.7,
    groundElevationM: 0,
    apertureWidthM: 0.01,
    apertureHeightM: 0.01,
  };
  const snapshot = JSON.stringify([manual, contour]);

  const payload = buildReceptorPayload([contour], "40");

  assert.deepEqual(payload.map((item) => item.id), ["contour-receptor-1-1"]);
  assert.equal(payload[0].height_agl_m, 1.7);
  assert.equal(payload[0].ground_elevation_m, 0);
  assert.equal(JSON.stringify([manual, contour]), snapshot);
});

test("receptor payload validation rejects invalid default height", () => {
  assert.throws(
    () => buildReceptorPayload(
      [{ kind: "receptor", id: "r-1", name: "R", point: [0, 0] }],
      "",
    ),
    /valid height/,
  );
});

test("contour run button follows run analysis and submits generated receptors", async () => {
  const appSource = await readFile(
    new URL("../src/App.tsx", import.meta.url),
    "utf8",
  );
  const standardButton = appSource.indexOf(': "Run analysis"');
  const contourButton = appSource.indexOf(': "Run contour"');
  assert.ok(standardButton >= 0);
  assert.ok(contourButton > standardButton);
  assert.match(
    appSource,
    /submitAnalysis\(contourPreview\.result\.receptors,\s*"contour"\)/,
  );
  assert.match(appSource, /Manual receptors are ignored for this run\./);
  assert.match(appSource, /id: "contour-map" as const, label: "Contour map"/);
  assert.match(appSource, /buildContourLayers\(/);
  assert.match(appSource, /id: "reflectivity", label: "Reflectivity"/);
  assert.match(appSource, /<ReflectivityView curves=\{job\.summary\.reflectivity_curves\}/);
  assert.match(appSource, /id: "figure-gallery", label: "Figures 01–04"/);
  assert.match(appSource, /results-panel-figure-gallery/);
});
