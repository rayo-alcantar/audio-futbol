"""Unified hub scene for Nations League and all club competitions."""

from __future__ import annotations

import random
from typing import Any

from audiofutbol.data.club_pool import fresh_copy
from audiofutbol.data.competition_loader import LIBERTADORES_SOUTH, load_registered_club_field
from audiofutbol.domain.competitions.club_tournaments import CopaPersonalizada
from audiofutbol.domain.competitions.copa_america import official_field
from audiofutbol.domain.competitions.eliminatoria import (
    FIELD_SIZE,
    PLAYOFF_RIVAL_NAME,
    EliminatoriaAmerica,
    find_playoff_rival,
)
from audiofutbol.domain.competitions.nations_league import NationsLeague
from audiofutbol.domain.models import Team
from audiofutbol.data.save_manager import competition_slot
from audiofutbol.scenes.local_squads import offer_squads
from audiofutbol.scenes.base import GameContext
from audiofutbol.scenes.ceremony import run_trophy_ceremony
from audiofutbol.scenes.creation_preview import simulate_preview
from audiofutbol.scenes.customize import (
    choose_cup_host,
    choose_national_field,
    choose_size,
    customize_slots,
    get_club_pool,
    pick_participants,
)
from audiofutbol.scenes.match_scene import run_tournament_match
from audiofutbol.ui.widgets import squad_lines


def _captain_name(team: Team) -> str | None:
    captain = team.captain()
    return captain.name if captain else None


def _finish_qualifier(ctx: GameContext, tournament: Any, *, preview: bool = False) -> None:
    """Closing flow for qualifiers: who goes to the World Cup, with no trophy ceremony."""
    if tournament.world_cup_qualified() and tournament.user_team in tournament.world_cup_qualified():
        ctx.audio.play_theme("musica_fanfarria", volume=0.8)
        ctx.audio.play_sfx("ovacion")
    else:
        ctx.audio.play_menu_music()
    ctx.ui.speak(f"Terminó la {tournament.TITLE}. " + tournament.user_outcome_text())
    lines = tournament.final_summary_lines()
    for line in lines:
        ctx.ui.speak(line)
    if not preview:
        ctx.saves.delete(competition_slot(tournament))
    ctx.ui.reader(
        f"Resumen final de la {tournament.TITLE}",
        [f"Primer lugar de la tabla: {tournament.champion.name}"] + lines + tournament.top_scorers(10),
    )
    ctx.audio.play_menu_music()


def _finish_league(ctx: GameContext, tournament: NationsLeague, *, preview: bool = False) -> None:
    assert tournament.champion is not None
    if not getattr(tournament, "HAS_TROPHY", True):
        _finish_qualifier(ctx, tournament, preview=preview)
        return
    assert tournament.runner_up is not None
    if tournament.champion is tournament.user_team:
        ctx.audio.play_theme("musica_fanfarria", volume=0.8)
        ctx.audio.play_sfx("ovacion")
    elif tournament.runner_up is tournament.user_team:
        ctx.audio.play_theme("musica_derrota", volume=0.65)
    else:
        ctx.audio.play_menu_music()
    ctx.ui.speak(
        f"¡{tournament.champion.name} es campeón de la {tournament.TITLE}! "
        f"Subcampeón: {tournament.runner_up.name}."
    )
    top = tournament.top_scorers(1)
    if top:
        ctx.ui.speak("Máximo goleador: " + top[0])
    if tournament.champion is tournament.user_team:
        ctx.ui.speak(f"¡Enhorabuena, has ganado la {tournament.TITLE}!")
    elif tournament.runner_up is tournament.user_team:
        ctx.ui.speak(
            f"{tournament.user_team.name} termina como subcampeón de la {tournament.TITLE}."
        )
    if not preview:
        run_trophy_ceremony(
            ctx,
            title=tournament.TITLE,
            champion=tournament.champion.name,
            runner_up=tournament.runner_up.name,
            user_name=tournament.user_team.name,
            champion_captain=_captain_name(tournament.champion),
            runner_up_captain=_captain_name(tournament.runner_up),
        )
    outcomes = tournament.final_summary_lines()
    for line in outcomes:
        ctx.ui.speak(line)
    if not preview:
        ctx.saves.delete(competition_slot(tournament))
    ctx.ui.reader(
        f"Resumen final de la {tournament.TITLE}",
        [
            f"Campeón: {tournament.champion.name}",
            f"Subcampeón: {tournament.runner_up.name}",
        ]
        + outcomes
        + tournament.top_scorers(10),
    )
    ctx.audio.play_menu_music()


