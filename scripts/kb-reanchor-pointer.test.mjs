import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { repointEntry } from "./kb-reanchor-pointer.mjs";

const op = (id, schema, extra = {}) => ({ operationId: id, responses: { 200: { content: { "*/*": { schema } } } }, ...extra });
const OLD = {
  paths: {
    "/host/{host_id}": { get: op("getHost", { title: "Host", properties: { id: { type: "string" } } }, { parameters: [{ name: "host_id", in: "path" }] }) },
    "/posture/{id}": { get: op("getPosture", { properties: { platform: { type: "array", items: { type: "string" } } } }) },
    "/legacy/summary": { get: op("getSummary", { title: "Summary" }) },
  },
};
/** The new spec: media types now application/json, path parameters renamed, one operation moved, one value changed. */
const NEW = {
  paths: {
    "/host/{hostId}": { get: { operationId: "getHost", parameters: [{ name: "hostId", in: "path" }], responses: { 200: { content: { "application/json": { schema: { title: "Host", properties: { id: { type: "string" } } } } } } } } },
    "/posture/{id}": { get: { operationId: "getPosture", responses: { 200: { content: { "application/json": { schema: { properties: { platform: { type: "string" } } } } } } } } },
    "/v2/summary": { get: { operationId: "getSummary", responses: { 200: { content: { "application/json": { schema: { title: "Summary" } } } } } } },
    "/twin/a": { get: op("twinA", { title: "Twin" }) },
    "/twin/b": { get: op("twinB", { title: "Twin" }) },
  },
};
const text = JSON.stringify(NEW);
const ev = (pointer, expect, extra = {}) => ({ source: "api-specs", path: "x.json", pointer, ...(expect ? { expect } : {}), ...extra });

test("a pointer whose media type changed is followed to the one content type there now", () => {
  const r = repointEntry(ev("/paths/~1host~1{host_id}/get/responses/200/content/*~1*/schema", { title: "Host" }), text, [OLD]);
  assert.deepEqual([r.verdict, r.new_pointer], ["valid", "/paths/~1host~1{hostId}/get/responses/200/content/application~1json/schema"]);
});

test("a path whose parameter was renamed is the same path", () => {
  const r = repointEntry(ev("/paths/~1host~1{host_id}/get", { operationId: "getHost" }), text, [OLD]);
  assert.deepEqual([r.verdict, r.new_pointer], ["valid", "/paths/~1host~1{hostId}/get"]);
});

test("an operation whose path moved is found by its operationId in the old document", () => {
  const p = "/paths/~1legacy~1summary/get/responses/200/content/*~1*/schema";
  const r = repointEntry(ev(p, { title: "Summary" }), text, [OLD]);
  assert.deepEqual([r.verdict, r.new_pointer], ["valid", "/paths/~1v2~1summary/get/responses/200/content/application~1json/schema"]);
  assert.equal(repointEntry(ev(p, { title: "Summary" }), text, []).verdict, "gone", "without the old document, a moved path has nothing to go by");
});

test("a moved pointer whose pinned value changed is not written: the old and new values go to a person", () => {
  const r = repointEntry(ev("/paths/~1posture~1{id}/get/responses/200/content/*~1*/schema/properties/platform", { type: "array", items: { type: "string" } }), text, [OLD]);
  assert.equal(r.verdict, "value changed");
  assert.deepEqual(r.got, { type: "string", items: undefined });
  assert.deepEqual(r.want, { type: "array", items: { type: "string" } });
  assert.equal(r.new_pointer, "/paths/~1posture~1{id}/get/responses/200/content/application~1json/schema/properties/platform");
});

test("a pointer that still resolves but pins a changed value is a value change, not a move", () => {
  const r = repointEntry(ev("/paths/~1host~1{hostId}/get", { operationId: "fetchHost" }), text, [OLD]);
  assert.deepEqual([r.verdict, r.got.operationId], ["value changed", "getHost"]);
});

test("a member pinned absent must still be absent at the new place", () => {
  const p = "/paths/~1host~1{host_id}/get/responses/200/content/*~1*/schema";
  assert.equal(repointEntry(ev(p, { title: "Host" }, { expect_absent: ["description"] }), text, [OLD]).verdict, "valid");
  const withDescription = JSON.parse(text);
  withDescription.paths["/host/{hostId}"].get.responses[200].content["application/json"].schema.description = "now documented";
  assert.equal(repointEntry(ev(p, { title: "Host" }, { expect_absent: ["description"] }), JSON.stringify(withDescription), [OLD]).verdict, "value changed");
});

