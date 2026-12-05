"""Static league-season shape, for validating ingest completeness.

Derived from FotMob's `fixtureInfo` (overview page) across 2016-2026 and
cross-checked against the ingested match data.

This is deliberately NOT the source for fetching team-of-the-week rounds.
Round ids are not always numeric — Serie A 2022-2023 has a `final` round and
MLS adds `1/16`, `1/8`, `1/4`, `1/2`, `final` — so looping `1..rounds` would
silently skip them. Call the team-of-the-week `rounds` endpoint for that
(see SEASON_AWARDS_URL) and iterate the ids it returns.

What this IS for: asserting that a season landed the matches it should have.
PL 2021-2022 ingested 374 of 380 with no error raised; a check against this
table turns that from invisible into a one-line failure.
"""
from typing import Optional

# league -> {"default": (regular_rounds, teams), "<season>": override}
# regular_rounds counts numeric rounds only; None = the league has no round
# structure in FotMob (MLS is a conference + playoff bracket, so matchRound
# is NULL there and fixtureInfo.rounds comes back empty).
LEAGUE_SEASON_SHAPE: dict[str, dict[str, tuple[Optional[int], int]]] = {
    "premier league": {"default": (38, 20)},
    "la liga":        {"default": (38, 20)},
    "serie a":        {"default": (38, 20)},
    "bundesliga":     {"default": (34, 18)},
    "ligue 1": {
        "default":   (38, 20),
        # Ligue 1 downsized from 20 to 18 clubs in 2023-24
        "2023-2024": (34, 18),
        "2024-2025": (34, 18),
        "2025-2026": (34, 18),
    },
    "mls": {
        # no rounds; team counts track the league's expansion
        "default":   (None, 29),
        "2016": (None, 20), "2017": (None, 22), "2018": (None, 23),
        "2019": (None, 24), "2020": (3,    26), "2021": (None, 27),
        "2022": (None, 28), "2025": (34,   30),
    },
}

# Seasons where the real match count legitimately differs from the formula,
# counting only matches with is_completed = 1. Check before calling a mismatch a bug.
KNOWN_EXCEPTIONS: dict[tuple[str, str], str] = {
    ("serie a", "2022-2023"):
        "39th round 'final' (relegation playoff) -> 381 completed, not 380",
    ("ligue 1", "2019-2020"):
        "COVID abandonment: 38 rounds scheduled, 28 played -> 279 completed",
}

# Gaps in the ingested data, not in the league: (league, season) -> note.
# Empty since the re-scrape of 2026-12, which recovered 14 matches that a
# single timeout had dropped (PL 2021-2022, Ligue 1 2024-2025 and 2025-2026,
# MLS 2016 and 2023). scrape_matches() now returns any new gap it leaves.
KNOWN_INGEST_GAPS: dict[tuple[str, str], str] = {}


# Leagues that play a balanced double round-robin, where match count follows
# from team count. MLS is excluded: it uses an unbalanced conference schedule
# (2025 played 540, not the 30*29=870 a round-robin would imply).
BALANCED_ROUND_ROBIN = {"premier league", "la liga", "serie a", "bundesliga", "ligue 1"}


def shape_for(league: str, season: str) -> Optional[tuple[Optional[int], int]]:
    """(regular_rounds, teams) for a league-season, or None if unknown."""
    table = LEAGUE_SEASON_SHAPE.get(league.lower().strip())
    if not table:
        return None
    return table.get(season, table.get("default"))


def expected_matches(league: str, season: str) -> Optional[int]:
    """Double round-robin: teams * (teams - 1). None for unknown leagues and
    for leagues without a balanced schedule (MLS)."""
    league = league.lower().strip()
    if league not in BALANCED_ROUND_ROBIN:
        return None
    shape = shape_for(league, season)
    if not shape or shape[0] is None:
        return None
    return shape[1] * (shape[1] - 1)


def round_ids(league: str, season: str) -> list[str]:
    """The numeric round ids as strings: ['1', '2', ... '38'].

    For checking ingested matches round by round, so these are only the
    rounds that `matches.round` can actually be joined on:

      * Regular season only. Playoff rounds have non-numeric ids ('final',
        '1/2', '1/4') that cannot be generated from a count.
      * Empty for MLS — FotMob leaves matchRound NULL there, so even though
        the league has rounds, no ingested match carries one.

    To iterate rounds for fetching team-of-the-week, do NOT use this: call
    the `rounds` endpoint and iterate the ids it returns.
    """
    league = league.lower().strip()
    if league not in BALANCED_ROUND_ROBIN:
        return []
    shape = shape_for(league, season)
    if not shape or shape[0] is None:
        return []
    return [str(i) for i in range(1, shape[0] + 1)]
