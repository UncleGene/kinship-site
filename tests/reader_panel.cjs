// Load a built reader page in jsdom: note what the panel opens on (the page's own person,
// else the legend), then open a marked person's panel with the info link on
// their card, and close it back to the legend (ADR-024, ADR-026, ADR-035).
"use strict";
const fs = require("node:fs");
const { JSDOM } = require("jsdom");
const dom = new JSDOM(fs.readFileSync(process.argv[2], "utf8"), { runScripts: "dangerously" });
const { document, MouseEvent } = dom.window;
const panel = document.getElementById("panel");
const click = (el) => el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
const legend = () => panel.querySelector(".legend") !== null;
const result = {
  legendAtStart: legend(),
  openAtStart: Array.from(panel.querySelectorAll(".detail h3 a"), (a) => a.getAttribute("href")),
  focusAtStart: document.activeElement === document.body,
};
if (!result.legendAtStart) click(panel.querySelector("button.close"));
const id = process.argv[3];
const node = document.querySelector(`a.node[data-id="${id}"]`);
const cardClick = new MouseEvent("click", { bubbles: true, cancelable: true });
node.dispatchEvent(cardClick);
result.cardFollowsLink = !cardClick.defaultPrevented;
click(document.querySelector(`a.peek[data-for="${id}"]`));
result.legendWhileOpen = legend();
result.current = node.getAttribute("aria-current");
result.panelHasDetail = document.querySelector("#panel .detail") !== null;
result.panelText = panel.textContent;
click(panel.querySelector("button.close"));
result.legendAfterClose = legend();
result.currentAfterClose = node.getAttribute("aria-current");
const peek = document.querySelector(`a.peek[data-for="${id}"]`);
click(peek);
panel.dispatchEvent(new dom.window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
result.escapeCloses = legend();
result.focusBack = document.activeElement === peek;
process.stdout.write(JSON.stringify(result));
