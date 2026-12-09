"""Optional prestige layer: titles widen the transfer market of a world career.

The layer is off by default, so existing careers and saves behave exactly as before.
When it is on, the manager starts buying and selling in their own country; every
title adds prestige points that open the clubs of the same continent and, later,
of the whole world. Prestige belongs to the manager and survives a change of club.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from audiofutbol.domain.competitions.career_brazil_rules import CONTINENTAL_TYPES

if TYPE_CHECKING:
    from audiofutbol.domain.competitions.world_career import WorldCareer
    from audiofutbol.domain.models import Team

POINTS = {"liga": 2, "copa": 2, "continental": 3}
KIND_LABELS = {"liga": "liga", "copa": "copa nacional", "continental": "copa continental"}
# (points needed, name, who can be reached)
LEVELS = (
    (0, "Mercado local", "los clubes de tu país"),
    (2, "Mercado regional", "los clubes de tu continente"),
    (5, "Mercado mundial", "los clubes de todo el mundo"),
)


@dataclass(frozen=True)
class TitleRecord:
    year: int
    club: str
    title: str
    kind: str

    @property
    def points(self) -> int:
        return POINTS.get(self.kind, 0)


@dataclass
class CareerUnlocks:
    enabled: bool = False
    titles: list[TitleRecord] = field(default_factory=list)

    @property
    def points(self) -> int:
        return sum(title.points for title in self.titles)

    @property
    def level(self) -> int:
        return sum(self.points >= needed for needed, _, _ in LEVELS) - 1

    @property
    def level_name(self) -> str:
        return LEVELS[self.level][1]

    @property
    def scope(self) -> str:
        return LEVELS[self.level][2]

    @staticmethod
    def title_kind(career: WorldCareer, key: str) -> str:
        if key in career.leagues:
            return "liga"
        return "continental" if key in CONTINENTAL_TYPES else "copa"

    def record(self, year: int, club: str, title: str, kind: str) -> list[str]:
        """Register a title and return the messages the manager should read."""
        if not self.enabled:
            return []
        if kind not in POINTS:
            return []
        before = self.level
        self.titles.append(TitleRecord(year, club, title, kind))
        messages = [f"Prestigio: {title} suma {POINTS[kind]} puntos. Total: {self.points}."]
        if self.level > before:
            messages.append(f"Desbloqueaste el {self.level_name.lower()}: ahora puedes fichar y vender con {self.scope}.")
        return messages

    def enable(self, career: WorldCareer) -> str:
        """Turn the layer on, crediting league titles already won by this manager."""
        self.enabled = True
        known = {(t.year, t.club, t.kind) for t in self.titles}
        for record in career.closed_seasons:
            if record.champion and record.manager_employed and (record.year, record.club, "liga") not in known:
                self.titles.append(TitleRecord(record.year, record.club, record.league, "liga"))
        return (f"Progresión por títulos activada. Tienes {self.points} puntos de prestigio: "
                f"{self.level_name.lower()}, con {self.scope}.")

    def disable(self) -> None:
        self.enabled = False

    def _names(self, career: WorldCareer, same: str) -> set[str]:
        spec = career.leagues[career.division]
        mine = getattr(spec, same)
        return {name for league in career.leagues.values() if getattr(league, same) == mine
                for name in league.club_names}

    def allowed_clubs(self, career: WorldCareer) -> set[str] | None:
        """Names of the clubs the manager can trade with, or None when nothing is restricted."""
        if not self.enabled or self.level >= len(LEVELS) - 1:
            return None
        return self._names(career, "country" if self.level == 0 else "region")

    def check_reach(self, career: WorldCareer, club: Team) -> None:
        allowed = self.allowed_clubs(career)
        if allowed is not None and club.name not in allowed:
            raise ValueError(f"{club.name} está fuera de tu mercado actual. {self.next_goal()}")

    def next_goal(self) -> str:
        if self.level >= len(LEVELS) - 1:
            return "Ya tienes el mercado mundial."
        needed, name, scope = LEVELS[self.level + 1]
        return (f"Te faltan {needed - self.points} puntos de prestigio para el {name.lower()}, "
                f"con {scope}. Una liga o una copa nacional dan {POINTS['liga']} puntos y una copa continental {POINTS['continental']}.")

    def lock_hint(self) -> str:
        if not self.enabled or self.level >= len(LEVELS) - 1:
            return ""
        return f"Tu mercado actual incluye {self.scope}. {self.next_goal()}"

    def status_lines(self) -> list[str]:
        lines = [
            f"Progresión por títulos: {'activada' if self.enabled else 'desactivada'}.",
            f"Prestigio: {self.points} puntos. {self.level_name}, con {self.scope}.",
            self.next_goal(),
        ]
        if not self.enabled:
            lines.append("Mientras esté desactivada, puedes fichar de cualquier club del mundo como siempre.")
        lines.extend(self.title_lines())
        return lines

    def title_lines(self) -> list[str]:
        if not self.titles:
            return ["Todavía no hay títulos registrados."]
        return [f"{t.year}. {t.title} con {t.club}, {KIND_LABELS.get(t.kind, t.kind)}, {t.points} puntos."
                for t in reversed(self.titles)]

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "titles": [asdict(t) for t in self.titles]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CareerUnlocks:
        titles = [TitleRecord(**row) for row in data.get("titles", []) if row.get("kind") in POINTS]
        return cls(bool(data.get("enabled", False)), titles[-200:])
