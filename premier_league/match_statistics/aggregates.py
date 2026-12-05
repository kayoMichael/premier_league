"""Recompute the aggregate caches from the source-of-truth tables.

`appearances` and `matches` are authoritative; team_seasons and
player_seasons are derived and safe to rebuild at any time. Each builder
truncates and rewrites its table inside one transaction: it is idempotent,
commits its own work, and a rebuild that fails leaves the previous rows.

Only matches with `is_completed = 1` count as played. The flag is set at
ingest from FotMob's finished/cancelled booleans, never from the status text,
which matters three ways: cancelled and postponed fixtures carry a placeholder
0-0 rather than NULL, an abandoned match is replayed later so the fixture
exists twice, and the status label of a finished match varies ("Full-Time",
"After extra time", "Pen 4 - 1").
"""

# appearances columns that sum straight into the same-named player_seasons
# column. Five more (big_chances, tackles_attempted, errors_led_to_shot,
# accurate/attempted_keeper_passes) exist in both but FotMob never populates
# them, and recoveries_as_keeper has no source at all.
SUM_COLUMNS = [
    "minutes_played", "goals", "assists", "penalties_missed", "own_goals",
    "xg", "xa", "xg_plus_xa", "npxg", "shots", "shots_on_target",
    "blocked_shots", "big_chances_missed", "touches",
    "touches_in_opposition_box", "successful_dribbles", "attempted_dribbles",
    "accurate_passes", "total_passes", "chances_created",
    "big_chances_created", "accurate_crosses", "attempted_crosses",
    "accurate_long_balls", "attempted_long_balls", "passes_into_final_third",
    "tackles_won", "interceptions", "recoveries", "clearances",
    "headed_clearances", "clearances_off_the_line", "blocks", "duels_won",
    "duels_attempted", "ground_duels_won", "ground_duels_attempted",
    "aerial_duels_won", "aerial_duels_attempted", "fouls_committed",
    "fouls_won", "yellow_cards", "second_yellow_cards", "red_cards",
    "errors_led_to_goal", "penalties_won", "penalties_conceded", "saves",
    "goals_conceded", "goals_prevented", "saved_penalties", "punches",
    "high_claims", "sweeper_actions",
]


# The games a league table is made of: results that stand, regular season
# only. Playoff games (MLS Cup rounds, a relegation playoff) belong to the
# season but not to the table. `IS NOT` keeps rows whose stage is NULL.
_LEAGUE_GAMES = """
    SELECT id, season_id, home_team_id, away_team_id,
           home_score, away_score, kickoff_time_utc
      FROM matches
     WHERE is_completed = 1 AND stage IS NOT 'playoff'
"""


def build_team_seasons(conn) -> int:
    """Standings per (season, team). Returns rows written.

    qualification / points_deduction / deduction_reason stay NULL — they are
    editorial, not derivable from match data, and come from the league
    overview page's table legend.
    """
    with conn:  # one transaction: all of the rebuild lands, or none of it
        return _rebuild_team_seasons(conn)


