// Lay out a large invented family around everyone in it, at first and with every branch
// opened twice over, and print what went wrong: cards that overlap, and relatives missing.
"use strict";
const { relations, familyView, pedigreeView, fanView, CARD_W, CARD_H } = require("../src/kinship/static/tree.js");

let seed = 20261231;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const people = [], families = [];
const person = () => people.push({}) - 1;
function below(p, depth) {
  if (!depth) return;
  for (let n = random() < 0.2 ? 2 : 1; n; n--) { // some marry twice, some have no known partner
    const kids = Array.from({ length: 1 + Math.floor(random() * 4) }, person);
    families.push({ p: random() < 0.1 ? [p] : [p, person()], c: kids });
    for (const k of kids) if (random() < 0.5) below(k, depth - 1);
  }
}
function above(p, depth) {
  if (!depth || random() < 0.1) return;
  const kids = Array.from({ length: Math.floor(random() * 4) }, person);
  const parents = random() < 0.1 ? [person()] : [person(), person()];
  const at = Math.floor(random() * (kids.length + 1));
  families.push({ p: parents, c: [...kids.slice(0, at), p, ...kids.slice(at)] });
  for (const k of kids) if (random() < 0.5) below(k, 2);
  for (const q of parents) above(q, depth - 1);
}
const me = person();
above(me, 5);
below(me, 3);
const [a, b] = [families[1].c[0], families[families.length - 1].c[0]];
families.push({ p: [a, b], c: [person()] }); // relatives who married: met twice on one tree

const rel = relations({ families });
const overlaps = (cards) => {
  let n = 0;
  cards.forEach((c, i) => cards.slice(i + 1).forEach((d) => {
    if (Math.abs(c.x - d.x) < CARD_W && Math.abs(c.y - d.y) < CARD_H) n++;
  }));
  return n;
};
const result = { people: people.length, overlaps: 0, missing: 0, most: 0, fans: 0 };
people.forEach((_, p) => {
  for (const view of [familyView, pedigreeView]) {
    const opened = new Map();
    const isOpen = (key, otherwise) => opened.get(key) ?? otherwise;
    for (let round = 0; round < 3; round++) {
      const { cards, handles } = view(rel, p, isOpen);
      result.overlaps += overlaps(cards);
      result.most = Math.max(result.most, cards.length);
      const shown = new Set(cards.map((c) => c.person));
      const near = [p, ...rel.parents(p), ...rel.children(p)];
      if (view === familyView) near.push(...rel.partners(p), ...rel.brood(p));
      result.missing += near.filter((q) => !shown.has(q)).length;
      for (const h of handles) opened.set(h.key, true);
    }
  }
  result.fans += fanView(rel, p).cards.length > 0;
});
console.log(JSON.stringify(result));
