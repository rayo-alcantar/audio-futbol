"""World Cup hub scene (new, continue, and tournament navigation)."""

from __future__ import annotations

import random

from audiofutbol.data.club_pool import fresh_copy
from audiofutbol.domain.competitions.copa_america import (
    FIELD_SIZE, HOST_COUNTRIES, CopaAmerica, official_field,
)
from audiofutbol.domain.competitions.world_cup import GROUP_LETTERS, WorldCup
from audiofutbol.domain.models import Team
from audiofutbol.data.save_manager import competition_slot
from audiofutbol.scenes.local_squads import offer_squads
from audiofutbol.scenes.base import GameContext
from audiofutbol.scenes.ceremony import run_trophy_ceremony
from audiofutbol.scenes.creation_preview import simulate_preview
from audiofutbol.scenes.customize import (
    choose_national_field, choose_size, choose_stadium, get_host_catalog,
    pick_participants,
)
from audiofutbol.scenes.match_scene import run_tournament_match
from audiofutbol.ui.widgets import squad_lines


def _captain_name(team: Team) -> str | None:
    captain = team.captain()
    return captain.name if captain else None


def _finish_world_cup(ctx: GameContext, wc: WorldCup, *, preview: bool = False) -> None:
    assert wc.podium is not None
    champ, runner_up, third = wc.podium
    if champ is wc.user_team:
        ctx.audio.play_theme("musica_fanfarria", volume=0.8)
        ctx.audio.play_sfx("ovacion")
    elif runner_up is wc.user_team:
        ctx.audio.play_theme("musica_derrota", volume=0.65)
    else:
        ctx.audio.play_menu_music()
    ctx.ui.speak(
        (f"¡{champ.name} es campeón de {wc.TITLE}! " if preview else f"¡{champ.name} es campeón {wc.CHAMPION_OF}! ")
        + f"Subcampeón: {runner_up.name}. "
        f"Tercer lugar: {third.name}."
    )
    top = wc.top_scorers(1)
    if top:
        ctx.ui.speak("Máximo goleador: " + top[0])
    if champ is wc.user_team:
        ctx.ui.speak(f"¡Enhorabuena, has ganado {wc.NAME_EL}!")
    elif runner_up is wc.user_team:
        ctx.ui.speak(f"{wc.user_team.name} termina como subcampeón {wc.CHAMPION_OF}.")
    if not preview:
        run_trophy_ceremony(
            ctx,
            title=wc.TITLE,
            champion=champ.name,
            runner_up=runner_up.name,
            third=third.name,
            user_name=wc.user_team.name,
            champion_captain=_captain_name(champ),
            runner_up_captain=_captain_name(runner_up),
        )
        ctx.saves.delete(competition_slot(wc))
    ctx.ui.reader(
        f"Resumen final {wc.NAME_DE}",
        [
            f"Campeón: {champ.name}",
            f"Subcampeón: {runner_up.name}",
            f"Tercer lugar: {third.name}",
        ]
        + wc.top_scorers(10),
    )
    ctx.audio.play_menu_music()


