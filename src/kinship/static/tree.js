// The interactive family tree (R-15, ADR-073): three views of data.json, which
// kinship.tree writes. People and families refer to each other by position in its lists; a
// person without `u` is a placeholder for a private relative and has only a name.
"use strict";

const CARD_W = 212, CARD_H = 88, GAP = 18, ROW = 150;
const ANCESTORS = 3, DESCENDANTS = 2; // generations open at first in the family view
const FAN_RINGS = [70, 62, 62, 70, 120, 130, 130]; // ring widths, the person first
const ENOUGH = 45; // cards the tree opens up to by itself
const BRANCH = 15; // cards a branch the reader opens may unfold further
const LARGE = 8; // cards a branch must hold to offer folding it away
const APART = 1000; // how far apart opening branches by itself may push two partners
const SPREAD = 3 * (CARD_W + GAP); // how much wider a side branch may make the tree by itself
const DEEPEST = 40; // stops a malformed, circular record

function relations(data) {
  const birth = new Map(), own = new Map();
  const add = (map, key, value) => map.set(key, [...(map.get(key) || []), value]);
  for (const family of data.families) {
    for (const c of family.c) add(birth, c, family);
    for (const p of family.p) add(own, p, family);
  }
  const unique = (list) => [...new Set(list)];
  const families = (p) => own.get(p) || [];
  const first = (p) => (birth.get(p) || [{ p: [], c: [] }])[0];
  const parents = (p) => first(p).p;
  // a person's partners in order, each with their children; a couple with two family
  // records is one union, and an unrecorded partner is undefined
  const unions = (p) => {
    const found = new Map();
    for (const f of families(p)) {
      const partner = f.p.find((q) => q !== p);
      found.set(partner, [...(found.get(partner) || []), ...f.c]);
    }
    return [...found].map(([partner, kids]) => ({ partner, kids: unique(kids) }));
  };
  const brood = (p) => {
    const [a, b] = parents(p);
    return a === undefined ? first(p).c : unions(a).find((u) => u.partner === b).kids;
  };
  return {
    parents,
    brood, // the person and their full brothers and sisters, in order
    unions,
    children: (p) => unique(families(p).flatMap((f) => f.c)),
    partners: (p) => unique(families(p).flatMap((f) => f.p.filter((q) => q !== p))),
    // everyone sharing a parent, and every recorded parent: for the panel's links
    allParents: (p) => unique((birth.get(p) || []).flatMap((f) => f.p)),
    siblings: (p) => unique((birth.get(p) || []).flatMap((f) => [...f.c, ...f.p.flatMap((q) => families(q).flatMap((g) => g.c))])).filter((c) => c !== p),
  };
}

// --- Layouts: pure functions from relations to cards, lines and handles -------------------
// A block is a part of the tree that moves as one; blocks are kept apart row by row.

const block = (cards = []) => ({ cards, lines: [], handles: [] });

function shift(b, dx) {
  for (const c of b.cards) c.x += dx;
  for (const h of b.handles) h.x += dx;
  for (const line of b.lines) for (const point of line) point[0] += dx;
  return b;
}

function merge(into, b) {
  into.cards.push(...b.cards);
  into.lines.push(...b.lines);
  into.handles.push(...b.handles);
}

function extents(b) {
  const rows = new Map();
  for (const { row, x } of b.cards) {
    const [left, right] = rows.get(row) || [Infinity, -Infinity];
    rows.set(row, [Math.min(left, x), Math.max(right, x + CARD_W)]);
  }
  return rows;
}

// how far `b` must move to lie wholly on one side of `fixed` (1 right, -1 left)
function clearance(fixed, b, side) {
  const rows = extents(fixed);
  let dx = 0;
  for (const [row, [left, right]] of extents(b)) {
    if (!rows.has(row)) continue;
    const [l, r] = rows.get(row);
    dx = side > 0 ? Math.max(dx, r + GAP - left) : Math.min(dx, l - GAP - right);
  }
  return dx;
}

const middle = (xs) => (Math.min(...xs) + Math.max(...xs)) / 2;

// the person, their partners beside them and, when open, their children's blocks below
function descendants(rel, isOpen, person, row, depth, direct, seen) {
  const me = { person, x: 0, row };
  const b = block([me]);
  const y = row * ROW;
  const joins = []; // where each family's line to its children starts
  let last = me;
  for (const { partner } of rel.unions(person)) {
    if (partner === undefined) {
      joins.push([CARD_W / 2, y + CARD_H]);
      continue;
    }
    const card = { person: partner, x: last.x + CARD_W + GAP, row };
    b.cards.push(card);
    b.lines.push([[last.x + CARD_W, y + CARD_H / 2], [card.x, y + CARD_H / 2]]);
    joins.push([card.x - GAP / 2, y + CARD_H / 2]);
    last = card;
  }
  const count = rel.children(person).length;
  if (!count || seen.has(person)) return b;
  const key = `children:${person}`;
  const open = isOpen(key, direct && depth < DESCENDANTS);
  if (open) {
    const path = new Set(seen).add(person);
    const below = block();
    const heads = [];
    rel.unions(person).forEach(({ kids }, i) => {
      for (const child of kids) {
        const kid = descendants(rel, isOpen, child, row + 1, depth + 1, direct, path);
        heads.push([kid.cards[0], i]);
        if (below.cards.length) shift(kid, clearance(below, kid, 1));
        merge(below, kid);
      }
    });
    shift(below, middle(joins.map((j) => j[0])) - middle(heads.map(([c]) => c.x + CARD_W / 2)));
    for (const [card, i] of heads) {
      const [x, from] = joins[i], turn = y + CARD_H + 26 + i * 7, to = card.x + CARD_W / 2;
      b.lines.push([[x, from], [x, turn], [to, turn], [to, y + ROW]]);
    }
    merge(b, below);
  }
  b.handles.push({ key, open, count, kind: "children", x: joins[0][0], y: y + CARD_H + 11 });
  return b;
}

