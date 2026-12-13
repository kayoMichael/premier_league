"""Matches that come from a season's fixture list instead of a match page.

A game that has not been played has no match page worth fetching, but the
fixture list already knows who plays whom and when. Those entries become
match rows that are not completed; when the game is played, its match page is
ingested under the same id and the row is completed in place.
"""
import json

import pytest

from premier_league.match_statistics.aggregates import build_team_seasons
from tests.unit.match_statistics.support import ingest, listed, match_payload, player_stats

PREMIER_LEAGUE, MLS = 47, 130
EVERTON, FULHAM = (8668, "Everton"), (9879, "Fulham")
KICKOFF = "2026-12-06T14:00:00.000Z"


@pytest.fixture
def fixture_lists(pipeline, tmp_path):
    """Write a season's fixture list the way the scraper saves it."""
    directory = tmp_path / "fixtures"
    directory.mkdir()

    def write(league_id, season, entries):
        (directory / f"{league_id}_{season}.json").write_text(json.dumps(entries))

    return write


def everton_v_fulham(**changes):
    entry = {"played": False, "kickoff": KICKOFF, "round_id": "14",
             "home": EVERTON, "away": FULHAM}
    entry.update(changes)
    return listed(1, **entry)


def match_rows(pipeline):
    return pipeline.conn.execute(
        "SELECT id, home_team_id, away_team_id, kickoff_time_utc, round, status, "
        "is_completed, home_score, away_score FROM matches ORDER BY id").fetchall()


def test_fixture_not_played_yet_becomes_a_match_that_is_not_completed(
        pipeline, fixture_lists):
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham()])

    pipeline.ingest_fixtures()

    assert match_rows(pipeline) == [
        (1, 8668, 9879, KICKOFF, "14", "Not started", 0, None, None)]


def test_fixture_is_filed_under_its_league_season(pipeline, fixture_lists):
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham()])

    pipeline.ingest_fixtures()

    season = pipeline.conn.execute(
        "SELECT s.league_id, s.name FROM matches m JOIN seasons s ON s.id = m.season_id"
    ).fetchall()
    assert season == [(PREMIER_LEAGUE, "2026-2027")]


def test_fixture_not_played_yet_adds_nothing_to_the_league_table(pipeline, fixture_lists):
    ingest(pipeline, match_payload(2, PREMIER_LEAGUE, PREMIER_LEAGUE, 20, 21,
                                   kickoff="2026-12-05T15:00:00.000Z",
                                   league_name="Premier League"))
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham()])
    pipeline.ingest_fixtures()

    build_team_seasons(pipeline.conn)

    teams_in_table = pipeline.conn.execute(
        "SELECT team_id FROM team_seasons ORDER BY team_id").fetchall()
    assert teams_in_table == [(20,), (21,)]


def test_rescheduled_fixture_moves_instead_of_being_duplicated(pipeline, fixture_lists):
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham()])
    pipeline.ingest_fixtures()

    moved_to = "2026-12-07T20:00:00.000Z"
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham(kickoff=moved_to)])
    pipeline.ingest_fixtures()

    assert match_rows(pipeline) == [
        (1, 8668, 9879, moved_to, "14", "Not started", 0, None, None)]


def test_stale_fixture_list_does_not_undo_a_match_that_has_been_played(
        pipeline, fixture_lists):
    # The match page was ingested after the game; the list on disk is older.
    ingest(pipeline, match_payload(
        1, PREMIER_LEAGUE, PREMIER_LEAGUE, EVERTON[0], FULHAM[0], kickoff=KICKOFF,
        league_name="Premier League", score=(2, 1),
        players=[player_stats(900, EVERTON[0], goals=2)]))
    fixture_lists(PREMIER_LEAGUE, "2026-2027", [everton_v_fulham()])

    pipeline.ingest_fixtures()

    played = pipeline.conn.execute(
        "SELECT status, is_completed, home_score, away_score, "
        "(SELECT COUNT(*) FROM appearances a WHERE a.match_id = m.id) "
        "FROM matches m WHERE id = 1").fetchall()
    assert played == [("Full-Time", 1, 2, 1, 1)]


def test_played_match_without_its_match_page_counts_with_the_listed_score(
        pipeline, fixture_lists):
    fixture_lists(PREMIER_LEAGUE, "2026-2027",
                  [everton_v_fulham(played=True, score=(2, 1))])

    pipeline.ingest_fixtures()
    build_team_seasons(pipeline.conn)

    assert match_rows(pipeline) == [
        (1, 8668, 9879, KICKOFF, "14", "Full-Time", 1, 2, 1)]
    winner = pipeline.conn.execute("SELECT winner_team_id FROM matches").fetchall()
    assert winner == [(8668,)]
    table = pipeline.conn.execute(
        "SELECT team_id, played, points FROM team_seasons ORDER BY team_id").fetchall()
    assert table == [(8668, 1, 3), (9879, 1, 0)]


@pytest.mark.parametrize("round_id, stage", [
    ("14", "regular_season"),
    ("1/8", "playoff"),
    ("1/4", "playoff"),
    ("1/2", "playoff"),
    ("final", "playoff"),
])
def test_listed_round_decides_whether_a_fixture_is_a_playoff(
        pipeline, fixture_lists, round_id, stage):
    fixture_lists(MLS, "2026", [everton_v_fulham(round_id=round_id)])

    pipeline.ingest_fixtures()

    assert pipeline.conn.execute("SELECT stage FROM matches").fetchall() == [(stage,)]


def test_fixture_whose_teams_are_not_decided_yet_is_left_out(pipeline, fixture_lists):
    # Copied from the MLS 2026 list: semi-final and final slots before the
    # quarter-finals were played.
    fixture_lists(MLS, "2026", [
        listed(1, played=False, kickoff="2026-12-11T00:30:00.000Z", round_id="1/2",
               home=(6580, "New England Revolution"), away=(1526510, "Winner QF 4")),
        listed(2, played=False, kickoff="2026-12-18T00:30:00.000Z", round_id="final",
               home=(1216848, "Winner SF 1"), away=(1216849, "Winner SF 2")),
    ])

    pipeline.ingest_fixtures()

    assert match_rows(pipeline) == []
    assert pipeline.conn.execute("SELECT name FROM teams").fetchall() == []


def test_listed_fixture_under_a_retired_team_id_is_stored_under_the_current_one(
        pipeline, fixture_lists):
    fixture_lists(MLS, "2016", [listed(
        1, played=False, kickoff="2016-03-20T20:00:00.000Z",
        home=(7949, "FC Dallas"), away=(307692, "Montreal Impact"))])

    pipeline.ingest_fixtures()

    teams = pipeline.conn.execute(
        "SELECT home_team_id, away_team_id FROM matches").fetchall()
    assert teams == [(6399, 161195)]


def test_match_page_of_a_game_not_played_yet_stores_no_score(pipeline):
    ingest(pipeline, match_payload(
        1, PREMIER_LEAGUE, PREMIER_LEAGUE, EVERTON[0], FULHAM[0], kickoff=KICKOFF,
        league_name="Premier League", state="Not started", score=(0, 0)))

    assert match_rows(pipeline) == [
        (1, 8668, 9879, KICKOFF, None, "Not started", 0, None, None)]
