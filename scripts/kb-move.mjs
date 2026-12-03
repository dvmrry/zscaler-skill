// scripts/kb-move.mjs — move a claim to another subject and rewrite every reference to it.
//
// A claim's ID is `<subject>:<local>`, so moving it renames it. moveClaim:
//   - removes the claim from its subject and adds it to the target under the new local name, qualifying the
//     claim's own local references (derived_from, gaps, superseded_by) so they still point at the old subject;
//   - in the old subject, turns `{{local}}` and `{{local|ref}}` into a `[[new-id]]` link and repoints local
//     derived_from, superseded_by and checks[].uses entries;
//   - rewrites the qualified old ID everywhere else (subjects, SKILL.md, agents, evals, docs) by exact match;
//   - inlines the claim at the end of the target's prose, for the author to place.
// With merge, the target claim already states the same thing: the old claim is dropped (its evidence too) and
// every reference to it is rewritten to the target.
// renameClaim renames a claim within its subject the same way, for an ID a restatement made wrong.
// moveSource moves every citation of one help capture to another capture of the same page (a page the vendor
// renamed, captured again at its new address), folds the old capture into the new one and records it as retired.
// Only files git sees (tracked or untracked, not ignored) are rewritten, never vendor/.
import { execFileSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const ITEM = /^([a-z0-9]+(?:-[a-z0-9]+)*(?:\.[a-z0-9]+(?:-[a-z0-9]+)*)+):([a-z0-9]+(?:-[a-z0-9]+)*)$/;
const LOCAL = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const ITEM_KINDS = ["claims", "cases", "divergences", "gaps"];

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const writeJson = (file, data) => fs.writeFileSync(file, `${JSON.stringify(data, null, 2)}\n`);
const escapeRegex = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function subjectFile(root, id) {
  const file = path.join(root, "references", id.split(".")[0], `${id}.json`);
  if (!fs.existsSync(file)) throw new Error(`no subject ${id} (${path.relative(root, file)})`);
  return file;
}

/** Replace exact local references in the reference-bearing fields of one subject's items and checks. */
function repointLocal(data, local, to) {
  for (const kind of ITEM_KINDS) {
    for (const item of Object.values(data[kind] || {})) {
      if (Array.isArray(item.derived_from)) item.derived_from = item.derived_from.map((r) => (r === local ? to : r));
      if (item.superseded_by === local) item.superseded_by = to;
    }
  }
  for (const check of data.checks || []) check.uses = check.uses.map((u) => (u === local ? to : u));
}

/** Replace inline markers of a claim in every prose block (text and label) with a link. */
function relinkProse(data, local, to) {
  const marker = new RegExp(`\\{\\{${escapeRegex(local)}(?:\\|ref)?\\}\\}`, "g");
  const walk = (v) => {
    if (typeof v === "string") return v.replace(marker, `[[${to}]]`);
    if (Array.isArray(v)) return v.map(walk);
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x)]));
    return v;
  };
  data.prose = walk(data.prose);
}

export function moveClaim(root, from, to, { merge = false } = {}) {
  const f = ITEM.exec(from);
  const t = ITEM.exec(to);
  if (!f || !t) throw new Error("move-claim needs two qualified claim IDs: <subject>:<claim> <subject>:<claim>");
  const [, fromSubject, fromLocal] = f;
  const [, toSubject, toLocal] = t;
  if (fromSubject === toSubject) throw new Error("the target is the same subject; rename the claim by hand");

  const fromFile = subjectFile(root, fromSubject);
  const toFile = subjectFile(root, toSubject);
  const source = readJson(fromFile);
  const target = readJson(toFile);
  const claim = source.claims?.[fromLocal];
  if (!claim) throw new Error(`${from} is not a claim`);
  if (merge) {
    if (!target.claims?.[toLocal]) throw new Error(`--merge needs an existing claim at ${to}`);
  } else {
    for (const kind of ITEM_KINDS) if (Object.hasOwn(target[kind] || {}, toLocal)) throw new Error(`${to} is taken (a ${kind.slice(0, -1)})`);
  }

  // The moved claim's own local references point at items that stay in the old subject.
  const q = (r) => (LOCAL.test(r) ? `${fromSubject}:${r}` : r);
  if (claim.derived_from) claim.derived_from = claim.derived_from.map(q);
  if (claim.gaps) claim.gaps = claim.gaps.map(q);
  if (claim.superseded_by) claim.superseded_by = q(claim.superseded_by);

  delete source.claims[fromLocal];
  if (!Object.keys(source.claims).length) delete source.claims;
  repointLocal(source, fromLocal, to);
  relinkProse(source, fromLocal, to);
  writeJson(fromFile, source);

  if (!merge) {
    target.claims = { ...(target.claims || {}), [toLocal]: claim };
    target.prose = [...(target.prose || []), { text: `{{${toLocal}}}` }];
    writeJson(toFile, target);
  }

  return { from, to, rewritten: rewriteQualified(root, from, to) };
}