// adds a parent's other partners, on the parent's own side, and the children they had
// together: the half-brothers and half-sisters of `person`
function otherPartners(rel, isOpen, parent, person, row, side, open, b) {
  const brood = rel.brood(person);
  const spouse = rel.parents(person).find((q) => q !== parent);
  const families = rel.unions(parent)
    .filter((u) => u.partner !== spouse)
    .map((u) => ({ partner: u.partner, kids: u.kids.filter((c) => !brood.includes(c)) }));
  if (!families.length) return;
  const key = `others:${parent}`;
  const shown = isOpen(key, open);
  const card = b.cards[0], y = row * ROW, edge = side < 0 ? 0 : CARD_W;
  const people = new Set(families.flatMap((f) => [f.partner, ...f.kids]).filter((p) => p !== undefined));
  b.handles.push({ key, open: shown, count: people.size, kind: "others", x: card.x + edge, y: y + CARD_H / 2 });
  if (!shown) return;
  let last = card;
  families.forEach(({ partner, kids }, i) => {
    let join = [card.x + CARD_W / 2, y + CARD_H];
    if (partner !== undefined) {
      const next = { person: partner, x: last.x + side * (CARD_W + GAP), row };
      const from = last.x + edge, to = next.x + CARD_W - edge;
      b.cards.push(next);
      b.lines.push([[from, y + CARD_H / 2], [to, y + CARD_H / 2]]);
      join = [(from + to) / 2, y + CARD_H / 2];
      last = next;
    }
    if (!kids.length) return;
    const below = block(), heads = [];
    for (const child of kids) {
      const kid = descendants(rel, isOpen, child, row + 1, 0, false, new Set());
      heads.push(kid.cards[0]);
      if (below.cards.length) shift(kid, clearance(below, kid, 1));
      merge(below, kid);
    }
    shift(below, join[0] - middle(heads.map((c) => c.x + CARD_W / 2)));
    shift(below, clearance(b, below, side));
    const turn = y + CARD_H + 20 + i * 7;
    for (const head of heads) {
      const to = head.x + CARD_W / 2;
      b.lines.push([[...join], [join[0], turn], [to, turn], [to, y + ROW]]);
    }
    merge(b, below);
  });
}

// adds a person's brothers and sisters and their ancestors to the block that holds them;
// side: 0 for the centre, -1 on a father's side, 1 on a mother's
function ancestors(rel, isOpen, person, row, depth, side, b) {
  const me = b.cards.find((c) => c.person === person && c.row === row);
  const y = row * ROW;
  const brood = rel.brood(person);
  const heads = [me];
  if (brood.length > 1) {
    const key = `siblings:${person}`;
    const open = isOpen(key, side === 0);
    if (open) {
      const at = brood.indexOf(person);
      const before = brood.slice(0, at).reverse(), after = brood.slice(at + 1);
      const put = (sibling, to) => {
        const s = descendants(rel, isOpen, sibling, row, 0, false, new Set());
        heads.push(s.cards[0]);
        shift(s, clearance(b, s, to));
        merge(b, s);
      };
      if (side === 0) {
        before.forEach((s) => put(s, -1));
        after.forEach((s) => put(s, 1));
      } else {
        (side < 0 ? [...after.reverse(), ...before] : [...before.reverse(), ...after]).forEach((s) => put(s, side));
      }
    }
    b.handles.push({ key, open, count: brood.length - 1, kind: "siblings", x: me.x + (side > 0 ? CARD_W - 22 : 22), y: y - 4 });
  }
  const parents = rel.parents(person).slice(0, 2);
  if (!parents.length && heads.length > 1) { // no recorded parent: joined to each other
    const xs = heads.map((c) => c.x + CARD_W / 2);
    for (const x of xs) b.lines.push([[xs[0], y - 28], [x, y - 28], [x, y]]);
  }
  if (!parents.length || depth > DEEPEST) return b;
  const key = `parents:${person}`;
  const open = isOpen(key, depth < ANCESTORS);
  b.handles.push({ key, open, count: parents.length, kind: "parents", x: me.x + CARD_W / 2, y: y - 11 });
  if (!open) return b;
  const centre = middle(heads.map((c) => c.x + CARD_W / 2));
  const above = parents.map((parent, i) => {
    const to = i ? 1 : -1;
    const card = { person: parent, x: 0, row: row - 1 };
    const part = block([card]);
    otherPartners(rel, isOpen, parent, person, row - 1, to, depth === 0, part);
    ancestors(rel, isOpen, parent, row - 1, depth + 1, to, part);
    const x = parents.length === 1 ? centre - CARD_W / 2 : centre + (i ? GAP : -GAP - CARD_W);
    shift(part, x);
    shift(part, clearance(b, part, to));
    return { card, part };
  });
  if (above[1]) shift(above[1].part, clearance(above[0].part, above[1].part, 1));
  const [a, c] = above.map((p) => p.card);
  const from = c ? [(a.x + CARD_W + c.x) / 2, y - ROW + CARD_H / 2] : [a.x + CARD_W / 2, y - ROW + CARD_H];
  if (c) b.lines.push([[a.x + CARD_W, from[1]], [c.x, from[1]]]);
  for (const head of heads) {
    const to = head.x + CARD_W / 2;
    b.lines.push([[...from], [from[0], y - 28], [to, y - 28], [to, y]]);
  }
  for (const p of above) merge(b, p.part);
  return b;
}

