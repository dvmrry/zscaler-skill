#!/usr/bin/env node
// refresh-watch.mjs — the refresh loop's watchdog, run hourly on GitHub's own runners (refresh-watch.yml), so it still
// runs when the cluster that hosts the repair job is off. From 2026-11-20 to 11-30 the repair job skipped every run
// because its model was down, each run concluding "success", and nine refreshes piled ~800 gate errors on the
// refresh pull request before anyone looked. A red check there is normal (it waits for a person), so red alone says
// nothing; what says something is the repair job's `kb-repair` commit status (zscaler-skill-ops):
//   - an open bot pull request (kb-refresh, or renovate/* once bump-regenerate rebuilt it) whose head failed `hygiene`
//     and was committed more than STALE_HOURS ago, with no `kb-repair` status or one that is not success: the repair
//     job did not run, or could not reach its model;
//   - the last REFRESH_FAILS refresh runs all failed: nothing new reaches the pull request;
//   - the last REFRESH_FAILS discovery runs all failed: no one is told what the vendor published. From 2026-12-03 to
//     12-16 every discovery run failed on a change to the Automate site's HTML, and nothing said so;
//   - a refresh pull request open more than MAX_OPEN_DAYS: failures compound and its review grows.
// Each is an alarm. The job prints them, keeps one issue (label `refresh-watch`) saying what is wrong now, closes it
// when nothing is, and fails while anything is, so the failure notice reaches the maintainer too.
//
// Usage: node scripts/refresh-watch.mjs [--json] [--report]   (--report keeps the issue; reads GitHub with `gh`; GH_REPO or the checkout's repository)
import { execFileSync } from "node:child_process";
import process from "node:process";

export const STALE_HOURS = 6;
export const REFRESH_FAILS = 2;
export const MAX_OPEN_DAYS = 7;
/** The commit bump-regenerate.yml makes: the repair job picks a Renovate pull request only once its head is this. */
export const REGEN_SUBJECT = "chore(kb): regenerate the layers built from vendored sources for the new pins";
const HOUR = 3600000;

/**
 * The alarms, from what GitHub says: `prs` [{ number, ref, opened, head: { sha, committed, hygiene, repair } }] where
 * hygiene is the latest completed `hygiene` conclusion and repair the `kb-repair` status ({ state, description } or
 * null); `runs` and `discovery` the latest completed refresh and discovery runs, newest first ([{ conclusion, url }]).
 */
export function alarms({ prs, runs, discovery = [], now = new Date() }) {
  const out = [];
  for (const pr of prs) {
    const { head } = pr;
    const hours = (now - new Date(head.committed)) / HOUR;
    // A Renovate head the regenerate job has not rebuilt (an action or npm bump) is not the repair job's to try.
    const repairable = pr.ref === "kb-refresh" || head.subject === REGEN_SUBJECT || head.repair;
    if (repairable && head.hygiene === "failure" && hours > STALE_HOURS && head.repair?.state !== "success") {
      out.push({
        kind: "repair",
        pr: pr.number,
        message: head.repair
          ? `#${pr.number} (${pr.ref}): hygiene fails on ${head.sha.slice(0, 8)}, and the repair job says: ${head.repair.description || head.repair.state}`
          : `#${pr.number} (${pr.ref}): hygiene has failed on ${head.sha.slice(0, 8)} for ${Math.floor(hours)} hours, and the repair job has set no kb-repair status: it is not running, or cannot reach GitHub`,
      });
    }
    const days = (now - new Date(pr.opened)) / (24 * HOUR);
    if (pr.ref === "kb-refresh" && days > MAX_OPEN_DAYS) out.push({ kind: "age", pr: pr.number, message: `#${pr.number} has been open ${Math.floor(days)} days: review and merge it, so the next refresh starts small` });
  }
  for (const [kind, list] of [["refresh", runs], ["discovery", discovery]]) {
    const recent = list.slice(0, REFRESH_FAILS);
    if (recent.length === REFRESH_FAILS && recent.every((r) => r.conclusion === "failure")) out.push({ kind, message: `the last ${REFRESH_FAILS} ${kind} runs failed (latest: ${recent[0].url})` });
  }
  return out;
}

