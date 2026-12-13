"""What is recorded for one player in one match."""
import pytest

from premier_league.match_statistics.aggregates import build_player_seasons
from tests.unit.match_statistics.support import (
    goal_event,
    ingest,
    lineup_player,
    match_payload,
    player_stats,
)

PREMIER_LEAGUE = 47
HOME, AWAY = 10, 11
PLAYER = 900

ADDED_IN_2026 = pytest.mark.parametrize("label, key", [
    ("Errors led to shot", "errors_led_to_shot"),
    ("Line breaking passes", "line_breaking_passes"),
])


def league_match(match_id, day, **content):
    return match_payload(match_id, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY,
                         kickoff=f"2026-11-{day:02d}T15:00:00.000Z",
                         league_name="Premier League", **content)


@ADDED_IN_2026
def test_stat_fotmob_added_in_2026_is_stored_for_the_player(pipeline, label, key):
    ingest(pipeline, league_match(
        1, day=7, players=[player_stats(PLAYER, HOME, extra={label: (key, 3)})]))

    stored = pipeline.conn.execute(
        f"SELECT {key} FROM appearances WHERE player_id = ?", (PLAYER,)).fetchall()
    assert stored == [(3,)]


@ADDED_IN_2026
def test_stat_fotmob_added_in_2026_adds_up_over_the_season(pipeline, label, key):
    ingest(
        pipeline,
        league_match(1, day=7, players=[player_stats(PLAYER, HOME, extra={label: (key, 3)})]),
        league_match(2, day=21, players=[player_stats(PLAYER, HOME, extra={label: (key, 2)})]),
    )

    build_player_seasons(pipeline.conn)

    total = pipeline.conn.execute(
        f"SELECT {key} FROM player_seasons WHERE player_id = ?", (PLAYER,)).fetchall()
    assert total == [(5,)]


def stats_flagged_as_unknown(pipeline, label, key):
    bundle = pipeline.parse_match(league_match(
        1, day=7, players=[player_stats(PLAYER, HOME, extra={label: (key, 1)})]))
    return bundle.unmapped_keys


def test_fantasy_assists_is_ignored_instead_of_flagged_as_unknown(pipeline):
    assert stats_flagged_as_unknown(pipeline, "Fantasy assists", "fantasy_assists") == set()


def test_stat_the_pipeline_has_never_seen_is_flagged(pipeline):
    flagged = stats_flagged_as_unknown(pipeline, "Brand new stat", "brand_new_stat")

    assert flagged == {"player:brand_new_stat"}


def test_team_captain_is_marked_and_nobody_else_is(pipeline):
    teammate = 901
    ingest(pipeline, league_match(
        1, day=7,
        players=[player_stats(PLAYER, HOME), player_stats(teammate, HOME)],
        home_lineup=[lineup_player(PLAYER, captain=True), lineup_player(teammate)]))

    captaincy = pipeline.conn.execute(
        "SELECT player_id, captain FROM appearances ORDER BY player_id").fetchall()
    assert captaincy == [(PLAYER, 1), (teammate, None)]


def brace_with_one_penalty(match_id, day):
    return league_match(
        match_id, day=day, score=(2, 0),
        players=[player_stats(PLAYER, HOME, goals=2)],
        events=[goal_event(PLAYER, minute=9, penalty=True, new_score=(1, 0)),
                goal_event(PLAYER, minute=60, new_score=(2, 0))])


def test_goals_from_the_penalty_spot_are_counted_for_the_player(pipeline):
    ingest(pipeline, brace_with_one_penalty(1, day=7))

    stored = pipeline.conn.execute(
        "SELECT goals, penalties_scored FROM appearances WHERE player_id = ?",
        (PLAYER,)).fetchall()
    assert stored == [(2, 1)]