function familyView(rel, person, isOpen) {
  const b = descendants(rel, isOpen, person, 0, 0, true, new Set());
  ancestors(rel, isOpen, person, 0, 0, 0, b);
  for (const c of b.cards) c.y = c.row * ROW;
  return b;
}

// ancestors to the right, descendants to the left
function pedigreeView(rel, person, isOpen) {
  const b = block([{ person, x: 0, y: 0 }]);
  const side = (dir, next, kind, generations) => {
    let free = 0;
    const walk = (p, depth, seen) => {
      const all = seen.has(p) ? [] : next(p);
      const key = `${kind}:${p}`;
      const open = all.length > 0 && isOpen(key, depth < generations);
      const path = new Set(seen).add(p);
      const beyond = open ? all.map((q) => walk(q, depth + 1, path)) : [];
      const y = beyond.length ? (beyond[0].y + beyond[beyond.length - 1].y) / 2 : free;
      if (!beyond.length) free += CARD_H + 14;
      return { person: p, x: dir * depth * (CARD_W + 60), y, beyond, depth, handle: all.length ? { key, open, count: all.length, kind } : null };
    };
    const root = walk(person, 0, new Set());
    const top = root.y;
    const emit = (c) => {
      const y = c.y - top + CARD_H / 2, edge = c.x + (dir > 0 ? CARD_W : 0);
      if (c.depth) b.cards.push({ person: c.person, x: c.x, y: c.y - top });
      if (c.handle) b.handles.push({ ...c.handle, x: edge + dir * 12, y });
      for (const n of c.beyond) {
        const to = n.x + (dir > 0 ? 0 : CARD_W), turn = (edge + to) / 2, ny = n.y - top + CARD_H / 2;
        b.lines.push([[edge, y], [turn, y], [turn, ny], [to, ny]]);
        emit(n);
      }
    };
    emit(root);
  };
  side(1, rel.parents, "parents", 4);
  side(-1, rel.children, "children", 2);
  return b;
}

// the lines between two partners
const couples = (b) => b.lines.filter((l) => l.length === 2 && l[0][1] === l[1][1]);
const widest = (b) => Math.max(0, ...couples(b).map(([[x0], [x1]]) => Math.abs(x1 - x0)));

// how many cards stand on those lines: cousins can push a couple apart
function between(b) {
  return couples(b).reduce((n, [[x0, y], [x1]]) => n + b.cards.filter((c) => {
    const inside = Math.min(x0, x1) < c.x + CARD_W - 1 && Math.max(x0, x1) > c.x + 1;
    return inside && Math.abs(c.row * ROW + CARD_H / 2 - y) < CARD_H / 2;
  }).length, 0);
}

const width = (b) => {
  const xs = b.cards.map((c) => c.x);
  return Math.max(...xs) - Math.min(...xs) + CARD_W;
};

// Opens closed folds, nearest the centre and smallest first, while the tree stays within
// `limit` cards and couples stay together. Brothers, sisters and other partners open with
// everyone below them or not at all, and only when they add little width: a long row with
// nothing under it says less than it costs. Returns the keys opened.
function unfold(lay, isOpen, limit, skip = new Set()) {
  let opened = new Set(), b = lay(isOpen);
  const refused = new Set(skip);
  const parted = between(b), apart = Math.max(APART, widest(b));
  for (;;) {
    const next = b.handles
      .filter((h) => !h.open && !refused.has(h.key))
      .sort((p, q) => Math.abs(p.y) - Math.abs(q.y) || p.count - q.count)[0];
    if (!next) return opened;
    const before = new Set(b.handles.map((h) => h.key));
    const keys = new Set(opened).add(next.key);
    const now = (key, otherwise) => keys.has(key) || isOpen(key, otherwise);
    let tried = lay(now), inside = [];
    const aside = next.kind !== "parents";
    do { // the folds that have just appeared below
      for (const h of inside) keys.add(h.key);
      if (inside.length) tried = lay(now);
      inside = aside ? tried.handles.filter((h) => !h.open && h.kind === "children" && !before.has(h.key) && !skip.has(h.key)) : [];
    } while (inside.length && tried.cards.length <= limit);
    const spreads = aside && width(tried) - width(b) > SPREAD;
    if (tried.cards.length > limit || spreads || between(tried) > parted || widest(tried) > apart) {
      refused.add(next.key);
    } else {
      opened = keys;
      b = tried;
    }
  }
}

