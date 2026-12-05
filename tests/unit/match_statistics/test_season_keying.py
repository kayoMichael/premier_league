"""A season belongs to the competition, not to the stage a match was filed under.

FotMob gives every MLS match parentLeagueId 130, but leagueId varies: one id
per conference for intra-conference games and 130 itself for games between
the conferences. Keying seasons on leagueId split one MLS season into three.
"""
import json

from premier_league.match_statistics.aggregates import build_team_seasons
from tests.unit.match_statistics.support import ingest, match_payload, squad_player

MLS, MLS_CONFERENCE_A, MLS_CONFERENCE_B = 130, 10000001, 10000002
PREMIER_LEAGUE = 47


def seasons(pipeline):
    return pipeline.conn.execute(
        "SELECT league_id, name FROM seasons ORDER BY league_id").fetchall()


def test_mls_matches_from_every_league_id_share_one_season(pipeline):
    ingest(
        pipeline,
        match_payload(1, MLS_CONFERENCE_A, MLS, home=10, away=11),
        match_payload(2, MLS_CONFERENCE_B, MLS, home=20, away=21),
        match_payload(3, MLS, MLS, home=10, away=20),
    )

    assert seasons(pipeline) == [(MLS, "2025")]
    season_ids = pipeline.conn.execute(
        "SELECT DISTINCT season_id FROM matches").fetchall()
    assert len(season_ids) == 1


def test_standings_combine_conference_and_inter_conference_games(pipeline):
    ingest(
        pipeline,
        match_payload(1, MLS_CONFERENCE_A, MLS, home=10, away=11),
        match_payload(2, MLS, MLS, home=10, away=20),
    )
    build_team_seasons(pipeline.conn)

    rows = pipeline.conn.execute(
        "SELECT played, wins, points FROM team_seasons WHERE team_id = 10").fetchall()
    assert rows == [(2, 2, 6)]


def test_team_of_the_week_file_finds_the_season_its_matches_are_in(pipeline, tmp_path):
    ingest(pipeline, match_payload(1, MLS_CONFERENCE_A, MLS, home=10, away=11))
    squad_file = tmp_path / f"{MLS}_2025_TOTS.json"
    squad_file.write_text(json.dumps([squad_player(900, team_id=10)]))

    squad = pipeline.parse_squad(squad_file)

    match_season = pipeline.conn.execute(
        "SELECT season_id FROM matches WHERE id = 1").fetchone()[0]
    assert squad is not None
    assert squad.season_id == match_season


def test_league_that_is_its_own_parent_keeps_its_id(pipeline):
    ingest(pipeline, match_payload(
        1, PREMIER_LEAGUE, PREMIER_LEAGUE, home=10, away=11,
        kickoff="2024-11-02T15:00:00.000Z", league_name="Premier League"))

    assert seasons(pipeline) == [(PREMIER_LEAGUE, "2024-2025")]


def test_match_without_a_parent_league_falls_back_to_its_own_league(pipeline):
    ingest(pipeline, match_payload(
        1, PREMIER_LEAGUE, None, home=10, away=11,
        kickoff="2024-11-02T15:00:00.000Z", league_name="Premier League"))

    assert seasons(pipeline) == [(PREMIER_LEAGUE, "2024-2025")]
