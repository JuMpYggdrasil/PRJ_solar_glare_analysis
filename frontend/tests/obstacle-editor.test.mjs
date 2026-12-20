import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import test from "node:test";
import ts from "typescript";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const source = await readFile(new URL("../src/ObstacleEditor.tsx", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    jsx: ts.JsxEmit.ReactJSX,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("require", "module", "exports", javascript)(
  createRequire(import.meta.url), module, module.exports,
);
const ObstacleEditor = module.exports.default;

function renderEditor(obstacle, point = [13, 100]) {
  return renderToStaticMarkup(React.createElement(ObstacleEditor, {
    feature: { id: "obstacle-1", kind: "obstacle", name: "Test", point, obstacle },
    placement: obstacle,
    onNameChange() {},
    onCoordinateChange() {},
    onPlacementChange() {},
    onClose() {},
  }));
}

test("box and mesh editors expose their own settings", () => {
  const box = renderEditor({
    shape: "box", baseHeightAglM: 0, groundElevationM: 0,
    widthM: 4, lengthM: 10, heightM: 6, yawDeg: 90,
  });
  assert.match(box, /Width \(m\)/);
  assert.match(box, /Length \(m\)/);
  assert.doesNotMatch(box, /Scale factor/);

  const mesh = renderEditor({
    baseHeightAglM: 0, groundElevationM: 0,
    scaleFactor: 1.5, yawDeg: 90, pitchDeg: 5, rollDeg: -2,
  });
  assert.match(mesh, /Scale factor/);
  assert.match(mesh, /Pitch/);
  assert.doesNotMatch(mesh, /Width \(m\)/);
});

test("cylinder editor exposes diameter and height without mesh or rotation settings", () => {
  const html = renderEditor({
    shape: "cylinder", baseHeightAglM: 0, groundElevationM: 0,
    diameterM: 4, heightM: 6,
  });
  assert.match(html, /Diameter \(m\)/);
  assert.match(html, /Height \(m\)/);
  assert.doesNotMatch(html, /Scale factor|Yaw|Pitch|Roll/);
});

test("editor reports invalid inputs and prevents closing", () => {
  const html = renderEditor({
    shape: "box", baseHeightAglM: 0, groundElevationM: 0,
    widthM: 0, lengthM: 10, heightM: 6, yawDeg: 90,
  }, [91, 100]);
  assert.match(html, /aria-invalid="true"/);
  assert.match(html, /obstacle-widthM-error/);
  assert.match(html, /obstacle-latitude-error/);
  assert.match(html, /class="modal-close" disabled="" aria-label="Close obstacle editor"/);
  assert.match(html, /<button class="primary" disabled="">Done<\/button>/);
});
