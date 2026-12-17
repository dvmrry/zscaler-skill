import assert from "node:assert/strict";
import test from "node:test";
import { alarms, issueBody } from "./refresh-watch.mjs";

const now = new Date("2026-11-25T12:00:00Z");
const pr = (head, { ref = "kb-refresh", opened = "2026-11-24T00:00:00Z" } = {}) => ({ number: 360, ref, opened, head: { sha: "5fbe53e9aaaa", committed: "2026-11-25T01:00:00Z", ...head } });
const ok = [{ conclusion: "success", url: "u1" }, { conclusion: "success", url: "u2" }];

test("a failing head with no kb-repair status after six hours is an alarm", () => {
  const a = alarms({ prs: [pr({ hygiene: "failure", repair: null })], runs: ok, now });
  assert.equal(a.length, 1);
  assert.equal(a[0].kind, "repair");
  assert.match(a[0].message, /has set no kb-repair status/);
});

test("a red kb-repair says why; a green one is waiting for a person, not an alarm", () => {
  const down = alarms({ prs: [pr({ hygiene: "failure", repair: { state: "error", description: "model unreachable: the engine is down" } })], runs: ok, now });
  assert.match(down[0].message, /the engine is down/);
  assert.deepEqual(alarms({ prs: [pr({ hygiene: "failure", repair: { state: "success", description: "wrote 3; held 1, left 9 for a person" } })], runs: ok, now }), []);
});

test("a fresh head, or a passing one, is not an alarm", () => {
  assert.deepEqual(alarms({ prs: [pr({ hygiene: "failure", repair: null, committed: "2026-11-25T10:00:00Z" })], runs: ok, now }), []);
  assert.deepEqual(alarms({ prs: [pr({ hygiene: "success", repair: null })], runs: ok, now }), []);
});

test("two failed refresh runs in a row, and a refresh pull request open over a week, are alarms", () => {
  const failed = alarms({ prs: [], runs: [{ conclusion: "failure", url: "u3" }, { conclusion: "failure", url: "u2" }, { conclusion: "success", url: "u1" }], now });
  assert.deepEqual(failed.map((a) => a.kind), ["refresh"]);
  assert.match(failed[0].message, /latest: u3/);
  assert.deepEqual(alarms({ prs: [], runs: [{ conclusion: "failure", url: "u3" }, { conclusion: "success", url: "u2" }], now }), []);
  const blind = alarms({ prs: [], runs: ok, discovery: [{ conclusion: "failure", url: "d2" }, { conclusion: "failure", url: "d1" }], now });
  assert.deepEqual(blind.map((a) => a.kind), ["discovery"]);
  assert.match(blind[0].message, /discovery runs failed \(latest: d2\)/);
  const old = alarms({ prs: [pr({ hygiene: "success" }, { opened: "2026-11-15T00:00:00Z" })], runs: ok, now });
  assert.deepEqual(old.map((a) => a.kind), ["age"]);
  // A Renovate pull request is not held to the refresh's age.
  assert.deepEqual(alarms({ prs: [pr({ hygiene: "success" }, { ref: "renovate/x", opened: "2026-11-01T00:00:00Z" })], runs: ok, now }), []);
});

test("the issue lists each alarm", () => {
  assert.match(issueBody([{ message: "one" }, { message: "two" }], now), /2 problem\(s\)[\s\S]*- one\n- two/);
});

test("a Renovate head the regenerate job has not rebuilt is not the repair job's, so not an alarm", () => {
  const bump = (subject) => pr({ hygiene: "failure", repair: null, subject }, { ref: "renovate/actions" });
  assert.deepEqual(alarms({ prs: [bump("chore(deps): update actions/checkout to v8")], runs: ok, now }), []);
  assert.equal(alarms({ prs: [bump("chore(kb): regenerate the layers built from vendored sources for the new pins")], runs: ok, now }).length, 1);
});
