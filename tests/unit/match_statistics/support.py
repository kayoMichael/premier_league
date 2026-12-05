"""Builders for FotMob matchDetails payloads, shaped like the real archive.

Each STATUS block is copied from a real file in matches/ (one per match
state), so a test feeds the pipeline the same fields production does.
"""
import copy

_PLAYED_HALFS = {
    "firstHalfStarted": "30.08.2024 20:30:06", "firstHalfEnded": "30.08.2024 21:17:19",
    "secondHalfStarted": "30.08.2024 21:33:19", "secondHalfEnded": "30.08.2024 22:22:52",
    "firstExtraHalfStarted": "", "secondExtraHalfStarted": "",
    "gameEnded": "30.08.2024 22:22:52",
}

STATUS = {
    "Full-Time": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": _PLAYED_HALFS,
        "finished": True, "started": True, "cancelled": False, "awarded": False,
        "scoreStr": "1 - 0",
        "reason": {"short": "FT", "shortKey": "fulltime_short",
                   "long": "Full-Time", "longKey": "finished"},
        "whoLostOnPenalties": None, "whoLostOnAggregated": "",
    },
    "Pen 4 - 1": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": _PLAYED_HALFS,
        "finished": True, "started": True, "cancelled": False, "awarded": False,
        "scoreStr": "1 - 1",
        "reason": {"short": "Pen", "shortKey": "penalties_short", "long": "Pen 4 - 1",
                   "longKey": "afterpenalties", "penalties": [4, 1]},
        "whoLostOnPenalties": None, "whoLostOnAggregated": "",
    },
    "After extra time": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": _PLAYED_HALFS,
        "finished": True, "started": True, "cancelled": False, "awarded": False,
        "scoreStr": "1 - 2",
        "reason": {"short": "AET", "shortKey": "afterextratime_short",
                   "long": "After extra time", "longKey": "afterextra"},
        "whoLostOnPenalties": None, "whoLostOnAggregated": "",
    },
    "Awarded win": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": _PLAYED_HALFS,
        "finished": True, "started": True, "cancelled": False, "awarded": True,
        "scoreStr": "0 - 0",
        "reason": {"short": "AW", "shortKey": "", "long": "Awarded win",
                   "longKey": "awarded_win"},
        "whoLostOnPenalties": None, "whoLostOnAggregated": "",
    },
    # Stopped mid-game and replayed later as a separate fixture. FotMob marks
    # it finished AND cancelled.
    "Abandoned": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": _PLAYED_HALFS,
        "cancelled": True, "started": True, "finished": True,
        "reason": {"short": "Ab", "shortKey": "aborted_short", "long": "Abandoned",
                   "longKey": "aborted"},
        "scoreStr": "1 - 0", "whoLostOnAggregated": "",
    },
    # Never played. header.teams still carries a 0-0 placeholder score.
    "Cancelled": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": {},
        "cancelled": True, "started": False, "finished": False,
        "reason": {"short": "Can", "shortKey": "cancelled_short", "long": "Cancelled",
                   "longKey": "cancelled"},
        "whoLostOnAggregated": "",
    },
    "Postponed": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": {},
        "cancelled": True, "started": False, "finished": False,
        "reason": {"short": "PP", "shortKey": "postponed_short", "long": "Postponed",
                   "longKey": "postponed"},
        "whoLostOnAggregated": "",
    },
}


def player_stats(player_id, team_id, *, goals=0, rating=7.0, minutes=90):
    """One content.playerStats entry for a player who took part."""
    return {
        "name": f"Player {player_id}", "id": player_id, "optaId": str(player_id),
        "teamId": team_id, "teamName": f"Team {team_id}", "isGoalkeeper": False,
        "stats": [{
            "title": "Top stats", "key": "top_stats",
            "stats": {
                "FotMob rating": {"key": "rating_title",
                                  "stat": {"value": rating, "type": "double"}},
                "Minutes played": {"key": "minutes_played",
                                   "stat": {"value": minutes, "type": "integer"}},
                "Goals": {"key": "goals", "stat": {"value": goals, "type": "integer"}},
                "Assists": {"key": "assists", "stat": {"value": 0, "type": "integer"}},
            },
        }],
        "shirtNumber": "10", "positionId": 83, "usualPosition": 3, "funFacts": [],
    }


def match_payload(match_id, league_id, parent_league_id, home, away, *,
                  kickoff="2025-06-14T23:30:00.000Z", league_name="Major League Soccer",
                  state="Full-Time", score=(1, 0), players=()):
    """A matchDetails payload. `state` picks one of the real STATUS blocks."""
    status = copy.deepcopy(STATUS[state])
    status["utcTime"] = kickoff
    if "scoreStr" in status:
        status["scoreStr"] = f"{score[0]} - {score[1]}"
    general = {
        "matchId": str(match_id),
        "leagueId": league_id,
        "leagueName": league_name,
        "matchRound": None,
        "leagueRoundName": None,
        "homeTeam": {"id": home, "name": f"Team {home}"},
        "awayTeam": {"id": away, "name": f"Team {away}"},
        "matchName": f"Team {home}-vs-Team {away}",
        "matchTimeUTCDate": kickoff,
        "started": status["started"],
        "finished": status["finished"],
    }
    if parent_league_id is not None:
        general["parentLeagueId"] = parent_league_id
    content = {}
    if players:
        content["playerStats"] = {str(p["id"]): p for p in players}
    return {
        "general": general,
        "header": {
            "status": status,
            "teams": [{"id": home, "score": score[0]}, {"id": away, "score": score[1]}],
        },
        "content": content,
    }


def squad_player(player_id, team_id, *, rating="7.24", x=0.5, y=0.1):
    """One entry of a team-of-the-week / team-of-the-season response."""
    return {
        "id": player_id,
        "name": {"firstName": "Player", "lastName": str(player_id),
                 "fullName": f"Player {player_id}"},
        "rating": {"num": rating, "bgcolor": "rgba(51, 199, 113, 1.0)",
                   "isTop": {"isTopRating": False}},
        "matchId": 0,
        "teamId": team_id,
        "verticalLayout": {"width": 1, "height": 0.192, "x": x, "y": y},
        "isTots": True,
    }


def listed(match_id):
    """One entry of a FotMob fixture list (`fixtures.allMatches`)."""
    return {
        "round": 9, "roundName": 9,
        "pageUrl": f"/matches/team-10-vs-team-11/2xw0sd#{match_id}",
        "id": str(match_id),
        "home": {"name": "Team 10", "shortName": "T10", "id": "10"},
        "away": {"name": "Team 11", "shortName": "T11", "id": "11"},
        "status": {"utcTime": "2023-10-21T22:00:00.000Z", "finished": True,
                   "started": True, "cancelled": False, "scoreStr": "1 - 0",
                   "reason": {"short": "FT", "shortKey": "fulltime_short",
                              "long": "Full-Time", "longKey": "finished"}},
    }


def ingest(pipeline, *payloads):
    """Parse and insert each payload the way inject_data() does."""
    for payload in payloads:
        bundle = pipeline.parse_match(payload)
        assert bundle.validate() == []
        with pipeline.conn:
            pipeline.insert_bundle(bundle)
