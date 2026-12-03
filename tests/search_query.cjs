// Load a built search page in jsdom with ?q= in its URL and print the result links
// (ADR-021: the home page's search box opens the search page with the query).
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");
const [site, url, query] = process.argv.slice(2);
const html = fs.readFileSync(path.join(site, url, "index.html"), "utf8");
const dom = new JSDOM(html, { url: `http://127.0.0.1${url}?q=${encodeURIComponent(query)}`, runScripts: "outside-only" });
const { window } = dom;
window.fetch = async (u) => ({ ok: true, json: async () => JSON.parse(fs.readFileSync(path.join(site, u), "utf8")) });
const script = window.document.querySelector("script[src]").getAttribute("src");
window.eval(fs.readFileSync(path.join(site, script), "utf8"));
window.document.dispatchEvent(new window.Event("DOMContentLoaded"));
setTimeout(() => {
  const links = [...window.document.querySelectorAll("#results a")].map((a) => a.getAttribute("href"));
  const injected = window.document.querySelectorAll("main img, #results *:not(li):not(a):not(span.years):not(span.small), main [onerror]").length;
  const langs = [...window.document.querySelectorAll("a[hreflang]")].map((a) => a.getAttribute("href"));
  process.stdout.write(JSON.stringify({ value: window.document.querySelector("#search input").value, links, injected, langs }));
}, 100);
