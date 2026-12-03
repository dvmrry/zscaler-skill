import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { buildGraph, loadPublic, validateGraph } from "./kb-lib.mjs";
import { moveClaim, renameClaim } from "./kb-move.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/** A throwaway git repo with the real schemas and registries, one fake source, and the given files. */
function tmpRepo(files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "kb-move-"));
  fs.cpSync(path.join(ROOT, "references/_meta/schema"), path.join(root, "references/_meta/schema"), { recursive: true });
  fs.copyFileSync(path.join(ROOT, "references/_meta/products.json"), path.join(root, "references/_meta/products.json"));
  fs.writeFileSync(path.join(root, "references/_meta/sources.json"), JSON.stringify({
    schema_version: 1,
    sources: { "fake-help": { kind: "submodule", root: "vendor/fake", rank: 5, title: "Fake source" } },
  }));
  fs.mkdirSync(path.join(root, "vendor/fake"), { recursive: true });
  fs.writeFileSync(path.join(root, "vendor/fake/doc.txt"), "keys are camel-cased\nevery service\n");
  for (const [rel, body] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
    fs.writeFileSync(path.join(root, rel), typeof body === "string" ? body : `${JSON.stringify(body, null, 2)}\n`);
  }
  execFileSync("git", ["init", "-q", root]);
  return root;
}

const read = (root, rel) => JSON.parse(fs.readFileSync(path.join(root, rel), "utf8"));
const ev = (quote) => [{ source: "fake-help", path: "doc.txt", quotes: [quote] }];

test("move-claim moves the claim, relinks its old subject and rewrites qualified mentions elsewhere", () => {
  const root = tmpRepo({
    "references/zia/zia.sdk.json": {
      schema_version: 1, id: "zia.sdk", title: "ZIA SDK",
      prose: [{ text: "{{camel}} For ZIA: {{zia-scope}}" }],
      checks: [{ do: "Check the key casing.", uses: ["camel"] }],
      claims: {
        camel: { statement: "Request keys are camel-cased.", tier: "A", evidence: ev("keys are camel-cased") },
        "zia-scope": { statement: "This applies to ZIA too.", tier: "B", derived_from: ["camel"], conditions: "Follows from the rule." },
      },
    },
    "references/zia/zia.other.json": {
      schema_version: 1, id: "zia.other", title: "Other",
      prose: [{ text: "See [[zia.sdk:camel]]. {{camel-extra}}" }],
      claims: { "camel-extra": { statement: "Every service.", tier: "A", evidence: ev("every service") } },
    },
    "references/shared/shared.sdk-python.request-handling.json": {
      schema_version: 1, id: "shared.sdk-python.request-handling", title: "Request handling",
      prose: [{ text: "How requests are built." }],
    },
    // A mention of a longer ID that starts with the moved one must survive.
    "SKILL.md": "Cite `zia.sdk:camel` here, not `zia.sdk:camel-case-legacy`.\n",
  });

  const { rewritten } = moveClaim(root, "zia.sdk:camel", "shared.sdk-python.request-handling:body-camel-case");
  const to = "shared.sdk-python.request-handling:body-camel-case";

  const source = read(root, "references/zia/zia.sdk.json");
  assert.equal(source.claims.camel, undefined);
  assert.equal(source.prose[0].text, `[[${to}]] For ZIA: {{zia-scope}}`);
  assert.deepEqual(source.checks[0].uses, [to]);
  assert.deepEqual(source.claims["zia-scope"].derived_from, [to]);

  const target = read(root, "references/shared/shared.sdk-python.request-handling.json");
  assert.equal(target.claims["body-camel-case"].statement, "Request keys are camel-cased.");
  assert.equal(target.prose.at(-1).text, "{{body-camel-case}}");

  assert.equal(read(root, "references/zia/zia.other.json").prose[0].text, `See [[${to}]]. {{camel-extra}}`);
  assert.equal(fs.readFileSync(path.join(root, "SKILL.md"), "utf8"), `Cite \`${to}\` here, not \`zia.sdk:camel-case-legacy\`.\n`);
  assert.ok(rewritten.includes("SKILL.md"));

  const errors = validateGraph(buildGraph(loadPublic(root))).errors.map((e) => e.message);
  assert.deepEqual(errors, []);
});

