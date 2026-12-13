"""Downloading a season's matches: what ends up on disk, and what is reported.

The browser is the only slow, external part, so it is the only part replaced
here: `Source` stands in for "ask FotMob for one match", and everything else
(what to fetch, when to give up, what to report) is the real code.
"""
import json

import pytest

from tests.unit.match_statistics.support import listed, match_payload

PREMIER_LEAGUE = 47


class Source:
    """Stands in for the browser: returns a match's payload, or None for a timeout."""

    def __init__(self, timeouts=None):
        self.timeouts_left = dict(timeouts or {})   # match id -> times to fail first
        self.asked_for = []

    def __call__(self, match_id, page_url):
        self.asked_for.append(match_id)
        if self.timeouts_left.get(match_id, 0) > 0:
            self.timeouts_left[match_id] -= 1
            return None
        return match_payload(match_id, PREMIER_LEAGUE, PREMIER_LEAGUE, 10, 11,
                             kickoff="2023-10-21T22:00:00.000Z",
                             league_name="Premier League")


@pytest.fixture
def archive(pipeline, tmp_path):
    """The matches/ directory the pipeline writes into (cwd is tmp_path)."""
    directory = tmp_path / "matches"
    directory.mkdir()
    return directory


def saved_match_id(archive, match_id):
    return json.loads((archive / f"{match_id}.json").read_text())["general"]["matchId"]


def test_listed_match_missing_from_disk_is_saved(pipeline, archive):
    still_missing = pipeline.download_matches([listed(1)], Source())

    assert saved_match_id(archive, 1) == "1"
    assert still_missing == []


def test_match_already_on_disk_is_not_fetched_again(pipeline, archive):
    (archive / "1.json").write_text(json.dumps(
        {"general": {"matchId": "1", "matchName": "downloaded last time"}}))
    source = Source()

    pipeline.download_matches([listed(1), listed(2)], source)

    assert source.asked_for == [2]
    on_disk = json.loads((archive / "1.json").read_text())
    assert on_disk["general"]["matchName"] == "downloaded last time"


def test_match_that_times_out_once_is_tried_again_and_saved(pipeline, archive):
    source = Source(timeouts={1: 1})

    still_missing = pipeline.download_matches([listed(1)], source)

    assert (archive / "1.json").read_text() != "null"
    assert saved_match_id(archive, 1) == "1"
    assert still_missing == []


def test_match_that_never_arrives_is_given_up_on_and_reported(pipeline, archive):
    source = Source(timeouts={1: 99})

    still_missing = pipeline.download_matches([listed(1), listed(2)], source)

    assert still_missing == [1]
    assert not (archive / "1.json").exists()
    assert source.asked_for == [1, 1, 1, 2]   # three attempts, then on to the next
    assert saved_match_id(archive, 2) == "2"


@pytest.mark.parametrize("wrong_payload", [
    match_payload(999, PREMIER_LEAGUE, PREMIER_LEAGUE, 10, 11),   # some other match
    {"error": True, "message": "Not found"},                      # an error body
])
def test_response_that_is_not_the_requested_match_is_not_saved(
        pipeline, archive, wrong_payload):
    still_missing = pipeline.download_matches(
        [listed(1)], lambda match_id, page_url: wrong_payload)

    assert not (archive / "1.json").exists()
    assert still_missing == [1]


def test_fixture_not_played_yet_is_neither_fetched_nor_reported(pipeline, archive):
    source = Source()

    still_missing = pipeline.download_matches([listed(1, played=False)], source)

    assert source.asked_for == []
    assert not (archive / "1.json").exists()
    assert still_missing == []
