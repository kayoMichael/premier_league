from datetime import datetime
from typing import Optional
from urllib.parse import urlencode

MATCH_STATISTICS_LEAGUE = ["la liga", "premier league", "serie a", "bundesliga", "ligue 1", "mls"]


class PredictorURL:
    BASE_URLS = {
        "premier league": "https://fbref.com/en/comps/9/{SEASON}/schedule/{SEASON}-Premier-League-Scores-and-Fixtures",
        "la liga": "https://fbref.com/en/comps/12/{SEASON}/schedule/{SEASON}-La-Liga-Scores-and-Fixtures",
        "serie a": "https://fbref.com/en/comps/11/{SEASON}/schedule/{SEASON}-Serie-A-Scores-and-Fixtures",
        "ligue 1": "https://fbref.com/en/comps/13/{SEASON}/schedule/{SEASON}-League-1-Scores-and-Fixtures",
        "fußball-bundesliga": "https://fbref.com/en/comps/20/{SEASON}/schedule/{SEASON}-Bundesliga-Scores-and-Fixtures",
        "efl championship": "https://fbref.com/en/comps/10/{SEASON}/schedule/{SEASON}-Championship-Scores-and-Fixtures",
    }

    @classmethod
    def get(cls, season: str, league: str) -> str:
        """Returns all formatted URLs for the given season."""
        if league.lower() not in cls.BASE_URLS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.BASE_URLS.keys())}"
            )
        return cls.BASE_URLS[league.lower()].format(SEASON=season)

class MatchUrl:
    BASE_URLS = {
        "premier league": "https://www.fotmob.com/leagues/47/{TYPE}/premier-league",
        "la liga": "https://www.fotmob.com/leagues/87/{TYPE}/laliga",
        "serie a": "https://www.fotmob.com/leagues/55/{TYPE}/serie",
        "ligue 1": "https://www.fotmob.com/leagues/53/{TYPE}/ligue-1",
        "bundesliga": "https://www.fotmob.com/leagues/54/{TYPE}/bundesliga",
        "mls": "https://www.fotmob.com/leagues/130/{TYPE}/mls"
    }

    @classmethod
    def get(cls, league: str, page_type: str) -> str:
        """Returns all formatted URLs for the given season."""
        if league.lower() not in cls.BASE_URLS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.BASE_URLS.keys())}"
            )
        return cls.BASE_URLS[league.lower()].format(TYPE=page_type)


class RANKING_URL:
    BASE_URLS = {
        "premier league": {
            1992: "https://en.wikipedia.org/wiki/{SEASON}_Premier_League",
            1947: "https://en.wikipedia.org/wiki/{SEASON}_Football_League_First_Division",
        },
        "la liga": {1929: "https://en.wikipedia.org/wiki/{SEASON}_La_Liga"},
        "serie a": {1929: "https://en.wikipedia.org/wiki/{SEASON}_Serie_A"},
        "ligue 1": {
            2002: "https://en.wikipedia.org/wiki/{SEASON}_Ligue_1",
            1945: "https://en.wikipedia.org/wiki/{SEASON}_French_Division_1",
        },
        "bundesliga": {1963: "https://en.wikipedia.org/wiki/{SEASON}_Bundesliga"},
    }

    @classmethod
    def get(cls, league: str, target_season: Optional[str]) -> str:
        """Returns all formatted URLs for the given season."""
        league = league.strip()
        if league not in cls.BASE_URLS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.BASE_URLS.keys())}"
            )
        if target_season is None:
            # No season provided means the current season, which always maps
            # to the most recent (highest-key) URL template for the league.
            latest_season = max(cls.BASE_URLS[league].keys())
            return cls.BASE_URLS[league][latest_season]
        if target_season[0:4].isdigit():
            target_season = int(target_season[0:4])
            if target_season > datetime.now().year:
                raise ValueError("Season should be in the past")

            seasons = cls.BASE_URLS[league].keys()
            if min(seasons) > target_season:
                raise ValueError(
                    f"Class Does not Support Season that is less than {min(seasons)}"
                )
            if 1939 <= target_season <= 1945:
                raise ValueError("Class Does not Support WWII soccer seasons.")
            for season in seasons:
                if target_season >= season:
                    return cls.BASE_URLS[league][season]
        else:
            raise ValueError("Season should be in the format 'YYYY-YYYY'")


