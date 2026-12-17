"""Tests for reading automate.zscaler.com compiled MDX as data (scripts/automate_pages.py)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from automate_pages import Site, blocks_of, parse_mdx  # noqa: E402
from help_capture import text_of  # noqa: E402
from postman_capture import LINK  # noqa: E402

# The shape Docusaurus emits for a doc page: metadata, then the MDX content function.
CHUNK = (
    '"use strict";(globalThis.webpackChunkx=globalThis.webpackChunkx||[]).push([[1],{4242(e,i,t){t.r(i);'
    "const n=JSON.parse('{\"id\":\"x\",\"title\":\"Rate Limits\"}');var r=t(1),s=t(2);"
    'function c(n){const o={a:"a",code:"code",h1:"h1",h2:"h2",header:"header",li:"li",ol:"ol",p:"p",pre:"pre",'
    'strong:"strong",table:"table",tbody:"tbody",td:"td",th:"th",thead:"thead",tr:"tr",ul:"ul",...(0,s.R)(),...n.components};'
    "return(0,r.jsxs)(r.Fragment,{children:["
    '(0,r.jsx)(o.header,{children:(0,r.jsx)(o.h1,{id:"rate-limits",children:"Rate Limits"})}),"\\n",'
    '(0,r.jsxs)(o.p,{children:["Every endpoint has a ",(0,r.jsx)(o.strong,{children:"weight"}),", see the ",'
    '(0,r.jsx)(o.a,{href:"https://x",children:"summary"}),"."]}),"\\n",'
    '(0,r.jsx)("img",{src:t(740061).A+"",title:"Diagram"}),'
    '(0,r.jsxs)(o.ol,{children:["\\n",(0,r.jsx)(o.li,{children:"First."}),"\\n",(0,r.jsx)(o.li,{children:"Second."})]}),'
    '(0,r.jsxs)(o.table,{children:[(0,r.jsx)(o.thead,{children:(0,r.jsxs)(o.tr,{children:[(0,r.jsx)(o.th,{children:"Weight"}),'
    '(0,r.jsx)(o.th,{children:"Requests/hour"})]})}),(0,r.jsx)(o.tbody,{children:(0,r.jsxs)(o.tr,{children:['
    '(0,r.jsx)(o.td,{children:"Heavy"}),(0,r.jsx)(o.td,{children:"4"})]})})]}),'
    '(0,r.jsx)(o.pre,{children:(0,r.jsx)(o.code,{children:"curl -X POST \\\\\\n  https://x"})}),'
    '(0,r.jsx)(o.h2,{id:"next",children:"Next \\u2014 steps"})]})}}}]);'
)


def test_compiled_mdx_is_read_as_data_into_capture_blocks():
    title, tree = parse_mdx(CHUNK, "4242")
    assert title == "Rate Limits"
    blocks = blocks_of(tree)
    assert blocks[0] == {"heading": "Rate Limits", "level": 1}
    assert blocks[1] == {"text": "Every endpoint has a weight, see the summary.", "strong": [[21, 27]]}
    assert {"item": "Second.", "depth": 0, "number": 2} in blocks
    assert {"table": [["Weight", "Requests/hour"], ["Heavy", "4"]]} in blocks
    assert {"code": "curl -X POST \\\n  https://x"} in blocks
    assert blocks[-1] == {"heading": "Next — steps", "level": 2}
    assert "| Heavy | 4 |" in text_of(blocks)


def test_the_sites_new_build_declares_the_element_map_with_let():
    chunk = CHUNK.replace("{t.r(i);const n=", "{t.r(i);var n=").replace("{const o={", "{let o={")
    assert "let o={" in chunk
    assert parse_mdx(chunk, "4242") == parse_mdx(CHUNK, "4242")


def test_a_route_is_read_whether_its_chunk_ids_are_numbers_or_strings():
    site = Site.__new__(Site)
    for q in ("", '"'):
        site.main = (
            'path:"/docs/guides/x/",component:l("/docs/guides/x/","c1f"),exact:!0,'
            '"/docs/guides/x/-c1f":{"__comp":"17896441","content":"006251fc"},'
            f'"006251fc":[()=>Promise.all([t.e({q}424014{q}),t.e({q}379633{q})]).then(t.bind(t,382553)),"@site/docs/guides/x.mdx",382553]'
        )
        assert site.route("/docs/guides/x")["chunks"] == [424014, 379633]


def test_a_route_whose_numbers_are_minified_never_takes_the_next_pages_entry():
    """The live defect: `489e3` was not read as a module ID, so the route ran on to the entry after it."""
    site = Site.__new__(Site)
    site.main = (
        'path:"/docs/guides/a/",component:l("/docs/guides/a/","c1f"),path:"/docs/guides/b/",component:l("/docs/guides/b/","d2a"),'
        '"/docs/guides/a/-c1f":{"content":"f916c6d3"},"/docs/guides/b/-d2a":{"content":"14419999"},'
        'f916c6d3:[()=>t.e("520558").then(t.bind(t,489e3)),"@site/docs/guides/a.md",489e3],'
        'f918851c:[()=>t.e("374591").then(t.bind(t,76158)),"@site/docs/other.mdx",76158],'
        '0xdc081f:[()=>Promise.all([t.e("424014"),t.e("12e4")]).then(t.bind(t,299723)),"@site/docs/guides/b.mdx",299723]'
    )
    a, b = site.route("/docs/guides/a"), site.route("/docs/guides/b")
    assert (a["source"], a["module"], a["chunks"]) == ("@site/docs/guides/a.md", "489e3", [520558])
    assert (b["source"], b["chunks"]) == ("@site/docs/guides/b.mdx", [424014, 120000])
    # A module is found however its chunk writes the number; a loader in a shape nobody has seen is an error.
    assert parse_mdx(CHUNK.replace("{4242(", "{489e3("), "489000")[0] == "Rate Limits"
    site.main = site.main.replace('t.e("520558").then(t.bind(t,489e3))', 'q("520558")')
    with pytest.raises(SystemExit, match="no registry entry"):
        site.route("/docs/guides/a")


def test_the_postman_page_link_is_read_from_the_compiled_page():
    chunk = '(0,r.jsx)(o.a,{href:"/downloads/OneAPI_postman_collection_09_29_2026.json",children:"OneAPI Postman collection"})'
    assert LINK.findall(chunk) == ["/downloads/OneAPI_postman_collection_09_29_2026.json"]