def run_league_hub(ctx: GameContext, tournament: NationsLeague, *, preview: bool = False) -> None:
    while True:
        if tournament.champion is not None:
            _finish_league(ctx, tournament, preview=preview)
            return

        phase = tournament.phase_name()
        step_kind = tournament.step_type()
        idx = tournament.user_match_index()
        ops: list[str] = []
        actions: list[str] = []

        if idx is not None:
            a, b = tournament.pairs[idx]
            rival = b if a is tournament.user_team else a
            venue = tournament.venue_text(idx, ctx.stadiums.venue_for)
            side = "local" if a is tournament.user_team else "visitante"
            venue_part = f", en {venue}" if venue else ""
            streak_part = tournament.streak_text() if step_kind == "liga" else ""
            ops.append(
                f"Jugar: {phase}, de {side} contra {rival.name}{venue_part}{streak_part}"
            )
            actions.append("jugar")
            ops.append("Simular mi partido")
            actions.append("sim_mio")
        else:
            ops.append(f"Simular: {phase}")
            actions.append("sim_fase")

        if step_kind == "liga":
            ops.append(f"Simular hasta el final de {tournament.LEAGUE_PHASE_LABEL}")
            actions.append("sim_liga")
        if idx is None or preview:
            ops.append("Simular hasta el final del torneo")
            actions.append("sim_todo")
        if step_kind == "liga":
            ops.append("Ver mi posición")
            actions.append("posicion")

        ops.extend(
            [
                "Ver la clasificación completa",
                "Ver la tabla de local",
                "Ver la tabla de visitante",
            ]
        )
        actions.extend(["tabla", "tabla_local", "tabla_visitante"])

        if step_kind == "liga":
            ops.append("Ver mi calendario de local y visitante")
            actions.append("calendario")
        else:
            ops.append("Ver los cruces")
            actions.append("cruces")

        ops.extend(
            [
                "Ver resultados de una fase",
                "Goleadores del torneo",
                "Asistidores del torneo",
                "Mi plantilla",
                "Terminar prueba" if preview else "Guardar y volver al menú",
            ]
        )
        actions.extend(["resultados", "goleadores", "asistidores", "plantilla", "guardar"])

        status = (
            f"{tournament.TITLE}. {phase}. "
            f"Tu {tournament.UNIT_LABEL} es {tournament.user_team.name}."
        )
        if tournament.user_eliminated:
            status += " Estás eliminado."
        choice = ctx.ui.menu(status, ops)
        if choice is None:
            if ctx.ui.confirm("¿Terminar la prueba? El borrador se conserva." if preview else "¿Volver al menú sin guardar?"):
                return
            continue

        act = actions[choice]
        if act in ("jugar", "sim_mio", "sim_fase"):
            if act == "sim_fase":
                tournament.simulate_remaining(ctx.match_settings())
            else:
                run_tournament_match(ctx, tournament, simulate=(act == "sim_mio"))
                tournament.simulate_remaining(ctx.match_settings())
            was_league = tournament.step_type() == "liga"
            notice = tournament.close_step()
            if notice:
                ctx.ui.speak(notice)
            if tournament.champion is None:
                if was_league:
                    if tournament.step_type() == "liga":
                        ctx.ui.speak(
                            tournament.position_text() + tournament.home_away_summary()
                        )
                else:
                    ctx.ui.reader(
                        "Resultados de la fase", tournament.results_lines(phase)
                    )
        elif act == "sim_liga":
            if preview:
                notice = simulate_preview(ctx, tournament, stage_only=True)
                if notice:
                    ctx.ui.speak(notice)
                continue
            ctx.ui.speak(f"Simulando {tournament.LEAGUE_PHASE_LABEL}.")
            notice = ""
            while tournament.champion is None and tournament.step_type() == "liga":
                tournament.simulate_remaining(ctx.match_settings())
                notice = tournament.close_step()
            if notice:
                ctx.ui.speak(notice)
        elif act == "sim_todo":
            if preview:
                simulate_preview(ctx, tournament)
                continue
            while tournament.champion is None:
                tournament.simulate_remaining(ctx.match_settings())
                tournament.close_step()
        elif act == "posicion":
            ctx.ui.speak(tournament.position_text() + tournament.home_away_summary())
        elif act == "tabla":
            ctx.ui.reader(
                f"Clasificación de la {tournament.TITLE}", tournament.table_lines()
            )
        elif act == "tabla_local":
            ctx.ui.reader(
                f"Tabla de local de la {tournament.TITLE}",
                tournament.side_table_lines("l"),
            )
        elif act == "tabla_visitante":
            ctx.ui.reader(
                f"Tabla de visitante de la {tournament.TITLE}",
                tournament.side_table_lines("v"),
            )
        elif act == "calendario":
            ctx.ui.reader(
                "Mi calendario", tournament.calendar_lines(ctx.stadiums.venue_for)
            )
        elif act == "cruces":
            ctx.ui.reader(f"Cruces de {phase}", tournament.ties_lines())
        elif act == "resultados":
            seen: list[str] = []
            for ph, *_ in tournament.history:
                if ph not in seen:
                    seen.append(ph)
            if not seen:
                ctx.ui.speak("Todavía no se ha jugado ningún partido.")
            else:
                r = ctx.ui.menu("Elige una fase", seen, initial_index=len(seen) - 1)
                while r is not None:
                    ctx.ui.reader(seen[r], tournament.results_lines(seen[r]))
                    r = ctx.ui.menu("Elige una fase", seen, initial_index=r)
        elif act == "goleadores":
            ctx.ui.reader(
                "Goleadores del torneo",
                tournament.top_scorers(20) or ["Todavía no hay goles"],
            )
        elif act == "asistidores":
            ctx.ui.reader(
                "Asistidores del torneo",
                tournament.top_assists(20) or ["Todavía no hay pases de gol"],
            )
        elif act == "plantilla":
            ctx.ui.reader(
                f"Plantilla de {tournament.user_team.name}",
                squad_lines(tournament.user_team),
            )
        elif act == "guardar":
            if preview:
                return
            if ctx.saves.save(competition_slot(tournament), tournament):
                ctx.ui.speak("Partida guardada.")
                return
            ctx.ui.reader("No se pudo guardar la partida", [
                "La partida sigue abierta. Revisa el espacio disponible y vuelve a intentar guardar.",
            ])


