// scripts/kb-reanchor-pointer.mjs — follow a JSON-pointer citation whose target moved in a regenerated spec, with no
// model. kb-reanchor.mjs runs it on every broken pointer citation in a capture (an OpenAPI document, a help page's
// embedded spec, the Postman collection).
//
// A pointer that no longer resolves is walked step by step through the new document. Where a step fails, the keys that
// can stand for it are followed:
//   - for a path (a key of `paths`), the same path but for case, a trailing slash, or the names of its path
//     parameters ("/host/{host_id}" and "/host/{hostId}" are one path);
//   - the one key of a content map whose media type changed ("*/*" become "application/json").
// Any other key must be spelled as it was: a property or parameter name is a fact a claim states. And where the
// pointer is into an operation (".../paths/<path>/<method>/..."), the operation is also looked up by its `operationId`
// in the old documents (newest first, as kb-reanchor gives them), and found by that id in the new one, wherever its path went.
//
// A candidate is taken only when the entry, with it, passes the gate (kb-lib's anchorIn): the pointer resolves, is
// keyed (no array index), every `expect` member is the same as before and every `expect_absent` member is still absent.
// A key the move respelled must also be one the statement does not name: a statement that says `GET /host/{host_id}`
// is wrong once the path is `/host/{hostId}`, whatever the spec pins there. So a moved pointer is written only when
// what the claim pins, and what it says, are exactly as they were. Everything else is for a person:
//   value changed  the pointer resolves (where it was, or where it moved) but a pinned member is different now, or
//                  the move respelled a key the statement names or the key the pointer ends at
//   ambiguous      more than one candidate passes, or the search reached MAX_CANDIDATES
//   gone           nothing in the new document stands for it
// Replayed on the 2026-11-20 to 11-29 refreshes (#360), where the ZPA spec was rebuilt (media types and path parameter
// names changed), against the repair reviewed by hand: of 231 broken pointer citations, it wrote 11, each the pointer
// the hand repair chose. 44 had moved but pinned a changed value or respelled a path the statement names, and the hand
// repair kept 36 of those at the place found here; 144 still resolved with a changed value; 32 had nothing to stand
// for them (the hand repair re-sourced or rewrote all of them). None was written wrong.
import { anchorIn, resolvePointer } from "./kb-lib.mjs";

const METHODS = new Set(["get", "put", "post", "delete", "patch", "head", "options", "trace"]);
/** The most candidates followed for one pointer: a page whose keys all look alike is for a person. */
const MAX_CANDIDATES = 20;

const enc = (s) => s.replace(/~/g, "~0").replace(/\//g, "~1");
const dec = (s) => s.replace(/~1/g, "/").replace(/~0/g, "~");
/** A key as a moved one is matched: case, a trailing slash and path parameter names aside. */
const loose = (k) => k.toLowerCase().replace(/\/+$/, "").replace(/\{[^}]*\}/g, "{}");
const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);

/** Pointers that `steps[i..]` could stand for from `node`, reached by `done` (encoded steps). */
function walk(node, steps, i, done, out) {
  if (out.length >= MAX_CANDIDATES) return;
  if (i === steps.length) {
    out.push(`/${done.join("/")}`);
    return;
  }
  const raw = steps[i];
  const direct = resolvePointer(node, `/${raw}`);
  if (direct !== undefined) {
    walk(direct, steps, i + 1, [...done, raw], out);
    return;
  }
  if (!isObject(node)) return;
  const keys = Object.keys(node);
  let alts = done.at(-1) === "paths" ? keys.filter((k) => loose(k) === loose(dec(raw))) : [];
  if (!alts.length && done.at(-1) === "content" && keys.length === 1) alts = keys;
  for (const k of alts) walk(node[k], steps, i + 1, [...done, enc(k)], out);
}