test("a move that respells a path parameter the statement names is for a person, though it pins the same values", () => {
  const p = "/paths/~1host~1{host_id}/get";
  const named = repointEntry(ev(p, { operationId: "getHost" }), text, [OLD], "`GET /host/{host_id}` returns one host.");
  assert.deepEqual([named.verdict, named.new_pointer], ["value changed", "/paths/~1host~1{hostId}/get"]);
  assert.match(named.detail, /respelled `\/host\/\{host_id\}`/);
  assert.equal(repointEntry(ev(p, { operationId: "getHost" }), text, [OLD], "Takes the host_id path parameter.").verdict, "value changed", "named without its braces too");
  assert.equal(repointEntry(ev(p, { operationId: "getHost" }), text, [OLD], "The host operation is read-only.").verdict, "valid");
});

test("only a path is matched loosely: a property whose name changed case is not followed", () => {
  const spec = { components: { schemas: { User: { properties: { username: { type: "string" } } } } } };
  const r = repointEntry(ev("/components/schemas/User/properties/userName", { type: "string" }), JSON.stringify(spec), []);
  assert.equal(r.verdict, "gone");
});

test("a target with nothing to stand for it is gone, and two equally good places are ambiguous", () => {
  assert.equal(repointEntry(ev("/paths/~1removed/get", { operationId: "x" }), text, [OLD]).verdict, "gone");
  // Two new paths that differ only by case would both match; the walk takes neither.
  const twins = JSON.parse(text);
  twins.paths["/Twin/A"] = twins.paths["/twin/a"];
  const r = repointEntry(ev("/paths/~1TWIN~1A/get", { operationId: "twinA" }), JSON.stringify(twins), [OLD]);
  assert.equal(r.verdict, "ambiguous");
});

test("an operation is looked up in the newest old document that has one at the pointer", () => {
  const at = (id) => ({ paths: { "/a": { get: { operationId: id } } } });
  const now = JSON.stringify({ paths: { "/x": { get: { operationId: "getA", summary: "S" } }, "/y": { get: { operationId: "getOther", summary: "S" } } } });
  const r = repointEntry(ev("/paths/~1a/get", { summary: "S" }), now, [at("getA"), at("getOther")]);
  assert.deepEqual([r.verdict, r.new_pointer], ["valid", "/paths/~1x/get"]);
});

test("a pointer into a source that is missing or not JSON is left for a person", async () => {
  const { LEFT, pointerDecision } = await import("./kb-reanchor.mjs");
  const node = { id: "zpa.x:p", kind: "claim", data: { statement: "S.", evidence: [] } };
  for (const newText of [null, "not json"]) {
    const d = pointerDecision({ node, ev: ev("/paths", {}), newText, oldDocs: [], slot: "evidence", ei: 0 });
    assert.deepEqual([d.verdict, d.detail], [LEFT, "the source file is missing or is not JSON"]);
  }
});

test("an old document that lacks the pointer is passed over for the next one", () => {
  const p = "/paths/~1legacy~1summary/get";
  const r = repointEntry(ev(p, { operationId: "getSummary" }), text, [{ paths: {} }, OLD]);
  assert.deepEqual([r.verdict, r.new_pointer], ["valid", "/paths/~1v2~1summary/get"]);
});

