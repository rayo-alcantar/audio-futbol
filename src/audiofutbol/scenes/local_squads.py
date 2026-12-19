"""Opt-in local rosters for new competitions, isolated from shared catalogues."""

from __future__ import annotations

from audiofutbol.data.creations import CreationLibrary, catalogue_ref
from audiofutbol.domain.creations import TeamDraft, TeamRef, team_key
from audiofutbol.domain.models import Team
from audiofutbol.scenes.base import GameContext


def offer_squads(ctx: GameContext, kind: str, teams: list[Team], *,
                 refs: tuple[TeamRef, ...] = (), competition: str = "",
                 slots: list[str] | None = None) -> None:
    """Replace list entries only. Keep fixture IDs and explicit draft selections."""
    try:
        library = CreationLibrary(ctx.paths.saves_dir / "creaciones" / "biblioteca.json")
    except (OSError, ValueError) as exc:
        ctx.ui.speak(f"No se pudieron leer tus planteles. Se mantienen los participantes. {exc}")
        return
    candidates: dict[int, list[TeamDraft]] = {}
    refs = refs or tuple(map(catalogue_ref, teams))
    for draft in library.custom_teams().values():
        if draft.kind != kind or draft.issues():
            continue
        for i, team in enumerate(teams):
            ref = refs[i]
            if ref.key.startswith("borrador:"):
                continue
            slot = slots[i] if slots else team_key(team.name)
            if draft.original == ref.key or any(
                p.competition == competition and p.replace_id == slot
                and team_key(p.replace_name) == team_key(team.name) for p in draft.placements
            ):
                candidates.setdefault(i, []).append(draft)
    if not candidates:
        return
    names = [teams[i].name for i in candidates]
    summary = ", ".join(names) if len(names) <= 4 else f"{len(names)} equipos"
    if not ctx.ui.confirm(f"Hay planteles locales para {summary}. ¿Usarlos solo en esta partida nueva?"):
        return
    for i, options in candidates.items():
        current = teams[i]
        chosen = options[0]
        if len(options) > 1 or chosen.original != refs[i].key:
            labels = [f"Versión {n}. {d.name}, {len(d.players)} jugadores. {d.source or d.players[0].name}"
                      for n, d in enumerate(options, 1)]
            index = ctx.ui.menu(f"Elige el plantel para el lugar de {current.name}",
                                labels + ["Conservar el original"])
            if index is None or index >= len(options):
                continue
            chosen = options[index]
        updated = chosen.as_team()
        if chosen.original == refs[i].key:
            updated.name = current.name
        if any(j != i and team_key(t.name) == team_key(updated.name) for j, t in enumerate(teams)):
            ctx.ui.speak(f"{updated.name} ya participa. Se conserva a {current.name}.")
            continue
        updated.team_id, updated.group = current.team_id, current.group
        teams[i] = updated
        ctx.ui.speak(f"Plantel local de {updated.name} aplicado. {len(updated.players)} jugadores.")
