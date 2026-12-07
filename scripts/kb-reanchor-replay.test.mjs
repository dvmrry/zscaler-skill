import assert from "node:assert/strict";
import test from "node:test";
import { emptyTable, formatTable, peopleOutcome, score, subjectPath, tableDiff, toolOutcome } from "./kb-reanchor-replay.mjs";

const entry = { source: "help", path: "zia-page.json", quotes: ["old words here", "kept words"] };
const claim = (statement, evidence) => ({ statement, entries: evidence });
const r = { id: "zia.x:y", statement: "The statement." };

test("a claim's subject file is under its product", () => {
  assert.equal(subjectPath("zia.url-filtering.rules:order"), "references/zia/zia.url-filtering.rules.json");
});

test("what the tool did: a held statement is held whatever its decisions say", () => {
  assert.equal(toolOutcome({ held: "x" }, { verdict: "valid" }), "held");
  assert.equal(toolOutcome({}, { verdict: "valid" }), "wrote");
  assert.equal(toolOutcome({}, { verdict: "valid", review: "place unsure" }), "wrote-check");
  assert.equal(toolOutcome({}, { verdict: "no counterpart" }), "left");
  assert.equal(toolOutcome({}, { verdict: "value changed" }), "left");
  assert.equal(toolOutcome({}, { verdict: "entry stays broken" }), "not-written");
  assert.equal(toolOutcome({}, { verdict: "occurs twice" }), "not-written");
});

test("what the people did: removed and restated come before the evidence", () => {
  const d = { action: "replace", old: "old words here", new_quote: "new words here", ei: 0, slot: "evidence" };
  assert.equal(peopleOutcome(r, d, entry, undefined), "removed");
  assert.equal(peopleOutcome(r, d, entry, claim("Another statement.", [{ ...entry, quotes: ["new words here"] }])), "restated");
  // Spacing alone is not a restatement.
  assert.equal(peopleOutcome(r, d, entry, claim(" The  statement.", [{ ...entry, quotes: ["new words here"] }])), "same");
});

test("what the people did with a quote: the proposal, the old quote, or something else", () => {
  const d = { action: "replace", old: "old words here", new_quote: "new words here", ei: 0, slot: "evidence" };
  assert.equal(peopleOutcome(r, d, entry, claim(r.statement, [{ ...entry, quotes: ["new words here", "kept words"] }])), "same");
  assert.equal(peopleOutcome(r, d, entry, claim(r.statement, [{ ...entry, quotes: ["old words here", "kept words"] }])), "kept");
  assert.equal(peopleOutcome(r, d, entry, claim(r.statement, [{ ...entry, quotes: ["other words"] }])), "other");
  // Re-sourced to another page: not the same entry.
  assert.equal(peopleOutcome(r, d, entry, claim(r.statement, [{ ...entry, path: "zia-other.json", quotes: ["new words here"] }])), "other");
  // The entry moved within the claim: still found by its source file.
  assert.equal(peopleOutcome(r, d, entry, claim(r.statement, [{ source: "help", path: "zia-x.json", quotes: ["a"] }, { ...entry, quotes: ["new words here"] }])), "same");
  // A proposal with an `after` anchor is the same only with that anchor.
  const da = { ...d, after: "Heading" };
  assert.equal(peopleOutcome(r, da, entry, claim(r.statement, [{ ...entry, quotes: ["new words here"] }])), "other");
  assert.equal(peopleOutcome(r, da, entry, claim(r.statement, [{ ...entry, after: "Heading", quotes: ["new words here"] }])), "same");
});

test("what the people did with an anchor, a context anchor and a pointer", () => {
  const anchor = { action: "anchor", old: "kept words", after: "Section B", ei: 0, slot: "evidence" };
  assert.equal(peopleOutcome(r, anchor, entry, claim(r.statement, [{ ...entry, after: "Section B" }])), "same");
  assert.equal(peopleOutcome(r, anchor, entry, claim(r.statement, [{ ...entry, after: "Section A" }])), "kept");
  const context = { action: "replace", anchor: true, old: "Old heading", new_quote: "New heading", ei: 0, slot: "evidence" };
  assert.equal(peopleOutcome(r, context, entry, claim(r.statement, [{ ...entry, after: "New heading" }])), "same");
  assert.equal(peopleOutcome(r, context, entry, claim(r.statement, [{ ...entry, after: "Old heading" }])), "kept");
  const spec = { source: "api-specs", path: "zia.json", pointer: "/paths/~1a/get" };
  const ptr = { action: "repoint", pointer: true, old: "/paths/~1a/get", new_pointer: "/paths/~1b/get", ei: 0, slot: "evidence" };
  assert.equal(peopleOutcome(r, ptr, spec, claim(r.statement, [{ ...spec, pointer: "/paths/~1b/get" }])), "same");
  assert.equal(peopleOutcome(r, ptr, spec, claim(r.statement, [spec])), "kept");
  assert.equal(peopleOutcome(r, { ...ptr, new_pointer: undefined }, spec, claim(r.statement, [{ ...spec, pointer: "/paths/~1c/get" }])), "other");
});

test("score: one cell per decision, one per statement that needs a model, divergence positions by index", () => {
  const before = {
    claims: { y: { statement: "The statement.", evidence: [entry] }, z: { statement: "Z.", evidence: [entry] } },
    divergences: { d: { positions: [{ says: "A says.", evidence: entry }, { says: "B says.", evidence: { ...entry, path: "zia-b.json" } }] } },
  };
  const after = {
    claims: { y: { statement: "The statement.", evidence: [{ ...entry, quotes: ["new words here", "kept words"] }] } },
    divergences: { d: { positions: [{ says: "A says.", evidence: entry }, { says: "B now says.", evidence: { ...entry, path: "zia-b.json" } }] } },
  };
  const files = { "references/zia/zia.x.json": [before, after] };
  const results = [
    { id: "zia.x:y", statement: "The statement.", decisions: [{ action: "replace", old: "old words here", new_quote: "new words here", ei: 0, slot: "evidence", verdict: "valid" }] },
    { id: "zia.x:z", statement: "Z.", error: "needs a model", decisions: [] },
    { id: "zia.x:d", position: 1, statement: "B says.", held: "x", decisions: [{ action: "replace", old: "old words here", new_quote: "b", ei: 1, slot: "positions", verdict: "valid" }] },
    { id: "zia.x:d", position: 0, statement: "A says.", decisions: [{ action: "none", old: "old words here", ei: 0, slot: "positions", verdict: "no counterpart" }] },
  ];
  const t = score(results, (f) => files[f]?.[0] ?? null, (f) => files[f]?.[1] ?? null);
  const want = emptyTable();
  want.wrote.same = 1;
  want["needs-model"].removed = 1;
  want.held.restated = 1;
  want.left.kept = 1;
  assert.deepEqual(t, want);
  assert.deepEqual(tableDiff(want, t), []);
  assert.deepEqual(tableDiff({ ...want, wrote: { ...want.wrote, same: 2 } }, t), ["wrote/same: 2 -> 1"]);
});

test("a table prints only its rows and columns with something in them", () => {
  const t = emptyTable();
  assert.equal(formatTable(t), "  (nothing to repair)");
  t.wrote.same = 3;
  t.left.restated = 12;
  assert.equal(formatTable(t), ["               same  restated", "  wrote           3         0", "  left            0        12"].join("\n"));
});
