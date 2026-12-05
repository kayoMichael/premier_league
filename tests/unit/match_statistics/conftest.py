import pytest

from premier_league.match_statistics.match_pipeline import MatchPipeline


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "matches.db"


@pytest.fixture
def pipeline(tmp_path, db_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the base scraper creates its cache dir in cwd
    p = MatchPipeline(db_name=str(db_path))
    yield p
    p.conn.close()
