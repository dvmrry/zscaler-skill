#!/usr/bin/env node
// refresh-summary.mjs — what a refresh or a pin bump changed in the graph, from the diff between two commits: the
// numbers release notes lead with, and the restated claims a reviewer reads. The refresh job puts it in its pull
// request's status block (kb-refresh-status.mjs), so the notes' numbers are there before anyone writes them.
//
// Counted from the subject files that changed (references/<product>/<subject>.json), item by item:
//   captures   files added, modified, renamed and deleted under each capture source
//   claims     added, removed (and of those, how many became a gap of the same ID), restated (the statement changed),
//              citation-only (the statement is the same, the evidence changed)
//   gaps, divergences   added, removed, changed
// and the graph's totals at <head> when <head> is the working tree.
//
// A restated claim keeps its ID, and an ID is often a claim in brief ("spec-get-only", "not-in-contract"). Restating
// is when the name should be read again, so each restated claim whose ID carries a polarity word (not, no, only,
// missing, ...) is flagged; kb-reanchor --apply asks the same of a restatement it writes.
//
// Usage: node scripts/refresh-summary.mjs <base> [<head>] [--json]   (<head> defaults to the working tree)
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";
import { buildGraph, loadPublic } from "./kb-lib.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CAPTURES = ["vendor/zscaler-help", "vendor/zscaler-api-specs", "vendor/github-issues"];
/** Words in an ID that state a claim's polarity or scope, so a restatement can contradict its own name. */
export const POLARITY = new Set(["not", "no", "non", "only", "missing", "absent", "without", "never", "outside", "unsupported", "lacks", "none", "undocumented", "cannot", "unlisted"]);
const SUBJECT = /^references\/(?!_meta\/)[^/]+\/[^/]+\.json$/;

const git = (args) => execFileSync("git", ["-C", ROOT, ...args], { encoding: "utf8", maxBuffer: 1 << 30 });
const items = (xs) => new Map(Array.isArray(xs) ? xs.map((x) => [x.id, x]) : Object.entries(xs ?? {}));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** The polarity words in an ID, if any. */
export const polarityOf = (id) => id.split(/[-_.]/).filter((w) => POLARITY.has(w));

/** Compare one subject's two versions (either may be null): the counts and the restated claims. */
export function compareSubject(before, after) {
  const a = before ?? {};
  const b = after ?? {};
  const out = { added: 0, removed: 0, toGap: 0, restated: [], citation: 0, gaps: { added: 0, removed: 0 }, divergences: { added: 0, removed: 0, changed: 0 } };
  const [ca, cb, ga, gb, da, db] = [a.claims, b.claims, a.gaps, b.gaps, a.divergences, b.divergences].map(items);
  const subject = b.id ?? a.id;
  for (const [id, c] of cb) {
    const o = ca.get(id);
    if (!o) out.added++;
    else if (o.statement !== c.statement) out.restated.push({ id: `${subject}:${id}`, was: o.statement, now: c.statement, polarity: polarityOf(id) });
    else if (!same(o, c)) out.citation++;
  }
  for (const id of ca.keys()) {
    if (cb.has(id)) continue;
    out.removed++;
    if (gb.has(id) && !ga.has(id)) out.toGap++;
  }
  for (const id of gb.keys()) if (!ga.has(id)) out.gaps.added++;
  for (const id of ga.keys()) if (!gb.has(id)) out.gaps.removed++;
  for (const [id, d] of db) {
    if (!da.has(id)) out.divergences.added++;
    else if (!same(da.get(id), d)) out.divergences.changed++;
  }
  for (const id of da.keys()) if (!db.has(id)) out.divergences.removed++;
  return out;
}