def _rebuild_team_seasons(conn) -> int:
    conn.execute("DELETE FROM team_seasons")

    rows = conn.execute(f"""
        WITH league_games AS ({_LEAGUE_GAMES}),
        tm AS (
            SELECT season_id, home_team_id AS team_id, 1 AS is_home,
                   home_score AS gf, away_score AS ga, kickoff_time_utc AS ko
              FROM league_games
            UNION ALL
            SELECT season_id, away_team_id, 0,
                   away_score, home_score, kickoff_time_utc
              FROM league_games
        )
        SELECT season_id, team_id,
               COUNT(*), SUM(gf>ga), SUM(gf=ga), SUM(gf<ga),
               SUM(gf), SUM(ga), SUM(gf)-SUM(ga), SUM(gf>ga)*3+SUM(gf=ga),
               SUM(is_home), SUM(is_home AND gf>ga), SUM(is_home AND gf=ga),
               SUM(is_home AND gf<ga), SUM(CASE WHEN is_home THEN gf ELSE 0 END),
               SUM(CASE WHEN is_home THEN ga ELSE 0 END),
               SUM(1-is_home), SUM((1-is_home) AND gf>ga),
               SUM((1-is_home) AND gf=ga), SUM((1-is_home) AND gf<ga),
               SUM(CASE WHEN is_home THEN 0 ELSE gf END),
               SUM(CASE WHEN is_home THEN 0 ELSE ga END)
          FROM tm GROUP BY season_id, team_id
    """).fetchall()

    # form: last five results, newest last. Done here rather than in SQL
    # because group_concat has no ordering guarantee before SQLite 3.44.
    form: dict[tuple, str] = {}
    for sid, tid, res in conn.execute(f"""
        WITH league_games AS ({_LEAGUE_GAMES}),
        tm AS (
            SELECT season_id, home_team_id AS team_id,
                   CASE WHEN home_score>away_score THEN 'W'
                        WHEN home_score=away_score THEN 'D' ELSE 'L' END AS res,
                   kickoff_time_utc AS ko FROM league_games
            UNION ALL
            SELECT season_id, away_team_id,
                   CASE WHEN away_score>home_score THEN 'W'
                        WHEN away_score=home_score THEN 'D' ELSE 'L' END,
                   kickoff_time_utc FROM league_games
        )
        SELECT season_id, team_id, res FROM tm ORDER BY season_id, team_id, ko
    """):
        form[(sid, tid)] = (form.get((sid, tid), "") + res)[-5:]

    ratings = {(s, t): r for s, t, r in conn.execute(f"""
        WITH league_games AS ({_LEAGUE_GAMES})
        SELECT m.season_id, a.team_id, AVG(a.rating)
          FROM appearances a JOIN league_games m ON m.id = a.match_id
         WHERE a.rating IS NOT NULL
         GROUP BY 1, 2""")}

    out = []
    for r in rows:
        (sid, tid, played, w, d, l, gf, ga, gd, pts,
         hp, hw, hd, hl, hgf, hga, ap, aw, ad, al, agf, aga) = r
        out.append({
            "season_id": sid, "team_id": tid, "played": played,
            "wins": w, "draws": d, "losses": l, "goals_for": gf,
            "goals_against": ga, "goal_difference": gd, "points": pts,
            "home_played": hp, "home_wins": hw, "home_draws": hd,
            "home_losses": hl, "home_goals_for": hgf, "home_goals_against": hga,
            "home_goal_difference": hgf - hga, "home_points": hw * 3 + hd,
            "away_played": ap, "away_wins": aw, "away_draws": ad,
            "away_losses": al, "away_goals_for": agf, "away_goals_against": aga,
            "away_goal_difference": agf - aga, "away_points": aw * 3 + ad,
            "form": form.get((sid, tid)),
            "average_rating": ratings.get((sid, tid)),
            "position": None,
        })

    # position: points, then goal difference, then goals scored
    by_season: dict = {}
    for row in out:
        by_season.setdefault(row["season_id"], []).append(row)
    for rows_ in by_season.values():
        rows_.sort(key=lambda x: (-x["points"], -x["goal_difference"], -x["goals_for"]))
        for i, row in enumerate(rows_, 1):
            row["position"] = i

    if not out:
        return 0  # no league games: the table was cleared above and stays empty
    cols = list(out[0])
    conn.executemany(
        f"INSERT INTO team_seasons ({', '.join(cols)}, standings_updated_at) "
        f"VALUES ({', '.join(':' + c for c in cols)}, CURRENT_TIMESTAMP)", out)
    return len(out)


def build_player_seasons(conn) -> int:
    """Per (season, player, team). A mid-season transfer yields two rows,
    which is why team_id is part of the primary key."""
    with conn:  # one transaction: all of the rebuild lands, or none of it
        return _rebuild_player_seasons(conn)


def _rebuild_player_seasons(conn) -> int:
    conn.execute("DELETE FROM player_seasons")

    sums = ",\n               ".join(f"SUM(a.{c}) AS {c}" for c in SUM_COLUMNS)
    sql = f"""
        INSERT INTO player_seasons (
            season_id, player_id, team_id, appearances, starts,
            substitute_appearances, goal_contributions, penalties_scored,
            xg_on_target, clean_sheets, player_of_match_awards, average_rating,
            dribble_success_pct, pass_accuracy_pct, {', '.join(SUM_COLUMNS)})
        SELECT m.season_id, a.player_id, a.team_id,
               COUNT(*),
               SUM(COALESCE(a.is_starter, 0)),
               SUM(COALESCE(a.is_substitute, 0)),
               COALESCE(SUM(a.goals), 0) + COALESCE(SUM(a.assists), 0),
               SUM(COALESCE(pen.pens, 0)),
               SUM(a.xgot),
               SUM(COALESCE(a.clean_sheet, 0)),
               SUM(COALESCE(a.player_of_match, 0)),
               AVG(a.rating),
               CASE WHEN SUM(a.attempted_dribbles) > 0
                    THEN ROUND(100.0*SUM(a.successful_dribbles)/SUM(a.attempted_dribbles), 1) END,
               CASE WHEN SUM(a.total_passes) > 0
                    THEN ROUND(100.0*SUM(a.accurate_passes)/SUM(a.total_passes), 1) END,
               {sums}
          FROM appearances a
          JOIN matches m ON m.id = a.match_id
          LEFT JOIN (
               SELECT match_id, player_id, COUNT(*) AS pens
                 FROM match_events
                WHERE is_goal = 1 AND is_penalty = 1
                  AND COALESCE(is_own_goal, 0) = 0
                GROUP BY match_id, player_id
          ) pen ON pen.match_id = a.match_id AND pen.player_id = a.player_id
         WHERE m.is_completed = 1 AND a.team_id IS NOT NULL
         GROUP BY m.season_id, a.player_id, a.team_id
    """
    cur = conn.execute(sql)
    return cur.rowcount
