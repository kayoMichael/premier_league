"""A club FotMob filed under two team ids is one club in the database.

Twelve MLS 2016 matches carry a retired id for FC Dallas or Montreal in every
part of the payload, so nothing in the file itself points to the current id.
"""
import pytest

from premier_league.match_statistics.aggregates import (
    build_player_seasons,
    build_team_seasons,
)
from tests.unit.match_statistics.support import ingest, match_payload, player_stats

MLS = 130
OPPONENT_A, OPPONENT_B, OPPONENT_C = 20, 21, 22
SCORER = 900

RETIRED_IDS = pytest.mark.parametrize("club, retired_id", [
    (6399, 7949),        # FC Dallas
    (161195, 307692),    # CF Montreal, then "Montreal Impact"
])


def mls_2016_match(match_id, home, away, day, **kwargs):
    return match_payload(match_id, MLS, MLS, home, away,
                         kickoff=f"2016-03-{day:02d}T20:00:00.000Z", **kwargs)


@RETIRED_IDS
def test_club_filed_under_a_retired_team_id_has_one_row_in_the_table(
        pipeline, club, retired_id):
    ingest(
        pipeline,
        mls_2016_match(1, club, OPPONENT_A, day=6),                        # home win
        mls_2016_match(2, retired_id, OPPONENT_B, day=13),                 # home win
        mls_2016_match(3, OPPONENT_C, retired_id, day=20, score=(0, 1)),   # away win
    )

    build_team_seasons(pipeline.conn)

    rows = pipeline.conn.execute(
        "SELECT team_id, played, points FROM team_seasons WHERE team_id IN (?, ?)",
        (club, retired_id)).fetchall()
    assert rows == [(club, 3, 9)]


def two_goals_for_one_club(club, retired_id):
    """The scorer nets once in a match under each id."""
    return (
        mls_2016_match(1, club, OPPONENT_A, day=6,
                       players=[player_stats(SCORER, club, goals=1)]),
        mls_2016_match(2, retired_id, OPPONENT_B, day=13,
                       players=[player_stats(SCORER, retired_id, goals=1)]),
    )


@RETIRED_IDS
def test_player_stats_recorded_under_a_retired_team_id_belong_to_the_club(
        pipeline, club, retired_id):
    ingest(pipeline, *two_goals_for_one_club(club, retired_id))

    build_player_seasons(pipeline.conn)

    rows = pipeline.conn.execute(
        "SELECT team_id, goals FROM player_seasons WHERE player_id = ?",
        (SCORER,)).fetchall()
    assert rows == [(club, 2)]


@RETIRED_IDS
def test_retired_team_id_is_not_stored_as_a_team(pipeline, club, retired_id):
    ingest(pipeline, *two_goals_for_one_club(club, retired_id))

    stored = pipeline.conn.execute(
        "SELECT id FROM teams WHERE id IN (?, ?)", (club, retired_id)).fetchall()
    assert stored == [(club,)]
