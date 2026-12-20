import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import test from "node:test";
import ts from "typescript";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const source = await readFile(
  new URL("../src/ReflectivityView.tsx", import.meta.url),
  "utf8",
);
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    jsx: ts.JsxEmit.ReactJSX,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("require", "module", "exports", javascript)(
  createRequire(import.meta.url),
  module,
  module.exports,
);
const ReflectivityView = module.exports.default;

test("reflectivity view renders the curve, indices, axes, and explanatory diagram", () => {
  const html = renderToStaticMarkup(React.createElement(ReflectivityView, {
    curves: [{
      array_id: "pv-1",
      glass_type: "smooth_arc",
      glass_index: 1.3,
      substrate_refractive_index: 1.526,
      design_wavelength_nm: 600,
      angles_deg: [0, 45, 89],
      reflectivity: [0.05, 0.15, 0.95],
      glare_incidence: {
        minimum_deg: 42.25,
        maximum_deg: 67.8,
        event_count: 4,
        risk_counts: { Exempt: 1, RG1: 1, RG2: 1, RG3: 1 },
        bins: Array.from({ length: 90 }, (_, angle_start_deg) => ({
          angle_start_deg,
          count: angle_start_deg === 42 ? 4 : 0,
          risk_counts: angle_start_deg === 42
            ? { Exempt: 1, RG1: 1, RG2: 1, RG3: 1 }
            : { Exempt: 0, RG1: 0, RG2: 0, RG3: 0 },
        })),
      },
    }],
  }));

  assert.match(html, /Reflectivity versus angle of incidence/);
  assert.match(html, /Solar-weighted reflectivity/);
  assert.match(html, /pv-1/);
  assert.match(html, /n=1.3000/);
  assert.match(html, /surface normal/);
  assert.match(html, /θi = θr/);
  assert.match(html, /incident ray/);
  assert.match(html, /4 glare events at 42.25°–67.80°/);
  assert.match(html, /Glare events per 1° bin/);
  assert.match(html, /reflectivity-glare-band/);
  assert.match(html, /42°–43°: 4 events/);
});

test("reflectivity view handles jobs created before curve data existed", () => {
  const html = renderToStaticMarkup(React.createElement(
    ReflectivityView,
    { curves: undefined },
  ));
  assert.match(html, /Run a new analysis/);
});