test("move-claim qualifies the moved claim's own local references and refuses a taken name", () => {
  const root = tmpRepo({
    "references/zia/zia.sdk.json": {
      schema_version: 1, id: "zia.sdk", title: "ZIA SDK",
      prose: [{ text: "{{base}} {{derived}}" }],
      claims: {
        base: { statement: "Request keys are camel-cased.", tier: "A", evidence: ev("keys are camel-cased") },
        derived: { statement: "So a key arrives camel-cased.", tier: "B", derived_from: ["base"], conditions: "Follows from the rule." },
      },
    },
    "references/shared/shared.sdk-python.request-handling.json": {
      schema_version: 1, id: "shared.sdk-python.request-handling", title: "Request handling",
      prose: [{ text: "{{taken}}" }],
      claims: { taken: { statement: "Every service.", tier: "A", evidence: ev("every service") } },
    },
  });
  assert.throws(() => moveClaim(root, "zia.sdk:derived", "shared.sdk-python.request-handling:taken"), /is taken/);
  moveClaim(root, "zia.sdk:derived", "shared.sdk-python.request-handling:derived");
  const target = read(root, "references/shared/shared.sdk-python.request-handling.json");
  assert.deepEqual(target.claims.derived.derived_from, ["zia.sdk:base"]);
});

test("move-claim --merge drops a duplicate in favour of an existing claim and repoints its references", () => {
  const root = tmpRepo({
    "references/zia/zia.rate-limits.json": {
      schema_version: 1, id: "zia.rate-limits", title: "Rate limits",
      prose: [{ text: "{{retries}} {{why}}" }],
      claims: {
        retries: { statement: "Request keys are camel-cased.", tier: "A", evidence: ev("keys are camel-cased") },
        why: { statement: "So keys arrive camel-cased.", tier: "B", derived_from: ["retries"], conditions: "Follows." },
      },
    },
    "references/shared/shared.sdk-python.request-handling.json": {
      schema_version: 1, id: "shared.sdk-python.request-handling", title: "Request handling",
      prose: [{ text: "{{body-camel-case}}" }],
      claims: { "body-camel-case": { statement: "Request keys are camel-cased.", tier: "A", evidence: ev("keys are camel-cased") } },
    },
  });
  assert.throws(() => moveClaim(root, "zia.rate-limits:retries", "shared.sdk-python.request-handling:missing", { merge: true }), /needs an existing claim/);
  moveClaim(root, "zia.rate-limits:retries", "shared.sdk-python.request-handling:body-camel-case", { merge: true });
  const to = "shared.sdk-python.request-handling:body-camel-case";
  const source = read(root, "references/zia/zia.rate-limits.json");
  assert.equal(source.claims.retries, undefined);
  assert.equal(source.prose[0].text, `[[${to}]] {{why}}`);
  assert.deepEqual(source.claims.why.derived_from, [to]);
  assert.equal(Object.keys(read(root, "references/shared/shared.sdk-python.request-handling.json").claims).length, 1);
  assert.deepEqual(validateGraph(buildGraph(loadPublic(root))).errors.map((e) => e.message), []);
});

test("rename-claim renames a claim in place and follows every reference to it", () => {
  const root = tmpRepo({
    "references/zia/zia.sdk.json": {
      schema_version: 1, id: "zia.sdk", title: "ZIA SDK",
      prose: [{ text: "{{first}} {{get-only}} It is cited as {{get-only|ref}}. {{other}}" }],
      checks: [{ do: "Check the methods.", uses: ["get-only"] }],
      claims: {
        first: { statement: "First.", tier: "A", evidence: ev("every service") },
        "get-only": { statement: "Request keys are camel-cased.", tier: "A", evidence: ev("keys are camel-cased") },
        other: { statement: "Follows.", tier: "B", derived_from: ["get-only"], conditions: "From it." },
      },
      cases: { walk: { kind: "url-match", claims: ["get-only", "first"], config: {}, request: { url: "a" }, expect: { matches: true } } },
    },
    "references/zia/zia.other.json": {
      schema_version: 1, id: "zia.other", title: "Other",
      prose: [{ text: "See [[zia.sdk:get-only]], not `zia.sdk:get-only-legacy`." }],
    },
  });
  const { to, rewritten } = renameClaim(root, "zia.sdk:get-only", "read-methods");
  assert.equal(to, "zia.sdk:read-methods");
  const sdk = read(root, "references/zia/zia.sdk.json");
  assert.deepEqual(Object.keys(sdk.claims), ["first", "read-methods", "other"], "the claim keeps its place");
  assert.equal(sdk.prose[0].text, "{{first}} {{read-methods}} It is cited as {{read-methods|ref}}. {{other}}");
  assert.deepEqual(sdk.checks[0].uses, ["read-methods"]);
  assert.deepEqual(sdk.claims.other.derived_from, ["read-methods"]);
  assert.deepEqual(sdk.cases.walk.claims, ["read-methods", "first"]);
  assert.equal(read(root, "references/zia/zia.other.json").prose[0].text, "See [[zia.sdk:read-methods]], not `zia.sdk:get-only-legacy`.");
  assert.deepEqual(rewritten, ["references/zia/zia.other.json"]);
  assert.deepEqual(validateGraph(buildGraph(loadPublic(root)), { citations: false }).errors, []);
  assert.throws(() => renameClaim(root, "zia.sdk:read-methods", "first"), /is taken/);
  assert.throws(() => renameClaim(root, "zia.sdk:read-methods", "zia.other:x"), /another subject/);
});