/** Where the operation a pointer is into went, by its operationId: candidate pointers in the new document. */
function byOperation(steps, oldDocs, newDoc, out) {
  const at = steps.findIndex((s, i) => s === "paths" && METHODS.has(steps[i + 2]));
  if (at === -1) return;
  const head = steps.slice(0, at + 1);
  const opPointer = `/${steps.slice(0, at + 3).join("/")}`;
  for (const old of oldDocs) {
    const id = resolvePointer(old, opPointer)?.operationId;
    if (!id) continue;
    const paths = resolvePointer(newDoc, `/${head.join("/")}`);
    if (!isObject(paths)) return;
    for (const [p, item] of Object.entries(paths)) {
      for (const [m, op] of Object.entries(item ?? {})) {
        if (METHODS.has(m) && op?.operationId === id) walk(op, steps, at + 3, [...head, enc(p), m], out);
      }
    }
    return;
  }
}

/** The members an entry pins, as they are at `pointer` in `doc`. */
const pinned = (ev, doc, pointer) => {
  const v = resolvePointer(doc, pointer);
  return Object.fromEntries(Object.keys(ev.expect ?? {}).map((k) => [k, isObject(v) || Array.isArray(v) ? v[k] : undefined]));
};

/** Path parameter names in a path key. */
const params = (k) => k.match(/\{[^}]*\}/g) ?? [];

/**
 * The keys a move respelled that `statement` names: a path the statement quotes (or its last two or more segments),
 * or a path parameter the new path no longer has, with or without its braces; and the key the pointer ends at, if it was respelled.
 */
export function respelled(oldPointer, newPointer, statement = "") {
  const a = oldPointer.split("/").slice(1).map(dec);
  const b = newPointer.split("/").slice(1).map(dec);
  const out = [];
  a.forEach((k, i) => {
    if (b[i] === undefined || k === b[i]) return;
    if (i === a.length - 1) return out.push(k);
    const segs = k.split("/");
    const tails = segs.map((_, j) => segs.slice(j).join("/")).filter((t) => t.split("/").filter(Boolean).length >= 2 && !b[i].includes(t));
    const gone = params(k).filter((p) => !params(b[i]).includes(p)).flatMap((p) => [p, p.slice(1, -1)]);
    if ([...tails, ...gone].some((t) => statement.includes(t))) out.push(k);
  });
  return out;
}

/**
 * A repair for one broken pointer citation `ev`, from the source's new text and its old documents (newest first, the
 * base version last; any may be null), with the statement it supports: { verdict, new_pointer?, detail, got?,
 * want? }. `verdict` is "valid" (the pointer moved and pins and says the same), "value changed", "ambiguous" or "gone".
 */
export function repointEntry(ev, newText, oldDocs, statement = "") {
  const newDoc = JSON.parse(newText);
  const olds = oldDocs.filter(Boolean);
  const want = ev.expect ?? {};
  if (resolvePointer(newDoc, ev.pointer) !== undefined) {
    return { verdict: "value changed", detail: "the pointer still resolves, but what it pins is different now", got: pinned(ev, newDoc, ev.pointer), want };
  }
  const steps = ev.pointer.split("/").slice(1);
  const found = [];
  walk(newDoc, steps, 0, [], found);
  byOperation(steps, olds, newDoc, found);
  if (found.length >= MAX_CANDIDATES) return { verdict: "ambiguous", detail: `${MAX_CANDIDATES} or more places in the new document could stand for it` };
  const candidates = [...new Set(found)].filter((p) => resolvePointer(newDoc, p) !== undefined);
  const passing = candidates.filter((p) => !anchorIn(newText, { ...ev, pointer: p }, "").errors.length);
  if (passing.length === 1) {
    const named = respelled(ev.pointer, passing[0], statement);
    if (named.length) {
      const said = named.map((k) => `\`${k}\``).join(", ");
      return { verdict: "value changed", new_pointer: passing[0], detail: `the target moved and pins the same values, but the move respelled ${said}, which the statement names or the pointer ends at`, got: pinned(ev, newDoc, passing[0]), want };
    }
    return { verdict: "valid", new_pointer: passing[0], detail: "the target moved; every value it pins is the same at the new place" };
  }
  if (passing.length > 1) return { verdict: "ambiguous", detail: `${passing.length} places in the new document pin the same values: ${passing.slice(0, 3).join(", ")}` };
  if (candidates.length) {
    return { verdict: "value changed", new_pointer: candidates[0], detail: "the target moved, and what it pins is different at the new place", got: pinned(ev, newDoc, candidates[0]), want };
  }
  return { verdict: "gone", detail: "nothing in the new document stands for the pointer's target" };
}