// The handles worth showing: every closed fold; an open one when the reader opened it or,
// on a tree too large to show whole, when folding it away would hide much.
function usefulHandles(lay, isOpen, byReader) {
  const { cards, handles } = lay(isOpen);
  const whole = handles.every((h) => h.open) && cards.length <= ENOUGH;
  return handles.filter((h) => {
    if (!h.open || byReader.has(h.key)) return true;
    if (whole) return false;
    const without = lay((key, otherwise) => key !== h.key && isOpen(key, otherwise));
    return cards.length - without.cards.length >= LARGE;
  });
}

// ancestors only, one ring per generation; an unknown ancestor leaves an empty place
function fanView(rel, person) {
  const rings = [[person]];
  while (rings.length < FAN_RINGS.length) {
    const next = rings[rings.length - 1].flatMap((p) => {
      const [a = null, c = null] = p === null ? [] : rel.parents(p);
      return [a, c];
    });
    if (next.every((p) => p === null)) break;
    rings.push(next);
  }
  const FROM = -200, SPAN = 220;
  const cards = [], places = [];
  let inner = 0;
  rings.forEach((ring, depth) => {
    const outer = inner + FAN_RINGS[depth];
    ring.forEach((p, i) => {
      const start = FROM + (SPAN * i) / ring.length, end = FROM + (SPAN * (i + 1)) / ring.length;
      const line = depth === 1 ? i * 2 : Math.floor((i * 4) / ring.length); // the grandparent's
      places.push({ person: p, depth, i, inner, outer, start, end, line });
      if (p === null) return;
      const r = depth ? (inner + outer) / 2 : 0, angle = (((start + end) / 2) * Math.PI) / 180;
      cards.push({ person: p, x: r * Math.cos(angle) - CARD_W / 2, y: r * Math.sin(angle) - CARD_H / 2 });
    });
    inner = outer;
  });
  return { cards, places, radius: inner };
}

// --- Drawing ------------------------------------------------------------------------------

const escape = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
// how wide a text is at FAN_TYPE pixels, measured where the browser can
const FAN_TYPE = 12;
let pen;
function measured(text) {
  if (pen === undefined) {
    pen = typeof CanvasRenderingContext2D === "undefined" ? null : document.createElement("canvas").getContext("2d");
    if (pen) pen.font = `${FAN_TYPE}px ${getComputedStyle(document.body).fontFamily}`;
  }
  return pen ? pen.measureText(text).width : text.length * 7.5;
}

// every way to lay the words out on `n` lines, in order
function splits(words, n) {
  if (n === 1) return [[words.join(" ")]];
  const found = [];
  for (let k = 1; k <= words.length - n + 1; k++) {
    for (const rest of splits(words.slice(k), n - 1)) found.push([words.slice(0, k).join(" "), ...rest]);
  }
  return found;
}

// A name and its years in a place of the fan: up to three lines for the name, in the largest
// type that fits. A name is never cut; years too small to read beside it are left out.
// lengthAt(k, n, size): the room for line k of n
function fitted(name, years, height, lengthAt) {
  const words = name.split(/\s+/);
  const best = (extra) => {
    let most = { size: 0, lines: [] };
    for (let n = 1; n <= Math.min(3, words.length); n++) {
      for (const split of splits(words, n)) {
        const lines = [...split, ...extra];
        let size = Math.min(FAN_TYPE, height / (lines.length * 1.2));
        size = Math.min(...lines.map((t, k) => (lengthAt(k, lines.length, size) / measured(t)) * FAN_TYPE), size);
        if (size > most.size + 0.01) most = { size, lines };
      }
    }
    return most;
  };
  const full = best(years ? [years] : []);
  return full.size < 7 && years ? best([]) : full;
}

// a line with its corners rounded
function pathOf(points) {
  let d = `M${points[0]}`;
  for (let i = 1; i < points.length - 1; i++) {
    const [a, b, c] = [points[i - 1], points[i], points[i + 1]];
    const before = Math.hypot(b[0] - a[0], b[1] - a[1]), after = Math.hypot(c[0] - b[0], c[1] - b[1]);
    const r = Math.min(8, before / 2, after / 2);
    if (r < 0.5) { d += `L${b}`; continue; }
    const near = (to, length) => [b[0] + ((to[0] - b[0]) / length) * r, b[1] + ((to[1] - b[1]) / length) * r];
    d += `L${near(a, before)}Q${b} ${near(c, after)}`;
  }
  return `${d}L${points[points.length - 1]}`;
}

// what the research says of a person, as words: a colour or a dash alone would not do
const notes = (p, marks) => [...(p.m || []).map((m) => [m, marks[m]]), ...(p.q ? [["uncertain", p.q]] : [])];
const tagsHtml = (p, marks) => notes(p, marks).map(([kind, label]) => `<span class="tag tag-${kind}">${escape(label)}</span>`).join(" ");

