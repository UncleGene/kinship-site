// Run axe-core over built pages in jsdom (R-19, ADR-016).
// Usage: node a11y.cjs FILE...  Prints {file: [{id, impact, nodes}]} as JSON.
// Shipped in the package; jsdom and axe-core resolve from the working directory
// (its node_modules), so an installed kinship needs no source checkout.
// jsdom has no layout, so color-contrast is left to the Python token test.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const local = require("node:module").createRequire(path.join(process.cwd(), "noop.js"));
const { JSDOM, VirtualConsole } = local("jsdom");
const axeSource = fs.readFileSync(local.resolve("axe-core"), "utf8");

async function check(file) {
  const dom = new JSDOM(fs.readFileSync(file, "utf8"), {
    runScripts: "outside-only",
    virtualConsole: new VirtualConsole(),
  });
  dom.window.eval(axeSource);
  const results = await dom.window.axe.run(dom.window.document, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] },
    rules: { "color-contrast": { enabled: false } },
    resultTypes: ["violations"],
  });
  dom.window.close();
  return results.violations.map((v) => ({
    id: v.id,
    impact: v.impact,
    nodes: v.nodes.map((n) => n.target.join(" ")),
  }));
}

(async () => {
  const report = {};
  for (const file of process.argv.slice(2)) report[file] = await check(file);
  process.stdout.write(JSON.stringify(report));
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
