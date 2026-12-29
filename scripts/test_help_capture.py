"""Tests for the canonical help capture (scripts/help_capture.py): blocks, bold ranges, anchoring text."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from help_capture import _parse_md_body, _release_notes_html, changes, document, render, text_of  # noqa: E402

ARTICLE = """
<article>
  <div class="breadcrumb"><h1>Internet &amp; SaaS (ZIA)</h1></div>
  <h3>About Example</h3>
  <p>Ask Zscaler</p>
  <p>The <strong>Default rule</strong> : applies <a href="https://help.zscaler.com/x">last</a>.<img src="a.png"></p>
  <ul>
    <li><strong>Block</strong>: Silently drops the request.
      <ul><li>Nested detail</li></ul>
    </li>
    <li>Allow &amp; log</li>
  </ul>
  <table>
    <tr><th>Code</th><th>Name</th></tr>
    <tr><td>3</td><td>NXDomain | not found</td></tr>
  </table>
  <h4>Was this article helpful? Click an icon below to submit feedback.</h4>
  <p>Related text that must not appear</p>
</article>
"""


def test_release_notes_entries_render_after_the_introduction():
    notes = {"entries": {"2026-10-21": {"title": "October 21, 2026", "feature": {
        "available": [{"version": "", "title": "Feature Available", "entries": [
            {"id": "1", "title": "Isolation Viewer Upgrade", "description": "<p>The viewer was upgraded.</p>"}]}],
        "limited": [{"version": "6.2", "title": "Limited Availability", "entries": [
            {"id": "2", "title": "New Toggle", "description": "<p>A toggle.</p>"}]}]}}}}
    html = f"<article><h3>Release Upgrade Summary (2026)</h3><p>Intro.</p>{_release_notes_html(notes)}</article>"
    _title, blocks = render(html)
    assert text_of(blocks) == (
        "Intro.\n#### October 21, 2026\n##### Feature Available\n###### Isolation Viewer Upgrade\n"
        "The viewer was upgraded.\n##### Limited Availability 6.2\n###### New Toggle\nA toggle.\n"
    )
    assert _release_notes_html(None) == ""


def test_component_release_notes_render_like_feature_notes():
    # App Connector, Client Connector and ZDX module pages send their entries under `release`, with the version
    # already in the group title.
    notes = {"entries": {"2025-12-17": {"title": "December 17, 2025", "rn_version": [{"25.49.11": "25.49.11"}],
        "release": {"available": [{"version": "25.49.11", "title": "Release Available: App Connector 25.49.11", "entries": [
            {"id": "1", "title": "App Connector Version 25.49.11", "description": "<p>Resolves an issue.</p>"}]}]}}}}
    _title, blocks = render(f"<article><h3>App Connector Release Summary (2025)</h3>{_release_notes_html(notes)}</article>")
    assert text_of(blocks) == (
        "#### December 17, 2025\n##### Release Available: App Connector 25.49.11\n"
        "###### App Connector Version 25.49.11\nResolves an issue.\n"
    )


def test_title_is_the_article_heading_not_the_product_banner():
    title, _ = render(ARTICLE)
    assert title == "About Example"


def test_blocks_are_plain_text_with_bold_as_ranges():
    _, blocks = render(ARTICLE)
    assert blocks[0] == {"text": "The Default rule : applies last.", "strong": [[4, 16]]}
    assert "Ask Zscaler" not in text_of(blocks)
    assert "](" not in text_of(blocks) and "png" not in text_of(blocks)
    assert "**" not in str(blocks)


def test_bold_marks_a_recommended_table_value_by_cell():
    _, blocks = render("<h3>T</h3><table><tr><th>DPD</th><td><strong> Enabled </strong> Disabled</td></tr></table>")
    assert blocks == [{"table": [["DPD", "Enabled Disabled"]], "strong": [[0, 1, 0, 7]]}]


def test_a_page_asterisk_is_text_not_bold():
    # A path wildcard is a literal `**`; it must not read as the renderer's bold marker and vanish.
    _, blocks = render("<h3>T</h3><ul><li>Use two asterisks (**) to match. For example: **\\a.exe or a * b.</li></ul>"
                       "<table><tr><td>a**b</td><td><strong>x</strong></td></tr></table>")
    assert blocks[0]["item"] == "Use two asterisks (**) to match. For example: **\\a.exe or a * b."
    assert "strong" not in blocks[0]
    assert blocks[1] == {"table": [["a**b", "x"]], "strong": [[0, 1, 0, 1]]}


def test_blocks_inside_a_table_cell_stay_separate():
    _, blocks = render(
        "<h3>T</h3><table><tr><td><p>MSI: HIDEAPPUIONLAUNCH</p><p>EXE: hideAppUIOnLaunch</p></td>"
        "<td><ul><li>1 = Enable</li><li>0 = Disable</li></ul></td><td>a<br>b</td></tr></table>"
    )
    assert blocks == [{"table": [["MSI: HIDEAPPUIONLAUNCH EXE: hideAppUIOnLaunch", "1 = Enable 0 = Disable", "a b"]]}]


def test_a_toggled_block_moves_under_its_link_and_a_commented_out_one_is_dropped():
    _, blocks = render(
        '<h3>T</h3><p><a href="#x">Steps</a></p><p>After.</p>'
        '<div class="subc"><a class="ck-anchor" id="x"></a><p>Step one.</p></div>'
        '<!-- <div class="subc"><a class="ck-anchor" id="y"></a><p>Draft.</p> -->'
    )
    assert blocks == [{"text": "Steps"}, {"text": "Step one."}, {"text": "After."}]


def test_a_toggle_link_opens_its_block_wherever_its_href_stands():
    # The access policy page's link, 2026-12-16: an id before the href lost every criteria section.
    _, blocks = render(
        '<h3>T</h3><p><a id="#criteria" href="#criteria">View the criteria.</a></p><p>After.</p>'
        '<div class="subc"><a class="ck-anchor" id="criteria"></a><p>Who: <a href="#saml">SAML</a></p></div>'
        '<div class="subc"><a class="ck-anchor" id="saml"></a><p>Choose an attribute.</p></div>'
    )
    assert [b["text"] for b in blocks] == ["View the criteria.", "Who: SAML", "Choose an attribute.", "After."]


def test_a_toggled_block_that_stands_before_the_block_with_its_link_is_kept():
    _, blocks = render(
        '<h3>T</h3><p><a href="#outer">Open</a></p>'
        '<div class="subc"><a class="ck-anchor" id="inner"></a><p>Inner.</p></div>'
        '<div class="subc"><a class="ck-anchor" id="outer"></a><p>Outer: <a href="#inner">more</a></p></div>'
    )
    assert [b["text"] for b in blocks] == ["Open", "Outer: more", "Inner."]


def test_toggled_blocks_that_only_open_each_other_are_kept_at_the_end():
    _, blocks = render(
        '<h3>T</h3><p>Main.</p>'
        '<div class="subc"><a class="ck-anchor" id="a"></a><p>A <a href="#b">b</a></p></div>'
        '<div class="subc"><a class="ck-anchor" id="b"></a><p>B <a href="#a">a</a></p></div>'
    )
    assert [b["text"] for b in blocks] == ["Main.", "A b", "B a"]


def test_a_toggled_block_that_never_closes_runs_to_the_end():
    _, blocks = render('<h3>T</h3><p><a href="#x">Steps</a></p><p>After.</p>'
                       '<div class="subc"><a class="ck-anchor" id="x"></a><p>Step one.')
    assert blocks == [{"text": "Steps"}, {"text": "Step one."}, {"text": "After."}]


def test_lists_nest_and_the_anchoring_text_keeps_one_row_per_line():
    _, blocks = render(ARTICLE)
    assert {"item": "Nested detail", "depth": 1} in blocks
    assert {"item": "Allow & log", "depth": 0} in blocks
    text = text_of(blocks)
    assert "- Block: Silently drops the request.\n  - Nested detail\n" in text
    assert "| Code | Name |\n|---|---|\n| 3 | NXDomain \\| not found |\n" in text


def test_rendering_stops_at_the_feedback_footer_and_is_deterministic():
    _, blocks = render(ARTICLE)
    assert "Related text" not in text_of(blocks)
    assert render(ARTICLE) == render(ARTICLE)


def test_a_capture_records_its_provenance():
    title, blocks = render(ARTICLE)
    doc = document(title, "https://help.zscaler.com/zia/x", blocks, "12", "34", "2026-10-18")
    assert doc["kind"] == "help-article"
    assert doc["source"] == {"url": "https://help.zscaler.com/zia/x", "node": "12", "revision": "34"}


def test_an_older_markdown_body_parses_back_to_the_same_blocks():
    _, blocks = render(ARTICLE)
    markdown = (
        "The **Default rule** : applies last.\n- **Block**: Silently drops the request.\n  - Nested detail\n"
        "- Allow & log\n| Code | Name |\n|---|---|\n| 3 | NXDomain \\| not found |\n"
    )
    assert _parse_md_body(markdown) == blocks


def test_ordered_lists_keep_their_numbers():
    _, blocks = render('<h3>T</h3><ol><li>First</li><li>Second<ul><li>sub</li></ul></li></ol><ol start="5"><li>Five</li></ol>')
    assert text_of(blocks) == "1. First\n2. Second\n  - sub\n5. Five\n"


def test_a_drift_report_names_the_changed_lines_of_the_new_text():
    delta = changes("a\nb\nc\nd\n", "a\nB\nc\nd\ne\n")
    assert delta["changed_lines"] == [2, 5] and delta["removed"] == ["b"]
    # A deletion marks the lines on either side of where it was.
    assert changes("a\nb\nc\n", "a\nc\n")["changed_lines"] == [1, 2]


def test_a_link_to_an_old_address_of_a_captured_page_becomes_its_alias(tmp_path, monkeypatch):
    import help_capture

    title, blocks = render(ARTICLE)
    old = document(title, "https://help.zscaler.com/unified/x-admin-console", blocks, "12", "34", "2026-10-18")
    help_capture.write(tmp_path / "x-admin-console.json", old)
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "_index", None)
    moved = {"kind": "help-article", "url": "https://help.zscaler.com/unified/x-admin-console", "nid": "12", "rev": "34", "html": ARTICLE}
    monkeypatch.setattr(help_capture, "page", lambda url: moved)
    path = help_capture.capture("https://help.zscaler.com/zia/x-zia-admin-portal", None)
    assert path.name == "x-admin-console.json"
    assert not (tmp_path / "x-zia-admin-portal.json").exists(), "no second capture of the same page"
    src = help_capture.read(path)["source"]
    assert src["url"] == "https://help.zscaler.com/unified/x-admin-console"
    assert src["aliases"] == ["https://help.zscaler.com/zia/x-zia-admin-portal"]
    assert help_capture.with_aliases(dict(old), old["source"]["url"])["source"].get("aliases") is None, "a page is never its own alias"


def test_a_server_error_is_retried_and_one_that_persists_makes_the_page_unavailable(monkeypatch):
    import io
    import urllib.error

    import help_capture

    monkeypatch.setattr(help_capture.time, "sleep", lambda s: None)
    calls = []

    def flaky(req, timeout):
        calls.append(req.full_url)
        if len(calls) < 3:
            raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, None)
        return io.BytesIO(b'{"data": {"ok": true}}')

    monkeypatch.setattr(help_capture.urllib.request, "urlopen", flaky)
    assert help_capture._payload("https://help.zscaler.com/zia/x") == {"ok": True}
    assert len(calls) == 3

    def down(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, None)

    monkeypatch.setattr(help_capture.urllib.request, "urlopen", down)
    try:
        help_capture._payload("https://help.zscaler.com/zia/x")
        raise AssertionError("a persistent 502 must raise")
    except help_capture.Unavailable as e:
        assert "unreachable after 3 tries" in str(e)

    def missing(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(help_capture.urllib.request, "urlopen", missing)
    try:
        help_capture._payload("https://help.zscaler.com/zia/x")
        raise AssertionError("a 404 is not retried into Unavailable")
    except urllib.error.HTTPError as e:
        assert e.code == 404


def test_a_check_that_fails_part_way_rewrites_no_capture(tmp_path, monkeypatch):
    import help_capture

    title, blocks = render(ARTICLE)
    for name in ("a-page.json", "b-page.json"):
        help_capture.write(tmp_path / name, document(title, f"https://help.zscaler.com/zia/{name[:-5]}", blocks, "12", "34", "2026-10-18"))
    before = {p.name: p.read_text() for p in tmp_path.iterdir()}
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    changed = ARTICLE.replace("Silently drops the request.", "Drops the request.")

    def page(url):
        if url.endswith("b-page"):
            raise RuntimeError("the site went away")
        return {"kind": "help-article", "url": url, "nid": "12", "rev": "35", "html": changed}

    monkeypatch.setattr(help_capture, "page", page)
    try:
        help_capture.check([], replace=True, as_json=True)
        raise AssertionError("the failure must surface")
    except RuntimeError:
        pass
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == before, "a-page drifted but must not be rewritten"
    monkeypatch.setattr(help_capture, "page", lambda url: {"kind": "help-article", "url": url, "nid": "12", "rev": "35", "html": changed})
    assert help_capture.check([], replace=True, as_json=True) == 2
    assert "Drops the request." in (tmp_path / "a-page.json").read_text()


def test_a_page_that_moved_without_changing_is_reported_as_moved(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    title, blocks = render(ARTICLE)
    help_capture.write(tmp_path / "x.json", document(title, "https://help.zscaler.com/zia/x", blocks, "12", "34", "2026-10-18"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    moved = {"kind": "help-article", "url": "https://help.zscaler.com/zia/y", "moved": True, "nid": "12", "rev": "35", "html": ARTICLE}
    monkeypatch.setattr(help_capture, "page", lambda url: moved)
    assert help_capture.check([], replace=True, as_json=True) == 1
    page = _json.loads(capsys.readouterr().out)["pages"][0]
    assert page["status"] == "moved" and page["changed_lines"] == []
    src = help_capture.read(tmp_path / "x.json")["source"]
    assert src["url"] == "https://help.zscaler.com/zia/y" and src["aliases"] == ["https://help.zscaler.com/zia/x"]


def test_new_release_notes_entries_are_drift_though_the_revision_is_unchanged(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    def payload(*titles):
        entries = [{"id": t, "title": t, "description": f"<p>{t}.</p>"} for t in titles]
        notes = {"entries": {"d": {"title": "November 2, 2026", "feature": {
            "available": [{"version": "", "title": "Feature Available", "entries": entries}]}}}}
        return {"info": {"status": 200, "url": "/zia/notes", "view_type": "release_notes"},
                "body": {"nid": 12, "revision_id": 34, "title": "Release Upgrade Summary (2026)",
                         "content": "<p>Intro.</p>", "release_notes": notes}}

    monkeypatch.delenv("HELP_CAPTURE_HTML_CACHE", raising=False)
    monkeypatch.setattr(help_capture, "_last_modified", lambda url: None)
    monkeypatch.setattr(help_capture, "_payload", lambda url: payload("Old"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    help_capture.write(tmp_path / "notes.json", help_capture.build(help_capture.page("https://help.zscaler.com/zia/notes")))
    assert help_capture.check([], replace=False, as_json=True) == 0
    capsys.readouterr()
    monkeypatch.setattr(help_capture, "_payload", lambda url: payload("New", "Old"))
    assert help_capture.check([], replace=False, as_json=True) == 1
    assert _json.loads(capsys.readouterr().out)["pages"][0]["status"] == "drift"
    # A vendor change never lands as a renderer change: rerender leaves it for check.
    assert help_capture.rerender([]) == 1
    assert "New" not in help_capture.text_of(help_capture.read(tmp_path / "notes.json")["blocks"])


def test_a_full_check_reports_a_registered_unavailable_page_that_serves_again(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    help_dir = tmp_path / "vendor" / "zscaler-help"
    (tmp_path / "references" / "_meta").mkdir(parents=True)
    help_dir.mkdir(parents=True)
    (tmp_path / "references" / "_meta" / "static-captures.json").write_text(_json.dumps({"files": {
        "back.md": {"class": "unavailable", "url": "https://help.zscaler.com/x/back"},
        "down.md": {"class": "unavailable", "url": "https://help.zscaler.com/x/down"},
        "notes.md": {"class": "notes", "url": "https://help.zscaler.com/x/notes"}}}))
    monkeypatch.setattr(help_capture, "HELP", help_dir)

    def page(url):
        if url.endswith("down"):
            raise help_capture.Unavailable("unavailable (403, under maintenance)")
        if url.endswith("notes"):
            raise AssertionError("only unavailable entries are tried")
        return {"kind": "help-article", "url": url, "nid": "1", "rev": "2", "html": ARTICLE}

    monkeypatch.setattr(help_capture, "page", page)
    assert help_capture.check([], replace=False, as_json=True) == 1
    pages = _json.loads(capsys.readouterr().out)["pages"]
    assert pages == [{"file": "back.md", "status": "returned", "message": "serves again: help_capture.py recapture back.md"}]
    # Checking named captures leaves the register alone.
    assert help_capture.check(["missing.json"], replace=False) == 0


def test_a_check_fetches_help_pages_in_parallel_and_reports_them_in_file_order(tmp_path, monkeypatch, capsys):
    import json as _json
    import threading
    import time as _time

    import help_capture

    title, blocks = render(ARTICLE)
    names = [f"p{i}.json" for i in range(8)]
    for name in names:
        help_capture.write(tmp_path / name, document(title, f"https://help.zscaler.com/zia/{name[:-5]}", blocks, "12", "34", "2026-10-18"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "WORKERS", 4)
    monkeypatch.setattr(help_capture, "PROGRESS_EVERY", 3)
    lock, running, peak = threading.Lock(), [0], [0]

    def page(url):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        # The first pages finish last, so the report has to restore file order.
        _time.sleep(0.05 * (8 - int(url.rsplit("p", 1)[1])))
        with lock:
            running[0] -= 1
        return {"kind": "help-article", "url": url, "nid": "12", "rev": "35", "html": ARTICLE.replace("Allow", f"Allow {url[-2:]}")}

    monkeypatch.setattr(help_capture, "page", page)
    assert help_capture.check([], replace=False, as_json=True) == 8
    out = capsys.readouterr()
    assert [p["file"] for p in _json.loads(out.out)["pages"]] == names
    assert peak[0] == 4
    # Progress goes to stderr, so stdout stays one JSON report.
    assert out.err.splitlines() == [f"help_capture check: {n} of 8 captures, {n} drifted" for n in (3, 6, 8)]


def test_a_check_fetches_only_a_few_pages_ahead_and_a_bad_worker_setting_falls_back(monkeypatch):
    import threading

    import help_capture

    started, lock = [], threading.Lock()

    def page(url):
        with lock:
            started.append(url)
        return {"url": url}

    monkeypatch.setattr(help_capture, "page", page)
    monkeypatch.setenv("HELP_CAPTURE_WORKERS", "2")
    urls = [f"https://help.zscaler.com/zia/p{i}" for i in range(40)]
    for i, pg in enumerate(help_capture._pages(urls)):
        assert pg["url"] == urls[i]
        assert len(started) <= i + 1 + 4 * 2, "no more than four pages per worker are fetched ahead"
    for junk in ("", "0", "-3", "many"):
        monkeypatch.setenv("HELP_CAPTURE_WORKERS", junk)
        assert help_capture._workers() == help_capture.WORKERS


def test_a_check_fetches_automate_and_www_pages_one_at_a_time_on_the_main_thread(tmp_path, monkeypatch):
    import threading

    import help_capture

    title, blocks = render(ARTICLE)
    urls = {"a.json": "https://help.zscaler.com/zia/a", "b.json": "https://automate.zscaler.com/docs/b",
            "c.json": "https://www.zscaler.com/c"}
    # One node each: two captures of one node would be one page (see the same-page test).
    nids = {url: str(12 + i) for i, url in enumerate(urls.values())}
    for name, url in urls.items():
        help_capture.write(tmp_path / name, document(title, url, blocks, nids[url], "34", "2026-10-18"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    on_main = {}

    def page(url):
        on_main[url] = threading.current_thread() is threading.main_thread()
        return {"kind": "help-article", "url": url, "nid": nids[url], "rev": "34", "html": ARTICLE}

    monkeypatch.setattr(help_capture, "page", page)
    assert help_capture.check([], replace=False, as_json=True) == 0
    assert on_main == {urls["a.json"]: False, urls["b.json"]: True, urls["c.json"]: True}


def test_an_index_keeps_the_articles_of_nested_subcategories(monkeypatch):
    import help_capture

    payload = {"info": {"status": 200, "view_type": "documentation", "url": "/secure-ai-users/ai-guard-users"},
               "body": {"title": "Secure Access to AI Apps Help", "categories": [{"tid": "1", "title": "AI Guard for Users", "children": [
                   {"tid": "2", "title": "Getting Started", "articles": [{"nid": "9", "title": "AI Guard API", "url": "/secure-ai-users/ai-guard-api",
                                                                           "pdf_url": "https://x/9.pdf", "view_type": "article"}]}]}]}}
    monkeypatch.setattr(help_capture, "_payload", lambda url: payload)
    pg = help_capture.page("https://help.zscaler.com/secure-ai-users/ai-guard-users")
    assert pg["categories"] == [{"title": "AI Guard for Users", "articles": [], "children": [
        {"title": "Getting Started", "articles": [{"nid": "9", "title": "AI Guard API", "url": "/secure-ai-users/ai-guard-api", "view_type": "article"}]}]}]


def test_a_drifted_page_that_has_another_pages_text_is_kept_as_it_was(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    title, blocks = render(ARTICLE)
    help_capture.write(tmp_path / "aws.json", document(title, "https://help.zscaler.com/zia/aws", blocks, "12", "34", "2026-10-18"))
    other = ARTICLE.replace("Silently drops the request.", "Sends the request on to the GCP group.")
    gcp_title, gcp_blocks = render(other)
    gcp = document("GCP managed instance groups", "https://help.zscaler.com/zia/gcp", gcp_blocks, "13", "40", "2026-10-18")
    help_capture.write(tmp_path / "gcp.json", gcp)
    before = (tmp_path / "gcp.json").read_text()
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "FOREIGN_MIN", 100)  # the test page is shorter than a real one

    # The site now serves the AWS page's text at the GCP address, under the GCP page's revision.
    def page(url):
        if url.endswith("/gcp"):
            return {"kind": "help-article", "url": url, "nid": "13", "rev": "41", "html": ARTICLE}
        return {"kind": "help-article", "url": url, "nid": "12", "rev": "34", "html": ARTICLE}

    monkeypatch.setattr(help_capture, "page", page)
    help_capture.check([], replace=True, as_json=True)
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert pages["gcp.json"]["status"] == "suspect"
    assert "aws.json" in pages["gcp.json"]["message"]
    assert (tmp_path / "gcp.json").read_text() == before, "the capture is kept as it was"


def test_two_drifted_pages_served_one_text_are_both_kept_and_a_named_run_compares_every_capture(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    def setup():
        for f in tmp_path.glob("*.json"):
            f.unlink()
        aws_title, aws_blocks = render(ARTICLE)
        help_capture.write(tmp_path / "aws.json", document(aws_title, "https://help.zscaler.com/zia/aws", aws_blocks, "12", "34", "2026-10-18"))
        _, gcp_blocks = render(ARTICLE.replace("Silently drops the request.", "Sends the request on to the GCP group."))
        help_capture.write(tmp_path / "gcp.json", document("GCP managed instance groups", "https://help.zscaler.com/zia/gcp", gcp_blocks, "13", "40", "2026-10-18"))
        return {f.name: f.read_text() for f in tmp_path.glob("*.json")}

    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "FOREIGN_MIN", 100)
    updated = ARTICLE.replace("Silently drops the request.", "Drops the request and logs it.")

    # The AWS page was updated, and the GCP address serves that new AWS text: neither capture can be trusted.
    def both(url):
        nid, rev = ("13", "41") if url.endswith("/gcp") else ("12", "35")
        return {"kind": "help-article", "url": url, "nid": nid, "rev": rev, "html": updated}

    before = setup()
    monkeypatch.setattr(help_capture, "page", both)
    help_capture.check([], replace=True, as_json=True)
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert [pages["aws.json"]["status"], pages["gcp.json"]["status"]] == ["suspect", "suspect"]
    assert {f.name: f.read_text() for f in tmp_path.glob("*.json")} == before, "neither page is rewritten"

    # A run that names only the GCP page still finds the AWS capture on disk whose text it was served.
    def gcp_only(url):
        return {"kind": "help-article", "url": url, "nid": "13", "rev": "41", "html": ARTICLE}

    before = setup()
    monkeypatch.setattr(help_capture, "page", gcp_only)
    help_capture.check(["gcp.json"], replace=True, as_json=True)
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert pages["gcp.json"]["status"] == "suspect" and "aws.json" in pages["gcp.json"]["message"]
    assert (tmp_path / "gcp.json").read_text() == before["gcp.json"]


def test_a_page_renamed_to_another_captures_address_is_that_captures_page(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    # Refresh #360: the ZPA isolation pages moved to Zero Trust Browser with new node IDs. The new pages were captured
    # as new pages, and a day later the old addresses redirected to them.
    title, blocks = render(ARTICLE)
    help_capture.write(tmp_path / "zpa-x.json", document(title, "https://help.zscaler.com/zpa/x", blocks, "12", "34", "2026-10-18"))
    _, new_blocks = render(ARTICLE.replace("Silently drops the request.", "Drops it."))
    ztb = document(title, "https://help.zscaler.com/zero-trust-browser/x", new_blocks, "90", "91", "2026-11-20")
    help_capture.write(tmp_path / "ztb-x.json", ztb)
    before = (tmp_path / "zpa-x.json").read_text()
    monkeypatch.setattr(help_capture, "HELP", tmp_path)

    def page(url):
        return {"kind": "help-article", "url": "https://help.zscaler.com/zero-trust-browser/x", "moved": url.endswith("/zpa/x"),
                "nid": "90", "rev": "91", "html": ARTICLE.replace("Silently drops the request.", "Drops it.")}

    monkeypatch.setattr(help_capture, "page", page)
    assert help_capture.check([], replace=True, as_json=True) == 1
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert pages["zpa-x.json"]["status"] == "same-page" and pages["zpa-x.json"]["other"] == "ztb-x.json"
    assert "move-source zpa-x.json ztb-x.json" in pages["zpa-x.json"]["message"]
    assert pages["zpa-x.json"]["changed_lines"], "the lines where the moved citations may change are given"
    assert "ztb-x.json" not in pages, "the page's own capture is unchanged"
    assert (tmp_path / "zpa-x.json").read_text() == before, "not rewritten into a second capture of the page"

    # The same holds for a page that kept its address but whose node another capture has.
    monkeypatch.setattr(help_capture, "page", lambda url: {"kind": "help-article", "url": url, "nid": "90", "rev": "92", "html": ARTICLE})
    help_capture.check(["zpa-x.json"], replace=False, as_json=True)
    assert _json.loads(capsys.readouterr().out)["pages"][0]["status"] == "same-page"


def test_force_refetches_a_capture_at_an_unchanged_revision(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    # zsdk-managing-app-connectors.json: the site served another page's text when it was first captured, under this
    # page's own revision, so a check never refetched it.
    title, blocks = render(ARTICLE.replace("Silently drops the request.", "Text of another page."))
    help_capture.write(tmp_path / "x.json", document(title, "https://help.zscaler.com/zia/x", blocks, "12", "34", "2026-10-18"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "page", lambda url: {"kind": "help-article", "url": url, "nid": "12", "rev": "34", "html": ARTICLE})
    assert help_capture.check(["x.json"], replace=True, as_json=True) == 0
    assert _json.loads(capsys.readouterr().out)["pages"] == [], "an unchanged revision is not refetched"
    assert help_capture.check(["x.json"], replace=True, as_json=True, force=True) == 1
    assert _json.loads(capsys.readouterr().out)["pages"][0]["status"] == "drift"
    assert "Silently drops the request." in text_of(help_capture.read(tmp_path / "x.json")["blocks"])


def test_a_new_page_served_another_pages_text_is_not_captured(tmp_path, monkeypatch):
    import pytest

    import help_capture

    title, blocks = render(ARTICLE)
    help_capture.write(tmp_path / "connector-groups.json", document("Managing App Connector Groups", "https://help.zscaler.com/zsdk/groups", blocks, "12", "34", "2026-10-18"))
    monkeypatch.setattr(help_capture, "HELP", tmp_path)
    monkeypatch.setattr(help_capture, "_index", None)
    monkeypatch.setattr(help_capture, "FOREIGN_MIN", 100)
    served = ARTICLE.replace("<h3>About Example</h3>", "<h3>Managing App Connectors</h3>")
    monkeypatch.setattr(help_capture, "page", lambda url: {"kind": "help-article", "url": url, "nid": "13", "rev": "40", "html": served})
    with pytest.raises(SystemExit, match="connector-groups.json"):
        help_capture.capture("https://help.zscaler.com/zsdk/connectors", None)
    assert not (tmp_path / "connectors.json").exists()


def test_a_listed_same_text_pair_is_not_suspect_and_two_captures_moving_to_one_page_are_one(tmp_path, monkeypatch, capsys):
    import json as _json

    import help_capture

    help_dir = tmp_path / "vendor" / "zscaler-help"
    meta = tmp_path / "references" / "_meta"
    help_dir.mkdir(parents=True)
    meta.mkdir(parents=True)
    title, blocks = render(ARTICLE)
    help_capture.write(help_dir / "groups.json", document("Managing Groups", "https://help.zscaler.com/zsdk/groups", blocks, "12", "34", "2026-10-18"))
    _, old = render(ARTICLE.replace("Silently drops the request.", "Old connectors text."))
    help_capture.write(help_dir / "connectors.json", document("Managing Connectors", "https://help.zscaler.com/zsdk/connectors", old, "13", "40", "2026-10-18"))
    (meta / "static-captures.json").write_text(_json.dumps({"schema_version": 1, "files": {}, "same_text": [
        {"files": ["groups.json", "connectors.json"], "reason": "the vendor repeats it", "on": "2026-12-03"}]}))
    monkeypatch.setattr(help_capture, "HELP", help_dir)
    monkeypatch.setattr(help_capture, "FOREIGN_MIN", 100)

    # The vendor's connectors page now repeats the groups page: listed, so it is drift like any other.
    def page(url):
        nid, rev = ("13", "41") if url.endswith("/connectors") else ("12", "34")
        return {"kind": "help-article", "url": url, "nid": nid, "rev": rev, "html": ARTICLE}

    monkeypatch.setattr(help_capture, "page", page)
    help_capture.check([], replace=True, as_json=True)
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert pages["connectors.json"]["status"] == "drift"

    # Two product copies of a page that the vendor merged into one new page: the first follows it, the second is
    # that capture's page, so the run leaves one capture of it.
    help_capture.write(help_dir / "zia-x.json", document("X", "https://help.zscaler.com/zia/x", blocks, "20", "1", "2026-10-18"))
    help_capture.write(help_dir / "zpa-x.json", document("X", "https://help.zscaler.com/zpa/x", blocks, "21", "1", "2026-10-18"))
    merged = {"kind": "help-article", "url": "https://help.zscaler.com/unified/x", "moved": True, "nid": "30", "rev": "2", "html": ARTICLE}
    monkeypatch.setattr(help_capture, "page", lambda url: merged)
    help_capture.check(["zia-x.json", "zpa-x.json"], replace=False, as_json=True)
    pages = {p["file"]: p for p in _json.loads(capsys.readouterr().out)["pages"]}
    assert pages["zpa-x.json"]["status"] == "same-page" and pages["zpa-x.json"]["other"] == "zia-x.json"
    assert pages["zia-x.json"]["status"] in ("drift", "moved")
