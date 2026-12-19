"""Main menu scene (New Game, Saved Games, Create, Match Journal, Options, Exit)."""

from __future__ import annotations

from audiofutbol.domain.competitions.brazil_career import BrazilianCareer
from audiofutbol.domain.competitions.factory import CLUB_COMPETITIONS
from audiofutbol.domain.competitions.world_career import WorldCareer
from audiofutbol.scenes.base import GameContext, Scene
from audiofutbol.scenes.career_hub import (
    continue_brazil_career, continue_world_career, start_world_career,
)
from audiofutbol.scenes.creation import my_tournaments, run_creation_menu
from audiofutbol.scenes.creation_tournaments import run_created_hub
from audiofutbol.scenes.friendly import run_club_friendly_match, run_friendly_match
from audiofutbol.scenes.journal_scene import run_match_journal
from audiofutbol.scenes.league_hub import (
    continue_saved_league,
    start_custom_cup,
    start_new_club_competition,
    start_new_nations_league,
    start_new_qualifier,
)
from audiofutbol.scenes.options import run_options_menu
from audiofutbol.scenes.updater_scene import check_updates_on_startup_if_ready
from audiofutbol.scenes.world_cup_hub import (
    continue_copa_america,
    continue_world_cup,
    start_new_copa_america,
    start_new_world_cup,
)
from audiofutbol.version import APP_NAME, VERSION


def _start_league_group(ctx: GameContext, title: str, keys: tuple[str, ...]) -> None:
    labels = [CLUB_COMPETITIONS[key].menu_label for key in keys]
    choice = ctx.ui.menu(title, labels + ["Volver"])
    if choice is not None and choice < len(keys):
        start_new_club_competition(ctx, keys[choice])


class MainMenuScene:
    """Root navigation scene."""

    def run(self, ctx: GameContext) -> Scene | None:
        ctx.audio.play_menu_music()
        ctx.ui.speak(f"Bienvenido a {APP_NAME}, versión {VERSION}.")
        source_txt = (
            "desde tu base de datos" if ctx.loaded_from_csv else "de ejemplo"
        )
        ctx.ui.speak(f"Se han cargado {len(ctx.national_teams)} selecciones {source_txt}.")
        check_updates_on_startup_if_ready(ctx)

        new_game_entries = [
            ("Modo carrera", lambda: start_world_career(ctx)),
            ("Mundial", lambda: start_new_world_cup(ctx)),
            ("Copa América", lambda: start_new_copa_america(ctx)),
            ("Eliminatoria Latinoamericana al Mundial", lambda: start_new_qualifier(ctx)),
            ("Liga de Naciones", lambda: start_new_nations_league(ctx)),
            ("Liga de Campeones", lambda: start_new_club_competition(ctx, "champions")),
            ("Copa Libertadores", lambda: start_new_club_competition(ctx, "libertadores")),
            ("Copa Sudamericana", lambda: start_new_club_competition(ctx, "sudamericana")),
            ("Copa Interamericana", lambda: start_new_club_competition(ctx, "interamericana")),
            ("Liga MX", lambda: start_new_club_competition(ctx, "ligamx")),
            ("Ligas europeas", lambda: _start_league_group(
                ctx, "Ligas europeas. Elige la liga", ("premier", "laliga")
            )),
            ("Liga 1 de Perú", lambda: start_new_club_competition(ctx, "liga1")),
            ("Liga Profesional Argentina", lambda: start_new_club_competition(ctx, "liga_argentina")),
            ("División Profesional de Bolivia", lambda: start_new_club_competition(ctx, "liga_bolivia")),
            ("LigaPro de Ecuador", lambda: start_new_club_competition(ctx, "liga_pro_ecuador")),
            ("Brasileirão", lambda: _start_league_group(
                ctx, "Brasileirão. Elige la división", ("brasileirao_a", "brasileirao_b")
            )),
            ("Mis torneos", lambda: my_tournaments(ctx)),
            ("Copa de clubes personalizada", lambda: start_custom_cup(ctx)),
            ("Partido amistoso", lambda: run_friendly_match(ctx)),
            ("Amistoso de clubes", lambda: run_club_friendly_match(ctx)),
        ]

        while True:
            if ctx.config.musica and not ctx.audio.is_music_playing():
                ctx.audio.play_menu_music()
            choice = ctx.ui.menu(
                "Menú principal",
                [
                    "Nuevo juego", "Partidas guardadas", "Crear",
                    "Bitácora de partidos", "Opciones", "Salir",
                ],
            )
            if choice is None or choice == 5:
                ctx.ui.speak("Hasta luego.", interrupt=True)
                ctx.window.pause(600)
                return None

            if choice == 0:
                sub = ctx.ui.menu(
                    "Nuevo juego. Elige un modo o competición",
                    [label for label, _ in new_game_entries] + ["Volver"],
                )
                if sub is not None and sub < len(new_game_entries):
                    new_game_entries[sub][1]()
            elif choice == 1:
                saved = ctx.saves.list_saved_slots()
                if not saved:
                    ctx.ui.speak("No hay partidas guardadas todavía.")
                    continue
                labels = [
                    f"Continuar: {name}"
                    for _, name in saved
                ] + ["Volver"]
                sub = ctx.ui.menu("Partidas guardadas. Elige cuál continuar", labels)
                if sub is not None and sub < len(saved):
                    slot_key = saved[sub][0]
                    if slot_key.startswith("creacion_"):
                        game = ctx.saves.load(slot_key)
                        if game is None:
                            ctx.ui.speak("No se pudo leer la partida de tu torneo.", interrupt=True)
                        else:
                            run_created_hub(ctx, game)
                    elif slot_key == "mundial":
                        continue_world_cup(ctx)
                    elif slot_key == "copa_america":
                        continue_copa_america(ctx)
                    elif slot_key == BrazilianCareer.KEY:
                        continue_brazil_career(ctx)
                    elif slot_key == WorldCareer.KEY:
                        continue_world_career(ctx)
                    else:
                        continue_saved_league(ctx, slot_key)
            elif choice == 2:
                run_creation_menu(ctx)
            elif choice == 3:
                run_match_journal(ctx)
            elif choice == 4:
                run_options_menu(ctx)
