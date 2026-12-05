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

    def start(listed_ids, delivered_ids=()):
        delivered = [str(i) for i in delivered_ids]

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
                    if listed_ids is not None:
                        page_data = {"props": {"pageProps": {"fixtures": {
                            "allMatches": [listed(i) for i in listed_ids]}}}}
                        block = ('<script id="__NEXT_DATA__" type="application/json">'
                                 + json.dumps(page_data) + "</script>")
                    self._send(f"<html><body>{block}</body></html>", "text/html")
                elif url.path.startswith("/matches/"):
                    self._send(
                        "<html><body><script>"
                        f"const delivered = {json.dumps(delivered)};"
                        "const id = location.hash.slice(1);"
                        "if (delivered.includes(id)) fetch('/api/data/matchDetails?matchId=' + id);"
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
