import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/receptorGroupColors.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: {
    module: ts.ModuleKind.CommonJS,
    target: ts.ScriptTarget.ES2020,
  },
}).outputText;
const module = { exports: {} };
new Function("module", "exports", javascript)(module, module.exports);
const {
  createReceptorGroupColors,
  receptorGroupColor,
  receptorGroupName,
} = module.exports;

test("receptor groups use the prefix before the first underscore", () => {
  assert.equal(receptorGroupName("east1_route_3"), "east1");
  assert.equal(receptorGroupName("terminal_1_west"), "terminal");
  assert.equal(receptorGroupName("standalone"), "standalone");
  assert.equal(receptorGroupName("_leading"), "_leading");
});

test("members of a receptor group share one distinct stroke color", () => {
  const colors = createReceptorGroupColors([
    "east1_route_1",
    "west1_route_1",
    "east1_route_2",
    "terminal_1",
    "west2_route_1",
    "west3_route_1",
    "west4_route_1",
  ]);

  assert.equal(
    receptorGroupColor("east1_route_1", colors),
    receptorGroupColor("east1_route_99", colors),
  );
  assert.equal(new Set(colors.values()).size, 6);
  assert.equal(
    receptorGroupColor("west1_route_1", colors) === receptorGroupColor("east1_route_1", colors),
    false,
  );
  assert.equal(receptorGroupColor("unknown_route_1", colors), "#1d4ed8");
});

test("group colors are stable when receptor names are reordered", () => {
  const first = createReceptorGroupColors(["west1_b", "east1_a", "terminal_1"]);
  const second = createReceptorGroupColors(["terminal_2", "east1_b", "west1_a"]);

  assert.deepEqual([...first.entries()], [...second.entries()]);
});