def run_world_cup_hub(ctx: GameContext, wc: WorldCup, *, preview: bool = False) -> None:
    while True:
        if wc.champion is not None:
            _finish_world_cup(ctx, wc, preview=preview)
            return

        phase = wc.phase_name()
        idx = wc.user_match_index()
        ops: list[str] = []
        actions: list[str] = []

        if idx is not None:
            a, b = wc.pairs[idx]
            rival = b if a is wc.user_team else a
            ops.append(f"Jugar: {phase}, contra {rival.name}")
            actions.append("jugar")
            ops.append("Simular mi partido")
            actions.append("sim_mio")
        else:
            ops.append(f"Simular: {phase}")
            actions.append("sim_fase")
        if idx is None or preview:
            ops.append("Simular hasta el final del torneo" if preview else f"Simular hasta el final {wc.NAME_DE}")
            actions.append("sim_todo")

        if wc.phases[wc.phase_idx][1] == "g" or not wc.user_eliminated:
            ops.append("Ver tabla de mi grupo")
            actions.append("mi_grupo")
        ops.append("Ver todos los grupos")
        actions.append("grupos")
        if wc.group_count == 12 and wc.phases[wc.phase_idx][1] == "g":
            ops.append("Ver los mejores terceros")
            actions.append("terceros")

        ops.extend(
            [
                "Ver resultados de esta fase",
                "Ver el sorteo",
                "Goleadores del torneo",
                "Asistidores del torneo",
                "Mi plantilla",
                "Terminar prueba" if preview else "Guardar y volver al menú",
            ]
        )
        actions.extend(
            ["resultados", "sorteo", "goleadores", "asistidores", "plantilla", "guardar"]
        )

        status = f"{wc.TITLE}. {phase}. Tu selección es {wc.user_team.name}."
        if wc.user_eliminated:
            status += " Estás eliminado."
        elif wc.phases[wc.phase_idx][1] == "k3" and wc.user_team in wc.semi_winners:
            status += " Ya estás clasificado a la gran final."
        choice = ctx.ui.menu(status, ops)
        if choice is None:
            if ctx.ui.confirm("¿Terminar la prueba? El borrador se conserva." if preview else "¿Volver al menú sin guardar?"):
                return
            continue

        act = actions[choice]
        if act in ("jugar", "sim_mio"):
            run_tournament_match(ctx, wc, simulate=(act == "sim_mio"))
            wc.simulate_remaining(ctx.match_settings())
            notice = wc.close_phase()
            if notice:
                ctx.ui.speak(notice)
            if wc.champion is None:
                ctx.ui.reader("Resultados de la fase", wc.results_lines(phase))
        elif act == "sim_fase":
            wc.simulate_remaining(ctx.match_settings())
            notice = wc.close_phase()
            if notice:
                ctx.ui.speak(notice)
        elif act == "sim_todo":
            if preview:
                simulate_preview(ctx, wc)
                continue
            while wc.champion is None:
                wc.simulate_remaining(ctx.match_settings())
                wc.close_phase()
        elif act == "mi_grupo":
            grp = wc.group_of(wc.user_team)
            if grp:
                ctx.ui.reader("Tabla de tu grupo", wc.table_lines(grp))
        elif act == "grupos":
            r = ctx.ui.menu(
                "Elige un grupo",
                [f"Grupo {GROUP_LETTERS[i]}" for i in range(wc.group_count)],
            )
            while r is not None:
                ctx.ui.reader(
                    f"Grupo {GROUP_LETTERS[r]}", wc.table_lines(wc.groups[r])
                )
                r = ctx.ui.menu(
                    "Elige un grupo",
                    [f"Grupo {GROUP_LETTERS[i]}" for i in range(wc.group_count)],
                    initial_index=r,
                )
        elif act == "terceros":
            ctx.ui.reader("Mejores terceros de grupo", wc.best_thirds_lines())
        elif act == "resultados":
            seen: list[str] = []
            for ph, *_ in wc.history:
                if ph not in seen:
                    seen.append(ph)
            if not seen:
                ctx.ui.speak("Todavía no se ha jugado ningún partido.")
            else:
                r = ctx.ui.menu("Elige una fase", seen, initial_index=len(seen) - 1)
                if r is not None:
                    ctx.ui.reader(seen[r], wc.results_lines(seen[r]))
        elif act == "sorteo":
            ctx.ui.reader(f"Sorteo {wc.NAME_DE}", wc.draw_lines)
        elif act == "goleadores":
            ctx.ui.reader(
                "Goleadores del torneo",
                wc.top_scorers(20) or ["Todavía no hay goles"],
            )
        elif act == "asistidores":
            ctx.ui.reader(
                "Asistidores del torneo",
                wc.top_assists(20) or ["Todavía no hay pases de gol"],
            )
        elif act == "plantilla":
            ctx.ui.reader(f"Plantilla de {wc.user_team.name}", squad_lines(wc.user_team))
        elif act == "guardar":
            if preview:
                return
            if ctx.saves.save(competition_slot(wc), wc):
                ctx.ui.speak("Partida guardada.")
                return
            ctx.ui.reader("No se pudo guardar la partida", [
                "La partida sigue abierta. Revisa el espacio disponible y vuelve a intentar guardar.",
            ])


def start_new_world_cup(ctx: GameContext) -> None:
    field = choose_national_field(ctx, "Mundial")
    if field is None:
        return
    top, user_team = field
    n = len(top)
    ctx.ui.speak(f"Mundial de {n} selecciones. Se hace el sorteo.")
    ctx.audio.play_sfx("sorteo")
    wc = WorldCup(top, user_team)
    grp = wc.group_of(user_team)
    if grp:
        rivals = ", ".join(t.name for t in grp if t is not user_team)
        letter = GROUP_LETTERS[wc.groups.index(grp)]
        ctx.ui.speak(f"{user_team.name} queda en el grupo {letter}, con {rivals}.")
    run_world_cup_hub(ctx, wc)


