#!/usr/bin/env node
// kb-refresh-status.mjs — the refresh pull request's running status: one block at the top of its description,
// rewritten by every refresh run, so the state of the whole branch is in one place however many runs it holds. Each
// run's own review stays a comment below; this is the total:
//   - how old the pull request is and how many refresh runs it holds;
//   - the citations that still fail, by source (verified.json, which the run has just rebuilt);
//   - what the branch changes so far (refresh-summary.mjs): the numbers release notes lead with, and the restated
//     claims whose IDs may no longer fit;
//   - where to look next: the repair job's `kb-repair` status on the head says what the model job did with it.
// The block is bounded to kb-refresh.mjs's STATUS_LIMIT, which the rest of the description leaves room for.
//
// Usage: node scripts/kb-refresh-status.mjs --pr <number> [--base <ref>]   (--base defaults to origin/main)
//        node scripts/kb-refresh-status.mjs --print [--base <ref>]          print the block, edit nothing
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";
import { STATUS_LIMIT } from "./kb-refresh.mjs";
import { refreshSummary, summaryMarkdown } from "./refresh-summary.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const START = "<!-- kb-refresh-status -->";
export const END = "<!-- /kb-refresh-status -->";
const DAY = 86400000;

/** The citations that fail, by source, from a verified.json record: [[source, failing, citations]], most first. */
export function failingBySource(verified) {
  return Object.entries(verified?.sources ?? {})
    .filter(([, s]) => s.failing > 0)
    .map(([name, s]) => [name, s.failing, s.citations])
    .sort((a, b) => b[1] - a[1]);
}

/** The status block, at most `limit` characters. */
export function statusBlock({ opened, now = new Date(), runs, failing, summary }, limit = STATUS_LIMIT) {
  const age = opened ? Math.floor((now - new Date(opened)) / DAY) : null;
  const total = failing.reduce((n, [, f]) => n + f, 0);
  const head = [
    START,
    "## Status",
    "",
    `Open ${age === null ? "?" : age} day(s), ${runs} refresh run(s). Updated ${now.toISOString().slice(0, 16).replace("T", " ")} UTC.`,
    "",
    total
      ? `**${total} citation(s) fail** (${failing.slice(0, 6).map(([n, f]) => `${n} ${f}`).join(", ")}${failing.length > 6 ? ", ..." : ""}). The repair job's \`kb-repair\` status on the head says what the model did with them; what it leaves is for a person.`
      : "**Every citation checks.** Read the in-change entries below against their claims, then this can merge.",
    "",
    "### What the branch changes",
    "",
    "",
  ].join("\n");
  const tail = `\n${END}`;
  let body = summaryMarkdown(summary);
  // Cut whole lines, never inside one: the summary's restated-claim list is last, so it is what gets shortened.
  const room = limit - head.length - tail.length;
  if (body.length > room) {
    const lines = body.split("\n");
    while (lines.length && lines.join("\n").length > room - 40) lines.pop();
    body = `${lines.join("\n")}\n- ... (\`node scripts/refresh-summary.mjs ${summary.base}\`)`;
  }
  return `${head}${body}${tail}`;
}

/** The description with the status block in place of the old one, or above everything when it has none. */
export function withStatus(description, block) {
  const text = description ?? "";
  const a = text.indexOf(START);
  const b = text.indexOf(END);
  if (a !== -1 && b > a) return `${text.slice(0, a)}${block}${text.slice(b + END.length)}`;
  return `${block}\n\n${text}`;
}

const run = (cmd, args) => execFileSync(cmd, args, { cwd: ROOT, encoding: "utf8", maxBuffer: 256 << 20 });

function main(argv) {
  const opt = (k) => (argv.includes(k) ? argv[argv.indexOf(k) + 1] : undefined);
  const pr = opt("--pr");
  if (!pr && !argv.includes("--print")) {
    console.error("usage: node scripts/kb-refresh-status.mjs --pr <number> [--base <ref>] | --print [--base <ref>]");
    return 2;
  }
  const base = run("git", ["merge-base", opt("--base") ?? "origin/main", "HEAD"]).trim();
  const runs = Number(run("git", ["rev-list", "--count", "--no-merges", "--grep=knowledge-graph refresh", `${base}..HEAD`]).trim());
  const verified = JSON.parse(fs.readFileSync(path.join(ROOT, "references/_meta/verified.json"), "utf8"));
  const view = pr ? JSON.parse(run("gh", ["pr", "view", pr, "--json", "body,createdAt"])) : {};
  const block = statusBlock({ opened: view.createdAt, runs, failing: failingBySource(verified), summary: refreshSummary(base.slice(0, 12), null) });
  if (!pr) {
    process.stdout.write(`${block}\n`);
    return 0;
  }
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "kb-status-")), "body.md");
  fs.writeFileSync(file, withStatus(view.body, block));
  run("gh", ["pr", "edit", pr, "--body-file", file]);
  return 0;
}

if (import.meta.main) process.exitCode = main(process.argv.slice(2));