def _announce_first_match(ctx: GameContext, tournament: NationsLeague) -> None:
    idx = tournament.user_match_index()
    if idx is None:
        return
    a, b = tournament.pairs[idx]
    rival = b if a is tournament.user_team else a
    side = "local" if a is tournament.user_team else "visitante"
    venue = tournament.venue_text(idx, ctx.stadiums.venue_for)
    place = f", en {venue}" if venue else ""
    ctx.ui.speak(f"Tu primer partido es contra {rival.name}, de {side}{place}.")


def start_new_nations_league(ctx: GameContext) -> None:
    field = choose_national_field(ctx, "Liga de Naciones")
    if field is None:
        return
    top, user_team = field
    n = len(top)
    ctx.ui.speak(f"Liga de Naciones con {n} selecciones. Se sortea el calendario.")
    ctx.audio.play_sfx("sorteo")
    league = NationsLeague(top, user_team, away_goals_rule=ctx.config.gol_visitante)
    away_txt = (
        "El gol de visitante vale como desempate"
        if league.away_goals_rule
        else "El gol de visitante no cuenta"
    )
    ctx.ui.speak(
        f"Son {league.rounds_count} jornadas de todos contra todos. Después, los "
        f"{league.qualify_count} mejores pasan a las eliminatorias a ida y vuelta. {away_txt}."
    )
    _announce_first_match(ctx, league)
    run_league_hub(ctx, league)


def start_new_qualifier(ctx: GameContext) -> None:
    """Latin American World Cup qualifier: 16 teams, home and away, with an intercontinental playoff."""
    pool = ctx.national_teams + ctx.extra_national_teams
    teams, missing = official_field(pool)
    if len(teams) < FIELD_SIZE:
        ctx.ui.speak("No hay suficientes selecciones cargadas para la eliminatoria.")
        return
    rival = find_playoff_rival(pool)
    if rival is None:
        ctx.ui.speak(f"No se encontró a {PLAYOFF_RIVAL_NAME} en tus selecciones, necesaria para el repechaje.")
        return
    if missing:
        ctx.ui.speak(
            "No se encontraron estas selecciones y se reemplazaron por otras: " + ", ".join(missing) + "."
        )
    copies = [fresh_copy(t) for t in teams]
    offer_squads(ctx, "seleccion", copies)
    user_team = ctx.ui.choose_team("Elige tu selección. Eliminatoria Latinoamericana", copies)
    if user_team is None:
        return
    random.shuffle(copies)
    teams_by_id: dict[str, Team] = {}
    for team in copies:
        team.group = None
        teams_by_id[team.name] = team
    ctx.audio.play_sfx("sorteo")
    qualifier = EliminatoriaAmerica(None, teams_by_id, user_team, playoff_rival=fresh_copy(rival))
    ctx.ui.speak(
        f"Eliminatoria Latinoamericana con {len(copies)} selecciones de América. Son "
        f"{qualifier.rounds_count} jornadas de todos contra todos, a ida y vuelta. Los 8 primeros "
        f"clasifican al Mundial y el noveno juega un repechaje intercontinental contra "
        f"{rival.name}, también a ida y vuelta."
    )
    _announce_first_match(ctx, qualifier)
    run_league_hub(ctx, qualifier)


