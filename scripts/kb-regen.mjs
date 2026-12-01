#!/usr/bin/env node
// kb-regen.mjs — rebuild every layer generated from the vendored sources and the subjects, in order: one list for
// every job that changes those inputs. The refresh (kb-refresh.mjs), a pin bump (bump-regenerate.yml) and the quote
// repair (kb-reanchor.mjs --write) all run it, so none of them leaves a layer stale that another would have rebuilt.
// On main every step is a no-op; a full run takes about two minutes, most of it `kb.mjs verified`.
//
// With --merge <ref> it first merges <ref> (main) into the checked-out branch: a bot branch kept current with main.
// Generated files are rebuilt, never merged: a conflict inside GENERATED takes <ref>'s side and the rebuild settles it,
// since the generators read only their inputs. A conflict anywhere else aborts the merge and exits 3, naming the
// files, for a person. After a merge the submodules are checked out at the merged pins before anything is rebuilt.
// With --no-workflows (the bot jobs), a <ref> that changed .github/workflows since the branch left it is not merged
// (exit 4): GitHub refuses a bot token's push that changes a workflow file, so that merge is for a person.
//
// Usage: node scripts/kb-regen.mjs [--zscalerctl]                regenerate (--zscalerctl: re-export the pinned
//                                                                zscalerctl catalogue first, which needs Go)
//        node scripts/kb-regen.mjs --merge <ref> [--no-workflows] [--zscalerctl]
//                                                                merge <ref>, regenerate, commit the merge
// Prints one JSON line: { merged, resolved, regenerated }.
import { spawnSync } from "node:child_process";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/**
 * The generators, in the order their outputs feed each other: types before the spine and text, verified last. Each
 * says whether it reads the subjects: a run that changed only subjects (kb-reanchor --write) needs only those steps,
 * and skips gen-surfaces, which needs Go to read the Terraform providers.
 */
export const STEPS = [
  { args: ["scripts/gen-log-types.mjs"] },
  { args: ["scripts/kb.mjs", "import-types"] },
  { args: ["scripts/gen-surfaces.mjs", "all"] },
  { args: ["scripts/gen-releases.mjs"] },
  { args: ["scripts/regen-goldens.mjs"], subjects: true },
  { args: ["scripts/gen-spine.mjs"], subjects: true },
  { args: ["scripts/gen-text.mjs"], subjects: true },
  { args: ["scripts/kb.mjs", "manifest"] },
  // verified exits 1 while a citation fails; it writes the record either way.
  { args: ["scripts/kb.mjs", "verified"], ok: [0, 1], subjects: true },
];
const ZSCALERCTL = { args: ["scripts/kb.mjs", "export-zscalerctl"] };

/**
 * What the steps write, and nothing an author writes: a merge conflict here is settled by rebuilding. Log types under
 * references/<product>/types/ are not listed, since some of them are authored.
 */
export const GENERATED = [
  "references/_meta/spine/",
  "references/_meta/text/",
  "references/_meta/surfaces/",
  "references/_meta/releases/",
  "references/_meta/types/",
  "references/_meta/imports/",
  "references/_meta/verified.json",
  "references/_meta/capture-manifest.json",
  "scripts/fixtures/kb-golden/",
];
export const isGenerated = (p) => GENERATED.some((g) => (g.endsWith("/") ? p.startsWith(g) : p === g));

function run(command, args, { ok = [0], capture = false, cwd = ROOT } = {}) {
  const r = spawnSync(command, args, { cwd, encoding: "utf8", maxBuffer: 256 << 20, stdio: ["ignore", capture ? "pipe" : "ignore", "inherit"] });
  if (r.error || !ok.includes(r.status)) throw new Error(`${command} ${args.join(" ")} exited ${r.error?.message ?? r.status}`);
  return { status: r.status, out: r.stdout ?? "" };
}
const git = (args, opts = {}) => run("git", args, { capture: true, ...opts });

