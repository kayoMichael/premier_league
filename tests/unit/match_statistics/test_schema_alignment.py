"""The schema and the code that fills it must agree.

Both directions have bitten this pipeline: stats that were parsed but had no
record field were dropped without a word, and columns nothing ever wrote sat
empty looking like missing data.
"""
from dataclasses import fields

from premier_league.data.cls.appearance_record import AppearanceRecord
from premier_league.match_statistics.aggregates import (
    PLAYER_SEASON_DERIVED,
    PLAYER_SEASON_KEY,
    SUM_COLUMNS,
)
from premier_league.match_statistics.utils.map import (
    PLAYER_FRACTION_MAP,
    PLAYER_STAT_MAP,
)

BOOKKEEPING = {"created_at", "updated_at"}
NOT_STORED = {"player_name"}   # carried on the record for log messages only


def columns_of(pipeline, table):
    return {row[1] for row in pipeline.conn.execute(f"PRAGMA table_info({table})")} - BOOKKEEPING


def appearance_fields():
    return {field.name for field in fields(AppearanceRecord)} - NOT_STORED


def test_every_appearances_column_is_one_the_parser_can_fill(pipeline):
    never_filled = columns_of(pipeline, "appearances") - appearance_fields()

    assert never_filled == set()


def test_every_parsed_appearance_field_has_a_column_to_land_in(pipeline):
    nowhere_to_go = appearance_fields() - columns_of(pipeline, "appearances")

    assert nowhere_to_go == set()


def test_every_stat_the_parser_maps_has_a_field_to_hold_it():
    mapped = {column for column, _ in PLAYER_STAT_MAP.values()}
    for columns in PLAYER_FRACTION_MAP.values():
        mapped |= {column for column in columns if column}

    assert mapped - appearance_fields() == set()


def columns_the_rebuild_writes():
    return set(PLAYER_SEASON_KEY) | set(PLAYER_SEASON_DERIVED) | set(SUM_COLUMNS)


def test_every_player_seasons_column_is_written_by_the_rebuild(pipeline):
    never_written = columns_of(pipeline, "player_seasons") - columns_the_rebuild_writes()

    assert never_written == set()


def test_the_rebuild_writes_no_column_player_seasons_lacks(pipeline):
    nowhere_to_go = columns_the_rebuild_writes() - columns_of(pipeline, "player_seasons")

    assert nowhere_to_go == set()
