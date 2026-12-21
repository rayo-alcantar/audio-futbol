"""Persistent user settings stored in config.json."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any


# Volume scale of the saved sliders. Scale 2 (v0.20.2) raised the gain at 100%; older
# files are migrated once in `GameConfig.load`.
VOLUME_SCALE = 2

# Volumes shipped in config.json up to v0.20.1. A file that still holds one of them was
# never adjusted by the player, and the ambience at 5% was inaudible, so it is upgraded.
_LEGACY_SHIPPED_VOLUMES: dict[str, float] = {
    "vol_maestro": 0.65,
    "vol_efectos": 0.40,
    "vol_ambiente": 0.05,
}


def _clamp_unit_float(value: Any, default: float) -> float:
    """Convert value to a finite float in [0.0, 1.0], falling back to default."""
    if isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return max(0.0, min(1.0, round(num, 2)))


@dataclass
class GameConfig:
    """User-configurable audio, gameplay, and accessibility settings."""

    vol_maestro: float = 0.80
    vol_musica: float = 0.70
    vol_efectos: float = 0.80
    musica: bool = True
    turno_seg: int = 60
    vol_ambiente: float = 0.60
    vol_reacciones: float = 0.60
    igualar_volumen: bool = True
    dispositivo_audio: str = ""
    vol_cabina: float = 0.80
    gol_visitante: bool = True
    var: bool = True
    aviso_tiros: bool = True
    ceremonias: bool = True
    posicion_detallada: bool = True
    marcaje_anunciado: bool = True
    cabina: bool = False
    frases: bool = False
    tribunas: int = 0
    braille: bool = True
    buscar_actualizaciones_al_iniciar: bool = True
    version_omitida: str = ""
    escala_volumen: int = VOLUME_SCALE

    def clamp(self) -> None:
        self.vol_maestro = _clamp_unit_float(self.vol_maestro, 0.80)
        self.vol_musica = _clamp_unit_float(self.vol_musica, 0.70)
        self.vol_efectos = _clamp_unit_float(self.vol_efectos, 0.80)
        self.vol_ambiente = _clamp_unit_float(self.vol_ambiente, 0.60)
        self.vol_reacciones = _clamp_unit_float(self.vol_reacciones, 0.60)
        if isinstance(self.escala_volumen, bool) or not isinstance(self.escala_volumen, int):
            self.escala_volumen = VOLUME_SCALE
        self.igualar_volumen = (
            self.igualar_volumen if isinstance(self.igualar_volumen, bool) else True
        )
        self.dispositivo_audio = (
            self.dispositivo_audio.strip() if isinstance(self.dispositivo_audio, str) else ""
        )
        self.vol_cabina = _clamp_unit_float(self.vol_cabina, 0.80)
        self.musica = bool(self.musica)
        if isinstance(self.turno_seg, bool) or self.turno_seg not in (120, 60, 30):
            self.turno_seg = 60
        self.gol_visitante = bool(self.gol_visitante)
        self.var = bool(self.var)
        self.aviso_tiros = bool(self.aviso_tiros)
        self.ceremonias = self.ceremonias if isinstance(self.ceremonias, bool) else True
        self.posicion_detallada = self.posicion_detallada if isinstance(self.posicion_detallada, bool) else True
        self.marcaje_anunciado = self.marcaje_anunciado if isinstance(self.marcaje_anunciado, bool) else True
        self.cabina = self.cabina if isinstance(self.cabina, bool) else False
        if type(self.tribunas) is not int or not 0 <= self.tribunas <= 12:
            self.tribunas = 0
        self.frases = self.frases if isinstance(self.frases, bool) else False
        self.braille = bool(self.braille)
        self.buscar_actualizaciones_al_iniciar = bool(
            self.buscar_actualizaciones_al_iniciar
        )
        self.version_omitida = str(self.version_omitida or "").strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "vol_maestro": self.vol_maestro,
            "vol_musica": self.vol_musica,
            "vol_efectos": self.vol_efectos,
            "musica": self.musica,
            "turno_seg": self.turno_seg,
            "vol_ambiente": self.vol_ambiente,
            "vol_reacciones": self.vol_reacciones,
            "igualar_volumen": self.igualar_volumen,
            "dispositivo_audio": self.dispositivo_audio,
            "vol_cabina": self.vol_cabina,
            "gol_visitante": self.gol_visitante,
            "var": self.var,
            "aviso_tiros": self.aviso_tiros,
            "ceremonias": self.ceremonias,
            "posicion_detallada": self.posicion_detallada,
            "marcaje_anunciado": self.marcaje_anunciado,
            "cabina": self.cabina,
            "frases": self.frases,
            "tribunas": self.tribunas,
            "braille": self.braille,
            "buscar_actualizaciones_al_iniciar": self.buscar_actualizaciones_al_iniciar,
            "version_omitida": self.version_omitida,
            "escala_volumen": self.escala_volumen,
        }

    @classmethod
    def load(cls, path: Path) -> GameConfig:
        cfg = cls()
        try:
            with path.open("r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                for key in cfg.to_dict():
                    if key in raw:
                        setattr(cfg, key, raw[key])
                if "escala_volumen" not in raw:
                    cfg._upgrade_legacy_volumes(raw)
        except Exception:
            pass
        cfg.clamp()
        return cfg

    def _upgrade_legacy_volumes(self, raw: dict[str, Any]) -> None:
        """Move sliders left at the old shipped values to the current defaults (once)."""
        defaults = GameConfig()
        for key, legacy in _LEGACY_SHIPPED_VOLUMES.items():
            value = raw.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if math.isclose(float(value), legacy, abs_tol=1e-6):
                    setattr(self, key, getattr(defaults, key))
        self.escala_volumen = VOLUME_SCALE

    def save(self, path: Path) -> bool:
        self.clamp()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as fh:
                json.dump(self.to_dict(), fh, indent=2, ensure_ascii=False)
            tmp.replace(path)
            return True
        except Exception:
            return False