/** Every mention of the qualified ID `from`, by exact match (not a prefix of a longer ID), rewritten to `to`. */
function rewriteQualified(root, from, to) {
  const exact = new RegExp(`${escapeRegex(from)}(?![a-z0-9-])`, "g");
  const tracked = execFileSync("git", ["-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "references", "agents", "docs", "SKILL.md", "AGENTS.md", "scripts"], { encoding: "utf8", maxBuffer: 256 << 20 })
    .split("\0")
    .filter((p) => p && /\.(json|md|mjs|py)$/.test(p) && !p.startsWith("vendor/"));
  const rewritten = [];
  for (const rel of tracked) {
    const file = path.join(root, rel);
    if (!fs.existsSync(file)) continue;
    const text = fs.readFileSync(file, "utf8");
    if (!exact.test(text)) continue;
    exact.lastIndex = 0;
    fs.writeFileSync(file, text.replace(exact, to));
    rewritten.push(rel);
  }
  return rewritten;
}

/**
 * Rename a claim within its subject, for an ID a restatement made wrong ("spec-get-only" on a claim that now lists a
 * post): the claim keeps its place and its prose markers, and every reference to it, local or qualified, follows. A
 * claim has no former_ids (only subjects and gaps do), so, as with move-claim, a company record outside the repo that
 * names the old ID must be updated by its owner.
 */
export function renameClaim(root, from, to) {
  const f = ITEM.exec(from);
  const t = ITEM.exec(to) ?? (LOCAL.test(to) && f ? ITEM.exec(`${f[1]}:${to}`) : null);
  if (!f || !t) throw new Error("rename-claim needs a qualified claim ID and a new local name or qualified ID");
  const [, subject, fromLocal] = f;
  const [, toSubject, toLocal] = t;
  if (toSubject !== subject) throw new Error("the new ID is in another subject; use move-claim");
  if (fromLocal === toLocal) throw new Error("the new ID is the same as the old");
  const file = subjectFile(root, subject);
  const data = readJson(file);
  if (!data.claims?.[fromLocal]) throw new Error(`${from} is not a claim`);
  for (const kind of ITEM_KINDS) if (Object.hasOwn(data[kind] || {}, toLocal)) throw new Error(`${subject}:${toLocal} is taken (a ${kind.slice(0, -1)})`);
  // Keep the claims' order: the renamed claim stays where it was.
  data.claims = Object.fromEntries(Object.entries(data.claims).map(([k, v]) => [k === fromLocal ? toLocal : k, v]));
  repointLocal(data, fromLocal, toLocal);
  const own = (r) => r === fromLocal || r === from;
  for (const item of ITEM_KINDS.flatMap((kind) => Object.values(data[kind] || {}))) {
    if (Array.isArray(item.gaps)) item.gaps = item.gaps.map((r) => (r === fromLocal ? toLocal : r));
    // A case lists its claims by local ID; a divergence's resolution names the claim that settles it.
    if (Array.isArray(item.claims)) item.claims = item.claims.map((r) => (own(r) ? toLocal : r));
    if (item.resolution && own(item.resolution.by)) item.resolution.by = item.resolution.by === from ? `${subject}:${toLocal}` : toLocal;
  }
  const marker = new RegExp(`\\{\\{${escapeRegex(fromLocal)}(\\|ref)?\\}\\}`, "g");
  const walk = (v) => (typeof v === "string" ? v.replace(marker, `{{${toLocal}$1}}`) : Array.isArray(v) ? v.map(walk) : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x)])) : v);
  data.prose = walk(data.prose);
  writeJson(file, data);
  const qualified = `${subject}:${toLocal}`;
  return { from, to: qualified, rewritten: rewriteQualified(root, from, qualified) };
}