def test_penalties_scored_add_up_over_the_season(pipeline):
    ingest(pipeline, brace_with_one_penalty(1, day=7), brace_with_one_penalty(2, day=21))

    build_player_seasons(pipeline.conn)

    total = pipeline.conn.execute(
        "SELECT goals, penalties_scored FROM player_seasons WHERE player_id = ?",
        (PLAYER,)).fetchall()
    assert total == [(4, 2)]


# --- xG: blank means unknown, zero means zero -------------------------------
# FotMob leaves xG out for a player who took no shots. Stored as-is, a blank
# then means two things: "no xG data for this match" and "he did not shoot".

def expected_goals(pipeline, player_id=PLAYER):
    return pipeline.conn.execute(
        "SELECT xg, npxg, xgot FROM appearances WHERE player_id = ?", (player_id,)).fetchall()


def test_player_with_no_shots_in_a_match_that_has_xg_gets_zero_not_blank(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG",
                                  players=[player_stats(PLAYER, HOME)]))

    assert expected_goals(pipeline) == [(0, 0, 0)]


@pytest.mark.parametrize("coverage", ["ratings", "lower", None])
def test_match_without_xg_coverage_leaves_xg_blank(pipeline, coverage):
    ingest(pipeline, league_match(1, day=7, coverage=coverage,
                                  players=[player_stats(PLAYER, HOME)]))

    assert expected_goals(pipeline) == [(None, None, None)]


def test_substitute_who_never_came_on_keeps_blank_xg(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG",
                                  players=[player_stats(PLAYER, HOME, unused_sub=True)]))

    assert expected_goals(pipeline) == [(None, None, None)]


def test_shots_without_an_xg_value_stay_unknown(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra={"Total shots": ("total_shots", 2)})]))

    xg, npxg, _ = expected_goals(pipeline)[0]
    assert (xg, npxg) == (None, None)


SHOT_OFF_TARGET = {
    "Total shots": ("total_shots", 2),
    "Expected goals (xG)": ("expected_goals", 0.3),
    "xG Non-penalty": ("expected_goals_non_penalty", 0.3),
}


def test_shooter_with_nothing_on_target_gets_zero_xg_on_target(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra=SHOT_OFF_TARGET)]))

    assert expected_goals(pipeline) == [(0.3, 0.3, 0)]


def test_shot_on_target_without_an_xg_on_target_value_stays_unknown(pipeline):
    on_target = dict(SHOT_OFF_TARGET, **{"Shots on target": ("ShotsOnTarget", 1)})
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra=on_target)]))

    assert expected_goals(pipeline) == [(0.3, 0.3, None)]


# --- xA follows the same idea, with its own signal ---------------------------
# FotMob never sends an xA of zero (the smallest it sends is 0.01); a value
# that rounds to 0.00 is left out, like every other zero.

def expected_assists(pipeline, player_id=PLAYER):
    return pipeline.conn.execute(
        "SELECT xa, xg_plus_xa FROM appearances WHERE player_id = ?", (player_id,)).fetchall()


@pytest.mark.parametrize("chances_entry", [
    {"Chances created": ("chances_created", 0)},   # how FotMob usually sends it
    {},                                             # or not at all (goalkeepers)
])
def test_player_who_created_no_chances_gets_zero_xa_not_blank(pipeline, chances_entry):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra=chances_entry)]))

    xa, _ = expected_assists(pipeline)[0]
    assert xa == 0


def test_chance_created_without_an_xa_value_stays_unknown(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra={"Chances created": ("chances_created", 1)})]))

    xa, _ = expected_assists(pipeline)[0]
    assert xa is None


def test_xg_plus_xa_is_zero_when_both_parts_are_zero(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG",
                                  players=[player_stats(PLAYER, HOME)]))

    assert expected_assists(pipeline) == [(0, 0)]


@pytest.mark.parametrize("unknown_part", [
    {"Chances created": ("chances_created", 1)},   # xA unknown, xG a known zero
    {"Total shots": ("total_shots", 2)},           # xG unknown, xA a known zero
])
def test_xg_plus_xa_stays_unknown_when_either_part_is(pipeline, unknown_part):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra=unknown_part)]))

    _, xg_plus_xa = expected_assists(pipeline)[0]
    assert xg_plus_xa is None


