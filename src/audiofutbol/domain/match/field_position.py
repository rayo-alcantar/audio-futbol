"""Finer ball positions and marker callouts for the spoken match (pure domain, cosmetic).

The match engine models the pitch in four zones. Each zone is split here into three
bands so narration can say, for example, "en la media luna de tu área" or "en tu mitad
del terreno, antes del círculo central". Bands only change the words: they never use the
match random stream, so results are identical with or without them.
"""

from __future__ import annotations

BANDS = 3
KICKOFF = BANDS  # Special depth: the ball is still on the center spot.

# Zone 0 is the possessing team's own box and zone 3 the box it attacks; band 0 is the
# edge nearest its own goal and band 2 the edge nearest the goal it attacks.
POSITION_OWN: dict[int, tuple[str, str, str]] = {
    0: ("en tu área, junto a tu portería", "en tu área", "en el borde de tu área"),
    1: (
        "en la media luna de tu área",
        "en tu mitad del terreno, a medio camino entre tu área y el círculo central",
        "en tu mitad del terreno, antes del círculo central",
    ),
    2: (
        "pasando el círculo central, ya en campo rival",
        "en campo rival, entre el círculo central y el área",
        "en campo rival, frente a la media luna del área rival",
    ),
    3: (
        "en el borde del área rival",
        "dentro del área rival",
        "en el área chica rival, frente a la portería",
    ),
}

POSITION_RIVAL: dict[int, tuple[str, str, str]] = {
    0: ("en su área, junto a su portería", "en su área", "en el borde de su área"),
    1: (
        "en la media luna de su área",
        "en su mitad del terreno, a medio camino entre su área y el círculo central",
        "en su mitad del terreno, antes del círculo central",
    ),
    2: (
        "pasando el círculo central, ya en tu campo",
        "en tu campo, entre el círculo central y tu área",
        "en tu campo, frente a la media luna de tu área",
    ),
    3: (
        "en el borde de tu área",
        "dentro de tu área",
        "en tu área chica, frente a tu portería",
    ),
}

# Which rival lines come out to mark the user's ball carrier, by the user's zone.
MARKER_WEIGHTS: dict[int, dict[str, float]] = {
    0: {"DEL": 5.0, "MED": 1.5, "DEF": 0.1, "POR": 0.0},
    1: {"MED": 4.0, "DEL": 3.0, "DEF": 0.4, "POR": 0.0},
    2: {"MED": 3.0, "DEF": 3.0, "DEL": 0.3, "POR": 0.0},
    3: {"DEF": 6.0, "MED": 1.2, "DEL": 0.1, "POR": 0.0},
}

LANE_TO_SIDE: dict[int, str] = {-1: "izquierda", 0: "centro", 1: "derecha"}

PRESS_LINES = (
    "Sale a presionarte {name}, el {role}.",
    "{name}, el {role}, te sale a marcar.",
    "Te cierra {name}, el {role}.",
)
MARK_LINES = (
    "Te marca {name}, el {role}.",
    "Tienes encima a {name}, el {role}.",
    "{name}, el {role}, se te pega a la marca.",
)
KEEP_LINES = (
    "Te sigue marcando {name}.",
    "{name} no te suelta.",
)


def place_text(owner: int, zone: int, band: int) -> str:
    """Spoken place of the ball; ``owner`` is 0 for the user's team and 1 for the rival."""
    if band >= KICKOFF and zone == 1:
        return "en el círculo central, en el saque de salida"
    table = POSITION_OWN if owner == 0 else POSITION_RIVAL
    return table[max(0, min(3, zone))][max(0, min(BANDS - 1, band))]


def marker_line(name: str, role: str, zone: int, is_new: bool, pick: int) -> str:
    """Sentence announcing who marks the user; ``pick`` varies the wording."""
    if not is_new:
        return KEEP_LINES[pick % len(KEEP_LINES)].format(name=name)
    lines = PRESS_LINES if zone <= 1 else MARK_LINES
    return lines[pick % len(lines)].format(name=name, role=role)
