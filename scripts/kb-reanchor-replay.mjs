#!/usr/bin/env node
// scripts/kb-reanchor-replay.mjs — the acceptance test for changes to the quote repair: replay kb-reanchor.mjs, as it
// is in this checkout, on refreshes that people reviewed and repaired by hand, and score it against what they did.
//
// Each case in scripts/fixtures/reanchor-replay.json names a refresh pull request and three of its commits:
//   base      the main commit the refresh started from (the run's --base)
//   broken    the refresh's head before the repair being scored
//   repaired  the head once people had reviewed every repair and fixed what was left
// The commits are on the pull request's branch, which its squash merge left out of main; GitHub keeps them under
// refs/pull/<n>/head, which this fetches when they are missing.
//
// A case runs in a scratch worktree at `broken` with this checkout's scripts/ in place of its own, so the repair is
// today's and the data is the refresh's. The vendor code repositories are not checked out: a refresh does not move
// their pins, so nothing it breaks cites them. Each repair decision (a quote, a context anchor or a pointer) is then
// scored by what the tool did with it and what the people did:
//   tool    wrote (applied), wrote-check (applied, marked for a person to check), held (the statement held for a
//           reviewer), left (no counterpart, or a pointer whose value changed), not-written (rejected, or a
//           suggestion its entry could not take), needs-model (a statement only a model can repair; one per statement)
//   people  same (the tool's proposal is in the repaired entry), other (something else is), kept (the old quote or
//           pointer is still there), restated (the statement was changed), removed (the claim or position is gone)
// So `wrote` under anything but `same` is a wrong write, and `held` under `same` is a repair the tool could have made.
//
// Without a model the run is deterministic, and every case's table must equal its committed `expect`: a change to
// the repair shows in its pull request as a change to these numbers, made with --update. With --model the
// configured model (KB_MODEL_ENDPOINT, KB_MODEL, KB_MODEL_API_KEY, as for kb-reanchor) answers, and the tables are
// printed, never compared or written: a model's answers differ from run to run.
//
// Usage: node scripts/kb-reanchor-replay.mjs [<case>...] [--model] [--update] [--keep]
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { CHANGED, LEFT } from "./kb-reanchor.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const FIXTURE = path.join(ROOT, "scripts/fixtures/reanchor-replay.json");
export const TOOL = ["wrote", "wrote-check", "held", "left", "not-written", "needs-model"];
export const PEOPLE = ["same", "other", "kept", "restated", "removed"];

const git = (...a) => execFileSync("git", ["-C", ROOT, ...a], { encoding: "utf8", maxBuffer: 256 << 20, stdio: ["ignore", "pipe", "pipe"] });
const tryRead = (f) => {
  try {
    return f();
  } catch {
    return null;
  }
};
const ws = (s) => (s ?? "").replace(/\s+/g, " ").trim();

/** The subject file a claim or divergence ID lives in. */
export const subjectPath = (id) => {
  const subject = id.split(":")[0];
  return `references/${subject.split(".")[0]}/${subject}.json`;
};

/** A statement's node in a subject: a claim, or a divergence position. */
function nodeOf(data, r) {
  const local = r.id.split(":").pop();
  if (r.position === undefined) {
    const c = data?.claims?.[local];
    return c && { statement: c.statement, entries: c.evidence ?? [] };
  }
  const p = data?.divergences?.[local]?.positions?.[r.position];
  return p && { statement: p.says, entries: p.evidence ? [p.evidence] : [] };
}

/** What the tool did with one decision of result `r`. */
export function toolOutcome(r, d) {
  if (r.held) return "held";
  if (d.verdict === "valid") return d.review ? "wrote-check" : "wrote";
  if (d.verdict === LEFT || d.verdict === CHANGED || d.verdict === "unsupported") return "left";
  return "not-written";
}

/**
 * What the people did with the evidence one decision is about. `entry` is the evidence entry as the refresh broke it,
 * `after` the statement's node at the repaired commit (undefined when it is gone).
 */
