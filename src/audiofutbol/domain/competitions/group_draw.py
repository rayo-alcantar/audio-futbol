"""Seeded and manual group assignment for created tournaments (pure domain, no I/O)."""

from __future__ import annotations

from collections.abc import Sequence
from random import Random

from audiofutbol.domain.models import Team

GROUP_SIZE = 4


def group_letter(index: int) -> str:
    """Group names follow the official cups: A, B, C... (up to 16 groups)."""
    return chr(ord("A") + index)


def _country_clashes(groups: Sequence[Sequence[Team]]) -> int:
    penalty = 0
    for group in groups:
        counts: dict[str, int] = {}
        for team in group:
            if team.country:  # Teams without a country can never clash.
                counts[team.country] = counts.get(team.country, 0) + 1
        penalty += sum(v * (v - 1) // 2 for v in counts.values())
    return penalty


def _improve(groups: list[list[Team]]) -> int:
    """Swap same-pot teams between groups while that reduces same-country pairs."""
    penalty = _country_clashes(groups)
    improved = penalty > 0
    while improved:
        improved = False
        for pot in range(GROUP_SIZE):
            for a in range(len(groups)):
                for b in range(a + 1, len(groups)):
                    groups[a][pot], groups[b][pot] = groups[b][pot], groups[a][pot]
                    swapped = _country_clashes(groups)
                    if swapped < penalty:
                        penalty, improved = swapped, True
                    else:
                        groups[a][pot], groups[b][pot] = groups[b][pot], groups[a][pot]
    return penalty


def draw_seeded_groups(teams: Sequence[Team], rng: Random, attempts: int = 40) -> list[list[Team]]:
    """Draw groups of four using four pots ordered by team level.

    Each group receives one team per pot, drawn at random. Every attempt is then
    refined by swapping teams of the same pot between groups to separate players
    of the same country; the best of ``attempts`` refined draws is kept.
    """
    if len(teams) < GROUP_SIZE or len(teams) % GROUP_SIZE:
        raise ValueError("Los grupos se arman con equipos en múltiplos de cuatro.")
    pool = list(teams)
    rng.shuffle(pool)
    pool.sort(key=lambda team: -team.level)
    count = len(pool) // GROUP_SIZE
    pots = [pool[i * count:(i + 1) * count] for i in range(GROUP_SIZE)]
    best: list[list[Team]] = []
    best_penalty: int | None = None
    for _ in range(attempts):
        for pot in pots:
            rng.shuffle(pot)
        groups = [[pot[g] for pot in pots] for g in range(count)]
        penalty = _improve(groups)
        if best_penalty is None or penalty < best_penalty:
            best, best_penalty = groups, penalty
            if penalty == 0:
                break
    return best


def groups_from_assignment(teams: Sequence[Team], assignment: Sequence[int | None]) -> list[list[Team]]:
    """Build groups from one group index per team, in the same order as ``teams``."""
    if len(teams) != len(assignment) or len(teams) % GROUP_SIZE:
        raise ValueError("Los grupos no coinciden con los participantes.")
    count = len(teams) // GROUP_SIZE
    groups: list[list[Team]] = [[] for _ in range(count)]
    for team, index in zip(teams, assignment):
        if type(index) is not int or not 0 <= index < count:
            raise ValueError(f"Falta asignar un grupo a {team.name}.")
        groups[index].append(team)
    if any(len(group) != GROUP_SIZE for group in groups):
        raise ValueError("Cada grupo debe tener exactamente cuatro equipos.")
    return groups
