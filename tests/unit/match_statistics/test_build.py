"""Building the database: what is on disk afterwards, for whoever opens it next."""
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from premier_league.match_statistics.aggregates import (
    build_player_seasons,
    build_team_seasons,
)
from tests.unit.match_statistics.support import (
    ingest,
    listed,
    match_payload,
    player_stats,
    squad_player,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PREMIER_LEAGUE = 47
HOME, AWAY = 10, 11
SCORER = 900
KICKOFF = "2024-11-02T15:00:00.000Z"


def league_match():
    return match_payload(1, PREMIER_LEAGUE, PREMIER_LEAGUE, HOME, AWAY, kickoff=KICKOFF,
                         league_name="Premier League",
                         players=[player_stats(SCORER, HOME, goals=1)])


def row_count(db_path, table):
    """Read through a brand-new connection, as the next process would."""
    db = sqlite3.connect(db_path)
    try:
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        db.close()


@pytest.mark.parametrize("build, table, expected_rows", [
    (build_team_seasons, "team_seasons", 2),      # one row per team
    (build_player_seasons, "player_seasons", 1),  # one row for the scorer
])
def test_rebuilt_aggregate_survives_closing_the_connection(
        pipeline, db_path, build, table, expected_rows):
    ingest(pipeline, league_match())

    build(pipeline.conn)
    pipeline.conn.close()

    assert row_count(db_path, table) == expected_rows


@pytest.mark.parametrize("build, table, missing_column, rows_from_last_good_build", [
    (build_team_seasons, "team_seasons", "away_goal_difference", 2),
    (build_player_seasons, "player_seasons", "npxg", 1),
])
def test_failed_rebuild_leaves_the_previous_aggregate_in_place(
        pipeline, db_path, build, table, missing_column, rows_from_last_good_build):
    ingest(pipeline, league_match())
    build(pipeline.conn)
    # A database file created before this column was added to the schema.
    pipeline.conn.execute(f"ALTER TABLE {table} DROP COLUMN {missing_column}")

    with pytest.raises(sqlite3.OperationalError):
        build(pipeline.conn)
    pipeline.conn.commit()  # the caller carries on and commits its other work
    pipeline.conn.close()

    assert row_count(db_path, table) == rows_from_last_good_build


COMPLETE_DATABASE = {
    "matches": 1,
    "season_squads": 1,
    "season_squad_players": 1,
    "team_seasons": 2,     # one row per team
    "player_seasons": 1,   # one row for the scorer
}


def write_archive(root):
    """The scraper's output: one match file and one team-of-the-season file."""
    (root / "matches").mkdir()
    (root / "matches" / "1.json").write_text(json.dumps(league_match()))
    (root / "totw").mkdir()
    (root / "totw" / f"{PREMIER_LEAGUE}_2024-2025_TOTS.json").write_text(
        json.dumps([squad_player(SCORER, team_id=HOME)]))


def test_build_database_turns_the_files_on_disk_into_a_complete_database(
        pipeline, tmp_path, db_path):
    write_archive(tmp_path)

    pipeline.build_database()
    pipeline.conn.close()

    assert {t: row_count(db_path, t) for t in COMPLETE_DATABASE} == COMPLETE_DATABASE


def test_running_the_pipeline_module_builds_the_complete_database(tmp_path):
    write_archive(tmp_path)

    result = subprocess.run(
        [sys.executable, "-m", "premier_league.match_statistics.match_pipeline"],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
        capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    db_path = tmp_path / "matches.db"
    assert {t: row_count(db_path, t) for t in COMPLETE_DATABASE} == COMPLETE_DATABASE


def test_build_database_includes_listed_games_not_played_yet(pipeline, tmp_path, db_path):
    write_archive(tmp_path)
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / f"{PREMIER_LEAGUE}_2024-2025.json").write_text(json.dumps(
        [listed(2, played=False, kickoff="2025-05-25T15:00:00.000Z",
                home=(HOME, "Team 10"), away=(AWAY, "Team 11"))]))

    pipeline.build_database()
    pipeline.conn.close()

    db = sqlite3.connect(db_path)
    try:
        matches = db.execute("SELECT id, is_completed FROM matches ORDER BY id").fetchall()
        table_games = db.execute("SELECT played FROM team_seasons").fetchall()
    finally:
        db.close()
    assert matches == [(1, 1), (2, 0)]
    assert table_games == [(1,), (1,)]   # the unplayed game is not in the table
