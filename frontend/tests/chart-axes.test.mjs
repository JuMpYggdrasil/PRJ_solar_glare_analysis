import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/chartAxes.ts", import.meta.url), "utf8");
const javascript = ts.transpile(source, {
  module: ts.ModuleKind.ES2022,
  target: ts.ScriptTarget.ES2020,
});
const { countAxisScale } = await import(
  `data:text/javascript;base64,${Buffer.from(javascript).toString("base64")}`
);

test("daily count axis covers the maximum with evenly spaced integer ticks", () => {
  for (const maximum of [0, 1, 3, 9, 23, 101, 456, 1200]) {
    const scale = countAxisScale(maximum);
    assert.ok(scale.maximum >= maximum);
    assert.equal(scale.ticks.length, 5);
    assert.equal(scale.ticks[0], scale.maximum);
    assert.equal(scale.ticks[4], 0);
    assert.ok(scale.ticks.every(Number.isInteger));
    assert.equal(scale.ticks[0] - scale.ticks[1], scale.ticks[1] - scale.ticks[2]);
    assert.equal(scale.ticks[1] - scale.ticks[2], scale.ticks[2] - scale.ticks[3]);
  }
});