def test_xa_values_fotmob_did_send_are_kept_as_sent(pipeline):
    ingest(pipeline, league_match(1, day=7, coverage="xG", players=[
        player_stats(PLAYER, HOME, extra={
            "Expected assists (xA)": ("expected_assists", 0.12),
            "xG + xA": ("xg_and_xa", 0.12),
        })]))

    assert expected_assists(pipeline) == [(0.12, 0.12)]


@pytest.mark.parametrize("coverage, never_came_on", [
    ("ratings", False),   # the match has no xG or xA at all
    ("xG", True),         # an unused substitute has no stats at all
])
def test_xa_stays_blank_where_xg_does(pipeline, coverage, never_came_on):
    ingest(pipeline, league_match(1, day=7, coverage=coverage, players=[
        player_stats(PLAYER, HOME, unused_sub=never_came_on)]))

    assert expected_assists(pipeline) == [(None, None)]


def test_goals_prevented_is_never_filled_in(pipeline):
    # Unlike xG and xA, FotMob only started sending this for most keepers in
    # 2024-25, so a blank in an xG match means "not measured", not zero.
    ingest(pipeline, league_match(1, day=7, coverage="xG",
                                  players=[player_stats(PLAYER, HOME)]))

    stored = pipeline.conn.execute("SELECT goals_prevented FROM appearances").fetchall()
    assert stored == [(None,)]


# --- non-penalty xG for a player whose only shot was a penalty ---------------
# FotMob sends his xG (0.79, the penalty) and leaves non-penalty xG out,
# because it is zero.

ONE_SHOT_WORTH_A_PENALTY = {
    "Total shots": ("total_shots", 1),
    "Expected goals (xG)": ("expected_goals", 0.79),
}


def xg_and_non_penalty_xg(pipeline):
    return pipeline.conn.execute(
        "SELECT xg, npxg FROM appearances WHERE player_id = ?", (PLAYER,)).fetchall()


def test_player_whose_only_shot_was_a_scored_penalty_has_zero_non_penalty_xg(pipeline):
    ingest(pipeline, league_match(
        1, day=7, coverage="xG",
        players=[player_stats(PLAYER, HOME, goals=1, extra=ONE_SHOT_WORTH_A_PENALTY)],
        events=[goal_event(PLAYER, minute=9, penalty=True)]))

    assert xg_and_non_penalty_xg(pipeline) == [(0.79, 0)]


def test_player_whose_only_shot_was_a_missed_penalty_has_zero_non_penalty_xg(pipeline):
    missed = dict(ONE_SHOT_WORTH_A_PENALTY, **{"Missed penalty": ("missed_penalty", 1)})
    ingest(pipeline, league_match(
        1, day=7, coverage="xG", players=[player_stats(PLAYER, HOME, extra=missed)]))

    assert xg_and_non_penalty_xg(pipeline) == [(0.79, 0)]


def test_ordinary_shot_without_a_non_penalty_value_stays_unknown(pipeline):
    ordinary = {"Total shots": ("total_shots", 1), "Expected goals (xG)": ("expected_goals", 0.09)}
    ingest(pipeline, league_match(
        1, day=7, coverage="xG", players=[player_stats(PLAYER, HOME, extra=ordinary)]))

    assert xg_and_non_penalty_xg(pipeline) == [(0.09, None)]


def test_penalty_plus_another_shot_leaves_non_penalty_xg_unknown(pipeline):
    two_shots = {"Total shots": ("total_shots", 2), "Expected goals (xG)": ("expected_goals", 0.9)}
    ingest(pipeline, league_match(
        1, day=7, coverage="xG",
        players=[player_stats(PLAYER, HOME, goals=1, extra=two_shots)],
        events=[goal_event(PLAYER, minute=9, penalty=True)]))

    assert xg_and_non_penalty_xg(pipeline) == [(0.9, None)]