/** The summary between two commits (`head` null: the working tree). */
export function refreshSummary(base, head = null) {
  const range = head ? [base, head] : [base];
  const status = git(["diff", "--name-status", "--no-renames", ...range, "--", "references"]).split("\n").filter(Boolean);
  const read = (ref, p) => {
    try {
      return JSON.parse(ref ? git(["show", `${ref}:${p}`]) : fs.readFileSync(path.join(ROOT, p), "utf8"));
    } catch {
      return null;
    }
  };
  const products = {};
  const total = { subjects: 0, added: 0, removed: 0, toGap: 0, restated: 0, citation: 0, gaps: { added: 0, removed: 0 }, divergences: { added: 0, removed: 0, changed: 0 } };
  const restated = [];
  for (const line of status) {
    const p = line.split("\t")[1];
    if (!SUBJECT.test(p)) continue;
    const c = compareSubject(read(base, p), read(head, p));
    const product = p.split("/")[1];
    products[product] = (products[product] ?? 0) + 1;
    total.subjects++;
    for (const k of ["added", "removed", "toGap", "citation"]) total[k] += c[k];
    total.restated += c.restated.length;
    for (const k of ["added", "removed"]) total.gaps[k] += c.gaps[k];
    for (const k of ["added", "removed", "changed"]) total.divergences[k] += c.divergences[k];
    restated.push(...c.restated);
  }
  const captures = {};
  for (const root of CAPTURES) {
    const n = { added: 0, modified: 0, renamed: 0, deleted: 0 };
    for (const line of git(["diff", "--name-status", "-M", ...range, "--", root]).split("\n").filter(Boolean)) {
      const s = line[0];
      if (s === "A") n.added++;
      else if (s === "M") n.modified++;
      else if (s === "R") n.renamed++;
      else if (s === "D") n.deleted++;
    }
    if (Object.values(n).some(Boolean)) captures[root] = n;
  }
  const out = { base, head: head ?? "working tree", captures, products, ...total, restated_claims: restated.sort((x, y) => x.id.localeCompare(y.id)) };
  if (!head) {
    const g = buildGraph(loadPublic(ROOT));
    const kinds = { claim: 0, gap: 0, divergence: 0 };
    for (const n of g.nodes.values()) if (n.kind in kinds) kinds[n.kind]++;
    out.graph = kinds;
  }
  return out;
}

/** The summary as Markdown, for a pull request. */
export function summaryMarkdown(s, shown = 30) {
  const caps = Object.entries(s.captures).map(([root, n]) => `\`${root}\`: ${n.modified} updated, ${n.added} new, ${n.renamed} moved, ${n.deleted} removed`);
  const products = Object.entries(s.products).sort((a, b) => b[1] - a[1]).map(([p, n]) => `${p} ${n}`).join(", ");
  const out = [
    `- **Captures:** ${caps.length ? caps.join("; ") : "none changed"}.`,
    `- **Subjects:** ${s.subjects} across ${Object.keys(s.products).length} products${products ? ` (${products})` : ""}.`,
    `- **Claims:** ${s.restated} restated, ${s.citation} with only their citations changed, ${s.added} added, ${s.removed} removed (${s.toGap} of them now a gap).`,
    `- **Gaps:** ${s.gaps.added} opened, ${s.gaps.removed} closed. **Divergences:** ${s.divergences.added} added, ${s.divergences.removed} removed, ${s.divergences.changed} changed.`,
  ];
  if (s.graph) out.push(`- **The graph now:** ${s.graph.claim} claims, ${s.graph.gap} gaps, ${s.graph.divergence} divergences.`);
  const flagged = s.restated_claims.filter((r) => r.polarity.length);
  if (flagged.length) {
    out.push("", `Restated claims whose ID says ${[...new Set(flagged.flatMap((r) => r.polarity))].map((w) => `"${w}"`).join(", ")}: read the ID against the new statement, and rename it (\`kb.mjs rename-claim\`) if it no longer fits.`, "");
    for (const r of flagged.slice(0, shown)) out.push(`- \`${r.id}\`: ${r.now.slice(0, 200)}${r.now.length > 200 ? "..." : ""}`);
    if (flagged.length > shown) out.push(`- ... and ${flagged.length - shown} more (\`node scripts/refresh-summary.mjs ${s.base}\`)`);
  }
  return out.join("\n");
}

function main(argv) {
  const args = argv.filter((a) => !a.startsWith("--"));
  if (!args.length) {
    console.error("usage: node scripts/refresh-summary.mjs <base> [<head>] [--json]");
    return 2;
  }
  const s = refreshSummary(args[0], args[1] ?? null);
  process.stdout.write(argv.includes("--json") ? `${JSON.stringify(s, null, 2)}\n` : `${summaryMarkdown(s)}\n`);
  return 0;
}

if (import.meta.main) process.exitCode = main(process.argv.slice(2));
