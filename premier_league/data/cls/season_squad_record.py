from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SeasonSquadPlayerRecord:
    """One slot in a published XI."""
    season_squad_id: Optional[int] = None
    player_id: Optional[int] = None
    team_id: Optional[int] = None
    position: Optional[str] = None        # LB/CB/CDM/RW/ST..., from the pitch layout
    formation_slot: Optional[str] = None  # "x,y" as published
    selection_order: Optional[int] = None
    rank: Optional[int] = None            # not published by FotMob
    rating: Optional[float] = None
    is_captain: Optional[bool] = None     # not published by FotMob


@dataclass
class SeasonSquadRecord:
    """A published XI for a season: team of the season, or one gameweek's
    team of the week. FotMob exposes both through the same endpoint, keyed by
    roundId ('TOTS' or a round id), so squad_name carries the round."""
    season_id: Optional[int] = None
    squad_type: Optional[str] = None      # team_of_the_season | team_of_the_week
    squad_name: Optional[str] = None      # the roundId: 'TOTS', '38', 'final'
    formation: Optional[str] = None       # derived from the y bands, e.g. "4-2-3-1"
    source: str = "fotmob"
    source_url: Optional[str] = None
    players: list = field(default_factory=list)
