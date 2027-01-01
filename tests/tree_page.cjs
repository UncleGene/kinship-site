// Load a built tree page in jsdom, run steps on it, and print what it shows after each:
// "open" (nothing), "view:<name>", "handle:<key>", "card:<person>", "root", "find:<text>",
// "key:<name>", "back", "drag", "focus" and "enter" (on the chosen card), "skip" (to the
// content), "type:<text>" (without choosing). Last, axe's violations on the drawn page.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");
const axe = require("axe-core");
const [site, url, stepsJson] = process.argv.slice(2);
const html = fs.readFileSync(path.join(site, url.split("#")[0], "index.html"), "utf8");
const { window } = new JSDOM(html, { url: `http://127.0.0.1${url}`, runScripts: "outside-only" });
const { document } = window;
const read = (u) => fs.readFileSync(path.join(site, u), "utf8");
window.fetch = async (u) => ({ ok: true, json: async () => JSON.parse(read(u)) });
window.eval(read(document.querySelector("script[src$='tree.js']").getAttribute("src")));

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const click = (node) => node.dispatchEvent(new window.MouseEvent("click", { bubbles: true, cancelable: true }));
const text = (selector) => [...document.querySelectorAll(selector)].map((n) => n.textContent.trim());
function state() {
  return {
    hash: window.location.hash,
    cards: text("#tree-world [data-person] .who"),
    links: [...document.querySelectorAll("#tree-world a")].map((a) => a.getAttribute("href")),
    hidden: text("#tree-world .is-private .who"),
    handles: [...document.querySelectorAll(".tree-handle")].map((h) => [h.dataset.key, h.getAttribute("aria-expanded")]),
    places: document.querySelectorAll(".fan [data-person]").length,
    pressed: text("[data-view][aria-pressed=true]"),
    chosen: text("#tree-panel h2"),
    panel: text("#tree-panel li"),
    tabstops: document.querySelectorAll("#tree-world a[tabindex='0']").length,
    tags: text("#tree-world .tag"),
    fan: [...document.querySelectorAll(".fan [data-person]")].map((g) => [...g.querySelectorAll("text")].map((t) => t.textContent)),
    way: (({ hidden, href, textContent }) => [hidden, new window.URL(href || "/", window.location).pathname, textContent])(document.getElementById("tree-back")),
    focus: document.activeElement.id || document.activeElement.className,
    found: document.getElementById("tree-found").textContent,
    shown: !document.getElementById("tree-app").hidden,
    failed: !document.getElementById("tree-failed").hidden,
  };
}
const steps = {
  open() {},
  view: (name) => click(document.querySelector(`[data-view=${name}]`)),
  handle: (key) => click(document.querySelector(`[data-key="${key}"]`)),
  card: (name) => click([...document.querySelectorAll("#tree-world [data-person]")].find((n) => n.textContent.includes(name))),
  root: () => click(document.querySelector("#tree-panel [data-root]")),
  drag() {
    const stage = document.getElementById("tree-stage");
    const at = (target, type, x) => target.dispatchEvent(Object.assign(new window.MouseEvent(type, { bubbles: true, clientX: x, clientY: 5 }), { pointerId: 1 }));
    at(stage, "pointerdown", 5);
    at(window, "pointermove", 90);
    at(window, "pointerup", 90);
  },
  focus: () => document.querySelector("#tree-world a[tabindex='0']").focus(),
  enter: () => document.activeElement.dispatchEvent(new window.KeyboardEvent("keydown", { key: "Enter", bubbles: true })),
  skip: () => { window.location.hash = "#main"; },
  type(words) {
    const input = document.getElementById("tree-query");
    input.value = words;
    input.dispatchEvent(new window.Event("input"));
  },
  key: (key) => document.getElementById("tree-stage").dispatchEvent(new window.KeyboardEvent("keydown", { key, bubbles: true })),
  find(words) {
    const input = document.getElementById("tree-query");
    input.value = words;
    input.dispatchEvent(new window.Event("input"));
    click(document.querySelector("#tree-hits button"));
  },
  back: () => window.history.back(),
};
(async () => {
  await wait(20);
  const states = [];
  for (const step of JSON.parse(stepsJson)) {
    const at = step.indexOf(":");
    const [name, argument] = at < 0 ? [step] : [step.slice(0, at), step.slice(at + 1)];
    steps[name](argument);
    await wait(["back", "skip"].includes(name) ? 50 : 0);
    states.push(state());
  }
  window.eval(axe.source);
  const { violations } = await window.axe.run(document, { rules: { "color-contrast": { enabled: false } } });
  console.log(JSON.stringify({ states, violations: violations.map((v) => [v.id, v.nodes.map((n) => n.html)]) }));
  process.exit(0);
})();
