"""Tournament rules, incremental participant selection and isolated play tests."""

from __future__ import annotations

from dataclasses import replace
import random

from audiofutbol.data.competition_loader import load_registered_club_field
from audiofutbol.data.creations import CreationLibrary, catalogue_ref, resolve_tournament
from audiofutbol.data.save_manager import competition_slot
from audiofutbol.domain.competitions.created import build_created_tournament
from audiofutbol.domain.competitions.group_draw import GROUP_SIZE, draw_seeded_groups, group_letter
from audiofutbol.domain.competitions.nations_league import NationsLeague
from audiofutbol.domain.competitions.world_cup import WorldCup
from audiofutbol.domain.creation_templates import templates_for
from audiofutbol.domain.creations import (
    FORMATS, SEEDINGS, TeamRef, TournamentDraft, playoff_sizes, team_key,
)
from audiofutbol.domain.models import Team
from audiofutbol.scenes.local_squads import offer_squads
from audiofutbol.scenes.base import GameContext
from audiofutbol.scenes.creation_common import (
    catalogue, field, number, save_edit, select, share, show_issues, venue_fields,
)
from audiofutbol.scenes.creation_placements import competition_choices, placement_slots
from audiofutbol.scenes.customize import pick_from
from audiofutbol.scenes.league_hub import run_league_hub
from audiofutbol.scenes.world_cup_hub import run_world_cup_hub


def _rules(ctx: GameContext, draft: TournamentDraft) -> TournamentDraft | None:
    allowed = [(key, fmt.label) for key, fmt in FORMATS.items() if fmt.supports(draft.kind)]
    key = select(ctx, "Formato del torneo", allowed)
    if key is None:
        return None
    sizes = FORMATS[key].sizes
    if len(sizes) == 1:
        count = sizes[0]
        ctx.ui.speak(f"Este formato se juega con {count} equipos.")
    elif key in ("liga", "liguilla"):
        count = number(ctx, "Cantidad de participantes", sizes[0], sizes[-1], draft.team_count)
    else:
        count = select(ctx, "Cantidad de participantes", [(n, f"{n} equipos") for n in sizes])
    if count is None:
        return None
    rounds, promote, ko_legs, final_legs, away_goals = 2, 0, 1, 1, False
    if key in ("liga", "liguilla", "grupos"):
        rounds = select(ctx, "Cuántas veces se enfrentan durante la clasificación",
                        ((1, "Una vuelta"), (2, "Dos vueltas, ida y vuelta")))
        if rounds is None:
            return None
    if key == "liguilla":
        promote = select(ctx, "¿Cuántos avanzan a las eliminatorias?",
                         [(size, f"Los {size} primeros") for size in playoff_sizes(count)])
        if promote is None:
            return None
    if key in ("liguilla", "grupos", "eliminacion"):
        if count > 2 and (key != "liguilla" or promote > 2):
            ko_legs = select(ctx, "Cruces antes de la final",
                             ((1, "Partido único"), (2, "Ida y vuelta")))
            if ko_legs is None:
                return None
        final_legs = select(ctx, "Formato de la final", ((1, "Partido único"), (2, "Ida y vuelta")))
        if final_legs is None:
            return None
    if ko_legs == 2 or final_legs == 2 or key == "naciones":
        answer = select(ctx, "Desempate en cruces de ida y vuelta", (
            (False, "Sin gol de visitante; si sigue el empate, tiempo extra y penales"),
            (True, "Desempata primero el gol de visitante"),
        ))
        if answer is None:
            return None
        away_goals = answer
    seeding, slots = "azar", ()
    if key == "grupos":
        seeding = select(ctx, "Cómo se arman los grupos", list(SEEDINGS.items()))
        if seeding is None:
            return None
        if seeding == "manual" and count == draft.team_count and draft.format == "grupos":
            slots = draft.group_slots
    stadium, city = draft.stadium, draft.city
    can_be_neutral = key == "fase_uefa" or key in ("liguilla", "grupos", "eliminacion") and final_legs == 1
    if can_be_neutral:
        fallback = "Sede neutral de la final. Vacío para usar la sede del formato" if key == "fase_uefa" else "Sede neutral de la final. Vacío para jugar en casa del equipo local"
        venue = venue_fields(ctx, stadium, city, fallback)
        if venue is None:
            return None
        stadium, city = venue
    else:
        stadium, city = "", ""
    teams = draft.teams
    if len(teams) > count:
        if not ctx.ui.confirm(f"¿Conservar solo los primeros {count} participantes?"):
            return None
        teams = teams[:count]
    return replace(draft, format=key, team_count=count, rounds=rounds, advance=promote,
                   knockout_legs=ko_legs, final_legs=final_legs, away_goals=away_goals,
                   stadium=stadium, city=city, teams=teams, seeding=seeding, group_slots=slots)