test("a pointer repair is a decision that survives --json and --apply, and only a moved, unchanged target is written", async () => {
  const { applyDecisions, CHANGED, LEFT, pointerDecision, replay, resultsJson, summary } = await import("./kb-reanchor.mjs");
  const entry = ev("/paths/~1host~1{host_id}/get", { operationId: "getHost" });
  const node = { id: "zpa.x:host", kind: "claim", data: { statement: "S.", evidence: [entry] } };
  const d = pointerDecision({ node, ev: entry, newText: text, oldDocs: [OLD], slot: "evidence", ei: 0 });
  assert.deepEqual([d.action, d.verdict, d.old, d.new_pointer], ["repoint", "valid", "/paths/~1host~1{host_id}/get", "/paths/~1host~1{hostId}/get"]);
  // Through --json and back: the decision finds its entry by the old pointer, and applying it moves the pointer.
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "kb-repoint-"));
  fs.writeFileSync(path.join(root, "x.json"), text);
  const graph = (n) => ({ root, sources: { sources: { "api-specs": { kind: "capture", root: "." } } }, nodes: new Map([[n.id, n]]) });
  const [r] = replay(graph(node), JSON.parse(JSON.stringify(resultsJson([{ id: node.id, statement: "S.", decisions: [d] }]))));
  applyDecisions(r.decisions);
  assert.equal(entry.pointer, "/paths/~1host~1{hostId}/get");
  assert.equal(replay(graph(node), [{ id: node.id, decisions: [{ ...d, evidence: undefined }] }])[0].decisions[0].verdict, "stale", "once moved, the old pointer is gone from the entry");
  // A changed value and a vanished target are not written, and are counted apart from rejections.
  const changed = pointerDecision({ node, ev: ev("/paths/~1posture~1{id}/get/responses/200/content/*~1*/schema/properties/platform", { type: "array", items: { type: "string" } }), newText: text, oldDocs: [OLD], slot: "evidence", ei: 0 });
  const gone = pointerDecision({ node, ev: ev("/paths/~1removed/get", { operationId: "x" }), newText: text, oldDocs: [OLD], slot: "evidence", ei: 0 });
  assert.deepEqual([changed.verdict, gone.verdict, changed.new_pointer, typeof changed.moved_to], [CHANGED, LEFT, undefined, "string"]);
  const s = summary([{ id: "a", decisions: [d] }, { id: "a", decisions: [changed] }, { id: "a", decisions: [gone] }]);
  assert.deepEqual([s.claims, s.valid, s.changed, s.left, s.rejected], [1, 1, 1, 2, 0], "a value change is left for a person, and one claim's pointers are one claim");
  // A reviewer who marks a value change valid without a pointer that passes gets nothing written.
  const before = { ...entry, pointer: "/paths/~1host~1{hostId}/get" };
  const [flipped] = replay(graph({ ...node, data: { statement: "S.", evidence: [before] } }), [{ id: node.id, decisions: [{ ...changed, evidence: undefined, old: before.pointer, verdict: "valid" }] }]);
  assert.equal(flipped.decisions[0].verdict, "rejected");
  applyDecisions(flipped.decisions);
  assert.equal(before.pointer, "/paths/~1host~1{hostId}/get");
});

test("the report shows a pointer's move, and for a changed value what it pinned and what is there now", async () => {
  const { pointerDecision, reportMarkdown } = await import("./kb-reanchor.mjs");
  const node = { id: "zpa.x:p", kind: "claim", data: { statement: "S.", evidence: [] } };
  const changed = pointerDecision({ node, ev: ev("/paths/~1posture~1{id}/get/responses/200/content/*~1*/schema/properties/platform", { type: "array", items: { type: "string" } }), newText: text, oldDocs: [OLD], slot: "evidence", ei: 0 });
  const md = reportMarkdown([{ id: node.id, statement: "S.", decisions: [changed] }]);
  assert.match(md, /- \*\*repoint\*\* \(value changed\): the target moved, and what it pins is different/);
  assert.match(md, /- moved to: \/paths\/~1posture~1\{id\}\/get\/responses\/200\/content\/application~1json/);
  assert.match(md, /- pinned: \{"type":"array","items":\{"type":"string"\}\}\n {2}- found: \{"type":"string"\}/);
});

test("the request's temperature is 0.1 unless set, and can be left out for a model that rejects it", async () => {
  const { requestBody } = await import("./kb-reanchor.mjs");
  assert.equal(requestBody("m", undefined, "s", []).temperature, 0.1, "the default is unchanged");
  assert.equal(requestBody("m", "0.4", "s", []).temperature, 0.4);
  assert.equal("temperature" in requestBody("m", "omit", "s", []), false);
  assert.throws(() => requestBody("m", "warm", "s", []), /KB_MODEL_TEMPERATURE is "warm"/);
  assert.deepEqual(requestBody("m", "omit", "sys", [{ role: "user", content: "q" }]).messages, [{ role: "system", content: "sys" }, { role: "user", content: "q" }]);
});

test("a divergence position's check is asked with what the sources disagree on, which rests on the same quotes", async () => {
  const { checkPrompt } = await import("./kb-reanchor.mjs");
  const changes = [{ old: "effective August 1st, 2017", new_quote: "effective November 25th, 2026" }];
  const p = checkPrompt("The policy gives 90 days' notice.", changes, [], "Android notice period, effective August 1st, 2017, conflicts with the 2018 notice.");
  assert.match(p, /^What the sources disagree on: Android notice period, effective August 1st, 2017/);
  assert.match(p, /Statement \(what this source says\): The policy gives/);
  assert.match(p, /and every part of what the sources disagree on that concerns this source/);
  assert.doesNotMatch(checkPrompt("S.", changes, []), /disagree/, "a claim's check is unchanged");
});
