// Client-side search over the JSON index written beside each search page (R-16, ADR-014).
// Entries are {t: title, u: url, k: folded keywords}; queries are folded exactly as
// kinship.views.search_fold folds the keywords: lower case, ё read as е, whitespace
// collapsed. (Not casefold: JavaScript has none, so both sides use plain lower case.)
"use strict";

function fold(text) {
  // \s plus what Python's str.split() also treats as whitespace
  return text.toLowerCase().replace(/ё/g, "е").split(/[\s\u001c-\u001f\u0085]+/).filter(Boolean).join(" ");
}

function search(entries, query) {
  const terms = fold(query).split(" ").filter(Boolean);
  if (!terms.length) return [];
  return entries.filter((e) => terms.every((term) => e.k.includes(term)));
}

function groups(hits, limit) {
  // hits by kind of page, people first, each group cut to `limit` and knowing its total
  return ["p", "d", "f"]
    .map((kind) => hits.filter((hit) => hit.c === kind))
    .map((all, i) => ({ index: i, total: all.length, shown: all.slice(0, limit) }))
    .filter((group) => group.total);
}

function matchedName(entry, query) {
  // the other name a person was found by, when the title alone does not hold every term
  const terms = fold(query).split(" ").filter(Boolean);
  const title = fold(entry.t);
  if (terms.every((term) => title.includes(term))) return null;
  return (entry.n || []).find((name) => terms.every((term) => fold(name).includes(term))) || null;
}

function span(className, text) {
  const node = document.createElement("span");
  node.className = className;
  node.textContent = text;
  return node;
}

function result(hit, query) {
  // a result line built from text nodes only: the link, the life years and the other name
  // the query matched, then the person's branches on a line of their own
  const item = document.createElement("li");
  const link = document.createElement("a");
  link.href = hit.u;
  link.textContent = hit.t;
  item.append(link);
  if (hit.y) item.append(" ", span("years", hit.y));
  if (hit.q) item.append(" ", span("tag tag-uncertain", hit.q));
  const matched = matchedName(hit, query);
  if (matched) item.append(" ", span("small", `(${matched})`));
  const branches = (hit.b || []).join(" · ");
  if (branches) item.append(" ", span("small result-line", branches));
  return item;
}

if (typeof module !== "undefined") {
  module.exports = { fold, search, groups, matchedName };
} else {
  // every search form with an index: the search page (searches in place) and the home
  // page's box (results while typing; Enter opens the search page with the query)
  function live(form) {
    const input = form.querySelector("input");
    const list = document.getElementById(form.dataset.results);
    const inplace = form.hasAttribute("data-inplace");
    const status = document.getElementById(`${list.id}-status`); // read out by screen readers
    const empty = list.dataset.empty;
    let entries = null;
    const initial = new URLSearchParams(window.location.search).get("q");
    // the other language's search page repeats the query (the links otherwise drop it)
    const languages = !inplace ? [] : [...document.querySelectorAll("a[hreflang]")].map((a) => [a, a.getAttribute("href").split("?")[0]]);
    let loading = null;
    let latest = 0;
    function load() {
      // the index is fetched once, on the first keystroke or search
      loading = loading || fetch(form.dataset.index).then((response) => {
        if (!response.ok) throw new Error(response.statusText);
        return response.json();
      });
      return loading;
    }
    async function run() {
      const ticket = ++latest;
      const query = input.value.trim() ? `?q=${encodeURIComponent(input.value)}` : "";
      for (const [link, href] of languages) link.setAttribute("href", href + query);
      if (entries === null) {
        try {
          entries = await load();
        } catch (error) {
          loading = null;
          if (ticket !== latest) return;
          const item = document.createElement("li");
          item.textContent = list.dataset.failed;
          list.replaceChildren(item);
          return;
        }
      }
      if (ticket !== latest) return; // a later keystroke has its own results
      list.replaceChildren();
      status.textContent = "";
      if (!input.value.trim()) return;
      const found = search(entries, input.value);
      // the search page shows up to 50 of each kind; the home page's box a few, with a link
      // to the search page
      const shown = groups(found, inplace ? 50 : 5);
      const kinds = list.dataset.kinds.split("|");
      for (const group of shown) {
        const heading = document.createElement("li");
        heading.className = "result-kind";
        heading.textContent = `${kinds[group.index]} (${group.total})`;
        list.append(heading, ...group.shown.map((hit) => result(hit, input.value)));
      }
      if (!found.length) {
        const item = document.createElement("li");
        item.textContent = empty;
        list.append(item);
      }
      if (!inplace && shown.some((group) => group.total > group.shown.length)) {
        const item = document.createElement("li");
        item.className = "result-all";
        const link = document.createElement("a");
        link.href = `${form.getAttribute("action")}?q=${encodeURIComponent(input.value)}`;
        link.textContent = `${list.dataset.all} (${found.length})`;
        item.append(link);
        list.append(item);
      }
      status.textContent = found.length ? list.dataset.count.replace("{}", found.length) : empty;
    }
    if (list.classList.contains("dropdown")) {
      // a drop-down over the page: Escape, a click elsewhere or leaving the box closes it,
      // the arrow keys move between its links
      const close = () => { list.hidden = true; };
      const open = () => { list.hidden = false; };
      input.addEventListener("focus", open);
      input.addEventListener("input", open);
      document.addEventListener("click", (event) => {
        if (!form.parentNode.contains(event.target)) close();
      });
      form.parentNode.addEventListener("focusout", (event) => {
        // keyboard focus moving elsewhere; a click (where Safari gives no target) is left
        // to the document's click handler, so a click on a result still lands
        if (event.relatedTarget && !form.parentNode.contains(event.relatedTarget)) close();
      });
      form.parentNode.addEventListener("keydown", (event) => {
        const links = [...list.querySelectorAll("a")];
        const at = links.indexOf(document.activeElement);
        if (event.key === "Escape") {
          close();
          input.focus();
        } else if (event.key === "ArrowDown" && links.length) {
          event.preventDefault();
          open();
          links[Math.min(at + 1, links.length - 1)].focus();
        } else if (event.key === "ArrowUp" && at >= 0) {
          event.preventDefault();
          (at === 0 ? input : links[at - 1]).focus();
        }
      });
    }
    if (inplace) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        run();
      });
    }
    // results follow the typing, after a short pause and from two characters on
    let timer = null;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      if (input.value.trim().length === 1) {
        // one letter matches nearly everyone: clear what an earlier query showed
        latest += 1;
        list.replaceChildren();
        status.textContent = "";
        return;
      }
      timer = setTimeout(run, 150);
    });
    if (inplace && initial) {
      // a query from the home page's search box (ADR-021)
      input.value = initial;
      form.requestSubmit();
    }
  }
  document.addEventListener("DOMContentLoaded", () => {
    for (const form of document.querySelectorAll("form[data-index]")) live(form);
  });
}
