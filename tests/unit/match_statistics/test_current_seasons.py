"""Which season each league is in on a given day: the seasons an update refreshes."""
from datetime import date

import pytest

from premier_league.match_statistics.utils.helper import current_seasons


def test_in_december_europe_is_mid_season_and_mls_is_finishing_its_year():
    assert current_seasons(date(2026, 12, 5)) == [
        ("la liga", "2026-2027"),
        ("premier league", "2026-2027"),
        ("serie a", "2026-2027"),
        ("bundesliga", "2026-2027"),
        ("ligue 1", "2026-2027"),
        ("mls", "2026"),
    ]


@pytest.mark.parametrize("today, premier_league, mls", [
    (date(2027, 3, 1), "2026-2027", "2027"),    # MLS has started its new year
    (date(2027, 6, 30), "2026-2027", "2027"),   # the last day before Europe turns over
    (date(2027, 7, 1), "2027-2028", "2027"),    # next season's European fixtures are out
])
def test_each_league_turns_over_on_its_own_calendar(today, premier_league, mls):
    seasons = dict(current_seasons(today))

    assert (seasons["premier league"], seasons["mls"]) == (premier_league, mls)