test("move-source moves a capture's citations to the capture of the same page, and the repair reads the old text from the retired one", async () => {
  const { moveSource } = await import("./kb-move.mjs");
  const { worklist, proposeAll } = await import("./kb-reanchor.mjs");
  const capture = (title, url, node, text) => ({ schema_version: 1, kind: "help-article", title, source: { url, node, revision: "1" }, captured_at: "2026-11-19", blocks: [{ type: "p", text }] });
  const root = tmpRepo({
    "references/_meta/static-captures.json": {
      schema_version: 1, files: {},
      retired: { "zpa-x.pdf": { replaced_by: "zpa-x.json", reason: "PDF export", on: "2026-10-01" } },
      same_text: [{ files: ["zpa-x.json", "zpa-y.json"], reason: "the vendor repeats it", on: "2026-11-01" }],
    },
    // The refresh's own case: the page's new address was captured on an earlier day, so both are at --base.
    "vendor/zscaler-help/ztb-x.json": capture("About X", "https://help.zscaler.com/zero-trust-browser/x", "90", "Isolation profiles are picked for each rule. Nothing else changes."),
    "vendor/zscaler-help/zpa-x.json": capture("About X", "https://help.zscaler.com/zpa/x", "7", "Isolation profiles are chosen for each rule. Nothing else changes."),
    "references/zia/zia.iso.json": {
      schema_version: 1, id: "zia.iso", title: "Isolation",
      prose: [{ text: "{{per-rule}}" }],
      claims: { "per-rule": { statement: "An isolation profile is chosen per rule.", tier: "A", evidence: [{ source: "zscaler-help", path: "zpa-x.json", quotes: ["Isolation profiles are chosen for each rule."] }] } },
    },
  });
  fs.mkdirSync(path.join(root, "scripts"));
  fs.copyFileSync(path.join(ROOT, "scripts/help_capture.py"), path.join(root, "scripts/help_capture.py"));
  const sources = read(root, "references/_meta/sources.json");
  sources.sources["zscaler-help"] = { kind: "capture", root: "vendor/zscaler-help", rank: 5, title: "Help" };
  fs.writeFileSync(path.join(root, "references/_meta/sources.json"), `${JSON.stringify(sources, null, 2)}\n`);
  // A hand-formatted line elsewhere in the subject keeps its layout.
  const subjectFile = path.join(root, "references/zia/zia.iso.json");
  fs.writeFileSync(subjectFile, fs.readFileSync(subjectFile, "utf8").replace('"prose": [\n    {\n      "text": "{{per-rule}}"\n    }\n  ]', '"prose": [{ "text": "{{per-rule}}" }]'));
  const git = (...a) => execFileSync("git", ["-C", root, "-c", "user.name=t", "-c", "user.email=t@t", ...a], { encoding: "utf8" });
  git("add", "-A");
  git("commit", "-q", "-m", "base");
  const base = git("rev-parse", "HEAD").trim();
  const { rewritten } = moveSource(root, "zpa-x.json", "ztb-x.json", { on: "2026-12-03" });
  assert.deepEqual(rewritten, ["references/zia/zia.iso.json"]);
  assert.ok(!fs.existsSync(path.join(root, "vendor/zscaler-help/zpa-x.json")));
  assert.deepEqual(read(root, "vendor/zscaler-help/ztb-x.json").source.aliases, ["https://help.zscaler.com/zpa/x"]);
  assert.equal(read(root, "references/zia/zia.iso.json").claims["per-rule"].evidence[0].path, "ztb-x.json");
  assert.match(fs.readFileSync(subjectFile, "utf8"), /"prose": \[\{ "text": "\{\{per-rule\}\}" \}\]/);
  const register = read(root, "references/_meta/static-captures.json");
  assert.deepEqual(register.retired, {
    "zpa-x.pdf": { replaced_by: "ztb-x.json", reason: "PDF export", on: "2026-10-01" },
    "zpa-x.json": { replaced_by: "ztb-x.json", reason: "the same page as ztb-x.json, which its citations moved to", on: "2026-12-03" },
  });
  assert.deepEqual(register.same_text, [], "a pair naming the moved capture is dropped");
  assert.throws(() => moveSource(root, "zpa-x.json", "ztb-x.json"), /no capture vendor\/zscaler-help\/zpa-x\.json/);

  // The repair finds the page as --base had it under its old name, though the new name was there too, and repairs
  // the quote from the diff.
  const units = worklist(buildGraph(loadPublic(root)), base);
  assert.equal(units.length, 1);
  assert.match(units[0].broken[0].entry.oldText, /chosen for each rule/);
  assert.equal(proposeAll(units[0].broken)[0].new_quote, "Isolation profiles are picked for each rule.");
});
