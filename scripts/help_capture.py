#!/usr/bin/env python3
"""Capture help.zscaler.com pages as JSON: articles as blocks, API reference pages as their Swagger spec,
product indexes as their article lists.

The capture is what knowledge-graph claims cite, so it must be deterministic and independent of the
fetcher: the same page always yields the same file. An article becomes `blocks` (heading with level,
paragraph, list item with depth and, in an ordered list, its number, table rows) of plain text, with
bold kept as character ranges; quotes match `text_of(blocks)`, one fixed serialization. Links keep their
text and images are dropped. An API reference page keeps its Swagger document, cited by JSON pointer.
automate.zscaler.com guide pages go through the same commands (scripts/automate_pages.py reads them), and so
do www.zscaler.com product, solution and Zpedia pages (scripts/zscaler_pages.py).

Pages are fetched from the help site's own content endpoint (`/zapi/fetch-data`) over plain HTTP: no
browser, no credentials, so it runs anywhere, CI included. Articles and API pages carry the site's node
and revision IDs, so `check` tells an unchanged page in one request, and a changed rendering of an
unchanged revision can only come from this tool (`rerender`), never from the vendor. A release-notes page's
entries change without its revision, so its capture also records their hash (`entries`).

Usage:
  help_capture.py render <article.html>          print the blocks for saved HTML
  help_capture.py text <name.json>               print a capture's anchoring text (what quotes match)
  help_capture.py capture <url> [<name.json>]    fetch and write vendor/zscaler-help/<name.json>; a URL that
                                                 redirects to a captured page is recorded as its alias instead
  help_capture.py absorb <name.json> <into.json> fold a capture into the capture of the same page: its URL and
                                                 aliases become the other's aliases, and it is deleted (run by
                                                 `node scripts/kb.mjs move-source`, which moves its citations)
  help_capture.py alias <url> ...                record each URL that redirects to a captured page as an
                                                 alias of that capture; report the rest as new (no capture);
                                                 then run `node scripts/kb.mjs manifest`
  help_capture.py check [<name.json> ...]        refetch committed captures; exit 1 on drift
  help_capture.py check [--json] [--replace] ..   --json prints a report for scripts/kb-drift.mjs;
  help_capture.py check --replace <name.json> .. rewrite drifted captures in place (then run
                                                 `node scripts/kb.mjs validate` to see broken quotes)
  help_capture.py check --force <name.json> ...  refetch the named captures even at an unchanged revision
                                                 (a capture the site served another page's text for)
  help_capture.py rerender [<name.json> ...]     apply a renderer change to captures still at their captured
                                                 revision; a moved revision is reported, not touched
  With HELP_CAPTURE_HTML_CACHE=<dir> (outside the repo) every fetch keeps the article HTML by node and
  revision, and rerender uses a cached captured revision without fetching.
  help_capture.py recapture <name.md> ...        replace an older-format capture with the canonical
                                                 one, reading its Source URL from the old header
"""
from __future__ import annotations

import datetime
import os
import difflib
import email.utils
import hashlib
import html
import json
import urllib.parse
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOLD = {"strong", "b"}
BLOCK = {"p", "div", "section", "article", "header", "footer", "figure", "figcaption", "blockquote", "pre", "dl", "dt", "dd"}
SKIP = {"script", "style", "noscript", "svg", "button", "nav", "form"}
# Help-portal chrome that sits inside <article>.
CHROME = re.compile(r"^(Ask Zscaler|Ask ZscalerPreview|Close|Was this article helpful\?.*|Thank you for your feedback.*)$")
STOP = re.compile(r"^(Was this article helpful|Related Articles)")


# A page's own asterisk while rendering: `**` in the buffer is the bold marker, so text that contains `**` (a path
# wildcard) would otherwise read as bold and vanish. _structure puts the asterisk back.
LITERAL_STAR = "\ue000"  # private use: no render step treats it as space or markup