function cardHtml(c, p, root, labels) {
  const marks = (p.m || []).map((m) => ` is-${m}`).join("");
  const classes = `tree-card${p.s ? ` is-${p.s}` : ""}${marks}${root ? " is-root" : ""}${p.u ? "" : " is-private"}`;
  const initials = p.u ? p.n.split(/\s+/).slice(0, 2).map((w) => [...w][0] || "").join("") : "";
  const face = p.i
    ? `<img class="tree-face" src="${escape(p.i)}" alt="" draggable="false" loading="lazy">`
    : `<span class="tree-face" aria-hidden="true">${escape(initials)}</span>`;
  const tag = p.u ? "a" : "span";
  return `<${tag} class="${classes}" data-person="${c.person}"${p.u ? ` href="${escape(p.u)}" draggable="false" tabindex="-1"` : ""} style="left:${c.x}px;top:${c.y}px">${face}<span class="tree-text"><span class="who">${escape(p.n)}</span>${p.y ? `<span class="years">${escape(p.y)}</span>` : ""}</span>${notes(p, labels).length ? `<span class="tree-tags">${tagsHtml(p, labels)}</span>` : ""}</${tag}>`;
}

const SIGNS = { children: (n) => `+${n}`, others: (n) => `+${n}`, siblings: (n) => `↔${n}`, parents: () => "▲" };

function handleHtml(h, people, ui) {
  const person = people[Number(h.key.split(":")[1])];
  const label = `${h.open ? ui.hide : ui.show}: ${ui[h.kind]}, ${person.n} (${h.count})`;
  return `<button type="button" class="tree-handle" data-key="${h.key}" aria-expanded="${h.open}" aria-label="${escape(label)}" title="${escape(ui[h.kind])}" style="left:${h.x}px;top:${h.y}px">${h.open ? "−" : SIGNS[h.kind](h.count)}</button>`;
}

function fanHtml(fan, people) {
  const at = (r, degrees) => [r * Math.cos((degrees * Math.PI) / 180), r * Math.sin((degrees * Math.PI) / 180)];
  const straight = ({ size, lines }) => lines.map((t, k) => `<text text-anchor="middle" style="font-size:${size}px" y="${((k - (lines.length - 1) / 2) * 1.2 + 0.35) * size}">${escape(t)}</text>`).join("");
  return fan.places.map(({ person, depth, i, inner, outer, start, end, line }) => {
    const p = people[person];
    if (!depth) {
      return `<g data-person="${person}"><circle class="fan-place is-root" r="${outer}"/>${straight(fitted(p.n, "", 80, () => 110))}</g>`;
    }
    const d = `M${at(inner, start)}L${at(outer, start)}A${outer},${outer} 0 0 1 ${at(outer, end)}L${at(inner, end)}A${inner},${inner} 0 0 0 ${at(inner, start)}Z`;
    if (!p) return `<path class="fan-empty" d="${d}"/>`;
    const middleRing = (inner + outer) / 2, arc = ((end - start) * Math.PI) / 180;
    let text;
    if (depth < 4) { // along the ring
      const radius = (k, n, size) => middleRing + (((n - 1) / 2 - k) * 1.2 - 0.35) * size;
      const { size, lines } = fitted(p.n, p.y, outer - inner - 8, (k, n, size) => radius(k, n, size) * arc - 12);
      text = lines.map((t, k) => {
        const r = radius(k, lines.length, size), id = `fan-${depth}-${i}-${k}`;
        return `<path id="${id}" class="fan-guide" d="M${at(r, start)}A${r},${r} 0 0 1 ${at(r, end)}"/><text style="font-size:${size}px"><textPath href="#${id}" startOffset="50%" text-anchor="middle">${escape(t)}</textPath></text>`;
      }).join("");
    } else { // across it
      const angle = (start + end) / 2, [x, y] = at(middleRing, angle);
      const turn = angle < -90 ? angle + 180 : angle;
      text = `<g transform="translate(${x},${y}) rotate(${turn})">${straight(fitted(p.n, p.y, inner * arc - 4, () => outer - inner - 12))}</g>`;
    }
    return `<g data-person="${person}"><title>${escape(`${p.n} ${p.y}`.trim())}</title><path class="fan-place fan-line-${line}" d="${d}"/>${text}</g>`;
  }).join("");
}

// --- The page -----------------------------------------------------------------------------

