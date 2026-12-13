"""The pitch position a starter is given, from where FotMob draws him.

FotMob sends no position name, only each starter's place in its pitch
layout: y is depth from his own goal, x runs from the right flank (low) to
the left (high). The coordinates below are the ones the archive actually
contains for each shape.
"""
import json

from tests.unit.match_statistics.support import (
    ingest,
    lineup_player,
    match_payload,
    player_stats,
    squad_player,
)

PREMIER_LEAGUE = 47
HOME, AWAY = 10, 11

BACK_THREE = [(0.21, 0.29), (0.5, 0.36), (0.79, 0.29)]


def positions_given(pipeline, placements):
    """Field one starter at each (x, y) and return their positions in order."""
    ids = range(901, 901 + len(placements))
    ingest(pipeline, match_payload(
        1, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY,
        kickoff="2024-11-02T15:00:00.000Z", league_name="Premier League",
        home_lineup=[lineup_player(i, x=x, y=y) for i, (x, y) in zip(ids, placements)],
        players=[player_stats(i, HOME) for i in ids]))
    return [row[0] for row in pipeline.conn.execute(
        "SELECT lineup_position FROM appearances ORDER BY player_id")]


def test_back_three_is_three_centre_backs(pipeline):
    assert positions_given(pipeline, BACK_THREE) == ["CB", "CB", "CB"]


def test_flanks_of_a_midfield_or_forward_three_are_still_wide_players(pipeline):
    # x = 0.21 / 0.79 is a centre-back in a back three, but further up the
    # pitch the same x is the wide player of a three.
    midfield_three = [(0.21, 0.61), (0.5, 0.61), (0.79, 0.61)]
    front_three = [(0.21, 0.87), (0.5, 0.87), (0.79, 0.87)]

    assert positions_given(pipeline, midfield_three + front_three) == [
        "RM", "CM", "LM", "RF", "ST", "LF"]


def test_back_four_keeps_its_full_backs(pipeline):
    back_four = [(0.12, 0.29), (0.38, 0.29), (0.62, 0.29), (0.88, 0.29)]

    assert positions_given(pipeline, back_four) == ["RB", "CB", "CB", "LB"]


def test_back_five_is_three_centre_backs_between_two_wide_defenders(pipeline):
    back_five = [(0.11, 0.37), (0.3, 0.29), (0.5, 0.29), (0.69, 0.29), (0.89, 0.37)]

    assert positions_given(pipeline, back_five) == ["RB", "CB", "CB", "CB", "LB"]


def test_back_three_in_a_team_of_the_week_is_three_centre_backs(pipeline, tmp_path):
    ingest(pipeline, match_payload(1, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY,
                                   kickoff="2024-11-02T15:00:00.000Z",
                                   league_name="Premier League"))
    # the keeper and defenders of a real 3-4-3 squad (totw/130_2025_1-8.json)
    squad_file = tmp_path / f"{PREMIER_LEAGUE}_2024-2025_12.json"
    squad_file.write_text(json.dumps([
        squad_player(900, HOME, x=0.5, y=0.1),
        squad_player(901, HOME, x=0.21, y=0.357),
        squad_player(902, HOME, x=0.5, y=0.357),
        squad_player(903, HOME, x=0.79, y=0.357),
    ]))

    squad = pipeline.parse_squad(squad_file)

    assert [player.position for player in squad.players] == ["GK", "CB", "CB", "CB"]