export function peopleOutcome(r, d, entry, after) {
  if (!after) return "removed";
  if (ws(after.statement) !== ws(r.statement)) return "restated";
  // The repaired entry for this one: the one at the same index when it cites the same file, else any that does
  // (the hand repair added or dropped an entry before it).
  const same = (e) => e && entry && e.source === entry.source && e.path === entry.path;
  const candidates = same(after.entries[d.ei]) ? [after.entries[d.ei]] : after.entries.filter(same);
  if (!candidates.length) return "other";
  const has = (pred) => candidates.some(pred);
  if (d.pointer || d.action === "repoint") {
    if (d.new_pointer !== undefined && has((e) => e.pointer === d.new_pointer)) return "same";
    return has((e) => e.pointer === d.old) ? "kept" : "other";
  }
  if (d.anchor) {
    if (d.new_quote !== undefined && has((e) => e.after === d.new_quote)) return "same";
    return has((e) => e.after === d.old) ? "kept" : "other";
  }
  if (d.action === "anchor") {
    if (has((e) => e.after === d.after && e.quotes?.includes(d.old))) return "same";
    return has((e) => e.quotes?.includes(d.old)) ? "kept" : "other";
  }
  if (d.new_quote !== undefined && has((e) => e.quotes?.includes(d.new_quote) && (d.after === undefined || e.after === d.after))) return "same";
  return has((e) => e.quotes?.includes(d.old)) ? "kept" : "other";
}

/** An empty score table: tool outcome by people outcome. */
export const emptyTable = () => Object.fromEntries(TOOL.map((t) => [t, Object.fromEntries(PEOPLE.map((p) => [p, 0]))]));

/**
 * Score a run's results (its --json) against the subjects before and after the people's repair. `before(file)` and
 * `after(file)` return a subject file's parsed JSON at the broken and the repaired commit, or null.
 */
export function score(results, before, after) {
  const table = emptyTable();
  for (const r of results) {
    const file = subjectPath(r.id);
    const was = nodeOf(before(file), r);
    const now = nodeOf(after(file), r);
    if (r.error) {
      table["needs-model"][!now ? "removed" : ws(now.statement) !== ws(r.statement) ? "restated" : "other"]++;
      continue;
    }
    for (const d of r.decisions) {
      const entry = d.slot === "positions" ? was?.entries[0] : was?.entries[d.ei];
      table[toolOutcome(r, d)][peopleOutcome(r, d, entry, now)]++;
    }
  }
  return table;
}

/** The table as aligned text, with the totals, rows and columns that are all zero left out. */
export function formatTable(table) {
  const rows = TOOL.filter((t) => PEOPLE.some((p) => table[t][p]));
  const cols = PEOPLE.filter((p) => TOOL.some((t) => table[t][p]));
  if (!rows.length) return "  (nothing to repair)";
  const w = Math.max(...rows.map((t) => t.length));
  const head = `  ${"".padEnd(w)}  ${cols.map((c) => c.padStart(10)).join("")}`;
  return [head, ...rows.map((t) => `  ${t.padEnd(w)}  ${cols.map((c) => String(table[t][c]).padStart(10)).join("")}`)].join("\n");
}

/** The cells where two tables differ, as "row/column: was -> now". */
export function tableDiff(want, got) {
  const out = [];
  for (const t of TOOL) for (const p of PEOPLE) if ((want?.[t]?.[p] ?? 0) !== got[t][p]) out.push(`${t}/${p}: ${want?.[t]?.[p] ?? 0} -> ${got[t][p]}`);
  return out;
}

/** Make sure a case's commits are here: from its pull request's head ref, and main for the base. */
function ensureCommits(c) {
  const missing = () => [c.base, c.broken, c.repaired].filter((sha) => tryRead(() => git("cat-file", "-e", `${sha}^{commit}`)) === null);
  if (!missing().length) return;
  git("fetch", "-q", "origin", `refs/pull/${c.pr}/head`, "main");
  const still = missing();
  if (still.length) throw new Error(`${c.name}: commits not found, even after fetching refs/pull/${c.pr}/head: ${still.join(", ")}`);
}

