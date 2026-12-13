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
    # Not kicked off yet. No reason and no scoreStr; header.teams still says 0-0.
    "Not started": {
        "numberOfHomeRedCards": 0, "numberOfAwayRedCards": 0, "halfs": {},
        "started": False, "cancelled": False, "finished": False,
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


def player_stats(player_id, team_id, *, goals=0, rating=7.0, minutes=90, extra=None,
                 unused_sub=False):
    """One content.playerStats entry.

    `extra` adds further stats as {label: (key, value)}, the way FotMob lists
    them, e.g. {"Line breaking passes": ("line_breaking_passes", 11)}.
    FotMob leaves a stat out when it is zero, so a player with no shots has
    no shot or xG entries at all; that is the default here too.
    A substitute who never came on is listed with an empty stats list.
    """
    more = {label: {"key": key, "stat": {
                "value": value, "type": "double" if isinstance(value, float) else "integer"}}
            for label, (key, value) in (extra or {}).items()}
    if unused_sub:
        return {"name": f"Player {player_id}", "id": player_id, "optaId": str(player_id),
                "teamId": team_id, "teamName": f"Team {team_id}", "isGoalkeeper": False,
                "stats": [], "shirtNumber": "20", "funFacts": []}
    return {
        "name": f"Player {player_id}", "id": player_id, "optaId": str(player_id),
        "teamId": team_id, "teamName": f"Team {team_id}", "isGoalkeeper": False,
        "stats": [{
            "title": "Top stats", "key": "top_stats",
            "stats": {
                "FotMob rating": {"key": "rating_title",
                                  "stat": {"value": rating, "type": "double"}},
                **({} if minutes is None else {"Minutes played": {
                    "key": "minutes_played", "stat": {"value": minutes, "type": "integer"}}}),
                "Goals": {"key": "goals", "stat": {"value": goals, "type": "integer"}},
                "Assists": {"key": "assists", "stat": {"value": 0, "type": "integer"}},
                **more,
            },
        }],
        "shirtNumber": "10", "positionId": 83, "usualPosition": 3, "funFacts": [],
    }


def goal_event(player_id, minute, *, penalty=False, is_home=True, new_score=(1, 0)):
    """One goal in content.matchFacts.events.events. A penalty differs from an
    ordinary goal only in its description fields."""
    return {
        "reactKey": f"{minute}Goal{player_id}undefined{str(is_home).lower()}",
        "timeStr": minute, "type": "Goal", "time": minute, "overloadTime": None,
        "eventId": 14312645,
        "player": {"id": player_id, "name": f"Player {player_id}",
                   "profileUrl": f"/players/{player_id}/player"},
        "homeScore": 0, "awayScore": 0, "profileUrl": f"/players/{player_id}/player",
        "overloadTimeStr": False, "isHome": is_home, "ownGoal": None,
        "goalDescription": "Penalty" if penalty else None,
        "goalDescriptionKey": "penalty" if penalty else None,
        "suffix": "Pen" if penalty else None,
        "suffixKey": "penalties_short" if penalty else None,
        "isPenaltyShootoutEvent": False,
        "nameStr": f"Player {player_id}", "firstName": "Player",
        "lastName": str(player_id), "fullName": f"Player {player_id}",
        "playerId": player_id, "newScore": list(new_score), "penShootoutScore": None,
    }


def shot(shot_id, player_id, team_id, *, minute=7):
    """One entry of content.shotmap.shots, copied from a 2026 payload."""
    return {
        "id": shot_id, "eventType": "Miss", "teamId": team_id, "playerId": player_id,
        "playerName": f"Player {player_id}", "x": 93, "y": 48.695031844599995,
        "min": minute, "minAdded": None, "isBlocked": False, "isOnTarget": False,
        "blockedX": None, "blockedY": None, "goalCrossedY": 28.370952380000002,
        "goalCrossedZ": 0.3595789456, "expectedGoals": 0.0350540392100811,
        "expectedGoalsOnTarget": 0, "shotType": "LeftFoot", "situation": "RegularPlay",
        "period": "FirstHalf", "isOwnGoal": False,
        "onGoalShot": {"x": 2, "y": 0.0638791799029052, "zoomRatio": 0.6715167920359508},
        "isSavedOffLine": False, "isFromInsideBox": True, "keeperId": None,
        "firstName": "Player", "lastName": str(player_id),
        "fullName": f"Player {player_id}", "teamColor": "#005098",
    }


def bench_player(player_id, *, came_on=None):
    """One substitute in content.lineup. A substitute has no place on the
    pitch (no positionId, no layout). `came_on` is the minute he entered;
    left as None he never did, and FotMob sends an empty performance."""
    performance = {}
    if came_on is not None:
        performance = {"rating": 6, "substitutionEvents": [
            {"time": came_on, "type": "subIn", "reason": "tactical"}]}
    return {
        "id": player_id, "age": 24, "name": f"Player {player_id}",
        "usualPlayingPositionId": 2, "shirtNumber": "20",
        "countryName": "Italy", "countryCode": "ITA", "marketValue": 268517,
        "performance": performance,
        "firstName": "Player", "lastName": str(player_id),
    }


def lineup_player(player_id, *, captain=False, x=0.375, y=0.485):
    """One starter in content.lineup, shaped like a 2026 payload. FotMob sets
    isCaptain on the captain only; everyone else has no such key. `x`, `y`
    are his place in the vertical pitch layout (y is depth from his own
    goal; low x is the right flank)."""
    entry = {
        "id": player_id, "age": 27, "name": f"Player {player_id}",
        "positionId": 64, "usualPlayingPositionId": 2, "shirtNumber": "4",
        "countryName": "Italy", "countryCode": "ITA",
        "horizontalLayout": {"x": 0.485, "y": 0.625, "height": 0.25, "width": 0.192},
        "verticalLayout": {"x": x, "y": y, "height": 0.192, "width": 0.25},
        "marketValue": 6002126, "performance": {"rating": 7.0},
        "firstName": "Player", "lastName": str(player_id),
    }
    if captain:
        entry["isCaptain"] = True
    return entry


def match_payload(match_id, league_id, parent_league_id, home, away, *,
                  kickoff="2025-06-14T23:30:00.000Z", league_name="Major League Soccer",
                  state="Full-Time", score=(1, 0), players=(), home_lineup=(),
                  home_bench=(), events=(), shots=(), coverage=None):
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
    if coverage is not None:
        general["coverageLevel"] = coverage   # FotMob sends 'xG', 'ratings' or 'lower'
    content = {}
    if players:
        content["playerStats"] = {str(p["id"]): p for p in players}
    if events:
        content["matchFacts"] = {"events": {"events": list(events), "ongoing": False,
                                            "penaltyShootoutEvents": None}}
    if shots:
        content["shotmap"] = {"shots": list(shots), "Periods": {}}
    if home_lineup or home_bench:
        def side(team_id, starters, subs):
            return {"id": team_id, "name": f"Team {team_id}", "rating": 7.0,
                    "formation": "4-2-3-1", "starters": list(starters), "subs": list(subs),
                    "averageStarterAge": 27.0, "totalStarterMarketValue": 6002126}
        content["lineup"] = {"matchId": str(match_id), "lineupType": "standard",
                             "source": "opta", "availableFilters": [],
                             "homeTeam": side(home, home_lineup, home_bench),
                             "awayTeam": side(away, [], [])}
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


def listed(match_id, *, played=True, kickoff="2023-10-21T22:00:00.000Z", round_id="9",
           home=(10, "Team 10"), away=(11, "Team 11"), score=(1, 0)):
    """One entry of a FotMob fixture list (`fixtures.allMatches`).

    A played entry and a not-yet-played entry carry different status blocks;
    both are copied from the real Premier League 2026-27 list.
    """
    if played:
        status = {"utcTime": kickoff, "timezone": "UTC", "finished": True,
                  "started": True, "cancelled": False, "awarded": False,
                  "scoreStr": f"{score[0]} - {score[1]}",
                  "reason": {"short": "FT", "shortKey": "fulltime_short",
                             "long": "Full-Time", "longKey": "finished"}}
    else:
        status = {"utcTime": kickoff, "timezone": "UTC", "started": False,
                  "cancelled": False, "finished": False}
    return {
        "round": round_id,
        "roundName": int(round_id) if round_id.isdigit() else round_id,
        "pageUrl": f"/matches/team-10-vs-team-11/2xw0sd#{match_id}",
        "id": str(match_id),
        "home": {"name": home[1], "shortName": home[1], "id": str(home[0])},
        "away": {"name": away[1], "shortName": away[1], "id": str(away[0])},
        "status": status,
        "eliminatedTeamId": None,
    }


def ingest(pipeline, *payloads):
    """Parse and insert each payload the way inject_data() does."""
    for payload in payloads:
        bundle = pipeline.parse_match(payload)
        assert bundle.validate() == []
        with pipeline.conn:
            pipeline.insert_bundle(bundle)
