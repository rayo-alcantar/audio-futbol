"""Copa América: 16 national teams, four groups of four, knockout rounds and a third-place match.

The tournament reuses the World Cup engine (draw, groups, knockout, saves). It only changes
the identity of the competition (title, save slot, spoken texts) and the official field.
"""

from __future__ import annotations

from audiofutbol.domain.competitions.world_cup import WorldCup
from audiofutbol.domain.models import Team
from audiofutbol.domain.text import normalize_text

# Ten CONMEBOL members followed by the six guests of the 2024 edition (CONCACAF).
CONMEBOL_TEAMS: tuple[str, ...] = (
    "Argentina", "Brasil", "Uruguay", "Colombia", "Ecuador",
    "Paraguay", "Chile", "Perú", "Venezuela", "Bolivia",
)
GUEST_TEAMS: tuple[str, ...] = (
    "México", "Estados Unidos", "Canadá", "Panamá", "Costa Rica", "Jamaica",
)
OFFICIAL_FIELD: tuple[str, ...] = CONMEBOL_TEAMS + GUEST_TEAMS
FIELD_SIZE = 16


def _norm(name: str) -> str:
    return normalize_text(name).strip()


def official_field(pool: list[Team]) -> tuple[list[Team], list[str]]:
    """Pick the official 16 teams from `pool`.

    Returns `(teams, missing_names)`. Official teams that are not in the pool are replaced
    by the strongest remaining teams so the tournament can always be played with 16 teams.
    """
    by_name = {_norm(t.name): t for t in pool}
    chosen: list[Team] = []
    missing: list[str] = []
    for name in OFFICIAL_FIELD:
        team = by_name.get(_norm(name))
        if team is None:
            missing.append(name)
        else:
            chosen.append(team)
    if missing:
        taken = {_norm(t.name) for t in chosen}
        extras = sorted(
            (t for t in pool if _norm(t.name) not in taken), key=lambda t: -t.strength()
        )
        chosen.extend(extras[: FIELD_SIZE - len(chosen)])
    return chosen, missing


class CopaAmerica(WorldCup):
    """Copa América with its own save slot; plays exactly like the 16-team World Cup."""

    KEY = "copa_america"
    TITLE = "Copa América"
    NAME_DE = "de la Copa América"
    NAME_EL = "la Copa América"
    CHAMPION_OF = "de la Copa América"
