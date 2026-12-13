"""How many games a player played in a season.

FotMob lists everyone in the matchday squad, including substitutes who never
left the bench, and the pipeline keeps a row for each. Being in the squad is
not playing: a season's appearances count only the games he took part in.
"""
from premier_league.match_statistics.aggregates import build_player_seasons
from tests.unit.match_statistics.support import (
    bench_player,
    ingest,
    lineup_player,
    match_payload,
    player_stats,
)

PREMIER_LEAGUE = 47
HOME, AWAY = 10, 11
PLAYER = 900


def game(match_id, day, **content):
    return match_payload(match_id, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY,
                         kickoff=f"2024-11-{day:02d}T15:00:00.000Z",
                         league_name="Premier League", **content)


def started(match_id, day):
    return game(match_id, day, home_lineup=[lineup_player(PLAYER)],
                players=[player_stats(PLAYER, HOME, minutes=90)])


def came_off_the_bench(match_id, day, *, minutes=30):
    return game(match_id, day, home_bench=[bench_player(PLAYER, came_on=60)],
                players=[player_stats(PLAYER, HOME, minutes=minutes)])


def stayed_on_the_bench(match_id, day):
    return game(match_id, day, home_bench=[bench_player(PLAYER)],
                players=[player_stats(PLAYER, HOME, unused_sub=True)])


def season_counts(pipeline):
    build_player_seasons(pipeline.conn)
    return pipeline.conn.execute(
        "SELECT appearances, starts, substitute_appearances FROM player_seasons "
        "WHERE player_id = ?", (PLAYER,)).fetchall()


def test_game_spent_on_the_bench_is_not_an_appearance(pipeline):
    ingest(pipeline, started(1, day=2), stayed_on_the_bench(2, day=9))

    appearances, _, _ = season_counts(pipeline)[0]
    assert appearances == 1


def test_bench_game_is_not_a_substitute_appearance_either(pipeline):
    ingest(pipeline, started(1, day=2), came_off_the_bench(2, day=9),
           stayed_on_the_bench(3, day=23))

    assert season_counts(pipeline) == [(2, 1, 1)]


def test_substitute_who_came_on_too_late_for_minutes_still_made_an_appearance(pipeline):
    ingest(pipeline, came_off_the_bench(1, day=2, minutes=None))

    assert season_counts(pipeline) == [(1, 0, 1)]


def test_starter_with_no_minutes_recorded_still_made_an_appearance(pipeline):
    ingest(pipeline, game(1, day=2, home_lineup=[lineup_player(PLAYER)],
                          players=[player_stats(PLAYER, HOME, minutes=None)]))

    assert season_counts(pipeline) == [(1, 1, 0)]


def test_player_missing_from_the_lineup_counts_if_he_has_minutes(pipeline):
    # 941 rows in the archive: stats with minutes, but no lineup entry, so
    # nobody knows whether he started. An appearance, but not of either kind.
    ingest(pipeline, game(1, day=2, players=[player_stats(PLAYER, HOME, minutes=25)]))

    assert season_counts(pipeline) == [(1, 0, 0)]


def test_player_who_never_left_the_bench_all_season_has_no_appearances(pipeline):
    ingest(pipeline, stayed_on_the_bench(1, day=2), stayed_on_the_bench(2, day=9))

    assert season_counts(pipeline) == [(0, 0, 0)]
