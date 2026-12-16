#!/usr/bin/env python3
"""Extract compiled Docusaurus OpenAPI operation blobs from automate.zscaler.com.

This is the production static-contract capturer for the structured Automate API
reference. The deployed Docusaurus site does not serve the aggregate
openapispecs/*.json inputs, but each generated operation chunk carries a
compressed frontMatter.api object. This script rebuilds per-product operation JSON
from those blobs and compares it with the committed contract snapshot so a refresh
cannot silently lose fields or operations.

Default working output is outside the repo:
  /tmp/zscaler-automate-blob-proof/
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import csv
import datetime as dt
import errno
import hashlib
import http.client
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import Counter, defaultdict


BASE_URL = "https://automate.zscaler.com/"
DEFAULT_EXISTING = pathlib.Path("vendor/zscaler-api-specs/automate-zscaler")
DEFAULT_OUT = pathlib.Path("/tmp/zscaler-automate-blob-proof")
USER_AGENT = "Mozilla/5.0"
RETRY_STATUSES = {429, 500, 502, 503, 504}
RETRY_ERRNOS = {
    code
    for name in (
        "ECONNABORTED",
        "ECONNREFUSED",
        "ECONNRESET",
        "EHOSTDOWN",
        "EHOSTUNREACH",
        "ENETDOWN",
        "ENETRESET",
        "ENETUNREACH",
        "EPIPE",
        "ETIMEDOUT",
    )
    if (code := getattr(errno, name, None)) is not None
}

# The site's HTML is minified: since 2026-12-03 its attribute values come without quotes (src=/assets/js/main.1.js).
SCRIPT_RE = re.compile(r"""<script\b[^>]*?\ssrc=(?:"([^"]+)"|'([^']+)'|([^\s"'>]+))""", re.IGNORECASE)
API_MDX_RE = re.compile(
    r'"@site/docs/api-reference-and-guides/api-reference/'
    r'(?P<product>[^/]+)/(?P<rest>[^"]+)\.api\.mdx",'
    r'(?P<module>\d+(?:e\d+)?)\]'
)
ROUTE_ENTRY_START_RE = re.compile(
    r'(?P<key>(?:"[^"]+"|[A-Za-z0-9_$]+)):\[\(\)=>'
)
LOADER_BIND_RE = re.compile(
    r'\.then\((?P<runtime>[A-Za-z_$][A-Za-z0-9_$]*)\.bind\('
    r'(?P=runtime),(?P<module>\d+(?:e\d+)?)\)\)$'
)
API_BLOB_RE = re.compile(r'api:"([A-Za-z0-9+/=]+)"')
MODULE_KEY_RE = re.compile(r"\d+(?:e\d+)?")
WEBPACK_PUSH_RECEIVER_RE = re.compile(
    r"\((?P<left_root>globalThis|self|window)\."
    r"(?P<name>webpackChunk[A-Za-z0-9_$]*)\s*=\s*"
    r"(?P<right_root>globalThis|self|window)\.(?P=name)\s*\|\|\s*\[\]\)"
)
PRODUCT_PATH_PREFIXES = {
    "aiguard": ["/v1"],
    "bi": ["/bi"],
    "easm": ["/easm/easm-ui/v1"],
    "zia": ["/zia/api/v1"],
    "zpa": ["/zpa"],
    "zcloudconnector": ["/ztw/api/v1"],
    "zcc": ["/zcc"],
    "zcell": ["/zcell/config"],
    "zdx": ["/zdx"],
    "zid": ["/ziam/admin/api/v1"],
}
OPENAPI_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def webpack_int(raw: str) -> int:
    return int(float(raw))


def number_forms(value: str) -> str:
    """A regex for every way a minifier writes the whole number `value`: 489000 as 489e3, 14419999 as 0xdc081f."""
    number = webpack_int(value)
    digits = str(number)
    zeros = len(digits) - len(digits.rstrip("0")) if number else 0
    forms = [digits, hex(number)]
    forms += [f"{digits[:-n]}e{n}" for n in range(1, zeros + 1)]
    return "(?:" + "|".join(forms) + ")"


def retryable_os_error(exc: OSError) -> bool:
    return (
        isinstance(exc, (ConnectionError, TimeoutError, http.client.RemoteDisconnected))
        or exc.errno in RETRY_ERRNOS
    )


def same_origin_https_url(raw_url: str, *, context: str) -> str:
    """Resolve a site URL and reject scheme or origin changes.

    The capture only needs public static assets owned by automate.zscaler.com.
    Failing closed here prevents a compromised index or redirect from turning
    the capture into an arbitrary cross-origin fetcher.
    """
    resolved = urllib.parse.urljoin(BASE_URL, raw_url)
    expected = urllib.parse.urlsplit(BASE_URL)
    actual = urllib.parse.urlsplit(resolved)
    try:
        expected_port = expected.port or 443
        actual_port = actual.port or 443
    except ValueError as exc:
        raise RuntimeError(f"invalid {context} URL {resolved!r}: {exc}") from exc
    if (
        actual.scheme.lower() != "https"
        or actual.username is not None
        or actual.password is not None
        or actual.hostname is None
        or actual.hostname.lower() != (expected.hostname or "").lower()
        or actual_port != expected_port
    ):
        raise RuntimeError(
            f"refusing {context} URL outside {expected.scheme}://{expected.netloc}: "
            f"{resolved}"
        )
    return resolved


class SameOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects before urllib issues a request to their destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url = same_origin_https_url(newurl, context="redirect destination")
        return super().redirect_request(req, fp, code, msg, headers, safe_url)


def open_same_origin(request: urllib.request.Request, *, timeout: int):
    opener = urllib.request.build_opener(SameOriginRedirectHandler())
    return opener.open(request, timeout=timeout)


def fetch_bytes(url: str, retries: int = 3) -> bytes:
    request_url = same_origin_https_url(url, context="request")
    req = urllib.request.Request(request_url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(retries + 1):
        try:
            with open_same_origin(req, timeout=60) as response:
                geturl = getattr(response, "geturl", None)
                final_url = geturl() if callable(geturl) else request_url
                same_origin_https_url(final_url, context="redirect destination")
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in RETRY_STATUSES or attempt == retries:
                raise
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt == retries:
                raise
        except OSError as exc:
            last_error = exc
            if not retryable_os_error(exc) or attempt == retries:
                raise
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"fetch failed for {url}: {last_error}")


def fetch_text(url: str) -> str:
    return fetch_bytes(url).decode("utf-8", "replace")


def site_scripts(index_html: str) -> list[str]:
    srcs = [next(g for g in m.groups() if g) for m in SCRIPT_RE.finditer(index_html)]
    return [same_origin_https_url(src, context="script") for src in srcs if src.endswith(".js")]


