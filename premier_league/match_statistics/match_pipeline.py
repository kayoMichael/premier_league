from premier_league.base import BaseDataSetScrapper
from premier_league.utils.url import MatchUrl, MATCH_STATISTICS_LEAGUE, SEASON_AWARDS_URL
from premier_league.utils.methods import current_season
from premier_league.data.cls.match_record import MatchRecord
from premier_league.data.cls.shot_record import ShotRecord
from premier_league.data.cls.player_record import PlayerRecord
from premier_league.data.cls.match_coach_record import MatchCoachRecord
from premier_league.data.cls.team_stats_record import TeamStatsRecord
from premier_league.data.cls.appearance_record import AppearanceRecord
from premier_league.data.cls.event_record import EventRecord
from premier_league.data.cls.momentum_record import MomentumRecord
from premier_league.data.cls.weather_record import WeatherRecord
from premier_league.data.cls.season_squad_record import SeasonSquadRecord, SeasonSquadPlayerRecord
from premier_league.data.cls.match_bundle import MatchBundle, ParseContext
from premier_league.match_statistics.aggregates import build_team_seasons, build_player_seasons
from premier_league.match_statistics.utils.helper import current_seasons
from premier_league.match_statistics.utils.helper import _int, _get, stat_value, stat_total, split_pct, to_num, _pct_ratio, upsert, replace_rows, season_name_for, insert_rows
from premier_league.match_statistics.utils.map import TEAM_STAT_MAP, TEAM_FRACTION_MAP, TEAM_IGNORED, SHOT_OUTCOME, BODY_PART, PLAYER_IGNORED, PLAYER_FRACTION_MAP, PLAYER_STAT_MAP, CARD_COLUMN, PLAYER_POSITION, fine_position, canonical_team_id
from dataclasses import asdict
from datetime import date
from collections import Counter, defaultdict
import sqlite3
from typing import Optional
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
import json, time
from urllib.parse import urlencode, urlparse, parse_qs

OUT = Path("matches")
OUT.mkdir(exist_ok=True)
TOTW_OUT = Path("totw")
TOTW_OUT.mkdir(exist_ok=True)
FIXTURES_OUT = Path("fixtures")
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