/** Run kb-reanchor in a scratch worktree of the case's broken head, with this checkout's scripts; resolve its results. */
async function runCase(c, { model, keep, tmp }) {
  const dir = path.join(tmp, c.name);
  const json = path.join(tmp, `${c.name}.json`);
  const log = path.join(tmp, `${c.name}.log`);
  const args = ["scripts/kb-reanchor.mjs", "--base", c.base, ...(model ? [] : ["--no-model"]), "--json", json];
  try {
    git("worktree", "add", "-q", "--detach", dir, c.broken);
    fs.rmSync(path.join(dir, "scripts"), { recursive: true, force: true });
    fs.cpSync(path.join(ROOT, "scripts"), path.join(dir, "scripts"), { recursive: true });
    const fd = fs.openSync(log, "w");
    const code = await new Promise((resolve, reject) => {
      const p = spawn(process.execPath, args, { cwd: dir, stdio: ["ignore", "ignore", fd] });
      p.on("error", reject);
      p.on("exit", resolve);
    }).finally(() => fs.closeSync(fd));
    if (code !== 0) throw new Error(`${c.name}: kb-reanchor exited ${code}; its log is ${log}\n${fs.readFileSync(log, "utf8").split("\n").slice(-15).join("\n")}`);
    return JSON.parse(fs.readFileSync(json, "utf8"));
  } finally {
    if (!keep) tryRead(() => git("worktree", "remove", "--force", dir));
  }
}

async function main(argv) {
  const model = argv.includes("--model");
  const update = argv.includes("--update");
  if (model && update) {
    console.error("--update records the run without a model; a model's answers are printed, never recorded");
    return 2;
  }
  if (model && !(process.env.KB_MODEL_ENDPOINT && process.env.KB_MODEL)) {
    console.error("--model needs KB_MODEL_ENDPOINT and KB_MODEL (and KB_MODEL_API_KEY when the endpoint needs one)");
    return 2;
  }
  const fixture = JSON.parse(fs.readFileSync(FIXTURE, "utf8"));
  const names = argv.filter((a) => !a.startsWith("--"));
  const unknown = names.filter((n) => !fixture.cases.some((c) => c.name === n));
  if (unknown.length) {
    console.error(`no such case: ${unknown.join(", ")} (the cases are ${fixture.cases.map((c) => c.name).join(", ")})`);
    return 2;
  }
  const cases = fixture.cases.filter((c) => !names.length || names.includes(c.name));
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "kb-replay-"));
  for (const c of cases) ensureCommits(c);
  // The cases run at once: each is one node process over its own worktree.
  const runs = await Promise.allSettled(cases.map((c) => runCase(c, { model, keep: argv.includes("--keep"), tmp })));
  if (!argv.includes("--keep")) tryRead(() => git("worktree", "prune"));
  let failed = 0;
  for (const [i, c] of cases.entries()) {
    const run = runs[i];
    console.log(`\n${c.name} (#${c.pr})${model ? ` with ${process.env.KB_MODEL}` : ""}`);
    if (run.status === "rejected") {
      console.log(`  failed: ${run.reason.message}`);
      failed++;
      continue;
    }
    const show = (sha) => (file) => tryRead(() => JSON.parse(git("show", `${sha}:${file}`)));
    const table = score(run.value, show(c.broken), show(c.repaired));
    console.log(formatTable(table));
    if (model) continue;
    if (update) {
      c.expect = table;
      continue;
    }
    const diff = tableDiff(c.expect, table);
    if (diff.length) {
      failed++;
      console.log(`  differs from its expected table (record an intended change with --update):\n${diff.map((d) => `    ${d}`).join("\n")}`);
    }
  }
  if (update && !failed) fs.writeFileSync(FIXTURE, `${JSON.stringify(fixture, null, 2)}\n`);
  if (!argv.includes("--keep")) fs.rmSync(tmp, { recursive: true, force: true });
  else console.log(`\nworktrees and logs kept in ${tmp}`);
  return failed ? 1 : 0;
}

if (import.meta.main) process.exitCode = await main(process.argv.slice(2));
