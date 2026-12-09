"""Format presets for the tournament creator, built only from supported formats."""

from __future__ import annotations

from dataclasses import dataclass, replace

from audiofutbol.domain.creations import TournamentDraft


@dataclass(frozen=True)
class TournamentTemplate:
    key: str
    label: str
    kind: str
    format: str
    team_count: int
    rounds: int = 2
    advance: int = 0
    knockout_legs: int = 1
    final_legs: int = 1
    away_goals: bool = False
    seeding: str = "azar"

    def apply(self, draft: TournamentDraft) -> TournamentDraft:
        """Return the draft with this template's rules, keeping identity and participants."""
        teams = draft.teams[:self.team_count]
        neutral = self.format in ("liguilla", "grupos", "eliminacion") and self.final_legs == 1
        return replace(
            draft, format=self.format, team_count=self.team_count, rounds=self.rounds,
            advance=self.advance, knockout_legs=self.knockout_legs, final_legs=self.final_legs,
            away_goals=self.away_goals, seeding=self.seeding, group_slots=(), teams=teams,
            stadium=draft.stadium if neutral else "", city=draft.city if neutral else "",
        )


TEMPLATES = tuple(TournamentTemplate(**item) for item in (
    dict(key="mundial_clubes", kind="club", format="grupos", team_count=32, rounds=1,
         seeding="bombos",
         label="Al estilo del Mundial de Clubes: 32 clubes, 8 grupos de cuatro a una vuelta, "
               "eliminatorias y final a partido único"),
    dict(key="copa_continental", kind="club", format="grupos", team_count=32, rounds=2,
         knockout_legs=2, seeding="bombos",
         label="Al estilo de una copa continental: 32 clubes, 8 grupos a ida y vuelta, "
               "cruces a ida y vuelta y final única"),
    dict(key="copa_clubes_16", kind="club", format="grupos", team_count=16, rounds=2,
         knockout_legs=2, seeding="bombos",
         label="Copa de 16 clubes: 4 grupos a ida y vuelta, cruces a ida y vuelta y final única"),
    dict(key="copa_nacional", kind="club", format="eliminacion", team_count=64,
         label="Al estilo de una copa nacional: 64 clubes, eliminación directa a partido único"),
    dict(key="copa_corta_clubes", kind="club", format="eliminacion", team_count=16, knockout_legs=2,
         label="Copa corta: 16 clubes, eliminación directa a ida y vuelta y final única"),
    dict(key="liga_liguilla", kind="club", format="liguilla", team_count=18, advance=8,
         knockout_legs=2, final_legs=2,
         label="Liga con liguilla: 18 clubes a ida y vuelta, los 8 primeros a eliminatorias "
               "con ida y vuelta, también en la final"),
    dict(key="copa_selecciones_16", kind="seleccion", format="grupos", team_count=16, rounds=1,
         seeding="bombos",
         label="Al estilo de la Copa América: 16 selecciones, 4 grupos de cuatro a una vuelta, "
               "eliminatorias y final a partido único"),
    dict(key="copa_selecciones_32", kind="seleccion", format="grupos", team_count=32, rounds=1,
         seeding="bombos",
         label="Torneo de 32 selecciones: 8 grupos de cuatro a una vuelta, eliminatorias "
               "y final a partido único"),
    dict(key="copa_corta_selecciones", kind="seleccion", format="eliminacion", team_count=16,
         label="Copa de 16 selecciones: eliminación directa a partido único"),
))


def templates_for(kind: str) -> list[TournamentTemplate]:
    return [item for item in TEMPLATES if item.kind == kind]