function start(app, data) {
  const $ = (id) => document.getElementById(`tree-${id}`);
  const stage = $("stage"), world = $("world"), panel = $("panel"), query = $("query"), hits = $("hits");
  const { people, ui } = data;
  const rel = relations(data);
  const byId = new Map(people.map((p, i) => [p.id, i]).filter(([id]) => id !== undefined));
  const toggled = new Map(); // handle -> open or shut by the reader
  let unfolded = new Set(); // handles the tree opened by itself
  const isOpen = (key, otherwise) => (toggled.has(key) ? toggled.get(key) : unfolded.has(key) || otherwise);
  const lay = (open) => (view === "family" ? familyView : pedigreeView)(rel, root, open);
  let view = "family", root = data.start, chosen = root, cards = [], fan = null;
  let camera = { x: 0, y: 0, scale: 1 };

  function move(animate) {
    world.classList.toggle("is-moving", Boolean(animate));
    world.style.transform = `translate(${camera.x}px,${camera.y}px) scale(${camera.scale})`;
  }
  const phone = () => { // upright or on its side: no room for a panel beside the tree
    const { width, height } = stage.getBoundingClientRect();
    return width < 640 || height < 360;
  };
  function room() { // what the panel leaves of the stage
    const box = stage.getBoundingClientRect(), { width, height } = box;
    if (panel.hidden) return { width, height, left: 0 };
    const over = panel.getBoundingClientRect();
    return over.width > width * 0.6 // across the bottom, or at the side
      ? { width, height: over.top - box.top, left: 0 }
      : { width, height, left: over.right - box.left + 8 };
  }
  function centre(person, animate) {
    const card = cards.find((c) => c.person === person);
    if (!card) return;
    const { width, height, left } = room();
    camera.x = (width + left) / 2 - (card.x + CARD_W / 2) * camera.scale;
    camera.y = height / 2 - (card.y + CARD_H / 2) * camera.scale;
    move(animate);
  }
  function fit(animate) {
    const { width, height, left } = room();
    let x0 = Math.min(...cards.map((c) => c.x)), x1 = Math.max(...cards.map((c) => c.x)) + CARD_W;
    let y0 = Math.min(...cards.map((c) => c.y)), y1 = Math.max(...cards.map((c) => c.y)) + CARD_H;
    if (fan) [x0, x1, y0, y1] = [-fan.radius, fan.radius, -fan.radius, Math.max(75, fan.radius * 0.36)];
    const scale = Math.min(1.15, (width - left - 60) / (x1 - x0), (height - 50) / (y1 - y0));
    camera.scale = Math.max(0.12, scale);
    camera.x = (width + left) / 2 - ((x0 + x1) / 2) * camera.scale;
    camera.y = height / 2 - ((y0 + y1) / 2) * camera.scale;
    move(animate);
  }
  function zoom(by, x, y, animate) {
    const scale = Math.max(0.12, Math.min(2.5, camera.scale * by));
    camera.x = x - ((x - camera.x) * scale) / camera.scale;
    camera.y = y - ((y - camera.y) * scale) / camera.scale;
    camera.scale = scale;
    move(animate);
  }
  function zoomMiddle(by) {
    const { width, height, left } = room();
    zoom(by, (width + left) / 2, height / 2, true);
  }

  function redraw() { // a new person or view: start from what fits
    toggled.clear();
    unfolded = new Set();
    if (view !== "fan") unfolded = unfold(lay, isOpen, ENOUGH);
    draw();
  }
  function draw() {
    fan = view === "fan" ? fanView(rel, root) : null;
    if (fan) {
      cards = fan.cards;
      world.innerHTML = `<svg class="fan" width="1" height="1" aria-hidden="true">${fanHtml(fan, people)}</svg>`;
    } else {
      const b = lay(isOpen);
      cards = b.cards;
      world.innerHTML = `<svg width="1" height="1" aria-hidden="true">${b.lines.map((l) => `<path class="tree-line" d="${pathOf(l)}"/>`).join("")}</svg>${cards.map((c) => cardHtml(c, people[c.person], c.person === root, data.marks)).join("")}${usefulHandles(lay, isOpen, toggled).map((h) => handleHtml(h, people, ui)).join("")}`;
    }
    $("count").textContent = ui.count.replace("{shown}", new Set(cards.map((c) => c.person)).size).replace("{all}", people.length);
    for (const button of app.querySelectorAll("[data-view]")) button.setAttribute("aria-pressed", String(button.dataset.view === view));
    if (!cards.some((c) => c.person === chosen)) { // folded away, or not in this view
      chosen = root;
      showPanel();
    }
    const back = $("back"), { n, u } = people[root]; // the way to the page of the person in the centre
    back.hidden = !u;
    if (u) back.href = u;
    back.textContent = `← ${n}`;
    back.title = `${ui.open_page}: ${n}`;
    back.setAttribute("aria-label", back.title);
    mark();
  }
  function mark() {
    for (const node of world.querySelectorAll("[data-person]")) {
      const on = Number(node.dataset.person) === chosen;
      node.classList.toggle("is-chosen", on);
      if (on && fan) node.parentNode.append(node); // its outline over its neighbours
      if (node.matches("a")) node.tabIndex = on ? 0 : -1; // one stop for the keyboard
    }
  }

  // on a phone the panel would cover the tree, so it opens for a chosen card only
  function showPanel(asked) {
    const p = people[chosen];
    const go = (i) => (people[i].u ? `<li><button type="button" data-go="${i}">${escape(people[i].n)}${people[i].y ? ` <span class="years">${escape(people[i].y)}</span>` : ""}</button></li>` : `<li class="private">${escape(people[i].n)}</li>`);
    const list = (title, ids) => (ids.length ? `<h3>${escape(title)}</h3><ul>${ids.map(go).join("")}</ul>` : "");
    const tags = tagsHtml(p, data.marks);
    panel.innerHTML = `<button type="button" class="close" aria-label="${escape(ui.close)}">×</button>${p.i ? `<img src="${escape(p.i)}" alt="">` : ""}<h2>${escape(p.n)}</h2>${p.y ? `<p class="small">${escape(p.y)}</p>` : ""}${tags ? `<p>${tags}</p>` : ""}<p class="tree-actions">${p.u && chosen !== root ? `<button type="button" data-root="${chosen}">${escape(ui.from_here)}</button>` : ""}${p.u ? `<a class="go-tree" href="${escape(p.u)}">${escape(ui.open_page)}</a>` : ""}</p>${list(ui.parents, rel.allParents(chosen))}${list(ui.partners, rel.partners(chosen))}${list(ui.siblings, rel.siblings(chosen))}${list(ui.children, rel.children(chosen))}`;
    panel.hidden = !asked && phone();
    panel.scrollTop = 0;
  }
  function choose(person, follow) {
    chosen = person;
    mark();
    showPanel(true);
    if (follow || phone()) centre(person, true); // there the panel might cover the card
  }

  // the address names the person and the view, so Back works and a view can be shared; it
  // stays after the #, which browsers do not send to the server
  const address = () => `#${encodeURIComponent(people[root].id)}${view === "family" ? "" : `/${view}`}`;
  function place() {
    fit(false);
    const readable = phone() ? 0.8 : 0.75;
    if (!fan && camera.scale < readable) { // too small to read: the person first
      camera.scale = readable;
      centre(root, false);
      if (view === "pedigree" && phone()) camera.x = 16 - cards.find((c) => c.person === root).x * camera.scale;
      // no empty band above or below while there are generations to show there
      const { height } = room(), ys = cards.map((c) => c.y * camera.scale);
      const top = 40 - Math.min(...ys), bottom = height - 40 - Math.max(...ys) - CARD_H * camera.scale;
      camera.y = top < bottom ? (top + bottom) / 2 : Math.max(bottom, Math.min(top, camera.y));
      move();
    }
  }
  function recentre(person) {
    root = chosen = person;
    redraw();
    showPanel();
    place();
    history.pushState(null, "", address());
  }
  function go(person) { // to a person on the tree, else to a tree drawn around them
    if (cards.some((c) => c.person === person)) choose(person, true);
    else recentre(person);
  }
  function fromAddress(e) {
    const [id, name] = location.hash.slice(1).split("/");
    let person;
    try { person = byId.get(decodeURIComponent(id)); } catch { person = undefined; }
    if (person === undefined && id && e) return; // another link on the page, as "skip to content"
    root = chosen = person === undefined ? data.start : person;
    view = ["pedigree", "fan"].includes(name) ? name : "family";
    redraw();
    showPanel();
    place();
  }

  // dragging, pinching and the wheel
  const pointers = new Map();
  let travelled = 0;
  stage.addEventListener("pointerdown", (e) => {
    travelled = 0;
    if (e.button) return; // a context menu may keep the release to itself
    if (!e.target.closest("button, .tree-panel")) pointers.set(e.pointerId, [e.clientX, e.clientY]);
  });
  window.addEventListener("pointermove", (e) => {
    const from = pointers.get(e.pointerId);
    if (!from) return;
    const to = [e.clientX, e.clientY];
    const other = [...pointers].find(([id]) => id !== e.pointerId);
    if (other) {
      const [ox, oy] = other[1], box = stage.getBoundingClientRect();
      const by = Math.hypot(to[0] - ox, to[1] - oy) / Math.max(1, Math.hypot(from[0] - ox, from[1] - oy));
      travelled = Infinity;
      zoom(by, (to[0] + ox) / 2 - box.left, (to[1] + oy) / 2 - box.top);
    } else {
      travelled += Math.abs(to[0] - from[0]) + Math.abs(to[1] - from[1]);
      camera.x += to[0] - from[0];
      camera.y += to[1] - from[1];
      move();
    }
    pointers.set(e.pointerId, to);
  });
  for (const type of ["pointerup", "pointercancel"]) window.addEventListener(type, (e) => pointers.delete(e.pointerId));
  stage.addEventListener("wheel", (e) => {
    if (e.target.closest(".tree-panel")) return;
    e.preventDefault();
    const box = stage.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey) { // also a trackpad's pinch
      zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * 0.008), e.clientX - box.left, e.clientY - box.top);
    } else {
      camera.x -= e.deltaX;
      camera.y -= e.deltaY;
      move();
    }
  }, { passive: false });

  stage.addEventListener("click", (e) => {
    const on = (selector) => e.target.closest(selector);
    const handle = on(".tree-handle");
    if (handle) {
      const { key } = handle.dataset, was = handle.getBoundingClientRect();
      const opens = handle.getAttribute("aria-expanded") !== "true";
      const before = lay(isOpen);
      toggled.set(key, opens);
      if (opens) { // and the small folds inside what has just appeared
        const known = new Set([...before.handles.map((h) => h.key), ...toggled.keys()]);
        for (const k of unfold(lay, isOpen, lay(isOpen).cards.length + BRANCH, known)) unfolded.add(k);
      }
      draw();
      const now = world.querySelector(`[data-key="${key}"]`);
      if (now) { // the handle stays under the pointer while the tree changes around it
        const box = now.getBoundingClientRect();
        camera.x += was.left - box.left;
        camera.y += was.top - box.top;
        move();
        now.focus({ preventScroll: true });
      }
    } else if (on(".close")) {
      panel.hidden = true;
      stage.focus({ preventScroll: true });
    } else if (on("[data-root]")) {
      recentre(Number(on("[data-root]").dataset.root));
      stage.focus({ preventScroll: true });
    } else if (on("[data-go]")) {
      go(Number(on("[data-go]").dataset.go));
      stage.focus({ preventScroll: true });
    } else if (on("[data-person]") && !(e.ctrlKey || e.metaKey || e.shiftKey)) {
      e.preventDefault(); // the card links to the person's page, for a new tab
      if (travelled < 10 || !e.detail) { // no detail: a keyboard or a screen reader
        choose(Number(on("[data-person]").dataset.person));
      }
    }
  });
  stage.addEventListener("dblclick", (e) => {
    const node = e.target.closest("[data-person]");
    if (node && people[Number(node.dataset.person)].u) recentre(Number(node.dataset.person));
  });
  stage.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) {
      panel.hidden = true;
      stage.focus({ preventScroll: true });
      return;
    }
    if (e.target.closest("button, .tree-panel") || e.ctrlKey || e.metaKey || e.altKey) return;
    const way = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[e.key];
    const from = cards.find((c) => c.person === chosen);
    if (way && from) {
      e.preventDefault();
      let best = null, least = Infinity;
      for (const c of cards) { // the nearest card that way, straight ahead preferred
        const ahead = (c.x - from.x) * way[0] + (c.y - from.y) * way[1];
        const aside = Math.abs(way[0] ? c.y - from.y : c.x - from.x);
        const cost = ahead + aside * (way[0] ? 4 : 1);
        if (ahead > 10 && cost < least) [best, least] = [c, cost];
      }
      if (!best) return;
      choose(best.person, true);
      // a placeholder's card cannot take the focus: the stage does, and the arrows go on
      if (e.target !== stage) (world.querySelector("a.is-chosen") || stage).focus({ preventScroll: true });
    } else if (e.key === "Enter" && people[chosen].u) {
      e.preventDefault();
      recentre(chosen);
      stage.focus({ preventScroll: true }); // the card that had the focus was redrawn
    } else if (e.key === "+" || e.key === "=") zoomMiddle(1.25);
    else if (e.key === "-") zoomMiddle(0.8);
  });

  $("in").addEventListener("click", () => zoomMiddle(1.3));
  $("out").addEventListener("click", () => zoomMiddle(1 / 1.3));
  $("fit").addEventListener("click", () => fit(true));
  $("home").addEventListener("click", () => recentre(data.start));
  app.querySelector(".tree-views").addEventListener("click", (e) => {
    const button = e.target.closest("[data-view]");
    if (!button) return;
    view = button.dataset.view;
    redraw();
    place();
    history.pushState(null, "", address());
  });

  const fold = (s) => s.toLowerCase().replace(/ё/g, "е");
  query.addEventListener("input", () => {
    const words = fold(query.value).split(/\s+/).filter(Boolean);
    const found = words.length ? people.map((p, i) => [p, i]).filter(([p]) => p.u && words.every((w) => fold(`${p.n} ${p.y}`).includes(w))).slice(0, 30) : [];
    hits.innerHTML = found.map(([p, i]) => `<button type="button" data-go="${i}">${escape(p.n)} <span class="years">${escape(p.y)}</span></button>`).join("");
    hits.hidden = !found.length;
    $("found").textContent = !words.length ? "" : found.length ? ui.found.replace("{}", found.length) : ui.none;
  });
  const find = app.querySelector(".tree-find");
  find.addEventListener("focusout", (e) => { if (!find.contains(e.relatedTarget)) hits.hidden = true; });
  find.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      hits.hidden = true;
      query.focus();
    }
  });
  hits.addEventListener("pointerdown", (e) => e.preventDefault()); // Safari: a click must not blur first
  query.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !hits.hidden) hits.querySelector("button").click();
  });
  hits.addEventListener("click", (e) => {
    const button = e.target.closest("[data-go]");
    if (!button) return;
    hits.hidden = true;
    query.value = "";
    go(Number(button.dataset.go));
    stage.focus({ preventScroll: true });
  });

  // the same person and view in the other language
  for (const link of document.querySelectorAll("header a[hreflang]")) {
    link.addEventListener("click", () => { link.hash = location.hash; });
  }

  window.addEventListener("popstate", fromAddress);
  app.hidden = false;
  fromAddress();
}

if (typeof module !== "undefined") {
  module.exports = { relations, familyView, pedigreeView, fanView, unfold, usefulHandles, between, ENOUGH, CARD_W, CARD_H };
} else {
  const app = document.getElementById("tree-app");
  fetch(app.dataset.index)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
    .then((data) => start(app, data))
    .catch(() => { document.getElementById("tree-failed").hidden = false; });
}