/** The watch issue's body for a set of alarms. */
export function issueBody(list, now = new Date()) {
  return [
    `The refresh watchdog (\`scripts/refresh-watch.mjs\`) found ${list.length} problem(s) at ${now.toISOString().slice(0, 16).replace("T", " ")} UTC:`,
    "",
    ...list.map((a) => `- ${a.message}`),
    "",
    "This issue is rewritten every hour and closed when nothing is wrong. docs/maintenance.md, \"When the refresh stops\", says what to do.",
  ].join("\n");
}

const gh = (args) => execFileSync("gh", args, { encoding: "utf8", maxBuffer: 64 << 20 });
const api = (p) => JSON.parse(gh(["api", p]));

function observe(repo) {
  const prs = [];
  for (const p of api(`repos/${repo}/pulls?state=open&per_page=100`)) {
    if (p.head.repo?.full_name !== repo || !(p.head.ref === "kb-refresh" || p.head.ref.startsWith("renovate/"))) continue;
    const sha = p.head.sha;
    const commit = api(`repos/${repo}/commits/${sha}`);
    const runs = api(`repos/${repo}/commits/${sha}/check-runs?check_name=hygiene`).check_runs.filter((c) => c.status === "completed");
    runs.sort((a, b) => a.completed_at.localeCompare(b.completed_at));
    const statuses = api(`repos/${repo}/commits/${sha}/statuses?per_page=100`).filter((s) => s.context === "kb-repair");
    prs.push({
      number: p.number,
      ref: p.head.ref,
      opened: p.created_at,
      head: { sha, committed: commit.commit.committer.date, subject: commit.commit.message.split("\n")[0], hygiene: runs.at(-1)?.conclusion ?? null, repair: statuses[0] ? { state: statuses[0].state, description: statuses[0].description } : null },
    });
  }
  const latest = (workflow) => api(`repos/${repo}/actions/workflows/${workflow}/runs?status=completed&per_page=10`).workflow_runs
    .filter((r) => r.conclusion !== "skipped" && r.conclusion !== "cancelled")
    .map((r) => ({ conclusion: r.conclusion, url: r.html_url }));
  return { prs, runs: latest("kb-refresh.yml"), discovery: latest("refresh-discovery.yml") };
}

function report(repo, list) {
  const open = JSON.parse(gh(["issue", "list", "--repo", repo, "--label", "refresh-watch", "--state", "open", "--json", "number"]));
  if (!list.length) {
    for (const i of open) gh(["issue", "close", String(i.number), "--repo", repo, "--comment", "Nothing is wrong now."]);
    return;
  }
  const body = issueBody(list);
  if (open.length) gh(["issue", "edit", String(open[0].number), "--repo", repo, "--body", body]);
  else gh(["issue", "create", "--repo", repo, "--label", "refresh-watch", "--title", "The refresh loop needs attention", "--body", body]);
}

function main(argv) {
  const unknown = argv.filter((a) => a !== "--json" && a !== "--report");
  if (unknown.length) {
    console.error("usage: node scripts/refresh-watch.mjs [--json] [--report]");
    return 2;
  }
  const repo = process.env.GH_REPO || process.env.GITHUB_REPOSITORY || JSON.parse(gh(["repo", "view", "--json", "nameWithOwner"])).nameWithOwner;
  const list = alarms(observe(repo));
  if (argv.includes("--json")) process.stdout.write(`${JSON.stringify(list, null, 2)}\n`);
  else for (const a of list) console.log(a.message);
  if (argv.includes("--report")) report(repo, list);
  return list.length ? 1 : 0;
}

if (import.meta.main) process.exitCode = main(process.argv.slice(2));
