import assert from "node:assert/strict";
import test from "node:test";
import { compareSubject, polarityOf, summaryMarkdown } from "./refresh-summary.mjs";

const claim = (statement, evidence = [{ source: "s", path: "p", quotes: ["q"] }]) => ({ statement, tier: "A", evidence });

test("a subject's claims are counted as restated, citation-only, added, removed and turned into gaps", () => {
  const before = {
    id: "zpa.api",
    claims: { "spec-get-only": claim("Only GET."), same: claim("Same."), moved: claim("Moved.", [{ source: "s", path: "old" }]), gone: claim("Gone."), dropped: claim("Dropped.") },
    gaps: { old: { title: "Old" } },
    divergences: { d1: { summary: "a" }, d2: { summary: "b" } },
  };
  const after = {
    id: "zpa.api",
    claims: { "spec-get-only": claim("GET and POST."), same: claim("Same."), moved: claim("Moved.", [{ source: "s", path: "new" }]), fresh: claim("New.") },
    gaps: { gone: { title: "Gone now" }, other: { title: "Other" } },
    divergences: { d1: { summary: "a2" }, d3: { summary: "c" } },
  };
  const c = compareSubject(before, after);
  assert.equal(c.added, 1);
  assert.equal(c.removed, 2);
  assert.equal(c.toGap, 1, "gone became a gap of the same ID; dropped did not");
  assert.equal(c.citation, 1);
  assert.deepEqual(c.restated, [{ id: "zpa.api:spec-get-only", was: "Only GET.", now: "GET and POST.", polarity: ["only"] }]);
  assert.deepEqual(c.gaps, { added: 2, removed: 1 });
  assert.deepEqual(c.divergences, { added: 1, removed: 1, changed: 1 });
});

test("a new or deleted subject counts every item", () => {
  assert.equal(compareSubject(null, { id: "x.y", claims: { a: claim("A.") } }).added, 1);
  assert.equal(compareSubject({ id: "x.y", claims: { a: claim("A.") } }, null).removed, 1);
});

test("polarity words are whole parts of the ID", () => {
  assert.deepEqual(polarityOf("postman-ztgateway-not-in-contract"), ["not"]);
  assert.deepEqual(polarityOf("provision-python-only"), ["only"]);
  assert.deepEqual(polarityOf("notification-settings"), []);
});

test("the Markdown names the restated claims whose ID may no longer fit", () => {
  const md = summaryMarkdown({
    base: "abc", captures: { "vendor/zscaler-help": { added: 1, modified: 2, renamed: 0, deleted: 0 } }, products: { zpa: 2 }, subjects: 2,
    added: 0, removed: 0, toGap: 0, restated: 2, citation: 0, gaps: { added: 0, removed: 0 }, divergences: { added: 0, removed: 0, changed: 0 },
    restated_claims: [{ id: "zpa.api:spec-get-only", now: "GET and POST.", polarity: ["only"] }, { id: "zpa.api:paths", now: "Paths.", polarity: [] }],
  });
  assert.match(md, /2 updated, 1 new/);
  assert.match(md, /`zpa\.api:spec-get-only`: GET and POST\./);
  assert.doesNotMatch(md, /zpa\.api:paths/);
});
