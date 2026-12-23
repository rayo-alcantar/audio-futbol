"""Pick the 32 clubs of each South American cup from the season that has just finished."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from audiofutbol.domain.competitions.career_squad import club_key
from audiofutbol.domain.competitions.career_world_catalog import WorldLeagueSpec
from audiofutbol.domain.models import Team

CUPS = ("libertadores", "sudamericana")
CUP_SIZE = 32
SOUTH_AMERICA = frozenset((
    "argentina", "bolivia", "brasil", "chile", "colombia", "ecuador",
    "paraguay", "peru", "uruguay", "venezuela",
))
# Three places of these leagues are worth one of any other, as in the real allocation.
_BIG_LEAGUES = {"argentina": 3, "brasil": 3}


def add_holders(qualifiers: Mapping[str, list[str]], holders: Iterable[str], domestic: Iterable[str]) -> dict[str, list[str]]:
    """The champions of both cups defend their place in the Libertadores, whatever their league gave."""
    own = set(domestic)
    first = list(dict.fromkeys([*qualifiers["libertadores"], *(n for n in holders if n in own)]))
    return {"libertadores": first, "sudamericana": [n for n in qualifiers["sudamericana"] if n not in first]}


def continental_fields(
    leagues: Mapping[str, WorldLeagueSpec], clubs: Mapping[str, Team], country: str,
    qualifiers: Mapping[str, list[str]], tables: Mapping[str, list[tuple[str, int]]],
    holders: Iterable[str] = (),
) -> dict[str, list[str]]:
    """Fill both cups by final league position. No club can be in the two of them."""
    foreign = SOUTH_AMERICA - {club_key(country)}
    ranked = []
    for key, table in tables.items():
        nation = club_key(leagues[key].country)
        if nation not in foreign or not key.endswith(":1"):
            continue
        weight = _BIG_LEAGUES.get(nation, 1)
        ranked += [(place / weight, -clubs[name].level, name) for place, (name, _) in enumerate(table, 1)]
    order = [name for _, _, name in sorted(ranked)]
    domestic = {name for names in qualifiers.values() for name in names}
    champions = [n for n in holders if n not in domestic and club_key(clubs[n].country) in foreign]
    fields: dict[str, list[str]] = {}
    taken: set[str] = set(domestic)
    for cup, invited in (("libertadores", [*champions, *order]), ("sudamericana", order)):
        others = [n for n in dict.fromkeys(invited) if n not in taken]
        fields[cup] = [*qualifiers[cup], *others][:CUP_SIZE]
        taken.update(fields[cup])
    return fields