class PLAYERS_URL:
    BASE_URLS = {
        "premier league": "https://www.worldfootball.net/{type}/eng-premier-league-{SEASON}/",
        "la liga": "https://www.worldfootball.net/{type}/esp-primera-division-{SEASON}/",
        "serie a": "https://www.worldfootball.net/{type}/ita-serie-a-{SEASON}/",
        "ligue 1": "https://www.worldfootball.net/{type}/fra-ligue-1-{SEASON}/",
        "bundesliga": "https://www.worldfootball.net/{type}/bundesliga-{SEASON}/",
    }
    DATA_TYPE = {
        "G": "scorer",
        "A": "assists",
    }

    @classmethod
    def get(cls, league: str, data_type: str) -> str:
        """Returns all formatted URLs for the given season."""
        if league not in cls.BASE_URLS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.BASE_URLS.keys())}"
            )
        elif data_type not in ["G", "A"]:
            raise ValueError(
                f"Type {data_type} not found. The Available Types are: G, A"
            )
        return cls.BASE_URLS[league].replace("{type}", cls.DATA_TYPE[data_type.upper()])


class TRANSFERS_URL:
    BASE_URLS = {
        "premier league": "https://www.worldfootball.net/transfers/eng-premier-league-{SEASON}/",
        "la liga": "https://www.worldfootball.net/transfers/esp-primera-division-{SEASON}/",
        "serie a": "https://www.worldfootball.net/transfers/ita-serie-a-{SEASON}/",
        "ligue 1": "https://www.worldfootball.net/transfers/fra-ligue-1-{SEASON}/",
        "bundesliga": "https://www.worldfootball.net/transfers/bundesliga-{SEASON}/",
    }

    @classmethod
    def get(cls, league: str) -> str:
        """Returns all formatted URLs for the given season."""
        if league not in cls.BASE_URLS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.BASE_URLS.keys()).title()}"
            )
        return cls.BASE_URLS[league]


class SEASON_AWARDS_URL:
    """FotMob's team-of-the-week API, which also serves Team of the Season
    under roundId='TOTS'.

    These are undocumented endpoints the web app calls client-side: the page
    HTML carries only a `hasTotw` boolean, so the squads cannot be scraped
    from the rendered page. Plain HTTP works — no browser, no auth header.

    Two quirks worth knowing:
      * The season parameter is slash-separated ('2025/2026'), unlike the
        dashes used elsewhere in this module. Calendar-year leagues take a
        bare year. urlencode() handles the %2F.
      * An empty `team` response is ambiguous — a completed season with no
        data (MLS before 2025) and an in-progress season whose TOTS has not
        been awarded both return []. Use `rounds` to tell them apart: a live
        season lists rounds without a TOTS entry, a gap season returns null.
    """

    BASE_URL = "https://www.fotmob.com/api/data/team-of-the-week/{PAGE}"
    LEAGUE_IDS = {
        "premier league": 47,
        "la liga": 87,
        "serie a": 55,
        "ligue 1": 53,
        "bundesliga": 54,
        "mls": 130,
    }
    # leagues whose season is a single calendar year, not a cross-year pair
    CALENDAR_YEAR_LEAGUES = {"mls"}
    PAGE_TYPES = ("team", "rounds")
    TEAM_OF_THE_SEASON = "TOTS"

    @classmethod
    def _season_param(cls, league: str, season: str) -> str:
        """'2025-2026' or '2025' -> '2025/2026', or '2025' for MLS."""
        if not season[:4].isdigit():
            raise ValueError("Season should be in the format 'YYYY-YYYY' or 'YYYY'")
        start = int(season[:4])
        if league in cls.CALENDAR_YEAR_LEAGUES:
            return str(start)
        return f"{start}/{start + 1}"

    @classmethod
    def get(cls, league: str, season: str, page_type: str = "team",
            round_id: Optional[str] = None) -> str:
        """Returns the formatted URL for the given league and season.

        page_type 'team' returns the XI itself, 'rounds' the available rounds.
        round_id defaults to Team of the Season; pass a gameweek number as a
        string for a Team of the Week.
        """
        league = league.lower().strip()
        if league not in cls.LEAGUE_IDS:
            raise ValueError(
                f"League {league} not found. The Available Leagues are: {', '.join(cls.LEAGUE_IDS.keys())}"
            )
        if page_type not in cls.PAGE_TYPES:
            raise ValueError(
                f"Type {page_type} not found. The Available Types are: {', '.join(cls.PAGE_TYPES)}"
            )
        params = {
            "leagueId": cls.LEAGUE_IDS[league],
            "season": cls._season_param(league, season),
        }
        if page_type == "team":
            params["roundId"] = round_id or cls.TEAM_OF_THE_SEASON
        return f"{cls.BASE_URL.format(PAGE=page_type)}?{urlencode(params)}"