const HELP_SOURCE = "zscaler-help";
const HELP_DIR = "vendor/zscaler-help";
const CAPTURE_NAME = /^[\w.-]+\.json$/;

/**
 * Point every citation of help capture `from` at `to` (an evidence entry is any object with `source` and `path`),
 * in every JSON file under references/. A file is edited in place, so a hand-formatted one keeps its layout; one
 * where the text edit would touch more than the citations is rewritten whole.
 */
function retargetCitations(root, from, to) {
  const files = execFileSync("git", ["-C", root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "references"], { encoding: "utf8", maxBuffer: 256 << 20 })
    .split("\0")
    .filter((p) => p.endsWith(".json"));
  const rewritten = [];
  for (const rel of files) {
    const file = path.join(root, rel);
    if (!fs.existsSync(file)) continue;
    const text = fs.readFileSync(file, "utf8");
    if (!text.includes(`"${from}"`)) continue;
    const data = JSON.parse(text);
    let n = 0;
    const walk = (v) => {
      if (Array.isArray(v)) v.forEach(walk);
      else if (v && typeof v === "object") {
        if (v.source === HELP_SOURCE && v.path === from) {
          v.path = to;
          n++;
        }
        Object.values(v).forEach(walk);
      }
    };
    walk(data);
    if (!n) continue;
    const edited = text.replaceAll(`"path": "${from}"`, `"path": "${to}"`);
    const same = (() => {
      try {
        return JSON.stringify(JSON.parse(edited)) === JSON.stringify(data);
      } catch {
        return false;
      }
    })();
    fs.writeFileSync(file, same ? edited : `${JSON.stringify(data, null, 2)}\n`);
    rewritten.push(rel);
  }
  return rewritten;
}

/**
 * Move the citations of help capture `from` to `to`, the capture of the same page (by its node ID, or a page the
 * vendor renamed and the refresh captured again at its new address), then fold `from` into `to`: its URL and
 * aliases become `to`'s aliases (help_capture.py absorb) and it is listed as retired for `to` in static-captures.json,
 * which kb-reanchor reads to find the page's text before the move. The quotes are not touched: the gate then says
 * which no longer anchor in `to`, for the repair.
 */
export function moveSource(root, from, to, { on = new Date().toISOString().slice(0, 10) } = {}) {
  for (const n of [from, to]) if (!CAPTURE_NAME.test(n)) throw new Error(`move-source takes two capture file names under ${HELP_DIR}, not ${n}`);
  if (from === to) throw new Error("move-source needs two different captures");
  for (const n of [from, to]) if (!fs.existsSync(path.join(root, HELP_DIR, n))) throw new Error(`no capture ${HELP_DIR}/${n}`);
  // The capture is folded in last: a step that fails before it leaves both captures, and a rerun finishes the move.
  const rewritten = retargetCitations(root, from, to);
  const reg = path.join(root, "references/_meta/static-captures.json");
  const register = readJson(reg);
  // What was retired for `from` is retired for `to` now, and a same_text pair that named `from` named a page it no
  // longer is.
  const retired = Object.fromEntries(Object.entries(register.retired ?? {}).map(([n, r]) => [n, r.replaced_by === from ? { ...r, replaced_by: to } : r]));
  register.retired = { ...retired, [from]: { replaced_by: to, reason: `the same page as ${to}, which its citations moved to`, on } };
  if (register.same_text) register.same_text = register.same_text.filter((e) => !e.files.includes(from));
  writeJson(reg, register);
  const absorbed = spawnSync("python3", [path.join(root, "scripts/help_capture.py"), "absorb", from, to], { cwd: root, encoding: "utf8" });
  if (absorbed.status !== 0) throw new Error(`help_capture.py absorb ${from} ${to}: ${(absorbed.stderr || absorbed.stdout || absorbed.error?.message || "").trim()}; the citations moved, so run it again`);
  return { from, to, rewritten };
}