def new_tournament(ctx: GameContext, library: CreationLibrary) -> TournamentDraft | None:
    kind = select(ctx, "Paso 1. ¿Quiénes participan en tu torneo?", (
        ("club", "Clubes"), ("seleccion", "Selecciones nacionales"),
    ))
    if kind is None:
        return None
    name = field(ctx, "Paso 2. Nombre del torneo", required=True, limit=90)
    if name is None:
        return None
    draft = _rules(ctx, TournamentDraft(name=name, kind=kind, format="liga", team_count=8))
    if draft is None:
        return None
    library.save(draft)
    ctx.ui.speak("Borrador creado. Elige los participantes y después podrás jugar desde Nuevo juego, Mis torneos.")
    return draft


def _circle(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> dict[str, tuple[TeamRef, Team]]:
    choices = {key: (catalogue_ref(team), team) for key, team in catalogue(ctx, draft.kind).items()}
    for key, custom in library.custom_teams().items():
        if custom.kind == draft.kind and not custom.issues():
            choices[key] = (custom.ref, custom.as_team())
    return choices


def _entrant(ctx: GameContext, pool: dict[str, tuple[TeamRef, Team]]) -> TeamRef | None:
    entries = list(pool.values())
    if all(any(ref.key.startswith(prefix) for ref, _ in entries) for prefix in ("catalogo:", "borrador:")):
        origin = select(ctx, "¿De dónde quieres añadir el equipo?", (
            ("catalogo:", "Catálogo del juego"), ("borrador:", "Mis planteles listos"),
        ))
        if origin is None:
            return None
        entries = [(ref, team) for ref, team in entries if ref.key.startswith(origin)]
    chosen = pick_from(ctx, "Elige un participante", [team for _, team in entries])
    return next((ref for ref, team in entries if team is chosen), None)


def _template_ref(ctx: GameContext, draft: TournamentDraft) -> tuple[TeamRef, ...] | None:
    key = select(ctx, "¿De qué competición quieres tomar los participantes?", competition_choices(draft.kind))
    if key is None:
        return None
    slots = list(placement_slots(ctx, key).values())
    if len(slots) != draft.team_count:
        ctx.ui.speak(f"Esa competición tiene {len(slots)} equipos y tu formato requiere {draft.team_count}. Puedes añadirlos uno por uno.")
        return None
    if not ctx.ui.confirm(f"¿Usar esos {len(slots)} equipos en lugar de la lista actual?"):
        return None
    return tuple(catalogue_ref(team) for team in slots)


def _participants(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> TournamentDraft:
    while True:
        action = select(ctx, f"Participantes de {draft.name}. {len(draft.teams)} de {draft.team_count}", (
            ("add", "Añadir equipo"), ("swap", "Reemplazar equipo"), ("remove", "Quitar equipo"),
            ("fill", "Completar los cupos libres"), ("template", "Usar participantes de otra competición"),
            ("list", "Escuchar la lista"),
        ))
        if action is None:
            return draft
        if action == "list":
            ctx.ui.reader("Participantes", [team.name for team in draft.teams] or ["Todavía no hay equipos."])
            continue
        chosen = list(draft.teams)
        if action == "template":
            replacement = _template_ref(ctx, draft)
            if replacement is None:
                continue
            chosen = list(replacement)
        else:
            idx = None
            if action in ("swap", "remove"):
                idx = select(ctx, "Elige el cupo", [(i, ref.name) for i, ref in enumerate(chosen)])
                if idx is None:
                    continue
                old = chosen.pop(idx)
                if action == "remove":
                    if not ctx.ui.confirm(f"¿Quitar a {old.name}?"):
                        continue
                    updated = replace(draft, teams=tuple(chosen))
                    draft = save_edit(ctx, library, draft, replace(updated, group_slots=tuple(updated.group_map().items())))
                    continue
            missing = draft.team_count - len(chosen)
            if missing < 1:
                ctx.ui.speak("La lista ya está completa. Usa Reemplazar equipo para cambiar un cupo.")
                continue
            pool = _circle(ctx, library, draft)
            occupied = {team_key(pool[ref.key][1].name if ref.key in pool else ref.name) for ref in chosen}
            free = {key: item for key, item in pool.items() if team_key(item[1].name) not in occupied}
            if action == "fill":
                mode = select(ctx, "Cómo completar los cupos", (("quality", "Con los mejores del catálogo"), ("random", "Al azar, desde el catálogo")))
                if mode is None:
                    continue
                official = [item for key, item in free.items() if key.startswith("catalogo:")]
                if mode == "quality":
                    official.sort(key=lambda item: -item[1].strength())
                else:
                    random.shuffle(official)
                chosen.extend(ref for ref, _ in official[:missing])
                if len(chosen) < draft.team_count:
                    ctx.ui.speak("No hay suficientes equipos del catálogo. Puedes añadir tus propios planteles.")
            else:
                entry = _entrant(ctx, free)
                if entry is None:
                    continue
                chosen.insert(idx if idx is not None else len(chosen), entry)
        updated = replace(draft, teams=tuple(chosen))
        if action == "swap" and old.key in draft.group_map():
            updated = replace(updated, group_slots=tuple(
                (entry.key if key == old.key else key, group) for key, group in draft.group_map().items()
            ))
        else:
            updated = replace(updated, group_slots=tuple(updated.group_map().items()))
        draft = save_edit(ctx, library, draft, updated)


def _entrants(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> list[tuple[TeamRef, Team]]:
    pool = _circle(ctx, library, draft)
    return [(ref, pool[ref.key][1]) for ref in draft.teams if ref.key in pool]


def _group_lines(draft: TournamentDraft) -> list[str]:
    assigned = draft.group_map()
    names = {ref.key: ref.name for ref in draft.teams}
    lines = []
    for index in range(draft.team_count // GROUP_SIZE):
        members = [names[key] for key in names if assigned.get(key) == index]
        lines.append(f"Grupo {group_letter(index)}: " + (", ".join(members) if members else "vacío") + ".")
    free = [name for key, name in names.items() if key not in assigned]
    if free:
        lines.append("Sin grupo: " + ", ".join(free) + ".")
    return lines


def _groups(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> TournamentDraft:
    """Show, draw and edit the groups; manual groups are saved with the draft."""
    count = draft.team_count // GROUP_SIZE
    while True:
        action = select(ctx, f"Grupos de {draft.name}. {SEEDINGS[draft.seeding]}", (
            ("listen", "Escuchar los grupos"), ("move", "Asignar un equipo a un grupo"),
            ("unassign", "Quitar un equipo de su grupo"), ("draw", "Sortear los grupos con bombos"),
            ("clear", "Borrar todos los grupos"),
        ))
        if action is None:
            return draft
        assigned = draft.group_map()
        names = {ref.key: ref.name for ref in draft.teams}
        if action == "listen":
            if draft.seeding != "manual":
                ctx.ui.speak(f"Los grupos se sortearán al empezar el torneo: {SEEDINGS[draft.seeding].lower()}.")
            else:
                ctx.ui.reader("Grupos", _group_lines(draft))
            continue
        if draft.seeding != "manual" and not ctx.ui.confirm("Esto cambia los grupos a modo manual. ¿Continuar?"):
            continue
        slots = dict(assigned)
        if action == "clear":
            slots.clear()
        elif action == "draw":
            entrants = _entrants(ctx, library, draft)
            if len(entrants) != draft.team_count:
                ctx.ui.speak(f"Primero completa los {draft.team_count} participantes. Tienes {len(entrants)}.")
                continue
            drawn = draw_seeded_groups([team for _, team in entrants], random.Random())
            keys = {id(team): ref.key for ref, team in entrants}
            slots = {keys[id(team)]: i for i, members in enumerate(drawn) for team in members}
        elif action == "move":
            key = select(ctx, "Elige el equipo", [
                (ref.key, f"{ref.name}, " + (f"grupo {group_letter(assigned[ref.key])}" if ref.key in assigned else "sin grupo"))
                for ref in draft.teams
            ])
            if key is None:
                continue
            sizes = [sum(index == g for k, index in slots.items() if k != key) for g in range(count)]
            target = select(ctx, "Elige el grupo", [
                (g, f"Grupo {group_letter(g)}, {sizes[g]} de {GROUP_SIZE} equipos")
                for g in range(count) if sizes[g] < GROUP_SIZE
            ])
            if target is None:
                continue
            slots[key] = target
        else:
            key = select(ctx, "Elige el equipo", [
                (ref.key, f"{ref.name}, grupo {group_letter(assigned[ref.key])}")
                for ref in draft.teams if ref.key in assigned
            ])
            if key is None:
                continue
            slots.pop(key)
        edited = replace(draft, seeding="manual", group_slots=tuple(slots.items()))
        draft = save_edit(ctx, library, draft, edited)
        if draft is not edited:
            continue
        if action == "draw":
            ctx.ui.reader("Grupos sorteados", _group_lines(draft))
        elif action == "move":
            ctx.ui.speak(f"{names[key]} queda en el grupo {group_letter(target)}.")
        elif action == "unassign":
            ctx.ui.speak(f"{names[key]} quedó sin grupo.")


def _apply_template(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> TournamentDraft:
    template = select(ctx, "Plantilla de formato", [(item, item.label) for item in templates_for(draft.kind)])
    if template is None:
        return draft
    if not ctx.ui.confirm(f"Se cambiarán el formato y las reglas a {template.team_count} equipos. "
                          "Se conservan el nombre y los participantes que quepan. ¿Aplicar?"):
        return draft
    return save_edit(ctx, library, draft, template.apply(draft))


def _summary(draft: TournamentDraft) -> list[str]:
    lines = [draft.name, FORMATS[draft.format].label,
             f"{len(draft.teams)} de {draft.team_count} participantes."]
    if draft.format in ("liga", "liguilla", "grupos"):
        lines.append(f"Fase de clasificación a {draft.rounds} vuelta{'s' if draft.rounds == 2 else ''}.")
    if draft.format == "liguilla":
        lines.append(f"Avanzan los {draft.advance} primeros.")
    if draft.format == "grupos":
        lines.append("Avanzan los dos primeros de cada grupo de cuatro.")
        lines.append(f"{SEEDINGS[draft.seeding]}.")
        if draft.seeding == "manual":
            lines.extend(_group_lines(draft))
    if draft.format in ("liguilla", "grupos", "eliminacion"):
        lines.append(f"Partidos por cruce: {draft.knockout_legs}. Partidos de la final: {draft.final_legs}.")
    if draft.away_goals:
        lines.append("Se aplica el gol de visitante en los cruces a ida y vuelta.")
    if draft.stadium:
        lines.append(f"Sede neutral: {draft.stadium}, {draft.city}.")
    if draft.source:
        lines.append(f"Fuente o nota: {draft.source}.")
    return lines + draft.issues() + [ref.name for ref in draft.teams]


def play_tournament(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft, *, preview: bool = False) -> None:
    teams = resolve_tournament(draft, catalogue(ctx, draft.kind), library.custom_teams())
    if not preview:
        offer_squads(ctx, draft.kind, teams, refs=draft.teams)
    player = ctx.ui.choose_team(f"{draft.name}. ¿Qué equipo quieres dirigir?", teams)
    if player is None:
        return
    uefa = load_registered_club_field(ctx.paths, "champions")[1] if draft.format == "fase_uefa" else None
    engine = build_created_tournament(draft, teams, next(i for i, t in enumerate(teams) if t is player),
                                      uefa_schedule=uefa)
    if preview:
        ctx.ui.speak("Prueba preparada. Puedes jugar o simular. No se cambiarán tus partidas guardadas.")
    else:
        slot = competition_slot(engine)
        if ctx.saves.exists(slot) and not ctx.ui.confirm(
            f"Ya tienes una partida de {draft.name}. ¿Reemplazarla? Puedes continuarla en Partidas guardadas."
        ):
            return
        if not ctx.saves.save(slot, engine):
            ctx.ui.speak("No se pudo guardar el torneo. Se conserva la partida anterior.", interrupt=True)
            return
        ctx.ui.speak("Torneo iniciado. Elige Guardar y volver al menú para conservar tus avances.")
    run_created_hub(ctx, engine, preview=preview)


def run_created_hub(ctx: GameContext, engine: NationsLeague | WorldCup, *, preview: bool = False) -> None:
    if isinstance(engine, WorldCup):
        run_world_cup_hub(ctx, engine, preview=preview)
    else:
        run_league_hub(ctx, engine, preview=preview)


def edit_tournament(ctx: GameContext, library: CreationLibrary, draft: TournamentDraft) -> None:
    while True:
        action = select(ctx, f"Torneo: {draft.name}. {len(draft.teams)} de {draft.team_count} participantes", (
            ("teams", "Elegir participantes"), ("rules", "Editar formato y reglas"),
            *((("groups", "Armar los grupos"),) if draft.format == "grupos" else ()),
            ("template", "Aplicar una plantilla de formato"),
            ("details", "Editar nombre y fuente"), ("review", "Revisar el torneo"),
            ("play", "Jugar y guardar el torneo"), ("test", "Probar el torneo"), ("export", "Exportar a ZIP"),
        ))
        if action is None:
            return
        try:
            if action == "teams":
                draft = _participants(ctx, library, draft)
            elif action == "groups":
                draft = _groups(ctx, library, draft)
            elif action == "template":
                draft = _apply_template(ctx, library, draft)
            elif action == "rules":
                updated = _rules(ctx, draft)
                if updated is not None:
                    draft = save_edit(ctx, library, draft, updated)
            elif action == "details":
                name = field(ctx, "Nombre del torneo", draft.name, required=True, limit=90)
                if name is not None:
                    source = field(ctx, "Fuente o nota del torneo. Opcional, sin datos privados", draft.source, limit=300)
                    if source is not None:
                        draft = save_edit(ctx, library, draft, replace(draft, name=name, source=source))
            elif action == "review":
                ctx.ui.reader("Resumen del torneo", _summary(draft))
            elif not show_issues(ctx, draft.issues()):
                if action in ("test", "play"):
                    play_tournament(ctx, library, draft, preview=action == "test")
                else:
                    resolve_tournament(draft, catalogue(ctx, draft.kind), library.custom_teams())
                    share(ctx, library, draft)
        except (OSError, ValueError, KeyError) as exc:
            ctx.ui.speak(f"No se pudo completar la acción. {exc}", interrupt=True)