class MatchPipeline(BaseDataSetScrapper):
    def __init__(self, db_name="matches.db"):
        super().__init__()
        self.conn = sqlite3.connect(db_name)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.initialize()
        self._season_cache = {}
        self.global_unmapped_keys = set()

    def initialize(self):
        with SCHEMA_PATH.open() as f:
            self.conn.executescript(f.read())
        self.conn.commit()

    def process_data(self):
        curr_season = current_season()
        seasons = [(league, str(year) if league == "mls" else f"{year}-{year + 1}")
                   for league in MATCH_STATISTICS_LEAGUE
                   for year in range(2016, curr_season + 1)]
        self.scrape_matches(seasons)

        urls = []
        for league in MATCH_STATISTICS_LEAGUE:
            for year in range(2016, curr_season + 1):
                season = str(year) if league == "mls" else f"{year}-{year + 1}"
                overview = MatchUrl.get(league=league, page_type="overview")
                stats = MatchUrl.get(league=league, page_type="stats")
                urls.extend([
                    f"{overview}?season={season}",
                    f"{stats}/players?season={season}",
                    f"{overview}/teams?season={season}",
                ])

        self.scrape_and_process_all(urls, rate_limit=4, return_html=False)

        rounds_urls = []
        for league in MATCH_STATISTICS_LEAGUE:
            for year in range(2016, curr_season + 1):
                if league == "mls" and year < 2025:
                    continue  # FotMob published no MLS team-of-the-week before 2025
                season = str(year) if league == "mls" else f"{year}-{year + 1}"
                rounds_urls.append(
                    SEASON_AWARDS_URL.get(league, season, page_type="rounds")
                )

        self.totw_urls = []
        self.scrape_and_process_all(rounds_urls, rate_limit=4, return_html=True,
                                    desc="TOTW rounds",
                                    process_func=self.extract_totw_rounds)
        self.scrape_and_process_all(self.totw_urls, rate_limit=4, return_html=True,
                                    desc="TOTW squads",
                                    process_func=self.save_totw)

    @staticmethod
    def _totw_path(league_id: str, season: str, round_id: str) -> Path:
        """totw/47_2025-2026_TOTS.json — '/' is legal in a roundId ('1/2')
        but not in a filename, so it becomes '-'."""
        return TOTW_OUT / f"{league_id}_{season.replace('/', '-')}_{round_id.replace('/', '-')}.json"

    def extract_totw_rounds(self, body: str, url: str) -> None:
        """rounds payload -> concrete team URLs, collected on self.totw_urls.

        A null body means a league-season FotMob never covered (MLS before
        2025); a round list with no TOTS entry means the season is still
        running. Neither is an error — both just yield fewer URLs.
        """
        try:
            data = json.loads(body) if body else None
        except (TypeError, json.JSONDecodeError):
            print(f"TOTW rounds: non-JSON response for {url}")
            return
        if not data:
            return

        q = parse_qs(urlparse(url).query)
        league_id, season = q["leagueId"][0], q["season"][0]
        for r in data.get("rounds") or []:
            round_id = r.get("roundId")
            if round_id is None:
                continue
            round_id = str(round_id)
            if self._totw_path(league_id, season, round_id).exists():
                continue  # already downloaded; resumable like the match scrape
            self.totw_urls.append(
                SEASON_AWARDS_URL.BASE_URL.format(PAGE="team") + "?" + urlencode(
                    {"leagueId": league_id, "season": season, "roundId": round_id})
            )

    def save_totw(self, body: str, url: str) -> None:
        """Persist one XI to totw/. Parsed later, mirroring inject_data()."""
        try:
            squad = json.loads(body) if body else None
        except (TypeError, json.JSONDecodeError):
            print(f"TOTW squad: non-JSON response for {url}")
            return
        if not squad:
            return  # [] — round exists but has no published XI

        q = parse_qs(urlparse(url).query)
        path = self._totw_path(q["leagueId"][0], q["season"][0], q["roundId"][0])
        path.write_text(json.dumps(squad, indent=2))

    def scrape_matches(self, seasons, site="https://www.fotmob.com", pause=4,
                       timeout_ms=20000) -> dict:
        """Download, through a real browser, every match of the given
        (league, season) pairs that is not on disk yet.

        FotMob only answers a real browser: its own JavaScript signs each API
        call (the x-mas header) and a plain HTTP client gets 401. So the
        fixture list is read from the rendered league page, and each match's
        data is intercepted from the request its match page makes.

        Each season's fixture list is also saved to fixtures/, which is how
        games not played yet reach the database (see ingest_fixtures).

        Returns the gaps: {(league, season): [match ids not downloaded]}, with
        None in place of the list when the fixture list itself could not be
        read. An empty dict means every listed match is on disk.

        `site`, `pause` (seconds between match pages) and `timeout_ms` are
        parameters so the tests can point this at a local server.
        """
        gaps = {}
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()

            def fetch_match(match_id, page_url):
                try:
                    with page.expect_response(
                            lambda r: "matchDetails" in r.url
                            and f"matchId={match_id}" in r.url and r.status == 200,
                            timeout=timeout_ms) as response:
                        page.goto(site + page_url, wait_until="domcontentloaded")
                    payload = response.value.json()
                except PWTimeout:
                    return None
                time.sleep(pause)
                return payload

            for league, season in seasons:
                fixtures_path = urlparse(MatchUrl.get(league=league, page_type="fixtures")).path
                page.goto(f"{site}{fixtures_path}?season={season}&page=9999&group=by-date",
                          wait_until="domcontentloaded")
                page_data = page.evaluate(
                    "() => document.getElementById('__NEXT_DATA__')?.textContent")
                fixtures = _get(json.loads(page_data or "{}"),
                                "props", "pageProps", "fixtures", "allMatches")
                if not fixtures:
                    print(f"{league} {season}: fixture list could not be read")
                    gaps[(league, season)] = None
                    continue
                league_id = fixtures_path.split("/")[2]   # /leagues/47/fixtures/...
                FIXTURES_OUT.mkdir(exist_ok=True)
                (FIXTURES_OUT / f"{league_id}_{season}.json").write_text(
                    json.dumps(fixtures, indent=2))
                still_missing = self.download_matches(fixtures, fetch_match)
                print(f"{league} {season}: {len(fixtures)} listed, "
                      f"{len(still_missing)} not downloaded {still_missing or ''}")
                if still_missing:
                    gaps[(league, season)] = still_missing
            browser.close()
        return gaps

    def download_matches(self, fixtures, fetch_match, attempts=3) -> list[int]:
        """Save every listed match that has been played and is not on disk yet.

        A game that has not been played is skipped: its match page has no
        result to save, and a file saved now would never be refreshed. It
        reaches the database through ingest_fixtures() instead.

        `fixtures` is a FotMob fixture list. `fetch_match(match_id, page_url)`
        returns that match's matchDetails payload, or None when it could not
        be had. Each match gets `attempts` tries, because a single timeout
        used to lose it for good, and a response is only saved if it is the
        match that was asked for.

        Returns the ids still not on disk, so a gap is reported to the
        caller instead of scrolling past in the log.
        """
        still_missing = []
        for fixture in fixtures:
            match_id = int(fixture["id"])
            out_file = OUT / f"{match_id}.json"
            if out_file.exists() or not _get(fixture, "status", "finished"):
                continue
            for _ in range(attempts):
                payload = fetch_match(match_id, fixture["pageUrl"])
                if str(_get(payload, "general", "matchId")) == str(match_id):
                    out_file.write_text(json.dumps(payload, indent=2))
                    break
            else:
                still_missing.append(match_id)
        return still_missing

    def update_database(self, seasons=None, **scrape_options) -> dict:
        """Bring the archive and the database up to date.

        For each (league, season), the seasons in progress today unless told
        otherwise: download every match played since the last run, save the
        fixture list, then rebuild the database, so games not played yet are
        in it as not-completed matches. Safe to interrupt and run again, as
        nothing already on disk is downloaded twice.

        Returns the scrape's gaps (see scrape_matches); `scrape_options` are
        passed through to it.
        """
        if seasons is None:
            seasons = current_seasons(date.today())
        gaps = self.scrape_matches(seasons, **scrape_options)
        self.build_database()
        return gaps

    def build_database(self) -> None:
        """Turn the scraped files on disk into a complete database.

        Order matters. Match pages go in first, so a fixture list only adds
        the games they do not cover (the ones not played yet). A squad
        attaches to a season row that only exists once that season's matches
        or fixtures are in, and the aggregates read all of it.
        """
        self.inject_data()
        self.ingest_fixtures()
        self.ingest_squads()
        build_team_seasons(self.conn)
        build_player_seasons(self.conn)

    def inject_data(self):
        for file in sorted(OUT.glob("*.json")):
            try:
                data = json.loads(file.read_text())
            except json.JSONDecodeError as e:
                print(f"CORRUPT {file.name}: {e}")
                continue

            bundle = self.parse_match(data)

            errors = bundle.validate()
            if not bundle.is_insertable:
                print(f"SKIP {file.name}: {errors}")
                continue
            if errors or bundle.warnings:
                print(f"{file.name}: {errors + bundle.warnings}")
            if bundle.unmapped_keys:
                self.global_unmapped_keys.update(bundle.unmapped_keys)
                print(f"{file.name}: NEW FOTMOB KEYS {bundle.unmapped_keys}")

            with self.conn:
                try:
                    self.insert_bundle(bundle)
                except Exception as e:
                    import traceback
                    traceback.print_exc()


    @staticmethod
    def _squad_formation(players: list) -> Optional[str]:
        """'4-2-3-1' from the published pitch layout. Players sharing a y
        value form a line; the deepest line is the keeper and is dropped."""
        lines: dict[float, int] = defaultdict(int)
        for p in players:
            y = (p.get("verticalLayout") or {}).get("y")
            if y is None:
                return None
            lines[round(float(y), 2)] += 1
        if len(lines) < 2:
            return None
        ordered = [lines[y] for y in sorted(lines)]
        return "-".join(str(n) for n in ordered[1:])

    def parse_squad(self, path: Path) -> Optional[SeasonSquadRecord]:
        """totw/{leagueId}_{season}_{roundId}.json -> SeasonSquadRecord.

        The season segment is already in `seasons.name` form ('2025-2026',
        or '2025' for calendar-year leagues), so it joins directly."""
        try:
            players = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            print(f"CORRUPT {path.name}: {e}")
            return None
        if not players:
            return None

        league_id, season_name, round_id = path.stem.split("_", 2)
        round_id = round_id.replace("-", "/") if round_id != season_name else round_id
        row = self.conn.execute(
            "SELECT id FROM seasons WHERE league_id=? AND name=?",
            (int(league_id), season_name)).fetchone()
        if row is None:
            print(f"SKIP {path.name}: no season row for league {league_id} {season_name}")
            return None

        rec = SeasonSquadRecord(
            season_id=row[0],
            squad_type="team_of_the_season" if round_id == "TOTS" else "team_of_the_week",
            squad_name=round_id,
            formation=self._squad_formation(players),
            source_url=SEASON_AWARDS_URL.BASE_URL.format(PAGE="team"),
        )
        for i, p in enumerate(players):
            vl = p.get("verticalLayout") or {}
            rec.players.append(SeasonSquadPlayerRecord(
                player_id=_int(p.get("id")),
                team_id=_int(p.get("teamId")),
                position=fine_position(vl),
                formation_slot=(f"{vl.get('x')},{vl.get('y')}"
                                if vl.get("x") is not None else None),
                selection_order=i,
                rating=to_num((p.get("rating") or {}).get("num")),
            ))
        return rec

    def insert_squad(self, rec: SeasonSquadRecord) -> None:
        """Upsert the squad on its natural key, then replace its XI."""
        for p in rec.players:
            if p.player_id is not None:
                self.conn.execute(
                    "INSERT OR IGNORE INTO players (id, name) VALUES (?, '<unknown>')",
                    (p.player_id,))
            if p.team_id is not None:
                self.conn.execute(
                    "INSERT OR IGNORE INTO teams (id, name) VALUES (?, '<unknown>')",
                    (p.team_id,))

        upsert(self.conn, "season_squads", {
            "season_id": rec.season_id, "squad_type": rec.squad_type,
            "squad_name": rec.squad_name, "formation": rec.formation,
            "source": rec.source, "source_url": rec.source_url,
        }, pk=("season_id", "squad_type", "squad_name"))
        squad_id = self.conn.execute(
            "SELECT id FROM season_squads WHERE season_id=? AND squad_type=? AND squad_name=?",
            (rec.season_id, rec.squad_type, rec.squad_name)).fetchone()[0]

        self.conn.execute("DELETE FROM season_squad_players WHERE season_squad_id=?", (squad_id,))
        rows = []
        for p in rec.players:
            if p.player_id is None:
                continue
            d = asdict(p)
            d["season_squad_id"] = squad_id
            rows.append(d)
        insert_rows(self.conn, "season_squad_players", rows)

    def ingest_squads(self) -> None:
        """Parse everything in totw/ into season_squads + season_squad_players."""
        ok = skipped = 0
        for f in sorted(TOTW_OUT.glob("*.json")):
            rec = self.parse_squad(f)
            if rec is None:
                skipped += 1
                continue
            with self.conn:
                self.insert_squad(rec)
            ok += 1
        print(f"squads: {ok} ingested, {skipped} skipped")

    @staticmethod
    def _status_label(status: dict) -> Optional[str]:
        """FotMob's own label when it sends one ("Full-Time", "Postponed",
        "Pen 4 - 1"); otherwise what the flags say. A game that has not
        kicked off has no label at all."""
        return (_get(status, "reason", "long")
                or ("finished" if status.get("finished") else None)
                or ("Not started" if status.get("started") is False else None))

    @staticmethod
    def _winner_on_score(m: MatchRecord) -> Optional[int]:
        """The winning team's id from the score of a finished match; None for
        a draw or a match with no result yet."""
        if not m.finished or m.home_score is None or m.away_score is None:
            return None
        if m.home_score > m.away_score:
            return m.home_team_id
        if m.away_score > m.home_score:
            return m.away_team_id
        return None

    @staticmethod
    def _parse_fixture(entry: dict, league_id: int) -> MatchRecord:
        """One entry of a season's fixture list -> MatchRecord."""
        status = entry.get("status") or {}
        home_score, _, away_score = (status.get("scoreStr") or "").partition(" - ")
        m = MatchRecord(
            id=_int(entry.get("id")),
            league_id=league_id,
            parent_league_id=league_id,
            home_team_id=canonical_team_id(_int(_get(entry, "home", "id"))),
            away_team_id=canonical_team_id(_int(_get(entry, "away", "id"))),
            home_team_name=_get(entry, "home", "name"),
            away_team_name=_get(entry, "away", "name"),
            round=entry.get("round"),
            # the list has no stage name; playoff rounds are the non-numeric
            # ones ('1/8', '1/4', '1/2', 'final')
            stage="regular_season" if str(entry.get("round")).isdigit() else "playoff",
            kickoff_time_utc=status.get("utcTime"),
            status=MatchPipeline._status_label(status),
            home_score=_int(home_score),
            away_score=_int(away_score),
            finished=status.get("finished"),
            cancelled=status.get("cancelled"),
        )
        m.winner_team_id = MatchPipeline._winner_on_score(m)
        return m

    def ingest_fixtures(self) -> None:
        """Load fixtures/{leagueId}_{season}.json, the season lists the
        scraper saves, as match rows.

        This is how a game that has not been played gets into the database:
        the list knows the teams, round and kickoff, and the row is stored as
        not completed. When the game is played its match page is ingested
        under the same id and completes the row in place. A match already
        completed from its match page is left alone, so a stale list on disk
        cannot undo it.
        """
        for f in sorted(FIXTURES_OUT.glob("*.json")):
            league_id = int(f.stem.split("_", 1)[0])
            for entry in json.loads(f.read_text()):
                match = self._parse_fixture(entry, league_id)
                if any((name or "").startswith("Winner ")
                       for name in (match.home_team_name, match.away_team_name)):
                    continue  # a bracket slot ("Winner QF 4"), not a club yet
                held = self.conn.execute(
                    "SELECT is_completed FROM matches WHERE id = ?", (match.id,)).fetchone()
                if held and held[0]:
                    continue  # already ingested from its match page, which knows more
                with self.conn:
                    self.insert_bundle(MatchBundle(match=match))

    def parse_match(self, data: dict) -> MatchBundle:
        ctx = ParseContext()
        m = self._parse_match(data, ctx)
        events = self._parse_events(data, m)
        appearances = self._parse_appearances(data, m, ctx)
        self._apply_timeline_counts(appearances, events)
        for appearance in appearances:   # after the timeline: it needs penalties scored
            self._fill_known_zeros(appearance, m)
        return MatchBundle(
            match=m,
            team_stats=self._parse_team_stats(data, m, ctx),
            appearances=appearances,
            events=events,
            shots=self._parse_shots(data, m, ctx),
            players=self._parse_players(data),
            coaches=self._parse_coaches(data, m),
            momentum=self._parse_momentum(data, m),
            weather=self._parse_weather(data, m),
            warnings=ctx.warnings,
            unmapped_keys=ctx.unmapped_keys,
        )


    def _get_or_create_season(self, m: MatchRecord) -> int:
        # Key on the parent competition, not the stage the match was filed
        # under. MLS files intra-conference games under one leagueId per
        # conference and inter-conference games under 130, all with
        # parentLeagueId 130; keying on leagueId split each MLS season in
        # three. For leagues that are their own parent this changes nothing.
        league_id = m.parent_league_id or m.league_id or 0
        name = season_name_for(m)
        key = (league_id, name)
        if key in self._season_cache:
            return self._season_cache[key]
        self.conn.execute("INSERT OR IGNORE INTO leagues (id, name) VALUES (?, ?)",
                          (league_id, m.league_name or "<unknown>"))
        row = self.conn.execute("SELECT id FROM seasons WHERE league_id=? AND name=?",
                                (league_id, name)).fetchone()
        sid = row[0] if row else self.conn.execute(
            "INSERT INTO seasons (league_id, name) VALUES (?, ?)",
            (league_id, name)).lastrowid
        self._season_cache[key] = sid
        return sid

    def insert_bundle(self, bundle: MatchBundle):
        """FK order: league/season -> teams -> players -> coaches -> match ->
        children. Call inside `with self.conn:` (one transaction per match)."""
        m = bundle.match
        season_id = self._get_or_create_season(m)

        # teams
        for tid, tname in ((m.home_team_id, m.home_team_name),
                           (m.away_team_id, m.away_team_name)):
            if tid:
                upsert(self.conn, "teams", {"id": tid, "name": tname or "<unknown>"})

        # players: enriched master data (coalesce: never downgrade a known
        # name/nationality to NULL), then stubs for ids only seen in events/shots
        known = set()
        for p in bundle.players:
            row = asdict(p)
            row.pop("is_goalkeeper", None)
            row["name"] = row["name"] or "<unknown>"
            upsert(self.conn, "players", row, coalesce=True)
            known.add(p.id)

        # player stubs: ids referenced anywhere without master data
        referenced = ({e.player_id for e in bundle.events}
                      | {e.related_player_id for e in bundle.events}
                      | {s.player_id for s in bundle.shots}
                      | {s.keeper_id for s in bundle.shots}
                      | {a.player_id for a in bundle.appearances})
        for pid in referenced - known - {None}:
            self.conn.execute(
                "INSERT OR IGNORE INTO players (id, name) VALUES (?, '<unknown>')", (pid,))

        # team stubs: alt ids the remap couldn't resolve
        known_teams = {m.home_team_id, m.away_team_id}
        referenced_teams = ({a.team_id for a in bundle.appearances}
                            | {s.team_id for s in bundle.shots}
                            | {t.team_id for t in bundle.team_stats}) - known_teams - {None}
        for tid in referenced_teams:
            self.conn.execute(
                "INSERT OR IGNORE INTO teams (id, name) VALUES (?, '<unknown>')", (tid,))

        for c in bundle.coaches:
            upsert(self.conn, "coaches",
                   {"id": c.coach_id, "name": c.name or "<unknown>",
                    "first_name": c.first_name, "last_name": c.last_name,
                    "country_code": c.country_code, "country_name": c.country_name},
                   coalesce=True)

        row = asdict(m)
        for k in ("league_id", "parent_league_id", "league_name", "home_team_name",
                  "away_team_name", "finished", "cancelled"):
            row.pop(k, None)
        row["season_id"] = season_id
        # A result that stands. "Abandoned" is finished AND cancelled (it is
        # replayed as a separate fixture), so both flags are needed; the
        # status text is a display label and varies ("Pen 4 - 1").
        row["is_completed"] = int(bool(m.finished) and not m.cancelled)
        upsert(self.conn, "matches", row)

        # natural-PK children: OR REPLACE is idempotent
        replace_rows(self.conn, "match_team_stats", [asdict(t) for t in bundle.team_stats])
        apps = []
        for a in bundle.appearances:
            d = asdict(a)
            d.pop("player_name", None)
            apps.append(d)
        replace_rows(self.conn, "appearances", apps)
        replace_rows(self.conn, "match_coaches",
                     [{"match_id": c.match_id, "team_id": c.team_id, "coach_id": c.coach_id}
                      for c in bundle.coaches])
        replace_rows(self.conn, "match_momentum", [asdict(x) for x in bundle.momentum])

        # surrogate-PK children: delete-then-insert or they duplicate on re-run
        self.conn.execute("DELETE FROM match_events WHERE match_id = ?", (m.id,))
        self.conn.execute("DELETE FROM shots WHERE match_id = ?", (m.id,))
        insert_rows(self.conn, "match_events", [asdict(e) for e in bundle.events])
        insert_rows(self.conn, "shots", [asdict(s) for s in bundle.shots])
        if bundle.weather:
            upsert(self.conn, "match_weather", asdict(bundle.weather),
                   pk=("match_id",), coalesce=True)

    @staticmethod
    def _parse_match(data: dict, ctx: ParseContext) -> MatchRecord:
        g = data.get("general") or {}
        status = _get(data, "header", "status", default={}) or {}
        info = _get(data, "content", "matchFacts", "infoBox", default={}) or {}
        m = MatchRecord(
            id=_int(g.get("matchId")),
            league_id=_int(g.get("leagueId")),
            parent_league_id=_int(g.get("parentLeagueId")),
            league_name=g.get("leagueName"),
            home_team_id=canonical_team_id(_int(_get(g, "homeTeam", "id"))),
            away_team_id=canonical_team_id(_int(_get(g, "awayTeam", "id"))),
            home_team_name=_get(g, "homeTeam", "name"),
            away_team_name=_get(g, "awayTeam", "name"),
            match_name=g.get("matchName"),
            round=str(g.get("matchRound")) if g.get("matchRound") is not None else None,
            round_name=g.get("leagueRoundName"),
            stage="playoff" if "playoff" in (g.get("leagueName") or "").lower()
                  else "regular_season",
            kickoff_time_utc=g.get("matchTimeUTCDate"),
            status=MatchPipeline._status_label(status),
            result_string=status.get("scoreStr"),
            finished=status.get("finished"),
            cancelled=status.get("cancelled"),
            coverage_level=g.get("coverageLevel"),
            referee_name=_get(info, "Referee", "text"),
            attendance=_int(info.get("Attendance")),
            stadium_name=_get(info, "Stadium", "name"),
            stadium_city=_get(info, "Stadium", "city"),
            stadium_country=_get(info, "Stadium", "country"),
            stadium_lat=to_num(_get(info, "Stadium", "lat")),
            stadium_long=to_num(_get(info, "Stadium", "long")),
            stadium_capacity=_int(_get(info, "Stadium", "capacity")),
            stadium_surface=_get(info, "Stadium", "surface"),
            highlights_url=_get(data, "content", "matchFacts", "highlights", "url"),
        )

        # scores: match header.teams to home/away by id, don't trust ordering
        # A game that has not kicked off is sent with a 0-0 placeholder.
        teams = [] if status.get("started") is False else _get(data, "header", "teams", default=[])
        for t in teams or []:
            tid = canonical_team_id(_int(t.get("id")))
            if tid == m.home_team_id:
                m.home_score = _int(t.get("score"))
            elif tid == m.away_team_id:
                m.away_score = _int(t.get("score"))

        m.winner_team_id = MatchPipeline._winner_on_score(m)
        # penalties override (whoLostOnPenalties gives the loser)
        lost_pens = status.get("whoLostOnPenalties")
        if lost_pens:
            if lost_pens == m.home_team_name:
                m.winner_team_id = m.away_team_id
            elif lost_pens == m.away_team_name:
                m.winner_team_id = m.home_team_id

        # halftime from the "Half" timeline event marked HT
        for ev in _get(data, "content", "matchFacts", "events", "events", default=[]) or []:
            if ev.get("type") == "Half" and ev.get("halfStrShort") == "HT":
                m.home_halftime_score = _int(ev.get("homeScore"))
                m.away_halftime_score = _int(ev.get("awayScore"))
                break

        if m.id is None:
            ctx.warnings.append("general.matchId missing")
        return m

    @staticmethod
    def _parse_team_stats_period(period: str, groups: list, m: MatchRecord,
                                 ctx: ParseContext) -> list[TeamStatsRecord]:
        pairs: dict[str, list] = {}
        for group in groups:
            for item in group.get("stats") or []:
                if item.get("type") == "title":
                    continue
                key = item.get("key")
                vals = item.get("stats")
                if key and isinstance(vals, list) and len(vals) == 2 and key not in pairs:
                    pairs[key] = vals
        if not pairs:
            return []

        home = TeamStatsRecord(match_id=m.id, team_id=m.home_team_id, period=period, is_home=True)
        away = TeamStatsRecord(match_id=m.id, team_id=m.away_team_id, period=period, is_home=False)

        for key, (hv, av) in pairs.items():
            if key in TEAM_FRACTION_MAP:
                count_col, pct_col = TEAM_FRACTION_MAP[key]
                for rec, v in ((home, hv), (away, av)):
                    cnt, pct = split_pct(v)
                    setattr(rec, count_col, _int(cnt))
                    if pct_col:
                        setattr(rec, pct_col, pct)
            elif key in TEAM_STAT_MAP:
                col = TEAM_STAT_MAP[key]
                for rec, v in ((home, hv), (away, av)):
                    n = to_num(v)
                    setattr(rec, col, n)
            elif key not in TEAM_IGNORED:
                ctx.unmapped_keys.add(f"team:{key}")

        # derive pass accuracy if missing but counts present
        for rec in (home, away):
            if rec.pass_accuracy_pct is None:
                rec.pass_accuracy_pct = _pct_ratio(rec.accurate_passes, rec.total_passes)
        return [home, away]

    def _parse_team_stats(self, data: dict, m: MatchRecord, ctx: ParseContext) -> list[TeamStatsRecord]:
        """One home+away pair per period FotMob provides ('All', 'FirstHalf',
        'SecondHalf', extra-time keys in cup games). Iterated dynamically so new
        period names flow through without a code change."""
        periods = _get(data, "content", "stats", "Periods", default={}) or {}
        out: list[TeamStatsRecord] = []
        for period, block in periods.items():
            groups = (block or {}).get("stats") or []
            out.extend(self._parse_team_stats_period(period, groups, m, ctx))

        if not any(r.period == "All" for r in out):
            ctx.warnings.append("no team stats (content.stats.Periods.All empty — low coverage?)")

        # formations are full-match facts -> attach to the 'All' rows only
        for rec in out:
            if rec.period == "All":
                side = "homeTeam" if rec.is_home else "awayTeam"
                rec.formation = _get(data, "content", "lineup", side, "formation")
        return out

    @staticmethod
    def _lineup_index(data: dict) -> dict[int, dict]:
        """player_id -> {is_starter, shirt_number, minute_entered, minute_left, potm}"""
        out: dict[int, dict] = {}
        lineup = _get(data, "content", "lineup", default={}) or {}
        for side in ("homeTeam", "awayTeam"):
            team = lineup.get(side) or {}
            for group, is_starter in (("starters", True), ("subs", False)):
                for p in team.get(group) or []:
                    pid = _int(p.get("id"))
                    if pid is None:
                        continue
                    perf = p.get("performance") or {}
                    entry = {
                        "is_home_side": side == "homeTeam",
                        "is_starter": is_starter,
                        "shirt_number": _int(p.get("shirtNumber")),
                        "minute_entered": 0 if is_starter else None,
                        "minute_left": None,
                        "potm": bool(perf.get("playerOfTheMatch")),
                        # master-data enrichment carried through to records
                        "first_name": p.get("firstName") or None,
                        "last_name": p.get("lastName") or None,
                        "country_name": p.get("countryName"),
                        "country_code": p.get("countryCode"),
                        "market_value": _int(p.get("marketValue")),
                        "age": _int(p.get("age")),
                        "position": PLAYER_POSITION.get(p.get("usualPlayingPositionId")),
                        "lineup_position": fine_position(p.get("verticalLayout")),
                        "formation_slot": _int(p.get("positionId")),
                        # only the captain carries the flag; nobody is sent False
                        "captain": True if p.get("isCaptain") else None,
                    }
                    for se in perf.get("substitutionEvents") or []:
                        if se.get("type") == "subIn":
                            entry["minute_entered"] = _int(se.get("time"))
                        elif se.get("type") == "subOut":
                            entry["minute_left"] = _int(se.get("time"))
                    out[pid] = entry
        return out

    @staticmethod
    def _remap_team_id(team_id, m: MatchRecord, li: Optional[dict],
                       alt_map: dict, unresolved: set):
        """Old FotMob payloads sometimes use an ALTERNATE team id in playerStats
        (e.g. Juventus 956184 vs canonical 9885). A match only has two teams, so
        resolve via the player's lineup side, LEARNING the alt->canonical mapping
        in alt_map. Rows that can't resolve directly (player not in lineup) get a
        second chance in the caller's post-pass: if any lineup player taught us
        the same alt id, apply that mapping. Truly unresolvable ids stay as-is
        (insert-side team stub is the last-resort safety net)."""
        if team_id is None or team_id in (m.home_team_id, m.away_team_id):
            return team_id
        side = li.get("is_home_side") if li else None
        if side:
            alt_map[team_id] = m.home_team_id
            return m.home_team_id
        if side is False:
            alt_map[team_id] = m.away_team_id
            return m.away_team_id
        unresolved.add(team_id)
        return team_id

    @staticmethod
    def _fill_known_zeros(rec: AppearanceRecord, m: MatchRecord) -> None:
        """Turn the blanks that are really zeros into zeros, in place.

        FotMob leaves a stat out when it is zero, so a player who took no
        shots has no xG entry at all. Stored as-is, a blank would mean two
        things: "this match has no xG data" and "the value was zero". Where
        the match is flagged as having xG and the player was on the pitch,
        the second is a known zero:

            xg, npxg     0 when he took no shots
            npxg         also 0 when every shot he took was a penalty
            xgot         0 when he had no shot on target
            xa           0 when he created no chances (FotMob never sends an
                         xA of zero; one that rounds to 0.00 is left out)
            xg_plus_xa   xg + xa when both are known, which is what FotMob's
                         own figure always equals

        Everything else stays blank, meaning unknown: a match without xG
        coverage, a substitute who never came on, and a shot or a created
        chance that FotMob sent no value for.

        goals_prevented is deliberately not handled here. FotMob only began
        sending it for most goalkeepers in 2024-25, so in earlier seasons a
        blank means "not measured" even though the match has xG.
        """
        if m.coverage_level != "xG" or not rec.minutes_played:
            return
        if not rec.shots:
            if rec.xg is None:
                rec.xg = 0.0
            if rec.npxg is None:
                rec.npxg = 0.0
        penalties_taken = (rec.penalties_scored or 0) + (rec.penalties_missed or 0)
        if rec.npxg is None and rec.xg is not None and rec.shots == penalties_taken:
            rec.npxg = 0.0
        if not rec.shots_on_target and rec.xgot is None:
            rec.xgot = 0.0
        if not rec.chances_created and rec.xa is None:
            rec.xa = 0.0
        if rec.xg_plus_xa is None and rec.xg is not None and rec.xa is not None:
            rec.xg_plus_xa = round(rec.xg + rec.xa, 2)

    def _parse_appearances(self, data: dict, m: MatchRecord, ctx: ParseContext) -> list[AppearanceRecord]:
        pstats = _get(data, "content", "playerStats", default={}) or {}
        lineup = self._lineup_index(data)
        alt_map: dict = {}
        unresolved: set = set()
        out: list[AppearanceRecord] = []

        for pid_str, p in pstats.items():
            pid = _int(p.get("id")) or _int(pid_str)
            rec = AppearanceRecord(
                match_id=m.id,
                player_id=pid,
                player_name=p.get("name"),
                team_id=canonical_team_id(_int(p.get("teamId"))),
                player_of_match=bool(p.get("isPotm")) or None,
            )

            li = lineup.get(pid)
            rec.team_id = self._remap_team_id(rec.team_id, m, li, alt_map, unresolved)
            if li:
                rec.is_starter = li["is_starter"]
                rec.is_substitute = not li["is_starter"]
                rec.shirt_number = li["shirt_number"]
                rec.minute_entered = li["minute_entered"]
                rec.minute_left = li["minute_left"]
                rec.market_value = li["market_value"]
                rec.age_at_match = li["age"]
                rec.position = li["position"]
                rec.lineup_position = li["lineup_position"]
                rec.formation_slot = li["formation_slot"]
                rec.captain = li["captain"]
                if li["potm"]:
                    rec.player_of_match = True

            # flatten stat groups into key -> stat_obj (first occurrence wins)
            flat: dict[str, dict] = {}
            for group in p.get("stats") or []:
                for label, obj in (group.get("stats") or {}).items():
                    if not isinstance(obj, dict):
                        continue
                    key = obj.get("key") or label
                    flat.setdefault(key, obj)

            # unused-sub rows have stats: [] — keep the row (lineup info) but no stats
            for key, obj in flat.items():
                if key in PLAYER_FRACTION_MAP:
                    v_col, t_col, pct_col = PLAYER_FRACTION_MAP[key]
                    setattr(rec, v_col, _int(stat_value(obj)))
                    setattr(rec, t_col, _int(stat_total(obj)))
                    if pct_col:
                        setattr(rec, pct_col, _pct_ratio(stat_value(obj), stat_total(obj)))
                elif key in PLAYER_STAT_MAP:
                    col, caster = PLAYER_STAT_MAP[key]
                    v = stat_value(obj)  # may be absent entirely -> None
                    n = to_num(v)
                    if n is not None:
                        setattr(rec, col, caster(n))
                elif key not in PLAYER_IGNORED:
                    ctx.unmapped_keys.add(f"player:{key}")

            # duels_attempted = won + lost (lost isn't stored on its own)
            lost = to_num(stat_value(flat.get("duel_lost")))
            if rec.duels_won is not None and lost is not None:
                rec.duels_attempted = rec.duels_won + int(lost)

            # keeper clean sheet, only when we actually know goals_conceded
            if p.get("isGoalkeeper") and rec.goals_conceded is not None:
                rec.clean_sheet = rec.goals_conceded == 0

            out.append(rec)

        # second pass: rows that couldn't resolve directly (player not in lineup)
        # inherit the mapping other players taught us for the same alt id
        if unresolved & set(alt_map):
            for rec in out:
                if rec.team_id in alt_map:
                    rec.team_id = alt_map[rec.team_id]
            unresolved -= set(alt_map)

        if alt_map:
            ctx.warnings.append(
                f"remapped alt team ids {sorted(alt_map)} -> canonical home/away")
        if unresolved:
            ctx.warnings.append(
                f"UNRESOLVED foreign team ids {sorted(unresolved)} in appearances "
                f"(no lineup evidence for this alt id)")
        return out

    @staticmethod
    def _parse_events(data: dict, m: MatchRecord) -> list[EventRecord]:
        events = _get(data, "content", "matchFacts", "events", "events", default=[]) or []
        out: list[EventRecord] = []
        for i, ev in enumerate(events):
            etype = ev.get("type")
            if etype == "Half":
                continue  # period markers, not events
            rec = EventRecord(
                match_id=m.id,
                fotmob_event_id=_int(ev.get("eventId")),
                minute=_int(ev.get("time")),
                added_time=_int(ev.get("overloadTime")),
                event_type=(etype or "").lower() or None,
                event_type_raw=etype,
                is_home=ev.get("isHome"),
                home_score=_int(ev.get("homeScore")),
                away_score=_int(ev.get("awayScore")),
                sort_order=i,
            )
            if rec.is_home:
                rec.team_id = m.home_team_id
            elif rec.is_home is False:
                rec.team_id = m.away_team_id

            pid = _get(ev, "player", "id")
            rec.player_id = _int(pid)

            if etype == "Goal":
                rec.is_goal = True
                rec.is_own_goal = bool(ev.get("ownGoal"))
                rec.is_penalty = ev.get("goalDescriptionKey") == "penalty"
                rec.is_penalty_shootout = bool(ev.get("isPenaltyShootoutEvent"))
                rec.event_description = ev.get("goalDescription")
                new_score = ev.get("newScore")
                if isinstance(new_score, list) and len(new_score) == 2:
                    rec.home_score = _int(new_score[0])
                    rec.away_score = _int(new_score[1])
            elif etype == "Card":
                rec.card_type = ev.get("card")
            elif etype == "Substitution":
                swap = ev.get("swap") or []
                # swap[0] = player coming ON, swap[1] = player going OFF
                if len(swap) >= 1:
                    rec.player_id = _int(_get(swap[0], "id"))
                if len(swap) >= 2:
                    rec.related_player_id = _int(_get(swap[1], "id"))

            out.append(rec)
        return out

    @staticmethod
    def _parse_shots(data: dict, m: MatchRecord, ctx: ParseContext) -> list[ShotRecord]:
        shots = _get(data, "content", "shotmap", "shots", default=[]) or []
        out: list[ShotRecord] = []
        for s in shots:
            on_goal = s.get("onGoalShot") or {}
            etype = s.get("eventType")
            if etype in SHOT_OUTCOME:
                outcome = SHOT_OUTCOME[etype]
            elif etype == "AttemptSaved":
                outcome = "Blocked" if s.get("isBlocked") else "Saved"
            else:
                outcome = etype  # unknown future type: pass through raw
            out.append(ShotRecord(
                match_id=m.id,
                fotmob_shot_id=_int(s.get("id")),
                outcome=outcome,
                body_part=BODY_PART.get(s.get("shotType"),
                                        "Other" if s.get("shotType") else None),
                is_saved=(etype == "AttemptSaved" and not s.get("isBlocked")),
                is_from_inside_box=s.get("isFromInsideBox"),
                is_saved_off_line=s.get("isSavedOffLine"),
                team_id=_int(s.get("teamId")),
                player_id=_int(s.get("playerId")),
                keeper_id=_int(s.get("keeperId")),
                minute=_int(s.get("min")),
                added_time=_int(s.get("minAdded")),
                period=s.get("period"),
                event_type_raw=s.get("eventType"),
                shot_type=s.get("shotType"),
                situation=s.get("situation"),
                x=to_num(s.get("x")),
                y=to_num(s.get("y")),
                blocked_x=to_num(s.get("blockedX")),
                blocked_y=to_num(s.get("blockedY")),
                goal_crossed_y=to_num(s.get("goalCrossedY")),
                goal_crossed_z=to_num(s.get("goalCrossedZ")),
                on_goal_x=to_num(on_goal.get("x")),
                on_goal_y=to_num(on_goal.get("y")),
                on_goal_zoom_ratio=to_num(on_goal.get("zoomRatio")),
                xg=to_num(s.get("expectedGoals")),
                xgot=to_num(s.get("expectedGoalsOnTarget")),
                is_goal=s.get("eventType") == "Goal",
                is_own_goal=s.get("isOwnGoal"),
                is_big_chance=s.get("isBigChance"),
                is_blocked=s.get("isBlocked"),
                is_on_target=s.get("isOnTarget"),
                is_from_penalty=s.get("situation") == "Penalty",
                is_header=s.get("shotType") == "Header",
            ))
        if not shots:
            ctx.warnings.append("no shotmap (pre-xG season or low coverage)")
        return out

    def _parse_players(self, data: dict) -> list[PlayerRecord]:
        """Master-data for the players upsert: names + optaId from playerStats,
        nationality/full names from the lineup block."""
        pstats = _get(data, "content", "playerStats", default={}) or {}
        lineup = self._lineup_index(data)
        out: list[PlayerRecord] = []
        for pid_str, p in pstats.items():
            pid = _int(p.get("id")) or _int(pid_str)
            if pid is None:
                continue
            li = lineup.get(pid) or {}
            out.append(PlayerRecord(
                id=pid,
                name=p.get("name"),
                first_name=li.get("first_name"),
                last_name=li.get("last_name"),
                nationality=li.get("country_name"),
                country_code=li.get("country_code"),
                opta_id=str(p["optaId"]) if p.get("optaId") is not None else None,
                is_goalkeeper=p.get("isGoalkeeper"),
            ))
        return out

    @staticmethod
    def _parse_coaches(data: dict, m: MatchRecord) -> list[MatchCoachRecord]:
        out: list[MatchCoachRecord] = []
        for side, team_id in (("homeTeam", m.home_team_id), ("awayTeam", m.away_team_id)):
            c = _get(data, "content", "lineup", side, "coach", default=None)
            if not isinstance(c, dict) or c.get("id") is None:
                continue
            out.append(MatchCoachRecord(
                match_id=m.id,
                team_id=team_id,
                coach_id=_int(c.get("id")),
                name=c.get("name"),
                first_name=c.get("firstName") or None,
                last_name=c.get("lastName") or None,
                country_code=c.get("countryCode"),
                country_name=c.get("countryName"),
            ))
        return out

    @staticmethod
    def _parse_momentum(data: dict, m: MatchRecord) -> list[MomentumRecord]:
        points = (_get(data, "content", "momentum", "main", "data")
                  or _get(data, "content", "matchFacts", "momentum", "main", "data")
                  or [])
        out: list[MomentumRecord] = []
        seen: set[float] = set()
        for pt in points:
            minute = to_num(pt.get("minute")) if isinstance(pt, dict) else None
            if minute is None or minute in seen:
                continue
            seen.add(minute)
            out.append(MomentumRecord(match_id=m.id, minute=minute,
                                      value=to_num(pt.get("value"))))
        return out


    @staticmethod
    def _apply_timeline_counts(appearances: list[AppearanceRecord],
                     events: list[EventRecord]) -> None:
        """Fill the per-player counts that only the match timeline knows, in
        place: cards and penalties scored.

        FotMob does not put either in content.playerStats. A second-yellow
        dismissal arrives as a 'YellowRed' event alongside its own 'Yellow',
        so a sent-off player ends up yellow_cards=1, second_yellow_cards=1,
        red_cards=0, matching how football records it. Shootout kicks are a
        separate list in the payload and are never counted here. Left as NULL
        rather than 0 when there is nothing to count, like every other stat
        column."""
        tally: dict[int, Counter] = defaultdict(Counter)
        for e in events:
            col = CARD_COLUMN.get(e.card_type)
            if e.is_goal and e.is_penalty and not e.is_own_goal:
                col = "penalties_scored"
            if col and e.player_id is not None:
                tally[e.player_id][col] += 1
        for a in appearances:
            for col, n in tally.get(a.player_id, {}).items():
                setattr(a, col, n)

    @staticmethod
    def _parse_weather(data: dict, m: MatchRecord) -> Optional[WeatherRecord]:
        """content.weather -> WeatherRecord, or None when absent.

        FotMob proxies weather.com and does not backfill, so this is only
        present from 2025 onward (~9% of matches). Readings land 1-5h after
        kickoff, i.e. genuine match-day weather, not scrape-day.
        precipChance/validTimeUtc also appear here; no columns, dropped."""
        w = _get(data, "content", "weather")
        if not isinstance(w, dict) or not w:
            return None
        return WeatherRecord(
            match_id=m.id,
            temperature=to_num(w.get("temperature")),
            wind_speed=to_num(w.get("windSpeed")),
            wind_direction=w.get("windDirectionCardinal"),
            icon_code=_int(w.get("iconCode")),
            humidity_pct=to_num(w.get("relativeHumidity")),
            precipitation=to_num(w.get("precipitation")),
            snow=to_num(w.get("snow")),
            cloud_cover_pct=to_num(w.get("cloudCover")),
            description=w.get("description"),
            localized_key=w.get("localizedKey"),
            default_title=w.get("defaultTitle"),
            last_updated=w.get("lastUpdated"),
        )


if __name__ == '__main__':
    scraper = MatchPipeline()
    scraper.build_database()
    print(scraper.global_unmapped_keys)