def prepare_generated_output_dirs(out_dir: pathlib.Path) -> tuple[pathlib.Path, ...]:
    """Create generated output directories, refusing to mix capture runs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    generated_dirs = tuple(out_dir / name for name in ("reconstructed", "raw-blobs", "sheets"))
    stale = []
    for directory in generated_dirs:
        if directory.exists():
            stale.extend(sorted(str(path) for path in directory.iterdir()))
        else:
            directory.mkdir()
    if stale:
        preview = ", ".join(stale[:5])
        if len(stale) > 5:
            preview += f", ... ({len(stale)} entries total)"
        raise RuntimeError(
            "capture output directories are not empty; use a fresh --out-dir "
            f"to prevent cross-run publication: {preview}"
        )
    return generated_dirs


def chunk_maps(runtime_js: str) -> tuple[dict[int, str], dict[int, str]]:
    m = re.search(
        r'\b[A-Za-z_$][A-Za-z0-9_$]*\.u=(?P<parameter>[A-Za-z_$][A-Za-z0-9_$]*)=>"assets/js/"\+'
        r'\(\(?(?P<prefix_map>\{.*?\})\)?\[(?P=parameter)\]\|\|(?P=parameter)\)\+'
        r'"\."\+\(?(?P<hash_map>\{.*?\})\)?\[(?P=parameter)\]\+"\.js"',
        runtime_js,
        re.DOTALL,
    )
    if not m:
        raise RuntimeError("could not parse webpack chunk filename maps")

    def parse_obj(raw: str) -> dict[int, str]:
        return {webpack_int(k): v for k, v in re.findall(r'(\d+(?:e\d+)?):"([^"]+)"', raw)}

    return parse_obj(m.group("prefix_map")), parse_obj(m.group("hash_map"))


def chunk_url(chunk_id: int, prefix_map: dict[int, str], hash_map: dict[int, str]) -> str:
    prefix = prefix_map.get(chunk_id, str(chunk_id))
    suffix = hash_map.get(chunk_id)
    if not suffix:
        raise RuntimeError(f"missing lazy-chunk hash for {chunk_id}")
    return urllib.parse.urljoin(BASE_URL, f"assets/js/{prefix}.{suffix}.js")


def api_routes(main_js: str) -> list[dict[str, object]]:
    entry_starts = list(ROUTE_ENTRY_START_RE.finditer(main_js))
    entry_index = 0
    owner = None
    routes = []
    for m in API_MDX_RE.finditer(main_js):
        while entry_index < len(entry_starts) and entry_starts[entry_index].start() < m.start():
            owner = entry_starts[entry_index]
            entry_index += 1
        if owner is None:
            continue

        # The route entry is the nearest preceding webpack route-array start.
        # Slice only its loader expression so chunks from an earlier route can
        # never be inherited by this API operation.
        loader_with_separator = main_js[owner.end():m.start()]
        if not loader_with_separator.endswith(","):
            continue
        loader = loader_with_separator[:-1]
        binding = LOADER_BIND_RE.search(loader)
        module_token = m.group("module")
        if not binding or webpack_int(binding.group("module")) != webpack_int(module_token):
            continue
        runtime = binding.group("runtime")
        chunks = [
            webpack_int(chunk.group("chunk"))
            for chunk in re.finditer(
                rf"{re.escape(runtime)}\.e\(\"?(?P<chunk>\d+(?:e\d+)?)\"?\)",
                loader,
            )
        ]
        if not chunks:
            continue
        product = m.group("product")
        rest = m.group("rest")
        group, _, slug = rest.partition("/")
        op = f"{product}/{rest}"
        routes.append(
            {
                "operation": op,
                "product": product,
                "group": group,
                "slug": slug,
                "module": webpack_int(module_token),
                "module_token": module_token,
                "chunks": chunks,
                "source_url": urllib.parse.urljoin(
                    BASE_URL,
                    f"docs/api-reference-and-guides/api-reference/{op}",
                ),
            }
        )
    return sorted(routes, key=lambda r: str(r["operation"]))


def api_mdx_operations(main_js: str) -> list[str]:
    return sorted(f"{m.group('product')}/{m.group('rest')}" for m in API_MDX_RE.finditer(main_js))


def verify_route_completeness(main_js: str, routes: list[dict[str, object]]) -> dict[str, object]:
    """Hard guard against silent route under-counting when Docusaurus/webpack
    changes shape. This is independent from the owning-entry matcher: it
    scans every API MDX tail and compares that operation set to api_routes()."""
    candidate_operations = api_mdx_operations(main_js)
    route_operations = [str(route["operation"]) for route in routes]
    candidate_counts = Counter(candidate_operations)
    route_counts = Counter(route_operations)
    duplicate_candidates = sorted(
        operation for operation, count in candidate_counts.items() if count > 1
    )
    duplicate_routes = sorted(
        operation for operation, count in route_counts.items() if count > 1
    )
    candidates = set(candidate_operations)
    matched = set(route_operations)
    missing = sorted(candidates - matched)
    extra = sorted(matched - candidates)
    return {
        "api_mdx_operations": len(candidate_operations),
        "api_mdx_unique_operations": len(candidates),
        "matched_routes": len(matched),
        "matched_route_entries": len(route_operations),
        "duplicate_api_mdx_operations": duplicate_candidates,
        "duplicate_routes": duplicate_routes,
        "missing_routes": missing,
        "extra_routes": extra,
    }


def require_complete_routes(route_completeness: dict[str, object]) -> None:
    blocking_keys = (
        "missing_routes",
        "extra_routes",
        "duplicate_api_mdx_operations",
        "duplicate_routes",
    )
    if any(route_completeness.get(key) for key in blocking_keys):
        raise RuntimeError(
            "API route discovery mismatch: "
            f"{len(route_completeness['missing_routes'])} missing, "
            f"{len(route_completeness['extra_routes'])} extra, "
            f"{len(route_completeness['duplicate_api_mdx_operations'])} duplicate candidates, "
            f"{len(route_completeness['duplicate_routes'])} duplicate routes"
        )


def _skip_js_string(js: str, start: int, end: int) -> tuple[int, bool]:
    quote = js[start]
    escaped = False
    i = start + 1
    while i < end:
        ch = js[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == quote:
            return i + 1, True
        i += 1
    return end, False


def _skip_js_comment(js: str, start: int, end: int) -> int:
    if js.startswith("//", start):
        newline = js.find("\n", start + 2, end)
        return end if newline < 0 else newline + 1
    if js.startswith("/*", start):
        close = js.find("*/", start + 2, end)
        return end if close < 0 else close + 2
    return start


def _skip_js_trivia(js: str, start: int, end: int) -> int:
    i = start
    while i < end:
        if js[i].isspace():
            i += 1
            continue
        next_i = _skip_js_comment(js, i, end)
        if next_i != i:
            i = next_i
            continue
        break
    return i


def _balanced_delimited_end(
    js: str,
    start: int,
    end: int,
    opening: str,
    closing: str,
) -> int | None:
    if start >= end or js[start] != opening:
        return None
    depth = 1
    i = start + 1
    while i < end:
        next_i = _skip_js_comment(js, i, end)
        if next_i != i:
            i = next_i
            continue
        if js[i] in ("'", '"', "`"):
            i, closed = _skip_js_string(js, i, end)
            if not closed:
                return None
            continue
        if js[i] == opening:
            depth += 1
        elif js[i] == closing:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _value_end(js: str, start: int, end: int) -> int | None:
    """Find a module value's top-level comma without parsing JavaScript."""
    i = start
    paren = brace = bracket = 0
    while i < end:
        next_i = _skip_js_comment(js, i, end)
        if next_i != i:
            i = next_i
            continue
        if js[i] in ("'", '"', "`"):
            i, closed = _skip_js_string(js, i, end)
            if not closed:
                return None
            continue
        ch = js[i]
        if ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
            if paren < 0:
                return None
        elif ch == "{":
            brace += 1
        elif ch == "}":
            brace -= 1
            if brace < 0:
                return None
        elif ch == "[":
            bracket += 1
        elif ch == "]":
            bracket -= 1
            if bracket < 0:
                return None
        elif ch == "," and paren == 0 and brace == 0 and bracket == 0:
            return i
        i += 1
    if paren or brace or bracket:
        return None
    return end


def _push_module_map_start(js: str, start: int, end: int) -> int | None:
    """Return the direct module-map object in a known webpack push envelope."""
    i = _skip_js_trivia(js, start, end)
    if i >= end or js[i] != "[":
        return None
    array_depth = 1
    paren = brace = 0
    i += 1
    while i < end:
        next_i = _skip_js_comment(js, i, end)
        if next_i != i:
            i = next_i
            continue
        if js[i] in ("'", '"', "`"):
            i, closed = _skip_js_string(js, i, end)
            if not closed:
                return None
            continue
        ch = js[i]
        if ch == "[":
            array_depth += 1
        elif ch == "]":
            array_depth -= 1
            if array_depth == 0:
                return None
        elif ch == "(":
            paren += 1
        elif ch == ")":
            paren -= 1
            if paren < 0:
                return None
        elif ch == "{":
            brace += 1
        elif ch == "}":
            brace -= 1
            if brace < 0:
                return None
        elif ch == "," and array_depth == 1 and paren == 0 and brace == 0:
            module_start = _skip_js_trivia(js, i + 1, end)
            return module_start if module_start < end and js[module_start] == "{" else None
        i += 1
    return None


def _webpack_envelope_start(js: str, end: int) -> int | None:
    """Return the start of a file-level Webpack push after allowed directives."""
    i = _skip_js_trivia(js, 0, end)
    if i < end and js[i] in ("'", '"'):
        string_end, closed = _skip_js_string(js, i, end)
        if not closed or js[i + 1 : string_end - 1] != "use strict":
            return None
        i = _skip_js_trivia(js, string_end, end)
        if i < end and js[i] == ";":
            i = _skip_js_trivia(js, i + 1, end)
    return i


def _webpack_module_maps(js: str) -> list[tuple[int, int]]:
    """Find the known file-level Webpack module-map envelope only."""
    end = len(js)
    receiver_start = _webpack_envelope_start(js, end)
    if receiver_start is None or receiver_start >= end or js[receiver_start] != "(":
        return []
    receiver_end = _balanced_delimited_end(js, receiver_start, end, "(", ")")
    if receiver_end is None or not WEBPACK_PUSH_RECEIVER_RE.fullmatch(
        js[receiver_start : receiver_end + 1]
    ):
        return []
    push_dot = _skip_js_trivia(js, receiver_end + 1, end)
    if not js.startswith(".push", push_dot):
        return []
    open_paren = _skip_js_trivia(js, push_dot + len(".push"), end)
    if open_paren >= end or js[open_paren] != "(":
        return []
    module_start = _push_module_map_start(js, open_paren + 1, end)
    if module_start is None:
        return []
    module_end = _balanced_delimited_end(js, module_start, end, "{", "}")
    if module_end is None:
        return []
    close_array = _skip_js_trivia(js, module_end + 1, end)
    if close_array >= end or js[close_array] != "]":
        return []
    close_push = _skip_js_trivia(js, close_array + 1, end)
    if close_push >= end or js[close_push] != ")":
        return []
    trailing = _skip_js_trivia(js, close_push + 1, end)
    if trailing < end and js[trailing] == ";":
        trailing = _skip_js_trivia(js, trailing + 1, end)
    return [(module_start, module_end)] if trailing == end else []


def _module_entries(js: str, start: int, end: int) -> list[tuple[str, int, int]]:
    """Parse direct numeric entries from one known module-map span."""
    entries: list[tuple[str, int, int]] = []
    i = _skip_js_trivia(js, start, end)
    while i < end:
        match = MODULE_KEY_RE.match(js, i)
        if not match:
            return []
        token = match.group(0)
        delimiter = _skip_js_trivia(js, match.end(), end)
        if delimiter >= end or js[delimiter] not in (":", "("):
            return []
        value_start = delimiter if js[delimiter] == "(" else delimiter + 1
        value_end = _value_end(js, value_start, end)
        if value_end is None:
            return []
        entries.append((token, value_start, value_end))
        i = _skip_js_trivia(js, value_end, end)
        if i >= end:
            break
        if js[i] != ",":
            return []
        i = _skip_js_trivia(js, i + 1, end)
    return entries


def _target_module_slice(
    js: str,
    entries: list[tuple[str, int, int]],
    target: str,
) -> str | None:
    matches = [js[start:end] for token, start, end in entries if token == target]
    return matches[0] if len(matches) == 1 else None


def module_slice(js: str, module_id: int | str) -> str | None:
    target = str(module_id)
    structural_maps = _webpack_module_maps(js)
    structural_matches = []
    for map_start, map_end in structural_maps:
        entries = _module_entries(js, map_start + 1, map_end)
        if entries:
            match = _target_module_slice(js, entries, target)
            if match is not None:
                structural_matches.append(match)
    if structural_matches:
        return structural_matches[0] if len(structural_matches) == 1 else None
    if structural_maps:
        return None

    # Preserve only the existing unwrapped fixtures and exact object fragments.
    start = _skip_js_trivia(js, 0, len(js))
    if start < len(js) and js[start] == "{":
        object_end = _balanced_delimited_end(js, start, len(js), "{", "}")
        if object_end is not None and _skip_js_trivia(js, object_end + 1, len(js)) == len(js):
            entries = _module_entries(js, start + 1, object_end)
            return _target_module_slice(js, entries, target) if entries else None
    if start < len(js) and MODULE_KEY_RE.match(js, start):
        entries = _module_entries(js, start, len(js))
        return _target_module_slice(js, entries, target) if entries else None
    return None


