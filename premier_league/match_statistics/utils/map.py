from typing import Optional

TEAM_STAT_MAP = {
    "BallPossesion": "possession_pct",  # sic — FotMob's typo
    "expected_goals": "xg",
    "expected_goals_on_target": "xgot",
    "expected_goals_set_play": "xgsp",
    "total_shots": "shots",
    "ShotsOnTarget": "shots_on_target",
    "blocked_shots": "blocked_shots",
    "big_chance": "big_chances",
    "big_chance_missed_title": "big_chances_missed",
    "passes": "total_passes",
    "fouls": "fouls",
    "Offsides": "offsides",
    "corners": "corners",
    "shots_woodwork": "shots_woodwork",
    "touches_opp_box": "touches_opp_box",
    "matchstats.headers.tackles": "tackles",
    "interceptions": "interceptions",
    "clearances": "clearances",
    "shot_blocks": "blocks",
    "duel_won": "duels_won",
    "keeper_saves": "saves",
    "yellow_cards": "yellow_cards",
    "red_cards": "red_cards",
}
# team keys that arrive as "485 (87%)" -> (count_column, pct_column)
TEAM_FRACTION_MAP = {
    "accurate_passes": ("accurate_passes", "pass_accuracy_pct"),
    "aerials_won": ("aerial_duels_won", None),
}
# team keys we see but deliberately don't store (don't warn about these)
TEAM_IGNORED = {
    "shots", "expected_goals_open_play",
    "expected_goals_non_penalty", "ShotsOffTarget",
    "shots_inside_box", "shots_outside_box", "own_half_passes",
    "opposition_half_passes", "long_balls_accurate", "accurate_crosses",
    "player_throws", "ground_duels_won",
    "dribbles_succeeded", "discipline", "duels", "defense",
    "physical_metrics_running", "physical_metrics_running", "physical_metrics_distance_covered",
    "physical_metrics_number_of_sprints", "physical_metrics_sprinting", "physical_metrics_walking"
}

PLAYER_STAT_MAP = {
    "penalties_won": ("penalties_won", int),
    "rating_title": ("rating", float),
    "minutes_played": ("minutes_played", int),
    "goals": ("goals", int),
    "assists": ("assists", int),
    "expected_goals": ("xg", float),
    "expected_assists": ("xa", float),
    "xg_and_xa": ("xg_plus_xa", float),
    "expected_goals_non_penalty": ("npxg", float),
    "errors_led_to_goal": ("errors_led_to_goal", int),
    # FotMob added these to its payloads in 2026. Files downloaded before
    # then lack them, even for matches where FotMob now has the numbers.
    "errors_led_to_shot": ("errors_led_to_shot", int),
    "line_breaking_passes": ("line_breaking_passes", int),
    "expected_goals_on_target_variant": ("xgot", float),
    "total_shots": ("shots", int),
    "ShotsOnTarget": ("shots_on_target", int),
    "blocked_shots": ("blocked_shots", int),
    "big_chance_missed_title": ("big_chances_missed", int),
    "big_chance_created_team_title": ("big_chances_created", int),
    "touches": ("touches", int),
    "touches_opp_box": ("touches_in_opposition_box", int),
    "chances_created": ("chances_created", int),
    "passes_into_final_third": ("passes_into_final_third", int),
    "matchstats.headers.tackles": ("tackles_won", int),
    "interceptions": ("interceptions", int),
    "recoveries": ("recoveries", int),
    "clearances": ("clearances", int),
    "headed_clearance": ("headed_clearances", int),
    "shot_blocks": ("blocks", int),
    "duel_won": ("duels_won", int),
    "was_fouled": ("fouls_won", int),
    "fouls": ("fouls_committed", int),
    "Offsides": ("offsides", int),
    "conceded_penalties": ("penalties_conceded", int),
    "dispossessed": ("dispossessed", int),
    "dribbled_past": ("dribbled_past", int),
    "shots_woodwork": ("hit_woodwork", int),
    "last_man_tackle": ("last_man_tackle", int),
    "clearance_off_the_line": ("clearances_off_the_line", int),
    "missed_penalty": ("penalties_missed", int),
    "owngoal": ("own_goals", int),
    # keeper
    "saves": ("saves", int),
    "goals_conceded": ("goals_conceded", int),
    "goals_prevented": ("goals_prevented", float),
    "punches": ("punches", int),
    "keeper_high_claim": ("high_claims", int),
    "keeper_sweeper": ("sweeper_actions", int),
    "saved_penalties": ("saved_penalties", int),
}
# fractionWithPercentage keys -> (value_col, total_col, pct_col_or_None)
PLAYER_FRACTION_MAP = {
    "accurate_passes": ("accurate_passes", "total_passes", "pass_accuracy_pct"),
    "long_balls_accurate": ("accurate_long_balls", "attempted_long_balls", None),
    "accurate_crosses": ("accurate_crosses", "attempted_crosses", None),
    "dribbles_succeeded": ("successful_dribbles", "attempted_dribbles", "dribble_success_pct"),
    "ground_duels_won": ("ground_duels_won", "ground_duels_attempted", None),
    "aerials_won": ("aerial_duels_won", "aerial_duels_attempted", None),
}
PLAYER_IGNORED = {
    "Shotmap", "defensive_actions", "shot_accuracy", "ShotsOffTarget",
    "duel_lost", "keeper_diving_save", "saves_inside_box", "player_throws",
    # deliberately not stored: "crosses" is superseded by the accurate/attempted
    # pair, and shootout saves occur 3x in 149k blocks (league play has no shootouts)
    "crosses", "saved_penalties_in_shootout",
    "expected_goals_on_target_faced", "corners", "physical_metrics_distance_covered",
    "physical_metrics_walking",
    "physical_metrics_running",
    "physical_metrics_sprinting",
    "physical_metrics_topspeed",
    "physical_metrics_number_of_sprints",
    "fantasy_points", "fantasy_assists",
}