def start_new_club_competition(ctx: GameContext, key: str) -> None:
    if key == "libertadores":
        variant = ctx.ui.menu(
            "Copa Libertadores",
            [
                "Con cuatro equipos mexicanos: América, Cruz Azul, Monterrey y Tigres",
                "Solo equipos de Sudamérica, como la edición real",
            ],
        )
        if variant is None:
            return
        if variant == 1:
            key = LIBERTADORES_SOUTH

    try:
        spec, data, teams_by_id = load_registered_club_field(ctx.paths, key)
    except ValueError as exc:
        ctx.ui.speak(str(exc))
        return
    mode = ctx.ui.menu(
        f"{spec.title}. Participantes",
        ["Usar los participantes oficiales", "Personalizar participantes, meter cualquier club"],
    )
    if mode is None:
        return
    if mode == 1:
        customize_slots(ctx, teams_by_id)
    field = list(teams_by_id.values())
    offer_squads(ctx, "club", field, competition=key, slots=list(teams_by_id))
    teams_by_id = dict(zip(teams_by_id, field))
    ordered = sorted(teams_by_id.values(), key=lambda t: t.name)
    user_team = ctx.ui.choose_team(f"Elige tu equipo para la {spec.title}", ordered)
    if user_team is None:
        return

    real_count = sum(1 for t in ordered if t.is_real_squad)
    if real_count == 0:
        ctx.ui.speak(
            "Todavía no hay jugadores reales de clubes en la carpeta datos barra clubes. "
            "Cada club juega con una plantilla de ejemplo de su nivel."
        )
    elif real_count < len(ordered):
        ctx.ui.speak(
            f"{real_count} de {len(ordered)} clubes usan jugadores reales de tu base de datos. "
            "Los demás usan plantillas de ejemplo."
        )
    ctx.audio.play_sfx("sorteo")
    tournament: Any = spec.cls(data, teams_by_id, user_team)
    ctx.ui.speak(spec.intro_text)
    _announce_first_match(ctx, tournament)
    run_league_hub(ctx, tournament)


def continue_saved_league(ctx: GameContext, key: str) -> None:
    loaded = ctx.saves.load(key)
    if not isinstance(loaded, NationsLeague):
        ctx.ui.speak("No se pudo cargar la partida guardada.")
        return
    run_league_hub(ctx, loaded)


def start_custom_cup(ctx: GameContext) -> None:
    """Copa de clubes con participantes libres: cualquier club de cualquier liga."""
    host = choose_cup_host(ctx)  # first the host, before adding any club
    if host is False:
        return
    pool = get_club_pool(ctx)
    sizes = [n for n in (8, 16, 32, 64) if n <= len(pool)]
    size = choose_size(ctx, sizes, "clubes")
    if size is None:
        return
    chosen = pick_participants(ctx, pool, size, "un club", use_country=True)
    if chosen is None:
        return
    offer_squads(ctx, "club", chosen)
    user_team = ctx.ui.choose_team("Elige tu club para la copa personalizada", chosen)
    if user_team is None:
        return
    teams_by_id: dict[str, Team] = {}
    for k, team in enumerate(chosen):
        team.team_id = f"custom_{k}"
        team.group = None
        teams_by_id[team.team_id] = team
    ctx.audio.play_sfx("sorteo")
    where = f" en {host['pais']}, final en {host['final'][0]}" if host else ""
    ctx.ui.speak(
        f"Copa personalizada con {size} clubes{where}. Se hace el sorteo de grupos. "
        "Cada club juega 3 partidos en su grupo y pasan los dos primeros."
    )
    tournament = CopaPersonalizada(None, teams_by_id, user_team, host=host or None)
    _announce_first_match(ctx, tournament)
    run_league_hub(ctx, tournament)
