"""Pre-match walkout, coin toss and post-final trophy ceremony scripts.

The scripts are plain data (`CeremonyBeat`) so any adapter can play them. Their
flavor randomness uses a private RNG, never the match RNG, so adding a ceremony
cannot change how a match unfolds.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
import re
from typing import Sequence

from audiofutbol.domain.match.ports import MatchIO

_FINAL_RE = re.compile(r"^(la gran )?final( del campeonato)?$")


def is_final_phase(title: str) -> bool:
    """True for phase names such as 'La gran final', 'Final' or 'Final del campeonato'."""
    return bool(_FINAL_RE.match(title.strip().lower()))


@dataclass(frozen=True)
class CeremonyBeat:
    """One spoken line, optionally with a sound effect and a custom wait."""

    text: str
    sfx: str | None = None
    pan: float | None = None
    volume: float = 1.0
    pause_ms: int | None = None

    def wait_ms(self) -> int:
        if self.pause_ms is not None:
            return self.pause_ms
        return 700 + 50 * len(self.text)


def _de_title(title: str) -> str:
    """'de' + competition name with the right article ('del Mundial', 'de la Copa ...')."""
    first = title.strip().split(" ", 1)[0].lower()
    if first == "mundial" or first == "torneo":
        return f"del {title}"
    if first in {"copa", "liga", "premier", "serie", "série", "liguilla", "champions"}:
        return f"de la {title}"
    return f"de {title}"


def _label(idx: int, name: str) -> str:
    return f"tu equipo, {name}" if idx == 0 else name


def prematch_beats(
    *,
    user_name: str,
    rival_name: str,
    kickoff_team: int,
    home_index: int | None,
    is_final: bool,
    rng: random.Random | None = None,
) -> list[CeremonyBeat]:
    """Walkout, anthem (finals), handshakes and coin toss.

    `kickoff_team` is already decided by the match engine (0 = user, 1 = rival);
    the toss narration is built around it so the outcome stays consistent.
    """
    rnd = rng if rng is not None else random.Random()
    names = (user_name, rival_name)
    beats: list[CeremonyBeat] = []

    if is_final:
        beats.append(
            CeremonyBeat(
                "Se abre el túnel de vestuarios. Es la gran final y el estadio entero está de pie.",
                sfx="ovacion",
                volume=0.7,
            )
        )
    else:
        beats.append(
            CeremonyBeat(
                "Se abre el túnel de vestuarios y los equipos se alinean para salir al campo.",
                sfx="ovacion",
                volume=0.45,
            )
        )

    beats.append(
        CeremonyBeat("El árbitro y su cuerpo arbitral salen primero con el balón oficial.")
    )

    # Visiting team walks out first; with no home side (neutral venue) the rival goes first.
    first, second = (1, 0) if home_index in (None, 0) else (0, 1)
    first_reception = "abucheo" if home_index is not None else "ovacion"
    first_text = (
        f"Sale {_label(first, names[first])}"
        + (", recibido con silbidos de la tribuna local." if home_index is not None else ".")
    )
    second_text = (
        f"Sale {_label(second, names[second])}"
        + (", y el estadio estalla en aplausos." if home_index is not None else ", entre aplausos.")
    )
    beats.append(
        CeremonyBeat(first_text, sfx=first_reception, pan=-0.5, volume=0.5 if first_reception == "abucheo" else 0.6)
    )
    beats.append(CeremonyBeat(second_text, sfx="ovacion", pan=0.5, volume=0.8))

    if is_final:
        beats.append(
            CeremonyBeat(
                "Los dos equipos se forman en el centro del campo y suena el himno del torneo.",
                sfx="ovacion",
                volume=0.5,
            )
        )

    beats.append(
        CeremonyBeat(
            rnd.choice(
                (
                    "Los jugadores se saludan en fila y los capitanes intercambian banderines.",
                    "Los equipos se estrechan la mano y los capitanes intercambian banderines.",
                )
            )
        )
    )

    beats.append(
        CeremonyBeat(
            "Los capitanes y el árbitro se reúnen en el círculo central para el sorteo con la moneda."
        )
    )
    beats.append(
        CeremonyBeat("El árbitro lanza la moneda al aire.", sfx="volado", pause_ms=2600)
    )

    if rnd.choice(("campo", "saque")) == "saque":
        winner = kickoff_team
        outcome = f"La moneda cae a favor de {_label(winner, names[winner])}, que elige sacar."
    else:
        winner = 1 - kickoff_team
        outcome = (
            f"La moneda cae a favor de {_label(winner, names[winner])}, que elige lado del campo. "
            f"Sacará {_label(kickoff_team, names[kickoff_team])}."
        )
    beats.append(CeremonyBeat(outcome))
    kicker = _label(kickoff_team, names[kickoff_team])
    beats.append(
        CeremonyBeat(
            f"Cada equipo ocupa su posición. {kicker[0].upper() + kicker[1:]} "
            "está listo para sacar desde el círculo central."
        )
    )
    return beats


def trophy_beats(
    *,
    title: str,
    champion: str,
    runner_up: str,
    user_name: str,
    third: str | None = None,
    rng: random.Random | None = None,
) -> list[CeremonyBeat]:
    """Medals, trophy presentation and lap of honor after a competition ends."""
    rnd = rng if rng is not None else random.Random()
    user_champion = champion == user_name
    user_runner_up = runner_up == user_name
    beats: list[CeremonyBeat] = [
        CeremonyBeat(
            f"Terminó la competencia. Comienza la ceremonia de premiación {_de_title(title)}.",
            sfx="ovacion",
            volume=0.6,
        )
    ]
    if third:
        beats.append(
            CeremonyBeat(
                f"{third} recibe las medallas de bronce por el tercer lugar.",
                sfx="ovacion",
                volume=0.5,
                pan=-0.4,
            )
        )
    if user_runner_up:
        beats.append(
            CeremonyBeat(
                f"Tu equipo, {runner_up}, sube a recibir las medallas de subcampeón. "
                "Se quedó a un paso de la gloria y la tribuna lo despide con aplausos.",
                sfx="ovacion",
                volume=0.6,
                pan=0.4,
            )
        )
    else:
        beats.append(
            CeremonyBeat(
                f"{runner_up} recibe las medallas de subcampeón entre aplausos.",
                sfx="ovacion",
                volume=0.6,
                pan=0.4,
            )
        )

    beats.append(
        CeremonyBeat(
            f"Llega el momento más esperado: la entrega del trofeo {_de_title(title)}.",
            pause_ms=2200,
        )
    )
    if user_champion:
        beats.append(
            CeremonyBeat(
                f"¡El capitán de tu equipo, {champion}, recibe el trofeo y lo levanta al cielo!",
                sfx="gol",
            )
        )
    else:
        beats.append(
            CeremonyBeat(
                f"El capitán de {champion} recibe el trofeo y lo levanta al cielo.",
                sfx="gol",
                volume=0.8,
            )
        )
    beats.append(
        CeremonyBeat(
            "Estallan los fuegos artificiales y cae una lluvia de confeti sobre el campo.",
            sfx="ovacion",
        )
    )

    owner = "Tus jugadores" if user_champion else f"Los jugadores de {champion}"
    beats.append(
        CeremonyBeat(
            f"Comienza la vuelta olímpica. {owner} recorren el perímetro del campo con el trofeo.",
            sfx="ovacion",
            volume=0.7,
        )
    )
    beats.append(
        CeremonyBeat(
            rnd.choice(
                (
                    "Pasan frente a la tribuna izquierda, saludando a la afición.",
                    "Por el lado izquierdo, los jugadores saludan a los hinchas con el trofeo en alto.",
                )
            ),
            sfx="ovacion",
            pan=-0.85,
        )
    )
    beats.append(
        CeremonyBeat(
            rnd.choice(
                (
                    "Detrás de la portería, los hinchas corean sin parar.",
                    "Al fondo, tras el arco, la afición canta y agita sus banderas.",
                )
            ),
            sfx="ovacion",
            pan=0.0,
        )
    )
    beats.append(
        CeremonyBeat(
            rnd.choice(
                (
                    "Por el lado derecho, los jugadores se abrazan y se toman fotos con el trofeo.",
                    "Frente a la tribuna derecha, el plantel levanta la copa una vez más.",
                )
            ),
            sfx="ovacion",
            pan=0.85,
        )
    )
    if user_champion:
        closing = "Cierran el recorrido en el centro del campo. ¡Qué noche para tu afición, son campeones!"
    else:
        closing = f"Cierran el recorrido en el centro del campo y el estadio despide a {champion}."
    beats.append(CeremonyBeat(closing, sfx="gol", volume=0.7))
    beats.append(CeremonyBeat("Termina la ceremonia.", pause_ms=900))
    return beats


def play_beats(io: MatchIO, beats: Sequence[CeremonyBeat]) -> bool:
    """Play beats through a MatchIO; Escape (when the adapter supports it) skips the rest.

    Adapters may expose an optional `wait_or_skip(ms) -> 'escape' | 'space' | None`;
    without it a plain pause is used. Returns True when the ceremony was skipped.
    """
    wait = getattr(io, "wait_or_skip", None)
    interrupt_next = False
    for beat in beats:
        if beat.sfx:
            io.play_sfx(beat.sfx, pan=beat.pan, volume=beat.volume)
        io.speak(beat.text, interrupt=interrupt_next)
        interrupt_next = False
        if callable(wait):
            action = wait(beat.wait_ms())
            if action == "escape":
                io.speak("Ceremonia omitida.", interrupt=True)
                return True
            interrupt_next = action == "space"
        else:
            io.pause(beat.wait_ms())
    return False
