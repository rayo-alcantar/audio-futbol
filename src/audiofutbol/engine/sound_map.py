"""Keep the player's sonidos.txt in step with the shipped sound map.

The updater never overwrites sonidos.txt, so players who never edited it kept the map of
the version they first installed and missed new sounds (such as the long crowd ambience).
At startup, a sonidos.txt that is byte-for-byte equivalent to an earlier shipped default is
replaced with the current default from `datos/sonidos_predeterminados.txt`. Edited files
are left alone.
"""

from __future__ import annotations

import logging
from pathlib import Path

from audiofutbol.engine.paths import AppPaths

logger = logging.getLogger("audiofutbol.sound_map")

DEFAULT_SOUND_MAP_NAME = "sonidos_predeterminados.txt"

_SHIPPED_V015: frozenset[str] = frozenset(
    {
        "silbato=silbato_inicio",
        "silbato=silbato_final",
        "silbato_descanso=silbato_descanso",
        "silbato_final=silbato_final_triple",
        "falta=silbato_falta",
        "penal=silbato_penal",
        "balon=balon_patada",
        "balon=balon_tiro",
        "balon=balon_pase",
        "corner=balon_corner",
        "cabezazo=balon_cabezazo",
        "barrera=balon_barrera",
        "barrida=balon_barrida",
        "regate=balon_regate",
        "chilena=balon_chilena",
        "choque=efecto_choque",
        "parada=tribuna_atajada",
        "poste=tribuna_poste",
        "casi=tribuna_gol_fallado",
        "gol=tribuna_gol",
        "gol=tribuna_gol_euforia",
        "ovacion=tribuna_aplausos_corto",
        "ovacion=tribuna_aplausos",
        "abucheo=tribuna_abucheo",
        "abucheo=tribuna_gol_fallado",
        "tribuna=tribuna_ambiente",
        "tarjeta=tarjeta_amarilla",
        "tarjeta_roja=tarjeta_roja",
        "var=var_aviso",
        "var_confirmado=var_confirmado",
        "var_anulado=var_anulado",
        "cambio=cambio_tablero",
        "sorteo=menu_seleccionar",
        "mover=menu_mover",
        "aceptar=menu_aceptar",
        "volver=menu_error",
    }
)
_SHIPPED_V018: frozenset[str] = _SHIPPED_V015 | {"volado=efecto_moneda"}

# Mapping sets of every sonidos.txt shipped before the current one.
LEGACY_SHIPPED_SOUND_MAPS: tuple[frozenset[str], ...] = (_SHIPPED_V015, _SHIPPED_V018)


def sound_map_entries(text: str) -> frozenset[str]:
    """Return the `event=file` lines of a sound map, ignoring comments, spacing and case."""
    entries: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        event, _, target = line.partition("=")
        entries.add(f"{event.strip().lower()}={target.strip().strip(chr(34)).lower()}")
    return frozenset(entries)


def default_sound_map_file(paths: AppPaths) -> Path:
    return paths.base_dir / "datos" / DEFAULT_SOUND_MAP_NAME


def refresh_default_sound_map(paths: AppPaths) -> bool:
    """Install the current default sound map when the player's one was never edited.

    Returns True when sonidos.txt was written.
    """
    source = default_sound_map_file(paths)
    target = paths.sound_map_file
    if not source.is_file():
        return False
    try:
        default_text = source.read_text(encoding="utf-8-sig")
        if target.is_file():
            current = sound_map_entries(target.read_text(encoding="utf-8-sig"))
            if current == sound_map_entries(default_text):
                return False
            if current not in LEGACY_SHIPPED_SOUND_MAPS:
                return False
        tmp = target.with_suffix(".tmp")
        tmp.write_text(default_text, encoding="utf-8")
        tmp.replace(target)
        logger.info("Sound map: installed the current default sonidos.txt")
        return True
    except Exception as exc:
        logger.warning("Sound map: could not refresh sonidos.txt: %s", exc)
        return False