class _Renderer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.buf: list[str] = []
        self.skip = 0
        self.lists: list[list] = []  # one [ordered, last number] per open list
        self.ordinal: int | None = None  # the number of the <ol> item whose text comes next
        self.table: list[list[str]] | None = None
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.heading = 0

    # -- text accumulation
    def _flush(self) -> None:
        text = _tidy("".join(self.buf))
        self.buf = []
        if not text:
            return
        if self.heading:
            self.blocks.append({"heading": text.replace("**", ""), "level": self.heading})
        elif self.lists:
            item = {"item": text, "depth": len(self.lists) - 1}
            # An ordered list keeps its numbers: they are often the fact (an evaluation order).
            if self.ordinal is not None:
                item["number"] = self.ordinal
                self.ordinal = None
            self.blocks.append(item)
        else:
            self.blocks.append({"text": text})

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in BOLD:
            (self.cell if self.cell is not None else self.buf).append("**")
            return
        if self.cell is not None:
            # A line break or a block inside a cell (`<p>MSI: X</p><p>EXE: y</p>`, a list of values) separates
            # its text; without the space the two runs fuse ("MSI: XEXE: y").
            if tag == "br" or _cell_break(tag):
                self.cell.append(" ")
            return
        if tag == "table":
            self._flush()
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag in ("ul", "ol"):
            self._flush()
            start = dict(attrs).get("start") if tag == "ol" else None
            self.lists.append([tag == "ol", int(start) - 1 if start and start.isdigit() else 0])
        elif tag == "li":
            self._flush()
            if self.lists and self.lists[-1][0]:
                self.lists[-1][1] += 1
                self.ordinal = self.lists[-1][1]
        elif re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self.heading = int(tag[1])
        elif tag == "br":
            self._flush()
        elif tag in BLOCK:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in BOLD:
            (self.cell if self.cell is not None else self.buf).append("**")
            return
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(_tidy("".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None and self.table is not None:
            if any(self.row):
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self._emit_table(self.table)
            self.table = None
        elif self.cell is not None:
            if _cell_break(tag):
                self.cell.append(" ")
            return
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
        elif tag == "li":
            self._flush()
        elif re.fullmatch(r"h[1-6]", tag):
            self._flush()
            self.heading = 0
        elif tag in BLOCK:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        (self.cell if self.cell is not None else self.buf).append(data.replace("*", LITERAL_STAR))

    def _emit_table(self, rows: list[list[str]]) -> None:
        width = max(len(r) for r in rows)
        self.blocks.append({"table": [r + [""] * (width - len(r)) for r in rows]})


def _cell_break(tag: str) -> bool:
    """A tag whose start or end separates text inside a table cell."""
    return tag in BLOCK or tag in ("li", "ul", "ol") or bool(re.fullmatch(r"h[1-6]", tag))


def _tidy(text: str) -> str:
    """Collapse whitespace; keep each bold run tight to its words and drop empty or touching runs."""
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\*\*(\s*)(.*?)(\s*)\*\*", lambda m: f"{m[1]}**{m[2]}**{m[3]}" if m[2].strip() else m[1] + m[3], text)
    return re.sub(r" {2,}", " ", text.replace("****", "")).strip()


def _blocks(html_text: str, cls: str) -> list[tuple[int, int]]:
    """Spans of top-level `<div class="{cls}">` blocks, matched by balanced div tags; one never closed runs to the
    end of the text, as a browser closes it."""
    spans, start = [], 0
    opener = f'<div class="{cls}">'
    while (i := html_text.find(opener, start)) != -1:
        depth, j = 0, len(html_text)
        for m in re.finditer(r"<div\b|</div>", html_text[i:]):
            depth += 1 if m.group(0) != "</div>" else -1
            if depth == 0:
                j = i + m.end()
                break
        spans.append((i, j))
        start = j
    return spans


def inline_toggles(html_text: str) -> str:
    """Put each expandable block back under the link that toggles it, as the help site's script does.

    The article payload keeps expandable content in `<div class="subc">` blocks after the main text;
    each starts with `<a class="ck-anchor" id="X">` and is opened by a link to `#X`, whatever other attributes
    the link has and wherever they stand. A block may hold the link that opens another, in either order; one whose
    link is nowhere left in the text stays at the end, so no content is lost. Commented-out markup never renders, so
    it is dropped first: a block or link inside a comment is not one.
    """
    html_text = re.sub(r"<!--.*?-->", "", html_text, flags=re.S)
    link = lambda anchor: r'<a\s(?:[^>]*\s)?href="#' + re.escape(anchor) + r'"[^>]*>.*?</a>'  # noqa: E731
    blocks: dict[str, str] = {}
    keep: list[str] = []
    last = 0
    for i, j in _blocks(html_text, "subc"):
        block = html_text[i:j]
        m = re.search(r'<a class="ck-anchor" id="([^"]+)"', block)
        if m and re.search(link(m.group(1)), html_text[:i] + html_text[j:], flags=re.S):
            blocks[m.group(1)] = block
            keep.append(html_text[last:i])
            last = j
    keep.append(html_text[last:])
    out = "".join(keep)
    placed = True
    while blocks and placed:
        placed = False
        for anchor, block in list(blocks.items()):
            out, n = re.subn(link(anchor), lambda m, block=block: m.group(0) + block, out, count=1, flags=re.S)
            if n:
                placed = True
                del blocks[anchor]
    return out + "".join(blocks.values())


def _strong(text: str) -> tuple[str, list[list[int]]]:
    """Split `**bold**` runs out of rendered text: (plain text, [[start, end], ...] of the bold runs)."""
    plain, spans, pos = [], [], 0
    for i, part in enumerate(text.split("**")):
        if i % 2 and part:
            spans.append([pos, pos + len(part)])
        plain.append(part)
        pos += len(part)
    return "".join(plain), spans


def _structure(block: dict) -> dict:
    """A rendered block in capture form: plain text, with bold kept as character ranges in `strong`."""
    if "table" in block:
        rows, strong = [], []
        for r, row in enumerate(block["table"]):
            cells = []
            for c, cell in enumerate(row):
                plain, spans = _strong(html.unescape(cell))
                cells.append(plain.replace(LITERAL_STAR, "*"))
                strong += [[r, c, *span] for span in spans]
            rows.append(cells)
        return {"table": rows, **({"strong": strong} if strong else {})}
    key = "heading" if "heading" in block else "item" if "item" in block else "text"
    plain, spans = _strong(html.unescape(block[key]))
    out = {key: plain.replace(LITERAL_STAR, "*"), **{k: v for k, v in block.items() if k not in (key,)}}
    return {**out, **({"strong": spans} if spans else {})}


def _bare(block: dict) -> str:
    return " ".join(" ".join(r) for r in block["table"]) if "table" in block else next(iter(block.values())).replace("**", "").strip()


def blocks_of_html(fragment: str) -> list[dict]:
    """The blocks of an HTML fragment as served, with none of an article's title or help-portal chrome handling."""
    p = _Renderer()
    p.feed(fragment)
    p._flush()
    return [_structure(b) for b in p.blocks]


def render(article_html: str) -> tuple[str, list[dict]]:
    """Return (title, blocks) for one article's HTML: one block per heading, paragraph, list item or table."""
    p = _Renderer()
    p.feed(inline_toggles(article_html))
    p._flush()
    out: list[dict] = []
    for block in p.blocks:
        if "table" not in block and STOP.match(_bare(block)):
            break
        if "table" not in block and CHROME.match(_bare(block)):
            continue
        out.append(block)
    # The first heading that is not the product banner is the article title.
    heading = next((b for b in out if "heading" in b and "(ZIA)" not in b["heading"] and "(ZPA)" not in b["heading"]), None)
    title = heading["heading"] if heading else ""
    if heading:
        out = out[out.index(heading) + 1:]
    return html.unescape(title).replace(LITERAL_STAR, "*"), [_structure(b) for b in out]


def text_of(blocks: list[dict]) -> str:
    """The capture's anchoring text: the one fixed serialization of its blocks that quotes match against.

    A heading is `#` x level, a list item is indented two spaces per depth and starts `- ` (or `3. `
    for the third item of an ordered list), a table is
    one `| a | b |` row per line with a `|---|` rule after its first row, and a code block is its text as
    is; bold is not marked. The
    validator rebuilds the same text in JavaScript (`captureText` in kb-lib.mjs); a test pins the two.
    """
    lines: list[str] = []
    for b in blocks:
        if "heading" in b:
            lines.append("#" * b["level"] + " " + b["heading"])
        elif "item" in b:
            marker = f'{b["number"]}. ' if "number" in b else "- "
            lines.append("  " * b["depth"] + marker + b["item"])
        elif "code" in b:
            lines.append(b["code"])
        elif "table" in b:
            row = lambda cells: "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"  # noqa: E731
            lines.append(row(b["table"][0]))
            lines.append("|" + "---|" * len(b["table"][0]))
            lines.extend(row(r) for r in b["table"][1:])
        else:
            lines.append(b["text"])
    return "\n".join(lines).strip() + "\n"


HELP = ROOT / "vendor" / "zscaler-help"
API = "https://help.zscaler.com/zapi/fetch-data"
# A check fetches this many pages at a time, unless HELP_CAPTURE_WORKERS names another positive number. One at a time,
# a full check of every capture outgrew the weekly refresh job's time limit; a few at once stay gentle on the site.
WORKERS = 4
# The older Markdown capture header, read only by `migrate`.
MD_HEADER = re.compile(
    r"\A# (?P<title>.*)\n\n\*\*Source:\*\* (?P<url>\S+)\n\*\*Captured:\*\* (?P<date>\S+)[^\n]*\n"
    r"(?:\*\*Revision:\*\* node (?P<nid>\d+), revision (?P<rev>\d+)\n)?\n---\n\n")


class Unavailable(SystemExit):
    """The page exists but cannot be read now (the site answers 403 while an article is under maintenance)."""


# A server error, a rate limit or a dropped connection is retried after these pauses (seconds); one that
# persists makes the page Unavailable, so a check reports it and goes on to the next page.
RETRY_PAUSES = (2, 8)


def _get(url: str) -> object:
    """GET one JSON document, retrying transient failures."""
    req = urllib.request.Request(url, headers={"User-Agent": "zscaler-skill help_capture.py"})
    for pause in (*RETRY_PAUSES, None):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise
            err: OSError = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            err = e
        if pause is None:
            raise Unavailable(f"unreachable after {len(RETRY_PAUSES) + 1} tries ({err}): {url}")
        time.sleep(pause)


def _payload(url: str) -> dict:
    parsed = urllib.parse.urlparse(url)
    if parsed.netloc != "help.zscaler.com":
        raise SystemExit(f"not a help.zscaler.com page: {url}")
    query = urllib.parse.urlencode({"url_alias": parsed.path, "view_type": "full", "cloud": "false",
                                    "domain": "zscaler", "language": "en", "_format": "json"})
    return _get(f"{API}?{query}")["data"]



def _last_modified(url: str | None) -> str | None:
    """The date a vendor file was last published, from its HTTP Last-Modified header (one HEAD request)."""
    if not url:
        return None
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "zscaler-skill help_capture.py"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            stamp = resp.headers.get("Last-Modified")
    except OSError:
        return None
    return email.utils.parsedate_to_datetime(stamp).date().isoformat() if stamp else None


def _articles(items: list[dict] | None) -> list[dict]:
    return [{k: a[k] for k in ("nid", "title", "url", "view_type") if k in a} for a in items or []]


def _categories(items: list[dict] | None) -> list[dict]:
    """An index's categories with their articles; a category's subcategories (`children`) nest the same way."""
    out = []
    for c in items or []:
        cat = {"title": c["title"], "articles": _articles(c.get("articles"))}
        if c.get("children"):
            cat["children"] = _categories(c["children"])
        out.append(cat)
    return out


def page(url: str) -> dict:
    """One help page, classified by what the site serves for it.

    `help-article`: an article (title, content HTML, node and revision IDs). `help-api-spec`: a legacy API
    reference page, whose content is a Swagger file (`file_url`). `help-index`: a product's documentation
    index (categories and their articles). Raises Unavailable for a page under maintenance (403) and
    SystemExit for anything else that is not there.
    """
    if urllib.parse.urlparse(url).netloc == "automate.zscaler.com":
        from automate_pages import page as automate_page

        return automate_page(url)
    if urllib.parse.urlparse(url).netloc == "www.zscaler.com":
        from zscaler_pages import page as zscaler_page

        return zscaler_page(url)
    data = _payload(url)
    info, body = data.get("info") or {}, data.get("body") or {}
    current = f"https://help.zscaler.com{info['url']}" if info.get("url") else url
    if info.get("status") == 403:
        raise Unavailable(f"unavailable (403, under maintenance): {current}")
    if info.get("status") not in (200, 301):
        raise SystemExit(f"no page at {url} ({info.get('status')})")
    base = {"url": current, "moved": current != url, "title": html.unescape(body.get("title", ""))}
    view = info.get("view_type")
    if view == "swagger_article" and body.get("file_url"):
        return {**base, "kind": "help-api-spec", "nid": str(body["nid"]), "rev": str(body["revision_id"]),
                "file_url": body["file_url"], "spec": _get(body["file_url"]),
                "updated": _last_modified(body["file_url"]), "updated_basis": "file-last-modified"}
    if view == "documentation":
        return {**base, "kind": "help-index", "categories": _categories(body.get("categories")),
                "articles": _articles(body.get("articles"))}
    if not body.get("content"):
        raise SystemExit(f"no article at {url}")
    notes = _release_notes_html(body.get("release_notes")) if view == "release_notes" else ""
    # A release-notes page's entries change without its revision, so their hash is part of what it is.
    entries = {"entries": hashlib.sha256(notes.encode("utf-8")).hexdigest()[:16]} if notes else {}
    # The site renders a PDF of each article when it is published; its Last-Modified is the article's date.
    return {**base, "kind": "help-article", "nid": str(body["nid"]), "rev": str(body["revision_id"]), **entries,
            "html": f"<article><h3>{html.escape(body['title'])}</h3>{body['content']}{notes}</article>",
            "updated": _last_modified(body.get("pdf_url")), "updated_basis": "pdf-last-modified"}


def _release_notes_html(notes: dict | None) -> str:
    """A release-notes page's entries, which the site sends beside the article rather than in its content.

    The payload carries the entries for its default cloud (`selected_category`): for each deployment date,
    groups such as Feature Available and Limited Availability, each a list of titled entries with HTML
    descriptions. Feature releases send them under `feature`, component releases (App Connector, Client
    Connector, ZDX module versions) under `release`. They render as a date heading, a group heading (with its
    version when the title does not already name it), and each entry's title and description, in the
    payload's order (newest date first).
    """
    out = []
    for day in (notes or {}).get("entries", {}).values():
        out.append(f"<h4>{html.escape(day['title'])}</h4>")
        # Every dict on a day is a set of groups (`feature`, `release`); `title` and `rn_version` are not.
        for kinds in (v for v in day.values() if isinstance(v, dict)):
            for groups in kinds.values():
                for g in groups:
                    title, version = g.get("title", ""), g.get("version", "")
                    label = title if version in title else f"{title} {version}"
                    out.append(f"<h5>{html.escape(label)}</h5>")
                    for e in g.get("entries") or []:
                        out.append(f"<h6>{html.escape(e['title'])}</h6>{e.get('description') or ''}")
    return "".join(out)


def _cache_file(nid: str, rev: str, entries: str | None = None) -> Path | None:
    """Where an article revision's HTML (with its release-notes entries) is kept when HELP_CAPTURE_HTML_CACHE names
    a directory (outside the repo)."""
    root = os.environ.get("HELP_CAPTURE_HTML_CACHE")
    return Path(root) / f"{nid}-{rev}{f'-{entries}' if entries else ''}.html" if root else None


def fetch(url: str) -> dict:
    """An article page (see page); anything else is an error here."""
    pg = page(url)
    cached = pg.get("kind") == "help-article" and _cache_file(pg["nid"], pg["rev"], pg.get("entries"))
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(pg["html"], encoding="utf-8")
    if pg["kind"] != "help-article":
        raise SystemExit(f"not an article ({pg['kind']}): {url}")
    return pg


def document(title: str, url: str, blocks: list[dict], nid: str, rev: str, date: str | None = None,
             entries: str | None = None) -> dict:
    """An article capture: provenance, then the article as blocks (see text_of for how quotes anchor)."""
    return {
        "schema_version": 1,
        "kind": "help-article",
        "title": title,
        "source": {"url": url, "node": str(nid), "revision": str(rev), **({"entries": entries} if entries else {})},
        "captured_at": date or datetime.date.today().isoformat(),
        "blocks": blocks,
    }


def material(pg: dict, date: str | None = None) -> dict:
    """When the vendor last changed the material: their own date where the site gives one, else the day this
    content was first seen (`first-seen`), which is as precise as how often captures are checked."""
    if pg.get("updated"):
        return {"updated": pg["updated"], "updated_basis": pg["updated_basis"]}
    return {"updated": date or datetime.date.today().isoformat(), "updated_basis": "first-seen"}


def build(pg: dict, date: str | None = None) -> dict:
    """The capture file for a page of any kind."""
    doc = _build(pg, date)
    doc["source"] = {**doc["source"], **material(pg, date)}
    return doc


def _build(pg: dict, date: str | None = None) -> dict:
    if pg["kind"] == "help-article":
        title, blocks = render(pg["html"])
        return document(title, pg["url"], blocks, pg["nid"], pg["rev"], date, pg.get("entries"))
    if pg["kind"] in ("automate-doc", "zscaler-page"):
        # The revision is a content hash (the page chunk's hashed file name, or the hash of a www.zscaler.com
        # page's text): it changes exactly when the page does.
        return {"schema_version": 1, "kind": pg["kind"], "title": pg["title"],
                "source": {"url": pg["url"], "revision": pg["rev"]},
                "captured_at": date or datetime.date.today().isoformat(), "blocks": pg["blocks"]}
    head = {"schema_version": 1, "kind": pg["kind"], "title": pg["title"]}
    when = {"captured_at": date or datetime.date.today().isoformat()}
    if pg["kind"] == "help-api-spec":
        # Cite a spec by keyed JSON pointer into `spec`, as API facts are cited elsewhere.
        src = {"url": pg["url"], "node": pg["nid"], "revision": pg["rev"], "file_url": pg["file_url"]}
        return {**head, "source": src, **when, "spec": pg["spec"]}
    return {**head, "source": {"url": pg["url"]}, **when, "categories": pg["categories"], "articles": pg["articles"]}


def content(doc: dict) -> str:
    """What a capture says, for comparing two captures of the same page and for diffs."""
    if doc["kind"] in ("help-article", "automate-doc", "zscaler-page"):
        return text_of(doc["blocks"])
    body = doc["spec"] if doc["kind"] == "help-api-spec" else {"categories": doc["categories"], "articles": doc["articles"]}
    return json.dumps(body, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


KINDS = ("help-article", "help-api-spec", "help-index", "automate-doc", "zscaler-page")


def write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    if _index is not None:
        src = doc.get("source") or {}
        for key in ([f"node:{src['node']}"] if src.get("node") else []) + [src.get("url"), *src.get("aliases", [])]:
            if key:
                _index[key] = path


def read(path: Path) -> dict | None:
    """A capture made by this tool, or None for any other file."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("kind") in KINDS else None


def with_aliases(doc: dict, *urls: str) -> dict:
    """The capture with `urls` recorded as other addresses of its page (links that redirect to it), so a link to
    an old address counts as captured (scripts/capture-queue.mjs). The page's own URL is never its alias."""
    src = doc["source"]
    aliases = sorted({u for u in [*src.get("aliases", []), *urls] if u and u != src["url"]})
    doc["source"] = {k: v for k, v in src.items() if k != "aliases"} | ({"aliases": aliases} if aliases else {})
    return doc


_index: dict[str, Path] | None = None


def _identities() -> dict[str, Path]:
    """Every committed capture by node ID (`node:<id>`) and by URL, its own and its aliases, read from disk now."""
    out: dict[str, Path] = {}
    for path in sorted(HELP.glob("*.json")):
        src = ((read(path) or {}).get("source")) or {}
        for key in ([f"node:{src['node']}"] if src.get("node") else []) + [src.get("url"), *src.get("aliases", [])]:
            if key:
                out.setdefault(key, path)
    return out


def _capture_index() -> dict[str, Path]:
    """_identities, built once per run and kept current by write()."""
    global _index
    if _index is None:
        _index = _identities()
    return _index


def captured(pg: dict) -> Path | None:
    """The committed capture of this page, matched by node ID or by URL (its own or an alias)."""
    index = _capture_index()
    return index.get(f"node:{pg['nid']}") if pg.get("nid") and f"node:{pg['nid']}" in index else index.get(pg["url"])


def capture(url: str, name: str | None) -> Path:
    name = name or url.rstrip("/").rsplit("/", 1)[-1] + ".json"
    if not re.fullmatch(r"[\w.-]+\.json", name):
        raise SystemExit(f"capture name must be a plain file name ending in .json: {name}")
    pg = page(url)
    # A link to an old address of a page already captured adds the address, not a second capture.
    existing = captured(pg)
    if existing:
        doc = read(existing)
        if url not in [doc["source"]["url"], *doc["source"].get("aliases", [])]:
            write(existing, with_aliases(doc, url))
            print(f"already captured as {existing.name} ({pg['url']}); recorded {url} as its alias", file=sys.stderr)
        return existing
    out = HELP / name
    if out.exists():
        raise SystemExit(f"exists: {out}; use `check --replace {name}` to update it")
    doc = with_aliases(build(pg), url)
    # The site has served one page's text at another's address; a capture of that would cite the wrong page.
    final = {p.name: d for p in sorted(HELP.glob("*.json")) if (d := read(p))}
    other = foreign_text(doc, name, doc.get("title"), final, {}, _same_text())
    if other:
        raise SystemExit(f"not captured: the page fetched for {url} has the text of {other}, a different page")
    write(out, doc)
    return out


def absorb(name: str, into: str) -> None:
    """Fold capture `name` into `into`, the capture of the same page: `name`'s URL and aliases become `into`'s
    aliases, and `name` is deleted. Its citations move with `node scripts/kb.mjs move-source`, which calls this."""
    a, b = read(HELP / name), read(HELP / into)
    if not a or not b or name == into:
        raise SystemExit(f"absorb needs two different help_capture.py captures: {name}, {into}")
    write(HELP / into, with_aliases(b, a["source"]["url"], *a["source"].get("aliases", [])))
    (HELP / name).unlink()


def alias(urls: list[str]) -> int:
    """For each URL: record it as an alias of the capture of its page when there is one, else report it as new.
    Captures nothing, so a capture queue can be cleared of old addresses before any capture work."""
    new = 0
    for url in urls:
        try:
            pg = page(url)
        except (Unavailable, SystemExit) as e:
            print(f"skip  {url}: {e}")
            continue
        existing = captured(pg)
        if existing:
            doc = read(existing)
            if url not in [doc["source"]["url"], *doc["source"].get("aliases", [])]:
                write(existing, with_aliases(doc, url))
            print(f"alias {url} -> {existing.name}")
        else:
            new += 1
            print(f"new   {url}" + (f" (now {pg['url']})" if pg["url"] != url else ""))
    return new


def changes(old: str, new: str) -> dict:
    """Which lines of the new anchoring text changed (1-based), what was removed, and a unified diff.

    A deletion marks the lines on either side of where it was, so a quote next to removed text is found.
    """
    a, b = old.splitlines(), new.splitlines()
    changed: set[int] = set()
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            changed.update(range(j1 + 1, j2 + 1))
        if tag in ("replace", "delete"):
            removed.extend(a[i1:i2])
        if tag == "delete":
            changed.update(k for k in (j1, j1 + 1) if 1 <= k <= len(b))
    diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "committed", "live", n=1))
    return {"changed_lines": sorted(changed), "removed": removed, "diff": diff}


def _workers() -> int:
    """HELP_CAPTURE_WORKERS, or WORKERS when it is unset or not a positive whole number."""
    try:
        n = int(os.environ.get("HELP_CAPTURE_WORKERS") or WORKERS)
    except ValueError:
        return WORKERS
    return n if n >= 1 else WORKERS


def _pages(urls: list[str]):
    """page() for each URL, in the order given. A page that is unavailable or gone yields its Unavailable or
    SystemExit; any other failure is raised when its turn comes, and the pages not yet fetched are dropped.

    Help-site pages are fetched _workers() at a time, a few pages per worker ahead of the one being handled, so a
    long check holds only those in memory. Automate and www.zscaler.com pages are fetched one at a time when their
    turn comes: their fetchers keep state that is not safe across threads (a site map, and the spacing between
    requests that www.zscaler.com's rate limit needs), and they are few.
    """
    def one(url: str) -> dict | SystemExit:
        try:
            return page(url)
        except SystemExit as e:
            return e

    workers = _workers()
    pool = ThreadPoolExecutor(max_workers=workers)
    ahead: dict[int, object] = {}
    queued = 0
    try:
        for i, url in enumerate(urls):
            while queued < len(urls) and queued < i + 4 * workers:
                if urllib.parse.urlparse(urls[queued]).netloc == "help.zscaler.com":
                    ahead[queued] = pool.submit(one, urls[queued])
                queued += 1
            yield ahead.pop(i).result() if i in ahead else one(url)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


PROGRESS_EVERY = 250


# A page shorter than this can share its text with another by chance (a stub, an index of one link).
FOREIGN_MIN = 200


def _same_text() -> set[frozenset[str]]:
    """The pairs of captures static-captures.json lists under `same_text`: the vendor's own pages, one repeating the
    other, which the gate lets share their text."""
    register = HELP.parent.parent / "references" / "_meta" / "static-captures.json"
    entries = json.loads(register.read_text()).get("same_text", []) if register.exists() else []
    return {frozenset(e["files"]) for e in entries}


def foreign_text(fresh: dict, name: str, title: str | None, final: dict, titles: dict,
                 allowed: set[frozenset[str]] | None = None) -> str | None:
    """The other capture whose text a freshly fetched page has, though it is another page; None when it has none.

    The help site has served one page's text at another's address (refresh #360's GCP autoscaling capture held the AWS
    page's text under the GCP title). The vendor's own copies of one page under two products share a title, so the
    page is another one when its title differs from this page's `title` as it was captured before; the fetched
    title can be the other page's too. A pair in `allowed` (_same_text) is the vendor's own repetition, not this.
    `final` is every capture as the run would leave it, by file name: the ones
    on disk, with every page the run fetched in place of its capture, so two drifted pages that now share their text
    find each other, and both are held. Each is known by `titles`, its title as captured before, since a page served
    another's text can carry that page's title too.
    """
    text = content(fresh)
    if len(text) < FOREIGN_MIN:
        return None
    for other, doc in final.items():
        known = titles.get(other, doc.get("title"))
        if other != name and known != title and content(doc) == text and frozenset((name, other)) not in (allowed or set()):
            return f"{other} ({known})"
    return None


def owner(pg: dict, path: Path, ids: dict[str, Path]) -> Path | None:
    """The other capture whose page a fetched page is, by node ID or by its URL now (its own or an alias), in `ids`
    (_identities); None when it is this capture's own page. A page renamed to an address another capture already
    has is that capture's page."""
    keys = ([f"node:{pg['nid']}"] if pg.get("nid") else []) + [pg["url"]]
    return next((ids[k] for k in keys if k in ids and ids[k] != path), None)


def check(names: list[str], replace: bool, as_json: bool = False, force: bool = False) -> int:
    """Refetch each capture; return how many drifted.

    An article or API page whose revision ID is unchanged is unchanged, so one request decides; an index
    has no revision, so its article list is compared. A page under maintenance is reported as unavailable
    and a missing page as gone; neither is drift. A full check also tries every static capture registered as
    unavailable and reports one that serves again as `returned` (counted, since it wants a recapture). With
    `as_json`, print one JSON report instead of text:
    {"pages": [{file, status, from?, to?, changed_lines?, removed?, diff?, message?}]}, the input of
    scripts/kb-drift.mjs. A page that is now another capture's page (its address redirects there, or it has that
    capture's node ID) is reported as `same-page`, naming the other, and not rewritten: its citations move there
    (`kb.mjs move-source`). With `force`, a named capture is refetched and compared even at an unchanged revision.
    With `replace`, the moved captures are rewritten only after every page was checked, so
    a run that fails part way leaves every capture as it was and the next run reports the same drift. Pages are
    fetched several at a time (see _pages) and handled in file order; with `as_json`, progress goes to stderr every
    PROGRESS_EVERY captures, so a long check shows in a job log.
    """
    drifted = 0
    report: list[dict] = []
    rewrites: list[tuple[Path, dict]] = []
    say = (lambda *_: None) if as_json else print
    docs = []
    fetched: dict[str, tuple[dict, dict, str | None]] = {}  # each drifted page: its report entry, the fetch, its old title
    ids = _identities()
    for path in [HELP / n for n in names] or sorted(HELP.glob("*.json")):
        doc = read(path)
        if doc:
            docs.append((path, doc))
        elif names:
            say(f"skip {path.name}: not a help_capture.py capture")
    progress = (lambda n: print(f"help_capture check: {n} of {len(docs)} captures, {drifted} drifted",
                                file=sys.stderr, flush=True)) if as_json else (lambda n: None)
    for n, ((path, doc), pg) in enumerate(zip(docs, _pages([d["source"]["url"] for _, d in docs]), strict=True)):
        if n and n % PROGRESS_EVERY == 0:
            progress(n)
        src = doc["source"]
        if isinstance(pg, Unavailable):
            say(f"UNAVAILABLE {path.name}: {pg}")
            report.append({"file": path.name, "status": "unavailable", "message": str(pg)})
            continue
        if isinstance(pg, SystemExit):
            say(f"GONE  {path.name}: {pg}")
            report.append({"file": path.name, "status": "gone", "message": str(pg)})
            continue
        other = owner(pg, path, ids)
        if other:
            drifted += 1
            # The lines of that page that differ from this capture: where the citations that move there may change.
            moved_lines = changes(content(doc), content(build(pg)))["changed_lines"]
            report.append({"file": path.name, "status": "same-page", "other": other.name, "changed_lines": moved_lines,
                           "message": f"its page is now {other.name}'s ({pg['url']}): node scripts/kb.mjs move-source {path.name} {other.name}"})
            say(f"SAME  {path.name}: {report[-1]['message']}")
            continue
        same_rev = ("revision" in src and pg.get("rev") == src["revision"] and pg.get("entries") == src.get("entries")
                    and pg.get("file_url", src.get("file_url")) == src.get("file_url"))
        if same_rev and not force:
            say(f"ok    {path.name} (revision {src['revision']})")
            continue
        # A page that moved keeps its old address as an alias, and every recorded alias stays.
        fresh = with_aliases(build(pg, doc["captured_at"]), src["url"], *src.get("aliases", []))
        # Identities as the run will leave them: a later capture whose page moved to the same new page is same-page.
        for key in ([f"node:{pg['nid']}"] if pg.get("nid") else []) + [pg["url"]]:
            ids.setdefault(key, path)
        revs = {"from": src.get("revision"), "to": pg.get("rev")} if "revision" in src else {}
        if content(fresh) == content(doc):
            # Same content: the material did not change, whatever the vendor's file dates say now.
            fresh["source"] = {**fresh["source"], **{k: src[k] for k in ("updated", "updated_basis") if k in src}}
            if fresh["source"]["url"] != src["url"]:
                # Same content at a new address: evidence that points at the URL is what changed.
                drifted += 1
                report.append({"file": path.name, "status": "moved", "changed_lines": [],
                               "message": f"moved: {src['url']} -> {fresh['source']['url']}"})
                say(f"MOVED {path.name}: {src['url']} -> {fresh['source']['url']}")
            else:
                say(f"ok    {path.name}" + (f" (revision {revs['from']} -> {revs['to']}, content unchanged)" if revs else ""))
            if replace and fresh != doc:
                rewrites.append((path, fresh))
            continue
        drifted += 1
        delta = changes(content(doc), content(fresh))
        report.append({"file": path.name, "status": "drift", **revs, **delta})
        say(f"DRIFT {path.name}" + (f" (revision {revs['from']} -> {revs['to']})" if revs else ""))
        if not as_json:
            sys.stdout.write(delta["diff"])
        fresh = with_aliases(build(pg), src["url"], *src.get("aliases", []))
        fetched[path.name] = (report[-1], fresh, doc.get("title"))
        if replace:
            rewrites.append((path, fresh))
    if docs:
        progress(len(docs))
    # A page the site would not serve when it was captured another way waits in the static-captures register
    # as `unavailable`; a full check tries it again, so its return is reported rather than remembered.
    for name, entry in ({} if names else _unavailable()).items():
        try:
            page(entry["url"])
        except SystemExit:
            continue
        drifted += 1
        report.append({"file": name, "status": "returned", "message": f"serves again: help_capture.py recapture {name}"})
        say(f"BACK  {name}: {entry['url']} serves again; recapture it")
    # A drifted page that now has another capture's text was served the wrong page: it is kept as it was. Every
    # capture is compared, named in this run or not, as the run would leave it, and every page is settled before
    # any rewrite is dropped.
    if fetched:
        final = {path.name: doc for path, doc in docs}
        if names:
            final.update({p.name: d for p in sorted(HELP.glob("*.json")) if p.name not in final and (d := read(p))})
        titles = {name: doc.get("title") for name, doc in final.items()}
        final.update({path.name: doc for path, doc in rewrites})
        final.update({name: fresh for name, (_, fresh, _) in fetched.items()})
        allowed = _same_text()
        suspect = {name: other for name, (_, fresh, title) in fetched.items() if (other := foreign_text(fresh, name, title, final, titles, allowed))}
        for name, other in suspect.items():
            entry = fetched[name][0]
            entry.update(status="suspect", message=f"the page fetched for it has the text of {other}, a different page; the capture is kept as it was")
            say(f"SUSPECT {name}: {entry['message']}")
        rewrites = [(path, doc) for path, doc in rewrites if path.name not in suspect]
    for path, fresh in rewrites:
        write(path, fresh)
        say(f"replaced {path.name}")
    if as_json:
        print(json.dumps({"pages": report}, indent=2, ensure_ascii=False))
    return drifted


def _unavailable() -> dict[str, dict]:
    """The static captures listed as unavailable, with the address to try, from the register beside HELP."""
    register = HELP.parent.parent / "references" / "_meta" / "static-captures.json"
    files = json.loads(register.read_text()).get("files", {}) if register.exists() else {}
    return {n: e for n, e in sorted(files.items()) if e.get("class") == "unavailable" and e.get("url")}


def rerender(names: list[str]) -> int:
    """Apply a renderer change: re-render captures whose article is still at the captured revision.

    The revision ID is the vendor's: an unchanged revision is unchanged content, so any difference here
    comes from this tool. A capture whose revision moved is vendor drift and is left for `check`, so the
    two kinds of change never land together. Returns how many captures were left for `check`.
    """
    moved = 0
    files = [HELP / n for n in names] or sorted(HELP.glob("*.json"))
    for path in files:
        doc = read(path)
        if not doc or doc["kind"] != "help-article":
            continue
        src = doc["source"]
        # A revision's HTML never changes, so a cached copy of the captured revision re-renders offline.
        cached = _cache_file(src["node"], src["revision"], src.get("entries")) if "node" in src else None
        if cached and cached.exists():
            art = {"rev": src["revision"], "entries": src.get("entries"), "html": cached.read_text(encoding="utf-8")}
        else:
            art = fetch(src["url"])
        if art["rev"] != src["revision"]:
            moved += 1
            print(f"DRIFT {path.name} (revision {src['revision']} -> {art['rev']}): vendor change, run `check`")
            continue
        if art.get("entries") != src.get("entries"):
            moved += 1
            print(f"DRIFT {path.name} (release-notes entries changed): vendor change, run `check`")
            continue
        _, blocks = render(art["html"])
        if blocks == doc["blocks"]:
            continue
        old, new = text_of(doc["blocks"]), text_of(blocks)
        print(f"RENDER {path.name}" + ("" if old != new else " (structure only, same text)"))
        sys.stdout.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "before", "after", n=0))
        write(path, {**doc, "blocks": blocks})
    return moved


