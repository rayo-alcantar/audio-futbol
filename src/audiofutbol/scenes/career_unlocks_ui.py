"""Spoken menu for the optional prestige layer of the world career."""

from __future__ import annotations

from collections.abc import Callable

from audiofutbol.domain.competitions.world_career import WorldCareer
from audiofutbol.scenes.base import GameContext
from audiofutbol.scenes.career_management import MenuAction, open_menu


def unlocks_label(career: WorldCareer) -> str:
    unlocks = career.unlocks
    state = f"{unlocks.level_name}, {unlocks.points} puntos" if unlocks.enabled else "desactivada"
    return f"Prestigio y desbloqueos: {state}"


def _toggle(ctx: GameContext, career: WorldCareer, changed: Callable[[], None]) -> None:
    unlocks = career.unlocks
    if unlocks.enabled:
        if ctx.ui.confirm("¿Desactivar la progresión por títulos? Vuelves a fichar de cualquier club del mundo "
                          "y tus títulos se conservan."):
            unlocks.disable()
            ctx.ui.speak("Progresión por títulos desactivada. El mercado vuelve a estar abierto a todo el mundo.")
            changed()
        return
    if ctx.ui.confirm("Con la progresión por títulos tu mercado empieza en los clubes de tu país y se amplía al "
                      "ganar ligas y copas. Se cuentan las ligas que ya ganaste. ¿Activarla?"):
        ctx.ui.speak(unlocks.enable(career))
        changed()


def run_unlocks_menu(ctx: GameContext, career: WorldCareer, changed: Callable[[], None]) -> None:
    cursor = 0
    while True:
        unlocks = career.unlocks
        actions: list[MenuAction] = [
            ("Leer mi nivel y el próximo desbloqueo", lambda: ctx.ui.reader("Prestigio", unlocks.status_lines())),
            ("Títulos ganados", lambda: ctx.ui.reader("Títulos ganados", unlocks.title_lines())),
            ("Desactivar la progresión por títulos" if unlocks.enabled else "Activar la progresión por títulos",
             lambda: _toggle(ctx, career, changed)),
        ]
        index = open_menu(ctx, unlocks_label(career), actions, cursor)
        if index is None:
            return
        cursor = index
