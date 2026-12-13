"""The scraper driving a real headless browser against a local stand-in site.

FotMob only answers a real browser now (its own JavaScript signs each API
call), so the browser code is the part most likely to break. These tests run
that code for real: Chromium, the pipeline, and files on disk. Only the site
is replaced, by a local server with FotMob's two page shapes:

  /leagues/...   a page whose __NEXT_DATA__ block holds the fixture list
  /matches/...   a page whose script requests /api/data/matchDetails
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import sync_playwright

from premier_league.match_statistics.match_pipeline import MatchPipeline
from tests.unit.match_statistics.support import listed, match_payload

PREMIER_LEAGUE = 47
SEASON = ("premier league", "2024-2025")


@pytest.fixture(scope="module", autouse=True)
def chromium():
    """Skip the module where Playwright's browser is not installed (CI)."""
    try:
        with sync_playwright() as playwright:
            playwright.chromium.launch(headless=True).close()
    except Exception as error:  # pylint: disable=broad-except
        pytest.skip(f"Playwright Chromium is not available: {error}")


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = MatchPipeline(db_name=str(tmp_path / "matches.db"))
    yield p
    p.conn.close()


@pytest.fixture
def archive(pipeline, tmp_path):
    directory = tmp_path / "matches"
    directory.mkdir()
    return directory


@pytest.fixture
def fotmob():
    """Start a stand-in site; returns a function (listed, delivered) -> base url."""
    servers = []

    def start(listed_ids=None, delivered_ids=(), entries=None):
        delivered = [str(i) for i in delivered_ids]
        if entries is None and listed_ids is not None:
            entries = [listed(i) for i in listed_ids]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output clean
                pass

            def _send(self, body, content_type):
                data = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # pylint: disable=invalid-name
                url = urlparse(self.path)
                if url.path.startswith("/leagues/"):
                    block = ""
                    if entries is not None:
                        page_data = {"props": {"pageProps": {"fixtures": {
                            "allMatches": entries}}}}
                        block = ('<script id="__NEXT_DATA__" type="application/json">'
                                 + json.dumps(page_data) + "</script>")
                    self._send(f"<html><body>{block}</body></html>", "text/html")
                elif url.path.startswith("/matches/"):
                    self._send(
                        "<html><body><script>"
                        f"const delivered = {json.dumps(delivered)};"
                        "const load = () => { const id = location.hash.slice(1);"
                        "  if (delivered.includes(id)) fetch('/api/data/matchDetails?matchId=' + id); };"
                        "load();"
                        # Both legs of a pairing share one path and differ only by
                        # #id, so going from one to the other does not reload the
                        # page. The real site reacts to the hash change; so does this.
                        "window.addEventListener('hashchange', load);"
                        "</script></body></html>", "text/html")
                elif url.path == "/api/data/matchDetails":
                    match_id = int(parse_qs(url.query)["matchId"][0])
                    self._send(json.dumps(match_payload(
                        match_id, PREMIER_LEAGUE, PREMIER_LEAGUE, 10, 11,
                        kickoff="2024-11-02T15:00:00.000Z", league_name="Premier League")),
                        "application/json")
                else:
                    self.send_error(404)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_listed_match_is_downloaded_through_the_browser(pipeline, archive, fotmob):
    site = fotmob(listed_ids=[1], delivered_ids=[1])

    gaps = pipeline.scrape_matches([SEASON], site=site, pause=0)

    saved = json.loads((archive / "1.json").read_text())
    assert saved["general"]["matchId"] == "1"
    assert gaps == {}


def test_match_whose_page_never_delivers_it_is_reported(pipeline, archive, fotmob):
    site = fotmob(listed_ids=[1, 2], delivered_ids=[1])

    gaps = pipeline.scrape_matches([SEASON], site=site, pause=0, timeout_ms=300)

    assert gaps == {SEASON: [2]}
    assert (archive / "1.json").exists()


@pytest.mark.parametrize("listed_ids", [
    None,   # the page has no data block at all
    [],     # the block is there but lists no matches; no real season is empty
])
def test_season_whose_fixture_list_cannot_be_read_is_reported(
        pipeline, archive, fotmob, listed_ids):
    site = fotmob(listed_ids=listed_ids)

    gaps = pipeline.scrape_matches([SEASON], site=site, pause=0)

    assert gaps == {SEASON: None}   # None: the list itself, not a match in it


def test_season_fixture_list_is_saved_for_the_offline_build(
        pipeline, archive, fotmob, tmp_path):
    site = fotmob(listed_ids=[1, 2], delivered_ids=[1, 2])

    pipeline.scrape_matches([SEASON], site=site, pause=0)

    saved = json.loads((tmp_path / "fixtures" / "47_2024-2025.json").read_text())
    assert [entry["id"] for entry in saved] == ["1", "2"]


def test_update_downloads_what_was_played_and_lists_what_was_not(
        pipeline, archive, fotmob):
    site = fotmob(delivered_ids=[1], entries=[
        listed(1, kickoff="2024-11-02T15:00:00.000Z"),
        listed(2, played=False, kickoff="2025-05-25T15:00:00.000Z"),
    ])

    gaps = pipeline.update_database([SEASON], site=site, pause=0)

    matches = pipeline.conn.execute(
        "SELECT id, is_completed FROM matches ORDER BY id").fetchall()
    assert matches == [(1, 1), (2, 0)]
    assert gaps == {}
    assert sorted(f.name for f in archive.iterdir()) == ["1.json"]