def decode_api_blob(blob: str) -> dict[str, object]:
    raw = base64.b64decode(blob)
    return json.loads(zlib.decompress(raw).decode("utf-8"))


def operation_blob(
    route: dict[str, object],
    get_chunk: object,
    chunk_urls: dict[int, str],
) -> tuple[dict[str, object] | None, str | None, dict[str, object] | None]:
    module_id = int(route["module"])
    module_token = str(route.get("module_token") or module_id)
    route_chunks = [int(x) for x in route["chunks"]]

    # The MDX module is normally in the final lazy chunk. Search in reverse so a
    # full sweep fetches roughly one chunk per operation, not every prefetch chunk
    # named by the route entry.
    lazy_chunks = [chunk_id for chunk_id in reversed(route_chunks) if chunk_id in chunk_urls]
    for chunk_id in lazy_chunks:
        js = get_chunk(chunk_id)
        if not js:
            continue
        sliced = module_slice(js, module_token) or module_slice(js, module_id)
        if not sliced:
            continue
        blobs = API_BLOB_RE.findall(sliced)
        if len(blobs) == 1:
            return decode_api_blob(blobs[0]), None, {
                "module": module_id,
                "chunk_id": chunk_id,
                "chunk_url": chunk_urls[chunk_id],
                "api_blob_sha256": hashlib.sha256(blobs[0].encode("ascii")).hexdigest(),
            }
        if len(blobs) > 1:
            return None, f"ambiguous module api blobs: {len(blobs)}", None

    # Never fall back to a chunk-wide sole blob. A shared/prefetch chunk can
    # contain another route's API module; only the requested module proves
    # ownership of an operation blob.
    return None, f"no api blob found for module {module_token}", None


