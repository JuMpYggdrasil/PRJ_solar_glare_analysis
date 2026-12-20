import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(
  new URL("../src/contourVisualization.ts", import.meta.url),
  "utf8",
);
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("module", "exports", javascript)(module, module.exports);
const { buildContourLayers } = module.exports;

function receptor(row, column, latitude, longitude) {
  return {
    kind: "receptor",
    id: `contour-receptor-${row}-${column}`,
    name: `contour_r${row}_c${column}`,
    point: [latitude, longitude],
    heightAglM: 1.7,
    groundElevationM: 0,
  };
}

test("contour layers aggregate the worst risk and build RG boundaries", () => {
  const receptors = [
    receptor(1, 1, 13.0, 100.0),
    receptor(1, 2, 13.0, 100.001),
    receptor(2, 1, 13.001, 100.0),
    receptor(2, 2, 13.001, 100.001),
  ];
  const pairs = [
    { case: "case-a", receptor_id: "contour-receptor-1-1", iec_worst_risk: "Exempt" },
    { case: "case-a", receptor_id: "contour-receptor-1-2", iec_worst_risk: "RG1" },
    { case: "case-b", receptor_id: "contour-receptor-1-2", iec_worst_risk: "RG2" },
    { case: "case-a", receptor_id: "contour-receptor-2-1", iec_worst_risk: "Exempt" },
    { case: "case-a", receptor_id: "contour-receptor-2-2", iec_worst_risk: "RG1" },
  ];

  const allCases = buildContourLayers(
    receptors,
    pairs,
    "all",
    25,
    13,
  );
  const caseA = buildContourLayers(
    receptors,
    pairs,
    "case-a",
    25,
    13,
  );

  assert.equal(allCases.cells.length, 4);
  assert.equal(allCases.riskByReceptor.get("contour-receptor-1-2"), "RG2");
  assert.deepEqual(
    new Set(allCases.lines.map((line) => line.level)),
    new Set([1, 2]),
  );
  assert.equal(
    caseA.riskByReceptor.get("contour-receptor-1-2"),
    "RG1",
  );
  assert.deepEqual(
    new Set(caseA.lines.map((line) => line.level)),
    new Set([1]),
  );
});

test("contour layers ignore unavailable grid neighbours", () => {
  const layers = buildContourLayers(
    [
      receptor(1, 1, 13.0, 100.0),
      receptor(1, 2, 13.0, 100.001),
    ],
    [
      { case: "case-a", receptor_id: "contour-receptor-1-2", iec_worst_risk: "RG3" },
    ],
    "all",
    25,
    13,
  );

  assert.equal(layers.cells.length, 2);
  assert.equal(layers.lines.length, 0);
});