SHOT_OUTCOME = {  # eventType (+isBlocked) -> outcome label
    "Goal": "Goal", "Miss": "Miss", "Post": "Post",
}
BODY_PART = {"Header": "Head", "LeftFoot": "Left foot", "RightFoot": "Right foot"}

# match_events.card_type -> appearances column. "YellowRed" is a second-yellow
# dismissal, kept distinct from a straight red.
CARD_COLUMN = {"Yellow": "yellow_cards", "Red": "red_cards",
               "YellowRed": "second_yellow_cards"}


# usualPlayingPositionId -> coarse bucket. Verified empirically: bucket 0
# makes saves in 92% of appearances, 3 scores in 24%, 1 in 4%.
PLAYER_POSITION = {0: "Goalkeeper", 1: "Defender", 2: "Midfielder", 3: "Attacker"}

# Fine position comes from the starter's verticalLayout, not from a string --
# FotMob ships no position label in the match payload. y is depth (0 = own
# goal), x is lateral. Orientation confirmed against known players: positionId
# 32 (x=0.12) is Ben White / Frimpong / Timber, positionId 38 (x=0.88) is
# Robertson / Kerkez / Calafiori, so LOW x is the RIGHT flank.
# One row per line of the team, from the goalkeeper forward:
#   (line ends at this y, a flank is this wide, (right, centre, left))
# A player is on a flank when his x is within the flank width of the
# touchline. On the defensive line the flank is narrow on purpose: full-backs
# stand at x = 0.11-0.12 and 0.88-0.89, while the outer centre-backs of a
# back three stand at 0.21 and 0.79 and must not be taken for full-backs.
# Further forward, x = 0.21 / 0.79 really is the wide player of a three.
_POSITION_LINES = (
    (0.20, 0.25, ("GK",  "GK",  "GK")),
    (0.42, 0.16, ("RB",  "CB",  "LB")),
    (0.55, 0.25, ("RWB", "CDM", "LWB")),
    (0.65, 0.25, ("RM",  "CM",  "LM")),
    (0.78, 0.25, ("RW",  "CAM", "LW")),
    (9.99, 0.25, ("RF",  "ST",  "LF")),
)


def fine_position(vertical_layout: dict) -> Optional[str]:
    """'LB' / 'CDM' / 'RW' ... from a starter's verticalLayout. None for subs,
    who have no slot on the pitch."""
    if not isinstance(vertical_layout, dict):
        return None
    y, x = vertical_layout.get("y"), vertical_layout.get("x")
    if y is None or x is None:
        return None
    for line_end, flank, (right, centre, left) in _POSITION_LINES:
        if y < line_end:
            if x <= flank:
                return right
            if x >= 1 - flank:
                return left
            return centre
    return None


# Retired FotMob team id -> the id the club has used ever since. Twelve MLS
# 2016 matches carry the retired id in every part of the payload, so nothing
# in the file points to the current one and it has to be listed here. A club
# split across two ids shows up as two short rows in a season's standings.
TEAM_ID_ALIASES = {
    7949: 6399,        # FC Dallas
    307692: 161195,    # CF Montreal ("Montreal Impact" at the time)
}


def canonical_team_id(team_id):
    """The id a club is stored under. Unknown ids pass through unchanged."""
    return TEAM_ID_ALIASES.get(team_id, team_id)