def normalize_enum(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    out: list[str] = []
    for item in value:
        text = str(item)
        if "|" in text and "," not in text:
            out.extend(part.strip() for part in text.split("|") if part.strip())
        else:
            out.append(text)
    return out


def schema_enum(schema: dict[str, object] | None) -> list[str] | None:
    if not isinstance(schema, dict):
        return None
    direct = normalize_enum(schema.get("enum"))
    if direct:
        return direct
    for key in ("allOf", "oneOf", "anyOf"):
        values = schema.get(key)
        if not isinstance(values, list):
            continue
        out: list[str] = []
        for sub in values:
            nested = schema_enum(sub if isinstance(sub, dict) else None)
            if nested:
                out.extend(nested)
        if out:
            return list(dict.fromkeys(out))
    items = schema.get("items")
    return schema_enum(items if isinstance(items, dict) else None)


def schema_type(schema: dict[str, object]) -> str | None:
    if not schema:
        return None
    typ = schema.get("type")
    fmt = schema.get("format")
    if typ == "integer" and fmt in {"int32", "int64"}:
        return str(fmt)
    if typ == "number" and fmt:
        return str(fmt)
    if typ:
        return str(typ)
    if normalize_enum(schema.get("enum")):
        return "string"
    for key in ("allOf", "oneOf", "anyOf"):
        values = schema.get(key)
        if isinstance(values, list):
            types = {sub_type for sub in values if isinstance(sub, dict) and (sub_type := schema_type(sub))}
            if len(types) == 1:
                return next(iter(types))
            if types:
                return "object" if "object" in types else sorted(types)[0]
    if "properties" in schema:
        return str(schema.get("title") or "object")
    if "items" in schema:
        return "array"
    if "$ref" in schema:
        return str(schema["$ref"]).split("/")[-1]
    return None


def top_name(path: str) -> str | None:
    name = path
    while name.startswith("[]."):
        name = name[3:]
    if name == "[]":
        return None
    name = name.replace("[]", "")
    name = name.split(".", 1)[0]
    return name or None


def content_schema(container: dict[str, object] | None) -> dict[str, object] | None:
    if not container:
        return None
    content = container.get("content")
    if not isinstance(content, dict):
        return None
    for preferred in ("application/json", "*/*"):
        entry = content.get(preferred)
        if isinstance(entry, dict) and isinstance(entry.get("schema"), dict):
            return entry["schema"]
    for entry in content.values():
        if isinstance(entry, dict) and isinstance(entry.get("schema"), dict):
            return entry["schema"]
    return None


def root_schema_summary(schema: dict[str, object] | None) -> dict[str, object] | None:
    if not isinstance(schema, dict):
        return None
    typ = schema_type(schema)
    enum = schema_enum(schema)
    if not typ and not enum:
        return None
    return {
        "type": typ,
        "enum": enum,
        "title": schema.get("title"),
        "description": schema.get("description"),
    }


def flatten_schema(
    schema: dict[str, object] | None,
    prefix: str = "",
    required_names: set[str] | None = None,
    seen: set[int] | None = None,
    parent_readonly: bool = False,
) -> list[dict[str, object]]:
    if not isinstance(schema, dict):
        return []
    if seen is None:
        seen = set()
    obj_id = id(schema)
    if obj_id in seen:
        return []
    seen.add(obj_id)

    fields: list[dict[str, object]] = []
    schema_readonly = parent_readonly or bool(schema.get("readOnly", False))
    # Composition in the compiled docs is already local to the containing field;
    # flatten branches at the same prefix so `auditor.allOf[0].id` becomes the
    # usable field path `auditor.id`.
    for key in ("allOf", "oneOf", "anyOf"):
        values = schema.get(key)
        if isinstance(values, list):
            for sub in values:
                fields.extend(flatten_schema(sub, prefix, set(), seen, schema_readonly))

    required = set(schema.get("required") or [])
    if required_names:
        required |= required_names

    props = schema.get("properties")
    if isinstance(props, dict):
        for name, prop in props.items():
            if not isinstance(prop, dict):
                continue
            path = f"{prefix}.{name}" if prefix else name
            item_schema = prop.get("items") if isinstance(prop.get("items"), dict) else {}
            field_readonly = schema_readonly or bool(prop.get("readOnly", False))
            fields.append(
                {
                    "name": path,
                    "top_name": top_name(path),
                    "type": schema_type(prop),
                    "required": name in required,
                    "readonly": field_readonly,
                    "enum": schema_enum(prop) or schema_enum(item_schema),
                    "description": prop.get("description"),
                    "title": prop.get("title"),
                }
            )
            fields.extend(flatten_schema(prop, path, set(prop.get("required") or []), seen, field_readonly))
            items = prop.get("items")
            if isinstance(items, dict):
                fields.extend(flatten_schema(items, path + "[]", set(items.get("required") or []), seen, field_readonly))

    items = schema.get("items")
    if isinstance(items, dict):
        fields.extend(flatten_schema(items, prefix + "[]" if prefix else "[]", set(items.get("required") or []), seen, schema_readonly))

    # De-duplicate by path while preserving stricter constraints observed later
    # in composed schemas.
    deduped = {}
    for field in fields:
        existing = deduped.get(field["name"])
        if existing is None:
            deduped[field["name"]] = field
            continue
        existing["required"] = bool(existing.get("required")) or bool(field.get("required"))
        existing["readonly"] = bool(existing.get("readonly")) or bool(field.get("readonly"))
        if not existing.get("enum") and field.get("enum"):
            existing["enum"] = field.get("enum")
        elif existing.get("enum") and field.get("enum") and existing.get("enum") != field.get("enum"):
            merged = sorted({str(value) for value in existing["enum"]} | {str(value) for value in field["enum"]})
            existing["enum"] = merged
    return [deduped[name] for name in sorted(deduped)]


def selected_success_responses(api: dict[str, object]) -> list[tuple[str, dict[str, object]]]:
    responses = api.get("responses")
    if not isinstance(responses, dict):
        return []
    success_items = [
        (code, response) for code, response in sorted(responses.items())
        if str(code).startswith("2") and isinstance(response, dict)
    ]
    # ZTW/ZCloudConnector currently emits many operation chunks with only a
    # `default` response, while the rendered docs showed the same schema as the
    # page response contract. Use default only when no explicit 2xx response
    # exists; never merge it into an operation that already has success schemas.
    if not success_items and isinstance(responses.get("default"), dict):
        success_items = [("default", responses["default"])]
    return [(str(code), response) for code, response in success_items]


def success_response_fields(api: dict[str, object]) -> list[dict[str, object]]:
    fields = {}
    for status, response in selected_success_responses(api):
        if not isinstance(response, dict):
            continue
        for field in flatten_schema(content_schema(response)):
            enriched = {**field, "response_status": str(status)}
            fields.setdefault(enriched["name"], enriched)
    return [fields[name] for name in sorted(fields)]


def response_root_summaries(api: dict[str, object]) -> list[dict[str, object]]:
    summaries = []
    for status, response in selected_success_responses(api):
        if not isinstance(response, dict):
            continue
        summary = root_schema_summary(content_schema(response))
        if summary:
            summaries.append({"status": str(status), **summary})
    return summaries


def response_sources(api: dict[str, object]) -> list[str]:
    return [str(status) for status, _ in selected_success_responses(api)]


def _schema_annotation_nodes(
    node: object,
    path: str,
    discriminators: list[dict[str, object]],
    titles: list[dict[str, object]],
) -> None:
    """Collect comparison-safe schema annotations with stable structural paths.

    The compiled blobs use OpenAPI discriminator ``mapping`` while the generated
    OpenAPI preserves inline mappings as ``x-zscaler-inline-mapping``. Normalize
    those equivalent shapes so the committed OpenAPI and a live blob can be
    compared without retaining the full private comparison payload in the
    normalized contracts.
    """
    if isinstance(node, list):
        for index, item in enumerate(node):
            _schema_annotation_nodes(item, f"{path}[{index}]", discriminators, titles)
        return
    if not isinstance(node, dict):
        return

    title = node.get("title")
    if isinstance(title, str):
        titles.append({"path": path, "title": title})

    discriminator = node.get("discriminator")
    if isinstance(discriminator, dict):
        mapping = discriminator.get("mapping")
        if not isinstance(mapping, dict):
            mapping = discriminator.get("x-zscaler-inline-mapping")
        mapping = mapping if isinstance(mapping, dict) else {}
        discriminators.append(
            {
                "path": path,
                "property_name": discriminator.get("propertyName"),
                "mapping_keys": sorted(str(key) for key in mapping),
            }
        )
        for key, value in sorted(mapping.items(), key=lambda item: str(item[0])):
            _schema_annotation_nodes(
                value,
                f"{path}.discriminator.mapping.{key}",
                discriminators,
                titles,
            )

    for key, value in node.items():
        if key == "discriminator":
            continue
        _schema_annotation_nodes(value, f"{path}.{key}", discriminators, titles)


def schema_comparison_metadata(api: dict[str, object]) -> dict[str, object]:
    """Return bounded schema annotations omitted by the flattened field view.

    Coverage intentionally follows the normalized contract: request bodies and
    selected success responses. Discriminator mapping keys and schema titles are
    publication metadata; changes in them do not prove backend availability.
    """
    discriminators: list[dict[str, object]] = []
    titles: list[dict[str, object]] = []
    request_body = api.get("requestBody")
    request_schema = content_schema(request_body if isinstance(request_body, dict) else None)
    if request_schema:
        _schema_annotation_nodes(request_schema, "request_body", discriminators, titles)
    for status, response in selected_success_responses(api):
        response_schema = content_schema(response)
        if response_schema:
            _schema_annotation_nodes(
                response_schema,
                f"response_schema[{status}]",
                discriminators,
                titles,
            )
    return {
        "discriminators": sorted(
            discriminators,
            key=lambda item: (str(item.get("path")), str(item.get("property_name"))),
        ),
        "titles": sorted(titles, key=lambda item: (str(item.get("path")), str(item.get("title")))),
    }


def product_comparison_metadata(info: object) -> dict[str, object]:
    if not isinstance(info, dict):
        return {}
    return {
        key: info[key]
        # The OpenAPI builder intentionally pins its generated version string;
        # compare only vendor-authored product metadata preserved end to end.
        for key in ("title",)
        if info.get(key) is not None
    }


def parameter_fields(api: dict[str, object], location: str) -> list[dict[str, object]]:
    params = api.get("parameters")
    if not isinstance(params, list):
        return []
    out = []
    for param in params:
        if not isinstance(param, dict) or param.get("in") != location:
            continue
        schema = param.get("schema") if isinstance(param.get("schema"), dict) else {}
        item_schema = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        out.append(
            {
                "name": param.get("name"),
                "type": schema_type(schema),
                "required": bool(param.get("required", False)),
                "readonly": False,
                "enum": schema_enum(schema) or schema_enum(item_schema),
                "description": param.get("description"),
            }
        )
    return sorted(out, key=lambda f: str(f.get("name")))


def normalize_operation(
    route: dict[str, object],
    api: dict[str, object],
    provenance: dict[str, object],
) -> dict[str, object]:
    request_schema = content_schema(api.get("requestBody") if isinstance(api.get("requestBody"), dict) else None)
    method = str(api.get("method") or "").upper() or None
    return {
        "operation": route["operation"],
        "source_url": route["source_url"],
        "operation_id": api.get("operationId"),
        "operation_summary": api.get("description"),
        "docusaurus": provenance,
        "method": method,
        "path": api.get("path"),
        "tags": api.get("tags") if isinstance(api.get("tags"), list) else [],
        "path_params": parameter_fields(api, "path"),
        "query_params": parameter_fields(api, "query"),
        "request_body": flatten_schema(request_schema),
        "response_schema": success_response_fields(api),
        "request_root": root_schema_summary(request_schema),
        "response_roots": response_root_summaries(api),
        "response_sources": response_sources(api),
        "response_statuses": sorted(str(k) for k in (api.get("responses") or {}).keys()),
        "has_json_request_example": api.get("jsonRequestBodyExample") is not None,
        "_schema_comparison": schema_comparison_metadata(api),
        "_product_comparison": product_comparison_metadata(api.get("info")),
    }


def load_existing(path: pathlib.Path) -> dict[str, dict[str, dict[str, object]]]:
    products = {}
    for file in sorted(path.glob("*-api-reference.json")):
        product = file.name.removesuffix("-api-reference.json")
        operations = json.loads(file.read_text(encoding="utf-8"))
        openapi_path = path / "openapi" / f"{product}.openapi.json"
        if not openapi_path.is_file():
            raise RuntimeError(f"missing comparison OpenAPI for {product}: {openapi_path}")
        spec = json.loads(openapi_path.read_text(encoding="utf-8"))
        operation_index = {}
        for path_item in (spec.get("paths") or {}).values():
            if not isinstance(path_item, dict):
                continue
            for method, operation in path_item.items():
                if str(method).lower() not in OPENAPI_METHODS or not isinstance(operation, dict):
                    continue
                operation_key = operation.get("x-zscaler-operation-key")
                if isinstance(operation_key, str):
                    if operation_key in operation_index:
                        raise RuntimeError(
                            f"duplicate x-zscaler-operation-key in {openapi_path}: {operation_key}"
                        )
                    operation_index[operation_key] = operation
        missing = sorted(set(operations) - set(operation_index))
        if missing:
            raise RuntimeError(
                f"{product}: {len(missing)} normalized operation(s) lack comparison OpenAPI metadata; "
                f"first={missing[0]}"
            )
        product_metadata = product_comparison_metadata(spec.get("info"))
        for operation_key, operation in operations.items():
            openapi_operation = operation_index[operation_key]
            operation["_schema_comparison"] = schema_comparison_metadata(openapi_operation)
            source_info = openapi_operation.get("x-zscaler-source-info")
            operation["_product_comparison"] = (
                product_comparison_metadata(source_info)
                if isinstance(source_info, dict)
                else product_metadata
            )
        products[product] = operations
    return products


def public_normalized_operations(
    operations: dict[str, dict[str, object]],
) -> dict[str, dict[str, object]]:
    """Strip ephemeral comparison metadata from committed normalized contracts."""
    return {
        operation_key: {
            key: value
            for key, value in operation.items()
            if not key.startswith("_")
        }
        for operation_key, operation in sorted(operations.items())
    }


def field_names(fields: list[dict[str, object]], top_level: bool = False) -> set[str]:
    names = set()
    for field in fields or []:
        name = str(field.get("name") or "")
        if not name:
            continue
        if top_level:
            name = top_name(name)
        if name:
            names.add(name)
    return names


def normalized_path(product: str, path: str | None, loose_params: bool = False) -> str:
    if not path:
        return ""
    normalized = re.sub(r":([A-Za-z0-9_]+)", r"{\1}", path)
    for prefix in PRODUCT_PATH_PREFIXES.get(product, []):
        if normalized == prefix or normalized.startswith(prefix + "/"):
            normalized = normalized[len(prefix):] or "/"
            break
    if loose_params:
        normalized = re.sub(r"\{[^/]+\}", "{}", normalized)
    return normalized


def op_signature(product: str, operation: dict[str, object], loose_params: bool = False) -> tuple[str, str]:
    return (
        str(operation.get("method") or "").upper(),
        normalized_path(product, operation.get("path"), loose_params=loose_params),
    )


SCHEMA_SECTIONS = ("path_params", "query_params", "request_body", "response_schema")
FIELD_COMPARE_KEYS = ("type", "required", "readonly", "enum", "response_status")


def match_operations(
    product: str,
    live: dict[str, dict[str, object]],
    old: dict[str, dict[str, object]],
) -> list[tuple[str, str | None, str | None]]:
    """Pair old/new operations without mistaking route-key churn for API churn."""
    pairs: list[tuple[str, str | None, str | None]] = []
    used_live: set[str] = set()
    used_old: set[str] = set()

    for key in sorted(set(live) & set(old)):
        pairs.append(("route-key", key, key))
        used_live.add(key)
        used_old.add(key)

    def add_signature_matches(strategy: str, *, loose_params: bool = False) -> None:
        live_by_sig: dict[tuple[str, str], list[str]] = defaultdict(list)
        old_by_sig: dict[tuple[str, str], list[str]] = defaultdict(list)
        for key, operation in live.items():
            if key not in used_live:
                live_by_sig[op_signature(product, operation, loose_params=loose_params)].append(key)
        for key, operation in old.items():
            if key not in used_old:
                old_by_sig[op_signature(product, operation, loose_params=loose_params)].append(key)
        for signature in sorted(set(live_by_sig) & set(old_by_sig)):
            for old_key, live_key in zip(
                sorted(old_by_sig[signature]), sorted(live_by_sig[signature]), strict=False
            ):
                if old_key in used_old or live_key in used_live:
                    continue
                pairs.append((strategy, old_key, live_key))
                used_old.add(old_key)
                used_live.add(live_key)

    add_signature_matches("method-path")
    add_signature_matches("loose-method-path", loose_params=True)

    for key in sorted(set(old) - used_old):
        pairs.append(("old-only", key, None))
    for key in sorted(set(live) - used_live):
        pairs.append(("new-only", None, key))
    return pairs


def _field_index(fields: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    return {
        str(field["name"]): field
        for field in fields or []
        if isinstance(field, dict) and field.get("name")
    }


def schema_section_delta(
    previous_fields: list[dict[str, object]],
    current_fields: list[dict[str, object]],
) -> dict[str, object]:
    previous = _field_index(previous_fields)
    current = _field_index(current_fields)
    changed = []
    for name in sorted(set(previous) & set(current)):
        changes = {
            key: {"old": previous[name].get(key), "new": current[name].get(key)}
            for key in FIELD_COMPARE_KEYS
            if previous[name].get(key) != current[name].get(key)
        }
        if changes:
            changed.append({"field": name, "changes": changes})
    return {
        "added": sorted(set(current) - set(previous)),
        "removed": sorted(set(previous) - set(current)),
        "changed": changed,
    }


def _annotation_index(items: object, *keys: str) -> dict[tuple[object, ...], dict[str, object]]:
    if not isinstance(items, list):
        return {}
    return {
        tuple(item.get(key) for key in keys): item
        for item in items
        if isinstance(item, dict)
    }


def schema_annotation_delta(previous: object, current: object) -> dict[str, object]:
    """Compare discriminator mappings and schema titles omitted by field flattening."""
    previous = previous if isinstance(previous, dict) else {}
    current = current if isinstance(current, dict) else {}
    old_discriminators = _annotation_index(previous.get("discriminators"), "path")
    new_discriminators = _annotation_index(current.get("discriminators"), "path")
    discriminator_changes = []
    for key in sorted(set(old_discriminators) | set(new_discriminators)):
        old = old_discriminators.get(key)
        new = new_discriminators.get(key)
        if old is None:
            discriminator_changes.append({"kind": "added", **new})
            continue
        if new is None:
            discriminator_changes.append({"kind": "removed", **old})
            continue
        old_keys = set(old.get("mapping_keys") or [])
        new_keys = set(new.get("mapping_keys") or [])
        property_change = None
        if old.get("property_name") != new.get("property_name"):
            property_change = {
                "old": old.get("property_name"),
                "new": new.get("property_name"),
            }
        added_keys = sorted(new_keys - old_keys)
        removed_keys = sorted(old_keys - new_keys)
        if property_change or added_keys or removed_keys:
            change = {
                "kind": "changed",
                "path": new.get("path"),
                "property_name": new.get("property_name"),
                "mapping_keys_added": added_keys,
                "mapping_keys_removed": removed_keys,
            }
            if property_change:
                change["property_name_change"] = property_change
            discriminator_changes.append(change)

    old_titles = _annotation_index(previous.get("titles"), "path")
    new_titles = _annotation_index(current.get("titles"), "path")
    title_changes = []
    for key in sorted(set(old_titles) | set(new_titles)):
        old = old_titles.get(key)
        new = new_titles.get(key)
        if old is None:
            title_changes.append({"kind": "added", **new})
        elif new is None:
            title_changes.append({"kind": "removed", **old})
        elif old.get("title") != new.get("title"):
            title_changes.append(
                {
                    "kind": "changed",
                    "path": new.get("path"),
                    "old": old.get("title"),
                    "new": new.get("title"),
                }
            )
    return {
        "discriminator_changes": discriminator_changes,
        "title_changes": title_changes,
    }


def has_schema_annotation_delta(delta: dict[str, object]) -> bool:
    return any(delta.get(key) for key in ("discriminator_changes", "title_changes"))


def product_comparison_delta(
    previous_operations: dict[str, dict[str, object]],
    current_operations: dict[str, dict[str, object]],
) -> dict[str, object]:
    def value_counts(
        operations: dict[str, dict[str, object]],
        key: str,
    ) -> Counter:
        values = Counter()
        for operation in operations.values():
            metadata = operation.get("_product_comparison")
            value = metadata.get(key) if isinstance(metadata, dict) else None
            if value is not None:
                values[str(value)] += 1
        return values

    changes = {}
    for key in ("title",):
        previous = value_counts(previous_operations, key)
        current = value_counts(current_operations, key)
        if not previous or not current or set(previous) == set(current):
            continue
        changes[key] = {
            "added": sorted(set(current) - set(previous)),
            "removed": sorted(set(previous) - set(current)),
            "retained": sorted(set(previous) & set(current)),
            "previous_counts": dict(sorted(previous.items())),
            "current_counts": dict(sorted(current.items())),
        }
    return changes


def operation_delta(
    product: str,
    strategy: str,
    old_key: str | None,
    live_key: str | None,
    old: dict[str, dict[str, object]],
    live: dict[str, dict[str, object]],
) -> dict[str, object]:
    previous = old.get(old_key or "", {})
    current = live.get(live_key or "", {})
    record: dict[str, object] = {
        "product": product,
        "kind": "added" if old_key is None else "removed" if live_key is None else "matched",
        "match_strategy": strategy,
        "old_operation": old_key,
        "new_operation": live_key,
        "old_method": previous.get("method"),
        "new_method": current.get("method"),
        "old_path": previous.get("path"),
        "new_path": current.get("path"),
        "old_source_url": previous.get("source_url"),
        "new_source_url": current.get("source_url"),
    }
    if old_key is None or live_key is None:
        record["change_types"] = [record["kind"]]
        record["sections"] = {}
        return record

    change_types = []
    if previous.get("method") != current.get("method") or previous.get("path") != current.get("path"):
        change_types.append("route")
    if old_key != live_key:
        change_types.append("route-key")

    sections = {}
    for section in SCHEMA_SECTIONS:
        delta = schema_section_delta(previous.get(section) or [], current.get(section) or [])
        if delta["added"] or delta["removed"] or delta["changed"]:
            sections[section] = delta
    annotation_delta = schema_annotation_delta(
        previous.get("_schema_comparison"),
        current.get("_schema_comparison"),
    )
    if has_schema_annotation_delta(annotation_delta):
        record["schema_annotations"] = annotation_delta
    if sections or has_schema_annotation_delta(annotation_delta):
        change_types.append("schema")
    record["change_types"] = change_types
    record["sections"] = sections
    return record


def compare_products(
    rebuilt: dict[str, dict[str, dict[str, object]]],
    existing: dict[str, dict[str, dict[str, object]]],
) -> dict[str, object]:
    products = {}
    totals = Counter()
    examples = []
    operation_deltas = []
    for product in sorted(set(rebuilt) | set(existing)):
        live = rebuilt.get(product, {})
        old = existing.get(product, {})
        common = sorted(set(live) & set(old))
        live_only = sorted(set(live) - set(old))
        old_only = sorted(set(old) - set(live))
        pairs = match_operations(product, live, old)
        live_sig = {op_signature(product, operation) for operation in live.values()}
        old_sig = {op_signature(product, operation) for operation in old.values()}
        live_loose_sig = {op_signature(product, operation, loose_params=True) for operation in live.values()}
        old_loose_sig = {op_signature(product, operation, loose_params=True) for operation in old.values()}
        product_metadata_changes = product_comparison_delta(old, live)
        summary = Counter(
            {
                "live_ops": len(live),
                "existing_ops": len(old),
                "route_key_common_ops": len(common),
                "path_signature_common_ops": len(live_sig & old_sig),
                "loose_path_signature_common_ops": len(live_loose_sig & old_loose_sig),
                "live_only_ops": len(live_only),
                "existing_only_ops": len(old_only),
                "live_only_path_signatures": len(live_sig - old_sig),
                "existing_only_path_signatures": len(old_sig - live_sig),
                "live_only_loose_path_signatures": len(live_loose_sig - old_loose_sig),
                "existing_only_loose_path_signatures": len(old_loose_sig - live_loose_sig),
                "matched_ops": sum(1 for _, old_key, live_key in pairs if old_key and live_key),
                "added_operations": sum(1 for _, old_key, live_key in pairs if old_key is None and live_key),
                "removed_operations": sum(1 for _, old_key, live_key in pairs if old_key and live_key is None),
                "product_metadata_changed": int(bool(product_metadata_changes)),
            }
        )
        product_deltas = []
        for strategy, old_key, live_key in pairs:
            delta = operation_delta(product, strategy, old_key, live_key, old, live)
            if delta["change_types"]:
                product_deltas.append(delta)
                operation_deltas.append(delta)
            if not old_key or not live_key:
                continue
            new = live[live_key]
            previous = old[old_key]
            if "route" in delta["change_types"]:
                summary["route_changed_operations"] += 1
            if "route-key" in delta["change_types"]:
                summary["route_key_changed_operations"] += 1
            if "schema" in delta["change_types"]:
                summary["schema_changed_operations"] += 1
            if delta.get("schema_annotations"):
                summary["schema_annotation_changed_operations"] += 1
            for section in SCHEMA_SECTIONS:
                old_names = field_names(previous.get(section) or [], top_level=True)
                new_top = field_names(new.get(section) or [], top_level=True)
                new_flat = field_names(new.get(section) or [], top_level=False)
                nested = {n for n in new_flat if "." in n or "[]" in n}
                summary[f"existing_{section}_top_fields"] += len(old_names)
                summary[f"blob_{section}_top_fields"] += len(new_top)
                summary[f"blob_{section}_flat_fields"] += len(new_flat)
                summary[f"blob_{section}_nested_fields"] += len(nested)
                summary[f"blob_{section}_new_top_vs_existing"] += len(new_top - old_names)
                summary[f"blob_{section}_missing_top_vs_existing"] += len(old_names - new_top)
                section_delta = delta.get("sections", {}).get(section, {})
                summary[f"{section}_fields_added"] += len(section_delta.get("added", []))
                summary[f"{section}_fields_removed"] += len(section_delta.get("removed", []))
                summary[f"{section}_fields_changed"] += len(section_delta.get("changed", []))
                if nested and len(examples) < 30:
                    old_ref_fields = [
                        {
                            "name": f.get("name"),
                            "type": f.get("type"),
                        }
                        for f in previous.get(section) or []
                        if isinstance(f.get("type"), str) and re.search(r"[A-Z][A-Za-z0-9_]*(?:\[\])?$", f["type"])
                    ]
                    examples.append(
                        {
                            "product": product,
                            "operation": live_key,
                            "section": section,
                            "nested_field_count": len(nested),
                            "sample_nested_fields": sorted(nested)[:20],
                            "rendered_text_object_refs": old_ref_fields[:20],
                        }
                    )
        products[product] = {
            **dict(summary),
            "live_only_sample": live_only[:20],
            "existing_only_sample": old_only[:20],
            "live_only_loose_path_sample": sorted(live_loose_sig - old_loose_sig)[:20],
            "existing_only_loose_path_sample": sorted(old_loose_sig - live_loose_sig)[:20],
            "added_operation_sample": [
                {"method": item.get("new_method"), "path": item.get("new_path"), "operation": item.get("new_operation")}
                for item in product_deltas if item["kind"] == "added"
            ][:20],
            "removed_operation_sample": [
                {"method": item.get("old_method"), "path": item.get("old_path"), "operation": item.get("old_operation")}
                for item in product_deltas if item["kind"] == "removed"
            ][:20],
            "product_metadata_changes": product_metadata_changes,
        }
        totals.update(summary)
    return {
        "totals": dict(totals),
        "products": products,
        "nested_examples": examples,
        "operation_deltas": operation_deltas,
    }


def publication_absences(
    published_products: set[str],
    existing: dict[str, dict[str, dict[str, object]]],
    existing_dir: pathlib.Path | None = None,
) -> list[dict[str, object]]:
    """Describe committed products absent from the current public route table.

    An absent product is retained as a last-known contract snapshot. Publication
    absence is not evidence that its backend endpoints were retired or are
    unavailable to entitled tenants.
    """
    absences = []
    for product in sorted(set(existing) - published_products):
        record = {
            "product": product,
            "status": "absent-from-current-public-route-table",
            "live_operations": 0,
            "retained_snapshot_operations": len(existing[product]),
            "retained_snapshot_paths": len(
                {
                    operation.get("path")
                    for operation in existing[product].values()
                    if operation.get("path")
                }
            ),
            "retention": "preserve-last-known-contract",
            "do_not_infer": (
                "Public route-table absence does not establish endpoint retirement "
                "or backend unavailability."
            ),
        }
        if existing_dir is not None:
            record["retained_artifacts"] = retained_artifact_metadata(existing_dir, product)
        absences.append(record)
    return absences


def file_sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized_contract_counts(path: pathlib.Path) -> tuple[int, int]:
    operations = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(operations, dict):
        raise RuntimeError(f"invalid normalized contract object: {path}")
    paths = {
        operation.get("path")
        for operation in operations.values()
        if isinstance(operation, dict) and operation.get("path")
    }
    return len(operations), len(paths)


def openapi_contract_counts(path: pathlib.Path) -> tuple[int, int]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    paths = spec.get("paths") if isinstance(spec, dict) else None
    if not isinstance(paths, dict):
        raise RuntimeError(f"invalid OpenAPI paths object: {path}")
    operations = sum(
        1
        for path_item in paths.values()
        if isinstance(path_item, dict)
        for method in path_item
        if str(method).lower() in OPENAPI_METHODS
    )
    return operations, len(paths)


def retained_artifact_metadata(existing_dir: pathlib.Path, product: str) -> dict[str, object]:
    contract_path = existing_dir / f"{product}-api-reference.json"
    openapi_path = existing_dir / "openapi" / f"{product}.openapi.json"
    missing = [str(path) for path in (contract_path, openapi_path) if not path.is_file()]
    if missing:
        raise RuntimeError(f"missing baseline retained artifact(s): {', '.join(missing)}")
    contract_counts = normalized_contract_counts(contract_path)
    openapi_counts = openapi_contract_counts(openapi_path)
    if contract_counts != openapi_counts:
        raise RuntimeError(
            f"baseline retained artifact count mismatch for {product}: "
            f"normalized={contract_counts}, openapi={openapi_counts}"
        )
    return {
        "normalized_contract": {
            "relative_path": f"{product}-api-reference.json",
            "sha256": file_sha256(contract_path),
            "operations": contract_counts[0],
            "paths": contract_counts[1],
        },
        "openapi": {
            "relative_path": f"openapi/{product}.openapi.json",
            "sha256": file_sha256(openapi_path),
            "operations": openapi_counts[0],
            "paths": openapi_counts[1],
        },
    }


def validate_retained_publication_absences(
    absences: list[dict[str, object]],
    retained_dir: pathlib.Path,
) -> None:
    for item in absences:
        product = str(item.get("product"))
        expected_operations = int(item.get("retained_snapshot_operations") or 0)
        expected_paths = int(item.get("retained_snapshot_paths") or 0)
        artifacts = item.get("retained_artifacts")
        if not isinstance(artifacts, dict):
            raise RuntimeError(f"{product}: retained baseline artifact metadata is missing")
        for kind, counter in (
            ("normalized_contract", normalized_contract_counts),
            ("openapi", openapi_contract_counts),
        ):
            metadata = artifacts.get(kind)
            if not isinstance(metadata, dict):
                raise RuntimeError(f"{product}: retained {kind} baseline metadata is missing")
            relative_path = metadata.get("relative_path")
            if not isinstance(relative_path, str):
                raise RuntimeError(f"{product}: retained {kind} relative path is missing")
            path = retained_dir / relative_path
            if not path.is_file():
                raise RuntimeError(f"{product}: retained artifact is missing: {path}")
            actual_counts = counter(path)
            recorded_counts = (int(metadata.get("operations") or 0), int(metadata.get("paths") or 0))
            if recorded_counts != (expected_operations, expected_paths):
                raise RuntimeError(
                    f"{product}: retained {kind} baseline count {recorded_counts} does not match "
                    f"absence count {(expected_operations, expected_paths)}"
                )
            if actual_counts != recorded_counts:
                raise RuntimeError(
                    f"{product}: retained {kind} current count {actual_counts} does not match "
                    f"baseline count {recorded_counts}"
                )
            expected_hash = metadata.get("sha256")
            actual_hash = file_sha256(path)
            if not isinstance(expected_hash, str) or actual_hash != expected_hash:
                raise RuntimeError(
                    f"{product}: retained {kind} SHA-256 does not match selected baseline"
                )


def csv_cell(value: object) -> object:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True)
    return value


def visible_removed_operations(
    deltas: list[dict[str, object]],
    absences: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Return true per-operation removals, excluding full publication absences."""
    absent_products = {str(item.get("product")) for item in absences}
    return [
        item
        for item in deltas
        if item.get("kind") == "removed" and str(item.get("product")) not in absent_products
    ]


def write_table(rows: list[dict[str, object]], path_prefix: pathlib.Path, fieldnames: list[str]) -> None:
    path_prefix.with_suffix(".json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    with path_prefix.with_suffix(".csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: csv_cell(row.get(name)) for name in fieldnames})


def operation_rows(rebuilt: dict[str, dict[str, dict[str, object]]]) -> list[dict[str, object]]:
    rows = []
    for product, ops in sorted(rebuilt.items()):
        for operation, op in sorted(ops.items()):
            parts = operation.split("/", 2)
            doc = op.get("docusaurus") if isinstance(op.get("docusaurus"), dict) else {}
            rows.append(
                {
                    "product": product,
                    "group": parts[1] if len(parts) > 1 else "",
                    "slug": parts[2] if len(parts) > 2 else "",
                    "operation": operation,
                    "method": op.get("method"),
                    "path": op.get("path"),
                    "operation_id": op.get("operation_id"),
                    "summary": op.get("operation_summary"),
                    "tags": op.get("tags"),
                    "source_url": op.get("source_url"),
                    "response_statuses": op.get("response_statuses"),
                    "response_sources": op.get("response_sources"),
                    "request_root": op.get("request_root"),
                    "response_roots": op.get("response_roots"),
                    "has_json_request_example": op.get("has_json_request_example"),
                    "docusaurus_module": doc.get("module"),
                    "docusaurus_chunk_id": doc.get("chunk_id"),
                    "docusaurus_chunk_url": doc.get("chunk_url"),
                    "api_blob_sha256": doc.get("api_blob_sha256"),
                    "module_match": doc.get("module_match", True),
                }
            )
    return rows


def root_field_row(
    product: str,
    op: dict[str, object],
    section: str,
    root: dict[str, object],
    response_status: str | None = None,
) -> dict[str, object]:
    doc = op.get("docusaurus") if isinstance(op.get("docusaurus"), dict) else {}
    return {
        "product": product,
        "operation": op.get("operation"),
        "method": op.get("method"),
        "path": op.get("path"),
        "source_url": op.get("source_url"),
        "section": section,
        "field_path": "$",
        "top_field": "$",
        "type": root.get("type"),
        "required": False,
        "readonly": False,
        "readonly_in_request_schema": False,
        "enum": root.get("enum"),
        "description": root.get("description"),
        "title": root.get("title"),
        "response_status": response_status,
        "is_root_schema": True,
        "api_blob_sha256": doc.get("api_blob_sha256"),
    }


def field_rows(rebuilt: dict[str, dict[str, dict[str, object]]]) -> list[dict[str, object]]:
    rows = []
    for product, ops in sorted(rebuilt.items()):
        for _, op in sorted(ops.items()):
            doc = op.get("docusaurus") if isinstance(op.get("docusaurus"), dict) else {}
            for section in ("path_params", "query_params", "request_body", "response_schema"):
                fields = op.get(section) if isinstance(op.get(section), list) else []
                for field in fields:
                    rows.append(
                        {
                            "product": product,
                            "operation": op.get("operation"),
                            "method": op.get("method"),
                            "path": op.get("path"),
                            "source_url": op.get("source_url"),
                            "section": section,
                            "field_path": field.get("name"),
                            "top_field": field.get("top_name") or top_name(str(field.get("name") or "")),
                            "type": field.get("type"),
                            "required": bool(field.get("required", False)),
                            "readonly": bool(field.get("readonly", False)),
                            "readonly_in_request_schema": section == "request_body" and bool(field.get("readonly", False)),
                            "enum": field.get("enum"),
                            "description": field.get("description"),
                            "title": field.get("title"),
                            "response_status": field.get("response_status") if section == "response_schema" else None,
                            "is_root_schema": False,
                            "api_blob_sha256": doc.get("api_blob_sha256"),
                        }
                    )
                if section == "request_body" and not fields and isinstance(op.get("request_root"), dict):
                    rows.append(root_field_row(product, op, section, op["request_root"]))
            response_counts = Counter(
                str(field.get("response_status"))
                for field in op.get("response_schema") or []
                if isinstance(field, dict) and field.get("response_status")
            )
            for root in op.get("response_roots") or []:
                if not isinstance(root, dict):
                    continue
                status = str(root.get("status") or "")
                if status and not response_counts.get(status):
                    rows.append(root_field_row(product, op, "response_schema", root, response_status=status))
    return rows


def pair_delta_rows(
    rebuilt: dict[str, dict[str, dict[str, object]]],
    existing: dict[str, dict[str, dict[str, object]]],
) -> list[dict[str, object]]:
    rows = []
    for product in sorted(set(rebuilt) | set(existing)):
        live = rebuilt.get(product, {})
        old = existing.get(product, {})

        for strategy, old_key, live_key in match_operations(product, live, old):
            previous = old.get(old_key or "", {})
            current = live.get(live_key or "", {})
            rows.append(
                {
                    "product": product,
                    "match_strategy": strategy,
                    "old_operation": old_key,
                    "new_operation": live_key,
                    "old_method": previous.get("method"),
                    "new_method": current.get("method"),
                    "old_path": previous.get("path"),
                    "new_path": current.get("path"),
                    "old_normalized_path": normalized_path(product, previous.get("path")),
                    "new_normalized_path": normalized_path(product, current.get("path")),
                    "old_source_url": previous.get("source_url"),
                    "new_source_url": current.get("source_url"),
                }
            )
    return rows


OPERATION_FIELDNAMES = [
    "product",
    "group",
    "slug",
    "operation",
    "method",
    "path",
    "operation_id",
    "summary",
    "tags",
    "source_url",
    "response_statuses",
    "response_sources",
    "request_root",
    "response_roots",
    "has_json_request_example",
    "docusaurus_module",
    "docusaurus_chunk_id",
    "docusaurus_chunk_url",
    "api_blob_sha256",
    "module_match",
]

FIELD_FIELDNAMES = [
    "product",
    "operation",
    "method",
    "path",
    "source_url",
    "section",
    "field_path",
    "top_field",
    "type",
    "required",
    "readonly",
    "readonly_in_request_schema",
    "enum",
    "description",
    "title",
    "response_status",
    "is_root_schema",
    "api_blob_sha256",
]

DELTA_FIELDNAMES = [
    "product",
    "match_strategy",
    "old_operation",
    "new_operation",
    "old_method",
    "new_method",
    "old_path",
    "new_path",
    "old_normalized_path",
    "new_normalized_path",
    "old_source_url",
    "new_source_url",
]


def change_radar_console_lines(comparison: dict[str, object]) -> list[str]:
    lines = []
    for product, stats in (comparison.get("products") or {}).items():
        signal = any(
            stats.get(key, 0)
            for key in (
                "added_operations",
                "removed_operations",
                "route_changed_operations",
                "route_key_changed_operations",
                "schema_changed_operations",
                "product_metadata_changed",
            )
        )
        if not signal:
            continue
        line = (
            f"{product}: ops +{stats.get('added_operations', 0)} "
            f"-{stats.get('removed_operations', 0)}; "
            f"routes Δ{stats.get('route_changed_operations', 0)}; "
            f"route-keys Δ{stats.get('route_key_changed_operations', 0)}; "
            f"schemas Δ{stats.get('schema_changed_operations', 0)}; "
            f"request fields +{stats.get('request_body_fields_added', 0)} "
            f"-{stats.get('request_body_fields_removed', 0)} "
            f"Δ{stats.get('request_body_fields_changed', 0)}; "
            f"response fields +{stats.get('response_schema_fields_added', 0)} "
            f"-{stats.get('response_schema_fields_removed', 0)} "
            f"Δ{stats.get('response_schema_fields_changed', 0)}"
        )
        if stats.get("schema_annotation_changed_operations"):
            line += f"; schema annotations Δ{stats['schema_annotation_changed_operations']}"
        if stats.get("product_metadata_changed"):
            line += f"; product metadata Δ{stats['product_metadata_changed']}"
        lines.append(line)
    return lines


def schema_annotation_markdown_parts(annotations: dict[str, object]) -> list[str]:
    discriminator_changes = annotations.get("discriminator_changes") or []
    title_changes = annotations.get("title_changes") or []
    parts = []
    if discriminator_changes:
        added = sorted({
            str(value)
            for change in discriminator_changes
            if isinstance(change, dict)
            for value in (change.get("mapping_keys_added") or [])
        })
        removed = sorted({
            str(value)
            for change in discriminator_changes
            if isinstance(change, dict)
            for value in (change.get("mapping_keys_removed") or [])
        })
        key_delta = ""
        if added:
            key_delta += " +" + ",+".join(added)
        if removed:
            key_delta += " -" + ",-".join(removed)
        parts.append(
            f"discriminator mappings{key_delta} across {len(discriminator_changes)} schema location(s)"
        )
    if title_changes:
        parts.append(f"schema titles Δ{len(title_changes)}")
    return parts


def product_metadata_markdown(key: str, change: dict[str, object]) -> str:
    added = list(change.get("added") or [])
    removed = list(change.get("removed") or [])
    retained = list(change.get("retained") or [])
    if len(added) == 1 and len(removed) == 1 and not retained:
        return f"`{key}`: `{removed[0]}` → `{added[0]}`"
    parts = []
    if added:
        parts.append("added " + ", ".join(f"`{value}`" for value in added))
    if removed:
        parts.append("removed " + ", ".join(f"`{value}`" for value in removed))
    if retained:
        parts.append("retained " + ", ".join(f"`{value}`" for value in retained))
    current_counts = change.get("current_counts") or {}
    if current_counts:
        distribution = ", ".join(
            f"`{value}`={count}"
            for value, count in current_counts.items()
        )
        parts.append(f"current operation distribution {distribution}")
    return f"`{key}` values: " + "; ".join(parts)


def write_markdown(report: dict[str, object], path: pathlib.Path) -> None:
    compare = report["comparison"]
    products = compare["products"]
    lines = [
        "# Automate Docusaurus Snapshot",
        "",
        f"Captured at: `{report['captured_at']}`",
        f"Main JS: `{report['main_js']}`",
        f"Runtime JS: `{report['runtime_js']}`",
        "",
        "## Summary",
        "",
        f"- Routes discovered: **{report['routes_discovered']}**",
        f"- API MDX route candidates matched: "
        f"**{report.get('route_completeness', {}).get('matched_routes', 0)} / "
        f"{report.get('route_completeness', {}).get('api_mdx_operations', 0)}**",
        f"- API blobs decoded: **{report['decoded_ops']}**",
        f"- Decode failures: **{len(report['decode_failures'])}**",
        f"- Existing committed contract ops: **{compare['totals'].get('existing_ops', 0)}**",
        f"- Live-only route keys: **{compare['totals'].get('live_only_ops', 0)}**",
        f"- Existing-only route keys: **{compare['totals'].get('existing_only_ops', 0)}**",
        f"- Live-only loose method/path signatures: "
        f"**{compare['totals'].get('live_only_loose_path_signatures', 0)}**",
        f"- Existing-only loose method/path signatures: "
        f"**{compare['totals'].get('existing_only_loose_path_signatures', 0)}**",
    ]
    absences = report.get("publication_absences") or []
    lines.extend(["", "## Retained Publication Absences", ""])
    if absences:
        lines.append(
            "These products have no operations in the current public route table. "
            "Their last-known committed snapshots are retained; publication absence "
            "does not establish endpoint retirement or backend unavailability."
        )
        lines.append("")
        for item in absences:
            lines.append(
                f"- `{item['product']}` — **{item['retained_snapshot_operations']}** "
                f"last-known operations across **{item['retained_snapshot_paths']}** paths retained "
                f"(`{item['status']}`)."
            )
    else:
        lines.append("- None.")
    lines.extend([
        "",
        "## Product Counts",
        "",
        "| product | live blobs | existing scrape | route-key common ops | loose path common sigs | live-only route keys | existing-only route keys | request nested | response nested |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for product, stats in products.items():
        lines.append(
            f"| `{product}` | {stats.get('live_ops', 0)} | {stats.get('existing_ops', 0)} | "
            f"{stats.get('route_key_common_ops', 0)} | "
            f"{stats.get('loose_path_signature_common_ops', 0)} | "
            f"{stats.get('live_only_ops', 0)} | "
            f"{stats.get('existing_only_ops', 0)} | "
            f"{stats.get('blob_request_body_nested_fields', 0)} | "
            f"{stats.get('blob_response_schema_nested_fields', 0)} |"
        )
    lines.extend([
        "",
        "## Contract Change Radar",
        "",
        "Route-key renames are paired by method/path before additions and removals are counted. "
        "Schema changes compare flattened field names plus type, required, readonly, enum, and response status metadata, "
        "as well as discriminator mappings and titles from request and selected-success schemas. Schema or product metadata "
        "drift describes the current public documentation; by itself it does not establish a feature launch, endpoint "
        "availability, or tenant entitlement.",
    ])
    if absences:
        lines.append(
            "For products listed as retained publication absences, the `removed ops` count is only the "
            "current-route-table versus retained-snapshot set difference; it is not an endpoint-retirement conclusion."
        )
    lines.extend([
        "",
        "| product | matched | added ops | removed ops | route changes | route-key changes | schema-changed ops | schema annotation Δ | product metadata Δ | request +/−/Δ | response +/−/Δ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for product, stats in products.items():
        request_counts = (
            f"{stats.get('request_body_fields_added', 0)}/"
            f"{stats.get('request_body_fields_removed', 0)}/"
            f"{stats.get('request_body_fields_changed', 0)}"
        )
        response_counts = (
            f"{stats.get('response_schema_fields_added', 0)}/"
            f"{stats.get('response_schema_fields_removed', 0)}/"
            f"{stats.get('response_schema_fields_changed', 0)}"
        )
        lines.append(
            f"| `{product}` | {stats.get('matched_ops', 0)} | {stats.get('added_operations', 0)} | "
            f"{stats.get('removed_operations', 0)} | {stats.get('route_changed_operations', 0)} | "
            f"{stats.get('route_key_changed_operations', 0)} | {stats.get('schema_changed_operations', 0)} | "
            f"{stats.get('schema_annotation_changed_operations', 0)} | "
            f"{stats.get('product_metadata_changed', 0)} | "
            f"{request_counts} | {response_counts} |"
        )
    metadata_changes = [
        (product, stats.get("product_metadata_changes") or {})
        for product, stats in products.items()
        if stats.get("product_metadata_changes")
    ]
    lines.extend(["", "### Product metadata changes", ""])
    if metadata_changes:
        for product, changes in metadata_changes:
            for key, change in changes.items():
                lines.append(
                    f"- `{product}` {product_metadata_markdown(key, change)}."
                )
    else:
        lines.append("- None.")
    deltas = compare.get("operation_deltas", [])
    added = [item for item in deltas if item.get("kind") == "added"]
    removed = visible_removed_operations(deltas, absences)
    route_changes = [item for item in deltas if "route" in item.get("change_types", [])]
    schema_changes = [item for item in deltas if "schema" in item.get("change_types", [])]
    lines.extend(["", "### Added operations", ""])
    if added:
        for item in added:
            lines.append(
                f"- `{item['product']}` — `{item.get('new_method')} {item.get('new_path')}` "
                f"(`{item.get('new_operation')}`)"
            )
    else:
        lines.append("- None.")
    lines.extend(["", "### Per-operation removals", ""])
    if removed:
        for item in removed:
            lines.append(
                f"- `{item['product']}` — `{item.get('old_method')} {item.get('old_path')}` "
                f"(`{item.get('old_operation')}`)"
            )
    else:
        lines.append("- None.")
    lines.extend(["", "### Route corrections", ""])
    if route_changes:
        for item in route_changes:
            lines.append(
                f"- `{item['product']}` / `{item.get('new_operation')}`: "
                f"`{item.get('old_method')} {item.get('old_path')}` → "
                f"`{item.get('new_method')} {item.get('new_path')}`"
            )
    else:
        lines.append("- None.")
    lines.extend(["", "### Schema changes", ""])
    if schema_changes:
        for item in schema_changes:
            section_parts = []
            for section, delta in item.get("sections", {}).items():
                section_parts.append(
                    f"`{section}` +{len(delta.get('added', []))} "
                    f"−{len(delta.get('removed', []))} Δ{len(delta.get('changed', []))}"
                )
            section_parts.extend(schema_annotation_markdown_parts(item.get("schema_annotations") or {}))
            lines.append(
                f"- `{item['product']}` / `{item.get('new_operation')}` — " + "; ".join(section_parts)
            )
            for section, delta in item.get("sections", {}).items():
                for label, key in (("added", "added"), ("removed", "removed")):
                    values = delta.get(key, [])
                    if values:
                        lines.append(f"  - `{section}` {label}: " + ", ".join(f"`{value}`" for value in values[:20]))
                changed_fields = [entry.get("field") for entry in delta.get("changed", [])]
                if changed_fields:
                    lines.append(
                        f"  - `{section}` metadata changed: "
                        + ", ".join(f"`{value}`" for value in changed_fields[:20])
                    )
            for change in (item.get("schema_annotations") or {}).get("discriminator_changes", []):
                added_keys = change.get("mapping_keys_added") or []
                removed_keys = change.get("mapping_keys_removed") or []
                if added_keys or removed_keys:
                    key_parts = []
                    if added_keys:
                        key_parts.append("added " + ", ".join(f"`{value}`" for value in added_keys))
                    if removed_keys:
                        key_parts.append("removed " + ", ".join(f"`{value}`" for value in removed_keys))
                    lines.append(
                        f"  - Discriminator `{change.get('property_name')}` at `{change.get('path')}`: "
                        + "; ".join(key_parts)
                    )
    else:
        lines.append("- None.")
    lines.extend(["", "## Field Totals", ""])
    for section in ("path_params", "query_params", "request_body", "response_schema"):
        lines.append(f"### `{section}`")
        lines.append("")
        lines.append(
            f"- Existing top-level fields across common ops: "
            f"{compare['totals'].get(f'existing_{section}_top_fields', 0)}"
        )
        lines.append(
            f"- Blob top-level fields across common ops: "
            f"{compare['totals'].get(f'blob_{section}_top_fields', 0)}"
        )
        lines.append(
            f"- Blob flattened fields across common ops: "
            f"{compare['totals'].get(f'blob_{section}_flat_fields', 0)}"
        )
        lines.append(
            f"- Blob nested fields across common ops: "
            f"{compare['totals'].get(f'blob_{section}_nested_fields', 0)}"
        )
        lines.append(
            f"- Blob top-level fields new vs committed contract: "
            f"{compare['totals'].get(f'blob_{section}_new_top_vs_existing', 0)}"
        )
        lines.append(
            f"- Committed contract top-level fields missing from blob: "
            f"{compare['totals'].get(f'blob_{section}_missing_top_vs_existing', 0)}"
        )
        lines.append("")
    lines.extend(["## Live-Only Samples", ""])
    for product, stats in products.items():
        sample = stats.get("live_only_sample") or []
        if sample:
            lines.append(f"### `{product}`")
            lines.extend([f"- `{op}`" for op in sample])
            lines.append("")
    lines.extend(["## Loose Method/Path-Only Samples", ""])
    for product, stats in products.items():
        live_sample = stats.get("live_only_loose_path_sample") or []
        existing_sample = stats.get("existing_only_loose_path_sample") or []
        if live_sample or existing_sample:
            lines.append(f"### `{product}`")
            if live_sample:
                lines.append("- Live-only loose signatures:")
                lines.extend([f"  - `{method} {path}`" for method, path in live_sample[:10]])
            if existing_sample:
                lines.append("- Existing-only loose signatures:")
                lines.extend([f"  - `{method} {path}`" for method, path in existing_sample[:10]])
            lines.append("")
    lines.extend(["## Nested Schema Examples", ""])
    for ex in compare["nested_examples"][:15]:
        lines.append(f"### `{ex['operation']}` / `{ex['section']}`")
        if ex["rendered_text_object_refs"]:
            refs = ", ".join(f"`{r['name']}: {r['type']}`" for r in ex["rendered_text_object_refs"][:8])
            lines.append(f"- Existing contract object refs: {refs}")
        lines.append(f"- Blob nested fields ({ex['nested_field_count']}):")
        lines.extend(f"  - `{field}`" for field in ex["sample_nested_fields"][:12])
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT)
    parser.add_argument("--existing-dir", type=pathlib.Path, default=DEFAULT_EXISTING)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args()

    reconstructed_dir, raw_blob_dir, sheets_dir = prepare_generated_output_dirs(args.out_dir)

    index = fetch_text(BASE_URL)
    scripts = site_scripts(index)
    runtime_url = next((u for u in scripts if "/runtime~main." in u), None)
    main_url = next((u for u in scripts if "/main." in u), None)
    if not runtime_url or not main_url:
        raise RuntimeError(f"could not find runtime/main scripts in {scripts}")
    runtime_js = fetch_text(runtime_url)
    main_js = fetch_text(main_url)
    prefix_map, hash_map = chunk_maps(runtime_js)
    routes = api_routes(main_js)
    if not routes:
        raise RuntimeError("no API routes found")
    route_completeness = verify_route_completeness(main_js, routes)
    require_complete_routes(route_completeness)

    chunk_ids = sorted({cid for route in routes for cid in route["chunks"]})
    # Some shared chunks are already installed by the runtime and have no lazy
    # filename entry (for example 71869 on the current site). Operation API blobs
    # live in lazy MDX chunks, so skip installed chunks that r.u cannot name.
    urls = {cid: chunk_url(cid, prefix_map, hash_map) for cid in chunk_ids if cid in hash_map}
    primary_chunk_ids = sorted({
        next((cid for cid in reversed(route["chunks"]) if cid in urls), None)
        for route in routes
    } - {None})

    print(f"routes: {len(routes)}")
    print(f"primary chunks: {len(primary_chunk_ids)}")
    chunks: dict[int, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        future_to_id = {pool.submit(fetch_bytes, urls[cid]): cid for cid in primary_chunk_ids}
        for i, future in enumerate(concurrent.futures.as_completed(future_to_id), 1):
            cid = future_to_id[future]
            chunks[cid] = future.result().decode("utf-8", "replace")
            if i % 100 == 0 or i == len(future_to_id):
                print(f"fetched chunks: {i}/{len(future_to_id)}")

    def get_chunk(chunk_id: int) -> str | None:
        if chunk_id not in urls:
            return None
        if chunk_id not in chunks:
            chunks[chunk_id] = fetch_text(urls[chunk_id])
        return chunks[chunk_id]

    rebuilt: dict[str, dict[str, dict[str, object]]] = defaultdict(dict)
    raw_blobs: dict[str, dict[str, dict[str, object]]] = defaultdict(dict)
    failures = []
    for route in routes:
        api, error, provenance = operation_blob(route, get_chunk, urls)
        if error or api is None:
            failures.append({"operation": route["operation"], "error": error})
            continue
        normalized = normalize_operation(route, api, provenance or {})
        rebuilt[str(route["product"])][str(route["operation"])] = normalized
        raw_blobs[str(route["product"])][str(route["operation"])] = {
            "operation": route["operation"],
            "source_url": route["source_url"],
            "docusaurus": provenance or {},
            "api": api,
        }

    if failures:
        first = failures[0]
        raise RuntimeError(
            f"failed closed: {len(failures)} API route module(s) had no owned blob; "
            f"first={first['operation']}: {first['error']}"
        )

    for product, ops in sorted(rebuilt.items()):
        (reconstructed_dir / f"{product}-api-reference.json").write_text(
            json.dumps(public_normalized_operations(ops), indent=2) + "\n",
            encoding="utf-8",
        )
    for product, ops in sorted(raw_blobs.items()):
        (raw_blob_dir / f"{product}-raw-api.json").write_text(
            json.dumps(dict(sorted(ops.items())), indent=2) + "\n",
            encoding="utf-8",
        )

    existing = load_existing(args.existing_dir)
    comparison = compare_products(rebuilt, existing)
    report = {
        "captured_at": dt.datetime.now(dt.UTC).isoformat(),
        "base_url": BASE_URL,
        "main_js": main_url,
        "runtime_js": runtime_url,
        "routes_discovered": len(routes),
        "route_completeness": route_completeness,
        "decoded_ops": sum(len(ops) for ops in rebuilt.values()),
        "decode_failures": failures,
        "publication_absences": publication_absences(
            {str(route["product"]) for route in routes},
            existing,
            args.existing_dir,
        ),
        "comparison": comparison,
    }
    (args.out_dir / "compare-summary.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    write_markdown(report, args.out_dir / "compare-summary.md")
    write_table(operation_rows(rebuilt), sheets_dir / "automate-operations", OPERATION_FIELDNAMES)
    write_table(field_rows(rebuilt), sheets_dir / "automate-fields", FIELD_FIELDNAMES)
    write_table(pair_delta_rows(rebuilt, existing), sheets_dir / "automate-deltas", DELTA_FIELDNAMES)
    print(f"decoded: {report['decoded_ops']}/{len(routes)}")
    print(f"failures: {len(failures)}")
    radar_lines = change_radar_console_lines(comparison)
    print("contract change radar:")
    if radar_lines:
        for line in radar_lines:
            print(f"  {line}")
    else:
        print("  no operation, route, or schema changes")
    print(f"wrote: {args.out_dir}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