/** Run every generator (the zscalerctl export first, when asked), or with `subjects` only those that read subjects. */
export function regen({ zscalerctl = false, subjects = false, cwd = ROOT } = {}) {
  const steps = [...(zscalerctl ? [ZSCALERCTL] : []), ...STEPS.filter((s) => !subjects || s.subjects)];
  for (const s of steps) run(process.execPath, s.args, { ok: s.ok, cwd });
  return steps.map((s) => s.args.slice(s.args[0] === "scripts/kb.mjs" ? 1 : 0).join(" ").replace(/^scripts\//, ""));
}

/**
 * Merge `ref` into the checked-out branch, leaving the merge uncommitted: { merged: false } when there is nothing to
 * merge; { merged: true, resolved } with the generated files whose conflicts took `ref`'s side; or, when a file
 * outside GENERATED conflicts, the merge is aborted and { merged: false, conflicts } names them.
 */
export function mergeRef(ref, { cwd = ROOT, noWorkflows = false } = {}) {
  const head = git(["rev-parse", "HEAD"], { cwd }).out.trim();
  if (git(["merge-base", "--is-ancestor", ref, head], { ok: [0, 1], cwd }).status === 0) return { merged: false };
  if (noWorkflows) {
    // GitHub refuses a push made with GITHUB_TOKEN (or an App without Workflows permission) that changes a workflow
    // file, and merging main's workflow changes into the branch is such a change.
    const base = git(["merge-base", ref, head], { cwd }).out.trim();
    const workflows = git(["diff", "--name-only", base, ref, "--", ".github/workflows"], { cwd }).out.split("\n").filter(Boolean);
    if (workflows.length) return { merged: false, workflows };
  }
  git(["merge", "--no-commit", "--no-ff", ref], { ok: [0, 1], cwd });
  const conflicts = git(["diff", "--name-only", "--diff-filter=U"], { cwd }).out.split("\n").filter(Boolean);
  const others = conflicts.filter((p) => !isGenerated(p));
  if (others.length) {
    git(["merge", "--abort"], { cwd });
    return { merged: false, conflicts: others };
  }
  for (const p of conflicts) {
    // <ref>'s side, or its deletion; the rebuild that follows rewrites it from the merged inputs either way.
    if (git(["cat-file", "-e", `${ref}:${p}`], { ok: [0, 1, 128], cwd }).status === 0) git(["checkout", ref, "--", p], { cwd });
    else git(["rm", "-q", "--", p], { cwd });
  }
  return { merged: true, resolved: conflicts };
}

function main(argv) {
  const zscalerctl = argv.includes("--zscalerctl");
  const noWorkflows = argv.includes("--no-workflows");
  const ref = argv.includes("--merge") ? argv[argv.indexOf("--merge") + 1] : undefined;
  if (argv.includes("--merge") && !ref) {
    console.error("usage: node scripts/kb-regen.mjs [--merge <ref> [--no-workflows]] [--zscalerctl]");
    return 2;
  }
  let merge = { merged: false };
  if (ref) {
    merge = mergeRef(ref, { noWorkflows });
    if (merge.workflows) {
      console.error(`${ref} changed workflow files since the branch left it (${merge.workflows.join(", ")}), which a bot token cannot push; merge it by hand`);
      process.stdout.write(`${JSON.stringify({ merged: false, workflows: merge.workflows })}\n`);
      return 4;
    }
    if (merge.conflicts) {
      console.error(`merging ${ref} conflicts outside the generated layers; the merge was aborted:\n${merge.conflicts.map((p) => `  ${p}`).join("\n")}`);
      process.stdout.write(`${JSON.stringify({ merged: false, conflicts: merge.conflicts })}\n`);
      return 3;
    }
    if (!merge.merged) {
      process.stdout.write(`${JSON.stringify({ merged: false, regenerated: [] })}\n`);
      return 0;
    }
    // A merged pin bump moves gitlinks; the generators read the submodules as checked out.
    git(["submodule", "update", "--init", "--recursive", "-q"]);
  }
  const regenerated = regen({ zscalerctl });
  if (merge.merged) {
    git(["add", "-A", "--", "references", "scripts/fixtures/kb-golden"]);
    git(["commit", "-q", "--no-edit"]);
  }
  process.stdout.write(`${JSON.stringify({ merged: merge.merged, resolved: merge.resolved ?? [], regenerated })}\n`);
  return 0;
}

if (import.meta.main) process.exitCode = main(process.argv.slice(2));
