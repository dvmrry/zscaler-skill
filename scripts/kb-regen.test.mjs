import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { isGenerated, mergeRef, STEPS } from "./kb-regen.mjs";

test("the generated set is the generators' outputs, and not what an author writes", () => {
  for (const p of ["references/_meta/surfaces/zpa.json", "references/_meta/spine/zia/zia.json", "references/_meta/verified.json", "scripts/fixtures/kb-golden/subject.json"]) assert.ok(isGenerated(p), p);
  for (const p of ["references/zpa/zpa.api.json", "references/zia/types/web-log.json", "references/_meta/sources.json", "references/_meta/verified.json.bak"]) assert.ok(!isGenerated(p), p);
});

test("verified runs last, after every layer it records", () => {
  assert.deepEqual(STEPS.at(-1).args, ["scripts/kb.mjs", "verified"]);
  assert.deepEqual(STEPS.at(-1).ok, [0, 1]);
});

/** A repo with a main and a bot branch that both changed `file`. */
function forked(file) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "kb-regen-"));
  const git = (...a) => execFileSync("git", ["-C", root, "-c", "user.name=t", "-c", "user.email=t@t", ...a], { encoding: "utf8" });
  const write = (rel, text) => {
    fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
    fs.writeFileSync(path.join(root, rel), text);
  };
  git("init", "-q", "-b", "main");
  // mergeRef's own git calls need an identity to merge, as the jobs that run it configure one; a CI runner has none.
  git("config", "user.name", "t");
  git("config", "user.email", "t@t");
  write(file, "base\n");
  write("references/zpa/zpa.api.json", "{}\n");
  git("add", "-A");
  git("commit", "-q", "-m", "base");
  git("switch", "-q", "-c", "kb-refresh");
  write(file, "branch\n");
  git("commit", "-q", "-am", "branch");
  git("switch", "-q", "main");
  write(file, "main\n");
  git("commit", "-q", "-am", "main");
  git("switch", "-q", "kb-refresh");
  return { root, git };
}

test("a conflict in a generated file takes main's side, for the rebuild to settle", () => {
  const { root, git } = forked("references/_meta/surfaces/zpa.json");
  const r = mergeRef("main", { cwd: root });
  assert.deepEqual(r, { merged: true, resolved: ["references/_meta/surfaces/zpa.json"] });
  assert.equal(fs.readFileSync(path.join(root, "references/_meta/surfaces/zpa.json"), "utf8"), "main\n");
  assert.equal(git("diff", "--name-only", "--diff-filter=U").trim(), "", "no conflict is left");
});

test("a conflict in an authored file aborts the merge and names it", () => {
  const { root, git } = forked("references/zpa/zpa.portal.json");
  const r = mergeRef("main", { cwd: root });
  assert.deepEqual(r, { merged: false, conflicts: ["references/zpa/zpa.portal.json"] });
  assert.equal(git("status", "--porcelain").trim(), "", "the merge was aborted");
  assert.equal(fs.readFileSync(path.join(root, "references/zpa/zpa.portal.json"), "utf8"), "branch\n");
});

test("a branch that already has main has nothing to merge", () => {
  const { root, git } = forked("references/_meta/surfaces/zpa.json");
  git("switch", "-q", "main");
  assert.deepEqual(mergeRef("kb-refresh~1", { cwd: root }), { merged: false });
});

test("with noWorkflows, a ref that changed workflow files since the branch left it is not merged", () => {
  const { root, git } = forked("references/_meta/surfaces/zpa.json");
  git("switch", "-q", "main");
  fs.mkdirSync(path.join(root, ".github/workflows"), { recursive: true });
  fs.writeFileSync(path.join(root, ".github/workflows/ci.yml"), "on: push\n");
  git("add", "-A");
  git("commit", "-q", "-m", "ci");
  git("switch", "-q", "kb-refresh");
  assert.deepEqual(mergeRef("main", { cwd: root, noWorkflows: true }), { merged: false, workflows: [".github/workflows/ci.yml"] });
  assert.equal(git("status", "--porcelain").trim(), "", "nothing was merged");
  assert.equal(mergeRef("main", { cwd: root }).merged, true, "a person's merge is not held back");
});

test("a subjects-only rebuild keeps the steps that read subjects, verified last", () => {
  const kept = STEPS.filter((s) => s.subjects).map((s) => s.args.at(-1));
  assert.deepEqual(kept, ["scripts/regen-goldens.mjs", "scripts/gen-spine.mjs", "scripts/gen-text.mjs", "verified"]);
});
