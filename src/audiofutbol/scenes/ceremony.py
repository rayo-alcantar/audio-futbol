"""Post-competition trophy presentation and lap of honor (Pygame/TTS adapter)."""

from __future__ import annotations

from audiofutbol.domain.match.ceremonies import trophy_beats
from audiofutbol.scenes.base import GameContext


def run_trophy_ceremony(
    ctx: GameContext,
    *,
    title: str,
    champion: str,
    runner_up: str,
    user_name: str,
    third: str | None = None,
) -> None:
    """Narrate medals, trophy presentation and lap of honor; Escape skips, Space jumps a line."""
    if not ctx.config.ceremonias:
        return
    beats = trophy_beats(
        title=title,
        champion=champion,
        runner_up=runner_up,
        user_name=user_name,
        third=third,
    )
    ctx.ui.speak("Ceremonia de premiación. Escape para omitirla, Espacio para pasar a la siguiente línea.")
    if ctx.window.wait_or_skip_action(2200) == "escape":
        ctx.ui.speak("Ceremonia omitida.", interrupt=True)
        return
    interrupt_next = False
    for beat in beats:
        if beat.sfx:
            ctx.audio.play_sfx(beat.sfx, pan=beat.pan, volume=beat.volume)
        ctx.ui.speak(beat.text, interrupt=interrupt_next)
        action = ctx.window.wait_or_skip_action(beat.wait_ms())
        if action == "escape":
            ctx.ui.speak("Ceremonia omitida.", interrupt=True)
            return
        interrupt_next = action == "space"