def recapture(names: list[str]) -> int:
    """Replace older-format captures (other tools, hand-edited) with canonical JSON captures."""
    failed = 0
    for name in names:
        path = HELP / name
        m = re.search(r"https://(?:help|automate|www)\.zscaler\.com/[^\s)*\"'<>]+", path.read_text()[:800])
        if not m:
            print(f"skip  {name}: no help, automate or www.zscaler.com source in its header"); failed += 1; continue
        try:
            pg = page(m.group(0))
        except SystemExit as e:
            print(f"skip  {name}: {e}"); failed += 1; continue
        out = path.with_suffix(".json")
        write(out, build(pg))
        if out != path:
            path.unlink()
        print(f"done  {name} -> {out.name} ({pg['kind']})" + (f" (moved to {pg['url']})" if pg.get("moved") else ""))
    return failed


def _parse_md_body(body: str) -> list[dict]:
    """Blocks from an older Markdown capture body (the inverse of the old line rendering)."""
    raw: list[dict] = []
    rows: list[list[str]] = []
    for line in body.rstrip("\n").split("\n"):
        if line.startswith("|"):
            if not re.fullmatch(r"\|(?:---\|)+", line):
                cells = re.split(r"(?<!\\)\|", line.strip()[1:-1])
                rows.append([c.strip().replace("\\|", "|") for c in cells])
            continue
        if rows:
            raw.append({"table": rows}); rows = []
        if m := re.match(r"(#{1,6}) (.*)", line):
            raw.append({"heading": m[2], "level": len(m[1])})
        elif m := re.match(r"((?:  )*)- (.*)", line):
            raw.append({"item": m[2], "depth": len(m[1]) // 2})
        else:
            raw.append({"text": line})
    if rows:
        raw.append({"table": rows})
    # Markdown bodies are already unescaped; _structure unescapes again, so escape `&` back first.
    return [_structure(_escape(b)) for b in raw]


def _escape(block: dict) -> dict:
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    if "table" in block:
        return {"table": [[esc(c) for c in r] for r in block["table"]]}
    return {k: esc(v) if isinstance(v, str) else v for k, v in block.items()}


def migrate(names: list[str]) -> int:
    """Convert Markdown captures made by this tool to JSON captures, proving each loses nothing.

    The live article is used when it is still at the captured revision (exact block structure); else the
    Markdown body is parsed. Either way the JSON's anchoring text must equal the Markdown body with bold
    unmarked, or the file is left alone and reported.
    """
    failed = 0
    files = [HELP / n for n in names] or sorted(HELP.glob("*.md"))
    for path in files:
        text = path.read_text()
        m = MD_HEADER.match(text)
        if not m or not m["rev"]:
            if names:
                print(f"skip  {path.name}: not a help_capture.py Markdown capture")
            continue
        expected = text[m.end():].replace("**", "").strip() + "\n"
        blocks, how = None, "parsed"
        try:
            art = fetch(m["url"])
            if art["rev"] == m["rev"]:
                _, live = render(art["html"])
                if text_of(live) == expected:
                    blocks, how = live, "live"
        except (SystemExit, OSError) as e:  # offline or moved: fall back to parsing
            how = f"parsed ({e})"
        if blocks is None:
            blocks = _parse_md_body(text[m.end():])
        if text_of(blocks) != expected:
            print(f"FAIL  {path.name}: anchoring text differs from the Markdown body"); failed += 1; continue
        write(path.with_suffix(".json"), document(m["title"], m["url"], blocks, m["nid"], m["rev"], m["date"]))
        path.unlink()
        print(f"done  {path.name} ({how})")
    return failed


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "render":
        t, b = render(Path(args[1]).read_text())
        print(json.dumps({"title": t, "blocks": b}, indent=2, ensure_ascii=False))
    elif len(args) == 2 and args[0] == "text":
        sys.stdout.write(text_of(json.loads(Path(args[1]).read_text())["blocks"]))
    elif args[:1] == ["capture"] and len(args) in (2, 3):
        print(capture(args[1], args[2] if len(args) == 3 else None))
    elif args[:1] == ["absorb"] and len(args) == 3:
        absorb(args[1], args[2])
    elif args[:1] == ["alias"] and len(args) > 1:
        print(f"{alias(args[1:])} new")
    elif args[:1] == ["recapture"] and len(args) > 1:
        sys.exit(1 if recapture(args[1:]) else 0)
    elif args[:1] == ["rerender"]:
        sys.exit(1 if rerender(args[1:]) else 0)
    elif args[:1] == ["migrate"]:
        sys.exit(1 if migrate(args[1:]) else 0)
    elif args[:1] == ["check"]:
        replace, as_json, force = "--replace" in args, "--json" in args, "--force" in args
        names = [a for a in args[1:] if a not in ("--replace", "--json", "--force")]
        if force and not names:
            sys.exit("check --force needs the captures to refetch: a full refetch of every page is not a check")
        sys.exit(1 if check(names, replace, as_json, force) and not replace else 0)
    else:
        sys.exit(__doc__)