def continue_world_cup(ctx: GameContext) -> None:
    loaded = ctx.saves.load(WorldCup.KEY)
    if not isinstance(loaded, WorldCup):
        ctx.ui.speak("No se pudo cargar la partida guardada.")
        return
    run_world_cup_hub(ctx, loaded)


def _copa_america_field(ctx: GameContext) -> tuple[list[Team], Team] | None:
    """Official 16-team field (10 CONMEBOL + 6 guests) or a custom field of 8 or 16."""
    pool = ctx.national_teams + ctx.extra_national_teams
    mode = ctx.ui.menu(
        "Copa América",
        [
            "Oficial, 10 selecciones de Conmebol y 6 invitadas",
            "Personalizado, eliges cuántas y cuáles selecciones",
        ],
    )
    if mode is None:
        return None
    if mode == 0:
        teams, missing = official_field(pool)
        if len(teams) < FIELD_SIZE:
            ctx.ui.speak("No hay suficientes selecciones cargadas para la Copa América.")
            return None
        if missing:
            ctx.ui.speak(
                "No se encontraron estas selecciones y se reemplazaron por otras: "
                + ", ".join(missing) + "."
            )
        copies = [fresh_copy(t) for t in teams]
        offer_squads(ctx, "seleccion", copies)
        user = ctx.ui.choose_team("Elige tu selección. Copa América", copies)
        if user is None:
            return None
        random.shuffle(copies)
        return copies, user
    sizes = [n for n in (8, 16) if n <= len(pool)]
    size = choose_size(ctx, sizes, "selecciones")
    if size is None:
        return None
    chosen = pick_participants(ctx, pool, size, "una selección", use_country=False)
    if chosen is None:
        return None
    offer_squads(ctx, "seleccion", chosen)
    user = ctx.ui.choose_team("Elige tu selección", chosen)
    if user is None:
        return None
    random.shuffle(chosen)
    return chosen, user


def _choose_copa_america_host(ctx: GameContext) -> dict[str, object] | bool:
    """Host country (Mexico, Brazil or Argentina) and final stadium. {} = no host; False = cancelled."""
    catalog = get_host_catalog(ctx)
    countries = [c for c in HOST_COUNTRIES if catalog.get(c)]
    if not countries:
        return {}
    labels = [f"{c}, {len(catalog[c])} estadios" for c in countries] + [
        "Sin sede, los partidos no tienen estadio"
    ]
    sel = ctx.ui.menu("Sede de la Copa América. Elige el país donde se juega", labels)
    if sel is None:
        return False
    if sel >= len(countries):
        return {}
    country = countries[sel]
    stadiums = catalog[country]
    final = choose_stadium(ctx, f"Estadio de la final en {country}", stadiums)
    if final is None:
        return False
    return {"pais": country, "estadios": [list(x) for x in stadiums], "final": list(final)}


def start_new_copa_america(ctx: GameContext) -> None:
    field = _copa_america_field(ctx)
    if field is None:
        return
    teams, user_team = field
    host = _choose_copa_america_host(ctx)
    if host is False:
        return
    ctx.ui.speak(f"Copa América de {len(teams)} selecciones. Se hace el sorteo.")
    if host:
        ctx.ui.speak(f"Sede: {host['pais']}. La final se juega en {host['final'][0]}.")
    ctx.audio.play_sfx("sorteo")
    cup = CopaAmerica(teams, user_team, host=host or None)
    grp = cup.group_of(user_team)
    if grp:
        rivals = ", ".join(t.name for t in grp if t is not user_team)
        letter = GROUP_LETTERS[cup.groups.index(grp)]
        ctx.ui.speak(f"{user_team.name} queda en el grupo {letter}, con {rivals}.")
    run_world_cup_hub(ctx, cup)


def continue_copa_america(ctx: GameContext) -> None:
    loaded = ctx.saves.load(CopaAmerica.KEY)
    if not isinstance(loaded, CopaAmerica):
        ctx.ui.speak("No se pudo cargar la partida guardada.")
        return
    run_world_cup_hub(ctx, loaded)
