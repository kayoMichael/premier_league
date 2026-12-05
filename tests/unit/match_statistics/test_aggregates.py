"""Which matches the season aggregates count, and for whom."""
import pytest

from premier_league.match_statistics.aggregates import (
    build_player_seasons,
    build_team_seasons,
)
from tests.unit.match_statistics.support import ingest, match_payload, player_stats

MLS, MLS_CONFERENCE_A = 130, 10000001
SERIE_A = 55
HOME, AWAY = 10, 11
OTHER_HOME, OTHER_AWAY = 20, 21
SCORER = 900


def ordinary_league_match(league_id, league_name, kickoff):
    """A plain full-time game between two other teams, so the season has a table."""
    return match_payload(99, league_id, league_id, OTHER_HOME, OTHER_AWAY,
                         kickoff=kickoff, league_name=league_name)


def rebuild_player_seasons(pipeline):
    build_player_seasons(pipeline.conn)


def rebuild_team_seasons(pipeline):
    build_team_seasons(pipeline.conn)


def table_row(pipeline, team_id):
    return pipeline.conn.execute(
        "SELECT played, points, form, average_rating FROM team_seasons WHERE team_id = ?",
        (team_id,)).fetchall()


def player_season_goals(pipeline, player_id):
    return pipeline.conn.execute(
        "SELECT goals FROM player_seasons WHERE player_id = ?", (player_id,)).fetchall()


@pytest.mark.parametrize("state", ["Pen 4 - 1", "After extra time"])
def test_goal_in_a_match_settled_beyond_ninety_minutes_counts_in_the_player_season(
        pipeline, state):
    ingest(pipeline, match_payload(
        1, MLS_CONFERENCE_A, MLS, HOME, AWAY,
        league_name="Major League Soccer Playoff", state=state, score=(1, 1),
        players=[player_stats(SCORER, HOME, goals=1)]))

    rebuild_player_seasons(pipeline)

    assert player_season_goals(pipeline, SCORER) == [(1,)]


def test_abandoned_match_does_not_count_in_the_player_season(pipeline):
    # FotMob marks an abandoned match finished AND cancelled; it is replayed
    # later as its own fixture, so counting it would count the game twice.
    ingest(pipeline, match_payload(
        1, SERIE_A, SERIE_A, HOME, AWAY, kickoff="2021-08-22T18:45:00.000Z",
        league_name="Serie A", state="Abandoned",
        players=[player_stats(SCORER, HOME, goals=1)]))

    rebuild_player_seasons(pipeline)

    assert player_season_goals(pipeline, SCORER) == []


@pytest.mark.parametrize("state, placeholder_score", [
    ("Cancelled", (0, 0)),   # never played; FotMob still sends 0-0
    ("Postponed", (0, 0)),
    ("Abandoned", (1, 0)),   # replayed later as a separate fixture
])
def test_fixture_without_a_standing_result_is_left_out_of_the_table(
        pipeline, state, placeholder_score):
    kickoff = "2020-04-26T18:00:00.000Z"
    ingest(
        pipeline,
        ordinary_league_match(SERIE_A, "Serie A", kickoff),
        match_payload(1, SERIE_A, SERIE_A, HOME, AWAY, kickoff=kickoff,
                      league_name="Serie A", state=state, score=placeholder_score),
    )

    rebuild_team_seasons(pipeline)

    assert table_row(pipeline, HOME) == []
    assert table_row(pipeline, OTHER_HOME) == [(1, 3, "W", None)]


def test_table_counts_a_completed_match_whatever_its_status_label(pipeline):
    kickoff = "2024-11-24T03:30:00.000Z"
    ingest(
        pipeline,
        ordinary_league_match(SERIE_A, "Serie A", kickoff),
        match_payload(1, SERIE_A, SERIE_A, HOME, AWAY, kickoff=kickoff,
                      league_name="Serie A", state="After extra time", score=(2, 1),
                      players=[player_stats(SCORER, HOME, goals=2, rating=8.0)]),
    )

    rebuild_team_seasons(pipeline)

    assert table_row(pipeline, HOME) == [(1, 3, "W", 8.0)]


@pytest.mark.parametrize("league_id, parent_id, league_name, playoff_name, dates", [
    (SERIE_A, SERIE_A, "Serie A", "Serie A Relegation Playoff",
     ("2023-06-04T19:00:00.000Z", "2023-06-11T18:45:00.000Z")),
    (MLS_CONFERENCE_A, MLS, "Major League Soccer", "Major League Soccer Playoff",
     ("2024-10-19T22:00:00.000Z", "2024-11-09T23:00:00.000Z")),
    (MLS, MLS, "Major League Soccer", "Major League Soccer Championship Playoff",
     ("2020-07-23T00:00:00.000Z", "2020-07-26T00:30:00.000Z")),
])
def test_playoff_result_does_not_change_the_league_table(
        pipeline, league_id, parent_id, league_name, playoff_name, dates):
    league_game, playoff_game = dates
    ingest(
        pipeline,
        match_payload(1, league_id, parent_id, HOME, AWAY, kickoff=league_game,
                      league_name=league_name, score=(1, 0),
                      players=[player_stats(SCORER, HOME, goals=1, rating=8.0)]),
        match_payload(2, league_id, parent_id, HOME, AWAY, kickoff=playoff_game,
                      league_name=playoff_name, score=(1, 3),
                      players=[player_stats(SCORER, HOME, goals=1, rating=6.0)]),
    )

    rebuild_team_seasons(pipeline)

    assert table_row(pipeline, HOME) == [(1, 3, "W", 8.0)]
    assert table_row(pipeline, AWAY) == [(1, 0, "L", None)]


def test_group_games_of_the_2020_mls_tournament_count_in_the_table(pipeline):
    # MLS is Back group-stage results counted toward the 2020 regular-season
    # standings; only its knockout rounds ("Championship Playoff") did not.
    ingest(pipeline, match_payload(
        1, MLS_CONFERENCE_A, MLS, HOME, AWAY, kickoff="2020-07-09T00:00:00.000Z",
        league_name="Major League Soccer Grp. A", score=(2, 1)))

    rebuild_team_seasons(pipeline)

    assert table_row(pipeline, HOME) == [(1, 3, "W", None)]


def cancelled_fixture():
    return match_payload(1, SERIE_A, SERIE_A, HOME, AWAY, kickoff="2020-04-26T18:00:00.000Z",
                         league_name="Serie A", state="Cancelled", score=(0, 0))


def test_rebuilding_the_table_with_no_league_games_writes_nothing(pipeline):
    ingest(pipeline, cancelled_fixture())

    rows_written = build_team_seasons(pipeline.conn)

    assert rows_written == 0
    assert table_row(pipeline, HOME) == []


def test_table_is_cleared_when_its_only_league_game_stops_counting(pipeline):
    ingest(pipeline, match_payload(1, SERIE_A, SERIE_A, HOME, AWAY, league_name="Serie A",
                                   kickoff="2020-04-26T18:00:00.000Z"))
    build_team_seasons(pipeline.conn)
    assert table_row(pipeline, HOME) == [(1, 3, "W", None)]

    ingest(pipeline, cancelled_fixture())  # the same fixture, re-scraped as void
    build_team_seasons(pipeline.conn)

    assert table_row(pipeline, HOME) == []
