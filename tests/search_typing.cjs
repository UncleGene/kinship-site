// Load a built page in jsdom, run steps in its search box and print what the result list
// shows: links, group headings, items, the link to all results, the spoken count, whether
// the list is a drop-down and open, and where the focus is.
// Steps: "type:<text>", "escape", "down", "up", "blur" (focus lost to nothing, as a
// click in Safari), "click-outside".
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");
const [site, url, stepsJson] = process.argv.slice(2);
const html = fs.readFileSync(path.join(site, url, "index.html"), "utf8");
const dom = new JSDOM(html, { url: `http://127.0.0.1${url}`, runScripts: "outside-only" });
const { window } = dom;
window.fetch = async (u) => ({ ok: true, json: async () => JSON.parse(fs.readFileSync(path.join(site, u), "utf8")) });
const script = window.document.querySelector("script[src]").getAttribute("src");
window.eval(fs.readFileSync(path.join(site, script), "utf8"));
// jsdom fires DOMContentLoaded itself after this synchronous setup, once, as a browser does
const input = window.document.querySelector("form[data-index] input");
const list = window.document.querySelector("ul.results");
const status = window.document.getElementById(`${list.id}-status`);
const wrap = list.parentNode;

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function settle() {
  // the search runs after a pause; wait until it has spoken anew, or give up after 3 s
  for (let i = 0; i < 300 && !status.textContent; i++) await wait(10);
}
function key(name) {
  (window.document.activeElement || input).dispatchEvent(new window.KeyboardEvent("keydown", { key: name, bubbles: true }));
}
(async () => {
  if (window.document.readyState !== "complete") {
    await new Promise((resolve) => window.addEventListener("load", resolve)); // after DOMContentLoaded
  }
  for (const step of JSON.parse(stepsJson)) {
    if (step.startsWith("type:")) {
      input.focus();
      status.textContent = ""; // so settle() waits for this query's count, not the last one
      input.value = step.slice(5);
      input.dispatchEvent(new window.Event("input"));
      if (input.value.trim().length > 1) await settle();
      else await wait(250);
    } else if (step === "escape") key("Escape");
    else if (step === "down") key("ArrowDown");
    else if (step === "up") key("ArrowUp");
    else if (step === "blur") wrap.dispatchEvent(new window.FocusEvent("focusout", { relatedTarget: null, bubbles: true }));
    else if (step === "click-outside") window.document.querySelector("h1").dispatchEvent(new window.MouseEvent("click", { bubbles: true }));
  }
  const text = (selector) => [...list.querySelectorAll(selector)].map((n) => n.textContent);
  const active = window.document.activeElement;
  process.stdout.write(JSON.stringify({
    links: [...list.querySelectorAll("li:not(.result-all) > a")].map((a) => a.getAttribute("href")),
    headings: text(".result-kind"),
    items: text("li:not(.result-kind):not(.result-all)"),
    all: [...list.querySelectorAll(".result-all a")].map((a) => [a.getAttribute("href"), a.textContent]),
    status: status.textContent,
    dropdown: list.classList.contains("dropdown"),
    open: !list.hidden,
    focus: active === input ? "input" : active && active.getAttribute("href"),
  }));
})();
