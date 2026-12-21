"""Volume scale, legacy config migration and default sound map refresh."""

from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import MagicMock

from audiofutbol.engine.audio import (
    MASTER_CROWD_HEADROOM,
    AudioEngine,
)
from audiofutbol.engine.config import VOLUME_SCALE, GameConfig
from audiofutbol.engine.paths import AppPaths
from audiofutbol.engine.sound_map import (
    LEGACY_SHIPPED_SOUND_MAPS,
    default_sound_map_file,
    refresh_default_sound_map,
    sound_map_entries,
)

ROOT = Path(__file__).resolve().parents[1]

LEGACY_SHIPPED_CONFIG = {
    "vol_maestro": 0.65,
    "vol_musica": 1.0,
    "vol_efectos": 0.4,
    "musica": True,
    "turno_seg": 60,
    "vol_ambiente": 0.05,
    "gol_visitante": True,
    "var": True,
    "aviso_tiros": True,
    "braille": True,
    "buscar_actualizaciones_al_iniciar": True,
    "version_omitida": "",
}


def _write(path: Path, data: dict) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_untouched_legacy_config_gets_audible_defaults(tmp_path: Path) -> None:
    cfg = GameConfig.load(_write(tmp_path / "config.json", LEGACY_SHIPPED_CONFIG))
    defaults = GameConfig()
    assert cfg.vol_ambiente == defaults.vol_ambiente
    assert cfg.vol_efectos == defaults.vol_efectos
    assert cfg.vol_maestro == defaults.vol_maestro
    assert cfg.vol_musica == 1.0  # not one of the inaudible defaults: kept
    assert cfg.escala_volumen == VOLUME_SCALE
    cfg.save(tmp_path / "config.json")
    assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["escala_volumen"] == 2


def test_player_volumes_survive_the_migration(tmp_path: Path) -> None:
    custom = dict(LEGACY_SHIPPED_CONFIG, vol_ambiente=0.3, vol_efectos=0.9, vol_maestro=1.0)
    cfg = GameConfig.load(_write(tmp_path / "config.json", custom))
    assert (cfg.vol_ambiente, cfg.vol_efectos, cfg.vol_maestro) == (0.3, 0.9, 1.0)


def test_migrated_config_is_not_migrated_again(tmp_path: Path) -> None:
    chosen = dict(LEGACY_SHIPPED_CONFIG, escala_volumen=2)
    cfg = GameConfig.load(_write(tmp_path / "config.json", chosen))
    assert cfg.vol_ambiente == 0.05  # chosen on purpose after the new scale


def test_shipped_config_matches_code_defaults() -> None:
    shipped = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    assert shipped == GameConfig().to_dict()


def test_every_slider_at_full_plays_matched_effects_at_unity_gain() -> None:
    cfg = GameConfig(vol_maestro=1.0, vol_efectos=1.0, vol_ambiente=1.0, vol_reacciones=1.0)
    audio = AudioEngine(AppPaths.detect(ROOT), cfg, init_mixer=False)
    audio.ok = True
    audio._pygame = MagicMock()
    channel = MagicMock()
    sound = MagicMock()
    sound.play.return_value = channel
    audio._load_sound = MagicMock(return_value=sound)  # type: ignore[method-assign]
    audio._loudness_gain = MagicMock(return_value=1.0)  # type: ignore[method-assign]

    audio.play_sfx("balon")
    assert channel.set_volume.call_args[0] == (1.0, 1.0)

    audio.play_sfx("gol")
    assert channel.set_volume.call_args[0] == (1.0, 1.0)
    channel = audio._pygame.mixer.Channel.return_value
    audio.start_crowd_ambience()
    audio._pygame.mixer.Channel.assert_called_once_with(0)
    channel.play.assert_called_once_with(sound, loops=-1)
    left, right = channel.set_volume.call_args[0]
    assert math.isclose(left, MASTER_CROWD_HEADROOM) and left >= 0.5 and left == right


def test_default_sound_map_copy_matches_shipped_sonidos_txt() -> None:
    shipped = sound_map_entries((ROOT / "sonidos.txt").read_text(encoding="utf-8-sig"))
    default = sound_map_entries(
        default_sound_map_file(AppPaths.detect(ROOT)).read_text(encoding="utf-8-sig")
    )
    assert shipped == default
    assert "tribuna=tribuna_ambiente_larga" in shipped
    assert shipped not in LEGACY_SHIPPED_SOUND_MAPS


def _game_dir(tmp_path: Path) -> AppPaths:
    (tmp_path / "datos").mkdir()
    (tmp_path / "datos" / "sonidos_predeterminados.txt").write_text(
        (ROOT / "datos" / "sonidos_predeterminados.txt").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return AppPaths.detect(tmp_path)


def _legacy_text() -> str:
    lines = ["# Mapa de sonidos de una version anterior"]
    lines += [entry.replace("=", " = ") for entry in sorted(LEGACY_SHIPPED_SOUND_MAPS[-1])]
    return "\n".join(lines) + "\n"


def test_unedited_legacy_sound_map_is_upgraded(tmp_path: Path) -> None:
    paths = _game_dir(tmp_path)
    paths.sound_map_file.write_text(_legacy_text(), encoding="utf-8")
    assert refresh_default_sound_map(paths) is True
    entries = sound_map_entries(paths.sound_map_file.read_text(encoding="utf-8"))
    assert "tribuna=tribuna_ambiente_larga" in entries
    assert refresh_default_sound_map(paths) is False  # already current


def test_edited_sound_map_is_left_alone(tmp_path: Path) -> None:
    paths = _game_dir(tmp_path)
    edited = _legacy_text() + "gol = mi_grito\n"
    paths.sound_map_file.write_text(edited, encoding="utf-8")
    assert refresh_default_sound_map(paths) is False
    assert paths.sound_map_file.read_text(encoding="utf-8") == edited


def test_missing_sound_map_is_created(tmp_path: Path) -> None:
    paths = _game_dir(tmp_path)
    assert refresh_default_sound_map(paths) is True
    assert paths.sound_map_file.is_file()


def test_menu_music_is_not_mastered_far_below_the_themes() -> None:
    import os

    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame

    pygame.mixer.init(44100, -16, 2)
    try:
        import array

        raw = pygame.mixer.Sound(str(ROOT / "musica" / "musica_menu.ogg")).get_raw()
        samples = array.array("h")
        samples.frombytes(raw[: len(raw) - len(raw) % 2])
        step = max(1, len(samples) // 200_000)
        picked = samples[::step]
        rms = math.sqrt(sum(v * v for v in picked) / len(picked)) / 32768
        assert 20 * math.log10(rms) > -26.0
    finally:
        pygame.mixer.quit()
