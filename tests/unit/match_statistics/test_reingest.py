"""Ingesting a match the database already holds.

A weekly update re-ingests into the existing database, so the cost of
replacing one match must not depend on how many other matches are stored.
It once did: refreshing an archive of 24,000 matches took about two hours
instead of three minutes.
"""
from tests.unit.match_statistics.support import (
    goal_event,
    ingest,
    match_payload,
    player_stats,
    shot,
)

PREMIER_LEAGUE = 47
HOME, AWAY = 10, 11
SCORER = 900
EVENTS_PER_MATCH, SHOTS_PER_MATCH = 10, 30


def played_match(match_id):
    """A finished game with a full timeline and shot map."""
    return match_payload(
        match_id, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY,
        kickoff="2024-11-02T15:00:00.000Z", league_name="Premier League",
        players=[player_stats(SCORER, HOME, goals=EVENTS_PER_MATCH)],
        events=[goal_event(SCORER, minute=5 + 8 * i, new_score=(i + 1, 0))
                for i in range(EVENTS_PER_MATCH)],
        shots=[shot(match_id * 1000 + i, SCORER, HOME, minute=3 * i)
               for i in range(SHOTS_PER_MATCH)])


def work_to_ingest_again(pipeline, payload):
    """How much work SQLite does to ingest `payload` once more, counted in
    hundreds of its own virtual-machine instructions. Unlike a stopwatch,
    this is the same on every run and every machine."""
    ticks = 0

    def tick():
        nonlocal ticks
        ticks += 1

    pipeline.conn.set_progress_handler(tick, 100)
    try:
        ingest(pipeline, payload)
    finally:
        pipeline.conn.set_progress_handler(None, 100)
    return ticks


def test_replacing_a_match_costs_the_same_however_many_matches_are_stored(pipeline):
    match = played_match(1)
    ingest(pipeline, match, played_match(2))
    in_a_small_database = work_to_ingest_again(pipeline, match)

    ingest(pipeline, *(played_match(match_id) for match_id in range(3, 63)))
    in_a_large_database = work_to_ingest_again(pipeline, match)

    assert in_a_large_database < in_a_small_database * 1.5


def test_replacing_a_match_leaves_exactly_one_copy_of_its_timeline_and_shots(pipeline):
    match = played_match(1)
    ingest(pipeline, match, played_match(2))

    ingest(pipeline, match)

    stored = pipeline.conn.execute(
        "SELECT (SELECT COUNT(*) FROM match_events WHERE match_id = 1), "
        "(SELECT COUNT(*) FROM shots WHERE match_id = 1), "
        "(SELECT COUNT(*) FROM match_events), (SELECT COUNT(*) FROM shots)").fetchone()
    assert stored == (EVENTS_PER_MATCH, SHOTS_PER_MATCH,
                      2 * EVENTS_PER_MATCH, 2 * SHOTS_PER_MATCH)
