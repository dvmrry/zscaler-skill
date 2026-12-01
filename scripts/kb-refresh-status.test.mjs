import assert from "node:assert/strict";
import test from "node:test";
import { END, failingBySource, START, statusBlock, withStatus } from "./kb-refresh-status.mjs";

const summary = (restated = 0) => ({
  base: "abc", captures: {}, products: { zpa: 1 }, subjects: 1, added: 0, removed: 0, toGap: 0, restated, citation: 0,
  gaps: { added: 0, removed: 0 }, divergences: { added: 0, removed: 0, changed: 0 },
  restated_claims: Array.from({ length: restated }, (_, i) => ({ id: `zpa.api:not-${i}`, now: "x".repeat(150), polarity: ["not"] })),
});

test("failing citations are listed by source, most first", () => {
  const v = { sources: { a: { citations: 10, failing: 0 }, b: { citations: 5, failing: 2 }, c: { citations: 9, failing: 7 } } };
  assert.deepEqual(failingBySource(v), [["c", 7, 9], ["b", 2, 5]]);
});

test("the block says how old the pull request is and what still fails", () => {
  const b = statusBlock({ opened: "2026-11-19T00:00:00Z", now: new Date("2026-11-30T12:00:00Z"), runs: 12, failing: [["api-specs", 231, 900], ["zscaler-help", 40, 7000]], summary: summary() });
  assert.ok(b.startsWith(START) && b.endsWith(END));
  assert.match(b, /Open 11 day\(s\), 12 refresh run\(s\)/);
  assert.match(b, /\*\*271 citation\(s\) fail\*\* \(api-specs 231, zscaler-help 40\)/);
});

test("the block is bounded, cutting whole lines", () => {
  const b = statusBlock({ opened: null, runs: 1, failing: [], summary: summary(200) }, 2000);
  assert.ok(b.length <= 2000, `${b.length}`);
  assert.match(b, /Every citation checks/);
  assert.match(b, /refresh-summary\.mjs abc/);
});

test("the block replaces the old one, or goes above the description", () => {
  const block = `${START}\nnew\n${END}`;
  assert.equal(withStatus("Review below.", block), `${block}\n\nReview below.`);
  assert.equal(withStatus(`${START}\nold\n${END}\n\nReview below.`, block), `${block}\n\nReview below.`);
  assert.equal(withStatus(null, block), `${block}\n\n`);
});
